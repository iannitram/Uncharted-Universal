// SPDX-License-Identifier: GPL-2.0-or-later
// bbport: local helper header added for scene-resolution presets and proxy/native coherence (Refs #843).
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cmath>

namespace Vulkan::SceneResolution {
inline constexpr std::array<double, 5> kPresetScales{1.0, 1.5, 1.7, 2.0, 3.0};

constexpr double PresetScale(int preset) {
    return kPresetScales[std::clamp(preset, 0, int(kPresetScales.size()) - 1)];
}

constexpr int PresetForScale(float scale) {
    if (!(scale == scale)) {
        return 0;
    }
    for (int i = 0; i + 1 < int(kPresetScales.size()); ++i) {
        if (scale <= float(kPresetScales[i]) + 0.01f) {
            return i;
        }
    }
    return int(kPresetScales.size()) - 1;
}

struct Size {
    uint32_t width = 1920, height = 1080;
    bool operator==(const Size&) const = default;
};
inline Size ForPreset(int preset, Size output = {}) {
    // Even dimensions for half-resolution effects; match the preset labels exactly.
    const double scale = PresetScale(preset);
    return {uint32_t(std::max(1l, std::lround(output.width / scale / 2)) * 2),
            uint32_t(std::max(1l, std::lround(output.height / scale / 2)) * 2)};
}
constexpr uint32_t Pack(Size size) { return size.width | (size.height << 16); }
constexpr Size Unpack(uint32_t packed) {
    return packed ? Size{packed & 65535u, packed >> 16} : Size{};
}
// A proxy and the guest-size image hold the same logical surface. Native shader reads
// need a resolve after proxy writes; native writes invalidate the cached proxy.
struct Coherence {
    bool valid = false, dirty = false;
    void ProxyWrite() { valid = dirty = true; }
    void CopiedToProxy() { valid = true; dirty = false; }
    void Resolved() { dirty = false; }
    void NativeWrite() { valid = dirty = false; }
};
} // namespace Vulkan::SceneResolution
