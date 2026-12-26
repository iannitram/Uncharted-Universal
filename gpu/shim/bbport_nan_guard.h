// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: bbport: the NaN guard on colour outputs, shared by the shader recompiler and the shader cache.
// How it fits: Called by gpu/shim/bbport_core_boundary.h, tests/test_nan_guard.cpp; coordinates with cstdlib.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: the NaN guard on colour outputs, shared by the shader recompiler and the shader cache.
#pragma once

#include <cstdlib>

#include "bbport_shader_env.h"

namespace BbNanGuard {

/// Parses BB_NAN_GUARD mode via BbShaderEnv::ParseNanGuardMode (Wave 164, #978).
inline constexpr int ParseNanGuardMode(const char* raw) noexcept {
    return BbShaderEnv::ParseNanGuardMode(raw);
}

/// Colour outputs to float render targets: NaN becomes 0, so one bad pixel cannot grow into a
/// black 16x16 block through the games' tiled post-processing (Uncharted 2 on the Steam Deck).
/// BB_NAN_GUARD: 1 (default) NaN only, 2 also clamps +-Inf to the half-float range (that broke
/// Uncharted 1's lighting and fog: blue trees), 0 off.
inline int NanGuardMode() {
    static const int mode = BbShaderEnv::ParseEnvNanGuardMode();
    return mode;
}

inline bool ExportNanGuard() {
    return NanGuardMode() != 0;
}

/// Shaders compiled in each mode are cached apart.
inline const char* ShaderCacheSuffix() {
    return NanGuardMode() == 1 ? "-nan1" : NanGuardMode() == 2 ? "-nan2" : "";
}

} // namespace BbNanGuard
