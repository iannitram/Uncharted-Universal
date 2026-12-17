// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit tests for BbOverlay::ComputeOverlayBaseScale, ComputeMenuPlacement, ComputeBannerPlacement (#899), and bbgpu_fov_scale_for (#897).
// How it fits: Built as overlay-layout-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shim/bbport_overlay_layout.h and gpu/shim/bbport_overlay.cpp.
// Unit tests for M21 overlay base_scale, Menu() / ResizeBanner() narrow & portrait clamping (#899),
// and pure M21c bbgpu_fov_scale_for Hor+ / Vert+ aspect factors (#897).

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>

#include "bbport_overlay_layout.h"

namespace {

bool Near(float a, float b, float eps = 1e-4f) {
    return std::fabs(a - b) <= eps;
}

void VerifyWindowLayout(uint32_t width, uint32_t height, float work_x = 0.0f, float work_y = 0.0f) {
    using namespace BbOverlay;
    const float w = float(width);
    const float h = float(height);
    const float scale = ComputeOverlayBaseScale(width, height);
    assert(scale >= 0.5f && scale <= 4.0f);

    const MenuPlacement m = ComputeMenuPlacement(work_x, work_y, w, h, scale);
    assert(m.init_w > 0.0f);
    assert(m.min_w > 0.0f);
    assert(m.max_w > 0.0f);
    assert(m.max_h > 0.0f);
    assert(m.min_w <= m.init_w + 1e-4f);
    assert(m.init_w <= m.max_w + 1e-4f);
    assert(m.pos_x >= work_x);
    assert(m.pos_y >= work_y);
    assert(m.pos_x + m.init_w <= work_x + w + 1e-3f);
    assert(m.pos_x + m.max_w <= work_x + w + 1e-3f);
    assert(m.pos_y < work_y + h);
    assert(m.pos_y + m.max_h <= work_y + h + 1e-3f);

    // On any landscape >= 16:9 display at >= 810p, base_scale matches height / 1080;
    // 720p / 800p handhelds keep the 0.75 readable floor.
    if (uint64_t(width) * 9u >= uint64_t(height) * 16u && width >= 1440u && height >= 810u) {
        assert(Near(scale, float(height) / 1080.0f));
    }
    // On tall/portrait displays (< 16:9) at >= 1440w, base_scale is bounded by width / 1920;
    // narrower portrait screens clamp to the <= 0.75 readable floor instead of height / 1080.
    if (uint64_t(width) * 9u < uint64_t(height) * 16u && width >= 1440u) {
        assert(Near(scale, float(width) / 1920.0f));
    }

    const BannerPlacement b = ComputeBannerPlacement(work_x, work_y, w, h, scale);
    assert(b.max_w > 0.0f && b.max_w < w);
    assert(b.max_h > 0.0f && b.max_h < h);
    assert(b.wrap_w > 0.0f);
    assert(b.pad_x >= 0.0f && b.pad_y >= 0.0f);
    assert(b.wrap_w + 2.0f * b.pad_x <= b.max_w + 1e-3f);
    // Centered at pivot (0.5, 1.0): both horizontal edges and top/bottom edges stay inside work area.
    assert(b.center_x - b.max_w * 0.5f >= work_x - 1e-3f);
    assert(b.center_x + b.max_w * 0.5f <= work_x + w + 1e-3f);
    assert(b.top_y >= work_y - 1e-3f);
    assert(b.bottom_y <= work_y + h + 1e-3f);
    assert(b.bottom_y - b.max_h >= work_y - 1e-3f);
}

} // namespace

int main() {
    using namespace BbOverlay;

    // 1. Portrait 1080x2092 and narrow window bounds first (catches height-only portrait overflow).
    struct Case {
        uint32_t w, h;
    };
    constexpr Case cases[] = {
        {1080, 2092}, // 9:17.4 portrait cover
        {800, 1280},  // 10:16 portrait handheld
        {320, 240},   // tiny window
        {640, 480},   // 4:3 small desktop window
        {1920, 1080}, // 16:9 baseline
        {2560, 1080}, // 21:9 ultrawide
        {2092, 1080}, // 17.4:9 landscape cover
        {1280, 800},  // 16:10 handheld
        {2560, 1600}, // 16:10 tablet
        {2266, 1488}, // ~3:2 iPad mini
        {2208, 1840}, // 6:5 Fold unfolded
        {96, 64},     // extreme tiny window
    };
    for (const auto& c : cases) {
        VerifyWindowLayout(c.w, c.h, 0.0f, 0.0f);
        VerifyWindowLayout(c.w, c.h, 24.0f, 36.0f); // non-zero WorkPos (system bar / notch inset)
    }

    // 2. Exact base_scale expectations across reference, ultrawide, handheld, tablet, foldable,
    //    portrait, and small windows.
    assert(Near(ComputeOverlayBaseScale(0, 0), 1.0f));
    assert(Near(ComputeOverlayBaseScale(1920, 1080), 1.0f));
    assert(Near(ComputeOverlayBaseScale(2560, 1440), 1440.0f / 1080.0f));
    assert(Near(ComputeOverlayBaseScale(3840, 2160), 2.0f));
    assert(Near(ComputeOverlayBaseScale(2560, 1080), 1.0f));              // 21:9 ultrawide
    assert(Near(ComputeOverlayBaseScale(2092, 1080), 1.0f));              // 17.4:9 Fold cover landscape
    assert(Near(ComputeOverlayBaseScale(1280, 720), 0.75f));              // 16:9 720p readable floor
    assert(Near(ComputeOverlayBaseScale(1280, 800), 0.75f));              // 16:10 Steam Deck readable floor
    assert(Near(ComputeOverlayBaseScale(2266, 1488), 2266.0f / 1920.0f)); // 3:2 iPad mini
    assert(Near(ComputeOverlayBaseScale(2208, 1840), 2208.0f / 1920.0f)); // 6:5 Fold unfolded (1.15)
    assert(Near(ComputeOverlayBaseScale(1080, 2092), 0.75f));             // 9:17.4 portrait (0.75 vs old 1.937)
    assert(Near(ComputeOverlayBaseScale(800, 1280), 0.75f));              // 10:16 portrait
    assert(Near(ComputeOverlayBaseScale(640, 480), 640.0f / 960.0f));     // 4:3 VGA narrow floor
    assert(Near(ComputeOverlayBaseScale(320, 240), 0.5f));                // tiny window (clamped)

    // Degenerate zero-size work area must not produce NaN or negative extents.
    const MenuPlacement zero_m = ComputeMenuPlacement(10.0f, 20.0f, 0.0f, 0.0f, 1.0f);
    assert(zero_m.pos_x == 10.0f && zero_m.pos_y == 20.0f && zero_m.init_w == 0.0f);
    const BannerPlacement zero_b = ComputeBannerPlacement(10.0f, 20.0f, 0.0f, 0.0f, 1.0f);
    assert(zero_b.center_x == 10.0f && zero_b.max_w == 0.0f && zero_b.wrap_w == 0.0f);

    // 3. Pure M21c bbgpu_fov_scale_for checks across all 5 target M21 aspect classes + portrait.
    {
        const BbFovScale z = bbgpu_fov_scale_for(0, 0);
        assert(z.mode == 0 && z.horizontal == 1.0f && z.vertical == 1.0f);

        const BbFovScale f16_9 = bbgpu_fov_scale_for(1920, 1080);
        assert(f16_9.mode == 0 && f16_9.horizontal == 1.0f && f16_9.vertical == 1.0f);

        const BbFovScale f21_9 = bbgpu_fov_scale_for(2560, 1080);
        assert(f21_9.mode == 1 && Near(f21_9.horizontal, float(2560.0 * 9.0 / (1080.0 * 16.0)), 1e-6f));
        assert(f21_9.vertical == 1.0f);

        const BbFovScale f17_4 = bbgpu_fov_scale_for(2092, 1080);
        assert(f17_4.mode == 1 && Near(f17_4.horizontal, float(2092.0 * 9.0 / (1080.0 * 16.0)), 1e-6f));
        assert(f17_4.vertical == 1.0f);

        const BbFovScale f16_10 = bbgpu_fov_scale_for(1280, 800);
        assert(f16_10.mode == 2 && f16_10.horizontal == 1.0f);
        assert(Near(f16_10.vertical, float(800.0 * 16.0 / (1280.0 * 9.0)), 1e-6f));

        const BbFovScale f3_2 = bbgpu_fov_scale_for(2266, 1488);
        assert(f3_2.mode == 2 && f3_2.horizontal == 1.0f);
        assert(Near(f3_2.vertical, float(1488.0 * 16.0 / (2266.0 * 9.0)), 1e-6f));

        const BbFovScale f6_5 = bbgpu_fov_scale_for(2208, 1840);
        assert(f6_5.mode == 2 && f6_5.horizontal == 1.0f);
        assert(Near(f6_5.vertical, float(40.0 / 27.0), 1e-6f));

        const BbFovScale f_port = bbgpu_fov_scale_for(1080, 2092);
        assert(f_port.mode == 2 && f_port.horizontal == 1.0f);
        assert(Near(f_port.vertical, float(2092.0 * 16.0 / (1080.0 * 9.0)), 1e-6f));

        const BbFovScale f_port_deck = bbgpu_fov_scale_for(800, 1280);
        assert(f_port_deck.mode == 2 && f_port_deck.horizontal == 1.0f);
        assert(Near(f_port_deck.vertical, float(1280.0 * 16.0 / (800.0 * 9.0)), 1e-6f));

        const BbFovScale f_qvga = bbgpu_fov_scale_for(320, 240);
        assert(f_qvga.mode == 2 && f_qvga.horizontal == 1.0f);
        assert(Near(f_qvga.vertical, float(240.0 * 16.0 / (320.0 * 9.0)), 1e-6f));
    }

    std::puts("overlay-layout-test: PASS (M21 base_scale, Menu, ResizeBanner, bbgpu_fov_scale_for)");
    return 0;
}
