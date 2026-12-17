// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Pure M21 overlay scale, settings-menu, resize-banner layout (#899), and M21c camera FOV scale (#897) helpers.
// How it fits: Included by gpu/shim/bbgpu.cpp, gpu/shim/bbport_overlay.cpp, and tests/test_overlay_layout.cpp.
// What to read next: gpu/shim/bbport_overlay.cpp and tests/test_overlay_layout.cpp.
// bbport: pure M21 overlay scale, settings-menu, and resize-banner layout helpers (#899),
// plus pure M21c camera FOV scale helper (#897).
#pragma once

#include <algorithm>
#include <cstdint>

#include "../bbgpu.h"

inline BbFovScale bbgpu_fov_scale_for(uint32_t width, uint32_t height) noexcept {
    if (!width || !height) {
        return {0, 1.0f, 1.0f};
    }
    const uint64_t wide = uint64_t(width) * 9u;
    const uint64_t tall = uint64_t(height) * 16u;
    const uint64_t diff = wide > tall ? wide - tall : tall - wide;
    if (diff * 100u <= tall) {
        return {0, 1.0f, 1.0f};
    }
    if (wide > tall) {
        return {1, float(double(wide) / double(tall)), 1.0f};
    }
    return {2, 1.0f, float(double(tall) / double(wide))};
}

namespace BbOverlay {

struct MenuPlacement {
    float pos_x = 0.0f;
    float pos_y = 0.0f;
    float init_w = 0.0f;
    float min_w = 0.0f;
    float max_w = 0.0f;
    float max_h = 0.0f;
};

struct BannerPlacement {
    float center_x = 0.0f;
    float top_y = 0.0f;
    float bottom_y = 0.0f;
    float max_w = 0.0f;
    float max_h = 0.0f;
    float pad_x = 0.0f;
    float pad_y = 0.0f;
    float wrap_w = 0.0f;
};

// Bounds UI scale by both width / 1920 and height / 1080 so 16:9 and ultrawide (>= 16:9) keep
// height / 1080 unchanged while tall / portrait displays (< 16:9) never blow up menu width (#899).
inline float ComputeOverlayBaseScale(uint32_t width, uint32_t height) noexcept {
    if (width == 0 || height == 0) {
        return 1.0f;
    }
    const float raw = std::min(float(width) / 1920.0f, float(height) / 1080.0f);
    const float floor_scale = std::clamp(float(width) / 960.0f, 0.5f, 0.75f);
    return std::clamp(std::max(raw, floor_scale), 0.5f, 4.0f);
}

inline MenuPlacement ComputeMenuPlacement(float work_x, float work_y, float work_w, float work_h,
                                          float scale) noexcept {
    if (work_w <= 0.0f || work_h <= 0.0f) {
        return {work_x, work_y, 0.0f, 0.0f, 0.0f, 0.0f};
    }
    const float s = scale > 0.0f ? scale : 1.0f;
    const float margin_x = std::min(40.0f * s, work_w * 0.05f);
    const float margin_y = std::min(40.0f * s, work_h * 0.05f);
    const float max_w = work_w - 2.0f * margin_x;
    const float max_h = work_h - 2.0f * margin_y;
    const float init_w = std::min(620.0f * s, max_w);
    const float min_w = std::min(320.0f * s, init_w);
    return {
        .pos_x = work_x + margin_x,
        .pos_y = work_y + margin_y,
        .init_w = init_w,
        .min_w = min_w,
        .max_w = max_w,
        .max_h = max_h,
    };
}

inline BannerPlacement ComputeBannerPlacement(float work_x, float work_y, float work_w,
                                              float work_h, float scale) noexcept {
    if (work_w <= 0.0f || work_h <= 0.0f) {
        return {work_x, work_y, work_y, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f};
    }
    const float s = scale > 0.0f ? scale : 1.0f;
    const float margin_x = std::min(24.0f * s, work_w * 0.05f);
    const float margin_y = std::min(24.0f * s, work_h * 0.05f);
    const float max_w = work_w - 2.0f * margin_x;
    const float max_h = work_h - 2.0f * margin_y;
    const float pad_x = std::min(14.0f * s, max_w * 0.1f);
    const float pad_y = std::min(8.0f * s, max_h * 0.1f);
    const float wrap_w = max_w - 2.0f * pad_x;
    return {
        .center_x = work_x + work_w * 0.5f,
        .top_y = work_y + margin_y,
        .bottom_y = work_y + work_h - margin_y,
        .max_w = max_w,
        .max_h = max_h,
        .pad_x = pad_x,
        .pad_y = pad_y,
        .wrap_w = wrap_w,
    };
}

} // namespace BbOverlay
