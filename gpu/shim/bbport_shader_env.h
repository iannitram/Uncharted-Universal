// Teaching guide — What it does: Shared shader-recompiler and pipeline-cache environment variable names and parsing helpers.
// How it fits: Included by bbport_shader_preload.h, bbport_nan_guard.h, bbport_focus_fix.h, vk_pipeline_cache.cpp, and shader_recompiler passes.
// What to read next: gpu/shim/bbport_shader_preload.h and gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdlib>
#include <ranges>
#include <span>
#include <string_view>
#include <vector>

namespace BbShaderEnv {

inline constexpr const char* SafeShaders = "BB_SAFE_SHADERS";
inline constexpr const char* NanGuard = "BB_NAN_GUARD";
inline constexpr const char* FocusFix = "BB_FOCUS_FIX";
inline constexpr const char* PrepCompile = "BB_PREP_COMPILE";
inline constexpr const char* EffectLoopClamp = "BB_EFFECT_LOOP_CLAMP";
inline constexpr const char* InterpIntFix = "BB_INTERP_INT_FIX";
inline constexpr const char* LdsBarriersMultiwave = "BB_LDS_BARRIERS_MULTIWAVE";
inline constexpr const char* ScopeSplitBarrier = "BB_SCOPE_SPLIT_BARRIER";
inline constexpr const char* LdsBarrierRegions = "BB_LDS_BARRIER_REGIONS";
inline constexpr const char* WaveBufferBarriers = "BB_WAVE_BUFFER_BARRIERS";
inline constexpr const char* LdsBounds = "BB_LDS_BOUNDS";
inline constexpr const char* LogLds = "BB_LOG_LDS";

inline constexpr std::uint64_t kAllShadersSentinel = ~0ULL;

namespace detail {

inline constexpr bool IsAsciiWhitespace(char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

inline constexpr bool IsDelimiter(char c) {
    return c == ',' || c == ';' || IsAsciiWhitespace(c);
}

inline constexpr std::string_view TrimAsciiWhitespace(std::string_view sv) {
    while (!sv.empty() && IsAsciiWhitespace(sv.front())) {
        sv.remove_prefix(1);
    }
    while (!sv.empty() && IsAsciiWhitespace(sv.back())) {
        sv.remove_suffix(1);
    }
    return sv;
}

} // namespace detail

/// Parses a boolean shader toggle string (`raw`, Wave 154, #978):
/// - empty or ASCII-whitespace-only -> `default_val`
/// - `"0"` (ignoring surrounding ASCII whitespace) -> `false`
/// - any other non-empty token -> `true`
inline constexpr bool ParseBoolToggle(std::string_view raw, bool default_val) {
    const std::string_view trimmed = detail::TrimAsciiWhitespace(raw);
    if (trimmed.empty()) {
        return default_val;
    }
    return trimmed != "0";
}

/// Reads `env_name` from the process environment and evaluates `ParseBoolToggle`.
inline bool ParseEnvBoolToggle(const char* env_name, bool default_val) {
    const char* env = env_name ? std::getenv(env_name) : nullptr;
    if (!env) {
        return default_val;
    }
    return ParseBoolToggle(env, default_val);
}

/// True iff `raw` (ignoring surrounding ASCII whitespace) equals `"1"` (Wave 154, #978).
/// Rejects prefixes like `"10"` or `"1_debug"` that naive `env[0] == '1'` misclassified.
inline constexpr bool ParseExactOneToggle(std::string_view raw) {
    return detail::TrimAsciiWhitespace(raw) == "1";
}

/// Reads `env_name` from the process environment and evaluates `ParseExactOneToggle`.
inline bool ParseEnvExactOneToggle(const char* env_name) {
    const char* env = env_name ? std::getenv(env_name) : nullptr;
    return env ? ParseExactOneToggle(env) : false;
}

/// Parses the `BB_NAN_GUARD` mode token (Wave 164, #978):
/// - `"0"` (ignoring surrounding ASCII whitespace) -> `0` (off)
/// - `"2"` (ignoring surrounding ASCII whitespace) -> `2` (NaN -> 0 and +-Inf half-float clamp)
/// - otherwise (`nullptr`, empty, `"1"`, `"00"`, `"20"`, etc.) -> `1` (NaN -> 0 only, default)
inline constexpr int ParseNanGuardMode(const char* raw) noexcept {
    if (!raw) {
        return 1;
    }
    const std::string_view trimmed = detail::TrimAsciiWhitespace(raw);
    if (trimmed == "0") {
        return 0;
    }
    if (trimmed == "2") {
        return 2;
    }
    return 1;
}

/// Reads `BB_NAN_GUARD` from the process environment and evaluates `ParseNanGuardMode`.
inline int ParseEnvNanGuardMode() noexcept {
    return ParseNanGuardMode(std::getenv(NanGuard));
}

/// Parses a delimited hex shader hash list from `env_name`:
/// - unset (or null `env_name`): returns `default_hashes`
/// - "1" (ignoring surrounding ASCII whitespace): returns `{kAllShadersSentinel}` (matches every shader)
/// - "0" or empty/whitespace-only: returns `{}` (matches no shader)
/// - otherwise: parses comma/semicolon/whitespace-delimited unsigned base-16 hashes (optional
///   0x/0X prefix), ignoring invalid, overflowing, <= 1, or sentinel-colliding (~0ULL) tokens.
inline std::vector<std::uint64_t> ParseShaderHashEnv(
    const char* env_name, std::span<const std::uint64_t> default_hashes) {
    const char* env = env_name ? std::getenv(env_name) : nullptr;
    if (!env) {
        return std::vector<std::uint64_t>(default_hashes.begin(), default_hashes.end());
    }
    const std::string_view trimmed = detail::TrimAsciiWhitespace(env);
    if (trimmed.empty() || trimmed == "0") {
        return {};
    }
    if (trimmed == "1") {
        return std::vector<std::uint64_t>{kAllShadersSentinel};
    }

    std::vector<std::uint64_t> list;
    std::size_t pos = 0;
    while (pos < trimmed.size()) {
        while (pos < trimmed.size() && detail::IsDelimiter(trimmed[pos])) {
            ++pos;
        }
        const std::size_t start = pos;
        while (pos < trimmed.size() && !detail::IsDelimiter(trimmed[pos])) {
            ++pos;
        }
        if (start == pos) {
            break;
        }
        std::string_view tok = trimmed.substr(start, pos - start);
        if (tok.size() >= 2 && tok[0] == '0' && (tok[1] == 'x' || tok[1] == 'X')) {
            tok.remove_prefix(2);
        }
        if (tok.empty()) {
            continue;
        }
        std::uint64_t hash = 0;
        const auto [ptr, ec] = std::from_chars(tok.data(), tok.data() + tok.size(), hash, 16);
        if (ec == std::errc{} && ptr == tok.data() + tok.size() && hash > 1 &&
            hash != kAllShadersSentinel) {
            list.push_back(hash);
        }
    }
    return list;
}

inline bool MatchShaderHashList(std::span<const std::uint64_t> hashes, std::uint64_t shader_hash) {
    return std::ranges::any_of(hashes, [shader_hash](std::uint64_t hash) {
        return hash == kAllShadersSentinel || hash == shader_hash;
    });
}

inline bool HasShaderHashInEnv(const char* env_name, std::uint64_t shader_hash,
                               std::span<const std::uint64_t> default_hashes) {
    const auto hashes = ParseShaderHashEnv(env_name, default_hashes);
    return MatchShaderHashList(hashes, shader_hash);
}

} // namespace BbShaderEnv
