# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 16 Track 1 GPU cache & sync fixes (#740, #741, #797, #785).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies buffer_cache, fault_manager, texture_cache, and vk_rasterizer with source-level checks and compiled C++23 behavioral harnesses.
# What to read next: gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp, fault_manager.cpp, texture_cache/texture_cache.h, and renderer_vulkan/vk_rasterizer_tail.inc.
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUFFER_CACHE_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "buffer_cache"
HOST_SHADERS_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "host_shaders"
TEXTURE_CACHE_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "texture_cache"
RENDERER_VK_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "renderer_vulkan"


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    if m is None:
        raise AssertionError(f"Function not found for pattern: {signature_regex}")
    return m.group(0)


def compile_and_run_cpp(
    test_case: unittest.TestCase,
    code: str,
    name: str,
    std: str = "c++23",
    extra_flags=None,
    link_flags=None,
):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = [f"-std={std}", "-Wall", "-Wextra", "-Werror", "-pthread"]
    if extra_flags:
        flags.extend(extra_flags)
    lflags = list(link_flags) if link_flags else []
    compile_env = dict(os.environ)
    tmp_base = None
    if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
        compile_env["TMPDIR"] = "/dev/shm"
        tmp_base = "/dev/shm"
    with tempfile.TemporaryDirectory(dir=tmp_base) as tmp:
        cpp_path = Path(tmp) / f"{name}.cpp"
        bin_path = Path(tmp) / name
        cpp_path.write_text(code, encoding="utf-8")
        compile_res = subprocess.run(
            ["g++", *flags, str(cpp_path), "-o", str(bin_path), *lflags],
            capture_output=True,
            text=True,
            env=compile_env,
        )
        test_case.assertEqual(
            compile_res.returncode,
            0,
            f"C++ ({std}) compile failed for {name}:\nstdout={compile_res.stdout}\nstderr={compile_res.stderr}",
        )
        try:
            run_res = subprocess.run(
                [str(bin_path)],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except PermissionError:
            if not hasattr(os, "memfd_create"):
                raise
            fd = os.memfd_create(name, 0)
            try:
                os.write(fd, bin_path.read_bytes())
                run_res = subprocess.run(
                    [f"/proc/{os.getpid()}/fd/{fd}"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    pass_fds=(fd,),
                )
            finally:
                os.close(fd)
        test_case.assertEqual(
            run_res.returncode,
            0,
            f"C++ ({std}) test binary failed for {name} (rc={run_res.returncode}):\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
        )


class TestSpdxHeaders(unittest.TestCase):
    def test_upstream_spdx_headers_preserved(self):
        files = [
            BUFFER_CACHE_DIR / "arena_probation.h",
            BUFFER_CACHE_DIR / "buffer_cache.cpp",
            BUFFER_CACHE_DIR / "fault_manager.cpp",
            HOST_SHADERS_DIR / "fault_buffer_process.comp",
            TEXTURE_CACHE_DIR / "texture_cache.h",
            TEXTURE_CACHE_DIR / "texture_cache.cpp",
        ]
        for path in files:
            head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
            self.assertIn(
                "SPDX-License-Identifier: GPL-2.0-or-later",
                head,
                f"Missing GPL-2.0-or-later SPDX header in {path}",
            )


class TestIssue740ArenaMigration(unittest.TestCase):
    def test_source_checks_get_arena_and_reclaim(self):
        probation_h = (BUFFER_CACHE_DIR / "arena_probation.h").read_text(encoding="utf-8")
        self.assertIn("ComputeArenaMigrationSpan", probation_h)
        self.assertIn("max_buffer_size", probation_h)

        bc_cpp = (BUFFER_CACHE_DIR / "buffer_cache.cpp").read_text(encoding="utf-8")
        get_arena = extract_function(
            bc_cpp, r"const Buffer\* BufferCache::GetArena\(u64 first_block, u64 last_block\)"
        )
        self.assertIn("ComputeArenaMigrationSpan", get_arena)
        self.assertIn("instance.GetMaxBufferSize()", get_arena)
        self.assertIn("deferred_unbinds", get_arena)
        self.assertIn("split_block", get_arena)
        self.assertIn("bda_pagetable_buffer.get()", get_arena)
        self.assertIn("runtime.CopyBuffer(staging.buffer, bda_pagetable_buffer.get(), copies)", get_arena)
        self.assertIn("ProbationWindow::window", get_arena)

        release_fn = extract_function(
            bc_cpp, r"u64 BufferCache::ReleaseArenaBlocks\(u64 first_block, u64 end_block\)"
        )
        self.assertIn("defer_unbinds || !deferred_unbinds.empty()", release_fn)

    def test_cpp_arena_migration_max_buffer_size_bda_and_unbinds(self):
        code = r"""
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <deque>
#include <map>
#include <utility>
#include <vector>

using u64 = uint64_t;
using u32 = uint32_t;

template <typename AddressSpaceT, typename ArenaPtr>
std::pair<u64, u64> ComputeArenaMigrationSpan(const AddressSpaceT& address_space,
                                              u64 first_page, u64 last_page,
                                              u64 num_arena_pages, u64 arena_page_bits,
                                              u64 max_buffer_size, ArenaPtr first_arena,
                                              ArenaPtr last_arena) {
    u64 start_page = first_page;
    if (first_arena) {
        while (start_page > 0 && address_space[start_page - 1] == first_arena) {
            --start_page;
        }
    }
    u64 end_page = last_page + 1;
    if (last_arena) {
        while (end_page < num_arena_pages && address_space[end_page] == last_arena) {
            ++end_page;
        }
    }
    if (((end_page - start_page) << arena_page_bits) > max_buffer_size) {
        start_page = first_page;
        end_page = last_page + 1;
    }
    return {start_page, end_page};
}

struct MockArena {
    u64 id;
    u64 cpu_addr;
    u64 size_bytes;
    u64 bda_base;
    std::map<u64, u64> bindings;
};

struct BindOp {
    MockArena* arena;
    u64 resource_offset;
    u64 size;
    u64 memory;
};

struct DeferredBatch {
    u64 tick;
    std::vector<BindOp> ops;
};

struct Backing {
    u64 start_block;
    u64 end_block;
    u64 memory;
};

int main() {
    constexpr u64 GiB = u64{1} << 30;
    constexpr u64 BlockShift = 20;
    constexpr u64 PageBits = 30;
    constexpr u64 BlocksPerPageShift = PageBits - BlockShift;
    constexpr u64 NumPages = 16;

    {
        std::array<MockArena*, NumPages> as{};
        MockArena a01{1, 0, 2 * GiB, 0x1000000000ULL, {}};
        as[0] = &a01;
        as[1] = &a01;
        auto [s, e] = ComputeArenaMigrationSpan(as, 1, 2, NumPages, PageBits, 2 * GiB, as[1], as[2]);
        assert(s == 1 && e == 3);
        assert(((e - s) << PageBits) == 2 * GiB);

        MockArena a12{2, 1 * GiB, 2 * GiB, 0x2000000000ULL, {}};
        as[1] = &a12;
        as[2] = &a12;

        auto [s2, e2] = ComputeArenaMigrationSpan(as, 0, 1, NumPages, PageBits, 2 * GiB, as[0], as[1]);
        assert(s2 == 0 && e2 == 2);
        assert(((e2 - s2) << PageBits) == 2 * GiB);
    }

    {
        std::array<MockArena*, NumPages> as{};
        MockArena a01{1, 0, 4 * GiB, 0x1000000000ULL, {}};
        as[0] = &a01;
        as[1] = &a01;
        auto [s, e] = ComputeArenaMigrationSpan(as, 1, 2, NumPages, 31, 4 * GiB, as[1], as[2]);
        assert(s == 1 && e == 3);
        assert(((e - s) << 31) == 4 * GiB);
    }

    {
        std::array<MockArena*, NumPages> as{};
        MockArena a01{1, 0, 8 * GiB, 0x1000000000ULL, {}};
        as[0] = &a01;
        as[1] = &a01;
        auto [s, e] = ComputeArenaMigrationSpan(as, 1, 2, NumPages, 32, 16 * GiB, as[1], as[2]);
        assert(s == 0 && e == 3);
        assert(((e - s) << 32) == 12 * GiB);
    }

    {
        std::array<MockArena*, NumPages> as{};
        std::deque<MockArena> arenas;
        std::vector<BindOp> pending_binds;
        std::vector<DeferredBatch> deferred_unbinds;
        std::map<u64, u64> bda_pagetable;
        std::vector<Backing> resident;
        u64 current_tick = 1;
        const u64 max_buf_size = 2 * GiB;

        MockArena* a01 = &arenas.emplace_back(MockArena{1, 0, 2 * GiB, 0x10000000000ULL, {}});
        MockArena* a2 = &arenas.emplace_back(MockArena{2, 2 * GiB, 1 * GiB, 0x20000000000ULL, {}});
        as[0] = a01;
        as[1] = a01;
        as[2] = a2;

        const u64 b_page0 = 5;
        const u64 b_cross_start = (2ULL << BlocksPerPageShift) - 2;
        const u64 b_cross_end = (2ULL << BlocksPerPageShift) + 2;
        resident.push_back({b_page0, b_page0 + 1, 100});
        resident.push_back({b_cross_start, b_cross_end, 200});

        a01->bindings[b_page0] = 100;
        bda_pagetable[b_page0] = a01->bda_base + (b_page0 << BlockShift);
        for (u64 b = b_cross_start; b < (2ULL << BlocksPerPageShift); ++b) {
            a01->bindings[b] = 200;
            bda_pagetable[b] = a01->bda_base + (b << BlockShift);
        }
        bda_pagetable[b_cross_start + 1] |= 1ULL;
        for (u64 b = (2ULL << BlocksPerPageShift); b < b_cross_end; ++b) {
            a2->bindings[b - (2ULL << BlocksPerPageShift)] = 200;
            bda_pagetable[b] = a2->bda_base + ((b - (2ULL << BlocksPerPageShift)) << BlockShift);
        }

        const u64 first_page = 1, last_page = 2;
        MockArena* first_arena = as[first_page];
        MockArena* last_arena = as[last_page];
        auto [m_start, m_end] = ComputeArenaMigrationSpan(
            as, first_page, last_page, NumPages, PageBits, max_buf_size, first_arena, last_arena);
        assert(m_start == 1 && m_end == 3);

        const u64 first_addr = m_start << PageBits;
        const u64 total_size = (m_end - m_start) << PageBits;
        assert(total_size <= max_buf_size);
        const u64 base_block = first_addr >> BlockShift;
        const u64 end_block = (first_addr + total_size) >> BlockShift;
        const u64 split_block = last_page << BlocksPerPageShift;

        MockArena* new_arena = &arenas.emplace_back(MockArena{3, first_addr, total_size, 0x30000000000ULL, {}});

        auto queue_old_unbind = [&](MockArena* old_arena, u64 s, u64 e) {
            if (deferred_unbinds.empty() || deferred_unbinds.back().tick != current_tick) {
                deferred_unbinds.push_back({current_tick, {}});
            }
            deferred_unbinds.back().ops.push_back(BindOp{
                old_arena, (s << BlockShift) - old_arena->cpu_addr, (e - s) << BlockShift, 0});
        };

        for (const auto& r : resident) {
            const u64 s = std::max(base_block, r.start_block);
            const u64 e = std::min(end_block, r.end_block);
            if (s >= e) continue;
            pending_binds.push_back(BindOp{
                new_arena, (s - base_block) << BlockShift, (e - s) << BlockShift, r.memory});
            if (first_arena && s < split_block) {
                queue_old_unbind(first_arena, s, std::min(e, split_block));
            }
            if (last_arena && e > split_block) {
                queue_old_unbind(last_arena, std::max(s, split_block), e);
            }
            for (u64 b = s; b < e; ++b) {
                const bool watched = (b == b_cross_start + 1);
                bda_pagetable[b] =
                    (new_arena->bda_base + ((b - base_block) << BlockShift)) | (watched ? 1ULL : 0ULL);
            }
        }
        for (u64 p = m_start; p < m_end; ++p) {
            as[p] = new_arena;
        }

        auto apply_ops = [&](std::vector<BindOp>& ops) {
            for (const auto& op : ops) {
                const u64 sb = op.resource_offset >> BlockShift;
                const u64 nb = op.size >> BlockShift;
                for (u64 i = 0; i < nb; ++i) {
                    if (op.memory == 0) {
                        op.arena->bindings.erase(sb + i);
                    } else {
                        op.arena->bindings[sb + i] = op.memory;
                    }
                }
            }
            ops.clear();
        };
        apply_ops(pending_binds);

        assert(as[0] == a01);
        assert(a01->bindings.at(b_page0) == 100);
        assert(bda_pagetable[b_page0] == a01->bda_base + (b_page0 << BlockShift));

        for (u64 b = b_cross_start; b < b_cross_end; ++b) {
            assert(new_arena->bindings.at(b - base_block) == 200);
            const u64 expected_bda =
                (new_arena->bda_base + ((b - base_block) << BlockShift)) | (b == b_cross_start + 1 ? 1ULL : 0ULL);
            assert(bda_pagetable[b] == expected_bda);
        }

        ++current_tick;
        for (auto& batch : deferred_unbinds) {
            pending_binds.insert(pending_binds.end(), batch.ops.begin(), batch.ops.end());
        }
        deferred_unbinds.clear();
        apply_ops(pending_binds);

        assert(a01->bindings.size() == 1 && a01->bindings.count(b_page0) == 1);
        assert(a2->bindings.empty());

        pending_binds.push_back(BindOp{
            new_arena, (b_cross_start - base_block) << BlockShift,
            (b_cross_end - b_cross_start) << BlockShift, 0});
        apply_ops(pending_binds);
        assert(new_arena->bindings.empty());
        assert(a01->bindings.size() == 1);
        assert(a2->bindings.empty());
    }
    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_issue_740_arena_migration")


class TestIssue741FaultCountClamp(unittest.TestCase):
    def test_source_checks_fault_manager_and_shader(self):
        fm_cpp = (BUFFER_CACHE_DIR / "fault_manager.cpp").read_text(encoding="utf-8")
        self.assertIn("#include <algorithm>", fm_cpp)
        proc_fn = extract_function(fm_cpp, r"void FaultManager::ProcessFaultBuffer\(\)")
        self.assertIn("std::min<u64>(fault_buf[0], MaxPageFaults - 1)", proc_fn)

        comp = (HOST_SHADERS_DIR / "fault_buffer_process.comp").read_text(encoding="utf-8")
        self.assertIn("download_buffer32[0] >= MAX_PAGE_FAULTS - 1u", comp)
        self.assertIn("atomicMin(download_buffer32[0], MAX_PAGE_FAULTS - 1u)", comp)

    def test_fault_buffer_process_comp_compiles_spirv(self):
        if shutil.which("glslangValidator") is None:
            self.skipTest("glslangValidator not available")
        tmp_base = "/dev/shm" if (os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK)) else None
        with tempfile.TemporaryDirectory(dir=tmp_base) as tmp:
            spv = Path(tmp) / "fault_buffer_process.spv"
            res = subprocess.run(
                [
                    "glslangValidator",
                    "-V",
                    str(HOST_SHADERS_DIR / "fault_buffer_process.comp"),
                    "-o",
                    str(spv),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"glslangValidator failed:\n{res.stdout}\n{res.stderr}")

    def test_cpp_fault_count_clamping_and_concurrent_shader_behavior(self):
        code = r"""
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <thread>
#include <vector>

using u32 = uint32_t;
using u64 = uint64_t;

static constexpr size_t MaxPageFaults = 1024;

u32 ClampFaultCount(u64 raw_count) {
    return static_cast<u32>(std::min<u64>(raw_count, MaxPageFaults - 1));
}

int main() {
    constexpr u64 Canary = 0xDEADBEEFCAFEBABEULL;
    std::array<u64, MaxPageFaults + 4> buf{};
    for (size_t i = 1; i < MaxPageFaults; ++i) {
        buf[i] = i * 0x4000ULL;
    }
    for (size_t i = MaxPageFaults; i < buf.size(); ++i) {
        buf[i] = Canary;
    }

    assert(ClampFaultCount(0) == 0);
    assert(ClampFaultCount(1) == 1);
    assert(ClampFaultCount(1023) == 1023);
    assert(ClampFaultCount(1024) == 1023);
    assert(ClampFaultCount(50000) == 1023);
    assert(ClampFaultCount(u64{1} << 32) == 1023);
    assert(ClampFaultCount(std::numeric_limits<u64>::max()) == 1023);

    for (u64 raw : {u64{0}, u64{1}, u64{1023}, u64{1024}, u64{4096}, u64{1} << 32}) {
        buf[0] = raw;
        const u32 count = ClampFaultCount(buf[0]);
        assert(count <= MaxPageFaults - 1);
        for (u32 i = 1; i <= count; ++i) {
            assert(buf[i] != Canary);
        }
    }

    std::atomic<u32> counter{0};
    std::array<std::atomic<u64>, MaxPageFaults + 16> download{};
    for (size_t i = MaxPageFaults; i < download.size(); ++i) {
        download[i].store(Canary, std::memory_order_relaxed);
    }

    auto atomic_min = [](std::atomic<u32>& target, u32 val) {
        u32 cur = target.load(std::memory_order_relaxed);
        while (cur > val && !target.compare_exchange_weak(cur, val, std::memory_order_relaxed)) {
        }
    };

    constexpr int NumThreads = 16;
    constexpr int FaultsPerThread = 256;
    std::vector<std::thread> threads;
    for (int t = 0; t < NumThreads; ++t) {
        threads.emplace_back([&, t] {
            for (int f = 0; f < FaultsPerThread; ++f) {
                if (counter.load(std::memory_order_relaxed) >= MaxPageFaults - 1u) {
                    return;
                }
                const u32 store_index = counter.fetch_add(1u, std::memory_order_relaxed) + 1u;
                if (store_index >= MaxPageFaults) {
                    atomic_min(counter, static_cast<u32>(MaxPageFaults - 1u));
                    return;
                }
                download[store_index].store(static_cast<u64>(t * FaultsPerThread + f + 1) << 14,
                                            std::memory_order_relaxed);
            }
        });
    }
    for (auto& th : threads) th.join();

    assert(counter.load() == MaxPageFaults - 1u);
    for (size_t i = 1; i < MaxPageFaults; ++i) {
        assert(download[i].load() != 0);
    }
    for (size_t i = MaxPageFaults; i < download.size(); ++i) {
        assert(download[i].load() == Canary);
    }
    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_issue_741_fault_clamp")


class TestIssue797TextureCacheSync(unittest.TestCase):
    def test_source_checks_no_picked_mutation_and_mutex_locks(self):
        tc_h = (TEXTURE_CACHE_DIR / "texture_cache.h").read_text(encoding="utf-8")
        self.assertIn("mutable std::recursive_mutex mutex;", tc_h)
        foreach_fn = extract_function(
            tc_h, r"void ForEachImageInRegion\(VAddr cpu_addr, size_t size, Func&& func\)"
        )
        self.assertNotIn("ImageFlagBits::Picked", foreach_fn)
        self.assertIn("visited", foreach_fn)

        for method in ("IsMeta", "IsMetaCleared", "ClearMeta", "TouchMeta"):
            fn = extract_function(tc_h, rf"{method}\(")
            self.assertIn("std::scoped_lock lock{mutex};", fn, f"{method} must lock mutex")

        tc_cpp = (TEXTURE_CACHE_DIR / "texture_cache.cpp").read_text(encoding="utf-8")
        find_range = extract_function(
            tc_cpp,
            r"ImageId TextureCache::FindImageFromRange\(VAddr address, size_t size, bool ensure_valid\)",
        )
        self.assertIn("std::scoped_lock lock{mutex};", find_range)

        find_rt = extract_function(
            tc_cpp,
            r"ImageView& TextureCache::FindRenderTarget\(ImageId image_id, const ImageDesc& desc\)",
        )
        self.assertIn("std::scoped_lock lock{mutex};", find_rt)

        find_dt = extract_function(
            tc_cpp,
            r"ImageView& TextureCache::FindDepthTarget\(ImageId image_id, const ImageDesc& desc\)",
        )
        self.assertIn("std::scoped_lock lock{mutex};", find_dt)

    def test_cpp_concurrent_find_invalidate_and_atomic_flags(self):
        code = r"""
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using u32 = uint32_t;
using u64 = uint64_t;

enum FlagBits : u32 {
    Registered = 1u << 0,
    CpuDirty   = 1u << 1,
    Picked     = 1u << 7,
};

struct MockImage {
    u64 addr = 0;
    u64 size = 0;
    u32 flags = Registered;
    bool Overlaps(u64 a, u64 s) const { return addr < a + s && a < addr + size; }
};

struct MockTextureCache {
    mutable std::recursive_mutex mutex;
    std::vector<MockImage> slot_images;
    std::unordered_map<u64, std::vector<u32>> page_table;
    std::unordered_map<u64, u32> surface_metas;

    template <typename Func>
    void ForEachImageInRegion(u64 addr, u64 size, Func&& func) {
        std::vector<u32> visited;
        std::unordered_set<u32> visited_set;
        auto mark_visited = [&](u32 id) -> bool {
            if (!visited_set.empty()) return visited_set.insert(id).second;
            if (std::ranges::find(visited, id) != visited.end()) return false;
            visited.push_back(id);
            if (visited.size() == 32) visited_set.insert(visited.begin(), visited.end());
            return true;
        };
        const u64 p_start = addr >> 12;
        const u64 p_end = (addr + size - 1) >> 12;
        for (u64 p = p_start; p <= p_end; ++p) {
            auto it = page_table.find(p);
            if (it == page_table.end()) continue;
            for (u32 id : it->second) {
                MockImage& img = slot_images[id];
                if (!img.Overlaps(addr, size)) continue;
                if (!mark_visited(id)) continue;
                func(id, img);
            }
        }
    }

    u32 FindImageFromRange(u64 addr, u64 size) {
        std::scoped_lock lock{mutex};
        u32 found = 0;
        u32 count = 0;
        ForEachImageInRegion(addr, size, [&](u32 id, MockImage& img) {
            if (img.addr == addr) {
                found = id + 1;
                ++count;
            }
        });
        assert(count <= 1);
        return found;
    }

    void InvalidateMemory(u64 addr, u64 size) {
        std::scoped_lock lock{mutex};
        ForEachImageInRegion(addr, size, [&](u32, MockImage& img) {
            std::atomic_ref<u32>(img.flags).fetch_or(CpuDirty, std::memory_order_release);
        });
    }

    bool IsUpToDate(u32 id) const {
        const u32 f = std::atomic_ref<u32>(const_cast<u32&>(slot_images[id].flags))
                          .load(std::memory_order_acquire);
        assert((f & Picked) == 0);
        return (f & (Registered | CpuDirty)) == Registered;
    }

    bool IsMeta(u64 addr) const {
        std::scoped_lock lock{mutex};
        return surface_metas.find(addr) != surface_metas.end();
    }
};

int main() {
    MockTextureCache tc;
    for (u32 i = 0; i < 48; ++i) {
        const u64 base = 0x100000ULL + u64{i} * 0x4000ULL;
        tc.slot_images.push_back(MockImage{base, 0x4000ULL, Registered});
        for (u64 p = base >> 12; p <= (base + 0x4000ULL - 1) >> 12; ++p) {
            tc.page_table[p].push_back(i);
        }
        tc.surface_metas[base] = 1;
    }

    {
        std::scoped_lock lock{tc.mutex};
        u32 seen = 0;
        tc.ForEachImageInRegion(0x100000ULL, 48 * 0x4000ULL, [&](u32, MockImage& img) {
            assert((img.flags & Picked) == 0);
            ++seen;
        });
        assert(seen == 48);
    }

    std::atomic<bool> stop{false};
    std::thread finder([&] {
        for (int iter = 0; iter < 2000; ++iter) {
            const u32 idx = static_cast<u32>(iter % 48);
            const u64 base = 0x100000ULL + u64{idx} * 0x4000ULL;
            assert(tc.FindImageFromRange(base, 0x4000ULL) == idx + 1);
            (void)tc.IsMeta(base);
        }
        stop.store(true, std::memory_order_release);
    });
    std::thread invalidator([&] {
        int iter = 0;
        while (!stop.load(std::memory_order_acquire)) {
            const u32 idx = static_cast<u32>(iter++ % 48);
            const u64 base = 0x100000ULL + u64{idx} * 0x4000ULL;
            tc.InvalidateMemory(base, 0x4000ULL);
        }
    });
    std::thread reader([&] {
        int iter = 0;
        while (!stop.load(std::memory_order_acquire)) {
            (void)tc.IsUpToDate(static_cast<u32>(iter++ % 48));
        }
    });

    finder.join();
    invalidator.join();
    reader.join();
    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_issue_797_texture_cache_sync")


class TestIssue785BindHelperRace(unittest.TestCase):
    def test_source_checks_helper_eligible_no_touch_and_before_image_access(self):
        tail = (RENDERER_VK_DIR / "vk_rasterizer_tail.inc").read_text(encoding="utf-8")
        eligible = extract_function(tail, r"bool Rasterizer::HelperEligible\(const Pipeline\* pipeline\) const")
        self.assertIn("buffer.is_written || buffer.is_formatted", eligible)

        bindable = extract_function(
            tail, r"bool Rasterizer::TexturesBindableOnHelper\(const Shader::Info& stage,"
        )
        self.assertIn("GetImageNoTouch", bindable)
        self.assertNotIn("texture_cache.GetImage(", bindable)

        bind_tex = extract_function(
            tail, r"void Rasterizer::BindTextures\(const Shader::Info& stage,"
        )
        self.assertIn("on_helper ? texture_cache.GetImageNoTouch(image_id)", bind_tex)

        tc_h = (TEXTURE_CACHE_DIR / "texture_cache.h").read_text(encoding="utf-8")
        self.assertIn("Image& GetImageNoTouch(ImageId id)", tc_h)

        bc_cpp = (BUFFER_CACHE_DIR / "buffer_cache.cpp").read_text(encoding="utf-8")
        sync_img = extract_function(
            bc_cpp, r"bool BufferCache::SyncImageToBuffer\(VAddr addr, u32 size\)"
        )
        self.assertLess(
            sync_img.index("runtime.BeforeImageAccess()"),
            sync_img.index("texture_cache.FindImageFromRange"),
        )

        sync_mem = extract_function(
            bc_cpp,
            r"bool BufferCache::SynchronizeMemoryFromImage\(const Buffer\* arena, VAddr device_addr, u32 size\)",
        )
        self.assertLess(
            sync_mem.index("runtime.BeforeImageAccess()"),
            sync_mem.index("texture_cache.IsMeta"),
        )
        self.assertLess(
            sync_mem.index("runtime.BeforeImageAccess()"),
            sync_mem.index("texture_cache.FindImageFromRange"),
        )

    def test_cpp_helper_eligibility_no_touch_and_join_before_access(self):
        code = r"""
#include <atomic>
#include <cassert>
#include <cstdint>
#include <thread>
#include <vector>

using u32 = uint32_t;
using u64 = uint64_t;

struct BufferDesc {
    bool is_special = false;
    bool is_written = false;
    bool is_formatted = false;
};

bool HelperEligible(const std::vector<BufferDesc>& buffers) {
    for (const auto& b : buffers) {
        if (!b.is_special && (b.is_written || b.is_formatted)) {
            return false;
        }
    }
    return true;
}

struct MockImage {
    u64 lru_touched_tick = 0;
    bool registered = true;
    bool dirty = false;
};

struct MockTextureCache {
    u64 gc_tick = 5;
    std::atomic<int> lru_mutations{0};
    std::vector<MockImage> images;

    MockImage& GetImage(u32 id) {
        auto& img = images[id];
        if (img.lru_touched_tick != gc_tick) {
            img.lru_touched_tick = gc_tick;
            lru_mutations.fetch_add(1, std::memory_order_relaxed);
        }
        return img;
    }

    MockImage& GetImageNoTouch(u32 id) {
        return images[id];
    }

    bool IsUpToDate(u32 id) const {
        const auto& img = images[id];
        return img.registered && !img.dirty && img.lru_touched_tick == gc_tick;
    }
};

int main() {
    assert(HelperEligible({}));
    assert(HelperEligible({{false, false, false}}));
    assert(HelperEligible({{true, true, true}}));
    assert(!HelperEligible({{false, true, false}}));
    assert(!HelperEligible({{false, false, true}}));

    MockTextureCache tc;
    tc.images.push_back(MockImage{.lru_touched_tick = 4});
    tc.images.push_back(MockImage{.lru_touched_tick = 5});

    auto bindable_on_helper = [&](u32 id) -> bool {
        (void)tc.GetImageNoTouch(id);
        return tc.IsUpToDate(id);
    };

    assert(!bindable_on_helper(0));
    assert(tc.lru_mutations.load() == 0);
    assert(tc.images[0].lru_touched_tick == 4);

    assert(bindable_on_helper(1));
    assert(tc.lru_mutations.load() == 0);

    (void)tc.GetImage(0);
    assert(tc.lru_mutations.load() == 1);
    assert(tc.images[0].lru_touched_tick == 5);
    assert(bindable_on_helper(0));

    std::atomic<bool> helper_running{false};
    std::thread helper;
    auto before_image_access = [&] {
        if (helper.joinable()) {
            helper.join();
        }
    };

    helper_running.store(true, std::memory_order_release);
    helper = std::thread([&] {
        for (int i = 0; i < 1000; ++i) {
            assert(tc.IsUpToDate(1));
        }
        helper_running.store(false, std::memory_order_release);
    });

    before_image_access();
    assert(!helper_running.load(std::memory_order_acquire));
    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_issue_785_bind_helper")


if __name__ == "__main__":
    unittest.main()
