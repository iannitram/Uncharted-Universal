// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstdlib>
#include <optional>

namespace AmdGpu {
struct ComputeProgram;
union Regs;
} // namespace AmdGpu

namespace Shader {
struct Info;
}

namespace Vulkan {

class Rasterizer;

/// bbport: shaders whose HLE writes guest memory. They run where the dispatch is processed,
/// not on the draw recording thread: the SRT walkers of the draws after them read that memory.
bool IsGuestMemoryShaderHLE(unsigned long long pgm_hash);

/// bbport: centralized BB_SCALAR_COPY* environment switches shared by ExecuteScalarCopyHLE and
/// RaycasterCopyLeavesGuestMemory.
struct ScalarCopyConfig {
    bool both = true;        ///< BB_SCALAR_COPY_BOTH!=0
    bool sync_all = false;   ///< BB_SCALAR_COPY_SYNC=1
    bool small_sync = false; ///< BB_SCALAR_COPY_SMALL_SYNC=1
    int sync_64 = 0;         ///< BB_SCALAR_COPY64_SYNC: unset/'0' -> 0, '1' -> 1, other -> 2
    bool defer = false;      ///< BB_SCALAR_COPY64_DEFER=1
};

template <typename GetEnvFn>
inline ScalarCopyConfig ParseScalarCopyConfig(GetEnvFn&& get_env) {
    const auto env_is = [&](const char* name, char value) {
        const char* env = get_env(name);
        return env && env[0] == value;
    };
    const char* sync64_env = get_env("BB_SCALAR_COPY64_SYNC");
    const int sync_64 = !sync64_env ? 0 : sync64_env[0] == '0' ? 0 : sync64_env[0] == '1' ? 1 : 2;
    return ScalarCopyConfig{
        .both = !env_is("BB_SCALAR_COPY_BOTH", '0'),
        .sync_all = env_is("BB_SCALAR_COPY_SYNC", '1'),
        .small_sync = env_is("BB_SCALAR_COPY_SMALL_SYNC", '1'),
        .sync_64 = sync_64,
        .defer = env_is("BB_SCALAR_COPY64_DEFER", '1'),
    };
}

inline const ScalarCopyConfig& ScalarCopySwitches() {
    static const ScalarCopyConfig config = ParseScalarCopyConfig(std::getenv);
    return config;
}

/// Pure predicate for whether a 64-dword copy of `size` bytes whose source holds GPU-written bytes
/// leaves guest memory alone under `cfg`.
inline bool RaycasterCopyLeavesGuestMemory(unsigned long long size, const ScalarCopyConfig& cfg) {
    constexpr unsigned long long kOneMiB = 1ull << 20;
    if (size >= kOneMiB) {
        return true; // copied on the GPU only
    }
    if (cfg.small_sync) {
        return false;
    }
    if (!cfg.both) {
        return true;
    }
    return !cfg.sync_all && (cfg.sync_64 == 0 || (cfg.sync_64 == 2 && cfg.defer));
}

/// bbport: the range a 64-dword scalar copy (the mesh raycasters' results, U2) moves, as the
/// dispatch's registers give it; nullopt for other shaders and for copies the HLE does not take.
struct ScalarCopyRange {
    unsigned long long src;
    unsigned long long dst;
    unsigned long long size;
};
std::optional<ScalarCopyRange> RaycasterCopyRange(const Shader::Info& info,
                                                  const AmdGpu::ComputeProgram& cs_program);
/// bbport: whether such a copy of `size` bytes, its source holding GPU-written bytes, leaves
/// guest memory alone when it runs (copied on the GPU only, or its guest part deferred to the
/// landing thread), as the BB_SCALAR_COPY* switches set it.
bool RaycasterCopyLeavesGuestMemory(unsigned long long size);

/// Attempts to execute a shader using HLE if possible.
bool ExecuteShaderHLE(const Shader::Info& info, const AmdGpu::Regs& regs,
                      const AmdGpu::ComputeProgram& cs_program, Rasterizer& rasterizer);

} // namespace Vulkan
