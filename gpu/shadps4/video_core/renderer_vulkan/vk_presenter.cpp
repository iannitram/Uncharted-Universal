// SPDX-FileCopyrightText: Copyright 2024-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/debug.h"
#include "common/elf_info.h"
#include "common/io_file.h"
#include "common/path_util.h"
#include "common/singleton.h"
#include "core/debug_state.h"
#include "core/emulator_settings.h"
#include "sdl_window.h"
#include "video_core/buffer_cache/buffer.h"
#include "video_core/renderdoc.h"
#include "video_core/renderer_vulkan/vk_platform.h"
#include "bbport_movie.h"
#include "bbport_overlay.h"
#include "bbport_stereo.h"
#include "bbgpu.h"
#include "video_core/renderer_vulkan/vk_temporal_upscaler.h"
#include "video_core/renderer_vulkan/vk_presenter.h"
#include "video_core/renderer_vulkan/vk_image_readback.h"
#include "video_core/renderer_vulkan/vk_low_latency.h"
#include "video_core/renderer_vulkan/liverpool_to_vk.h"
#include "video_core/renderer_vulkan/vk_rasterizer.h"
#include "video_core/renderer_vulkan/vk_vram.h"
#include "video_core/renderer_vulkan/vk_vram_image.h"
#include "video_core/texture_cache/image.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <csetjmp>
#include <cstring>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include "bbport_threads.h"
#include <memory>
#include <span>
#include <sstream>
#include <system_error>
#include <thread>
#include <vector>
#include <vk_mem_alloc.h>
#ifdef MemoryBarrier
#undef MemoryBarrier // bbport: winnt.h macro (through fmt), clashes with vk::MemoryBarrier
#endif

namespace Vulkan {

namespace {

/// Tracks whether the guest registered its display buffer with native stereo option (U3 S3D).
std::atomic<bool> g_guest_stereo_buffer{false};
/// Tracks BbSettings::stereo_mode_generation to invalidate stereo eye history on live transitions.
std::atomic<u64> g_presenter_stereo_gen{0};

int ActiveEffectiveStereoMode() {
    const auto& settings = BbSettings::Get();
    const int requested = settings.stereo_mode.load(std::memory_order_relaxed);
    const bool xreal_conn = settings.xreal_connected.load(std::memory_order_relaxed);
    const bool xreal_3d = settings.xreal_3d_mode.load(std::memory_order_relaxed);
    const int expected = BbSettings::ResolveEffectiveStereoMode(requested, xreal_conn, xreal_3d);
    const int current = settings.effective_stereo_mode.load(std::memory_order_acquire);
    if (current != expected) {
        BbSettings::SyncEffectiveStereoMode();
        return settings.effective_stereo_mode.load(std::memory_order_acquire);
    }
    return current;
}

s32 StereoParallaxPixels() {
    static const s32 parallax_px = static_cast<s32>(
        BbThreads::ParseEnvIntBounded(std::getenv("BB_STEREO_PARALLAX_PX"), 0, 256, 0));
    return parallax_px;
}

bool StereoForceAlternate() {
    static const bool force_alt = [] {
        const char* env = std::getenv("BB_STEREO_ALTERNATE");
        return env && env[0] == '1';
    }();
    return force_alt;
}

} // namespace

bool CanBlitToSwapchain(const vk::PhysicalDevice physical_device, vk::Format format) {
    const vk::FormatProperties props{physical_device.getFormatProperties(format)};
    return static_cast<bool>(props.optimalTilingFeatures & vk::FormatFeatureFlagBits::eBlitDst);
}

[[nodiscard]] vk::ImageSubresourceLayers MakeImageSubresourceLayers() {
    return vk::ImageSubresourceLayers{
        .aspectMask = vk::ImageAspectFlagBits::eColor,
        .mipLevel = 0,
        .baseArrayLayer = 0,
        .layerCount = 1,
    };
}

[[nodiscard]] vk::ImageBlit MakeImageBlitCropped(s32 src_x0, s32 src_x1, s32 frame_height,
                                                 s32 dst_width, s32 dst_height, s32 offset_x,
                                                 s32 offset_y) {
    return vk::ImageBlit{
        .srcSubresource = MakeImageSubresourceLayers(),
        .srcOffsets =
            std::array{
                vk::Offset3D{
                    .x = src_x0,
                    .y = 0,
                    .z = 0,
                },
                vk::Offset3D{
                    .x = src_x1,
                    .y = frame_height,
                    .z = 1,
                },
            },
        .dstSubresource = MakeImageSubresourceLayers(),
        .dstOffsets =
            std::array{
                vk::Offset3D{
                    .x = offset_x,
                    .y = offset_y,
                    .z = 0,
                },
                vk::Offset3D{
                    .x = offset_x + dst_width,
                    .y = offset_y + dst_height,
                    .z = 1,
                },
            },
    };
}

[[nodiscard]] vk::ImageBlit MakeImageBlit(s32 frame_width, s32 frame_height, s32 dst_width,
                                          s32 dst_height, s32 offset_x, s32 offset_y) {
    return MakeImageBlitCropped(0, frame_width, frame_height, dst_width, dst_height, offset_x,
                                offset_y);
}

static vk::Rect2D FitImage(s32 frame_width, s32 frame_height, s32 swapchain_width,
                           s32 swapchain_height, int stereo_mode = BbSettings::StereoOff) {
    if (frame_width > 0 && frame_height > 0 && swapchain_width > 0 && swapchain_height > 0) {
        if (BbStereo::IsFullSbs(stereo_mode)) {
            const BbStereo::Rect rect = BbStereo::FitStereoRect(
                stereo_mode, frame_width, frame_height, swapchain_width, swapchain_height);
            return vk::Rect2D{{rect.x, rect.y},
                              {static_cast<u32>(std::max<s32>(0, rect.width)),
                               static_cast<u32>(std::max<s32>(0, rect.height))}};
        }
        const BbMovieRect rect = bbgpu_movie_fit_rect(
            static_cast<u32>(swapchain_width), static_cast<u32>(swapchain_height),
            static_cast<u32>(frame_width), static_cast<u32>(frame_height));
        return vk::Rect2D{{static_cast<s32>(rect.x), static_cast<s32>(rect.y)},
                          {rect.width, rect.height}};
    }
    return vk::Rect2D{{0, 0},
                      {static_cast<u32>(std::max(0, swapchain_width)),
                       static_cast<u32>(std::max(0, swapchain_height))}};
}

[[nodiscard]] vk::ImageBlit MakeImageBlitFit(s32 frame_width, s32 frame_height, s32 swapchain_width,
                                             s32 swapchain_height) {
    const auto& dst_rect = FitImage(frame_width, frame_height, swapchain_width, swapchain_height);

    return MakeImageBlit(frame_width, frame_height, dst_rect.extent.width, dst_rect.extent.height,
                         dst_rect.offset.x, dst_rect.offset.y);
}

// bbport: screenshot capture and ImGui overlays removed; the port presents directly.

Presenter::Presenter(Frontend::WindowSDL& window_, AmdGpu::Liverpool* liverpool_)
    : window{window_}, liverpool{liverpool_},
      instance{window, EmulatorSettings.GetGpuId(), EmulatorSettings.IsVkValidationEnabled(),
               EmulatorSettings.IsVkCrashDiagnosticEnabled()},
      draw_scheduler{instance, true}, present_scheduler{instance}, flip_scheduler{instance},
      swapchain{instance, window}, runtime{instance, draw_scheduler},
      rasterizer{std::make_unique<Rasterizer>(instance, draw_scheduler, runtime, liverpool)},
      texture_cache{rasterizer->GetTextureCache()} {
    const u32 num_images = swapchain.GetImageCount();
    const vk::Device device = instance.GetDevice();

    // Create presentation frames.
    present_frames.resize(num_images);
    for (u32 i = 0; i < num_images; i++) {
        Frame& frame = present_frames[i];
        frame.id = i;
        auto fence = Check<"create present done fence">(
            device.createFence({.flags = vk::FenceCreateFlagBits::eSignaled}));
        frame.present_done = fence;
        free_queue.push(&frame);
    }

    fsr_settings.enable = EmulatorSettings.IsFsrEnabled();
    fsr_settings.use_rcas = EmulatorSettings.IsRcasEnabled();
    fsr_settings.rcas_attenuation =
        static_cast<float>(EmulatorSettings.GetRcasAttenuation() / 1000.f);

    fsr_pass.Create(device, instance.GetAllocator(), num_images, &draw_scheduler);
    // bbport: frames are composed in RGBA8 (what frame generation reads and writes) and
    // blitted into the swapchain's format.
    pp_pass.Create(device, FrameGenerator::ColorFormat);
    BbOverlay::Init(instance, swapchain.GetSurfaceFormat().format, num_images);

    frame_generator = std::make_unique<FrameGenerator>(instance, draw_scheduler);
    rasterizer->GetUpscaler().SetFrameGenerator(frame_generator.get());
}

Presenter::~Presenter() {
    rasterizer->GetUpscaler().SetFrameGenerator(nullptr);

    draw_scheduler.Finish();
    present_scheduler.Finish();
    flip_scheduler.Finish();
    Check(draw_scheduler.CommandBuffer().reset());
    Check(present_scheduler.CommandBuffer().reset());
    Check(flip_scheduler.CommandBuffer().reset());

    const vk::Device device = instance.GetDevice();
    for (auto& frame : present_frames) {
        DestroyGenerated(&frame);
        DestroyStereoEyes(&frame);
        vmaDestroyImage(instance.GetAllocator(), frame.image, frame.allocation);
        device.destroyImageView(frame.image_view);
        device.destroyFence(frame.present_done);
    }
    if (hudless_frame.image) {
        vmaDestroyImage(instance.GetAllocator(), hudless_frame.image, hudless_frame.allocation);
        device.destroyImageView(hudless_frame.image_view);
    }
    DestroyStereoPrev();
}

void Presenter::DestroyStereoPrev() {
    const vk::Device device = instance.GetDevice();
    if (stereo_prev.view) {
        device.destroyImageView(stereo_prev.view);
    }
    if (stereo_prev.image) {
        vmaDestroyImage(instance.GetAllocator(), stereo_prev.image, stereo_prev.allocation);
    }
    if (stereo_prev.composite_view) {
        device.destroyImageView(stereo_prev.composite_view);
    }
    if (stereo_prev.composite_image) {
        vmaDestroyImage(instance.GetAllocator(), stereo_prev.composite_image,
                        stereo_prev.composite_allocation);
    }
    stereo_prev = {};
}

void Presenter::EnsureStereoPrev(u32 width, u32 height, vk::CommandBuffer cmdbuf) {
    const bool has_resources =
        static_cast<bool>(stereo_prev.image) || static_cast<bool>(stereo_prev.composite_image);
    const auto action = BbStereo::PlanStereoPrev(has_resources, stereo_prev.width,
                                                 stereo_prev.height, width, height);
    if (action == BbStereo::PrevImageAction::Keep) {
        return;
    }
    if (action == BbStereo::PrevImageAction::WaitAndRecreate) {
        present_scheduler.WaitSubmitted();
    }
    DestroyStereoPrev();
    if (width == 0 || height == 0) {
        return;
    }
    const vk::Device device = instance.GetDevice();
    const VkImageCreateInfo prev_info = static_cast<VkImageCreateInfo>(vk::ImageCreateInfo{
        .imageType = vk::ImageType::e2D,
        .format = FrameGenerator::ColorFormat,
        .extent = {width, height, 1},
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = vk::SampleCountFlagBits::e1,
        .usage = vk::ImageUsageFlagBits::eTransferSrc | vk::ImageUsageFlagBits::eTransferDst |
                 vk::ImageUsageFlagBits::eSampled,
    });
    const VkImageCreateInfo composite_info = static_cast<VkImageCreateInfo>(vk::ImageCreateInfo{
        .imageType = vk::ImageType::e2D,
        .format = FrameGenerator::ColorFormat,
        .extent = {width, height, 1},
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = vk::SampleCountFlagBits::e1,
        .usage = vk::ImageUsageFlagBits::eColorAttachment | vk::ImageUsageFlagBits::eTransferSrc,
    });
    const VmaAllocationCreateInfo alloc_info = {
        .usage = VMA_MEMORY_USAGE_AUTO_PREFER_DEVICE,
    };
    VkImage prev_img{};
    if (vmaCreateImage(instance.GetAllocator(), &prev_info, &alloc_info, &prev_img,
                       &stereo_prev.allocation, nullptr) != VK_SUCCESS) {
        LOG_ERROR(Render_Vulkan, "Stereo: no memory for previous eye image");
        stereo_prev = {};
        return;
    }
    stereo_prev.image = vk::Image{prev_img};
    VkImage comp_img{};
    if (vmaCreateImage(instance.GetAllocator(), &composite_info, &alloc_info, &comp_img,
                       &stereo_prev.composite_allocation, nullptr) != VK_SUCCESS) {
        LOG_ERROR(Render_Vulkan, "Stereo: no memory for anaglyph composite image");
        DestroyStereoPrev();
        return;
    }
    stereo_prev.composite_image = vk::Image{comp_img};
    stereo_prev.view = Check<"create stereo prev view">(device.createImageView({
        .image = stereo_prev.image,
        .viewType = vk::ImageViewType::e2D,
        .format = FrameGenerator::ColorFormat,
        .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
    }));
    stereo_prev.composite_view = Check<"create stereo composite view">(device.createImageView({
        .image = stereo_prev.composite_image,
        .viewType = vk::ImageViewType::e2D,
        .format = FrameGenerator::ColorFormat,
        .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
    }));
    stereo_prev.width = width;
    stereo_prev.height = height;
    stereo_prev.valid = false;
    const vk::ImageMemoryBarrier init_barrier{
        .srcAccessMask = vk::AccessFlagBits::eNone,
        .dstAccessMask = vk::AccessFlagBits::eTransferRead,
        .oldLayout = vk::ImageLayout::eUndefined,
        .newLayout = vk::ImageLayout::eTransferSrcOptimal,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .image = stereo_prev.image,
        .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
    };
    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTopOfPipe,
                           vk::PipelineStageFlagBits::eTransfer,
                           vk::DependencyFlagBits::eByRegion, {}, {}, init_barrier);
}

void Presenter::DestroyGenerated(Frame* frame) {
    const vk::Device device = instance.GetDevice();
    for (auto& generated : frame->generated) {
        if (generated.view) {
            device.destroyImageView(generated.view);
        }
        if (generated.image) {
            vmaDestroyImage(instance.GetAllocator(), generated.image, generated.allocation);
        }
        generated = {};
    }
    frame->generated_count = 0;
}

void Presenter::DestroyStereoEyes(Frame* frame) {
    const vk::Device device = instance.GetDevice();
    const auto destroy_eye = [&](Frame::StereoEye& eye) {
        if (eye.view) {
            device.destroyImageView(eye.view);
        }
        if (eye.image) {
            vmaDestroyImage(instance.GetAllocator(), eye.image, eye.allocation);
        }
        eye = {};
    };
    destroy_eye(frame->stereo_left);
    destroy_eye(frame->stereo_right);
    frame->has_stereo_pair = false;
}

void Presenter::EnsureStereoEyes(Frame* frame) {
    if (frame->stereo_left.image && frame->stereo_right.image) {
        return;
    }
    DestroyStereoEyes(frame);
    if (frame->width == 0 || frame->height == 0) {
        return;
    }
    const vk::Device device = instance.GetDevice();
    // Matches PostProcessingPass::Create stereo_pipeline (surface_format = FrameGenerator::ColorFormat)
    // and stereo_hdr_pipeline (vk::Format::eR16G16B16A16Sfloat).
    const vk::Format format =
        frame->is_hdr ? vk::Format::eR16G16B16A16Sfloat : FrameGenerator::ColorFormat;
    const VkImageCreateInfo image_info = static_cast<VkImageCreateInfo>(vk::ImageCreateInfo{
        .imageType = vk::ImageType::e2D,
        .format = format,
        .extent = {frame->width, frame->height, 1},
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = vk::SampleCountFlagBits::e1,
        .usage = vk::ImageUsageFlagBits::eColorAttachment | vk::ImageUsageFlagBits::eTransferSrc |
                 vk::ImageUsageFlagBits::eTransferDst | vk::ImageUsageFlagBits::eSampled,
    });
    const VmaAllocationCreateInfo alloc_info = {
        .usage = VMA_MEMORY_USAGE_AUTO_PREFER_DEVICE,
    };
    const auto create_eye = [&](Frame::StereoEye& eye, const char* label) -> bool {
        VkImage image{};
        if (vmaCreateImage(instance.GetAllocator(), &image_info, &alloc_info, &image,
                           &eye.allocation, nullptr) != VK_SUCCESS) {
            return false;
        }
        eye.image = vk::Image{image};
        SetObjectName(device, eye.image, "Stereo {} eye #{}", label, frame->id);
        eye.view = Check<"create stereo eye view">(device.createImageView({
            .image = eye.image,
            .viewType = vk::ImageViewType::e2D,
            .format = format,
            .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
        }));
        return true;
    };
    if (!create_eye(frame->stereo_left, "left") || !create_eye(frame->stereo_right, "right")) {
        LOG_ERROR(Render_Vulkan, "Stereo: no memory for depth-reprojected eye images");
        DestroyStereoEyes(frame);
    }
}

void Presenter::EnsureGenerated(Frame* frame) {
    if (frame->generated[0].image) {
        return;
    }
    const vk::Device device = instance.GetDevice();
    for (u32 i = 0; i < frame->generated.size(); ++i) {
        auto& generated = frame->generated[i];
        const VkImageCreateInfo image_info = static_cast<VkImageCreateInfo>(vk::ImageCreateInfo{
            .imageType = vk::ImageType::e2D,
            .format = FrameGenerator::ColorFormat,
            .extent = {frame->width, frame->height, 1},
            .mipLevels = 1,
            .arrayLayers = 1,
            .samples = vk::SampleCountFlagBits::e1,
            .usage = vk::ImageUsageFlagBits::eStorage | vk::ImageUsageFlagBits::eSampled |
                     vk::ImageUsageFlagBits::eTransferSrc | vk::ImageUsageFlagBits::eTransferDst,
        });
        const VmaAllocationCreateInfo alloc_info = {
            .usage = VMA_MEMORY_USAGE_AUTO_PREFER_DEVICE,
        };
        VkImage image{};
        if (vmaCreateImage(instance.GetAllocator(), &image_info, &alloc_info, &image,
                           &generated.allocation, nullptr) != VK_SUCCESS) {
            LOG_ERROR(Render_Vulkan, "Frame generation: no memory for the generated frames");
            DestroyGenerated(frame);
            return;
        }
        generated.image = vk::Image{image};
        SetObjectName(device, generated.image, "Generated frame #{}.{}", frame->id, i);
        generated.view = Check<"create generated frame view">(device.createImageView({
            .image = generated.image,
            .viewType = vk::ImageViewType::e2D,
            .format = FrameGenerator::ColorFormat,
            .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
        }));
    }
}

bool Presenter::IsVideoOutSurface(const AmdGpu::ColorBuffer& color_buffer) const {
    return std::ranges::find(vo_buffers_addr, color_buffer.Address()) != vo_buffers_addr.cend();
}

void Presenter::RecreateFrame(Frame* frame, u32 width, u32 height) {
    const vk::Device device = instance.GetDevice();
    if (frame->image_view) {
        device.destroyImageView(frame->image_view);
    }
    if (frame->image) {
        vmaDestroyImage(instance.GetAllocator(), frame->image, frame->allocation);
    }
    DestroyGenerated(frame); // made again at the new size when needed
    DestroyStereoEyes(frame);

    const vk::Format format = FrameGenerator::ColorFormat;
    const vk::ImageCreateInfo image_info = {
        .flags = vk::ImageCreateFlagBits::eMutableFormat,
        .imageType = vk::ImageType::e2D,
        .format = format,
        .extent = {width, height, 1},
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = vk::SampleCountFlagBits::e1,
        .usage = vk::ImageUsageFlagBits::eColorAttachment | vk::ImageUsageFlagBits::eTransferDst |
                 vk::ImageUsageFlagBits::eTransferSrc | vk::ImageUsageFlagBits::eSampled,
    };

    const VkImageCreateInfo unsafe_image_info = static_cast<VkImageCreateInfo>(image_info);
    const auto alloc = Vram::CreateImageWithFallback(instance.GetAllocator(), unsafe_image_info);
    if (alloc.path == Vram::ImageAllocPath::RelaxedBudget) {
        LOG_WARNING(Render_Vulkan,
                    "Presenter: frame {}x{} exceeded device budget, allocated outside budget",
                    width, height);
    } else if (alloc.path == Vram::ImageAllocPath::HostFallback) {
        Vram::host_fallbacks.fetch_add(1, std::memory_order_relaxed);
        LOG_WARNING(Render_Vulkan,
                    "Presenter: frame {}x{} out of device memory, placed in system memory",
                    width, height);
    } else if (alloc.vk_result != VK_SUCCESS) [[unlikely]] {
        LOG_CRITICAL(Render_Vulkan, "Failed allocating texture with error {}",
                     vk::to_string(vk::Result{alloc.vk_result}));
        UNREACHABLE();
    }
    frame->image = vk::Image{alloc.image};
    frame->allocation = alloc.allocation;
    SetObjectName(device, frame->image, "Frame image #{}", frame->id);

    const vk::ImageViewCreateInfo view_info = {
        .image = frame->image,
        .viewType = vk::ImageViewType::e2D,
        .format = format,
        .subresourceRange{
            .aspectMask = vk::ImageAspectFlagBits::eColor,
            .baseMipLevel = 0,
            .levelCount = 1,
            .baseArrayLayer = 0,
            .layerCount = 1,
        },
    };
    auto view = Check<"create frame image view">(device.createImageView(view_info));
    frame->image_view = view;
    frame->width = width;
    frame->height = height;

    frame->is_hdr = swapchain.GetHDR();
}

Frame* Presenter::PrepareLastFrame() {
    if (last_submit_frame == nullptr) {
        return nullptr;
    }

    Frame* frame = last_submit_frame;

    while (true) {
        vk::Result result = instance.GetDevice().waitForFences(frame->present_done, false,
                                                               std::numeric_limits<u64>::max());
        if (result == vk::Result::eSuccess) {
            break;
        }
        if (result == vk::Result::eTimeout) {
            continue;
        }
        ASSERT_MSG(result != vk::Result::eErrorDeviceLost,
                   "Device lost during waiting for a frame");
    }

    auto& scheduler = flip_scheduler;
    scheduler.EndRendering();
    const auto cmdbuf = scheduler.CommandBuffer();

    const auto frame_subresources = vk::ImageSubresourceRange{
        .aspectMask = vk::ImageAspectFlagBits::eColor,
        .baseMipLevel = 0,
        .levelCount = 1,
        .baseArrayLayer = 0,
        .layerCount = VK_REMAINING_ARRAY_LAYERS,
    };

    const auto pre_barrier =
        vk::ImageMemoryBarrier2{.srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
                                .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentRead,
                                .dstStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
                                .dstAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
                                .oldLayout = vk::ImageLayout::eGeneral,
                                .newLayout = vk::ImageLayout::eGeneral,
                                .image = frame->image,
                                .subresourceRange{frame_subresources}};

    cmdbuf.pipelineBarrier2(vk::DependencyInfo{
        .imageMemoryBarrierCount = 1,
        .pImageMemoryBarriers = &pre_barrier,
    });

    // Flush frame creation commands.
    frame->ready_semaphore = scheduler.GetWorkSemaphore()->Handle();
    frame->ready_tick = scheduler.CurrentTick();
    SubmitInfo info{};
    scheduler.Flush(info);
    return frame;
}

static vk::Format GetFrameViewFormat(const Libraries::VideoOut::PixelFormat format) {
    return LiverpoolToVK::VideoOutPixelFormat(format, true);
}

// bbport: raw copy of an image for BB_FRAME_DUMP_TRIGGER, written once the GPU is done.
static void DumpRaw(const Instance& instance, Scheduler& scheduler, vk::CommandBuffer cmdbuf,
                    vk::Image image, vk::ImageLayout layout, u32 w, u32 h, const char* name,
                    int index, bool swap_rb = false) {
    const char* dir = std::getenv("BB_DUMP_DIR");
    char path[512];
    std::snprintf(path, sizeof(path), "%s/%s_%03d_%ux%u.raw", dir && *dir ? dir : "out/dump", name,
                  index, w, h);
    const u64 size = u64(w) * h * 4;
    ReadbackImageToHost(instance, scheduler, cmdbuf, image, layout, w, h, size,
                        [file = std::string{path}, swap_rb](const void* data, u64 read_size) {
                            if (FILE* f = std::fopen(file.c_str(), "wb")) {
                                if (swap_rb && read_size >= 4) {
                                    const auto* src = static_cast<const u8*>(data);
                                    std::vector<u8> rgba(read_size);
                                    for (u64 i = 0; i + 3 < read_size; i += 4) {
                                        rgba[i + 0] = src[i + 2];
                                        rgba[i + 1] = src[i + 1];
                                        rgba[i + 2] = src[i + 0];
                                        rgba[i + 3] = src[i + 3];
                                    }
                                    std::fwrite(rgba.data(), 1, read_size, f);
                                } else {
                                    std::fwrite(data, 1, read_size, f);
                                }
                                std::fclose(f);
                            }
                        });
}

Frame* Presenter::PrepareFrame(const Libraries::VideoOut::BufferAttributeGroup& attribute,
                               VAddr cpu_address) {
    // bbport: BB_FRAME_DUMP_TRIGGER=<file>: when the file exists it is removed and this frame's
    // guest display buffer and presented image are written to BB_DUMP_DIR (default out/dump)
    // as raw 32-bit pixels (menus and movies included; the upscaler dumps scene frames only).
    static const char* frame_dump_trigger = std::getenv("BB_FRAME_DUMP_TRIGGER");
    static int frame_dump_index = 0;
    const bool frame_dump = frame_dump_trigger && std::remove(frame_dump_trigger) == 0;
    // bbport: scaled upscaler presets: the output-size display buffer drawn by the port.
    TemporalUpscaler::Display display{};
    const bool upscaled = rasterizer->GetUpscaler().DisplayOverride(cpu_address, display);
    VideoCore::ImageId image_id{};
    if (!upscaled) {
        auto desc = VideoCore::TextureCache::ImageDesc{attribute, cpu_address};
        image_id = texture_cache.FindImage(desc);
        texture_cache.UpdateImage(image_id);
    }

    Frame* frame = GetRenderFrame();
    frame->has_stereo_pair = false;
    frame->frame_dump = frame_dump;
    frame->frame_dump_index = frame_dump_index;

    const auto frame_subresources = vk::ImageSubresourceRange{
        .aspectMask = vk::ImageAspectFlagBits::eColor,
        .baseMipLevel = 0,
        .levelCount = 1,
        .baseArrayLayer = 0,
        .layerCount = VK_REMAINING_ARRAY_LAYERS,
    };

    const auto pre_barrier = vk::ImageMemoryBarrier2{
        .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
        .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentRead,
        .dstStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
        .dstAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
        .oldLayout = vk::ImageLayout::eUndefined,
        .newLayout = vk::ImageLayout::eColorAttachmentOptimal,
        .image = frame->image,
        .subresourceRange{frame_subresources},
    };

    draw_scheduler.EndRendering();
    const auto cmdbuf = draw_scheduler.CommandBuffer();
    cmdbuf.pipelineBarrier2(vk::DependencyInfo{
        .imageMemoryBarrierCount = 1,
        .pImageMemoryBarriers = &pre_barrier,
    });

    VideoCore::ImageViewInfo view_info{};
    view_info.format = GetFrameViewFormat(attribute.attrib.pixel_format);
    // Exclude alpha from output frame to avoid blending with UI.
    view_info.mapping.a = vk::ComponentSwizzle::eOne;

    // Always consume stereo depth and stereo HUDless snapshots every frame (after DisplayOverride
    // flushes any pending no-UI HUDless capture) so stale scene state never leaks into menus/movies.
    VideoCore::ImageId stereo_depth_id{};
    std::array<float, 2> stereo_depth_to_z{};
    bool stereo_has_depth_to_z = false;
    const bool has_scene_depth = rasterizer->GetCameraMotion().ConsumeStereoDepth(
        stereo_depth_id, stereo_depth_to_z, stereo_has_depth_to_z);
    vk::Extent2D stereo_hudless_size{};
    const vk::ImageView stereo_hudless_src =
        rasterizer->GetUpscaler().ConsumeStereoHudless(view_info.format, stereo_hudless_size);

    vk::ImageView image_view{};
    vk::Extent2D image_size{};
    if (upscaled) {
        const auto device = instance.GetDevice();
        image_view = Check(device.createImageView({
            .image = display.image,
            .viewType = vk::ImageViewType::e2D,
            .format = view_info.format,
            .components = {vk::ComponentSwizzle::eIdentity, vk::ComponentSwizzle::eIdentity,
                           vk::ComponentSwizzle::eIdentity, vk::ComponentSwizzle::eOne},
            .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
        }));
        draw_scheduler.DeferOperation([device, image_view] { device.destroyImageView(image_view); });
        image_size = vk::Extent2D{display.width, display.height};
        const vk::ImageMemoryBarrier2 to_read{
            .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
            .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
            .dstStageMask = vk::PipelineStageFlagBits2::eAllCommands,
            .dstAccessMask = vk::AccessFlagBits2::eShaderRead,
            .oldLayout = vk::ImageLayout::eGeneral,
            .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
            .image = display.image,
            .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
        };
        cmdbuf.pipelineBarrier2({.imageMemoryBarrierCount = 1, .pImageMemoryBarriers = &to_read});
    } else {
        auto& image = texture_cache.GetImage(image_id);
        if (frame_dump) {
            runtime.Transit(&image, vk::ImageLayout::eTransferSrcOptimal,
                            vk::PipelineStageFlagBits2::eTransfer, vk::AccessFlagBits2::eTransferRead);
            runtime.FlushBarriers();
            DumpRaw(instance, draw_scheduler, cmdbuf, image.GetImage(),
                    vk::ImageLayout::eTransferSrcOptimal, image.info.size.width,
                    image.info.size.height, "display", frame_dump_index);
        }
        image_view = *image.FindView(view_info).image_view;
        image_size = vk::Extent2D{image.info.size.width, image.info.size.height};
        // The FSR pass reads the picture in compute shaders (EASU when upscaling, RCAS), the post
        // process pass in a fragment shader: the barrier covers both (from BilalReloaded's port
        // 0.8.0: AMD menu flicker and black blocks).
        runtime.Transit(&image, vk::ImageLayout::eShaderReadOnlyOptimal,
                        vk::PipelineStageFlagBits2::eFragmentShader |
                            vk::PipelineStageFlagBits2::eComputeShader,
                        vk::AccessFlagBits2::eShaderRead);
        runtime.FlushBarriers();
    }
    g_guest_stereo_buffer.store((attribute.attrib.option & 1u) != 0u, std::memory_order_relaxed);
    expected_ratio = static_cast<float>(image_size.width) / static_cast<float>(image_size.height);

    image_view = fsr_pass.Render(cmdbuf, image_view, image_size, {frame->width, frame->height},
                                 fsr_settings, frame->is_hdr);

    // Vulkan has no sRGB variant of the 10-bit format, so an A2R10G10B10Srgb buffer reaches
    // the post process pass still sRGB encoded and has to be decoded there instead.
    pp_settings.srgb_input =
        attribute.attrib.pixel_format == Libraries::VideoOut::PixelFormat::A2R10G10B10Srgb;
    pp_pass.Render(cmdbuf, image_view, image_size, *frame, pp_settings);

    bool hudless_rendered = false;
    const auto render_hudless = [&](vk::ImageView source, vk::Extent2D src_size) {
        if (hudless_frame.width != frame->width || hudless_frame.height != frame->height ||
            hudless_frame.is_hdr != frame->is_hdr || !hudless_frame.image) {
            // The previous frame's pass may still read it on the GPU (the switch from
            // 16:9 menus to ultrawide gameplay crashed in that frame's DLSS-G evaluation).
            // From the drakolordx7 community build (miroslavdanutalexandru-alt c80c9d8b).
            if (hudless_frame.image) {
                draw_scheduler.WaitSubmitted();
            }
            RecreateFrame(&hudless_frame, frame->width, frame->height);
        }
        const vk::ImageMemoryBarrier2 to_target{
            .srcStageMask = vk::PipelineStageFlagBits2::eAllCommands,
            .srcAccessMask = vk::AccessFlagBits2::eShaderRead,
            .dstStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
            .dstAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
            .oldLayout = vk::ImageLayout::eUndefined,
            .newLayout = vk::ImageLayout::eColorAttachmentOptimal,
            .image = hudless_frame.image,
            .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, 1, 0, 1},
        };
        cmdbuf.pipelineBarrier2({.imageMemoryBarrierCount = 1, .pImageMemoryBarriers = &to_target});
        const auto scaled = fsr_pass.Render(cmdbuf, source, src_size, {frame->width, frame->height},
                                            fsr_settings, frame->is_hdr);
        pp_pass.Render(cmdbuf, scaled, src_size, hudless_frame, pp_settings);
        hudless_rendered = true;
    };

    // bbport: depth-reprojected stereo 3D for single-eye gameplay frames (menus/movies have no
    // fresh scene depth and stay 100% unwarped).
    const int stereo_mode = ActiveEffectiveStereoMode();
    const bool single_eye = BbStereo::UseSingleEyeComposition(
        (attribute.attrib.option & 1u) != 0u, StereoForceAlternate());
    const float stereo_depth = BbSettings::Get().stereo_depth.load(std::memory_order_relaxed);
    const bool precomposed_movie = BbMovie::IsStereoMovieFrameActive();
    if (BbStereo::IsComposed(stereo_mode) && single_eye && !precomposed_movie &&
        stereo_depth > 0.0f && has_scene_depth && stereo_depth_id) {
        VideoCore::Image* depth = texture_cache.TryGetImage(stereo_depth_id, 0);
        if (depth && depth->backing && depth->backing->image &&
            (depth->info.pixel_format == vk::Format::eD32Sfloat ||
             depth->info.pixel_format == vk::Format::eD32SfloatS8Uint) &&
            (depth->aspect_mask & vk::ImageAspectFlagBits::eDepth) &&
            (depth->backing->image.image_ci.usage & vk::ImageUsageFlagBits::eSampled) &&
            depth->backing->image.image_ci.imageType == vk::ImageType::e2D &&
            depth->backing->image.image_ci.samples == vk::SampleCountFlagBits::e1) {
            EnsureStereoEyes(frame);
            if (frame->stereo_left.image && frame->stereo_right.image) {
                runtime.Transit(depth, vk::ImageLayout::eShaderReadOnlyOptimal,
                                vk::PipelineStageFlagBits2::eFragmentShader,
                                vk::AccessFlagBits2::eShaderRead);
                runtime.FlushBarriers();

                VideoCore::ImageViewInfo depth_view_info{};
                depth_view_info.format = vk::Format::eD32Sfloat;
                const vk::ImageView depth_view =
                    *depth->FindView(depth_view_info, false).image_view;

                bool hudless_ready = false;
                if (stereo_hudless_src && stereo_hudless_size == image_size) {
                    render_hudless(stereo_hudless_src, stereo_hudless_size);
                    hudless_ready = true;
                }

                std::vector<vk::ImageMemoryBarrier2> stereo_pre;
                stereo_pre.reserve(4);
                stereo_pre.push_back(vk::ImageMemoryBarrier2{
                    .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput |
                                    vk::PipelineStageFlagBits2::eFragmentShader,
                    .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
                    .dstStageMask = vk::PipelineStageFlagBits2::eFragmentShader,
                    .dstAccessMask = vk::AccessFlagBits2::eShaderRead,
                    .oldLayout = vk::ImageLayout::eGeneral,
                    .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                    .image = frame->image,
                    .subresourceRange = frame_subresources,
                });
                if (hudless_ready) {
                    stereo_pre.push_back(vk::ImageMemoryBarrier2{
                        .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput |
                                        vk::PipelineStageFlagBits2::eFragmentShader,
                        .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
                        .dstStageMask = vk::PipelineStageFlagBits2::eFragmentShader,
                        .dstAccessMask = vk::AccessFlagBits2::eShaderRead,
                        .oldLayout = vk::ImageLayout::eGeneral,
                        .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                        .image = hudless_frame.image,
                        .subresourceRange = frame_subresources,
                    });
                }
                for (vk::Image eye_img : {frame->stereo_left.image, frame->stereo_right.image}) {
                    stereo_pre.push_back(vk::ImageMemoryBarrier2{
                        .srcStageMask = vk::PipelineStageFlagBits2::eAllCommands,
                        .srcAccessMask = vk::AccessFlagBits2::eNone,
                        .dstStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
                        .dstAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
                        .oldLayout = vk::ImageLayout::eUndefined,
                        .newLayout = vk::ImageLayout::eColorAttachmentOptimal,
                        .image = eye_img,
                        .subresourceRange = frame_subresources,
                    });
                }
                cmdbuf.pipelineBarrier2({
                    .imageMemoryBarrierCount = static_cast<u32>(stereo_pre.size()),
                    .pImageMemoryBarriers = stereo_pre.data(),
                });

                const HostPasses::PostProcessingPass::StereoReprojectParams params{
                    .depth_strength = stereo_depth,
                    .convergence =
                        BbSettings::Get().stereo_convergence.load(std::memory_order_relaxed),
                    .depth_to_z_x = stereo_depth_to_z[0],
                    .depth_to_z_y = stereo_depth_to_z[1],
                    .flags = (stereo_has_depth_to_z ? 1u : 0u) | (hudless_ready ? 2u : 0u),
                    .pad0 = 0u,
                    .pad1 = 0u,
                    .pad2 = 0u,
                };
                pp_pass.RenderStereoReproject(
                    cmdbuf, frame->image_view, depth_view,
                    hudless_ready ? hudless_frame.image_view : vk::ImageView{},
                    frame->stereo_left.view, frame->stereo_right.view,
                    {frame->width, frame->height}, params, frame->is_hdr);

                std::vector<vk::ImageMemoryBarrier2> stereo_post;
                stereo_post.reserve(4);
                for (vk::Image eye_img : {frame->stereo_left.image, frame->stereo_right.image}) {
                    stereo_post.push_back(vk::ImageMemoryBarrier2{
                        .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
                        .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
                        .dstStageMask = vk::PipelineStageFlagBits2::eAllCommands,
                        .dstAccessMask = vk::AccessFlagBits2::eShaderRead |
                                         vk::AccessFlagBits2::eTransferRead,
                        .oldLayout = vk::ImageLayout::eColorAttachmentOptimal,
                        .newLayout = vk::ImageLayout::eGeneral,
                        .image = eye_img,
                        .subresourceRange = frame_subresources,
                    });
                }
                stereo_post.push_back(vk::ImageMemoryBarrier2{
                    .srcStageMask = vk::PipelineStageFlagBits2::eFragmentShader,
                    .srcAccessMask = vk::AccessFlagBits2::eShaderRead,
                    .dstStageMask = vk::PipelineStageFlagBits2::eAllCommands,
                    .dstAccessMask = vk::AccessFlagBits2::eShaderRead |
                                     vk::AccessFlagBits2::eTransferRead,
                    .oldLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                    .newLayout = vk::ImageLayout::eGeneral,
                    .image = frame->image,
                    .subresourceRange = frame_subresources,
                });
                if (hudless_ready) {
                    stereo_post.push_back(vk::ImageMemoryBarrier2{
                        .srcStageMask = vk::PipelineStageFlagBits2::eFragmentShader,
                        .srcAccessMask = vk::AccessFlagBits2::eShaderRead,
                        .dstStageMask = vk::PipelineStageFlagBits2::eAllCommands,
                        .dstAccessMask = vk::AccessFlagBits2::eShaderRead |
                                         vk::AccessFlagBits2::eTransferRead,
                        .oldLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                        .newLayout = vk::ImageLayout::eGeneral,
                        .image = hudless_frame.image,
                        .subresourceRange = frame_subresources,
                    });
                }
                cmdbuf.pipelineBarrier2({
                    .imageMemoryBarrierCount = static_cast<u32>(stereo_post.size()),
                    .pImageMemoryBarriers = stereo_post.data(),
                });

                frame->has_stereo_pair = true;
                static bool logged_depth_stereo = false;
                if (!logged_depth_stereo) {
                    logged_depth_stereo = true;
                    std::printf(
                        "Stereo 3D: depth reprojection active (%ux%u, metric=%d, hudless=%d)\n",
                        frame->width, frame->height, stereo_has_depth_to_z ? 1 : 0,
                        hudless_ready ? 1 : 0);
                }
            }
        }
    }

    // bbport: frame generation: the frames between the previous frame and this one.
    frame->generated_count = 0;
    // Above about 165 FPS (6 ms) the game is faster than displays show generated frames:
    // generating would only take GPU time from it.
    // With a margin (paused above ~175 FPS, back below ~158): one threshold flipped generation on
    // and off around 165 FPS, which halved and doubled the frames shown (DLSS players near it
    // reported stutter, 2026-11-05).
    {
        const double ms = game_frame_ms.load(std::memory_order_relaxed);
        const bool was = fast_game.load(std::memory_order_relaxed);
        bool now_fast = was;
        if (!was && ms < 5.7) {
            now_fast = true;
        } else if (was && ms > 6.3) {
            now_fast = false;
        }
        if (was != now_fast) {
            fast_game.store(now_fast, std::memory_order_relaxed);
            if (frame_generator->Wanted()) {
                ++fast_switches;
                if (fast_switches <= 20 || (fast_switches % 100) == 0) {
                    std::printf("Frame generation: %s (game %.1f FPS, switch %u)\n",
                                now_fast ? "paused, the game runs above 175 FPS" : "back on",
                                1000.0 / ms, fast_switches);
                }
            }
        }
    }
    // Upscaling presets (Uncharted): the host display buffer at the output size is the frame,
    // with the picture before its HUD captured at the same size (TemporalUpscaler::UpscaleToUi).
    const bool generate_upscaled = upscaled && rasterizer->GetUpscaler().CompositeFrames();
    if (frame_generator->Wanted() && stereo_mode == BbSettings::StereoOff && !frame->is_hdr &&
        (!upscaled || generate_upscaled) && !fast_game.load(std::memory_order_relaxed)) {
        EnsureGenerated(frame);
        // The picture before the UI, composed like the frame (equal outside the UI).
        vk::Image hudless{};
        vk::ImageView hudless_view{};
        vk::Extent2D hudless_size{};
        if (const auto source = frame_generator->Hudless(view_info.format, hudless_size);
            source && hudless_size == image_size) {
            if (!hudless_rendered) {
                render_hudless(source, hudless_size);
            }
            hudless = hudless_frame.image;
            hudless_view = hudless_frame.image_view;
        }
        if (frame->generated[0].image) {
            std::array<FrameGenerator::Output, FrameGenerator::MaxGenerated> outputs{};
            for (u32 i = 0; i < outputs.size(); ++i) {
                outputs[i] = {frame->generated[i].image, frame->generated[i].view};
            }
            frame->generated_count = frame_generator->Generate(
                cmdbuf, frame->image, frame->image_view,
                vk::ImageUsageFlagBits::eColorAttachment | vk::ImageUsageFlagBits::eTransferDst |
                    vk::ImageUsageFlagBits::eTransferSrc | vk::ImageUsageFlagBits::eSampled,
                hudless, hudless_view, frame->width, frame->height, outputs);
        }
    }
    g_frame_gen_shown.store(frame->generated_count, std::memory_order_relaxed);
    if (frame_dump) {
        // The presented image as the swapchain blit reads it (General after the pass), and
        // the generated frames shown before it.
        const vk::MemoryBarrier2 done{.srcStageMask = vk::PipelineStageFlagBits2::eAllCommands,
                                      .srcAccessMask = vk::AccessFlagBits2::eMemoryWrite,
                                      .dstStageMask = vk::PipelineStageFlagBits2::eTransfer,
                                      .dstAccessMask = vk::AccessFlagBits2::eTransferRead};
        cmdbuf.pipelineBarrier2({.memoryBarrierCount = 1, .pMemoryBarriers = &done});
        for (u32 i = 0; i < frame->generated_count; ++i) {
            char name[16];
            std::snprintf(name, sizeof(name), "generated%u", i);
            DumpRaw(instance, draw_scheduler, cmdbuf, frame->generated[i].image,
                    vk::ImageLayout::eGeneral, frame->width, frame->height, name,
                    frame_dump_index);
        }
        if (frame->has_stereo_pair && !frame->is_hdr && frame->stereo_left.image &&
            frame->stereo_right.image) {
            DumpRaw(instance, draw_scheduler, cmdbuf, frame->stereo_left.image,
                    vk::ImageLayout::eGeneral, frame->width, frame->height, "stereo_left",
                    frame_dump_index);
            DumpRaw(instance, draw_scheduler, cmdbuf, frame->stereo_right.image,
                    vk::ImageLayout::eGeneral, frame->width, frame->height, "stereo_right",
                    frame_dump_index);
        }
        DumpRaw(instance, draw_scheduler, cmdbuf, frame->image, vk::ImageLayout::eGeneral,
                frame->width, frame->height, "output", frame_dump_index);
        ++frame_dump_index;
    }

    // Flush frame creation commands.
    frame->ready_semaphore = draw_scheduler.GetWorkSemaphore()->Handle();
    frame->ready_tick = draw_scheduler.CurrentTick();
    SubmitInfo info{};
    draw_scheduler.Flush(info);

    // bbport: the GPU command thread runs at most BB_FRAMES_AHEAD (default 1) guest frames
    // ahead of the GPU: it waits here for the frame that many flips back. When the GPU is the
    // bottleneck it finishes frames at an even rate; without this bound the command thread ran
    // ahead and then blocked wherever a resource ran out, so flips (and the guest's frame
    // timing) came in bursts: 12.5/25 ms alternation at 80 FPS. 0 turns it off.
    static const u32 frames_ahead = [] {
        return static_cast<u32>(
            BbThreads::ParseEnvIntBounded(std::getenv("BB_FRAMES_AHEAD"), 0, 16, 1));
    }();
    if (frames_ahead) {
        recent_frame_ticks.push_back(frame->ready_tick);
        while (recent_frame_ticks.size() > frames_ahead) {
            const u64 tick = recent_frame_ticks.front();
            recent_frame_ticks.pop_front();
            if (recent_frame_ticks.size() == frames_ahead) {
                draw_scheduler.Wait(tick);
            }
        }
    }
    return frame;
}

Frame* Presenter::PrepareBlankFrame(bool present_thread) {
    // Request a free presentation frame.
    Frame* frame = GetRenderFrame();
    frame->generated_count = 0;
    frame->has_stereo_pair = false;
    frame->frame_dump = false;

    auto& scheduler = present_thread ? present_scheduler : draw_scheduler;
    scheduler.EndRendering();

    const auto cmdbuf = scheduler.CommandBuffer();

    constexpr vk::ImageSubresourceRange simple_subresource = {
        .aspectMask = vk::ImageAspectFlagBits::eColor,
        .levelCount = 1,
        .layerCount = 1,
    };
    const auto pre_barrier = vk::ImageMemoryBarrier2{
        .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
        .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentRead,
        .dstStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
        .dstAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
        .oldLayout = vk::ImageLayout::eUndefined,
        .newLayout = vk::ImageLayout::eColorAttachmentOptimal,
        .image = frame->image,
        .subresourceRange = simple_subresource,
    };

    const auto post_barrier = vk::ImageMemoryBarrier2{
        .srcStageMask = vk::PipelineStageFlagBits2::eColorAttachmentOutput,
        .srcAccessMask = vk::AccessFlagBits2::eColorAttachmentWrite,
        .dstStageMask = vk::PipelineStageFlagBits2::eFragmentShader,
        .dstAccessMask = vk::AccessFlagBits2::eShaderRead,
        .oldLayout = vk::ImageLayout::eColorAttachmentOptimal,
        .newLayout = vk::ImageLayout::eGeneral,
        .image = frame->image,
        .subresourceRange = simple_subresource,
    };

    const vk::RenderingAttachmentInfo attachment = {
        .imageView = frame->image_view,
        .imageLayout = vk::ImageLayout::eColorAttachmentOptimal,
        .loadOp = vk::AttachmentLoadOp::eClear,
        .storeOp = vk::AttachmentStoreOp::eStore,
    };
    const vk::RenderingInfo rendering_info = {
        .renderArea =
            {
                .extent = {frame->width, frame->height},
            },
        .layerCount = 1,
        .colorAttachmentCount = 1u,
        .pColorAttachments = &attachment,
    };

    cmdbuf.pipelineBarrier2(vk::DependencyInfo{
        .imageMemoryBarrierCount = 1,
        .pImageMemoryBarriers = &pre_barrier,
    });

    cmdbuf.beginRendering(rendering_info);
    cmdbuf.endRendering();

    cmdbuf.pipelineBarrier2(vk::DependencyInfo{
        .imageMemoryBarrierCount = 1,
        .pImageMemoryBarriers = &post_barrier,
    });

    // Flush frame creation commands.
    frame->ready_semaphore = scheduler.GetWorkSemaphore()->Handle();
    frame->ready_tick = scheduler.CurrentTick();
    SubmitInfo info{};
    scheduler.Flush(info);
    return frame;
}

void Presenter::Present(Frame* frame, bool is_reusing_frame, bool is_game_frame) {
    // Free the frame for reuse
    const auto free_frame = [&] {
        if (!is_reusing_frame) {
            last_submit_frame = frame;
            std::scoped_lock fl{free_mutex};
            free_queue.push(frame);
            free_cv.notify_one();
        }
    };

    // bbport: a minimized window has no pixels on Windows (0x0); snapshot dimensions once to
    // avoid racing asynchronous SDL resize events on bb:window (#784).
    const u32 win_w = window.GetWidth();
    const u32 win_h = window.GetHeight();
    if (!BbStereo::CanPresentExtent(win_w, win_h)) {
        free_frame();
        return;
    }

    // Recreate the swapchain if the window was resized.
    if (win_w != swapchain.GetWidth() || win_h != swapchain.GetHeight()) {
        swapchain.Recreate(win_w, win_h);
    }

    // bbport: frame generation: the generated frames first, then the game's own, evenly
    // spaced over the interval between the game's frames (the generated ones belong to the
    // time before this frame). A frame shown again has none.
    u32 generated = (is_reusing_frame || ActiveEffectiveStereoMode() != BbSettings::StereoOff)
                        ? 0
                        : frame->generated_count;
    const auto start = std::chrono::steady_clock::now();
    double pace_ms = game_frame_ms.load(std::memory_order_relaxed);
    if (!is_reusing_frame && is_game_frame) {
        pace_ms = frame_pace.RecordPresent(start, generated > 0,
                                           fast_game.load(std::memory_order_relaxed));
        game_frame_ms.store(pace_ms, std::memory_order_relaxed);
    }
    const auto step = std::chrono::duration_cast<std::chrono::steady_clock::duration>(
        std::chrono::duration<double, std::milli>(pace_ms / (generated + 1)));
    // The game must never wait for generated frames: when every frame is in use (the GPU
    // thread would block on the next one, and the game on its GPU work: Uncharted 3 asserts
    // in FrameBegin) they are dropped and the game's frame goes out at once.
    const auto behind = [this] {
        std::scoped_lock lock{free_mutex};
        return free_queue.empty();
    };
    if (generated && behind()) {
        generated = 0;
    }
    const auto wait_until = [](std::chrono::steady_clock::time_point at) {
        // The system sleep is coarse: sleep most of the way, then spin.
        constexpr auto spin = std::chrono::microseconds(1500);
        const auto now = std::chrono::steady_clock::now();
        if (at - now > spin) {
            std::this_thread::sleep_for(at - now - spin);
        }
        while (std::chrono::steady_clock::now() < at) {
            std::this_thread::yield();
        }
    };
    u32 shown = 0;
    for (; shown < generated; ++shown) {
        if (shown > 0) {
            if (behind()) {
                break;
            }
            wait_until(start + step * shown);
        }
        PresentImage(frame, frame->generated[shown].image, false, 0, false);
    }
    if (shown && !behind()) {
        wait_until(start + step * shown);
    }
    // bbport: low latency mode: the game's own frame carries its frame id (vk_low_latency.h).
    const bool game_frame = !is_reusing_frame && is_game_frame;
    const u64 latency_id = game_frame ? LowLatency::TakeGameFrame() : 0;
    const bool presented = PresentImage(frame, frame->image, true, latency_id, game_frame);
    if (game_frame) {
        LowLatency::GameFramePresented();
    }
    if (!presented) {
        free_frame();
        return;
    }

    free_frame();
    if (game_frame) {
        DebugState.IncFlipFrameNum();
    }
}

bool Presenter::PresentImage(Frame* frame, vk::Image image, bool last, u64 latency_id,
                             bool advance_eye) {
    if (!swapchain.AcquireNextImage()) {
        const u32 win_w = window.GetWidth();
        const u32 win_h = window.GetHeight();
        if (!BbStereo::CanPresentExtent(win_w, win_h)) {
            return false;
        }
        swapchain.Recreate(win_w, win_h);
        if (!swapchain.AcquireNextImage()) {
            // User resizes the window too fast and GPU can't keep up. Skip this frame.
            LOG_WARNING(Render_Vulkan, "Skipping frame!");
            return false;
        }
    }

    const vk::Extent2D extent = swapchain.GetExtent();
    if (extent.width == 0 || extent.height == 0) {
        return false;
    }

    // Reset fence for queue submission. Do it here instead of GetRenderFrame() because we may
    // skip frame because of slow swapchain recreation. If a frame skip occurs, we skip signal
    // the frame's present fence and future GetRenderFrame() call will hang waiting for this frame.
    if (last) {
        const auto reset_result = instance.GetDevice().resetFences(frame->present_done);
        ASSERT_MSG(reset_result == vk::Result::eSuccess,
                   "Unexpected error resetting present done fence: {}",
                   vk::to_string(reset_result));
    }

    // bbport: the frame is blitted (letterboxed) straight into the swapchain image.
    const vk::Image swapchain_image = swapchain.Image();
    auto& scheduler = present_scheduler;
    const auto cmdbuf = scheduler.CommandBuffer();

    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.beginDebugUtilsLabelEXT(vk::DebugUtilsLabelEXT{
            .pLabelName = "Present",
        });
    }

    {
        SetExpectedGameSize(s32(extent.width), s32(extent.height));
        bbgpu_notify_resize(extent.width, extent.height);
        const vk::ImageSubresourceRange color_range{
            .aspectMask = vk::ImageAspectFlagBits::eColor,
            .baseMipLevel = 0,
            .levelCount = 1,
            .baseArrayLayer = 0,
            .layerCount = VK_REMAINING_ARRAY_LAYERS,
        };
        const std::array pre_barriers{
            vk::ImageMemoryBarrier{
                .srcAccessMask = vk::AccessFlagBits::eNone,
                .dstAccessMask = vk::AccessFlagBits::eTransferWrite,
                .oldLayout = vk::ImageLayout::eUndefined,
                .newLayout = vk::ImageLayout::eTransferDstOptimal,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .image = swapchain_image,
                .subresourceRange = color_range,
            },
            vk::ImageMemoryBarrier{
                .srcAccessMask =
                    vk::AccessFlagBits::eColorAttachmentWrite | vk::AccessFlagBits::eShaderWrite,
                .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                .oldLayout = vk::ImageLayout::eGeneral,
                .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .image = image,
                .subresourceRange = color_range,
            },
        };
        cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eAllCommands,
                               vk::PipelineStageFlagBits::eTransfer, vk::DependencyFlagBits::eByRegion,
                               {}, {}, pre_barriers);
        const vk::ClearColorValue black{std::array<float, 4>{0.0f, 0.0f, 0.0f, 1.0f}};
        cmdbuf.clearColorImage(swapchain_image, vk::ImageLayout::eTransferDstOptimal, black, color_range);
        const vk::MemoryBarrier clear_done{
            .srcAccessMask = vk::AccessFlagBits::eTransferWrite,
            .dstAccessMask = vk::AccessFlagBits::eTransferWrite,
        };
        cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer, vk::PipelineStageFlagBits::eTransfer,
                               vk::DependencyFlagBits::eByRegion, clear_done, {}, {});
        const int stereo_mode = ActiveEffectiveStereoMode();
        const u64 stereo_gen =
            BbSettings::Get().stereo_mode_generation.load(std::memory_order_acquire);
        if (g_presenter_stereo_gen.exchange(stereo_gen, std::memory_order_relaxed) != stereo_gen) {
            stereo_prev.valid = false;
            stereo_eye = 0;
        }
        const bool single_eye = BbStereo::UseSingleEyeComposition(
            g_guest_stereo_buffer.load(std::memory_order_relaxed), StereoForceAlternate());
        const bool precomposed_sbs =
            !BbStereo::IsAnaglyph(stereo_mode) && BbMovie::IsStereoMovieFrameActive();
        if (precomposed_sbs) {
            stereo_prev.valid = false;
        }
        if (BbStereo::IsComposed(stereo_mode) && (last || !BbStereo::IsAnaglyph(stereo_mode))) {
            const bool use_stereo_pair = !precomposed_sbs && frame->has_stereo_pair && last &&
                                         static_cast<bool>(frame->stereo_left.image) &&
                                         static_cast<bool>(frame->stereo_right.image);
            if (last && (BbStereo::IsAnaglyph(stereo_mode) || (!single_eye && !precomposed_sbs))) {
                EnsureStereoPrev(frame->width, frame->height, cmdbuf);
            }
            if (BbStereo::IsAnaglyph(stereo_mode)) {
                if (use_stereo_pair && stereo_prev.composite_image) {
                    const std::array anaglyph_pre{
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite |
                                             vk::AccessFlagBits::eShaderWrite,
                            .dstAccessMask = vk::AccessFlagBits::eShaderRead,
                            .oldLayout = vk::ImageLayout::eGeneral,
                            .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_left.image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite |
                                             vk::AccessFlagBits::eShaderWrite,
                            .dstAccessMask = vk::AccessFlagBits::eShaderRead,
                            .oldLayout = vk::ImageLayout::eGeneral,
                            .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_right.image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eNone,
                            .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .oldLayout = vk::ImageLayout::eUndefined,
                            .newLayout = vk::ImageLayout::eColorAttachmentOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = stereo_prev.composite_image,
                            .subresourceRange = color_range,
                        },
                    };
                    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eAllCommands,
                                           vk::PipelineStageFlagBits::eFragmentShader |
                                               vk::PipelineStageFlagBits::eColorAttachmentOutput,
                                           {}, {}, {}, anaglyph_pre);
                    pp_pass.RenderAnaglyph(cmdbuf, frame->stereo_left.view,
                                           frame->stereo_right.view, stereo_prev.composite_view,
                                           {frame->width, frame->height});
                    const std::array anaglyph_post{
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                            .oldLayout = vk::ImageLayout::eColorAttachmentOptimal,
                            .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = stereo_prev.composite_image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eShaderRead,
                            .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .oldLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .newLayout = vk::ImageLayout::eGeneral,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_left.image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eShaderRead,
                            .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .oldLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .newLayout = vk::ImageLayout::eGeneral,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_right.image,
                            .subresourceRange = color_range,
                        },
                    };
                    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eFragmentShader |
                                               vk::PipelineStageFlagBits::eColorAttachmentOutput,
                                           vk::PipelineStageFlagBits::eTransfer |
                                               vk::PipelineStageFlagBits::eColorAttachmentOutput,
                                           {}, {}, {}, anaglyph_post);
                    cmdbuf.blitImage(stereo_prev.composite_image,
                                     vk::ImageLayout::eTransferSrcOptimal, swapchain_image,
                                     vk::ImageLayout::eTransferDstOptimal,
                                     MakeImageBlitFit(frame->width, frame->height, extent.width,
                                                      extent.height),
                                     vk::Filter::eLinear);
                } else if (stereo_prev.image && stereo_prev.composite_image) {
                    const auto eyes = BbStereo::ResolveAnaglyphEyes(stereo_eye, stereo_prev.valid);
                    const vk::ImageView left_view =
                        single_eye ? frame->image_view
                                   : (eyes.has_left ? (eyes.left_is_current ? frame->image_view
                                                                            : stereo_prev.view)
                                                    : vk::ImageView{});
                    const vk::ImageView right_view =
                        single_eye ? frame->image_view
                                   : (eyes.has_right ? (eyes.right_is_current ? frame->image_view
                                                                              : stereo_prev.view)
                                                     : vk::ImageView{});
                    const std::array anaglyph_pre{
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                            .dstAccessMask = vk::AccessFlagBits::eShaderRead,
                            .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                            .dstAccessMask = vk::AccessFlagBits::eShaderRead,
                            .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = stereo_prev.image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eNone,
                            .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .oldLayout = vk::ImageLayout::eUndefined,
                            .newLayout = vk::ImageLayout::eColorAttachmentOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = stereo_prev.composite_image,
                            .subresourceRange = color_range,
                        },
                    };
                    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                                           vk::PipelineStageFlagBits::eFragmentShader |
                                               vk::PipelineStageFlagBits::eColorAttachmentOutput,
                                           {}, {}, {}, anaglyph_pre);
                    pp_pass.RenderAnaglyph(cmdbuf, left_view, right_view,
                                           stereo_prev.composite_view,
                                           {frame->width, frame->height});
                    const std::array anaglyph_post{
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                            .oldLayout = vk::ImageLayout::eColorAttachmentOptimal,
                            .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = stereo_prev.composite_image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eShaderRead,
                            .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                            .oldLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eShaderRead,
                            .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                            .oldLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
                            .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = stereo_prev.image,
                            .subresourceRange = color_range,
                        },
                    };
                    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eFragmentShader |
                                               vk::PipelineStageFlagBits::eColorAttachmentOutput,
                                           vk::PipelineStageFlagBits::eTransfer, {}, {}, {},
                                           anaglyph_post);
                    cmdbuf.blitImage(stereo_prev.composite_image,
                                     vk::ImageLayout::eTransferSrcOptimal, swapchain_image,
                                     vk::ImageLayout::eTransferDstOptimal,
                                     MakeImageBlitFit(frame->width, frame->height, extent.width,
                                                      extent.height),
                                     vk::Filter::eLinear);
                } else {
                    cmdbuf.blitImage(image, vk::ImageLayout::eTransferSrcOptimal, swapchain_image,
                                     vk::ImageLayout::eTransferDstOptimal,
                                     MakeImageBlitFit(frame->width, frame->height, extent.width,
                                                      extent.height),
                                     vk::Filter::eLinear);
                }
            } else {
                const vk::Rect2D fit = FitImage(frame->width, frame->height, extent.width,
                                                extent.height, stereo_mode);
                if (use_stereo_pair) {
                    const BbStereo::Rect left_rect =
                        BbStereo::EyeRect(stereo_mode, 0, fit.offset.x, fit.offset.y,
                                          s32(fit.extent.width), s32(fit.extent.height));
                    const BbStereo::Rect right_rect =
                        BbStereo::EyeRect(stereo_mode, 1, fit.offset.x, fit.offset.y,
                                          s32(fit.extent.width), s32(fit.extent.height));
                    const std::array eye_to_src{
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite |
                                             vk::AccessFlagBits::eShaderWrite,
                            .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                            .oldLayout = vk::ImageLayout::eGeneral,
                            .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_left.image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite |
                                             vk::AccessFlagBits::eShaderWrite,
                            .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                            .oldLayout = vk::ImageLayout::eGeneral,
                            .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_right.image,
                            .subresourceRange = color_range,
                        },
                    };
                    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eAllCommands,
                                           vk::PipelineStageFlagBits::eTransfer,
                                           vk::DependencyFlagBits::eByRegion, {}, {}, eye_to_src);
                    if (left_rect.width > 0 && left_rect.height > 0) {
                        cmdbuf.blitImage(
                            frame->stereo_left.image, vk::ImageLayout::eTransferSrcOptimal,
                            swapchain_image, vk::ImageLayout::eTransferDstOptimal,
                            MakeImageBlit(s32(frame->width), s32(frame->height), left_rect.width,
                                          left_rect.height, left_rect.x, left_rect.y),
                            vk::Filter::eLinear);
                    }
                    if (right_rect.width > 0 && right_rect.height > 0) {
                        cmdbuf.blitImage(
                            frame->stereo_right.image, vk::ImageLayout::eTransferSrcOptimal,
                            swapchain_image, vk::ImageLayout::eTransferDstOptimal,
                            MakeImageBlit(s32(frame->width), s32(frame->height), right_rect.width,
                                          right_rect.height, right_rect.x, right_rect.y),
                            vk::Filter::eLinear);
                    }
                    const std::array eye_to_general{
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                            .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .newLayout = vk::ImageLayout::eGeneral,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_left.image,
                            .subresourceRange = color_range,
                        },
                        vk::ImageMemoryBarrier{
                            .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                            .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                            .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                            .newLayout = vk::ImageLayout::eGeneral,
                            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                            .image = frame->stereo_right.image,
                            .subresourceRange = color_range,
                        },
                    };
                    cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                                           vk::PipelineStageFlagBits::eAllCommands,
                                           vk::DependencyFlagBits::eByRegion, {}, {},
                                           eye_to_general);
                } else if (!last || single_eye || precomposed_sbs) {
                    const s32 parallax_px = StereoParallaxPixels();
                    const BbStereo::Rect left_rect =
                        BbStereo::EyeRect(stereo_mode, 0, fit.offset.x, fit.offset.y,
                                          s32(fit.extent.width), s32(fit.extent.height));
                    const BbStereo::Rect right_rect =
                        BbStereo::EyeRect(stereo_mode, 1, fit.offset.x, fit.offset.y,
                                          s32(fit.extent.width), s32(fit.extent.height));
                    const BbStereo::HorizontalCrop left_crop = BbStereo::EyeSourceCrop(
                        s32(frame->width), parallax_px, 0, precomposed_sbs);
                    const BbStereo::HorizontalCrop right_crop = BbStereo::EyeSourceCrop(
                        s32(frame->width), parallax_px, 1, precomposed_sbs);
                    if (left_rect.width > 0 && left_rect.height > 0 &&
                        left_crop.x1 > left_crop.x0) {
                        cmdbuf.blitImage(image, vk::ImageLayout::eTransferSrcOptimal,
                                         swapchain_image, vk::ImageLayout::eTransferDstOptimal,
                                         MakeImageBlitCropped(left_crop.x0, left_crop.x1,
                                                              s32(frame->height), left_rect.width,
                                                              left_rect.height, left_rect.x,
                                                              left_rect.y),
                                         vk::Filter::eLinear);
                    }
                    if (right_rect.width > 0 && right_rect.height > 0 &&
                        right_crop.x1 > right_crop.x0) {
                        cmdbuf.blitImage(image, vk::ImageLayout::eTransferSrcOptimal,
                                         swapchain_image, vk::ImageLayout::eTransferDstOptimal,
                                         MakeImageBlitCropped(right_crop.x0, right_crop.x1,
                                                              s32(frame->height), right_rect.width,
                                                              right_rect.height, right_rect.x,
                                                              right_rect.y),
                                         vk::Filter::eLinear);
                    }
                } else {
                    const BbStereo::Rect cur_rect =
                        BbStereo::EyeRect(stereo_mode, stereo_eye, fit.offset.x, fit.offset.y,
                                          s32(fit.extent.width), s32(fit.extent.height));
                    const BbStereo::Rect prev_rect =
                        BbStereo::EyeRect(stereo_mode, stereo_eye ^ 1, fit.offset.x, fit.offset.y,
                                          s32(fit.extent.width), s32(fit.extent.height));
                    // Never leave half the screen black on frame 1 before eye history exists.
                    const vk::Image prev_src =
                        (stereo_prev.image && stereo_prev.valid) ? stereo_prev.image : image;
                    if (prev_rect.width > 0 && prev_rect.height > 0) {
                        cmdbuf.blitImage(prev_src, vk::ImageLayout::eTransferSrcOptimal,
                                         swapchain_image, vk::ImageLayout::eTransferDstOptimal,
                                         MakeImageBlit(frame->width, frame->height, prev_rect.width,
                                                       prev_rect.height, prev_rect.x, prev_rect.y),
                                         vk::Filter::eLinear);
                    }
                    if (cur_rect.width > 0 && cur_rect.height > 0) {
                        cmdbuf.blitImage(image, vk::ImageLayout::eTransferSrcOptimal,
                                         swapchain_image, vk::ImageLayout::eTransferDstOptimal,
                                         MakeImageBlit(frame->width, frame->height, cur_rect.width,
                                                       cur_rect.height, cur_rect.x, cur_rect.y),
                                         vk::Filter::eLinear);
                    }
                }
            }
            const bool advance_stereo = last && advance_eye;
            if (advance_stereo && !single_eye && !precomposed_sbs && stereo_prev.image) {
                const vk::ImageMemoryBarrier to_dst{
                    .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                    .dstAccessMask = vk::AccessFlagBits::eTransferWrite,
                    .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                    .newLayout = vk::ImageLayout::eTransferDstOptimal,
                    .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                    .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                    .image = stereo_prev.image,
                    .subresourceRange = color_range,
                };
                cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                                       vk::PipelineStageFlagBits::eTransfer,
                                       vk::DependencyFlagBits::eByRegion, {}, {}, to_dst);
                const vk::ImageCopy copy_region{
                    .srcSubresource = MakeImageSubresourceLayers(),
                    .srcOffset = {0, 0, 0},
                    .dstSubresource = MakeImageSubresourceLayers(),
                    .dstOffset = {0, 0, 0},
                    .extent = {frame->width, frame->height, 1},
                };
                cmdbuf.copyImage(image, vk::ImageLayout::eTransferSrcOptimal, stereo_prev.image,
                                 vk::ImageLayout::eTransferDstOptimal, copy_region);
                const vk::ImageMemoryBarrier to_src{
                    .srcAccessMask = vk::AccessFlagBits::eTransferWrite,
                    .dstAccessMask = vk::AccessFlagBits::eTransferRead,
                    .oldLayout = vk::ImageLayout::eTransferDstOptimal,
                    .newLayout = vk::ImageLayout::eTransferSrcOptimal,
                    .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                    .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                    .image = stereo_prev.image,
                    .subresourceRange = color_range,
                };
                cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                                       vk::PipelineStageFlagBits::eTransfer,
                                       vk::DependencyFlagBits::eByRegion, {}, {}, to_src);
                stereo_prev.valid = true;
            }
            if (advance_stereo && !single_eye && !precomposed_sbs) {
                stereo_eye ^= 1;
            }
        } else {
            cmdbuf.blitImage(
                image, vk::ImageLayout::eTransferSrcOptimal, swapchain_image,
                vk::ImageLayout::eTransferDstOptimal,
                MakeImageBlitFit(frame->width, frame->height, extent.width, extent.height),
                vk::Filter::eLinear);
            if (stereo_mode == BbSettings::StereoPassthrough && last && advance_eye) {
                stereo_eye ^= 1;
            } else if (stereo_mode == BbSettings::StereoOff && last) {
                stereo_prev.valid = false;
                stereo_eye = 0;
            }
        }
        // bbport: the settings menu / FPS counter over the frame, at display resolution.
        BbOverlay::NotePresent();
        const bool overlay = BbOverlay::Visible();
        const bool do_present_dump = frame->frame_dump && last;
        if (do_present_dump) {
            frame->frame_dump = false;
        }
        const vk::ImageLayout swapchain_next_layout =
            overlay ? vk::ImageLayout::eColorAttachmentOptimal
                    : (do_present_dump ? vk::ImageLayout::eTransferSrcOptimal
                                       : vk::ImageLayout::ePresentSrcKHR);
        const vk::AccessFlags swapchain_next_access =
            overlay ? (vk::AccessFlagBits::eColorAttachmentRead |
                       vk::AccessFlagBits::eColorAttachmentWrite)
                    : (do_present_dump ? vk::AccessFlagBits::eTransferRead
                                       : vk::AccessFlagBits::eNone);
        const std::array post_barriers{
            vk::ImageMemoryBarrier{
                .srcAccessMask = vk::AccessFlagBits::eTransferWrite,
                .dstAccessMask = swapchain_next_access,
                .oldLayout = vk::ImageLayout::eTransferDstOptimal,
                .newLayout = swapchain_next_layout,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .image = swapchain_image,
                .subresourceRange = color_range,
            },
            vk::ImageMemoryBarrier{
                .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                .dstAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                .newLayout = vk::ImageLayout::eGeneral,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .image = image,
                .subresourceRange = color_range,
            },
        };
        cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                               vk::PipelineStageFlagBits::eAllCommands,
                               vk::DependencyFlagBits::eByRegion, {}, {}, post_barriers);
        if (overlay) {
            BbOverlay::Render(cmdbuf, swapchain.ImageView(), extent, stereo_mode, frame->width,
                              frame->height);
            const vk::ImageMemoryBarrier after_overlay{
                .srcAccessMask = vk::AccessFlagBits::eColorAttachmentWrite,
                .dstAccessMask = do_present_dump ? vk::AccessFlagBits::eTransferRead
                                                 : vk::AccessFlagBits::eNone,
                .oldLayout = vk::ImageLayout::eColorAttachmentOptimal,
                .newLayout = do_present_dump ? vk::ImageLayout::eTransferSrcOptimal
                                             : vk::ImageLayout::ePresentSrcKHR,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .image = swapchain_image,
                .subresourceRange = color_range,
            };
            cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eColorAttachmentOutput,
                                   do_present_dump ? vk::PipelineStageFlagBits::eTransfer
                                                   : vk::PipelineStageFlagBits::eBottomOfPipe,
                                   vk::DependencyFlagBits::eByRegion, {}, {}, after_overlay);
        }
        if (do_present_dump) {
            const vk::Format sc_fmt = swapchain.GetSurfaceFormat().format;
            const bool present_bgra =
                !swapchain.GetHDR() &&
                (sc_fmt == vk::Format::eB8G8R8A8Unorm || sc_fmt == vk::Format::eB8G8R8A8Srgb);
            DumpRaw(instance, scheduler, cmdbuf, swapchain_image,
                    vk::ImageLayout::eTransferSrcOptimal, extent.width, extent.height, "present",
                    frame->frame_dump_index, present_bgra);
            const vk::ImageMemoryBarrier to_present{
                .srcAccessMask = vk::AccessFlagBits::eTransferRead,
                .dstAccessMask = vk::AccessFlagBits::eNone,
                .oldLayout = vk::ImageLayout::eTransferSrcOptimal,
                .newLayout = vk::ImageLayout::ePresentSrcKHR,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .image = swapchain_image,
                .subresourceRange = color_range,
            };
            cmdbuf.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                                   vk::PipelineStageFlagBits::eBottomOfPipe,
                                   vk::DependencyFlagBits::eByRegion, {}, {}, to_present);
        }
    }
    if (EmulatorSettings.IsVkHostMarkersEnabled()) {
        cmdbuf.endDebugUtilsLabelEXT();
    }

    // Flush vulkan commands.

    SubmitInfo info{};
    info.AddWait(swapchain.GetImageAcquiredSemaphore());
    info.AddWait(frame->ready_semaphore, frame->ready_tick);
    info.AddSignal(swapchain.GetPresentReadySemaphore());
    if (last) {
        // Also covers the generated frames' submissions before it on this queue.
        info.AddSignal(frame->present_done);
    }
    scheduler.Flush(info);

    // Present to swapchain.
    {
        std::scoped_lock submit_lock{Scheduler::submit_mutex};
        if (!swapchain.Present(latency_id)) {
            const u32 win_w = window.GetWidth();
            const u32 win_h = window.GetHeight();
            if (BbStereo::CanPresentExtent(win_w, win_h)) {
                swapchain.Recreate(win_w, win_h);
            }
        }
    }
    return true;
}

Frame* Presenter::GetRenderFrame() {
    // Wait for free presentation frames
    Frame* frame;
    {
        std::unique_lock lock{free_mutex};
        free_cv.wait(lock, [this] { return !free_queue.empty(); });
        LOG_DEBUG(Render_Vulkan, "Got render frame, remaining {}", free_queue.size() - 1);

        // Take the frame from the queue
        frame = free_queue.front();
        free_queue.pop();
    }

    const vk::Device device = instance.GetDevice();
    vk::Result result{};

    const auto wait = [&]() {
        result = device.waitForFences(frame->present_done, false, std::numeric_limits<u64>::max());
        return result;
    };

    // Wait for the presentation to be finished so all frame resources are free
    while (wait() != vk::Result::eSuccess) {
        ASSERT_MSG(result != vk::Result::eErrorDeviceLost,
                   "Device lost during waiting for a frame");
        // Retry if the waiting times out
        if (result == vk::Result::eTimeout) {
            continue;
        }
    }

    if (frame->width != expected_frame_width || frame->height != expected_frame_height ||
        frame->is_hdr != swapchain.GetHDR()) {
        RecreateFrame(frame, expected_frame_width, expected_frame_height);
    }

    return frame;
}

void Presenter::SetExpectedGameSize(s32 width, s32 height) {
    const int stereo_mode = ActiveEffectiveStereoMode();
    const auto next = BbStereo::ExpectedEyeExtent(
        stereo_mode, width, height, expected_ratio, expected_frame_width, expected_frame_height);
    expected_frame_width = next.width;
    expected_frame_height = next.height;
}

} // namespace Vulkan
