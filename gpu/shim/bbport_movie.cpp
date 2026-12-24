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
#include <cstdio>
#include <cstdlib>
#include <mutex>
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
std::mutex scratch_mutex;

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
            return Size{w & ~1u, h & ~1u};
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
    std::uint32_t fit_w = display_w, fit_h = display_h;
    if (lhs > rhs) {
        fit_h = std::min(
            display_h, static_cast<std::uint32_t>(std::uint64_t(display_w) * frame_h / frame_w) & ~1u);
    } else {
        fit_w = std::min(
            display_w, static_cast<std::uint32_t>(std::uint64_t(display_h) * frame_w / frame_h) & ~1u);
    }
    // Same-aspect frames fill the display canvas completely, so the GPU movie shader samples
    // the native decoded planes directly via Remap + MovieShaderConstant with zero CPU scale.
    return fit_w != display_w || fit_h != display_h;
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
    return nullptr;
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
            address = luma ? copy : copy + std::uint64_t(ScaledPitch()) * ScaledRows();
            pitch = luma ? ScaledPitch() : ScaledChromaPitch() / 2;
            return true;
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

} // namespace BbMovie
