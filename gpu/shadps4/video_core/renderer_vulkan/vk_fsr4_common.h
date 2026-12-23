// Teaching guide — What it does: Shared Vulkan memory-type selection, IEEE 754 float-to-half conversion, and FSR 4 preset mapping helpers.
// How it fits: Included by vk_fsr4.cpp, fsr411/fsr411.cpp, and gpu/tools/fsr4_bench.cpp.
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp and fsr411/fsr411.cpp.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstdint>
#include <cstring>

#include <vulkan/vulkan.h>

#if defined(__has_include)
#if __has_include("ffx_vk_fsr4_v07_assets.h")
#include "ffx_vk_fsr4_v07_assets.h"
#define BB_FSR4_COMMON_HAS_V07_ASSETS 1
#endif
#endif

namespace Fsr4Common {

/// Finds a Vulkan memory type matching `bits` and `flags`, rejecting protected and
/// AMD device-coherent memory types unless explicitly requested in `flags`.
inline uint32_t MemoryType(const VkPhysicalDeviceMemoryProperties& memory, uint32_t bits,
                           VkMemoryPropertyFlags flags) {
    const uint32_t count = memory.memoryTypeCount < VK_MAX_MEMORY_TYPES
                               ? memory.memoryTypeCount
                               : VK_MAX_MEMORY_TYPES;
    for (uint32_t i = 0; i < count; ++i) {
        const VkMemoryPropertyFlags props = memory.memoryTypes[i].propertyFlags;
        if ((props & VK_MEMORY_PROPERTY_PROTECTED_BIT) &&
            !(flags & VK_MEMORY_PROPERTY_PROTECTED_BIT)) {
            continue;
        }
        if ((props & VK_MEMORY_PROPERTY_DEVICE_COHERENT_BIT_AMD) &&
            !(flags & VK_MEMORY_PROPERTY_DEVICE_COHERENT_BIT_AMD)) {
            continue;
        }
        if ((bits & (1u << i)) && (props & flags) == flags) {
            return i;
        }
    }
    return UINT32_MAX;
}

/// IEEE 754 binary32 to binary16 conversion with round-to-nearest-even (handles zero,
/// subnormals, normals, tie-to-even, overflow to infinity, and quiet NaN preservation).
inline uint16_t FloatToHalf(float f) {
    uint32_t x = 0;
    std::memcpy(&x, &f, sizeof(x));
    const uint32_t sign = (x >> 16) & 0x8000u;
    const uint32_t exp_bits = (x >> 23) & 0xffu;
    const uint32_t mant = x & 0x7fffffu;

    if (exp_bits == 0xffu) {
        if (mant == 0u) {
            return static_cast<uint16_t>(sign | 0x7c00u);
        }
        const uint32_t nan_mant = (mant >> 13) | 0x0200u;
        return static_cast<uint16_t>(sign | 0x7c00u | nan_mant);
    }

    const int32_t exp = static_cast<int32_t>(exp_bits) - 127 + 15;

    if (exp <= 0) {
        if (exp < -10) {
            return static_cast<uint16_t>(sign);
        }
        const uint32_t full_mant = mant | 0x800000u;
        const uint32_t shift = static_cast<uint32_t>(14 - exp);
        uint32_t half_mant = full_mant >> shift;
        const uint32_t half_bit = 1u << (shift - 1u);
        const uint32_t remainder = full_mant & ((1u << shift) - 1u);
        if (remainder > half_bit || (remainder == half_bit && (half_mant & 1u))) {
            ++half_mant;
        }
        return static_cast<uint16_t>(sign | half_mant);
    }

    if (exp >= 31) {
        return static_cast<uint16_t>(sign | 0x7c00u);
    }

    uint32_t h = (static_cast<uint32_t>(exp) << 10) | (mant >> 13);
    const uint32_t remainder = mant & 0x1fffu;
    if (remainder > 0x1000u || (remainder == 0x1000u && (h & 1u))) {
        ++h;
    }
    return static_cast<uint16_t>(sign | h);
}

#if defined(BB_FSR4_COMMON_HAS_V07_ASSETS)
inline FfxFsr4ModelPreset ModelPreset(int preset) {
    switch (preset) {
    case 0:
        return FFX_FSR4_MODEL_PRESET_NATIVE_AA;
    case 1:
        return FFX_FSR4_MODEL_PRESET_QUALITY;
    case 2:
        return FFX_FSR4_MODEL_PRESET_BALANCED;
    case 3:
        return FFX_FSR4_MODEL_PRESET_PERFORMANCE;
    default:
        return FFX_FSR4_MODEL_PRESET_ULTRA_PERFORMANCE;
    }
}
#endif

} // namespace Fsr4Common
