// Teaching guide — What it does: Shared Vulkan upscaler resource-to-backend image descriptor helpers.
// How it fits: Included by vk_dlss.cpp and vk_xess.cpp to eliminate duplicated Resource conversion lambdas.
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_dlss.cpp and vk_xess.cpp.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "common/types.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {

/// Single-mip, single-layer subresource range used by temporal upscaler backends.
inline VkImageSubresourceRange UpscalerSubresourceRange(vk::ImageAspectFlags aspect) {
    const vk::ImageSubresourceRange range{aspect, 0, 1, 0, 1};
    return static_cast<VkImageSubresourceRange>(range);
}

enum class BackendImageOrder {
    ImageFirst, ///< {image, view, subresourceRange, format, width, height} (e.g. BbDlssImage)
    ViewFirst,  ///< {imageView, image, subresourceRange, format, width, height} (e.g. XessVkImage)
};

/// Converts an upscaler Resource ({image, view, format, aspect, width, height}) to a backend
/// image descriptor struct.
template <typename BackendImage, BackendImageOrder Order = BackendImageOrder::ImageFirst,
          typename ResourceT>
inline BackendImage ToBackendImage(const ResourceT& r) {
    const VkImageSubresourceRange range = UpscalerSubresourceRange(r.aspect);
    const VkFormat format = static_cast<VkFormat>(r.format);
    if constexpr (Order == BackendImageOrder::ImageFirst) {
        return BackendImage{r.image, r.view, range, format, r.width, r.height};
    } else {
        return BackendImage{r.view, r.image, range, format, r.width, r.height};
    }
}

} // namespace Vulkan
