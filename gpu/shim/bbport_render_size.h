// Teaching guide — What it does: Canonical WIDTHxHEIGHT parser matching `crates/core/src/render_size.rs::parse_resolution` (#952).
// How it fits: Included by gpu/shim/bbgpu.cpp and gpu/shim/bbport_movie.cpp, and tested standalone against the Rust parser.
// What to read next: crates/core/src/render_size.rs and gpu/shim/bbgpu.cpp.
#pragma once

#include <cstdint>
#include <limits>
#include <string_view>

namespace BbRenderSizeParse {

enum class ParseMode {
    Extent,        // 1..=16384
    MovieBounds,   // 64x64..=7680x4320 (BB_MOVIE_SIZE)
    RenderBounds,  // 640x360..=7680x4320
    AlignedRender, // RenderBounds + width % 8 == 0 && height % 4 == 0
};

constexpr std::uint32_t kMinMovieExtent = 64;
constexpr std::uint32_t kMinWidth = 640;
constexpr std::uint32_t kMinHeight = 360;
constexpr std::uint32_t kMaxWidth = 7680;
constexpr std::uint32_t kMaxHeight = 4320;
constexpr std::uint32_t kMaxExtent = 16384;

inline constexpr bool IsAsciiSpace(unsigned char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v';
}

inline constexpr std::string_view TrimAsciiSpace(std::string_view text) {
    while (!text.empty() && IsAsciiSpace(static_cast<unsigned char>(text.front()))) {
        text.remove_prefix(1);
    }
    while (!text.empty() && IsAsciiSpace(static_cast<unsigned char>(text.back()))) {
        text.remove_suffix(1);
    }
    return text;
}

inline constexpr bool IsAsciiDigit(unsigned char c) {
    return c >= '0' && c <= '9';
}

inline constexpr bool ParseU32Digits(std::string_view text, std::uint32_t& out) {
    text = TrimAsciiSpace(text);
    if (text.empty()) {
        return false;
    }
    std::uint64_t value = 0;
    for (char raw : text) {
        const unsigned char c = static_cast<unsigned char>(raw);
        if (!IsAsciiDigit(c)) {
            return false;
        }
        value = value * 10u + static_cast<std::uint64_t>(c - '0');
        if (value > std::numeric_limits<std::uint32_t>::max()) {
            return false;
        }
    }
    out = static_cast<std::uint32_t>(value);
    return true;
}

inline constexpr bool FindSeparator(std::string_view text, std::size_t& pos, std::size_t& len) {
    for (std::size_t i = 0; i < text.size(); ++i) {
        const unsigned char c = static_cast<unsigned char>(text[i]);
        if (c == 'x' || c == 'X') {
            pos = i;
            len = 1;
            return true;
        }
        if (c == 0xC3u && i + 1 < text.size() &&
            static_cast<unsigned char>(text[i + 1]) == 0x97u) {
            pos = i;
            len = 2;
            return true;
        }
    }
    return false;
}

inline constexpr bool ParseResolution(std::string_view text,
                                      ParseMode mode,
                                      std::uint32_t& width_out,
                                      std::uint32_t& height_out) {
    std::size_t sep_pos = 0;
    std::size_t sep_len = 0;
    if (!FindSeparator(text, sep_pos, sep_len)) {
        return false;
    }
    const std::string_view left = text.substr(0, sep_pos);
    const std::string_view right = text.substr(sep_pos + sep_len);
    std::size_t extra_pos = 0;
    std::size_t extra_len = 0;
    if (FindSeparator(right, extra_pos, extra_len)) {
        return false;
    }
    std::uint32_t w = 0;
    std::uint32_t h = 0;
    if (!ParseU32Digits(left, w) || !ParseU32Digits(right, h)) {
        return false;
    }
    bool ok = false;
    switch (mode) {
    case ParseMode::Extent:
        ok = w > 0 && h > 0 && w <= kMaxExtent && h <= kMaxExtent;
        break;
    case ParseMode::MovieBounds:
        ok = w >= kMinMovieExtent && h >= kMinMovieExtent && w <= kMaxWidth && h <= kMaxHeight;
        break;
    case ParseMode::RenderBounds:
        ok = w >= kMinWidth && h >= kMinHeight && w <= kMaxWidth && h <= kMaxHeight;
        break;
    case ParseMode::AlignedRender:
        ok = w >= kMinWidth && h >= kMinHeight && w <= kMaxWidth && h <= kMaxHeight &&
             (w % 8u) == 0 && (h % 4u) == 0;
        break;
    }
    if (!ok) {
        return false;
    }
    width_out = w;
    height_out = h;
    return true;
}

} // namespace BbRenderSizeParse
