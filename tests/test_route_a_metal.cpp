// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Deterministic host unit tests for Mac Route A Metal Renderer fixes (#884, #886, #888, #893, #894, #901, #906).
// How it fits: Built as route-a-metal-test via gpu/CMakeLists.txt or standalone clang++ -std=c++20.
// What to read next: gpu/shim/bbport_page_align.h and gpu/shadps4/shader_recompiler/ir/passes/srt.h.

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>

#include "bbgpu.h"
#include "bbport_page_align.h"
#include "bbport_threads.h"
#include "sdl_window.h"
#include "shader_recompiler/ir/passes/srt.h"
#include "shader_recompiler/profile.h"

namespace {

void TestPortableSrtWalkerNestedAndNullSafe() {
    // Level 2 payload (4 dwords)
    alignas(16) std::array<u32, 4> leaf{0x11112222u, 0x33334444u, 0x55556666u, 0x77778888u};
    const u64 leaf_addr = reinterpret_cast<uintptr_t>(leaf.data());

    // Level 1 SRT table: dwords [2..3] hold 64-bit pointer to leaf; dwords [4..5] hold NULL
    alignas(16) std::array<u32, 8> root_table{};
    root_table[0] = 0xCAFEBABEu;
    root_table[2] = static_cast<u32>(leaf_addr & 0xFFFFFFFFull);
    root_table[3] = static_cast<u32>(leaf_addr >> 32);
    root_table[4] = 0;
    root_table[5] = 0;
    const u64 root_addr = reinterpret_cast<uintptr_t>(root_table.data());

    // User data SGPRs [0..16): SGPR[0..1] = root_addr
    std::array<u32, 16> ud{};
    ud[0] = static_cast<u32>(root_addr & 0xFFFFFFFFull);
    ud[1] = static_cast<u32>(root_addr >> 32);

    std::vector<u32> flat(32, 0xDEADBEEFu);
    std::memcpy(flat.data(), ud.data(), ud.size() * sizeof(u32));

    std::vector<Shader::SrtOp> ops{
        // Copy root_table[0] -> flat[16]
        {.src_ptr_lo_dw = 0, .src_ptr_hi_dw = 1, .src_off_dw = 0, .dst_off_dw = 16, .count_dw = 1},
        // Copy nested pointer lo -> flat[17], hi -> flat[19] (intentionally non-adjacent, #894)
        {.src_ptr_lo_dw = 0, .src_ptr_hi_dw = 1, .src_off_dw = 2, .dst_off_dw = 17, .count_dw = 1},
        {.src_ptr_lo_dw = 0, .src_ptr_hi_dw = 1, .src_off_dw = 3, .dst_off_dw = 19, .count_dw = 1},
        // Dereference non-adjacent nested pointer (flat[17], flat[19]), copy 4-dword window -> flat[20..23]
        {.src_ptr_lo_dw = 17, .src_ptr_hi_dw = 19, .src_off_dw = 0, .dst_off_dw = 20, .count_dw = 4},
        // Copy NULL pointer root_table[4..5] -> flat[24..25]
        {.src_ptr_lo_dw = 0, .src_ptr_hi_dw = 1, .src_off_dw = 4, .dst_off_dw = 24, .count_dw = 2},
        // Dereference NULL pointer at (flat[24], flat[25]) -> must zero flat[26..27] without faulting
        {.src_ptr_lo_dw = 24, .src_ptr_hi_dw = 25, .src_off_dw = 0, .dst_off_dw = 26, .count_dw = 2},
        // Out-of-bounds destination -> must be safely ignored
        {.src_ptr_lo_dw = 0, .src_ptr_hi_dw = 1, .src_off_dw = 0, .dst_off_dw = 31, .count_dw = 4},
    };

    Shader::ExecutePortableSrtWalker(ops, ud.data(), flat.data(), static_cast<u32>(flat.size()));

    assert(flat[16] == 0xCAFEBABEu);
    assert(flat[20] == 0x11112222u);
    assert(flat[21] == 0x33334444u);
    assert(flat[22] == 0x55556666u);
    assert(flat[23] == 0x77778888u);
    assert(flat[26] == 0u);
    assert(flat[27] == 0u);
    assert(flat[31] == 0xDEADBEEFu);
}

void TestPageAlign16KiB() {
    // 4 KiB subpage inside a 16 KiB Apple Silicon host page aligns outward to 16 KiB.
    {
        const auto [addr, size] = BbPageAlign::AlignProtectRange(0x10001000ull, 0x1000u, 16384u);
        assert(addr == 0x10000000ull);
        assert(size == 0x4000u);
    }
    // Range straddling two 16 KiB pages aligns to 32 KiB.
    {
        const auto [addr, size] = BbPageAlign::AlignProtectRange(0x10003000ull, 0x2000u, 16384u);
        assert(addr == 0x10000000ull);
        assert(size == 0x8000u);
    }
    // Already 16 KiB-aligned range stays exact.
    {
        const auto [addr, size] = BbPageAlign::AlignProtectRange(0x20004000ull, 0x4000u, 16384u);
        assert(addr == 0x20004000ull);
        assert(size == 0x4000u);
    }
    // 4 KiB host page stays exact.
    {
        const auto [addr, size] = BbPageAlign::AlignProtectRange(0x10001000ull, 0x1000u, 4096u);
        assert(addr == 0x10001000ull);
        assert(size == 0x1000u);
    }
    assert(BbPageAlign::HostPageSize() >= 4096u);
}

void TestPortableTickCounterAndSpinPause() {
    const std::uint64_t t0 = BbThreads::ReadTickCounter();
    for (int i = 0; i < 64; ++i) {
        BbThreads::SpinPause();
    }
    const std::uint64_t t1 = BbThreads::ReadTickCounter();
    assert(t1 >= t0);
}

void TestHostOwnedSurfaceConfigAndTypes() {
    BbGpuConfig cfg{};
    assert(cfg.native_surface == nullptr);
    assert(cfg.native_display == nullptr);
    assert(cfg.native_surface_type == BB_SURFACE_NONE);
    assert(cfg.external_lifecycle == 0);

    int dummy_layer = 42;
    cfg.native_surface = &dummy_layer;
    cfg.native_surface_type = BB_SURFACE_METAL;
    cfg.external_lifecycle = 1;
    assert(cfg.native_surface == &dummy_layer);

    Frontend::WindowSystemInfo metal_info{};
    metal_info.type = Frontend::WindowSystemType::Metal;
    metal_info.render_surface = &dummy_layer;
    Frontend::WindowSystemInfo android_info{};
    android_info.type = Frontend::WindowSystemType::Android;
    assert(metal_info.type != android_info.type);
}

void TestShaderProfileMetalCapabilities() {
    Shader::Profile desktop{};
    assert(desktop.supports_demote_to_helper_invocation);
    assert(desktop.supports_storage_image_read_without_format);
    assert(desktop.supports_group_non_uniform_quad);
    assert(desktop.supports_sparse_page_table);

    Shader::Profile metal = desktop;
    metal.supports_demote_to_helper_invocation = false;
    metal.supports_storage_image_read_without_format = false;
    metal.supports_group_non_uniform_quad = false;
    metal.supports_sparse_page_table = false;
    assert(!(metal == desktop));
}

} // namespace

int main() {
    TestPortableSrtWalkerNestedAndNullSafe();
    TestPageAlign16KiB();
    TestPortableTickCounterAndSpinPause();
    TestHostOwnedSurfaceConfigAndTypes();
    TestShaderProfileMetalCapabilities();
    std::printf("test_route_a_metal: all checks passed\n");
    return 0;
}
