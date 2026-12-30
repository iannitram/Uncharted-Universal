// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Ported from BilalReloaded's Uncharted PC port (gpu/shim/gow3_movie.cpp): movie frames at a patched render resolution.
// How it fits: Called by CLI/launcher/build entry points; coordinates with bbport_movie.h, ../bbgpu.h.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// Ported from BilalReloaded's Uncharted PC port (gpu/shim/gow3_movie.cpp): movie frames at a
// patched render resolution. See bbport_movie.h.
#include "bbport_movie.h"
#include "bbport_render_size.h"
#include "../bbgpu.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <mutex>
#include <string_view>
#include <system_error>
#include <unordered_map>

extern "C" void* runtime_map_guest_memory(std::uint64_t size);

namespace BbMovie {
namespace {

struct Size {
    std::uint32_t width = 0, height = 0;
};

const Size& Display() {
    static const Size size = [] {
        Size s;
        if (const char* env = std::getenv("BB_MOVIE_SIZE")) {
            if (BbRenderSizeParse::ParseResolution(env, BbRenderSizeParse::ParseMode::MovieBounds,
                                                   s.width, s.height)) {
                return s;
            }
            s = {};
        }
        if (GameResolution(s.width, s.height)) {
            return s;
        }
        return Size{};
    }();
    return size;
}

constexpr std::uint32_t Align64(std::uint32_t value) {
    return (value + 63) & ~63u;
}

// The frame buffers of the open decoders (a game cycles through a handful): base, and the layout
// packed as width | height << 16 | pitch << 32 | rows << 48; and their scratch frames.
struct Frame {
    std::atomic<std::uint64_t> base{0};
    std::atomic<std::uint64_t> layout{0};
};
std::array<Frame, 32> frames;
std::atomic<std::uint32_t> next{0};

struct Scratch {
    std::atomic<std::uint64_t> base{0};
    std::atomic<std::uint64_t> address{0};
};
std::array<Scratch, 16> scratch;
std::uint32_t scratch_evict_next = 0;
std::mutex scratch_mutex;

constexpr std::int64_t kStereoMovieTimeoutNs = 300'000'000;
std::atomic<std::int64_t> g_stereo_movie_frame_ns{0};

std::int64_t NowSteadyNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

std::uint64_t FindScratch(std::uint64_t base) {
    for (auto& entry : scratch) {
        if (entry.base.load(std::memory_order_acquire) == base) {
            return entry.address.load(std::memory_order_acquire);
        }
    }
    return 0;
}

} // namespace

bool DisplaySize(std::uint32_t& width, std::uint32_t& height) {
    width = Display().width;
    height = Display().height;
    return width != 0;
}

bool GameResolution(std::uint32_t& width, std::uint32_t& height) {
    static const Size size = [] {
        const auto automatic = bbgpu_auto_render_size();
        if (automatic.width) {
            return Size{automatic.width, automatic.height};
        }
        std::uint32_t w = 0, h = 0;
        const char* res = std::getenv("BB_GAME_RES");
        if (res &&
            BbRenderSizeParse::ParseResolution(res, BbRenderSizeParse::ParseMode::RenderBounds, w,
                                               h) &&
            (w != 1920 || h != 1080)) {
            return Size{AlignEvenExtent(w), AlignEvenExtent(h)};
        }
        return Size{};
    }();
    width = size.width;
    height = size.height;
    return width != 0;
}

std::uint32_t LinearAlignedPitch(std::uint32_t width, std::uint32_t height, std::uint32_t bits) {
    const std::uint32_t bytes_per_texel = std::max(1u, (bits + 7) / 8);
    const std::uint32_t pitch_align = std::max(8u, 64u / bytes_per_texel);
    std::uint32_t pitch = (width + pitch_align - 1) & ~(pitch_align - 1);
    const std::uint32_t slice_align = std::max(64u, 256u / bytes_per_texel);
    while ((std::uint64_t(pitch) * std::max(height, 1u)) % slice_align != 0) {
        pitch += pitch_align;
    }
    return pitch;
}

std::uint32_t ScaledPitch() {
    const Size& d = Display();
    return d.width ? LinearAlignedPitch(d.width, d.height, 8) : 0;
}

std::uint32_t ScaledRows() {
    return Align64(Display().height);
}

std::uint32_t ScaledChromaPitch() {
    const Size& d = Display();
    if (!d.width) {
        return 0;
    }
    return LinearAlignedPitch(d.width / 2, d.height / 2, 16) * 2;
}

std::uint64_t ScaledFrameBytes() {
    return std::uint64_t(ScaledPitch()) * ScaledRows() + std::uint64_t(ScaledChromaPitch()) * ScaledRows() / 2;
}

bool NeedsCpuScale(std::uint32_t display_w, std::uint32_t display_h, std::uint32_t frame_w,
                   std::uint32_t frame_h) {
    if (!display_w || !display_h || !frame_w || !frame_h) {
        return false;
    }
    if (frame_w == display_w && frame_h == display_h) {
        return false;
    }
    // Match crates/core/src/aspect.rs (NATIVE_TOLERANCE_PERCENT = 1%): a 16:9 window whose
    // render width was rounded to a 16-pixel tile (e.g. 1835x1032 -> 1840x1032, 0.29% off 16:9)
    // is still native-aspect and samples the decoded frame directly on the GPU instead of
    // triggering CPU letterboxing/pillarboxing and a 64-byte-padded ScratchFrame (#675).
    const std::uint64_t lhs = std::uint64_t(frame_w) * display_h;
    const std::uint64_t rhs = std::uint64_t(frame_h) * display_w;
    const std::uint64_t diff = lhs > rhs ? lhs - rhs : rhs - lhs;
    if (diff * 100 <= std::min(lhs, rhs)) {
        return false;
    }
    const MovieFitRect fit = ComputeMovieFitRect(display_w, display_h, frame_w, frame_h);
    if (fit.width == 0u || fit.height == 0u) {
        return false;
    }
    // Same-aspect frames fill the display canvas completely, so the GPU movie shader samples
    // the native decoded planes directly via Remap + MovieShaderConstant with zero CPU scale.
    return fit.width != display_w || fit.height != display_h;
}

void RecordFrame(std::uint64_t base, std::uint32_t width, std::uint32_t height, std::uint32_t pitch,
                 std::uint32_t rows) {
    if (!Display().width || !base) {
        return;
    }
    const std::uint64_t layout = std::uint64_t(width & 0xffff) | std::uint64_t(height & 0xffff) << 16 |
                                 std::uint64_t(pitch & 0xffff) << 32 | std::uint64_t(rows & 0xffff) << 48;
    for (auto& frame : frames) {
        if (frame.base.load(std::memory_order_acquire) == base) {
            frame.layout.store(layout, std::memory_order_release);
            return;
        }
    }
    auto& frame = frames[next.fetch_add(1, std::memory_order_relaxed) % frames.size()];
    frame.base.store(0, std::memory_order_release);
    frame.layout.store(layout, std::memory_order_release);
    frame.base.store(base, std::memory_order_release);
}

std::uint8_t* ScratchFrame(std::uint64_t base) {
    if (!Display().width || !base) {
        return nullptr;
    }
    if (const std::uint64_t address = FindScratch(base)) {
        return reinterpret_cast<std::uint8_t*>(address);
    }
    std::scoped_lock lock{scratch_mutex};
    if (const std::uint64_t address = FindScratch(base)) {
        return reinterpret_cast<std::uint8_t*>(address);
    }
    for (auto& entry : scratch) {
        if (entry.base.load(std::memory_order_acquire)) {
            continue;
        }
        const std::uint64_t bytes = ScaledFrameBytes();
        void* address = runtime_map_guest_memory(bytes);
        if (!address) {
            std::printf("Movie: no scratch frame (%llu bytes) for %#llx; movies are shown as decoded\n",
                        (unsigned long long)bytes, (unsigned long long)base);
            std::fflush(stdout);
            return nullptr;
        }
        entry.address.store(reinterpret_cast<std::uint64_t>(address), std::memory_order_release);
        entry.base.store(base, std::memory_order_release);
        std::printf("Movie: frame buffer %#llx read as %ux%u from %p\n", (unsigned long long)base,
                    Display().width, Display().height, address);
        std::fflush(stdout);
        return static_cast<std::uint8_t*>(address);
    }
    // All 16 scratch slots already hold mapped ScaledFrameBytes() regions from earlier cutscenes:
    // recycle the oldest slot in-place without mapping additional guest address space.
    auto& recycled = scratch[scratch_evict_next++ % scratch.size()];
    const std::uint64_t reused_addr = recycled.address.load(std::memory_order_acquire);
    if (reused_addr) {
        recycled.base.store(base, std::memory_order_release);
        return reinterpret_cast<std::uint8_t*>(reused_addr);
    }
    return nullptr;
}

bool HasScratchFrame(std::uint64_t base) {
    return base != 0 && FindScratch(base) != 0;
}

namespace {
// The literals of a shader made for 1920x1088 movie frames: 1/1920, 0.5/1920, 1/1088, 0.5/1088.
constexpr std::uint32_t kU = 0x3a088889, kHalfU = 0x39888889, kV = 0x3a70f0f1, kHalfV = 0x39f0f0f1;
} // namespace

bool IsMovieShader(const std::uint32_t* code, std::size_t words) {
    bool u = false, v = false;
    for (std::size_t i = 0; i < words && !(u && v); ++i) {
        u |= code[i] == kU;
        v |= code[i] == kV;
    }
    return u && v;
}

std::uint64_t ShaderKey(std::uint64_t hash, const std::uint32_t* code, std::size_t words) {
    if (!Display().width || !code) {
        return hash;
    }
    // Per thread: no lock on the draw path; one scan per shader and thread.
    thread_local std::unordered_map<std::uint64_t, std::uint64_t> keys;
    if (const auto it = keys.find(hash); it != keys.end()) {
        return it->second;
    }
    std::uint64_t key = hash;
    if (IsMovieShader(code, words)) {
        key ^= (std::uint64_t(Display().width) << 32 | Display().height) * 0x9e3779b97f4a7c15ull;
    }
    keys.emplace(hash, key);
    return key;
}

bool MovieShaderConstant(std::uint32_t bits, float& patched) {
    const Size& display = Display();
    if (!display.width) {
        return false;
    }
    // The frame is the display size now; vertically the shader keeps its 1080 / 1088 proportion.
    constexpr float kCoded1080pHeight = static_cast<float>(MacroblockAlignedExtent(1080u));
    const float width = float(display.width),
                height = float(display.height) * kCoded1080pHeight / 1080.0f;
    switch (bits) {
    case kU:
        patched = 1.0f / width;
        return true;
    case kHalfU:
        patched = 0.5f / width;
        return true;
    case kV:
        patched = 1.0f / height;
        return true;
    case kHalfV:
        patched = 0.5f / height;
        return true;
    default:
        return false;
    }
}

bool Remap(std::uint64_t& address, std::uint32_t& width, std::uint32_t& height, std::uint32_t& pitch,
           std::uint32_t bits) {
    const Size& display = Display();
    if (!display.width) {
        return false;
    }
    const bool luma = bits == 8 && width == display.width && height == display.height;
    const bool chroma = bits == 16 && width == display.width / 2 && height == display.height / 2;
    if (!luma && !chroma) {
        return false;
    }
    // The player's chroma offset: (width * align(height, 64)) & ~63, in 32 bits.
    const std::uint64_t chroma_offset = std::uint32_t(display.width * Align64(display.height)) & ~63u;
    for (auto& frame : frames) {
        const std::uint64_t base = frame.base.load(std::memory_order_acquire);
        if (!base || address != (luma ? base : base + chroma_offset)) {
            continue;
        }
        if (const std::uint64_t copy = FindScratch(base)) {
            if (g_stereo_movie_frame_ns.load(std::memory_order_relaxed) > 0) {
                g_stereo_movie_frame_ns.store(NowSteadyNs(), std::memory_order_relaxed);
            }
            address = luma ? copy : copy + std::uint64_t(ScaledPitch()) * ScaledRows();
            pitch = luma ? ScaledPitch() : ScaledChromaPitch() / 2;
            return true;
        }
        if (g_stereo_movie_frame_ns.load(std::memory_order_relaxed) > 0) {
            g_stereo_movie_frame_ns.store(NowSteadyNs(), std::memory_order_relaxed);
        }
        const std::uint64_t layout = frame.layout.load(std::memory_order_acquire);
        const std::uint32_t w = layout & 0xffff, h = (layout >> 16) & 0xffff;
        const std::uint32_t p = (layout >> 32) & 0xffff, rows = (layout >> 48) & 0xffff;
        if (luma) {
            width = w;
            height = h;
            pitch = p;
        } else {
            address = base + std::uint64_t(p) * rows;
            width = w / 2;
            height = h / 2;
            pitch = p / 2;
        }
        return true;
    }
    return false;
}

namespace {

std::string NormalizeToken(const char* raw) {
    if (!raw) {
        return {};
    }
    std::string_view view(raw);
    while (!view.empty() && std::isspace(static_cast<unsigned char>(view.front()))) {
        view.remove_prefix(1);
    }
    while (!view.empty() && std::isspace(static_cast<unsigned char>(view.back()))) {
        view.remove_suffix(1);
    }
    std::string out;
    out.reserve(view.size());
    for (const char ch : view) {
        out.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(ch))));
    }
    return out;
}

inline int ComputePixelDepthQ8(const std::uint8_t* y_row, int max_x, int sx, int v_prior_q8) {
    const int sm2 = sx >= 2 ? sx - 2 : 0;
    const int sp2 = (sx + 2 <= max_x) ? sx + 2 : max_x;
    const int y_smooth = (static_cast<int>(y_row[sm2]) + 2 * static_cast<int>(y_row[sx]) +
                          static_cast<int>(y_row[sp2]) + 2) >>
                         2;
    int luma_q8 = ((y_smooth - 16) * 255) / 219;
    if (luma_q8 < 0) {
        luma_q8 = 0;
    } else if (luma_q8 > 255) {
        luma_q8 = 255;
    }
    // Weighted blend: 65% vertical depth prior + 35% video-range luma prior.
    return (166 * v_prior_q8 + 90 * luma_q8 + 128) >> 8;
}

inline std::uint8_t SampleRowBilinearQ8(const std::uint8_t* row, int max_x, int pos_q8) {
    const int max_q8 = max_x << 8;
    if (pos_q8 <= 0) {
        return row[0];
    }
    if (pos_q8 >= max_q8) {
        return row[max_x];
    }
    const int x0 = pos_q8 >> 8;
    const int frac = pos_q8 & 255;
    const int v0 = row[x0];
    const int v1 = row[x0 + 1];
    return static_cast<std::uint8_t>((v0 * (256 - frac) + v1 * frac + 128) >> 8);
}

inline void SampleChromaRowBilinearQ8(const std::uint8_t* row, int max_cx, int pos_q8,
                                      std::uint8_t& out_u, std::uint8_t& out_v) {
    const int max_q8 = max_cx << 8;
    if (pos_q8 <= 0) {
        out_u = row[0];
        out_v = row[1];
        return;
    }
    if (pos_q8 >= max_q8) {
        const int idx = max_cx * 2;
        out_u = row[idx];
        out_v = row[idx + 1];
        return;
    }
    const int x0 = pos_q8 >> 8;
    const int frac = pos_q8 & 255;
    const int inv = 256 - frac;
    const int idx0 = x0 * 2;
    const int idx1 = idx0 + 2;
    out_u = static_cast<std::uint8_t>((row[idx0] * inv + row[idx1] * frac + 128) >> 8);
    out_v = static_cast<std::uint8_t>((row[idx0 + 1] * inv + row[idx1 + 1] * frac + 128) >> 8);
}

inline int ClampInt(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

} // namespace

float ParseMovieStereoDepth(const char* raw) {
    if (!raw || !*raw) {
        return kDefaultMovieStereoDepth;
    }
    while (*raw && std::isspace(static_cast<unsigned char>(*raw))) {
        ++raw;
    }
    if (!*raw) {
        return kDefaultMovieStereoDepth;
    }
    char* end = nullptr;
    const float parsed = std::strtof(raw, &end);
    if (end == raw || !std::isfinite(parsed)) {
        return kDefaultMovieStereoDepth;
    }
    while (*end && std::isspace(static_cast<unsigned char>(*end))) {
        ++end;
    }
    if (*end != '\0') {
        return kDefaultMovieStereoDepth;
    }
    return std::clamp(parsed, 0.0f, 0.05f);
}

float MovieStereoDepth() {
    static const float depth = ParseMovieStereoDepth(std::getenv("BB_MOVIE_3D_DEPTH"));
    return depth;
}

bool ParseMovieStereoModeOverride(const char* raw, MovieStereoMode& out) {
    const std::string token = NormalizeToken(raw);
    if (token.empty()) {
        return false;
    }
    if (token == "0" || token == "off" || token == "2d" || token == "mono") {
        out = MovieStereoMode::Mono2D;
        return true;
    }
    if (token == "2" || token == "sbs" || token == "half" || token == "half-sbs" ||
        token == "half_sbs" || token == "halfsbs") {
        out = MovieStereoMode::HalfSbs;
        return true;
    }
    if (token == "5" || token == "full" || token == "full-sbs" || token == "full_sbs" ||
        token == "fullsbs") {
        out = MovieStereoMode::FullSbs;
        return true;
    }
    return false;
}

bool ConvertNv12ToSbs(const std::uint8_t* src_y, int src_y_stride,
                      const std::uint8_t* src_uv, int src_uv_stride,
                      std::uint32_t src_w, std::uint32_t src_h,
                      std::uint8_t* dst_y, int dst_y_stride,
                      std::uint8_t* dst_uv, int dst_uv_stride,
                      MovieStereoMode mode, float depth, std::uint32_t max_dst_width) {
    if (!src_y || !src_uv || !dst_y || !dst_uv || src_w == 0u || src_h == 0u ||
        src_w > 32768u || src_h > 32768u) {
        return false;
    }
    if (src_y_stride <= 0 || src_uv_stride <= 0 || dst_y_stride <= 0 || dst_uv_stride <= 0) {
        return false;
    }
    const MovieStereoOutput out = ComputeMovieStereoOutput(src_w, src_h, mode, max_dst_width);
    if (!out.IsValid()) {
        return false;
    }
    const std::uint32_t src_uv_row_bytes = AlignEvenExtent(src_w);
    const std::uint32_t dst_uv_row_bytes = AlignEvenExtent(out.width);
    if (static_cast<std::uint32_t>(src_y_stride) < src_w ||
        static_cast<std::uint32_t>(src_uv_stride) < src_uv_row_bytes ||
        static_cast<std::uint32_t>(dst_y_stride) < out.width ||
        static_cast<std::uint32_t>(dst_uv_stride) < dst_uv_row_bytes) {
        return false;
    }

    if (mode == MovieStereoMode::Mono2D) {
        const std::uint32_t src_ch = src_h / 2u;
        for (std::uint32_t y = 0; y < src_h; ++y) {
            std::memcpy(dst_y + static_cast<std::size_t>(y) * dst_y_stride,
                        src_y + static_cast<std::size_t>(y) * src_y_stride, src_w);
        }
        for (std::uint32_t cy = 0; cy < src_ch; ++cy) {
            std::memcpy(dst_uv + static_cast<std::size_t>(cy) * dst_uv_stride,
                        src_uv + static_cast<std::size_t>(cy) * src_uv_stride, src_uv_row_bytes);
        }
        return true;
    }

    const float clamped_depth = std::isfinite(depth) ? std::clamp(depth, 0.0f, 0.05f) : 0.0f;
    // Total peak-to-peak disparity in Q8 source pixels.
    const int max_shift_q8 =
        static_cast<int>(clamped_depth * static_cast<float>(src_w) * 256.0f + 0.5f);

    const std::uint32_t eye_w = out.half_width;
    const std::uint32_t out_h = out.height;
    const int src_wi = static_cast<int>(src_w);
    const int eye_wi = static_cast<int>(eye_w);
    const int max_x = src_wi > 1 ? src_wi - 1 : 0;
    const int max_y_idx = out_h > 1u ? static_cast<int>(out_h - 1u) : 1;

    // Luma plane: left eye in [0, eye_w), right eye in [eye_w, 2 * eye_w).
    for (std::uint32_t y = 0; y < out_h; ++y) {
        const int v_prior_q8 = out_h > 1u ? static_cast<int>((y * 255u) / static_cast<std::uint32_t>(max_y_idx)) : 128;
        const std::uint8_t* sy_row = src_y + static_cast<std::size_t>(y) * src_y_stride;
        std::uint8_t* dy_left = dst_y + static_cast<std::size_t>(y) * dst_y_stride;
        std::uint8_t* dy_right = dy_left + eye_w;
        for (int ex = 0; ex < eye_wi; ++ex) {
            const std::int64_t num =
                static_cast<std::int64_t>(2 * ex + 1) * static_cast<std::int64_t>(src_wi) * 128;
            const int base_q8 = ClampInt(static_cast<int>(num / eye_wi) - 128, 0, max_x << 8);
            const int sx = ClampInt((base_q8 + 128) >> 8, 0, max_x);
            const int depth_q8 = ComputePixelDepthQ8(sy_row, max_x, sx, v_prior_q8);
            // Center convergence plane at mid-depth (128); orthoscopic crossed disparity shifts
            // near foreground (depth > 128) right for the left eye and left for the right eye.
            const int half_disp_q8 = ((depth_q8 - 128) * max_shift_q8) / 512;
            dy_left[ex] = SampleRowBilinearQ8(sy_row, max_x, base_q8 - half_disp_q8);
            dy_right[ex] = SampleRowBilinearQ8(sy_row, max_x, base_q8 + half_disp_q8);
        }
    }

    // Interleaved NV12 chroma (UV) plane: left eye in [0, eye_w), right eye in [eye_w, 2 * eye_w).
    const std::uint32_t out_ch = out_h / 2u;
    const std::uint32_t src_cw = src_w / 2u;
    const std::uint32_t eye_cw = eye_w / 2u;
    if (src_cw == 0u || eye_cw == 0u) {
        return true;
    }
    const int src_cwi = static_cast<int>(src_cw);
    const int eye_cwi = static_cast<int>(eye_cw);
    const int max_cx = src_cwi > 1 ? src_cwi - 1 : 0;

    for (std::uint32_t cy = 0; cy < out_ch; ++cy) {
        const std::uint32_t ly = cy * 2u;
        const int v_prior_q8 =
            out_h > 1u ? static_cast<int>((ly * 255u) / static_cast<std::uint32_t>(max_y_idx)) : 128;
        const std::uint8_t* sy_row = src_y + static_cast<std::size_t>(ly) * src_y_stride;
        const std::uint8_t* suv_row = src_uv + static_cast<std::size_t>(cy) * src_uv_stride;
        std::uint8_t* duv_left = dst_uv + static_cast<std::size_t>(cy) * dst_uv_stride;
        std::uint8_t* duv_right = duv_left + eye_w;
        for (int cx = 0; cx < eye_cwi; ++cx) {
            const std::int64_t num =
                static_cast<std::int64_t>(2 * cx + 1) * static_cast<std::int64_t>(src_cwi) * 128;
            const int base_cq8 = ClampInt(static_cast<int>(num / eye_cwi) - 128, 0, max_cx << 8);
            const int sx = ClampInt((base_cq8 + 64) >> 7, 0, max_x);
            const int depth_q8 = ComputePixelDepthQ8(sy_row, max_x, sx, v_prior_q8);
            const int half_cdisp_q8 = (((depth_q8 - 128) * max_shift_q8) / 512) / 2;
            std::uint8_t lu = 128, lv = 128, ru = 128, rv = 128;
            SampleChromaRowBilinearQ8(suv_row, max_cx, base_cq8 - half_cdisp_q8, lu, lv);
            SampleChromaRowBilinearQ8(suv_row, max_cx, base_cq8 + half_cdisp_q8, ru, rv);
            const int out_idx = cx * 2;
            duv_left[out_idx] = lu;
            duv_left[out_idx + 1] = lv;
            duv_right[out_idx] = ru;
            duv_right[out_idx + 1] = rv;
        }
    }

    return true;
}

bool MovieStereoSwitcher::Update(int raw_stereo_mode, std::uint64_t generation,
                                 bool log_transition) {
    const MovieStereoMode next = MovieStereoFromSetting(raw_stereo_mode);
    if (initialized && generation == last_generation && next == active_mode) {
        return false;
    }
    initialized = true;
    last_generation = generation;
    if (next == active_mode) {
        return false;
    }
    const MovieStereoMode prev = active_mode;
    active_mode = next;
    if (log_transition) {
        std::printf("Movie 3D: switched %s -> %s live\n", MovieStereoModeName(prev),
                    MovieStereoModeName(next));
        std::fflush(stdout);
    }
    return true;
}

bool MovieStereoSwitcher::UpdateWithOverride(const char* env_override, int raw_stereo_mode,
                                             std::uint64_t generation, bool log_transition) {
    MovieStereoMode override_mode = MovieStereoMode::Mono2D;
    if (ParseMovieStereoModeOverride(env_override, override_mode)) {
        const int override_raw = override_mode == MovieStereoMode::HalfSbs
                                     ? 2
                                     : (override_mode == MovieStereoMode::FullSbs ? 5 : 0);
        return Update(override_raw, generation, log_transition);
    }
    return Update(raw_stereo_mode, generation, log_transition);
}

std::string BuildStereoMovieSidecarPath(const std::string& movie_path, MovieStereoMode mode) {
    if (movie_path.empty() || mode == MovieStereoMode::Mono2D) {
        return {};
    }
    const std::string_view suffix = mode == MovieStereoMode::HalfSbs ? "_sbs" : "_fullsbs";
    const std::size_t last_sep = movie_path.find_last_of("/\\");
    const std::size_t name_start = (last_sep == std::string::npos) ? 0u : (last_sep + 1u);
    const std::size_t last_dot = movie_path.find_last_of('.');
    const bool has_ext = (last_dot != std::string::npos) && (last_dot > name_start);
    const std::size_t ext_pos = has_ext ? last_dot : movie_path.size();
    const std::string_view stem(movie_path.data() + name_start, ext_pos - name_start);
    if (stem.empty()) {
        return {};
    }
    if (stem.size() >= suffix.size() &&
        stem.substr(stem.size() - suffix.size()) == suffix) {
        return movie_path;
    }
    std::string result;
    result.reserve(movie_path.size() + suffix.size());
    result.append(movie_path, 0u, ext_pos);
    result.append(suffix);
    result.append(movie_path, ext_pos, std::string::npos);
    return result;
}

std::string ResolveStereoMovieSidecarPath(const std::string& movie_path, MovieStereoMode mode) {
    const std::string candidate = BuildStereoMovieSidecarPath(movie_path, mode);
    if (candidate.empty()) {
        return {};
    }
    std::error_code ec;
    if (std::filesystem::is_regular_file(candidate, ec) && !ec) {
        return candidate;
    }
    return {};
}

void NoteStereoMovieFrame(bool active) {
    g_stereo_movie_frame_ns.store(active ? NowSteadyNs() : 0, std::memory_order_release);
}

bool IsStereoMovieFrameActive() {
    const std::int64_t last_ns = g_stereo_movie_frame_ns.load(std::memory_order_acquire);
    if (last_ns <= 0) {
        return false;
    }
    const std::int64_t now_ns = NowSteadyNs();
    return now_ns >= last_ns && (now_ns - last_ns) < kStereoMovieTimeoutNs;
}

} // namespace BbMovie
