//  SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
//  SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "common/types.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {
class Frame;
}

namespace Vulkan::HostPasses {

class PostProcessingPass {
public:
    struct Settings {
        float gamma = 1.0f;
        u32 hdr = 0;
        u32 srgb_input = 0;
    };

    void Create(vk::Device device, vk::Format surface_format);

    void Render(vk::CommandBuffer cmdbuf, vk::ImageView input, vk::Extent2D input_size,
                Frame& output, Settings settings);

    /// Composites `left_input` (Red channel) and `right_input` (Cyan + Alpha channels) into
    /// `output_view` (`eColorAttachmentOptimal`) at `extent` (#1031).
    void RenderAnaglyph(vk::CommandBuffer cmdbuf, vk::ImageView left_input,
                        vk::ImageView right_input, vk::ImageView output_view,
                        vk::Extent2D extent);

private:
    vk::UniquePipeline pipeline{};
    vk::UniquePipeline anaglyph_red_pipeline{};
    vk::UniquePipeline anaglyph_cyan_pipeline{};
    vk::UniquePipelineLayout pipeline_layout{};
    vk::UniqueDescriptorSetLayout desc_set_layout{};
    vk::UniqueSampler sampler{};
};

} // namespace Vulkan::HostPasses
