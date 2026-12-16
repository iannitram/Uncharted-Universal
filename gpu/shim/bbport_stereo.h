// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "bbport_settings.h"

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace BbStereo {

struct Rect {
    std::int32_t x{0};
    std::int32_t y{0};
    std::int32_t width{0};
    std::int32_t height{0};
};

struct Extent {
    std::uint32_t width{0};
    std::uint32_t height{0};
};

/// Action for Presenter::EnsureStereoPrev when preparing retained stereo history (#784).
enum class PrevImageAction {
    Keep,
    ResetEmpty,
    CreateFirst,
    WaitAndRecreate,
};

/// Plans how Presenter::EnsureStereoPrev should handle an existing stereo_prev allocation.
/// Any existing GPU image whose dimensions differ (or are reset to 0x0) must wait for submitted
/// present_scheduler work before freeing its VkImage / VmaAllocation (#784).
inline constexpr PrevImageAction PlanStereoPrev(bool has_image, std::uint32_t prev_width,
                                                std::uint32_t prev_height, std::uint32_t width,
                                                std::uint32_t height) {
    if (has_image && width > 0 && height > 0 && prev_width == width && prev_height == height) {
        return PrevImageAction::Keep;
    }
    if (width == 0 || height == 0) {
        return has_image ? PrevImageAction::WaitAndRecreate : PrevImageAction::ResetEmpty;
    }
    return has_image ? PrevImageAction::WaitAndRecreate : PrevImageAction::CreateFirst;
}

/// True when a snapshotted window/swapchain extent has non-zero dimensions (#784).
inline constexpr bool CanPresentExtent(std::uint32_t width, std::uint32_t height) {
    return width != 0 && height != 0;
}

/// Computes the fitted render-frame extent inside a `width` x `height` surface for
/// `expected_ratio`, rounding to the nearest pixel rather than truncating (#784, #675).
inline Extent ExpectedGameExtent(std::int32_t width, std::int32_t height, float expected_ratio,
                                 std::uint32_t current_w, std::uint32_t current_h) {
    if (width <= 0 || height <= 0 || !(expected_ratio > 0.0f)) {
        return {current_w, current_h};
    }
    const float ratio = static_cast<float>(width) / static_cast<float>(height);
    std::int32_t out_w = width;
    std::int32_t out_h = height;
    if (ratio > expected_ratio) {
        out_w = std::clamp(
            static_cast<std::int32_t>(std::lround(static_cast<double>(height) * expected_ratio)),
            1, width);
    } else {
        out_h = std::clamp(
            static_cast<std::int32_t>(std::lround(static_cast<double>(width) / expected_ratio)),
            1, height);
    }
    return {static_cast<std::uint32_t>(out_w), static_cast<std::uint32_t>(out_h)};
}

/// True for modes that composite left and right eyes into a single output frame.
inline bool IsComposed(int stereo_mode) {
    return stereo_mode == BbSettings::StereoSideBySide ||
           stereo_mode == BbSettings::StereoTopBottom;
}

/// Computes the destination sub-rectangle within `fit` for `eye` (0 = left, 1 = right)
/// under `stereo_mode`. Non-composed modes (Off, Passthrough) return `fit` unchanged.
inline Rect EyeRect(int stereo_mode, int eye, std::int32_t fit_x, std::int32_t fit_y,
                    std::int32_t fit_width, std::int32_t fit_height) {
    const std::int32_t w = std::max<std::int32_t>(0, fit_width);
    const std::int32_t h = std::max<std::int32_t>(0, fit_height);
    const int e = eye & 1;
    switch (stereo_mode) {
    case BbSettings::StereoSideBySide: {
        const std::int32_t half_w = w / 2;
        return e == 0 ? Rect{fit_x, fit_y, half_w, h}
                      : Rect{fit_x + half_w, fit_y, w - half_w, h};
    }
    case BbSettings::StereoTopBottom: {
        const std::int32_t half_h = h / 2;
        return e == 0 ? Rect{fit_x, fit_y, w, half_h}
                      : Rect{fit_x, fit_y + half_h, w, h - half_h};
    }
    default:
        return Rect{fit_x, fit_y, w, h};
    }
}

} // namespace BbStereo
