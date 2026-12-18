# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 20 Neon gpu/shadps4/video_core deduplication (#1009, #1006, #1004).
# How it fits: Discovered by python3 -m unittest discover -s tests; validates page_manager range coalescing, SubresourceExtent::Contains consolidation, and TextureCache::UpdateImage fast-path reuse via source checks and C++23 harnesses.
# What to read next: gpu/shadps4/video_core/page_manager.cpp, texture_cache/types.h, texture_cache/texture_cache.h, and texture_cache/texture_cache.cpp.
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO_CORE_DIR = ROOT / "gpu" / "shadps4" / "video_core"
TEXTURE_CACHE_DIR = VIDEO_CORE_DIR / "texture_cache"


def compile_and_run_cpp(
    test_case: unittest.TestCase,
    code: str,
    name: str,
    std: str = "c++23",
    extra_flags=None,
):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = [f"-std={std}", "-Wall", "-Wextra", "-Werror"]
    if extra_flags:
        flags.extend(extra_flags)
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
            ["g++", *flags, str(cpp_path), "-o", str(bin_path)],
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
            VIDEO_CORE_DIR / "page_manager.cpp",
            TEXTURE_CACHE_DIR / "types.h",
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


class TestIssue1009PageManagerDedup(unittest.TestCase):
    def test_source_single_coalescing_helper(self):
        src = (VIDEO_CORE_DIR / "page_manager.cpp").read_text(encoding="utf-8")
        self.assertEqual(
            len(re.findall(r"\bconst auto release_pending\s*=", src)),
            1,
            "Expected a single release_pending coalescing state machine in PageManager::Impl",
        )
        self.assertIn("void UpdatePageWatchersRange(", src)
        self.assertGreaterEqual(
            len(re.findall(r"UpdatePageWatchersRange<track,\s*is_read>\(", src)),
            2,
            "Both UpdatePageWatchers and UpdatePageWatchersForRegion must delegate to UpdatePageWatchersRange",
        )

    def test_cpp_page_watcher_coalescing_semantics(self):
        # Extract the exact UpdatePageWatchersRange body from page_manager.cpp and run it
        # in a standalone C++23 harness to verify contiguous, masked, mixed-perm, and empty ranges.
        src = (VIDEO_CORE_DIR / "page_manager.cpp").read_text(encoding="utf-8")
        m_state = re.search(r"(    struct PageState \{.*?\n    \};)", src, re.DOTALL)
        self.assertIsNotNone(m_state, "PageState struct not found")
        m_helper = re.search(
            r"(    template <bool track, bool is_read, typename ShouldUpdate>\n    void UpdatePageWatchersRange\(.*?\n    \})",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(m_helper, "UpdatePageWatchersRange helper not found")

        harness = f"""
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <vector>

using u8 = std::uint8_t;
using s32 = std::int32_t;
using u64 = std::uint64_t;
using VAddr = std::uint64_t;

#define ASSERT_MSG(cond, msg) assert(cond)
#define RENDERER_TRACE ((void)0)

namespace Core {{
enum class MemoryPermission : u8 {{
    None = 0,
    Read = 1,
    Write = 2,
    ReadWrite = 3,
}};
constexpr MemoryPermission operator|(MemoryPermission a, MemoryPermission b) {{
    return static_cast<MemoryPermission>(static_cast<u8>(a) | static_cast<u8>(b));
}}
}} // namespace Core

constexpr size_t PM_PAGE_BITS = 12;
constexpr size_t PM_PAGE_SIZE = 1ULL << PM_PAGE_BITS;

struct ProtectCall {{
    VAddr addr;
    size_t size;
    Core::MemoryPermission perms;
    bool operator==(const ProtectCall&) const = default;
}};

struct TestImpl {{
{m_state.group(1)}

    std::array<PageState, 64> cached_pages{{}};
    std::vector<ProtectCall> calls;

    void Protect(VAddr address, size_t size, Core::MemoryPermission perms) {{
        calls.push_back({{address, size, perms}});
    }}

{m_helper.group(1)}
}};

int main() {{
    // 1. Empty range (page_begin == page_end and page_begin > page_end) -> no Protect calls.
    {{
        TestImpl impl;
        impl.UpdatePageWatchersRange<true, false>(64, 64, [](size_t) {{ return true; }});
        impl.UpdatePageWatchersRange<true, false>(10, 5, [](size_t) {{ return true; }});
        assert(impl.calls.empty());
    }}

    // 2. Contiguous track/untrack coalescing and ref-counting (2 -> 1 does not unprotect).
    {{
        TestImpl impl;
        impl.UpdatePageWatchersRange<true, false>(4, 8, [](size_t) {{ return true; }});
        assert(impl.calls.size() == 1);
        assert((impl.calls[0] == ProtectCall{{4 * PM_PAGE_SIZE, 4 * PM_PAGE_SIZE, Core::MemoryPermission::Read}}));

        // Second overlapping track on pages [5, 7): already count==1 -> count==2, no Protect.
        impl.calls.clear();
        impl.UpdatePageWatchersRange<true, false>(5, 7, [](size_t) {{ return true; }});
        assert(impl.calls.empty());

        // Untrack [4, 8): pages 4 and 7 drop 1->0 (ReadWrite), while 5 and 6 stay count==1 (Read).
        // Must split into two Protect calls at page 4 and page 7.
        impl.UpdatePageWatchersRange<false, false>(4, 8, [](size_t) {{ return true; }});
        assert(impl.calls.size() == 2);
        assert((impl.calls[0] == ProtectCall{{4 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::ReadWrite}}));
        assert((impl.calls[1] == ProtectCall{{7 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::ReadWrite}}));
    }}

    // 3. Masked region with gap pages of matching perms -> coalesced into one Protect call.
    {{
        TestImpl impl;
        // Pre-protect page 11 with a write watcher so its perm is Read (same as newly tracked 10 and 12).
        impl.cached_pages[11].num_write_watchers = 1;
        impl.UpdatePageWatchersRange<true, false>(10, 13, [](size_t p) {{ return p == 10 || p == 12; }});
        assert(impl.calls.size() == 1);
        assert((impl.calls[0] == ProtectCall{{10 * PM_PAGE_SIZE, 3 * PM_PAGE_SIZE, Core::MemoryPermission::Read}}));
        assert(impl.cached_pages[10].num_write_watchers == 1);
        assert(impl.cached_pages[11].num_write_watchers == 1);
        assert(impl.cached_pages[12].num_write_watchers == 1);
    }}

    // 4. Masked region with gap page of different perms -> flushes before gap and emits two calls.
    {{
        TestImpl impl;
        // Page 11 remains unprotected (ReadWrite), while pages 10 and 12 become Read.
        impl.UpdatePageWatchersRange<true, false>(10, 13, [](size_t p) {{ return p == 10 || p == 12; }});
        assert(impl.calls.size() == 2);
        assert((impl.calls[0] == ProtectCall{{10 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::Read}}));
        assert((impl.calls[1] == ProtectCall{{12 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::Read}}));
        assert(impl.cached_pages[11].num_write_watchers == 0);
    }}

    // 5. Read watcher on top of write watcher transitions Read -> None and ReadWrite -> Write,
    //    and untracking restores None -> Read and Write -> ReadWrite.
    {{
        TestImpl impl;
        impl.cached_pages[20].num_write_watchers = 1;
        impl.cached_pages[21].num_write_watchers = 0;
        impl.UpdatePageWatchersRange<true, true>(20, 22, [](size_t) {{ return true; }});
        assert(impl.calls.size() == 2);
        assert((impl.calls[0] == ProtectCall{{20 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::None}}));
        assert((impl.calls[1] == ProtectCall{{21 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::Write}}));

        impl.calls.clear();
        impl.UpdatePageWatchersRange<false, true>(20, 22, [](size_t) {{ return true; }});
        assert(impl.calls.size() == 2);
        assert((impl.calls[0] == ProtectCall{{20 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::Read}}));
        assert((impl.calls[1] == ProtectCall{{21 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::ReadWrite}}));
    }}

    // 6. Trailing unmodified page with matching perms must not be included in Protect size.
    {{
        TestImpl impl;
        impl.cached_pages[31].num_write_watchers = 1;
        impl.UpdatePageWatchersRange<true, false>(30, 32, [](size_t p) {{ return p == 30; }});
        assert(impl.calls.size() == 1);
        assert((impl.calls[0] == ProtectCall{{30 * PM_PAGE_SIZE, 1 * PM_PAGE_SIZE, Core::MemoryPermission::Read}}));
    }}

    return 0;
}}
"""
        compile_and_run_cpp(self, harness, "test_page_manager_dedup")


class TestIssue1006SubresourceExtentContains(unittest.TestCase):
    def test_zero_cancontain_references_in_code(self):
        for rel in ("gpu",):
            base = ROOT / rel
            for path in base.rglob("*"):
                if path.is_file() and path.suffix in {".h", ".hpp", ".c", ".cpp", ".inc", ".cc"}:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    self.assertNotIn(
                        "CanContain",
                        text,
                        f"Found leftover CanContain reference in {path.relative_to(ROOT)}",
                    )

    def test_types_h_constexpr_noexcept_contains_and_caller(self):
        types_h = (TEXTURE_CACHE_DIR / "types.h").read_text(encoding="utf-8")
        self.assertIn(
            "constexpr bool Contains(const SubresourceExtent& other) const noexcept",
            types_h,
        )
        tc_cpp = (TEXTURE_CACHE_DIR / "texture_cache.cpp").read_text(encoding="utf-8")
        self.assertIn("!image_resolved.info.resources.Contains(info.resources)", tc_cpp)

    def test_cpp_subresource_extent_contains_constexpr(self):
        types_h = (TEXTURE_CACHE_DIR / "types.h").read_text(encoding="utf-8")
        m_struct = re.search(r"(struct SubresourceExtent \{.*?\n\};)", types_h, re.DOTALL)
        self.assertIsNotNone(m_struct, "SubresourceExtent struct not found")

        harness = f"""
#include <compare>
#include <cstdint>

using u32 = std::uint32_t;

{m_struct.group(1)}

int main() {{
    constexpr SubresourceExtent big{{4, 6}};
    constexpr SubresourceExtent same{{4, 6}};
    constexpr SubresourceExtent small{{2, 3}};
    constexpr SubresourceExtent more_levels{{5, 1}};
    constexpr SubresourceExtent more_layers{{1, 7}};

    static_assert(noexcept(big.Contains(small)));
    constexpr bool has_can_contain = []<typename T>() {{ return requires(T a, T b) {{ a.CanContain(b); }}; }}.template operator()<SubresourceExtent>();
    static_assert(!has_can_contain);
    static_assert(big.Contains(same));
    static_assert(big.Contains(small));
    static_assert(!big.Contains(more_levels));
    static_assert(!big.Contains(more_layers));
    static_assert(!more_levels.Contains(more_layers));
    static_assert(!more_layers.Contains(more_levels));
    return 0;
}}
"""
        compile_and_run_cpp(self, harness, "test_subresource_extent_contains")


class TestIssue1004UpdateImageFastPath(unittest.TestCase):
    def test_source_update_image_delegates_to_is_up_to_date(self):
        src = (TEXTURE_CACHE_DIR / "texture_cache.h").read_text(encoding="utf-8")
        m_update = re.search(r"void UpdateImage\(ImageId image_id\)\s*\{.*?\n    \}", src, re.DOTALL)
        self.assertIsNotNone(m_update, "TextureCache::UpdateImage not found")
        body = m_update.group(0)
        self.assertIn("BbToggle::Disabled(BbToggle::UpdateImageFastPath)", body)
        self.assertIn("IsUpToDate(image_id)", body)
        self.assertNotIn("atomic_ref", body, "UpdateImage must not duplicate IsUpToDate atomic check")
        self.assertNotIn("has_backing_writes", body, "UpdateImage must not duplicate IsUpToDate backing-writes check")

        # IsUpToDate remains the single source of truth for the lock-free check.
        m_up_to_date = re.search(
            r"bool IsUpToDate\(ImageId image_id\) const\s*\{.*?\n    \}", src, re.DOTALL
        )
        self.assertIsNotNone(m_up_to_date, "TextureCache::IsUpToDate not found")
        self.assertIn("atomic_ref", m_up_to_date.group(0))
        self.assertIn("has_backing_writes.load(std::memory_order_acquire)", m_up_to_date.group(0))

    def test_cpp_update_image_fast_path_behavior(self):
        # Extract the exact IsUpToDate and UpdateImage implementations from texture_cache.h
        # and compile/run them in a standalone C++23 harness.
        src = (TEXTURE_CACHE_DIR / "texture_cache.h").read_text(encoding="utf-8")
        m_up_to_date = re.search(
            r"(    \[\[nodiscard\]\] bool IsUpToDate\(ImageId image_id\) const \{.*?\n    \})",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(m_up_to_date, "TextureCache::IsUpToDate not found")
        m_update = re.search(
            r"(    void UpdateImage\(ImageId image_id\) \{.*?\n    \})",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(m_update, "TextureCache::UpdateImage not found")

        harness = f"""
#include <atomic>
#include <cassert>
#include <cstdint>
#include <mutex>
#include <vector>

using u32 = std::uint32_t;
using u64 = std::uint64_t;
using VAddr = std::uint64_t;
using ImageId = std::size_t;

enum class ImageFlagBits : u32 {{
    None = 0,
    Dirty = 1u << 0,
    Registered = 1u << 1,
}};

struct BbToggle {{
    static inline bool disable_fast_path = false;
    static constexpr u32 UpdateImageFastPath = 1u << 30;
    static bool Disabled(u32) {{ return disable_fast_path; }}
}};

struct Image {{
    u32 flags = 0;
    VAddr guest_begin = 0x1000;
    VAddr guest_end = 0x2000;
    VAddr track_addr = 0x1000;
    VAddr track_addr_end = 0x2000;
    u64 lru_touched_tick = 10;
}};

struct MiniTextureCache {{
    std::vector<Image> slot_images;
    std::atomic<bool> has_backing_writes{{false}};
    u64 gc_tick = 10;
    std::recursive_mutex mutex;
    int slow_path_calls = 0;

    void ApplyBackingWrites() {{ ++slow_path_calls; }}
    void TrackImage(ImageId) {{}}
    void TouchImage(const Image&) {{}}
    void RefreshImage(Image&) {{}}

{m_up_to_date.group(1)}

{m_update.group(1)}
}};

int main() {{
    MiniTextureCache cache;
    cache.slot_images.push_back(Image{{static_cast<u32>(ImageFlagBits::Registered)}});

    // Fast path hits when clean, registered, fully tracked, no backing writes, current gc_tick.
    assert(cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 0);

    // Toggle disabled -> forces slow path even when IsUpToDate is true.
    BbToggle::disable_fast_path = true;
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 1);
    BbToggle::disable_fast_path = false;

    // Dirty flag -> slow path.
    cache.slot_images[0].flags |= static_cast<u32>(ImageFlagBits::Dirty);
    assert(!cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 2);
    cache.slot_images[0].flags = static_cast<u32>(ImageFlagBits::Registered);

    // Unregistered flag -> slow path.
    cache.slot_images[0].flags = static_cast<u32>(ImageFlagBits::None);
    assert(!cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 3);
    cache.slot_images[0].flags = static_cast<u32>(ImageFlagBits::Registered);

    // Pending backing writes -> slow path.
    cache.has_backing_writes.store(true, std::memory_order_release);
    assert(!cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 4);
    cache.has_backing_writes.store(false, std::memory_order_release);

    // Stale gc_tick -> slow path.
    cache.gc_tick = 11;
    assert(!cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 5);
    cache.gc_tick = 10;

    // Partial tail tracking -> slow path.
    cache.slot_images[0].track_addr_end = 0x1800;
    assert(!cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 6);
    cache.slot_images[0].track_addr_end = 0x2000;

    // Partial head tracking -> slow path.
    cache.slot_images[0].track_addr = 0x1200;
    assert(!cache.IsUpToDate(0));
    cache.UpdateImage(0);
    assert(cache.slow_path_calls == 7);

    return 0;
}}
"""
        compile_and_run_cpp(self, harness, "test_update_image_fast_path")


if __name__ == "__main__":
    unittest.main()
