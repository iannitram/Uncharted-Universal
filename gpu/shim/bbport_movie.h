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
#include <string>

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
/// True when a scratch frame has already been allocated for `base` (does not allocate).
bool HasScratchFrame(std::uint64_t base);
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

/// Stereoscopic movie output mode (independent of bbport_settings.h so movie helpers and
/// standalone tests compile without pulling in the full settings header).
enum class MovieStereoMode : int {
    Mono2D = 0,
    HalfSbs = 1,
    FullSbs = 2,
};

/// Maps a raw `BbSettings::StereoMode` integer to `MovieStereoMode`:
///   2 (StereoSideBySide)     -> HalfSbs
///   5 (StereoFullSideBySide) -> FullSbs
///   all other values         -> Mono2D
constexpr MovieStereoMode MovieStereoFromSetting(int raw_stereo_mode) {
    switch (raw_stereo_mode) {
    case 2:
        return MovieStereoMode::HalfSbs;
    case 5:
        return MovieStereoMode::FullSbs;
    default:
        return MovieStereoMode::Mono2D;
    }
}

/// Human-readable mode label used in live mode-switch logs.
constexpr const char* MovieStereoModeName(MovieStereoMode mode) {
    switch (mode) {
    case MovieStereoMode::HalfSbs:
        return "Half SBS";
    case MovieStereoMode::FullSbs:
        return "Full SBS";
    default:
        return "2D";
    }
}

/// Target dimensions for a movie frame converted to `mode`.
/// - `Mono2D`: original `(src_w, src_h)` untouched (`half_width == src_w`).
/// - `HalfSbs`: `(2 * eye_w, even(src_h))` where `eye_w = even(src_w / 2)` so left and right
///   NV12 eye planes never share a 2x2 chroma pair across the center seam.
/// - `FullSbs`: `(2 * eye_w, even(src_h))` where `eye_w = even(src_w)` (clamped if
///   `max_width != 0` so `2 * eye_w <= max_width`).
struct MovieStereoOutput {
    MovieStereoMode mode = MovieStereoMode::Mono2D;
    std::uint32_t width = 0;
    std::uint32_t height = 0;
    std::uint32_t half_width = 0;

    constexpr bool IsValid() const {
        return width != 0u && height != 0u && half_width != 0u;
    }
};

constexpr MovieStereoOutput ComputeMovieStereoOutput(std::uint32_t src_w, std::uint32_t src_h,
                                                     MovieStereoMode mode,
                                                     std::uint32_t max_width = 0u) {
    if (src_w == 0u || src_h == 0u) {
        return {mode, 0u, 0u, 0u};
    }
    if (mode == MovieStereoMode::Mono2D) {
        return {MovieStereoMode::Mono2D, src_w, src_h, src_w};
    }
    const std::uint32_t height = AlignEvenExtent(src_h);
    if (height == 0u) {
        return {mode, 0u, 0u, 0u};
    }
    std::uint32_t eye_w = 0u;
    if (mode == MovieStereoMode::HalfSbs) {
        eye_w = AlignEvenExtent(src_w / 2u);
    } else {
        constexpr std::uint32_t kMaxEyeWidth = 0x7FFFFFFEu;
        eye_w = AlignEvenExtent(src_w > kMaxEyeWidth ? kMaxEyeWidth : src_w);
        if (max_width != 0u && static_cast<std::uint64_t>(eye_w) * 2u > max_width) {
            eye_w = AlignEvenExtent(max_width / 2u);
        }
    }
    if (eye_w == 0u) {
        return {mode, 0u, 0u, 0u};
    }
    return {mode, eye_w * 2u, height, eye_w};
}

/// Default horizontal stereo disparity fraction (relative to source width) when
/// `BB_MOVIE_3D_DEPTH` is unset (~15 px total depth range at 1920 px wide).
inline constexpr float kDefaultMovieStereoDepth = 0.008f;

/// Parses a normalized stereo depth fraction in [0.0, 0.05] (clamped).
/// Invalid/empty input returns `kDefaultMovieStereoDepth`.
float ParseMovieStereoDepth(const char* raw);

/// Active movie stereo depth factor read from `BB_MOVIE_3D_DEPTH` (cached on first call).
float MovieStereoDepth();

/// Parses an optional `BB_MOVIE_STEREO_MODE` env override string into `out`.
/// Accepts "0"/"off"/"2d"/"mono", "2"/"sbs"/"half"/"half-sbs"/"half_sbs",
/// "5"/"full"/"full-sbs"/"full_sbs" (case-insensitive). Returns false if null/empty/unknown.
bool ParseMovieStereoModeOverride(const char* raw, MovieStereoMode& out);

/// Converts a 2D NV12 frame into an NV12 Half-SBS or Full-SBS frame using depth-cued horizontal
/// stereo parallax (vertical depth prior + smoothed luma prior) with edge clamping so there are
/// zero black border bands or out-of-bounds reads.
/// When `mode == MovieStereoMode::Mono2D`, copies luma and chroma verbatim without alteration.
/// `max_dst_width` optionally clamps Full-SBS output width (matching `ComputeMovieStereoOutput`).
/// Returns false on null pointers, insufficient strides, or degenerate dimensions.
bool ConvertNv12ToSbs(const std::uint8_t* src_y, int src_y_stride,
                      const std::uint8_t* src_uv, int src_uv_stride,
                      std::uint32_t src_w, std::uint32_t src_h,
                      std::uint8_t* dst_y, int dst_y_stride,
                      std::uint8_t* dst_uv, int dst_uv_stride,
                      MovieStereoMode mode,
                      float depth = kDefaultMovieStereoDepth,
                      std::uint32_t max_dst_width = 0u);

/// Tracks live mid-movie 2D <-> Half-SBS <-> Full-SBS mode transitions without decoder reset.
struct MovieStereoSwitcher {
    MovieStereoMode active_mode = MovieStereoMode::Mono2D;
    std::uint64_t last_generation = 0;
    bool initialized = false;

    /// Updates `active_mode` from a raw `BbSettings::StereoMode` value and generation counter.
    /// Returns true when the effective `MovieStereoMode` changed on this frame.
    /// Logs a single line (`"Movie 3D: switched <prev> -> <next> live"`) when `log_transition` is true.
    bool Update(int raw_stereo_mode, std::uint64_t generation, bool log_transition = true);

    /// Same as `Update`, except a valid `env_override` (e.g. `BB_MOVIE_STEREO_MODE`) takes priority.
    bool UpdateWithOverride(const char* env_override, int raw_stereo_mode, std::uint64_t generation,
                            bool log_transition = true);
};

/// Pure path builder for optional pre-converted stereo sidecar movies (zero filesystem access).
/// Returns `<dir><stem>_sbs<ext>` for HalfSbs, `<dir><stem>_fullsbs<ext>` for FullSbs,
/// or empty string for Mono2D / empty input. Idempotent if the stem already ends with that suffix.
std::string BuildStereoMovieSidecarPath(const std::string& movie_path, MovieStereoMode mode);

/// Resolves an optional pre-converted stereo sidecar movie if present on disk; otherwise returns
/// empty string so the caller falls back cleanly to real-time 2D->3D conversion.
std::string ResolveStereoMovieSidecarPath(const std::string& movie_path, MovieStereoMode mode);

/// Marks whether `Videodec2` just emitted a pre-composed side-by-side stereo movie frame (`active = true`)
/// or switched to 2D / reset / closed (`active = false`), so `Vulkan::Presenter` splits `[0, W/2)` and
/// `[W/2, W)` across the left and right eyes instead of quad-splitting `[L|R | L|R]`.
void NoteStereoMovieFrame(bool active);

/// True while a pre-composed side-by-side stereo movie frame is actively being decoded/sampled
/// (within the 300 ms movie frame window matching `BbVideoPacing::MovieTimeoutNs`).
bool IsStereoMovieFrameActive();

} // namespace BbMovie
