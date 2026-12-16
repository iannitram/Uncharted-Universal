// Teaching guide — What it does: bbport: profiler disabled.
// How it fits: Called by CLI/launcher/build entry points; coordinates with Tracy.hpp.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: profiler disabled.
#pragma once
#include "Tracy.hpp"
#define TracyVkCtx void*
#define TracyVkCollect(ctx, cmdbuf)
#define TracyVkNamedZoneC(ctx, var, cmd, name, color, active)
#define TracyVkContextName(ctx, name, size)
#define TracyVkContextHostCalibrated(...) nullptr
#define TracyVkDestroy(ctx)
namespace tracy { struct VkCtxScope { template <class... A> VkCtxScope(A&&...) {} }; }
