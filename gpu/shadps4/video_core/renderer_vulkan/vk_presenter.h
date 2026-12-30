// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching header (vendored shadPS4 + bbport deltas): swapchain frame presenter, temporal upscaler
// handoff, U3 stereo blitter, and M21d/M21e letterbox/resize handler. Read next: gpu/shim/bbgpu.cpp.

#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <deque>
#include <memory>

#include <condition_variable>

#include "bbport_video_pacing.h"
#include "core/libraries/videoout/buffer.h"
#include "video_core/renderer_vulkan/host_passes/fsr_pass.h"
#include "video_core/renderer_vulkan/host_passes/pp_pass.h"
#include "video_core/renderer_vulkan/vk_frame_generation.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_runtime.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/renderer_vulkan/vk_swapchain.h"
#include "video_core/texture_cache/texture_cache.h"

namespace Frontend {
class WindowSDL;
}

namespace AmdGpu {
struct Liverpool;
}

namespace Vulkan {

struct Frame {
    u32 width;
    u32 height;
    VmaAllocation allocation;
    vk::Image image;
    vk::ImageView image_view;
    vk::Fence present_done;
    vk::Semaphore ready_semaphore;
    u64 ready_tick;
    bool is_hdr{false};
    u8 id{};

    /// bbport: frame generation: frames between the previous game frame and this one,
    /// presented before it (FrameGenerator), the first `generated_count` of them.
    struct Generated {
        VmaAllocation allocation{};
        vk::Image image{};
        vk::ImageView view{};
    };
    std::array<Generated, FrameGenerator::MaxGenerated> generated{};
    u32 generated_count{};

    /// bbport: depth-reprojected left/right stereo eye images (when has_stereo_pair is true).
    struct StereoEye {
        VmaAllocation allocation{};
        vk::Image image{};
        vk::ImageView view{};
    };
    StereoEye stereo_left{};
    StereoEye stereo_right{};
    bool has_stereo_pair{false};
    bool frame_dump{false};
    int frame_dump_index{0};
};

enum SchedulerType {
    Draw,
    Present,
    CpuFlip,
};

class Rasterizer;

class Presenter {
public:
    Presenter(Frontend::WindowSDL& window, AmdGpu::Liverpool* liverpool);
    ~Presenter();

    HostPasses::PostProcessingPass::Settings& GetPPSettingsRef() {
        return pp_settings;
    }

    HostPasses::FsrPass::Settings& GetFsrSettingsRef() {
        return fsr_settings;
    }

    Frontend::WindowSDL& GetWindow() const {
        return window;
    }

    Rasterizer& GetRasterizer() const {
        return *rasterizer.get();
    }

    bool IsHDRSupported() const {
        return swapchain.HasHDR();
    }

    void SetHDR(bool enable) {
        if (!IsHDRSupported()) {
            return;
        }
        swapchain.SetHDR(enable);
        pp_settings.hdr = enable ? 1 : 0;
    }

    VideoCore::Image& RegisterVideoOutSurface(
        const Libraries::VideoOut::BufferAttributeGroup& attribute, VAddr cpu_address) {
        vo_buffers_addr.emplace_back(cpu_address);
        auto desc = VideoCore::TextureCache::ImageDesc{attribute, cpu_address};
        const auto image_id = texture_cache.FindImage(desc);
        auto& image = texture_cache.GetImage(image_id);
        image.usage.vo_surface = 1u;
        return image;
    }

    bool IsVideoOutSurface(const AmdGpu::ColorBuffer& color_buffer) const;

    Frame* PrepareFrame(const Libraries::VideoOut::BufferAttributeGroup& attribute,
                        VAddr cpu_address);

    Frame* PrepareBlankFrame(bool present_thread);

    void Present(Frame* frame, bool is_reusing_frame = false, bool is_game_frame = true);
    Frame* PrepareLastFrame();

private:
    Frame* GetRenderFrame();

    void RecreateFrame(Frame* frame, u32 width, u32 height);
    /// bbport: the images frame generation writes for `frame` (its size, made once).
    void EnsureGenerated(Frame* frame);
    void DestroyGenerated(Frame* frame);
    /// bbport: blits `image` (General layout) into a swapchain image with the overlay and
    /// presents it. `last`: the game frame itself, which also signals the frame's fence.
    /// False when the swapchain could not give an image.
    bool PresentImage(Frame* frame, vk::Image image, bool last, u64 latency_id = 0,
                      bool advance_eye = true);

    void SetExpectedGameSize(s32 width, s32 height);
    /// bbport: retained previous-eye image for side-by-side / top-bottom stereo composition.
    void EnsureStereoPrev(u32 width, u32 height, vk::CommandBuffer cmdbuf);
    void DestroyStereoPrev();
    /// bbport: depth-reprojected left/right stereo eye images for `frame`.
    void EnsureStereoEyes(Frame* frame);
    void DestroyStereoEyes(Frame* frame);

private:
    float expected_ratio{1920.0 / 1080.0f};
    u32 expected_frame_width{1920};
    u32 expected_frame_height{1080};

    Frontend::WindowSDL& window;
    Instance instance;
    HostPasses::FsrPass fsr_pass;
    HostPasses::FsrPass::Settings fsr_settings{};
    HostPasses::PostProcessingPass::Settings pp_settings{};
    HostPasses::PostProcessingPass pp_pass;
    AmdGpu::Liverpool* liverpool;
    Scheduler draw_scheduler;
    std::deque<u64> recent_frame_ticks; ///< bbport: BB_FRAMES_AHEAD bound (PrepareFrame)
    Scheduler present_scheduler;
    Scheduler flip_scheduler;
    Swapchain swapchain;
    Runtime runtime;
    std::unique_ptr<Rasterizer> rasterizer;
    VideoCore::TextureCache& texture_cache;
    std::vector<Frame> present_frames;
    std::queue<Frame*> free_queue;
    Frame* last_submit_frame;
    std::mutex free_mutex;
    std::condition_variable free_cv;
    std::condition_variable_any frame_cv;
    std::vector<VAddr> vo_buffers_addr;
    /// bbport: frame generation, and the interval of the game's frames its frames are paced
    /// in (present thread).
    std::unique_ptr<FrameGenerator> frame_generator;
    /// The game's picture before its UI, through the same passes as the frame.
    Frame hudless_frame{};
    BbVideoPacing::FramePaceTracker frame_pace{};
    std::atomic<double> game_frame_ms{BbVideoPacing::DefaultFrameMs}; ///< written by the present thread
    std::atomic<bool> fast_game{false};
    u32 fast_switches{0};
    struct StereoHistory {
        VmaAllocation allocation{};
        vk::Image image{};
        vk::ImageView view{};
        VmaAllocation composite_allocation{};
        vk::Image composite_image{};
        vk::ImageView composite_view{};
        u32 width{0};
        u32 height{0};
        bool valid{false};
    };
    StereoHistory stereo_prev{};
    int stereo_eye{0};
};

} // namespace Vulkan
