// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <limits>
#include <xxhash.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#ifdef __linux__
#include <sys/uio.h>
#endif
#endif

#include "core/memory.h"
#include "video_core/renderer_vulkan/liverpool_to_vk.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/texture_cache/sampler.h"

namespace VideoCore {

namespace {

// bbport: fault-safe custom border-color table read (Uncharted 2 Radeon 780M, Refs #843) and maxLod >= minLod clamping.
[[nodiscard]] bool TryReadHostRangeNoFault(VAddr addr, void* dst, size_t size) noexcept {
#ifdef _WIN32
    uintptr_t cur = static_cast<uintptr_t>(addr);
    const uintptr_t end = cur + size;
    while (cur < end) {
        MEMORY_BASIC_INFORMATION mbi{};
        if (VirtualQuery(reinterpret_cast<const void*>(cur), &mbi, sizeof(mbi)) == 0) {
            return false;
        }
        if (mbi.State != MEM_COMMIT || (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) != 0) {
            return false;
        }
        constexpr DWORD kReadableMask = PAGE_READONLY | PAGE_READWRITE | PAGE_WRITECOPY |
                                        PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE |
                                        PAGE_EXECUTE_WRITECOPY;
        if ((mbi.Protect & kReadableMask) == 0) {
            return false;
        }
        const uintptr_t region_end =
            reinterpret_cast<uintptr_t>(mbi.BaseAddress) + static_cast<uintptr_t>(mbi.RegionSize);
        if (region_end <= cur) {
            return false;
        }
        cur = std::min(end, region_end);
    }
    std::memcpy(dst, reinterpret_cast<const void*>(addr), size);
    return true;
#else
#ifdef __linux__
    iovec local_iov{
        .iov_base = dst,
        .iov_len = size,
    };
    iovec remote_iov{
        .iov_base = reinterpret_cast<void*>(static_cast<uintptr_t>(addr)),
        .iov_len = size,
    };
    const ssize_t nread = process_vm_readv(getpid(), &local_iov, 1, &remote_iov, 1, 0);
    if (nread == static_cast<ssize_t>(size)) {
        return true;
    }
    if (nread < 0 && errno != ENOSYS && errno != EPERM) {
        return false;
    }
#endif
    const long raw_page_size = sysconf(_SC_PAGESIZE);
    const uintptr_t page_size =
        raw_page_size > 0 ? static_cast<uintptr_t>(raw_page_size) : uintptr_t{4096};
    const uintptr_t page_start = static_cast<uintptr_t>(addr) & ~(page_size - 1);
    const uintptr_t page_end =
        ((static_cast<uintptr_t>(addr) + size + page_size - 1) & ~(page_size - 1));
    if (msync(reinterpret_cast<void*>(page_start), page_end - page_start, MS_ASYNC) != 0) {
        return false;
    }
    std::memcpy(dst, reinterpret_cast<const void*>(addr), size);
    return true;
#endif
}

} // namespace

std::optional<std::array<float, 4>> ResolveCustomBorderColor(
    const AmdGpu::Sampler& sampler, AmdGpu::BorderColorBuffer border_color_base,
    bool custom_border_supported) noexcept {
    if (!custom_border_supported || !UsesCustomBorderColor(sampler)) {
        return std::nullopt;
    }
    const VAddr base_addr = border_color_base.Address<VAddr>();
    if (base_addr == 0) {
        return std::nullopt;
    }

    constexpr u64 kEntryBytes = sizeof(std::array<float, 4>);
    const u64 byte_offset = static_cast<u64>(sampler.border_color_ptr.Value()) * kEntryBytes;
    if (base_addr > std::numeric_limits<VAddr>::max() - byte_offset) {
        return std::nullopt;
    }
    const VAddr entry_addr = base_addr + byte_offset;
    if (entry_addr > std::numeric_limits<VAddr>::max() - kEntryBytes) {
        return std::nullopt;
    }

    std::array<float, 4> color{};
    if (auto* memory = Core::Memory::Instance(); memory != nullptr) {
        if (!memory->IsValidGpuMapping(entry_addr, kEntryBytes)) {
            return std::nullopt;
        }
        if (memory->GetRasterizer() != nullptr) {
            if (memory->TryReadBacking(reinterpret_cast<const void*>(entry_addr), color.data(),
                                       kEntryBytes)) {
                return color;
            }
            if (memory->ClampRangeSize(entry_addr, kEntryBytes) != kEntryBytes) {
                return std::nullopt;
            }
            std::memcpy(color.data(), reinterpret_cast<const void*>(entry_addr), kEntryBytes);
            return color;
        }
    }

    if (!TryReadHostRangeNoFault(entry_addr, color.data(), kEntryBytes)) {
        return std::nullopt;
    }
    return color;
}

u64 SamplerKey::Hash() const noexcept {
    struct PackedKey {
        u64 raw0;
        u64 raw1;
        u32 bias_bits;
        u8 is_depth;
        u8 has_custom_border;
        u16 pad;
        std::array<u32, 4> custom_border_rgba;
    };
    static_assert(sizeof(PackedKey) == 40);
    const PackedKey packed{
        .raw0 = sampler.raw0,
        .raw1 = sampler.raw1,
        .bias_bits = bias_bits,
        .is_depth = static_cast<u8>(is_depth ? 1 : 0),
        .has_custom_border = static_cast<u8>(has_custom_border ? 1 : 0),
        .pad = 0,
        .custom_border_rgba = custom_border_rgba,
    };
    return XXH3_64bits(&packed, sizeof(packed));
}

Sampler::Sampler(const Vulkan::Instance& instance, const AmdGpu::Sampler& sampler,
                 const AmdGpu::BorderColorBuffer border_color_base, const bool is_depth,
                 float extra_lod_bias)
    : Sampler(
          instance, sampler, border_color_base, is_depth, extra_lod_bias,
          ResolveCustomBorderColor(sampler, border_color_base,
                                   instance.IsCustomBorderColorSupported())) {}

Sampler::Sampler(const Vulkan::Instance& instance, const AmdGpu::Sampler& sampler,
                 const AmdGpu::BorderColorBuffer border_color_base, const bool is_depth,
                 float extra_lod_bias,
                 const std::optional<std::array<float, 4>>& resolved_custom_border) {
    (void)border_color_base;
    using namespace Vulkan;
    const bool anisotropy_enable = instance.IsAnisotropicFilteringSupported() &&
                                   (AmdGpu::IsAnisoFilter(sampler.xy_mag_filter) ||
                                    AmdGpu::IsAnisoFilter(sampler.xy_min_filter));
    const float max_anisotropy =
        anisotropy_enable ? std::clamp(sampler.MaxAniso(), 1.0f, instance.MaxSamplerAnisotropy())
                          : 1.0f;
    auto border_color = LiverpoolToVK::BorderColor(sampler.border_color_type);
    std::optional<vk::SamplerCustomBorderColorCreateInfoEXT> custom_color;
    if (border_color == vk::BorderColor::eFloatCustomEXT) {
        if (!instance.IsCustomBorderColorSupported()) {
            LOG_WARNING(Render_Vulkan, "Custom border color is not supported, falling back to black");
            border_color = vk::BorderColor::eFloatOpaqueBlack;
        } else if (!resolved_custom_border.has_value()) {
            // A sampler can ask for a custom border color while the game's border color table
            // address is 0 or unmapped (Uncharted 2 on a Radeon 780M read at 0 + index * 16 and
            // stopped): no table, transparent black.
            border_color = vk::BorderColor::eFloatTransparentBlack;
        } else {
            custom_color.emplace(vk::SamplerCustomBorderColorCreateInfoEXT{
                .customBorderColor =
                    vk::ClearColorValue{
                        .float32 = *resolved_custom_border,
                    },
                .format = vk::Format::eR32G32B32A32Sfloat,
            });
        }
    }

    const vk::SamplerCreateInfo sampler_ci = {
        .pNext = custom_color ? &*custom_color : nullptr,
        .magFilter = LiverpoolToVK::Filter(sampler.xy_mag_filter),
        .minFilter = LiverpoolToVK::Filter(sampler.xy_min_filter),
        .mipmapMode = LiverpoolToVK::MipFilter(sampler.mip_filter),
        .addressModeU = LiverpoolToVK::ClampMode(sampler.clamp_x),
        .addressModeV = LiverpoolToVK::ClampMode(sampler.clamp_y),
        .addressModeW = LiverpoolToVK::ClampMode(sampler.clamp_z),
        .mipLodBias = std::clamp(sampler.LodBias() + extra_lod_bias, -instance.MaxSamplerLodBias(),
                                 instance.MaxSamplerLodBias()),
        .anisotropyEnable = anisotropy_enable,
        .maxAnisotropy = max_anisotropy,
        // GCN compares per instruction; a plain read of a compare sampler is undefined in Vulkan.
        .compareEnable = is_depth,
        .compareOp = LiverpoolToVK::DepthCompare(sampler.depth_compare_func),
        .minLod = sampler.MinLod(),
        // maxLod below minLod is invalid Vulkan (garbage S#s; from BilalReloaded's port 0.8.0).
        // bbport: fault-safe custom border-color table read (Uncharted 2 Radeon 780M, Refs #843) and maxLod >= minLod clamping.
        .maxLod = std::max(sampler.MinLod(), sampler.MaxLod()),
        .borderColor = border_color,
        .unnormalizedCoordinates = false, // Handled in shader due to Vulkan limitations.
    };
    auto [sampler_result, smplr] = instance.GetDevice().createSamplerUnique(sampler_ci);
    ASSERT_MSG(sampler_result == vk::Result::eSuccess, "Failed to create sampler: {}",
               vk::to_string(sampler_result));
    handle = std::move(smplr);
}

Sampler::~Sampler() = default;

} // namespace VideoCore
