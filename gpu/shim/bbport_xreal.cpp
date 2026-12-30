// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Polls SDL3 displays (or BB_XREAL_SIMULATE) for XREAL 2D/3D SBS transitions and updates BbSettings.
// How it fits: Called by gpu/shim/window.cpp, tests/test_stereo.cpp; coordinates with bbport_xreal.h, bbport_settings.h.
// What to read next: gpu/shim/bbport_xreal.h and gpu/shim/bbport_settings.cpp.

#include "bbport_xreal.h"
#include "bbport_settings.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>

#if defined(BB_XREAL_NO_SDL)
#define BB_XREAL_HAS_SDL 0
#elif __has_include(<SDL3/SDL.h>)
#include <SDL3/SDL.h>
#define BB_XREAL_HAS_SDL 1
#else
#define BB_XREAL_HAS_SDL 0
#endif

namespace BbXreal {

namespace {

constexpr std::int64_t kPollIntervalMs = 500;

std::int64_t NowSteadyMs() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

struct ProbeResult {
    XrealMode mode{XrealMode::Disconnected};
    std::string display_name;
    std::int32_t width{0};
    std::int32_t height{0};
};

ProbeResult ProbeDisplays() {
    if (const char* sim = std::getenv("BB_XREAL_SIMULATE"); sim && sim[0]) {
        const XrealMode sim_mode = ParseXrealSimulateEnv(sim);
        const std::int32_t w = sim_mode == XrealMode::Mode3DFullSbs
                                   ? 3840
                                   : (sim_mode == XrealMode::Mode2D ? 1920 : 0);
        const std::int32_t h = sim_mode != XrealMode::Disconnected ? 1080 : 0;
        return ProbeResult{
            .mode = sim_mode,
            .display_name = "BB_XREAL_SIMULATE",
            .width = w,
            .height = h,
        };
    }

#if BB_XREAL_HAS_SDL
    if ((SDL_WasInit(SDL_INIT_VIDEO) & SDL_INIT_VIDEO) == 0) {
        return {};
    }
    int count = 0;
    SDL_DisplayID* displays = SDL_GetDisplays(&count);
    if (!displays || count <= 0) {
        if (displays) {
            SDL_free(displays);
        }
        return {};
    }

    ProbeResult best{};
    for (int i = 0; i < count; ++i) {
        const SDL_DisplayID id = displays[i];
        const char* raw_name = SDL_GetDisplayName(id);
        const std::string_view name = raw_name ? std::string_view{raw_name} : std::string_view{};
        const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(id);
        if (!mode) {
            mode = SDL_GetDesktopDisplayMode(id);
        }
        if (!mode || mode->w <= 0 || mode->h <= 0) {
            continue;
        }
        const float density = (std::isfinite(mode->pixel_density) && mode->pixel_density > 0.0f)
                                  ? std::min(mode->pixel_density, 16.0f)
                                  : 1.0f;
        const std::int32_t pixel_w = std::max<std::int32_t>(
            mode->w, static_cast<std::int32_t>(std::lround(static_cast<double>(mode->w) * density)));
        const std::int32_t pixel_h = std::max<std::int32_t>(
            mode->h, static_cast<std::int32_t>(std::lround(static_cast<double>(mode->h) * density)));
        const XrealMode classified = ClassifyXrealDisplay(name, pixel_w, pixel_h);
        if (static_cast<int>(classified) > static_cast<int>(best.mode)) {
            best.mode = classified;
            best.display_name = std::string{name};
            best.width = pixel_w;
            best.height = pixel_h;
        }
    }
    SDL_free(displays);
    return best;
#else
    return {};
#endif
}

} // namespace

bool XrealMonitor::ApplyMode(XrealMode next_mode, std::string_view display_name,
                             std::int32_t width, std::int32_t height) {
    const XrealMode prev_mode = current_mode;
    const bool first = !initialized;
    const bool changed = !first && (next_mode != prev_mode);

    current_mode = next_mode;
    initialized = true;

    const bool connected = next_mode != XrealMode::Disconnected;
    const bool mode_3d = next_mode == XrealMode::Mode3DFullSbs;
    BbSettings::UpdateXrealStereoState(connected, mode_3d);

    if (changed || (first && connected)) {
        const int effective =
            BbSettings::Get().effective_stereo_mode.load(std::memory_order_acquire);
        if (!display_name.empty() && width > 0 && height > 0) {
            std::printf("XREAL: mode %s -> %s (%.*s %dx%d, effective stereo=%s)\n",
                        XrealModeName(prev_mode), XrealModeName(next_mode),
                        static_cast<int>(display_name.size()), display_name.data(),
                        static_cast<int>(width), static_cast<int>(height),
                        BbSettings::StereoModeName(effective));
        } else {
            std::printf("XREAL: mode %s -> %s (effective stereo=%s)\n",
                        XrealModeName(prev_mode), XrealModeName(next_mode),
                        BbSettings::StereoModeName(effective));
        }
    }
    return changed;
}

bool XrealMonitor::Poll(bool force) {
    const std::int64_t now_ms = NowSteadyMs();
    if (!force && initialized && (now_ms - last_poll_ms) < kPollIntervalMs) {
        return false;
    }
    last_poll_ms = now_ms;
    const ProbeResult probe = ProbeDisplays();
    return ApplyMode(probe.mode, probe.display_name, probe.width, probe.height);
}

XrealMonitor& GlobalMonitor() {
    static XrealMonitor monitor;
    return monitor;
}

} // namespace BbXreal
