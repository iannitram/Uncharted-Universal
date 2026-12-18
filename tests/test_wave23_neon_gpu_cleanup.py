# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 23 Neon GPU/kernel cleanup (#980, #981, #977, #965, #968).
# How it fits: Discovered by python3 -m unittest discover -s tests; validates equeue.cpp single-lock lookup, gnmdriver.cpp WriteTrailingNop/PS shader deduplication, flatten_extended_userdata_pass.cpp include gating and shift emission, pixel_format.h IsRgb removal and RemapSwizzle folding, and region_manager.h LatestGpuWriteValue deduplication via source checks and C++23 behavioral harnesses.
# What to read next: gpu/shadps4/core/libraries/kernel/equeue.cpp, gpu/shadps4/core/libraries/gnmdriver/gnmdriver.cpp, gpu/shadps4/shader_recompiler/ir/passes/flatten_extended_userdata_pass.cpp, gpu/shadps4/video_core/amdgpu/pixel_format.h, and gpu/shadps4/video_core/buffer_cache/region_manager.h.
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EQUEUE_CPP = ROOT / "gpu/shadps4/core/libraries/kernel/equeue.cpp"
GNMDRIVER_CPP = ROOT / "gpu/shadps4/core/libraries/gnmdriver/gnmdriver.cpp"
FLATTEN_CPP = (
    ROOT
    / "gpu/shadps4/shader_recompiler/ir/passes/flatten_extended_userdata_pass.cpp"
)
PIXEL_FORMAT_H = ROOT / "gpu/shadps4/video_core/amdgpu/pixel_format.h"
REGION_MANAGER_H = ROOT / "gpu/shadps4/video_core/buffer_cache/region_manager.h"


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


def extract_function_block(text: str, signature_prefix: str) -> str:
    start = text.index(signature_prefix)
    brace_start = text.index("{", start)
    depth = 0
    for idx in range(brace_start, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    raise AssertionError(f"Unclosed brace for {signature_prefix}")


class TestWave23NeonSourceChecks(unittest.TestCase):
    def test_issue_980_equeue_single_lock_find(self):
        src = EQUEUE_CPP.read_text(encoding="utf-8")
        table_block = extract_function_block(src, "class EqueueTable")
        self.assertIn("std::shared_ptr<EqueueInternal> find(s32 handle) const", table_block)
        self.assertEqual(table_block.count("std::shared_lock"), 1)
        self.assertNotIn("contains(", table_block)
        self.assertNotIn("operator[]", table_block)

        get_equeue = extract_function_block(
            src, "std::shared_ptr<EqueueInternal> GetEqueue(OrbisKernelEqueue eq)"
        )
        self.assertIn("kqueues.find(", get_equeue)
        self.assertNotIn("kqueues.contains(", get_equeue)
        self.assertNotIn("kqueues[", get_equeue)

    def test_issue_981_gnmdriver_dedup(self):
        src = GNMDRIVER_CPP.read_text(encoding="utf-8")
        nop_defs = re.findall(r"static inline u32\* WriteTrailingNop\s*\(", src)
        self.assertEqual(len(nop_defs), 1)
        self.assertNotIn("WriteTrailingNop<", src)

        set_common = extract_function_block(src, "static s32 SetPsShaderCommon(")
        upd_common = extract_function_block(src, "static s32 UpdatePsShaderCommon(")
        self.assertIn("bool is_350", set_common)
        self.assertIn("bool is_350", upd_common)

        for fn, helper, flag in [
            ("s32 PS4_SYSV_ABI sceGnmSetPsShader(", "SetPsShaderCommon", "false"),
            ("s32 PS4_SYSV_ABI sceGnmSetPsShader350(", "SetPsShaderCommon", "true"),
            ("s32 PS4_SYSV_ABI sceGnmUpdatePsShader(", "UpdatePsShaderCommon", "false"),
            ("s32 PS4_SYSV_ABI sceGnmUpdatePsShader350(", "UpdatePsShaderCommon", "true"),
        ]:
            body = extract_function_block(src, fn)
            self.assertIn(f"return {helper}(cmdbuf, size, ps_regs, {flag});", body)

    def test_issue_977_flatten_userdata_include_and_shl(self):
        src = FLATTEN_CPP.read_text(encoding="utf-8")
        include_lines = [
            idx + 1
            for idx, line in enumerate(src.splitlines())
            if '#include "bbport_toggles.h"' in line
        ]
        self.assertEqual(len(include_lines), 1)

        ifdef_x86 = src.index("#ifdef ARCH_X86_64")
        else_non_x86 = src.index("#else // !ARCH_X86_64")
        inc_pos = src.index('#include "bbport_toggles.h"')
        self.assertGreater(inc_pos, ifdef_x86)
        self.assertLess(inc_pos, else_non_x86)
        non_x86_branch = src[else_non_x86:]
        for sym in ("BbToggle", "runtime_fault_recover", "runtime_disabled_optimizations"):
            self.assertNotIn(sym, non_x86_branch)

        shl_fn = extract_function_block(
            src, "static bool EmitComputeOffsetShiftLeftLogical32("
        )
        self.assertNotIn("c.shl(reg, inst->Arg(0).U32());", shl_fn)
        self.assertIn("c.mov(ecx, reg);", shl_fn)
        self.assertIn("c.mov(reg, inst->Arg(0).U32());", shl_fn)
        self.assertIn("c.shl(reg, cl);", shl_fn)

    def test_issue_965_pixel_format_cleanup(self):
        src = PIXEL_FORMAT_H.read_text(encoding="utf-8")
        self.assertNotIn("IsRgb(", src)

        remap = extract_function_block(
            src, "constexpr CompMapping RemapSwizzle(const DataFormat format"
        )
        self.assertEqual(remap.count("result.r = swizzle.b;"), 1)
        self.assertRegex(
            remap,
            r"case DataFormat::Format1_5_5_5:\s*case DataFormat::Format11_11_10:\s*case DataFormat::Format5_6_5:",
        )

    def test_issue_968_region_manager_cleanup(self):
        src = REGION_MANAGER_H.read_text(encoding="utf-8")
        self.assertNotIn("16MB", src)
        self.assertIn("4 MiB virtual address region", src)
        self.assertIn("LatestGpuWriteValue(", src)

        frame_fn = extract_function_block(
            src, "u32 LatestGpuWriteFrame(VAddr addr, u64 size) const"
        )
        tick_fn = extract_function_block(
            src, "u64 LatestGpuWriteTick(VAddr addr, u64 size) const"
        )
        self.assertIn("return LatestGpuWriteValue(addr, size, gpu_frame);", frame_fn)
        self.assertIn("return LatestGpuWriteValue(addr, size, gpu_tick);", tick_fn)


class TestWave23NeonBehavioralCpp23(unittest.TestCase):
    def test_equeue_table_find_single_lock_and_no_nullptr_insertion(self):
        code = r"""
#include <atomic>
#include <cassert>
#include <cstdint>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <thread>
#include <unordered_map>
#include <vector>

using s32 = int32_t;

struct EqueueInternal {
    s32 id;
};

class CountingSharedMutex {
public:
    void lock() { mtx.lock(); }
    void unlock() { mtx.unlock(); }
    void lock_shared() {
        shared_locks.fetch_add(1, std::memory_order_relaxed);
        mtx.lock_shared();
    }
    void unlock_shared() { mtx.unlock_shared(); }
    std::atomic<int> shared_locks{0};
private:
    std::shared_mutex mtx;
};

class EqueueTable {
public:
    void insert(s32 handle, std::shared_ptr<EqueueInternal> eq) {
        std::unique_lock lock{mutex};
        map[handle] = std::move(eq);
    }
    std::shared_ptr<EqueueInternal> find(s32 handle) const {
        std::shared_lock lock{mutex};
        if (const auto it = map.find(handle); it != map.end()) {
            return it->second;
        }
        return nullptr;
    }
    std::shared_ptr<EqueueInternal> erase(s32 handle) {
        std::unique_lock lock{mutex};
        const auto it = map.find(handle);
        if (it == map.end()) {
            return nullptr;
        }
        auto eq = std::move(it->second);
        map.erase(it);
        return eq;
    }
    size_t size() const {
        std::shared_lock lock{mutex};
        return map.size();
    }
    int shared_lock_count() const {
        return mutex.shared_locks.load(std::memory_order_relaxed);
    }

private:
    std::unordered_map<s32, std::shared_ptr<EqueueInternal>> map;
    mutable CountingSharedMutex mutex;
};

int main() {
    EqueueTable table;

    // Miss returns nullptr, acquires shared_lock exactly once, and does not insert nullptr.
    auto miss = table.find(42);
    assert(miss == nullptr);
    assert(table.shared_lock_count() == 1);
    assert(table.size() == 0);

    // Hit returns valid shared_ptr with a single shared_lock.
    table.insert(7, std::make_shared<EqueueInternal>(EqueueInternal{7}));
    int before = table.shared_lock_count();
    auto hit = table.find(7);
    assert(hit != nullptr && hit->id == 7);
    assert(table.shared_lock_count() == before + 1);

    // Concurrent insert/find/erase never inserts nullptrs or crashes.
    std::atomic<bool> stop{false};
    std::thread writer([&] {
        for (int i = 0; i < 4000; ++i) {
            table.insert(100 + (i % 16), std::make_shared<EqueueInternal>(EqueueInternal{i}));
            if (i % 3 == 0) {
                table.erase(100 + (i % 16));
            }
        }
        stop.store(true, std::memory_order_release);
    });
    std::thread reader([&] {
        while (!stop.load(std::memory_order_acquire)) {
            for (int k = 96; k < 120; ++k) {
                auto p = table.find(k);
                (void)p;
            }
        }
    });
    writer.join();
    reader.join();

    // Erase everything remaining and ensure no stale nullptr entries exist.
    for (int k = 96; k < 120; ++k) {
        table.erase(k);
    }
    table.erase(7);
    assert(table.size() == 0);
    return 0;
}
"""
        compile_and_run_cpp(
            self,
            code,
            "test_wave23_equeue_find",
            extra_flags=["-pthread"],
        )

    def test_remap_swizzle_behavior_from_header(self):
        src = PIXEL_FORMAT_H.read_text(encoding="utf-8")
        remap_src = extract_function_block(
            src, "constexpr CompMapping RemapSwizzle(const DataFormat format"
        )
        code = f"""
#include <array>
#include <cassert>
#include <cstdint>

using u8 = uint8_t;
using u32 = uint32_t;

namespace AmdGpu {{
enum class DataFormat : u32 {{
    FormatInvalid = 0,
    Format8 = 1,
    Format16 = 2,
    Format32 = 4,
    Format11_11_10 = 7,
    Format10_10_10_2 = 8,
    Format8_8_8_8 = 10,
    Format5_6_5 = 16,
    Format1_5_5_5 = 17,
    Format4_4_4_4 = 19,
}};

enum class CompSwizzle : u8 {{
    Zero = 0,
    One = 1,
    Red = 4,
    Green = 5,
    Blue = 6,
    Alpha = 7,
}};

struct CompMapping {{
    CompSwizzle r;
    CompSwizzle g;
    CompSwizzle b;
    CompSwizzle a;
    constexpr bool operator==(const CompMapping&) const = default;
}};

{remap_src}
}} // namespace AmdGpu

int main() {{
    using namespace AmdGpu;
    constexpr CompMapping sw{{CompSwizzle::Red, CompSwizzle::Green, CompSwizzle::Blue, CompSwizzle::Alpha}};
    constexpr CompMapping expected_rb_swap{{CompSwizzle::Blue, CompSwizzle::Green, CompSwizzle::Red, CompSwizzle::Alpha}};

    static_assert(RemapSwizzle(DataFormat::Format5_6_5, sw) == expected_rb_swap);
    static_assert(RemapSwizzle(DataFormat::Format1_5_5_5, sw) == expected_rb_swap);
    static_assert(RemapSwizzle(DataFormat::Format11_11_10, sw) == expected_rb_swap);
    static_assert(RemapSwizzle(DataFormat::Format5_6_5, sw) == RemapSwizzle(DataFormat::Format1_5_5_5, sw));
    static_assert(RemapSwizzle(DataFormat::Format5_6_5, sw) == RemapSwizzle(DataFormat::Format11_11_10, sw));

    constexpr CompMapping custom{{CompSwizzle::One, CompSwizzle::Red, CompSwizzle::Zero, CompSwizzle::Alpha}};
    constexpr CompMapping custom_rb_swap{{CompSwizzle::Zero, CompSwizzle::Red, CompSwizzle::One, CompSwizzle::Alpha}};
    static_assert(RemapSwizzle(DataFormat::Format5_6_5, custom) == custom_rb_swap);

    // Other formats remain unchanged
    constexpr CompMapping expected_10_10_10_2{{CompSwizzle::Alpha, CompSwizzle::Blue, CompSwizzle::Green, CompSwizzle::Red}};
    static_assert(RemapSwizzle(DataFormat::Format10_10_10_2, sw) == expected_10_10_10_2);
    constexpr CompMapping expected_4_4_4_4{{CompSwizzle::Green, CompSwizzle::Blue, CompSwizzle::Alpha, CompSwizzle::Red}};
    static_assert(RemapSwizzle(DataFormat::Format4_4_4_4, sw) == expected_4_4_4_4);
    constexpr CompMapping expected_f8{{CompSwizzle::Red, CompSwizzle::Green, CompSwizzle::Blue, CompSwizzle::Red}};
    static_assert(RemapSwizzle(DataFormat::Format8, sw) == expected_f8);
    static_assert(RemapSwizzle(DataFormat::Format8_8_8_8, sw) == sw);

    // Exhaustively verify all 6^4 CompSwizzle combinations for Format5_6_5.
    constexpr std::array<CompSwizzle, 6> all_swizzles{{
        CompSwizzle::Zero, CompSwizzle::One,
        CompSwizzle::Red, CompSwizzle::Green, CompSwizzle::Blue, CompSwizzle::Alpha,
    }};
    for (CompSwizzle r : all_swizzles) {{
        for (CompSwizzle g : all_swizzles) {{
            for (CompSwizzle b : all_swizzles) {{
                for (CompSwizzle a : all_swizzles) {{
                    const CompMapping m{{r, g, b, a}};
                    const CompMapping want{{b, g, r, a}};
                    assert(RemapSwizzle(DataFormat::Format5_6_5, m) == want);
                    assert(RemapSwizzle(DataFormat::Format5_6_5, m) == RemapSwizzle(DataFormat::Format1_5_5_5, m));
                    assert(RemapSwizzle(DataFormat::Format5_6_5, m) == RemapSwizzle(DataFormat::Format11_11_10, m));
                }}
            }}
        }}
    }}
    return 0;
}}
"""
        compile_and_run_cpp(self, code, "test_wave23_remap_swizzle")

    def test_region_manager_latest_gpu_write_behavior(self):
        src = REGION_MANAGER_H.read_text(encoding="utf-8")
        helper_src = extract_function_block(src, "template <typename T>\n    T LatestGpuWriteValue(")
        frame_src = extract_function_block(
            src, "u32 LatestGpuWriteFrame(VAddr addr, u64 size) const"
        )
        tick_src = extract_function_block(
            src, "u64 LatestGpuWriteTick(VAddr addr, u64 size) const"
        )
        code = f"""
#include <algorithm>
#include <array>
#include <bitset>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <type_traits>

using u32 = uint32_t;
using u64 = uint64_t;
using s64 = int64_t;
using VAddr = uint64_t;

namespace Common {{
template <typename T>
constexpr T DivCeil(T number, T divisor) {{
    return (number + divisor - 1) / divisor;
}}
}} // namespace Common

constexpr u64 TRACKER_PAGE_BITS = 12;
constexpr u64 TRACKER_BYTES_PER_PAGE = 1ULL << TRACKER_PAGE_BITS;
constexpr u64 TRACKER_HIGHER_PAGE_BITS = 22;
constexpr u64 TRACKER_HIGHER_PAGE_SIZE = 1ULL << TRACKER_HIGHER_PAGE_BITS;
constexpr u64 NUM_PAGES_PER_REGION = TRACKER_HIGHER_PAGE_SIZE / TRACKER_BYTES_PER_PAGE;

struct MockRegionBits {{
    std::bitset<NUM_PAGES_PER_REGION> bits;
    bool Get(size_t page) const {{ return bits.test(page); }}
    void Set(size_t page) {{ bits.set(page); }}
}};

class MockRegionManager {{
public:
    explicit MockRegionManager(VAddr base) : cpu_addr(base) {{}}

    static constexpr size_t SanitizeAddress(size_t address) {{
        return static_cast<size_t>(std::max<s64>(static_cast<s64>(address), 0LL));
    }}

    void MarkGpuWrite(size_t page, u32 frame, u64 tick) {{
        gpu.Set(page);
        gpu_frame[page] = frame;
        gpu_tick[page] = tick;
    }}

    void SetRawValues(size_t page, u32 frame, u64 tick) {{
        gpu_frame[page] = frame;
        gpu_tick[page] = tick;
    }}

    {frame_src}

    {tick_src}

private:
    {helper_src}

    VAddr cpu_addr = 0;
    MockRegionBits gpu;
    std::array<u32, NUM_PAGES_PER_REGION> gpu_frame{{}};
    std::array<u64, NUM_PAGES_PER_REGION> gpu_tick{{}};
}};

int main() {{
    static_assert(TRACKER_HIGHER_PAGE_SIZE == 4ULL * 1024 * 1024);
    static_assert(NUM_PAGES_PER_REGION == 1024);

    constexpr VAddr base = 0x10000000ULL;
    MockRegionManager rm(base);

    // No GPU-modified pages -> 0 even if raw arrays have values.
    rm.SetRawValues(2, 999, 999999);
    assert(rm.LatestGpuWriteFrame(base, TRACKER_HIGHER_PAGE_SIZE) == 0);
    assert(rm.LatestGpuWriteTick(base, TRACKER_HIGHER_PAGE_SIZE) == 0);

    // Mark pages 1, 3, and last page (1023).
    rm.MarkGpuWrite(1, 10, 1000);
    rm.MarkGpuWrite(3, 25, 2500);
    rm.MarkGpuWrite(NUM_PAGES_PER_REGION - 1, 77, 77000);

    // Unaligned range covering pages 1..2 (page 2 is not GPU-modified).
    assert(rm.LatestGpuWriteFrame(base + 4096 + 128, 4096) == 10);
    assert(rm.LatestGpuWriteTick(base + 4096 + 128, 4096) == 1000);

    // Range covering pages 1..3 picks max across GPU-modified pages only.
    assert(rm.LatestGpuWriteFrame(base + 4096, 3 * 4096) == 25);
    assert(rm.LatestGpuWriteTick(base + 4096, 3 * 4096) == 2500);

    // Exact return types preserved.
    static_assert(std::is_same_v<decltype(rm.LatestGpuWriteFrame(base, 4096)), u32>);
    static_assert(std::is_same_v<decltype(rm.LatestGpuWriteTick(base, 4096)), u64>);

    // Zero-size ranges (both aligned and unaligned on GPU-modified pages) return 0.
    assert(rm.LatestGpuWriteFrame(base + 4096, 0) == 0);
    assert(rm.LatestGpuWriteTick(base + 4096, 0) == 0);
    assert(rm.LatestGpuWriteFrame(base + 4096 + 128, 0) == 0);
    assert(rm.LatestGpuWriteTick(base + 4096 + 128, 0) == 0);

    // Range extending beyond region boundary clamps cleanly to NUM_PAGES_PER_REGION.
    assert(rm.LatestGpuWriteFrame(base + (NUM_PAGES_PER_REGION - 2) * 4096, 16 * 4096) == 77);
    assert(rm.LatestGpuWriteTick(base + (NUM_PAGES_PER_REGION - 2) * 4096, 16 * 4096) == 77000);

    // Integer overflow in (offset + size) and signed-bit sizes clamp cleanly to region end.
    constexpr u64 u64_max = std::numeric_limits<u64>::max();
    assert(rm.LatestGpuWriteFrame(base + 4096, u64_max) == 77);
    assert(rm.LatestGpuWriteTick(base + 4096, u64_max) == 77000);
    assert(rm.LatestGpuWriteFrame(base + 4096, u64_max - 100) == 77);
    assert(rm.LatestGpuWriteTick(base + 4096, u64_max - 100) == 77000);
    assert(rm.LatestGpuWriteFrame(base + 4096, 1ULL << 63) == 77);
    assert(rm.LatestGpuWriteTick(base + 4096, 1ULL << 63) == 77000);

    // Address before region: non-overlapping returns 0, overlapping clamps to page 0.
    rm.MarkGpuWrite(0, 5, 500);
    assert(rm.LatestGpuWriteFrame(base - 8192, 8192) == 0);
    assert(rm.LatestGpuWriteTick(base - 8192, 8192) == 0);
    assert(rm.LatestGpuWriteFrame(base - 4096, 4097) == 5);
    assert(rm.LatestGpuWriteTick(base - 4096, 4097) == 500);
    assert(rm.LatestGpuWriteFrame(base - 4096, u64_max) == 77);
    assert(rm.LatestGpuWriteTick(base - 4096, u64_max) == 77000);

    // Address at or beyond region end returns 0.
    assert(rm.LatestGpuWriteFrame(base + TRACKER_HIGHER_PAGE_SIZE, 4096) == 0);
    assert(rm.LatestGpuWriteTick(base + TRACKER_HIGHER_PAGE_SIZE, 4096) == 0);
    return 0;
}}
"""
        compile_and_run_cpp(self, code, "test_wave23_region_manager")

    def test_gnmdriver_ps_shader_and_trailing_nop_equivalence(self):
        src = GNMDRIVER_CPP.read_text(encoding="utf-8")
        nop_src = extract_function_block(
            src, "static inline u32* WriteTrailingNop(u32* cmdbuf, u32 data_block_size)"
        )
        set_common_src = extract_function_block(src, "static s32 SetPsShaderCommon(")
        set_ps_src = extract_function_block(src, "s32 PS4_SYSV_ABI sceGnmSetPsShader(")
        set_ps350_src = extract_function_block(
            src, "s32 PS4_SYSV_ABI sceGnmSetPsShader350("
        )
        upd_common_src = extract_function_block(src, "static s32 UpdatePsShaderCommon(")
        upd_ps_src = extract_function_block(
            src, "s32 PS4_SYSV_ABI sceGnmUpdatePsShader("
        )
        upd_ps350_src = extract_function_block(
            src, "s32 PS4_SYSV_ABI sceGnmUpdatePsShader350("
        )
        code = f"""
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>

using u32 = uint32_t;
using s32 = int32_t;

#define PS4_SYSV_ABI
#define LOG_TRACE(...) ((void)0)
#define LOG_ERROR(...) ((void)0)
constexpr s32 ORBIS_OK = 0;

enum class PM4ItOpcode : u32 {{
    Nop = 0x10,
    SetContextReg = 0x69,
    SetShReg = 0x76,
}};

enum class PM4ShaderType : u32 {{
    ShaderGraphics = 0,
    ShaderCompute = 1,
}};

struct PM4Type3Header {{
    u32 raw;
    constexpr PM4Type3Header(PM4ItOpcode op, u32 count, PM4ShaderType st = PM4ShaderType::ShaderGraphics)
        : raw((3u << 30) | ((count & 0x3fffu) << 16) | ((static_cast<u32>(op) & 0xffu) << 8) |
              (static_cast<u32>(st) << 1)) {{}}
}};

struct PM4CmdNop {{
    PM4Type3Header header;
    u32 data_block[1];
}};

template <PM4ItOpcode op, typename... Args>
static inline u32* WritePacket(u32* cmdbuf, PM4ShaderType st, Args... args) {{
    constexpr u32 n = sizeof...(Args);
    *cmdbuf++ = PM4Type3Header{{op, n - 1, st}}.raw;
    ((*cmdbuf++ = static_cast<u32>(args)), ...);
    return cmdbuf;
}}

struct PM4CmdSetData {{
    template <typename... Args>
    static inline u32* SetShReg(u32* cmdbuf, u32 reg_offset, Args... args) {{
        return WritePacket<PM4ItOpcode::SetShReg>(cmdbuf, PM4ShaderType::ShaderGraphics, reg_offset, args...);
    }}
    template <typename... Args>
    static inline u32* SetContextReg(u32* cmdbuf, u32 reg_offset, Args... args) {{
        return WritePacket<PM4ItOpcode::SetContextReg>(cmdbuf, PM4ShaderType::ShaderGraphics, reg_offset, args...);
    }}
}};

{nop_src}

{set_common_src}

{set_ps_src}

{set_ps350_src}

{upd_common_src}

{upd_ps_src}

{upd_ps350_src}

int main() {{
    // 1. WriteTrailingNop exact words and returned pointer
    {{
        std::array<u32, 16> buf{{}};
        buf.fill(0xdeadbeefu);
        u32* end = WriteTrailingNop(buf.data(), 11);
        assert(end == buf.data() + 12);
        assert((buf[0] == PM4Type3Header{{PM4ItOpcode::Nop, 10}}.raw));
        assert(buf[1] == 0u);
        assert(buf[2] == 0xdeadbeefu); // only data_block[0] is zeroed
    }}

    // 2. Guard checks: null cmdbuf, size <= 0x27, invalid ps_regs[1] != 0
    {{
        std::array<u32, 64> buf{{}};
        std::array<u32, 12> bad_regs{{0x100u, 1u, 2u, 3u, 4u, 5u, 6u, 7u, 8u, 9u, 10u, 11u}};
        assert(sceGnmSetPsShader(nullptr, 0x28, nullptr) == -1);
        assert(sceGnmSetPsShader350(nullptr, 0x28, nullptr) == -1);
        assert(sceGnmUpdatePsShader(nullptr, 0x28, nullptr) == -1);
        assert(sceGnmUpdatePsShader350(nullptr, 0x28, nullptr) == -1);

        assert(sceGnmSetPsShader(buf.data(), 0x27, nullptr) == -1);
        assert(sceGnmSetPsShader350(buf.data(), 0x27, nullptr) == -1);
        assert(sceGnmUpdatePsShader(buf.data(), 0x27, nullptr) == -1);
        assert(sceGnmUpdatePsShader350(buf.data(), 0x27, nullptr) == -1);

        assert(sceGnmSetPsShader(buf.data(), 0x28, bad_regs.data()) == -1);
        assert(sceGnmSetPsShader350(buf.data(), 0x28, bad_regs.data()) == -1);
        assert(sceGnmUpdatePsShader(buf.data(), 0x28, bad_regs.data()) == -1);
        assert(sceGnmUpdatePsShader350(buf.data(), 0x28, bad_regs.data()) == -1);
    }}

    // 3. Null ps_regs: <3.50 vs >=3.50 differ by CB_SHADER_MASK (0x8f, 0xf) and trailing NOP (0x20 vs 0x1d)
    {{
        std::array<u32, 64> a{{}}, b{{}}, ref_a{{}}, ref_b{{}};
        assert(sceGnmSetPsShader(a.data(), 0x28, nullptr) == ORBIS_OK);
        assert(sceGnmSetPsShader350(b.data(), 0x28, nullptr) == ORBIS_OK);

        u32* p = ref_a.data();
        p = PM4CmdSetData::SetShReg(p, 8u, 0u, 0u);
        p = PM4CmdSetData::SetContextReg(p, 0x203u, 0u);
        p = WriteTrailingNop(p, 0x20);
        assert(p - ref_a.data() == 0x28);
        assert(a == ref_a);

        u32* q = ref_b.data();
        q = PM4CmdSetData::SetShReg(q, 8u, 0u, 0u);
        q = PM4CmdSetData::SetContextReg(q, 0x203u, 0u);
        q = PM4CmdSetData::SetContextReg(q, 0x8fu, 0xfu);
        q = WriteTrailingNop(q, 0x1d);
        assert(q - ref_b.data() == 0x28);
        assert(b == ref_b);
    }}

    // 4. Null ps_regs for UpdatePsShader (<3.50 vs >=3.50)
    {{
        std::array<u32, 64> a{{}}, b{{}}, ref_a{{}}, ref_b{{}};
        assert(sceGnmUpdatePsShader(a.data(), 0x28, nullptr) == ORBIS_OK);
        assert(sceGnmUpdatePsShader350(b.data(), 0x28, nullptr) == ORBIS_OK);

        u32* p = ref_a.data();
        p = PM4CmdSetData::SetShReg(p, 8u, 0u, 0u);
        p = WritePacket<PM4ItOpcode::Nop>(p, PM4ShaderType::ShaderGraphics, 0xc01e0203u, 0u);
        p = WriteTrailingNop(p, 0x20);
        assert(p - ref_a.data() == 0x28);
        assert(a == ref_a);

        u32* q = ref_b.data();
        q = PM4CmdSetData::SetShReg(q, 8u, 0u, 0u);
        q = WritePacket<PM4ItOpcode::Nop>(q, PM4ShaderType::ShaderGraphics, 0xc01e0203u, 0u);
        q = PM4CmdSetData::SetContextReg(q, 0x8fu, 0xfu);
        q = WriteTrailingNop(q, 0x1d);
        assert(q - ref_b.data() == 0x28);
        assert(b == ref_b);
    }}

    // 5. Valid ps_regs: <3.50 and >=3.50 emit identical 0x28-dword PM4 sequences
    {{
        std::array<u32, 12> regs{{0x123400u, 0u, 0x11u, 0x22u, 0x33u, 0x44u, 0x55u, 0x66u, 0x77u, 0x88u, 0x99u, 0xaau}};
        std::array<u32, 64> set_a{{}}, set_b{{}}, upd_a{{}}, upd_b{{}};
        assert(sceGnmSetPsShader(set_a.data(), 0x28, regs.data()) == ORBIS_OK);
        assert(sceGnmSetPsShader350(set_b.data(), 0x28, regs.data()) == ORBIS_OK);
        assert(set_a == set_b);

        assert(sceGnmUpdatePsShader(upd_a.data(), 0x28, regs.data()) == ORBIS_OK);
        assert(sceGnmUpdatePsShader350(upd_b.data(), 0x28, regs.data()) == ORBIS_OK);
        assert(upd_a == upd_b);
        assert(set_a != upd_a);
    }}
    return 0;
}}
"""
        compile_and_run_cpp(self, code, "test_wave23_gnmdriver_ps")


if __name__ == "__main__":
    unittest.main()
