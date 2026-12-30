// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
// Teaching guide — What it does: XREAL / Nreal AR glasses display detection, 2D/3D SBS classification, and live mode-change monitor.
// How it fits: Called by gpu/shim/window.cpp, tests/test_stereo.cpp; coordinates with bbport_settings.h.
// What to read next: gpu/shim/bbport_stereo.h and gpu/shim/window.cpp.

#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

namespace BbXreal {

/// Detected XREAL / Nreal AR glasses operating mode.
enum class XrealMode : int {
    Disconnected = 0,
    Mode2D = 1,
    Mode3DFullSbs = 2,
};

inline constexpr const char* XrealModeName(XrealMode mode) {
    switch (mode) {
    case XrealMode::Mode2D:
        return "2d";
    case XrealMode::Mode3DFullSbs:
        return "3d-full-sbs";
    case XrealMode::Disconnected:
    default:
        return "disconnected";
    }
}

namespace detail {

inline constexpr char AsciiLower(char c) {
    return (c >= 'A' && c <= 'Z') ? static_cast<char>(c - 'A' + 'a') : c;
}

inline constexpr bool ContainsIcase(std::string_view haystack, std::string_view needle) {
    if (needle.empty()) {
        return true;
    }
    if (haystack.size() < needle.size()) {
        return false;
    }
    for (std::size_t i = 0; i + needle.size() <= haystack.size(); ++i) {
        bool match = true;
        for (std::size_t j = 0; j < needle.size(); ++j) {
            if (AsciiLower(haystack[i + j]) != AsciiLower(needle[j])) {
                match = false;
                break;
            }
        }
        if (match) {
            return true;
        }
    }
    return false;
}

} // namespace detail

/// Returns true when `name` matches an XREAL / Nreal AR glasses display name or EDID PNP prefix
/// (case-insensitive: "XREAL", "Nreal", "Air 2", "XREAL One", "XRL", "NRL").
inline constexpr bool IsXrealDisplayName(std::string_view name) {
    if (name.empty() || detail::ContainsIcase(name, "iPad")) {
        return false;
    }
    return detail::ContainsIcase(name, "XREAL") || detail::ContainsIcase(name, "Nreal") ||
           detail::ContainsIcase(name, "Air 2") || detail::ContainsIcase(name, "XREAL One") ||
           detail::ContainsIcase(name, "XRL") || detail::ContainsIcase(name, "NRL");
}

/// Classifies an XREAL display mode from its name and active pixel resolution:
/// - `Mode3DFullSbs` for double-width Full SBS geometry (`width >= 3840 && height >= 1080 && width >= height * 3`)
/// - `Mode2D` when connected at standard 16:9 / 16:10 geometry (`width >= 1280`)
/// - `Disconnected` otherwise.
inline constexpr XrealMode ClassifyXrealDisplay(std::string_view name, std::int32_t width,
                                                std::int32_t height) {
    if (!IsXrealDisplayName(name) || width <= 0 || height <= 0) {
        return XrealMode::Disconnected;
    }
    const std::int64_t w64 = static_cast<std::int64_t>(width);
    const std::int64_t h64 = static_cast<std::int64_t>(height);
    if (width >= 3840 && height >= 1080 && w64 >= h64 * 3) {
        return XrealMode::Mode3DFullSbs;
    }
    if (width >= 1280) {
        return XrealMode::Mode2D;
    }
    return XrealMode::Disconnected;
}

/// Parses `BB_XREAL_SIMULATE` override values:
/// - "3d" / "sbs" / "full-sbs" / "full_sbs" / "fullsbs" -> `Mode3DFullSbs`
/// - "2d" -> `Mode2D`
/// - "off" / "0" / unrecognized / null -> `Disconnected`.
inline XrealMode ParseXrealSimulateEnv(const char* value) {
    if (!value || !value[0]) {
        return XrealMode::Disconnected;
    }
    std::string lower;
    for (const char* p = value; *p; ++p) {
        if (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') {
            continue;
        }
        lower.push_back(detail::AsciiLower(*p));
    }
    if (lower == "3d" || lower == "sbs" || lower == "full-sbs" || lower == "full_sbs" ||
        lower == "fullsbs" || lower == "3d-sbs" || lower == "3d-full-sbs") {
        return XrealMode::Mode3DFullSbs;
    }
    if (lower == "2d") {
        return XrealMode::Mode2D;
    }
    if (lower == "off" || lower == "0" || lower == "none" || lower == "disconnected") {
        return XrealMode::Disconnected;
    }
    return XrealMode::Disconnected;
}

/// Tracks XREAL AR glasses state and detects live 2D <-> 3D SBS display mode transitions.
struct XrealMonitor {
    XrealMode current_mode{XrealMode::Disconnected};
    bool initialized{false};
    std::int64_t last_poll_ms{0};

    /// Polls `BB_XREAL_SIMULATE` (if set) or connected SDL3 displays.
    /// When `force` is false, polls are throttled to a lightweight periodic interval.
    /// Updates `BbSettings::UpdateXrealStereoState` and logs once per transition.
    /// Returns true if the XREAL mode changed.
    bool Poll(bool force = false);

    /// Applies an observed `next_mode` directly (used by `Poll` and unit tests).
    /// Updates `BbSettings::UpdateXrealStereoState`, logs once per transition, and returns
    /// true when `next_mode` differs from the previous `current_mode`.
    bool ApplyMode(XrealMode next_mode, std::string_view display_name = {},
                   std::int32_t width = 0, std::int32_t height = 0);
};

/// Process-wide XREAL display monitor driven by the SDL window thread.
XrealMonitor& GlobalMonitor();

} // namespace BbXreal
