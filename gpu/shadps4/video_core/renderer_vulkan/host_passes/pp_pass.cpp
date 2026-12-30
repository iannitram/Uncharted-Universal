//  SPDX-FileCopyrightText: Copyright 2024-2026 shadPS4 Emulator Project
//  SPDX-License-Identifier: GPL-2.0-or-later

#include "video_core/renderer_vulkan/host_passes/pp_pass.h"

#include "bbport_stereo.h"
#include "common/assert.h"
#include "core/emulator_settings.h"
#include "video_core/host_shaders/fs_tri_vert.h"
#include "video_core/host_shaders/post_process_frag.h"
#include "video_core/host_shaders/stereo_reproject_frag.h"
#include "video_core/renderer_vulkan/vk_platform.h"
#include "video_core/renderer_vulkan/vk_presenter.h"
#include "video_core/renderer_vulkan/vk_shader_util.h"

#include <boost/container/static_vector.hpp>

namespace Vulkan::HostPasses {

void PostProcessingPass::Create(vk::Device device, const vk::Format surface_format) {
    boost::container::static_vector<vk::DescriptorSetLayoutBinding, 2> bindings{
        {
            .binding = 0,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .descriptorCount = 1,
            .stageFlags = vk::ShaderStageFlagBits::eFragment,
        },
    };

    const vk::DescriptorSetLayoutCreateInfo desc_layout_ci{
        .flags = vk::DescriptorSetLayoutCreateFlagBits::ePushDescriptorKHR,
        .bindingCount = static_cast<u32>(bindings.size()),
        .pBindings = bindings.data(),
    };

    desc_set_layout = Check<"create pp descriptor set layout">(
        device.createDescriptorSetLayoutUnique(desc_layout_ci));

    const vk::PushConstantRange push_constants{
        .stageFlags = vk::ShaderStageFlagBits::eFragment,
        .offset = 0,
        .size = sizeof(Settings),
    };

    const auto& vs_module = CompileSPV(FS_TRI_VERT, device);
    ASSERT(vs_module);
    SetObjectName(device, vs_module, "fs_tri.vert");

    const auto& fs_module = CompileSPV(POST_PROCESS_FRAG, device);
    ASSERT(fs_module);
    SetObjectName(device, fs_module, "post_process.frag");

    const std::array shaders_ci{
        vk::PipelineShaderStageCreateInfo{
            .stage = vk::ShaderStageFlagBits::eVertex,
            .module = vs_module,
            .pName = "main",
        },
        vk::PipelineShaderStageCreateInfo{
            .stage = vk::ShaderStageFlagBits::eFragment,
            .module = fs_module,
            .pName = "main",
        },
    };

    const vk::PipelineLayoutCreateInfo layout_info{
        .setLayoutCount = 1U,
        .pSetLayouts = &*desc_set_layout,
        .pushConstantRangeCount = 1,
        .pPushConstantRanges = &push_constants,
    };

    pipeline_layout =
        Check<"create pp pipeline layout">(device.createPipelineLayoutUnique(layout_info));

    const std::array pp_color_formats{
        surface_format,
    };
    const vk::PipelineRenderingCreateInfo pipeline_rendering_ci{
        .colorAttachmentCount = pp_color_formats.size(),
        .pColorAttachmentFormats = pp_color_formats.data(),
    };

    const vk::PipelineVertexInputStateCreateInfo vertex_input_info{
        .vertexBindingDescriptionCount = 0u,
        .vertexAttributeDescriptionCount = 0u,
    };

    const vk::PipelineInputAssemblyStateCreateInfo input_assembly{
        .topology = vk::PrimitiveTopology::eTriangleList,
    };

    const vk::Viewport viewport{
        .x = 0.0f,
        .y = 0.0f,
        .width = 1.0f,
        .height = 1.0f,
        .minDepth = 0.0f,
        .maxDepth = 1.0f,
    };

    const vk::Rect2D scissor = {
        .offset = {0, 0},
        .extent = {1, 1},
    };

    const vk::PipelineViewportStateCreateInfo viewport_info{
        .viewportCount = 1,
        .pViewports = &viewport,
        .scissorCount = 1,
        .pScissors = &scissor,
    };

    const vk::PipelineRasterizationStateCreateInfo raster_state{
        .depthClampEnable = false,
        .rasterizerDiscardEnable = false,
        .polygonMode = vk::PolygonMode::eFill,
        .cullMode = vk::CullModeFlagBits::eBack,
        .frontFace = vk::FrontFace::eClockwise,
        .depthBiasEnable = false,
        .lineWidth = 1.0f,
    };

    const vk::PipelineMultisampleStateCreateInfo multisampling{
        .rasterizationSamples = vk::SampleCountFlagBits::e1,
    };

    const std::array dynamic_states{
        vk::DynamicState::eViewport,
        vk::DynamicState::eScissor,
    };

    const vk::PipelineDynamicStateCreateInfo dynamic_info{
        .dynamicStateCount = dynamic_states.size(),
        .pDynamicStates = dynamic_states.data(),
    };

    const auto make_pipeline = [&](vk::ColorComponentFlags write_mask) {
        const std::array attachments{
            vk::PipelineColorBlendAttachmentState{
                .blendEnable = false,
                .colorWriteMask = write_mask,
            },
        };
        const vk::PipelineColorBlendStateCreateInfo color_blending{
            .logicOpEnable = false,
            .logicOp = vk::LogicOp::eCopy,
            .attachmentCount = attachments.size(),
            .pAttachments = attachments.data(),
            .blendConstants = std::array{1.0f, 1.0f, 1.0f, 1.0f},
        };
        const vk::GraphicsPipelineCreateInfo pipeline_info{
            .pNext = &pipeline_rendering_ci,
            .stageCount = shaders_ci.size(),
            .pStages = shaders_ci.data(),
            .pVertexInputState = &vertex_input_info,
            .pInputAssemblyState = &input_assembly,
            .pViewportState = &viewport_info,
            .pRasterizationState = &raster_state,
            .pMultisampleState = &multisampling,
            .pColorBlendState = &color_blending,
            .pDynamicState = &dynamic_info,
            .layout = *pipeline_layout,
        };
        return Check<"create post process pipeline">(
            device.createGraphicsPipelineUnique(/*pipeline_cache*/ {}, pipeline_info));
    };

    pipeline = make_pipeline(vk::ColorComponentFlagBits::eR | vk::ColorComponentFlagBits::eG |
                             vk::ColorComponentFlagBits::eB | vk::ColorComponentFlagBits::eA);
    anaglyph_red_pipeline = make_pipeline(
        vk::ColorComponentFlags{BbStereo::EyeChannelMask(BbSettings::StereoAnaglyph, 0)});
    anaglyph_cyan_pipeline = make_pipeline(
        vk::ColorComponentFlags{BbStereo::EyeChannelMask(BbSettings::StereoAnaglyph, 1)});

    // Single-draw MRT depth-buffer stereo reprojection pass (color + nearest depth + optional
    // hudless color -> left + right eyes).
    const std::array stereo_bindings{
        vk::DescriptorSetLayoutBinding{
            .binding = 0,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .descriptorCount = 1,
            .stageFlags = vk::ShaderStageFlagBits::eFragment,
        },
        vk::DescriptorSetLayoutBinding{
            .binding = 1,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .descriptorCount = 1,
            .stageFlags = vk::ShaderStageFlagBits::eFragment,
        },
        vk::DescriptorSetLayoutBinding{
            .binding = 2,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .descriptorCount = 1,
            .stageFlags = vk::ShaderStageFlagBits::eFragment,
        },
    };
    const vk::DescriptorSetLayoutCreateInfo stereo_desc_layout_ci{
        .flags = vk::DescriptorSetLayoutCreateFlagBits::ePushDescriptorKHR,
        .bindingCount = static_cast<u32>(stereo_bindings.size()),
        .pBindings = stereo_bindings.data(),
    };
    stereo_desc_set_layout = Check<"create stereo reproject descriptor set layout">(
        device.createDescriptorSetLayoutUnique(stereo_desc_layout_ci));

    const vk::PushConstantRange stereo_push_constants{
        .stageFlags = vk::ShaderStageFlagBits::eFragment,
        .offset = 0,
        .size = sizeof(StereoReprojectParams),
    };
    const vk::PipelineLayoutCreateInfo stereo_layout_info{
        .setLayoutCount = 1U,
        .pSetLayouts = &*stereo_desc_set_layout,
        .pushConstantRangeCount = 1,
        .pPushConstantRanges = &stereo_push_constants,
    };
    stereo_pipeline_layout = Check<"create stereo reproject pipeline layout">(
        device.createPipelineLayoutUnique(stereo_layout_info));

    const auto& stereo_fs_module = CompileSPV(STEREO_REPROJECT_FRAG, device);
    ASSERT(stereo_fs_module);
    SetObjectName(device, stereo_fs_module, "stereo_reproject.frag");

    const std::array stereo_shaders_ci{
        vk::PipelineShaderStageCreateInfo{
            .stage = vk::ShaderStageFlagBits::eVertex,
            .module = vs_module,
            .pName = "main",
        },
        vk::PipelineShaderStageCreateInfo{
            .stage = vk::ShaderStageFlagBits::eFragment,
            .module = stereo_fs_module,
            .pName = "main",
        },
    };

    const auto make_stereo_pipeline = [&](vk::Format color_format) {
        const std::array stereo_color_formats{
            color_format,
            color_format,
        };
        const vk::PipelineRenderingCreateInfo stereo_rendering_ci{
            .colorAttachmentCount = static_cast<u32>(stereo_color_formats.size()),
            .pColorAttachmentFormats = stereo_color_formats.data(),
        };
        constexpr vk::ColorComponentFlags write_all =
            vk::ColorComponentFlagBits::eR | vk::ColorComponentFlagBits::eG |
            vk::ColorComponentFlagBits::eB | vk::ColorComponentFlagBits::eA;
        const std::array stereo_attachments{
            vk::PipelineColorBlendAttachmentState{
                .blendEnable = false,
                .colorWriteMask = write_all,
            },
            vk::PipelineColorBlendAttachmentState{
                .blendEnable = false,
                .colorWriteMask = write_all,
            },
        };
        const vk::PipelineColorBlendStateCreateInfo stereo_blending{
            .logicOpEnable = false,
            .logicOp = vk::LogicOp::eCopy,
            .attachmentCount = static_cast<u32>(stereo_attachments.size()),
            .pAttachments = stereo_attachments.data(),
            .blendConstants = std::array{1.0f, 1.0f, 1.0f, 1.0f},
        };
        const vk::GraphicsPipelineCreateInfo stereo_pipeline_info{
            .pNext = &stereo_rendering_ci,
            .stageCount = static_cast<u32>(stereo_shaders_ci.size()),
            .pStages = stereo_shaders_ci.data(),
            .pVertexInputState = &vertex_input_info,
            .pInputAssemblyState = &input_assembly,
            .pViewportState = &viewport_info,
            .pRasterizationState = &raster_state,
            .pMultisampleState = &multisampling,
            .pColorBlendState = &stereo_blending,
            .pDynamicState = &dynamic_info,
            .layout = *stereo_pipeline_layout,
        };
        return Check<"create stereo reproject pipeline">(
            device.createGraphicsPipelineUnique(/*pipeline_cache*/ {}, stereo_pipeline_info));
    };

    stereo_pipeline = make_stereo_pipeline(surface_format);
    stereo_hdr_pipeline = make_stereo_pipeline(vk::Format::eR16G16B16A16Sfloat);

    // Once pipelines are compiled, we don't need the shader modules anymore
    device.destroyShaderModule(vs_module);
    device.destroyShaderModule(fs_module);
    device.destroyShaderModule(stereo_fs_module);

    // Create sampler resources
    const vk::SamplerCreateInfo sampler_ci{
        .magFilter = vk::Filter::eLinear,
        .minFilter = vk::Filter::eLinear,
        .mipmapMode = vk::SamplerMipmapMode::eNearest,
        .addressModeU = vk::SamplerAddressMode::eClampToEdge,
        .addressModeV = vk::SamplerAddressMode::eClampToEdge,
    };
    sampler = Check<"create pp sampler">(device.createSamplerUnique(sampler_ci));

    // Nearest sampler for depth taps so foreground and background depths never blend into
    // phantom mid-depths across silhouettes.
    const vk::SamplerCreateInfo stereo_depth_sampler_ci{
        .magFilter = vk::Filter::eNearest,
        .minFilter = vk::Filter::eNearest,
        .mipmapMode = vk::SamplerMipmapMode::eNearest,
        .addressModeU = vk::SamplerAddressMode::eClampToEdge,
        .addressModeV = vk::SamplerAddressMode::eClampToEdge,
        .addressModeW = vk::SamplerAddressMode::eClampToEdge,
    };
    stereo_depth_sampler =
        Check<"create stereo depth sampler">(device.createSamplerUnique(stereo_depth_sampler_ci));
}

void PostProcessingPass::Render(vk::CommandBuffer cmdbuf, vk::ImageView input,
                                vk::Extent2D input_size, Frame& frame, Settings settings) {
    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.beginDebugUtilsLabelEXT(vk::DebugUtilsLabelEXT{
            .pLabelName = "Host/Post processing",
        });
    }

    constexpr vk::ImageSubresourceRange simple_subresource = {
        .aspectMask = vk::ImageAspectFlagBits::eColor,
        .levelCount = 1,
        .layerCount = 1,
    };
    const std::array<vk::RenderingAttachmentInfo, 1> attachments{{
        {
            .imageView = frame.image_view,
            .imageLayout = vk::ImageLayout::eColorAttachmentOptimal,
            .loadOp = vk::AttachmentLoadOp::eDontCare,
            .storeOp = vk::AttachmentStoreOp::eStore,
        },
    }};
    const vk::RenderingInfo rendering_info{
        .renderArea{
            .extent{
                .width = frame.width,
                .height = frame.height,
            },
        },
        .layerCount = 1,
        .colorAttachmentCount = attachments.size(),
        .pColorAttachments = attachments.data(),
    };

    vk::DescriptorImageInfo image_info{
        .sampler = *sampler,
        .imageView = input,
        .imageLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
    };

    const std::array set_writes{
        vk::WriteDescriptorSet{
            .dstSet = VK_NULL_HANDLE,
            .dstBinding = 0,
            .dstArrayElement = 0,
            .descriptorCount = 1,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .pImageInfo = &image_info,
        },
    };

    cmdbuf.bindPipeline(vk::PipelineBindPoint::eGraphics, *pipeline);

    const std::array viewports = {
        vk::Viewport{
            .width = static_cast<float>(frame.width),
            .height = static_cast<float>(frame.height),
            .minDepth = 0.0f,
            .maxDepth = 1.0f,
        },
    };

    cmdbuf.setViewport(0, viewports);
    cmdbuf.setScissor(0, vk::Rect2D{
                             .extent{
                                 .width = frame.width,
                                 .height = frame.height,
                             },
                         });

    cmdbuf.pushDescriptorSetKHR(vk::PipelineBindPoint::eGraphics, *pipeline_layout, 0, set_writes);
    cmdbuf.pushConstants(*pipeline_layout, vk::ShaderStageFlagBits::eFragment, 0, sizeof(Settings),
                         &settings);

    cmdbuf.beginRendering(rendering_info);
    cmdbuf.draw(3, 1, 0, 0);
    cmdbuf.endRendering();

    const auto post_barrier = vk::ImageMemoryBarrier2{
        .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
        .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
        .dstStageMask = vk::PipelineStageFlagBits2::eFragmentShader,
        .dstAccessMask = vk::AccessFlagBits2::eShaderRead,
        .oldLayout = vk::ImageLayout::eColorAttachmentOptimal,
        .newLayout = vk::ImageLayout::eGeneral,
        .image = frame.image,
        .subresourceRange = simple_subresource,
    };

    cmdbuf.pipelineBarrier2(vk::DependencyInfo{
        .imageMemoryBarrierCount = 1,
        .pImageMemoryBarriers = &post_barrier,
    });

    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.endDebugUtilsLabelEXT();
    }
}

void PostProcessingPass::RenderAnaglyph(vk::CommandBuffer cmdbuf, vk::ImageView left_input,
                                        vk::ImageView right_input, vk::ImageView output_view,
                                        vk::Extent2D extent) {
    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.beginDebugUtilsLabelEXT(vk::DebugUtilsLabelEXT{
            .pLabelName = "Host/Stereo anaglyph",
        });
    }

    const vk::ClearValue clear_black{
        .color = vk::ClearColorValue{std::array<float, 4>{0.0f, 0.0f, 0.0f, 1.0f}},
    };
    const std::array<vk::RenderingAttachmentInfo, 1> attachments{{
        {
            .imageView = output_view,
            .imageLayout = vk::ImageLayout::eColorAttachmentOptimal,
            .loadOp = vk::AttachmentLoadOp::eClear,
            .storeOp = vk::AttachmentStoreOp::eStore,
            .clearValue = clear_black,
        },
    }};
    const vk::RenderingInfo rendering_info{
        .renderArea{
            .extent = extent,
        },
        .layerCount = 1,
        .colorAttachmentCount = attachments.size(),
        .pColorAttachments = attachments.data(),
    };

    const std::array viewports = {
        vk::Viewport{
            .width = static_cast<float>(extent.width),
            .height = static_cast<float>(extent.height),
            .minDepth = 0.0f,
            .maxDepth = 1.0f,
        },
    };
    // hdr = 1 selects the exact passthrough branch in post_process.frag (frame images are already
    // post-processed into RGBA8 UNORM).
    const Settings passthrough{.gamma = 1.0f, .hdr = 1u, .srgb_input = 0u};

    cmdbuf.beginRendering(rendering_info);
    cmdbuf.setViewport(0, viewports);
    cmdbuf.setScissor(0, vk::Rect2D{.extent = extent});
    cmdbuf.pushConstants(*pipeline_layout, vk::ShaderStageFlagBits::eFragment, 0, sizeof(Settings),
                         &passthrough);

    const auto draw_eye = [&](vk::Pipeline eye_pipeline, vk::ImageView view) {
        if (!view) {
            return;
        }
        vk::DescriptorImageInfo image_info{
            .sampler = *sampler,
            .imageView = view,
            .imageLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
        };
        const std::array set_writes{
            vk::WriteDescriptorSet{
                .dstSet = VK_NULL_HANDLE,
                .dstBinding = 0,
                .dstArrayElement = 0,
                .descriptorCount = 1,
                .descriptorType = vk::DescriptorType::eCombinedImageSampler,
                .pImageInfo = &image_info,
            },
        };
        cmdbuf.bindPipeline(vk::PipelineBindPoint::eGraphics, eye_pipeline);
        cmdbuf.pushDescriptorSetKHR(vk::PipelineBindPoint::eGraphics, *pipeline_layout, 0,
                                    set_writes);
        cmdbuf.draw(3, 1, 0, 0);
    };

    draw_eye(*anaglyph_red_pipeline, left_input);
    draw_eye(*anaglyph_cyan_pipeline, right_input);

    cmdbuf.endRendering();

    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.endDebugUtilsLabelEXT();
    }
}

void PostProcessingPass::RenderStereoReproject(vk::CommandBuffer cmdbuf, vk::ImageView color_input,
                                               vk::ImageView depth_input,
                                               vk::ImageView hudless_input,
                                               vk::ImageView left_output,
                                               vk::ImageView right_output, vk::Extent2D extent,
                                               const StereoReprojectParams& params, bool is_hdr) {
    if (extent.width == 0 || extent.height == 0 || !color_input || !depth_input || !left_output ||
        !right_output) {
        return;
    }

    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.beginDebugUtilsLabelEXT(vk::DebugUtilsLabelEXT{
            .pLabelName = "Host/Stereo depth reproject",
        });
    }

    const std::array<vk::RenderingAttachmentInfo, 2> attachments{{
        {
            .imageView = left_output,
            .imageLayout = vk::ImageLayout::eColorAttachmentOptimal,
            .loadOp = vk::AttachmentLoadOp::eDontCare,
            .storeOp = vk::AttachmentStoreOp::eStore,
        },
        {
            .imageView = right_output,
            .imageLayout = vk::ImageLayout::eColorAttachmentOptimal,
            .loadOp = vk::AttachmentLoadOp::eDontCare,
            .storeOp = vk::AttachmentStoreOp::eStore,
        },
    }};
    const vk::RenderingInfo rendering_info{
        .renderArea{
            .extent = extent,
        },
        .layerCount = 1,
        .colorAttachmentCount = static_cast<u32>(attachments.size()),
        .pColorAttachments = attachments.data(),
    };

    const vk::DescriptorImageInfo color_info{
        .sampler = *sampler,
        .imageView = color_input,
        .imageLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
    };
    const vk::DescriptorImageInfo depth_info{
        .sampler = *stereo_depth_sampler,
        .imageView = depth_input,
        .imageLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
    };
    const vk::DescriptorImageInfo hudless_info{
        .sampler = *sampler,
        .imageView = hudless_input ? hudless_input : color_input,
        .imageLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
    };
    const std::array set_writes{
        vk::WriteDescriptorSet{
            .dstSet = VK_NULL_HANDLE,
            .dstBinding = 0,
            .dstArrayElement = 0,
            .descriptorCount = 1,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .pImageInfo = &color_info,
        },
        vk::WriteDescriptorSet{
            .dstSet = VK_NULL_HANDLE,
            .dstBinding = 1,
            .dstArrayElement = 0,
            .descriptorCount = 1,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .pImageInfo = &depth_info,
        },
        vk::WriteDescriptorSet{
            .dstSet = VK_NULL_HANDLE,
            .dstBinding = 2,
            .dstArrayElement = 0,
            .descriptorCount = 1,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .pImageInfo = &hudless_info,
        },
    };

    StereoReprojectParams effective_params = params;
    if (!hudless_input) {
        effective_params.flags &= ~2u;
    }

    const std::array viewports{
        vk::Viewport{
            .width = static_cast<float>(extent.width),
            .height = static_cast<float>(extent.height),
            .minDepth = 0.0f,
            .maxDepth = 1.0f,
        },
    };

    cmdbuf.beginRendering(rendering_info);
    cmdbuf.bindPipeline(vk::PipelineBindPoint::eGraphics,
                        is_hdr ? *stereo_hdr_pipeline : *stereo_pipeline);
    cmdbuf.setViewport(0, viewports);
    cmdbuf.setScissor(0, vk::Rect2D{.extent = extent});
    cmdbuf.pushDescriptorSetKHR(vk::PipelineBindPoint::eGraphics, *stereo_pipeline_layout, 0,
                                set_writes);
    cmdbuf.pushConstants(*stereo_pipeline_layout, vk::ShaderStageFlagBits::eFragment, 0,
                         sizeof(StereoReprojectParams), &effective_params);
    cmdbuf.draw(3, 1, 0, 0);
    cmdbuf.endRendering();

    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.endDebugUtilsLabelEXT();
    }
}

} // namespace Vulkan::HostPasses
