// Teaching guide — What it does: Shared VMA image allocation wrapper with reclaim, relaxed-budget, and host-memory fallback under Vulkan::Vram.
// How it fits: Included by vk_presenter.cpp (Presenter::RecreateFrame) and texture_cache/image.cpp (UniqueImage::Create).
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_vram.h.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <utility>

#include "video_core/renderer_vulkan/vk_common.h"
#include "video_core/renderer_vulkan/vk_vram.h"

#include <vk_mem_alloc.h>

namespace Vulkan::Vram {

struct ImageAllocResult {
    VkResult vk_result = VK_ERROR_OUT_OF_DEVICE_MEMORY;
    ImageAllocPath path = ImageAllocPath::Failed;
    VkImage image = VK_NULL_HANDLE;
    VmaAllocation allocation = nullptr;
    VmaAllocationInfo alloc_info{};
};

/// Allocates a Vulkan image via VMA using the shared reclaim, relaxed-budget, and host-memory
/// fallback state machine in `AllocateImageWithFallback`.
template <typename EstimateFn>
inline ImageAllocResult CreateImageWithFallback(VmaAllocator allocator,
                                                const VkImageCreateInfo& image_ci,
                                                const ImageAllocPolicy& policy,
                                                EstimateFn&& estimate_bytes) {
    ImageAllocResult out{};
    const auto try_alloc = [&](bool within_budget, bool prefer_host) -> bool {
        VmaAllocationCreateInfo alloc_ci{};
        alloc_ci.flags = within_budget ? VMA_ALLOCATION_CREATE_WITHIN_BUDGET_BIT : 0;
        alloc_ci.usage =
            prefer_host ? VMA_MEMORY_USAGE_AUTO_PREFER_HOST : VMA_MEMORY_USAGE_AUTO_PREFER_DEVICE;
        out.image = VK_NULL_HANDLE;
        out.allocation = nullptr;
        out.alloc_info = {};
        out.vk_result = vmaCreateImage(allocator, &image_ci, &alloc_ci, &out.image,
                                       &out.allocation, &out.alloc_info);
        return out.vk_result == VK_SUCCESS;
    };
    out.path =
        AllocateImageWithFallback(policy, try_alloc, std::forward<EstimateFn>(estimate_bytes));
    return out;
}

inline ImageAllocResult CreateImageWithFallback(VmaAllocator allocator,
                                                const VkImageCreateInfo& image_ci,
                                                const ImageAllocPolicy& policy = {}) {
    return CreateImageWithFallback(allocator, image_ci, policy, []() -> u64 { return 0; });
}

} // namespace Vulkan::Vram
