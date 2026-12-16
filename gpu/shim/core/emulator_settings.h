// Teaching guide — What it does: bbport: shadPS4 settings used by the video core, read once from BB_* environment variables (defaults match shadPS4)...
// How it fits: Called by gpu/bbnet/bbnet_glue.cpp, gpu/shim/core/libraries/libs.h; coordinates with algorithm, atomic.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: shadPS4 settings used by the video core, read once from BB_* environment
// variables (defaults match shadPS4 except the pipeline cache, which is on).
#pragma once
#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <string>
#if __has_include("common/types.h")
#include "common/types.h"
#else
#include <cstdint>
using s32 = std::int32_t;
using u32 = std::uint32_t;
#endif

u32 BbDisplayRefreshHz(); // bbgpu.cpp: primary display refresh rate, 60 when unknown

enum GpuReadbacksMode : int { Disabled, Relaxed, Precise };

class EmulatorSettingsImpl {
public:
    static EmulatorSettingsImpl* GetInstance() { static EmulatorSettingsImpl s; return &s; }
    static bool Flag(const char* name, bool fallback) {
        const char* v = std::getenv(name);
        return v ? (v[0] == '1' || v[0] == 'y' || v[0] == 't') : fallback;
    }
    static long Number(const char* name, long fallback) {
        const char* v = std::getenv(name);
        return v && v[0] ? std::strtol(v, nullptr, 10) : fallback;
    }
    s32 GetGpuId() { static const auto value = s32(Number("BB_GPU_ID", -1)); return value; }
    u32 GetInternalScreenWidth() { static const auto value = u32(Number("BB_INTERNAL_WIDTH", 1920)); return value; }
    u32 GetInternalScreenHeight() { static const auto value = u32(Number("BB_INTERNAL_HEIGHT", 1080)); return value; }
    std::string GetPresentMode() { const char* v = std::getenv("BB_PRESENT_MODE"); return v ? v : "Mailbox"; }
    int GetRcasAttenuation() { static const auto value = int(Number("BB_RCAS_ATTENUATION", 250)); return value; }
    // bbport: Relaxed by default: without readbacks FaceGen reads stale GPU-written vertices
    // (vertex explosions); in Hunter's Nightmare it costs no measurable frame rate.
    u32 GetReadbacksMode() { static const auto value = u32(Number("BB_READBACKS", GpuReadbacksMode::Relaxed)); return value; }
    void SetFrameTiming(long vblank_hz, long fps_limit) {
        configured_vblank_hz.store(vblank_hz, std::memory_order_relaxed);
        configured_fps_limit.store(fps_limit, std::memory_order_relaxed);
    }
    // bbport: BB_VBLANK_HZ=0 (uncapped presets): vblank runs at 480 Hz so a finished frame is
    // shown within ~2 ms instead of waiting for the next display-rate vblank (below the display
    // rate frames alternated 10/20 ms at 100 Hz: judder), and GetFrameLimit() caps the rate at
    // the display refresh, at most 120 (above ~120 FPS movement timing breaks: running slows).
    // An explicit BB_VBLANK_HZ is used as given, without a limit (measurements).
    u32 GetVblankFrequency() {
        const long configured = configured_vblank_hz.load(std::memory_order_relaxed);
        const long fallback = configured >= 0 ? configured : 60;
        const long hz = Number("BB_VBLANK_HZ", fallback);
        return hz > 0 ? u32(hz) : 480u;
    }
    /// Frames per second the present thread lets through; 0 = no limit. BB_FPS_LIMIT overrides.
    u32 GetFrameLimit() {
        const long configured_limit = configured_fps_limit.load(std::memory_order_relaxed);
        const long limit_fallback = configured_limit >= -1 ? configured_limit : -1;
        const long limit = Number("BB_FPS_LIMIT", limit_fallback);
        if (limit >= 0) return u32(limit);
        const long configured_vblank = configured_vblank_hz.load(std::memory_order_relaxed);
        const long vblank_fallback = configured_vblank >= 0 ? configured_vblank : 60;
        return Number("BB_VBLANK_HZ", vblank_fallback) > 0 ? 0u : std::min<u32>(BbDisplayRefreshHz(), 120);
    }
    bool IsCopyGpuBuffers() { static const auto value = Flag("BB_COPY_GPU_BUFFERS", false); return value; }
    bool IsDirectMemoryAccessEnabled() { static const auto value = Flag("BB_DIRECT_MEMORY_ACCESS", false); return value; }
    bool IsDumpShaders() { static const auto value = Flag("BB_DUMP_SHADERS", false); return value; }
    bool IsFsrEnabled() { static const auto value = Flag("BB_FSR1", false); return value; }
    bool IsHdrAllowed() { static const auto value = Flag("BB_HDR", false); return value; }
    bool IsNullGPU() { static const auto value = Flag("BB_NULL_GPU", false); return value; }
    bool IsPatchShaders() { return false; }
    bool IsPipelineCacheArchived() { return false; }
    bool IsPipelineCacheEnabled() { static const auto value = Flag("BB_PIPELINE_CACHE", true); return value; }
    bool IsRcasEnabled() { static const auto value = Flag("BB_RCAS", true); return value; }
    bool IsReadbackLinearImagesEnabled() { static const auto value = Flag("BB_READBACK_LINEAR", false); return value; }
    bool IsRenderdocEnabled() { return false; }
    bool IsShaderCollect() { return false; }
    bool IsUserfaultfdTracking() { return false; }
    bool IsVkCrashDiagnosticEnabled() { return false; }
    bool IsVkGuestMarkersEnabled() { static const auto value = Flag("BB_VK_MARKERS", false); return value; }
    bool IsVkHostMarkersEnabled() { static const auto value = Flag("BB_VK_MARKERS", false); return value; }
    bool IsVkValidationCoreEnabled() { return true; }
    bool IsVkValidationEnabled() { static const auto value = Flag("BB_VK_VALIDATION", false); return value; }
    bool IsVkValidationGpuEnabled() { return false; }
    bool IsVkValidationSyncEnabled() { static const auto value = Flag("BB_VK_VALIDATION_SYNC", false); return value; }
    // bbport co-op: online play through a shadNet server (BB_ONLINE=1, set by the launcher).
    static std::string Text(const char* name, const char* fallback) {
        const char* v = std::getenv(name);
        return v && v[0] ? v : fallback;
    }
    bool IsConnectedToNetwork() { static const auto value = Flag("BB_ONLINE", false); return value; }
    bool IsShadNetEnabled() { return IsConnectedToNetwork() && !shadnet_session_disabled.load(); }
    void SetShadNetSessionDisabled(bool v) { shadnet_session_disabled.store(v); }
    std::string GetShadNetServer() { return Text("BB_SHADNET_SERVER", "127.0.0.1:31313"); }
    std::string GetShadNetWebApiServer() { return Text("BB_SHADNET_WEBAPI", "http://127.0.0.1:31315"); }
    bool IsUPnPEnabled() { static const auto value = Flag("BB_UPNP", true); return value; }

private:
    std::atomic<bool> shadnet_session_disabled{false};
    std::atomic<long> configured_vblank_hz{-1};
    std::atomic<long> configured_fps_limit{-2};
};
#define EmulatorSettings (*EmulatorSettingsImpl::GetInstance())
