// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Standalone C++ unit tests for UiComposition (Choose, FitRect, SafeArea, Anchor).
// How it fits: Called by gpu/CMakeLists.txt; coordinates with cassert, cmath, cstdint.
// What to read next: docs/code-map.md and build.sh.
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include "gpu/shadps4/video_core/renderer_vulkan/ui_composition.h"

namespace {

using namespace Vulkan::UiComposition;

// Compile-time constexpr checks for FitRect, SafeArea, and IsSixteenByNine.
static_assert((SafeArea(1920, 1080) == SafeRect{0, 0, 1920, 1080}));
static_assert((SafeArea(2560, 1600) == SafeRect{0, 80, 2560, 1440}));
static_assert((SafeArea(2092, 1080) == SafeRect{86, 0, 1920, 1080}));
static_assert((FitRect(1920, 1080, 4, 3) == SafeRect{240, 0, 1440, 1080}));
static_assert((FitRect(1080, 1920, 16, 9) == SafeRect{0, 656, 1080, 607}));
static_assert((FitRect(0, 1080, 16, 9) == SafeRect{0, 0, 0, 0}));
static_assert((SafeArea(0, 1080) == SafeRect{0, 0, 0, 0}));
static_assert(IsSixteenByNine(1920, 1080));
static_assert(!IsSixteenByNine(2560, 1600));

void AssertAnchoredNoStretch(uint32_t out_w, uint32_t out_h,
                             uint32_t expected_x, uint32_t expected_y,
                             uint32_t expected_w, uint32_t expected_h) {
    const SafeRect safe = SafeArea(out_w, out_h);
    assert((safe == SafeRect{expected_x, expected_y, expected_w, expected_h}));

    // 1920x1080 native UI (HUD, menus, pause, map) anchors inside safe area with uniform scale.
    const Transform native_t = Anchor(960, 540, out_w, out_h, true, true, safe);
    assert(std::abs(native_t.offset[0] - float(expected_x)) < 0.01f);
    assert(std::abs(native_t.offset[1] - float(expected_y)) < 0.01f);
    assert(std::abs(native_t.scale[0] - float(expected_w) / 1920.0f) < 1e-5f);
    assert(std::abs(native_t.scale[1] - float(expected_h) / 1080.0f) < 1e-5f);
    assert(std::abs(native_t.scale[0] - native_t.scale[1]) < 0.002f);
    assert(native_t.offset[0] + 1920.0f * native_t.scale[0] <= float(out_w) + 0.01f);
    assert(native_t.offset[1] + 1080.0f * native_t.scale[1] <= float(out_h) + 0.01f);

    // 16:9 guest UI target (960x540) also anchors inside safe area without stretching.
    const Transform guest169_t = Anchor(960, 540, out_w, out_h, true, false, safe);
    assert(std::abs(guest169_t.offset[0] - float(expected_x)) < 0.01f);
    assert(std::abs(guest169_t.offset[1] - float(expected_y)) < 0.01f);
    assert(std::abs(guest169_t.scale[0] - guest169_t.scale[1]) < 0.002f);

    // Final display copy (native_ui = false) fills the output frame without squashing.
    const Transform display_t = Anchor(960, 540, out_w, out_h, false, false, safe);
    assert(display_t.offset[0] == 0.0f && display_t.offset[1] == 0.0f);
    assert(std::abs(display_t.scale[0] - float(out_w) / 960.0f) < 1e-5f);
    assert(std::abs(display_t.scale[1] - float(out_h) / 540.0f) < 1e-5f);
}

} // namespace

int main() {
    // Title/loading menus have no depth/camera. UI must still go to the native target.
    assert(Choose(true, true, false, true) == Background::Copy);
    assert(Choose(true, true, false, false) == Background::Copy);
    // In-game HUD: first reconstruct the scene, then draw the native UI over it.
    assert(Choose(true, true, true, true) == Background::Temporal);
    // Runtime FSR disable/failure must not change UI resolution.
    assert(Choose(true, true, true, false) == Background::Copy);
    assert(Choose(true, false, true, true) == Background::None);
    assert(Choose(false, true, true, true) == Background::None);
    assert(NativeViewport(1920, -1080));
    assert(!NativeViewport(960, -540));
    assert(MovieShader(0x34e8a281) && MovieShader(0x24042a9b));
    assert(!MovieShader(0x0b0acf50)); // fullscreen post/tonemap also has a native viewport
    assert(!MovieShader(0x6c62a79f)); // shadow geometry

    // Anchor scaling on 16:9 outputs (replaces retired Scale() checks).
    const Transform display = Anchor(960, 540, 1920, 1080, false, false, SafeArea(1920, 1080));
    assert(display.scale[0] == 2.0f && display.scale[1] == 2.0f);
    assert(display.offset[0] == 0.0f && display.offset[1] == 0.0f);
    const Transform ui = Anchor(960, 540, 1920, 1080, true, true, SafeArea(1920, 1080));
    assert(ui.scale[0] == 1.0f && ui.scale[1] == 1.0f); // don't double an already native UI viewport
    const Transform larger = Anchor(960, 540, 3840, 2160, true, true, SafeArea(3840, 2160));
    assert(larger.scale[0] == 2.0f && larger.scale[1] == 2.0f);

    // M21b safe-area anchoring across all target aspects: 6:5, 3:2, 16:9, 16:10, 17.4:9.
    AssertAnchoredNoStretch(2208, 1840, 0, 299, 2208, 1242); // 6:5 (Fold unfolded)
    AssertAnchoredNoStretch(2266, 1488, 0, 107, 2266, 1274); // ~3:2 (iPad mini)
    AssertAnchoredNoStretch(2160, 1440, 0, 112, 2160, 1215); // exact 3:2 (odd height 1215 -> y=112)
    AssertAnchoredNoStretch(1920, 1080, 0, 0, 1920, 1080);   // 16:9 (1080p)
    AssertAnchoredNoStretch(2560, 1440, 0, 0, 2560, 1440);   // 16:9 (1440p)
    AssertAnchoredNoStretch(2560, 1600, 0, 80, 2560, 1440);  // 16:10
    AssertAnchoredNoStretch(2092, 1080, 86, 0, 1920, 1080);  // 17.4:9 (Fold cover)

    // Odd-pixel centering: floor(remainder / 2) puts the odd pixel on the far side.
    assert((FitRect(1921, 1080, 16, 9) == SafeRect{0, 0, 1920, 1080}));
    assert((FitRect(1923, 1080, 16, 9) == SafeRect{1, 0, 1920, 1080}));
    assert((FitRect(1001, 1000, 1, 1) == SafeRect{0, 0, 1000, 1000}));
    assert((FitRect(1003, 1000, 1, 1) == SafeRect{1, 0, 1000, 1000}));
    assert((FitRect(1000, 1001, 1, 1) == SafeRect{0, 0, 1000, 1000}));
    assert((FitRect(1000, 1003, 1, 1) == SafeRect{0, 1, 1000, 1000}));
    assert((SafeArea(1920, 1081) == SafeRect{0, 0, 1920, 1080}));
    assert((SafeArea(1920, 1083) == SafeRect{0, 1, 1920, 1080}));

    // 64-bit overflow resistance: products exceed UINT32_MAX without wrapping.
    const SafeRect huge_square = FitRect(100000u, 100000u, 100000u, 100000u);
    assert((huge_square == SafeRect{0, 0, 100000u, 100000u}));
    const SafeRect huge_16_9 = SafeArea(1600000000u, 900000000u);
    assert((huge_16_9 == SafeRect{0, 0, 1600000000u, 900000000u}));
    const SafeRect huge_pillar = FitRect(UINT32_MAX, 1800000000u, 16u, 9u);
    assert((huge_pillar == SafeRect{(UINT32_MAX - 3200000000u) / 2u, 0, 3200000000u, 1800000000u}));
    const SafeRect huge_letter = FitRect(1600000000u, UINT32_MAX, 16u, 9u);
    assert((huge_letter == SafeRect{0, (UINT32_MAX - 900000000u) / 2u, 1600000000u, 900000000u}));

    // Non-16:9 guest target (e.g. BB_GAME_RES=2208x1840) must not be squashed into 16:9.
    const Transform native_aspect_t =
        Anchor(2208, 1840, 2208, 1840, true, false, SafeArea(2208, 1840));
    assert(native_aspect_t.scale[0] == 1.0f && native_aspect_t.scale[1] == 1.0f);
    assert(native_aspect_t.offset[0] == 0.0f && native_aspect_t.offset[1] == 0.0f);

    // Zero-dimension guards.
    assert(!IsSixteenByNine(0, 1080));
    assert(!IsSixteenByNine(1920, 0));
    assert((FitRect(0, 1080, 16, 9) == SafeRect{0, 0, 0, 0}));
    assert((FitRect(1920, 0, 16, 9) == SafeRect{0, 0, 0, 0}));
    assert((FitRect(1920, 1080, 0, 9) == SafeRect{0, 0, 0, 0}));
    assert((FitRect(1920, 1080, 16, 0) == SafeRect{0, 0, 0, 0}));
    assert((SafeArea(0, 1080) == SafeRect{0, 0, 0, 0}));
    assert((SafeArea(1920, 0) == SafeRect{0, 0, 0, 0}));
    const Transform zero_t = Anchor(0, 0, 1920, 1080, true, false, {0, 0, 1920, 1080});
    assert(zero_t.scale[0] == 1.0f && zero_t.scale[1] == 1.0f);
    const Transform zero_out_t = Anchor(1920, 1080, 0, 1080, true, true, {0, 0, 1920, 1080});
    assert(zero_out_t.scale[0] == 1.0f && zero_out_t.scale[1] == 1.0f);

    std::puts("UI composition: PASS (menu without camera, HUD, FSR off, FitRect/SafeArea, odd-pixel centering, 64-bit overflow, M21b safe-area anchoring)");
}
