#pragma once
// Teaching guide — What it does: Ported from BilalReloaded's Uncharted: The Nathan Drake Collection PC port...
// How it fits: Called by gpu/shim/bbport_core_boundary.h, gpu/shim/bbport_movie.cpp; coordinates with cstddef, cstdint.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// Ported from BilalReloaded's Uncharted: The Nathan Drake Collection PC port
// (github.com/bc160201983/Uncharted-The-Nathan-Drake-Collection-PC-port, GPL-2.0-or-later,
// gpu/shim/gow3_movie.h), for the render resolution patch (crates/core/src/render_size.rs).
// Movie frames at a patched render resolution. Uncharted's movie player reads the decoded frames
// texel for texel with the display size it renders at (luma W x H, chroma W/2 x H/2 after
// W * align(H, 64) bytes), assuming movies are as large as the screen; its movies are 1080p and
// its frame buffers 4 MiB each, so above 1080p they came out green and tiled. The decoder
// (shim/videodec2) also writes each frame scaled to the display size into a scratch frame of
// guest memory, and the texture cache (ImageInfo) reads the planes from there. Without a scratch
// frame the planes are read as decoded (right colors, 1:1 in a corner).
// BB_MOVIE_SIZE=<width>x<height> is that display size (crates/core/src/run_env.rs,
// crates/core/src/render_size.rs); unset, nothing changes.

#include <cstddef>
#include <cstdint>

namespace BbMovie {

// The display size movies are read with (BB_MOVIE_SIZE); false when unset.
bool DisplaySize(std::uint32_t& width, std::uint32_t& height);
// Non-stock guest display size for the decoder canvas and compose shader.
bool GameResolution(std::uint32_t& width, std::uint32_t& height);

// A decoded NV12 frame at base: luma width x height with pitch bytes per row, chroma after rows.
void RecordFrame(std::uint64_t base, std::uint32_t width, std::uint32_t height, std::uint32_t pitch,
                 std::uint32_t rows);

// The scratch frame for the game's frame buffer at base (mapped on first use): the display size
// in NV12, luma pitch ScaledPitch(), chroma (pitch ScaledChromaPitch()) after ScaledRows() rows.
// Null when none can be mapped.
std::uint8_t* ScratchFrame(std::uint64_t base);
std::uint32_t LinearAlignedPitch(std::uint32_t width, std::uint32_t height, std::uint32_t bits);
std::uint32_t ScaledPitch();
std::uint32_t ScaledRows();
/// Bytes per chroma row (2-byte texels): matches ImageSizeLinearAligned so the GPU reads the
/// exact row stride written by the decoder (e.g. 1440 texels at 1620p -> pitch 1472).
std::uint32_t ScaledChromaPitch();
/// Bytes of a scratch frame: luma, then the chroma plane (ScaledRows() / 2 rows).
std::uint64_t ScaledFrameBytes();
/// True when a decoded frame needs CPU letterboxing/pillarboxing into a scratch canvas of
/// display_w x display_h. Same-aspect frames fill the canvas directly on the GPU.
bool NeedsCpuScale(std::uint32_t display_w, std::uint32_t display_h, std::uint32_t frame_w,
                   std::uint32_t frame_h);

/// H.264 16-pixel macroblock-aligned coded extent for an active frame dimension (#675).
/// For example: 1080 -> 1088, 1835 -> 1840, 1032 -> 1040, 0 -> 0.
constexpr std::uint32_t MacroblockAlignedExtent(std::uint32_t active_extent) {
    return active_extent == 0u
               ? 0u
               : (active_extent > 0xFFFFFFF0u ? 0xFFFFFFF0u : ((active_extent + 15u) & ~15u));
}

/// Clamped active UV sampling span [0.0f, 1.0f] so right/bottom padding texels beyond
/// `active_extent` are never sampled (#675).
constexpr float ActiveUvSpan(std::uint32_t active_extent, std::uint32_t coded_extent) {
    return (active_extent == 0u || coded_extent == 0u)
               ? 0.0f
               : (active_extent >= coded_extent
                      ? 1.0f
                      : static_cast<float>(active_extent) / static_cast<float>(coded_extent));
}

/// Right/bottom crop offset relative to the macroblock-aligned coded extent (`frame_width` /
/// `frame_height`), never the 64-byte row stride (`frame_pitch`) (#675).
constexpr std::uint32_t FrameCropOffset(std::uint32_t coded_extent, std::uint32_t active_extent) {
    return coded_extent >= active_extent ? coded_extent - active_extent : 0u;
}

struct MovieFitRect {
    std::uint32_t width;
    std::uint32_t height;
    std::uint32_t left;
    std::uint32_t top;
};

/// Even-pixel alignment required for NV12 4:2:0 2x2 chroma subsampling (#675, #940).
constexpr std::uint32_t AlignEvenExtent(std::uint32_t extent) {
    return extent & ~1u;
}

/// Aspect-preserving, NV12-even-aligned destination rectangle inside `display_w x display_h`
/// for a `frame_w x frame_h` decoded video frame (#675, #940). Returns `{0, 0, 0, 0}` if any
/// input dimension is zero or if even alignment collapses an extent to zero.
constexpr MovieFitRect ComputeMovieFitRect(std::uint32_t display_w, std::uint32_t display_h,
                                           std::uint32_t frame_w, std::uint32_t frame_h) {
    if (display_w == 0u || display_h == 0u || frame_w == 0u || frame_h == 0u) {
        return {0u, 0u, 0u, 0u};
    }
    std::uint32_t fit_w = AlignEvenExtent(display_w);
    std::uint32_t fit_h = AlignEvenExtent(display_h);
    const std::uint64_t lhs = static_cast<std::uint64_t>(frame_w) * display_h;
    const std::uint64_t rhs = static_cast<std::uint64_t>(frame_h) * display_w;
    if (lhs > rhs) {
        const std::uint32_t scaled_h = AlignEvenExtent(
            static_cast<std::uint32_t>(static_cast<std::uint64_t>(display_w) * frame_h / frame_w));
        if (scaled_h < fit_h) {
            fit_h = scaled_h;
        }
    } else if (rhs > lhs) {
        const std::uint32_t scaled_w = AlignEvenExtent(
            static_cast<std::uint32_t>(static_cast<std::uint64_t>(display_h) * frame_w / frame_h));
        if (scaled_w < fit_w) {
            fit_w = scaled_w;
        }
    }
    if (fit_w == 0u || fit_h == 0u) {
        return {0u, 0u, 0u, 0u};
    }
    const std::uint32_t left = AlignEvenExtent((display_w - fit_w) / 2u);
    const std::uint32_t top = AlignEvenExtent((display_h - fit_h) / 2u);
    return {fit_w, fit_h, left, top};
}

// The movie player's conversion shader samples a frame at u = (x + 0.5) / 1920 and
// v = (y + 0.5) / 1088 with those factors as literals, so above 1080p it covers only the top-left
// 1920x1080. A shader holding both literals is a movie shader: its cache key gets the display size
// mixed in (a patched copy never meets an unpatched one in the shader cache), and its literals are
// rescaled to the display size (the scratch frame). Without BB_MOVIE_SIZE nothing changes.
std::uint64_t ShaderKey(std::uint64_t hash, const std::uint32_t* code, std::size_t words);
bool IsMovieShader(const std::uint32_t* code, std::size_t words);
// A movie shader literal at the display size; false for any other value.
bool MovieShaderConstant(std::uint32_t bits, float& patched);

// An image over a recorded frame described with the display size: the plane in the scratch
// frame, else as decoded (address, size and pitch in elements). bits: bits per element (8 luma,
// 16 chroma). True when changed.
bool Remap(std::uint64_t& address, std::uint32_t& width, std::uint32_t& height, std::uint32_t& pitch,
           std::uint32_t bits);

} // namespace BbMovie
