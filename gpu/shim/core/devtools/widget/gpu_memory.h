// Teaching guide — What it does: bbport: devtools GPU memory viewer is not part of the port.
// How it fits: Called by CLI/launcher/build entry points; coordinates with string, vector.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: devtools GPU memory viewer is not part of the port.
#pragma once
#include <string>
#include <vector>
#include "common/types.h"
namespace Core::Devtools::Widget {
struct GpuMemoryRow { std::string name; u64 bytes; };
struct GpuMemoryGroup { std::string name; std::vector<GpuMemoryRow> rows; };
struct GpuMemoryViewer {
    static bool IsEnabled() { return false; }
    static void Publish(GpuMemoryGroup&&) {}
};
} // namespace Core::Devtools::Widget
