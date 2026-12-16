// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
// Teaching guide — What it does: True for modes that composite left and right eyes into a single output frame.
// How it fits: Called by gpu/shim/bbport_core_boundary.h, tests/test_stereo.cpp; coordinates with bbport_settings.h, algorithm.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.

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

/// Color component write mask bits matching Vulkan's VkColorComponentFlagBits (R=1, G=2, B=4, A=8).
inline constexpr std::uint32_t ChannelR = 1u << 0;
inline constexpr std::uint32_t ChannelG = 1u << 1;
inline constexpr std::uint32_t ChannelB = 1u << 2;
inline constexpr std::uint32_t ChannelA = 1u << 3;
inline constexpr std::uint32_t ChannelAll = ChannelR | ChannelG | ChannelB | ChannelA;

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

/// True when red/cyan anaglyph stereoscopic composition is active (#1031).
inline constexpr bool IsAnaglyph(int stereo_mode) {
    return stereo_mode == BbSettings::StereoAnaglyph;
}

/// True for modes that composite left and right eyes into a single output frame.
inline constexpr bool IsComposed(int stereo_mode) {
    return stereo_mode == BbSettings::StereoSideBySide ||
            stereo_mode == BbSettings::StereoTopBottom || IsAnaglyph(stereo_mode);
}

/// Returns the color component write mask for `eye` (0 = left/Red, 1 = right/Cyan+Alpha) (#1031).
inline constexpr std::uint32_t EyeChannelMask(int stereo_mode, int eye) {
    if (!IsAnaglyph(stereo_mode)) {
        return ChannelAll;
    }
    return (eye & 1) == 0 ? ChannelR : (ChannelG | ChannelB | ChannelA);
}

/// Maps the current flip's eye index (`0` = left, `1` = right) and retained previous-eye state
/// to left (Red) and right (Cyan) eye sources (#1031).
struct AnaglyphEyePair {
    bool has_left{false};
    bool left_is_current{false};
    bool has_right{false};
    bool right_is_current{false};
};

inline constexpr AnaglyphEyePair ResolveAnaglyphEyes(int current_eye, bool prev_valid) {
    if ((current_eye & 1) == 0) {
        return AnaglyphEyePair{
            .has_left = true,
            .left_is_current = true,
            .has_right = prev_valid,
            .right_is_current = false,
        };
    }
    return AnaglyphEyePair{
        .has_left = prev_valid,
        .left_is_current = false,
        .has_right = true,
        .right_is_current = true,
    };
}

/// Composites packed little-endian RGBA8 pixels (`R` in bits 0..7, `G, B, A` in bits 8..31)
/// into red/cyan anaglyph output (#1031).
inline constexpr std::uint32_t ComposeAnaglyphRgba8(std::uint32_t left_rgba,
                                                    std::uint32_t right_rgba) {
    return (left_rgba & 0x000000FFu) | (right_rgba & 0xFFFFFF00u);
}

/// Composites a single presentation flip's `current_rgba` and `prev_rgba` pixels according to
/// `ResolveAnaglyphEyes(current_eye, prev_valid)`, clearing missing channels to black with full
/// alpha `0xFF` on the initial unpaired flip (#1031).
inline constexpr std::uint32_t ComposeAnaglyphPair(int current_eye, bool prev_valid,
                                                   std::uint32_t current_rgba,
                                                   std::uint32_t prev_rgba) {
    const auto eyes = ResolveAnaglyphEyes(current_eye, prev_valid);
    const std::uint32_t left =
        eyes.has_left ? (eyes.left_is_current ? current_rgba : prev_rgba) : 0x00000000u;
    const std::uint32_t right =
        eyes.has_right ? (eyes.right_is_current ? current_rgba : prev_rgba) : 0xFF000000u;
    return ComposeAnaglyphRgba8(left, right);
}

/// Computes the destination sub-rectangle within `fit` for `eye` (0 = left, 1 = right)
/// under `stereo_mode`. Non-split modes (Off, Passthrough, Anaglyph) return `fit` unchanged.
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
