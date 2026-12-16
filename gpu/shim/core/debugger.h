// Teaching guide — What it does: bbport co-op: the process id helper the HTTP capture code uses.
// How it fits: Called by gpu/bbnet/bbnet_glue.cpp; coordinates with common/types.h.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport co-op: the process id helper the HTTP capture code uses.
#pragma once
#include "common/types.h"

namespace Core::Debugger {
s32 GetCurrentPid();
} // namespace Core::Debugger
