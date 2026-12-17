// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for ClampDlssFrameGenCount (#155), BindState::ShouldBindPipeline live-toggle coherence (#155), and Vram::Legacy/Allows (#140).
// How it fits: Built as r133-gpu-fixes-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_frame_generation.h and vk_scheduler.h.
// Regression tests for R1.33 M8 GPU fixes (Refs #155, Refs #140):
// - ClampDlssFrameGenCount prevents std::clamp(v, 1, 0) UB when DLSS FG is unavailable or outputs empty.
// - BindState::ShouldBindPipeline / ForgetCompute / Invalidate keep cached pipeline state coherent
//   even across live BindStateCache toggles.
// - Vram::Legacy() threshold (<= 8.5 GiB low-memory mode vs > 8.5 GiB legacy) and Allows() gating.

#include <cassert>
#include <cstdio>

#include "video_core/renderer_vulkan/vk_frame_generation.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/renderer_vulkan/vk_vram.h"

static void TestClampDlssFrameGenCount() {
    using Vulkan::ClampDlssFrameGenCount;
    // Unavailable DLSS FG or zero outputs must return 0 (no std::clamp UB).
    assert(ClampDlssFrameGenCount(2, 0, 2) == 0);
    assert(ClampDlssFrameGenCount(4, -1, 3) == 0);
    assert(ClampDlssFrameGenCount(2, 3, 0) == 0);
    // Normal 2x / 3x / 4x clamping.
    assert(ClampDlssFrameGenCount(1, 1, 3) == 1);
    assert(ClampDlssFrameGenCount(2, 1, 3) == 1);
    assert(ClampDlssFrameGenCount(4, 1, 3) == 1);
    assert(ClampDlssFrameGenCount(4, 3, 2) == 2);
    assert(ClampDlssFrameGenCount(4, 3, 3) == 3);
}

static void TestBindStateCoherence() {
    Vulkan::BindState state;
    const auto cs_a = vk::Pipeline(reinterpret_cast<VkPipeline>(uintptr_t{0x1001}));
    const auto cs_b = vk::Pipeline(reinterpret_cast<VkPipeline>(uintptr_t{0x1002}));
    const auto gfx_a = vk::Pipeline(reinterpret_cast<VkPipeline>(uintptr_t{0x2001}));

    // Initial bind returns true; repeat bind deduplicates to false.
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_a));
    assert(!state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_a));
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eGraphics, gfx_a));
    assert(!state.ShouldBindPipeline(vk::PipelineBindPoint::eGraphics, gfx_a));

    // ForgetCompute invalidates compute only (graphics stays cached; #155 museum root cause).
    state.ForgetCompute();
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_a));
    assert(!state.ShouldBindPipeline(vk::PipelineBindPoint::eGraphics, gfx_a));

    // Disabling dedup (dedup=false) still updates the cached handle so re-enabling dedup never
    // leaves a stale pipeline cached.
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_b, /*dedup=*/false));
    assert(!state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_b, /*dedup=*/true));
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_a, /*dedup=*/true));

    // Invalidate clears both compute and graphics.
    state.Invalidate();
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eCompute, cs_a));
    assert(state.ShouldBindPipeline(vk::PipelineBindPoint::eGraphics, gfx_a));
}

static void TestVramBudgetThreshold() {
    using namespace Vulkan::Vram;
    const u64 saved_mem = device_memory.load(std::memory_order_relaxed);
    auto* saved_allows = allows;

    // 8 GiB card -> low-memory reclamation active (Legacy() == false).
    device_memory.store(8ull << 30, std::memory_order_relaxed);
    assert(!Legacy());
    // 24 GiB card -> legacy mode (Legacy() == true).
    device_memory.store(24ull << 30, std::memory_order_relaxed);
    assert(Legacy());

    // Allows() honors the installed budget callback.
    allows = [](u64 bytes) { return bytes <= (64ull << 20); };
    assert(Allows(32ull << 20));
    assert(!Allows(128ull << 20));

    allows = saved_allows;
    device_memory.store(saved_mem, std::memory_order_relaxed);
}

int main() {
    TestClampDlssFrameGenCount();
    TestBindStateCoherence();
    TestVramBudgetThreshold();
    std::puts("r133-gpu-fixes-test: ok");
    return 0;
}
