// Teaching guide — What it does: Bitmask of runtime shader/pipeline feature flags that affect translated SPIR-V or pipeline keys.
// How it fits: Called by gpu/shim/bbport_core_boundary.h, tests/test_shader_preload.cpp; coordinates with array, atomic.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <array>
#include <atomic>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>

#include "bbport_shader_env.h"
#include "common/serdes.h"
#include "common/types.h"

namespace BbShaderPreload {

/// Bitmask of runtime shader/pipeline feature flags that affect translated SPIR-V or pipeline keys.
namespace FeatureFlag {
inline constexpr u64 SafeShaders = 1ull << 0;
inline constexpr u64 NanGuard = 1ull << 1;
inline constexpr u64 EffectLoopClamp = 1ull << 2;
inline constexpr u64 InterpIntFix = 1ull << 3;
inline constexpr u64 MultiwaveLdsBarriers = 1ull << 4;
inline constexpr u64 ScopeSplitBarrier = 1ull << 5;
inline constexpr u64 LdsBarrierRegions = 1ull << 6;
inline constexpr u64 WaveBufferBarriers = 1ull << 7;
inline constexpr u64 LdsBounds = 1ull << 8;
inline constexpr u64 NanGuardClampInf = 1ull << 9;
inline constexpr u64 FocusFix = 1ull << 10;
} // namespace FeatureFlag

/// Reads the current shader-affecting feature flags from environment toggles.
/// Uses inline ASCII-whitespace trimming matching `BbShaderEnv::ParseBoolToggle` and
/// `BbShaderEnv::ParseExactOneToggle` so cache keys agree with recompiler passes even on
/// empty/whitespace-padded env values while remaining buildable against minimal header stubs.
inline u64 CurrentFeatureFlags() {
    auto trim_ws = [](std::string_view sv) {
        while (!sv.empty() &&
               (sv.front() == ' ' || sv.front() == '\t' || sv.front() == '\r' || sv.front() == '\n')) {
            sv.remove_prefix(1);
        }
        while (!sv.empty() &&
               (sv.back() == ' ' || sv.back() == '\t' || sv.back() == '\r' || sv.back() == '\n')) {
            sv.remove_suffix(1);
        }
        return sv;
    };
    auto flag_on = [&](const char* name, bool default_val) {
        if (const char* env = std::getenv(name)) {
            const std::string_view trimmed = trim_ws(env);
            return trimmed.empty() ? default_val : (trimmed != "0");
        }
        return default_val;
    };
    auto flag_is_one = [&](const char* name) {
        if (const char* env = std::getenv(name)) {
            return trim_ws(env) == "1";
        }
        return false;
    };
    auto hash_list_on = [](const char* name) {
        constexpr std::array<u64, 1> kNonEmptyDefault{2ull};
        return !BbShaderEnv::ParseShaderHashEnv(name, kNonEmptyDefault).empty();
    };
    u64 flags = 0;
    if (flag_on(BbShaderEnv::SafeShaders, false)) {
        flags |= FeatureFlag::SafeShaders;
    }
    const int nan_mode = BbShaderEnv::ParseEnvNanGuardMode();
    if (nan_mode != 0) {
        flags |= FeatureFlag::NanGuard;
    }
    if (nan_mode == 2) {
        flags |= FeatureFlag::NanGuardClampInf;
    }
    if (flag_on(BbShaderEnv::EffectLoopClamp, true)) {
        flags |= FeatureFlag::EffectLoopClamp;
    }
    if (flag_on(BbShaderEnv::InterpIntFix, false)) {
        flags |= FeatureFlag::InterpIntFix;
    }
    if (hash_list_on(BbShaderEnv::LdsBarriersMultiwave)) {
        flags |= FeatureFlag::MultiwaveLdsBarriers;
    }
    if (flag_on(BbShaderEnv::ScopeSplitBarrier, true)) {
        flags |= FeatureFlag::ScopeSplitBarrier;
    }
    if (hash_list_on(BbShaderEnv::LdsBarrierRegions)) {
        flags |= FeatureFlag::LdsBarrierRegions;
    }
    if (flag_is_one(BbShaderEnv::WaveBufferBarriers)) {
        flags |= FeatureFlag::WaveBufferBarriers;
    }
    if (flag_on(BbShaderEnv::LdsBounds, true)) {
        flags |= FeatureFlag::LdsBounds;
    }
    if (flag_on(BbShaderEnv::FocusFix, true)) {
        flags |= FeatureFlag::FocusFix;
    }
    return flags;
}

/// Full cache compatibility identity stored beside the shader profile.
struct CacheIdentity {
    static constexpr u32 Magic = 0x42425043u; // "BBPC"
    static constexpr u32 FormatVersion = 1u;

    u32 meta_version{};
    u32 binary_version{};
    u32 pipeline_key_version{};
    u32 vendor_id{};
    u32 device_id{};
    u32 driver_id{};
    u32 driver_version{};
    std::array<u8, 16> pipeline_cache_uuid{};
    u64 feature_flags{};
    std::string game_serial{};
    std::string app_ver{};

    bool operator==(const CacheIdentity& other) const = default;

    /// True when this identity is GPU/driver-independent (hub-prepared portable shader bundle).
    bool IsPortable() const noexcept {
        if (vendor_id != 0 || device_id != 0 || driver_id != 0 || driver_version != 0) {
            return false;
        }
        for (u8 b : pipeline_cache_uuid) {
            if (b != 0) {
                return false;
            }
        }
        return true;
    }

    /// Returns true if `other` matches all GPU-independent fields (shader/meta/key versions,
    /// game serial/revision, and shader feature flags) so hub-prepared shader translations can
    /// pre-warm across different GPUs/drivers (#905).
    bool MatchesPortable(const CacheIdentity& other, std::string& reason) const {
        if (meta_version != other.meta_version || binary_version != other.binary_version ||
            pipeline_key_version != other.pipeline_key_version) {
            reason = "translated shader/pipeline version changed";
            return false;
        }
        if (game_serial != other.game_serial || app_ver != other.app_ver) {
            reason = "game serial or revision changed";
            return false;
        }
        if (feature_flags != other.feature_flags) {
            reason = "shader feature flags changed";
            return false;
        }
        reason.clear();
        return true;
    }

    /// Returns true if `other` is compatible with `this`, or sets `reason` on mismatch.
    bool Matches(const CacheIdentity& other, std::string& reason) const {
        if (meta_version != other.meta_version || binary_version != other.binary_version ||
            pipeline_key_version != other.pipeline_key_version) {
            reason = "translated shader/pipeline version changed";
            return false;
        }
        if (game_serial != other.game_serial || app_ver != other.app_ver) {
            reason = "game serial or revision changed";
            return false;
        }
        if (vendor_id != other.vendor_id || device_id != other.device_id) {
            reason = "GPU device changed";
            return false;
        }
        if (driver_id != other.driver_id || driver_version != other.driver_version ||
            pipeline_cache_uuid != other.pipeline_cache_uuid) {
            reason = "GPU driver version or UUID changed";
            return false;
        }
        if (feature_flags != other.feature_flags) {
            reason = "shader feature flags changed";
            return false;
        }
        reason.clear();
        return true;
    }

    std::vector<u8> Serialize() const {
        Serialization::Archive ar{};
        Serialization::Writer w{ar};
        w.Write(Magic);
        w.Write(FormatVersion);
        w.Write(meta_version);
        w.Write(binary_version);
        w.Write(pipeline_key_version);
        w.Write(vendor_id);
        w.Write(device_id);
        w.Write(driver_id);
        w.Write(driver_version);
        w.Write(pipeline_cache_uuid.data(), pipeline_cache_uuid.size());
        w.Write(feature_flags);
        w.Write(game_serial);
        w.Write(app_ver);
        return ar.TakeOff();
    }

    bool Deserialize(std::vector<u8> data) {
        Serialization::Archive ar{std::move(data)};
        Serialization::Reader r{ar};
        u32 magic{};
        u32 fmt_ver{};
        if (!r.TryRead(magic) || magic != Magic || !r.TryRead(fmt_ver) ||
            fmt_ver != FormatVersion) {
            return false;
        }
        if (!r.TryRead(meta_version) || !r.TryRead(binary_version) ||
            !r.TryRead(pipeline_key_version) || !r.TryRead(vendor_id) || !r.TryRead(device_id) ||
            !r.TryRead(driver_id) || !r.TryRead(driver_version) ||
            !r.TryRead(pipeline_cache_uuid.data(), pipeline_cache_uuid.size()) ||
            !r.TryRead(feature_flags)) {
            return false;
        }
        return r.TryRead(game_serial, 1024) && r.TryRead(app_ver, 1024);
    }
};

/// Cancellable progress state for background shader/pipeline warmup.
struct WarmUpProgress {
    struct Snapshot {
        u32 total_entries{};
        u32 completed_entries{};
        u32 warmed_pipelines{};
        u32 skipped_entries{};
        u32 failed_entries{};
        bool cancelled{};
        bool done{};
    };

    std::atomic<u32> total_entries{0};
    std::atomic<u32> completed_entries{0};
    std::atomic<u32> warmed_pipelines{0};
    std::atomic<u32> skipped_entries{0};
    std::atomic<u32> failed_entries{0};
    std::atomic<bool> cancel_requested{false};
    std::atomic<bool> done{true};

    void Reset(u32 total) {
        total_entries.store(total, std::memory_order_release);
        completed_entries.store(0, std::memory_order_release);
        warmed_pipelines.store(0, std::memory_order_release);
        skipped_entries.store(0, std::memory_order_release);
        failed_entries.store(0, std::memory_order_release);
        cancel_requested.store(false, std::memory_order_release);
        done.store(false, std::memory_order_release);
    }

    void RequestCancel() {
        cancel_requested.store(true, std::memory_order_release);
    }

    [[nodiscard]] bool IsCancelled() const {
        return cancel_requested.load(std::memory_order_acquire);
    }

    [[nodiscard]] Snapshot GetSnapshot() const {
        return Snapshot{
            .total_entries = total_entries.load(std::memory_order_acquire),
            .completed_entries = completed_entries.load(std::memory_order_acquire),
            .warmed_pipelines = warmed_pipelines.load(std::memory_order_acquire),
            .skipped_entries = skipped_entries.load(std::memory_order_acquire),
            .failed_entries = failed_entries.load(std::memory_order_acquire),
            .cancelled = cancel_requested.load(std::memory_order_acquire),
            .done = done.load(std::memory_order_acquire),
        };
    }
};

/// Reads `BB_SHADER_PRELOAD_DIR` if set to a non-empty path (#905).
inline std::filesystem::path PreloadDirFromEnv() {
    if (const char* env = std::getenv("BB_SHADER_PRELOAD_DIR"); env != nullptr && env[0] != '\0') {
        return std::filesystem::path{env};
    }
    return {};
}

/// Imports GPU-independent shader blobs (`.spv`, `.meta`, `.key`) from a hub-prepared
/// `<install>/shaders` preload directory (`BB_SHADER_PRELOAD_DIR`), rejecting driver caches
/// (`.vkc`) and checking `identity.bin` via `CacheIdentity::MatchesPortable` when present (#905).
template <typename SaveFn>
size_t ImportPortableBlobs(const std::filesystem::path& preload_dir,
                           const CacheIdentity& current_identity, SaveFn&& save_blob,
                           std::string* out_reason = nullptr) {
    std::error_code ec;
    if (preload_dir.empty() || !std::filesystem::is_directory(preload_dir, ec)) {
        return 0;
    }
    const auto identity_path = preload_dir / "identity.bin";
    if (std::filesystem::is_regular_file(identity_path, ec)) {
        std::ifstream in(identity_path, std::ios::binary | std::ios::ate);
        if (!in) {
            return 0;
        }
        const auto sz = in.tellg();
        if (sz <= 0 || sz > 64 * 1024) {
            return 0;
        }
        std::vector<u8> raw(static_cast<size_t>(sz));
        in.seekg(0);
        if (!in.read(reinterpret_cast<char*>(raw.data()), sz)) {
            return 0;
        }
        CacheIdentity stored{};
        std::string reason;
        if (!stored.Deserialize(std::move(raw)) ||
            !stored.MatchesPortable(current_identity, reason)) {
            if (out_reason) {
                *out_reason = reason.empty() ? "invalid portable shader identity" : reason;
            }
            return 0;
        }
    }
    size_t imported = 0;
    for (const auto& entry : std::filesystem::directory_iterator(preload_dir, ec)) {
        if (!entry.is_regular_file(ec)) {
            continue;
        }
        const auto path = entry.path();
        if (path.filename() == "identity.bin") {
            continue;
        }
        const auto ext = path.extension().string();
        if (ext != ".spv" && ext != ".meta" && ext != ".key") {
            continue;
        }
        std::ifstream in(path, std::ios::binary | std::ios::ate);
        if (!in) {
            continue;
        }
        const auto sz = in.tellg();
        if (sz <= 0 || sz > 16 * 1024 * 1024) {
            continue;
        }
        std::vector<u8> bytes(static_cast<size_t>(sz));
        in.seekg(0);
        if (!in.read(reinterpret_cast<char*>(bytes.data()), sz)) {
            continue;
        }
        save_blob(std::string_view{ext}, path.stem().string(), std::move(bytes));
        ++imported;
    }
    return imported;
}

} // namespace BbShaderPreload
