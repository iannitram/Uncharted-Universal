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

/// Depth-buffer stereo reprojection defaults and safe clamping bounds.
inline constexpr float kDefaultStereoDepth = 0.018f;
inline constexpr float kMaxStereoDepth = 0.05f;
inline constexpr float kDefaultStereoConvergence = 3.5f;
inline constexpr float kMinStereoConvergence = 0.5f;
inline constexpr float kMaxStereoConvergence = 12.0f;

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

/// True when Full Side-by-Side (3840x1080 double-width eye-per-half) is active.
inline constexpr bool IsFullSbs(int stereo_mode) {
    return stereo_mode == BbSettings::StereoFullSideBySide;
}

/// True when red/cyan anaglyph stereoscopic composition is active (#1031).
inline constexpr bool IsAnaglyph(int stereo_mode) {
    return stereo_mode == BbSettings::StereoAnaglyph;
}

/// True for split-eye modes that pack left and right views into separate sub-rectangles
/// (Side-by-Side, Full Side-by-Side, and Top-Bottom).
inline constexpr bool IsSplitEye(int stereo_mode) {
    return stereo_mode == BbSettings::StereoSideBySide ||
           stereo_mode == BbSettings::StereoFullSideBySide ||
           stereo_mode == BbSettings::StereoTopBottom;
}

/// True for modes that composite left and right eyes into a single output frame.
inline constexpr bool IsComposed(int stereo_mode) {
    return IsSplitEye(stereo_mode) || IsAnaglyph(stereo_mode);
}

/// Returns the target presentation aspect ratio for `stereo_mode`.
/// Full Side-by-Side packs two full-width eyes side by side (e.g. 16:9 -> 32:9 / 3840x1080)
/// so each eye renders at full 16:9 without horizontal squishing.
inline constexpr float TargetAspectRatio(int stereo_mode, float base_ratio) {
    if (!(base_ratio > 0.0f)) {
        return base_ratio;
    }
    return IsFullSbs(stereo_mode) ? base_ratio * 2.0f : base_ratio;
}

/// Computes the per-eye render frame extent inside a `width x height` swapchain for
/// `stereo_mode`. In Full Side-by-Side mode, fits the doubled `TargetAspectRatio` (32:9)
/// into the surface and allocates half of that fitted width per eye (e.g. 3840x1080 -> 1920x1080).
inline Extent ExpectedEyeExtent(int stereo_mode, std::int32_t width, std::int32_t height,
                                float base_ratio, std::uint32_t current_w,
                                std::uint32_t current_h) {
    const float target_ratio = TargetAspectRatio(stereo_mode, base_ratio);
    const Extent fitted = ExpectedGameExtent(width, height, target_ratio, current_w, current_h);
    if (IsFullSbs(stereo_mode) && width > 0 && height > 0 && base_ratio > 0.0f) {
        return {std::max<std::uint32_t>(1u, fitted.width / 2u), fitted.height};
    }
    return fitted;
}

/// Computes the centered destination rectangle inside `surface_w x surface_h` for a
/// `frame_w x frame_h` source under `stereo_mode`, using `TargetAspectRatio`.
inline Rect FitStereoRect(int stereo_mode, std::int32_t frame_w, std::int32_t frame_h,
                          std::int32_t surface_w, std::int32_t surface_h) {
    if (frame_w <= 0 || frame_h <= 0 || surface_w <= 0 || surface_h <= 0) {
        return {0, 0, std::max<std::int32_t>(0, surface_w),
                std::max<std::int32_t>(0, surface_h)};
    }
    const float base_ratio = static_cast<float>(frame_w) / static_cast<float>(frame_h);
    const float target_ratio = TargetAspectRatio(stereo_mode, base_ratio);
    const Extent extent = ExpectedGameExtent(surface_w, surface_h, target_ratio,
                                             static_cast<std::uint32_t>(surface_w),
                                             static_cast<std::uint32_t>(surface_h));
    const std::int32_t fit_w = static_cast<std::int32_t>(extent.width);
    const std::int32_t fit_h = static_cast<std::int32_t>(extent.height);
    const std::int32_t x = (surface_w - fit_w) / 2;
    const std::int32_t y = (surface_h - fit_h) / 2;
    return {x, y, fit_w, fit_h};
}

/// Horizontal source span `[x0, x1)` for optional parallax stereo composition of single-eye titles.
struct HorizontalCrop {
    std::int32_t x0{0};
    std::int32_t x1{0};
};

/// Computes the horizontal source slice for `eye` (0 = left, 1 = right) with optional horizontal
/// parallax shift `parallax_px` (clamped to `[0, src_width / 8]`). When `parallax_px <= 0`,
/// returns `[0, src_width]` unchanged for both eyes.
inline constexpr HorizontalCrop EyeParallaxCrop(std::int32_t src_width, std::int32_t parallax_px,
                                                int eye) {
    if (src_width <= 0) {
        return {0, 0};
    }
    const std::int32_t max_shift = src_width / 8;
    const std::int32_t shift =
        parallax_px <= 0 ? 0 : (parallax_px > max_shift ? max_shift : parallax_px);
    if (shift == 0) {
        return {0, src_width};
    }
    return (eye & 1) == 0 ? HorizontalCrop{shift, src_width}
                          : HorizontalCrop{0, src_width - shift};
}

/// Computes the horizontal source slice `[x0, x1)` for `eye` (0 = left, 1 = right).
/// When `precomposed_sbs` is true (e.g. a 3D SBS movie frame already holding `[Left | Right]`
/// across `[0, src_width)`), returns `[0, half)` for eye 0 and `[half, src_width)` for eye 1
/// so each eye receives its dedicated stereo half instead of quad-splitting `[L|R | L|R]`.
inline constexpr HorizontalCrop EyeSourceCrop(std::int32_t src_width, std::int32_t parallax_px,
                                              int eye, bool precomposed_sbs) {
    if (src_width <= 0) {
        return {0, 0};
    }
    if (precomposed_sbs && src_width >= 2) {
        const std::int32_t half = src_width / 2;
        return (eye & 1) == 0 ? HorizontalCrop{0, half} : HorizontalCrop{half, src_width};
    }
    return EyeParallaxCrop(src_width, parallax_px, eye);
}

/// True when composed stereo should populate both eyes from the current frame (single-eye titles
/// such as Uncharted 1/2 or non-stereo menus), rather than pairing alternating guest eye flips.
inline constexpr bool UseSingleEyeComposition(bool guest_stereo_active, bool force_alternate) {
    return !guest_stereo_active && !force_alternate;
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
    case BbSettings::StereoSideBySide:
    case BbSettings::StereoFullSideBySide: {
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

/// Converts a hardware depth buffer sample into positive metric view-space Z in `[0.15, 250.0]`.
/// Uses Uncharted's `depth_to_z` constants (`z = |c9 / (depth - c8)|`) when valid, otherwise
/// falls back to Uncharted's standard `[0, 1]` depth curve (`0.0` = near, `1.0` = sky/far).
inline float LinearizeUnchartedDepth(float depth, float c8, float c9,
                                     bool has_metric_depth_to_z) {
    if (!std::isfinite(depth)) {
        return 250.0f;
    }
    if (has_metric_depth_to_z && std::isfinite(c8) && std::isfinite(c9) &&
        std::abs(c9) > 1e-6f) {
        const float denom = depth - c8;
        if (std::abs(denom) < 1e-5f) {
            return 250.0f;
        }
        return std::clamp(std::abs(c9 / denom), 0.15f, 250.0f);
    }
    return std::clamp(0.25f / std::max(1.0f - depth, 0.001f), 0.15f, 250.0f);
}

/// Computes normalized horizontal stereo disparity in UV units for a surface at `view_z`.
/// Sign convention:
/// - Near (`view_z < convergence`): negative (crossed; left shifts right, right shifts left).
/// - Convergence (`view_z == convergence`): zero (screen plane).
/// - Far (`view_z > convergence`): positive (uncrossed; left shifts left, right shifts right).
inline float ComputeStereoDisparity(float view_z, float depth_strength, float convergence) {
    const float strength =
        std::isfinite(depth_strength) ? std::clamp(depth_strength, 0.0f, kMaxStereoDepth) : 0.0f;
    if (strength <= 0.0f) {
        return 0.0f;
    }
    const float conv = std::isfinite(convergence)
                           ? std::clamp(convergence, kMinStereoConvergence, kMaxStereoConvergence)
                           : kDefaultStereoConvergence;
    const float z = std::isfinite(view_z) ? std::clamp(view_z, 0.15f, 250.0f) : conv;
    const float raw = strength * (1.0f - conv / z);
    return std::clamp(raw, -strength * 1.35f, strength);
}

} // namespace BbStereo
