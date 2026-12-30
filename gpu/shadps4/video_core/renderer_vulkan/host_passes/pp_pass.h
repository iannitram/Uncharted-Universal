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

    struct StereoReprojectParams {
        float depth_strength = 0.0f;
        float convergence = 3.5f;
        float depth_to_z_x = 0.0f;
        float depth_to_z_y = 0.0f;
        u32 flags = 0; // bit 0: has_metric_depth_to_z, bit 1: has_hudless
        u32 pad0 = 0;
        u32 pad1 = 0;
        u32 pad2 = 0;
    };
    static_assert(sizeof(StereoReprojectParams) == 32);

    void Create(vk::Device device, vk::Format surface_format);

    void Render(vk::CommandBuffer cmdbuf, vk::ImageView input, vk::Extent2D input_size,
                Frame& output, Settings settings);

    /// Composites `left_input` (Red channel) and `right_input` (Cyan + Alpha channels) into
    /// `output_view` (`eColorAttachmentOptimal`) at `extent` (#1031).
    void RenderAnaglyph(vk::CommandBuffer cmdbuf, vk::ImageView left_input,
                        vk::ImageView right_input, vk::ImageView output_view,
                        vk::Extent2D extent);

    /// Reprojects a single-eye `color_input` + `depth_input` (with optional `hudless_input`
    /// for zero-disparity HUD preservation) into `left_output` and `right_output` in a single
    /// MRT draw. Outputs must be in `eColorAttachmentOptimal`.
    void RenderStereoReproject(vk::CommandBuffer cmdbuf, vk::ImageView color_input,
                               vk::ImageView depth_input, vk::ImageView hudless_input,
                               vk::ImageView left_output, vk::ImageView right_output,
                               vk::Extent2D extent, const StereoReprojectParams& params,
                               bool is_hdr = false);

private:
    vk::UniquePipeline pipeline{};
    vk::UniquePipeline anaglyph_red_pipeline{};
    vk::UniquePipeline anaglyph_cyan_pipeline{};
    vk::UniquePipelineLayout pipeline_layout{};
    vk::UniqueDescriptorSetLayout desc_set_layout{};
    vk::UniqueSampler sampler{};

    vk::UniquePipeline stereo_pipeline{};
    vk::UniquePipeline stereo_hdr_pipeline{};
    vk::UniquePipelineLayout stereo_pipeline_layout{};
    vk::UniqueDescriptorSetLayout stereo_desc_set_layout{};
    vk::UniqueSampler stereo_depth_sampler{};
};

using StereoReprojectParams = PostProcessingPass::StereoReprojectParams;

} // namespace Vulkan::HostPasses
