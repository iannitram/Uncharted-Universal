// SPDX-License-Identifier: GPL-2.0-or-later
// bbport: temporal upscaling of the guest HDR scene color (docs/upscaler.md). BB_UPSCALER=fsr3
// runs FSR 3.1 (FireBurn/FSR-Vulkan, native Vulkan) on the scene color right before the
// post-processing combine pass, with the scene depth and camera motion vectors, and writes the
// result back so the game's own post, tonemap and UI continue unchanged (Native AA preset).
//
// Guest targets stay at 1920x1080. Host scene targets use output/preset dimensions,
// resized at frame boundaries. At 1080p HDR reconstruction precedes post; other outputs
// reconstruct tonemapped scene proxies before output-size UI/display composition.
// BB_RENDER_RES retains the older startup-patched guest-resolution path.

#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <cstddef>
#include <memory>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

#include "common/types.h"
#include "video_core/renderer_vulkan/vk_common.h"
#include "video_core/renderer_vulkan/vk_dlss.h"
#include "video_core/renderer_vulkan/vk_xess.h"
#include "video_core/renderer_vulkan/vk_fsr4.h"
#include "video_core/renderer_vulkan/host_passes/fsr_pass.h"
#include "video_core/texture_cache/image.h"

struct FfxVkPortableUpscaleContext;

namespace VideoCore {
class TextureCache;
}

namespace Vulkan {

class Instance;
class Scheduler;
class Runtime;
class CameraMotion;
class SceneTargets;
class FrameGenerator;

/// Latches a new upscaler choice at a frame boundary and resets per-provider failure flags when
/// the user switches upscaler. Returns true if the latched upscaler changed.
[[nodiscard]] inline bool LatchUpscalerChoice(int chosen, std::atomic<int>& upscaler_in_use,
                                              bool& failed, bool& fsr4_failed, bool& dlss_failed,
                                              bool& xess_failed) noexcept {
    if (chosen == upscaler_in_use.load(std::memory_order_relaxed)) {
        return false;
    }
    upscaler_in_use.store(chosen, std::memory_order_relaxed);
    failed = false;
    fsr4_failed = false;
    dlss_failed = false;
    xess_failed = false;
    return true;
}

/// Returns true if any entry in `view_cache` holds a non-null image view.
template <typename ViewEntryArray>
[[nodiscard]] inline bool HasCachedViews(const ViewEntryArray& view_cache) noexcept {
    for (const auto& entry : view_cache) {
        if (entry.view) {
            return true;
        }
    }
    return false;
}

/// Tears down `view_cache`: calls `finish()` once before destroying any views when
/// `needs_finish` is true or any entry holds a non-null view, destroys every non-null
/// `entry.view` via `destroy_view(entry.view)`, and resets all entries. Returns the number
/// of destroyed views.
template <typename ViewEntryArray, typename FinishFn, typename DestroyViewFn>
inline std::size_t DestroyCachedViews(ViewEntryArray& view_cache, bool needs_finish,
                                      FinishFn&& finish, DestroyViewFn&& destroy_view) {
    if (needs_finish || HasCachedViews(view_cache)) {
        finish();
    }
    std::size_t destroyed = 0;
    for (auto& entry : view_cache) {
        if (entry.view) {
            destroy_view(entry.view);
            ++destroyed;
        }
        entry = {};
    }
    return destroyed;
}

class TemporalUpscaler {
public:
    TemporalUpscaler(const Instance& instance, Scheduler& scheduler,
                     VideoCore::TextureCache& texture_cache, Runtime& runtime,
                     CameraMotion& camera_motion, SceneTargets& scene_targets);
    ~TemporalUpscaler();

    [[nodiscard]] bool Enabled() const noexcept {
        return enabled;
    }

    /// A draw into a full-size RGBA16F target with the scene depth: the scene color.
    void OnSceneColor(VideoCore::ImageId color);

    /// A blended (transparent) draw into the scene color that is not a full-screen pass: the
    /// first one of a frame snapshots the opaque scene for the reactive mask.
    void OnBlendedSceneDraw();

    /// A full-screen pass into the scene color: after a snapshot, the reactive mask is taken
    /// before it (the fog composite rewrites every pixel).
    void OnSceneComposite();

    /// Before a compute dispatch: the post-processing combine shader triggers the upscale.
    void OnDispatch(u64 cs_hash);

    /// bbport: frame generation takes its depth and motion vectors at the same point.
    void SetFrameGenerator(FrameGenerator* generator) noexcept {
        frame_generator = generator;
    }
    /// Upscaling presets (after BilalReloaded's Uncharted PC port): Uncharted drawn below the
    /// output size (velocity mode, BB_RENDER_RES smaller than BB_OUTPUT_RES, BB_UI_COMPOSITE_PS).
    /// The game copies its finished frame back into the display buffer with that pixel shader
    /// and draws the HUD and menus over it. That copy is replaced by the upscale into a host
    /// display buffer of the output size; the HUD and menu draws after it go there at the output
    /// resolution. True: skip the guest's draw, and the next frame starts here (the rasterizer
    /// calls OnFrameStart).
    bool OnComposite(u64 ps_hash, VideoCore::ImageId color);
    [[nodiscard]] bool CompositeFrames() const noexcept {
        return composite_frames;
    }
    /// bbport: BB_HUDLESS_PS=<pixel shader hash>: the draw that writes the game's finished
    /// picture into the display buffer before the UI (Uncharted). After it, frame generation
    /// copies that target: the frame without UI.
    void OnDrawRecorded(u64 ps_hash, VideoCore::ImageId color);

    /// Start of a frame in the command stream (display pass).
    bool OnFrameStart();
    bool RasterScaling() const;
    /// bbport: LOD bias for scene materials, log2(render / output) while a reduced scene is
    /// upscaled (0 at native size, for TAA and without an upscaler).
    [[nodiscard]] float SceneMipBias() const;
    /// bbport: the state RedirectColor/RedirectDepth/RasterScaling depend on, for memoizing a
    /// draw's render state (Rasterizer::BeginRendering).
    [[nodiscard]] u64 RedirectState() const noexcept {
        return u64(ui_phase) | u64(display_redirect) << 1 | u64(done_this_frame) << 2 |
               u64(ui_color.index) << 8 | u64(ui_depth.index) << 36;
    }


    /// This frame's sub-pixel jitter in pixels (screen x right, y down); zero when off and after
    /// the upscale (post and UI are not jittered).
    [[nodiscard]] std::array<float, 2> Jitter() const noexcept {
        return done_this_frame ? std::array<float, 2>{} : jitter;
    }

    // Scaled presets.

    /// After identifying this draw's targets, before drawing any UI pixels. Menus use
    /// spatial background copy and native UI, without needing scene depth or FSR history.
    void OnDraw(u64 vs_hash, VideoCore::ImageId color, VideoCore::ImageId depth,
                bool native_viewport);

    /// A pass's first color target: the last render-size RGBA8 target before the UI is the
    /// game's finished frame.
    void OnColorTarget(VideoCore::ImageId color);

    struct Target {
        vk::ImageView view;
        vk::ImageLayout layout;
        u32 width, height;
        bool native_ui = false;
    };
    /// Render target redirection (UI passes, display pass): false when not redirected.
    /// `view` is the game's view of the image: redirected views mirror its format (sRGB) and,
    /// for sampling, its channel swizzle.
    bool RedirectColor(VideoCore::ImageId color, const VideoCore::ImageViewInfo& view,
                       Target& target);
    bool RedirectDepth(VideoCore::ImageId depth, Target& target);
    /// A sampled image replaced by the upscaled frame (the display pass).
    bool RedirectSampled(VideoCore::ImageId image, const VideoCore::ImageViewInfo& info,
                         vk::ImageView& view, vk::ImageLayout& layout);
    /// Whether RedirectSampled would replace `image` (it may record a barrier then).
    [[nodiscard]] bool RedirectsSampled(VideoCore::ImageId image) const {
        return display_redirect && image == ui_color;
    }

    /// Presenter: the output-size display buffer standing in for the guest one at `address`.
    struct Display {
        vk::Image image;
        vk::Format format;
        u32 width, height;
    };
    bool DisplayOverride(VAddr address, Display& display);

    /// Consumes this frame's HUDless scene snapshot for depth-reprojected stereo, returning a
    /// cached view in `format` (with alpha swizzled to 1) or null if not captured this frame.
    vk::ImageView ConsumeStereoHudless(vk::Format format, vk::Extent2D& size);

private:
    /// bbport: views of guest images the upscaler reads, kept across frames: FSR 4 registers
    /// images by view in a registry of eight (a new view per frame filled it at Native AA).
    vk::ImageView CachedView(const VideoCore::Image& image, vk::Format format,
                             vk::ImageAspectFlags aspect);
    struct ViewEntry {
        vk::Image image;
        u64 uid = 0;
        vk::Format format{};
        vk::ImageAspectFlags aspect{};
        vk::ImageView view;
        u64 last_use = 0;
    };
    std::array<ViewEntry, 6> view_cache{};
    u64 view_uses = 0;

    void Run();
    /// The scene depth and the game's motion vectors for frame generation (velocity mode).
    void CaptureFrameGen();
    void RunScaled();
    void RunUiOnly(VideoCore::ImageId color, VideoCore::ImageId depth);
    void EnsureUiResources(u32 width, u32 height, vk::Format color, vk::Format depth);
    void PrepareUiDepth(VideoCore::ImageId depth);
    /// Render size below the scaled-preset output size (the resolution patch is on).
    [[nodiscard]] bool Scaled() const;
    /// A target of the patched render size: the game allocates it with aligned dimensions
    /// (a 1916x1078 scene in 1916x1080 targets).
    [[nodiscard]] bool RenderTarget(u32 w, u32 h) const {
        if (!scaled_session) return w == 1920 && h == 1080;
        return w >= render_width && h >= render_height && w < render_width + 8 &&
               h < render_height + 8;
    }
    /// The scene's size inside a `w` x `h` render target: the game's viewport.
    [[nodiscard]] std::array<u32, 2> SceneSize(u32 w, u32 h) const;
    // The scene color is drawn into a reduced SceneTargets proxy (live presets).
    [[nodiscard]] bool ReducedScene(const VideoCore::Image& color) const;
    /// Available and switched on (menu setting, toggle 1 << 24).
    [[nodiscard]] bool Active() const;
    [[nodiscard]] bool ReactiveOn() const;
    bool EnsureResources(u32 width, u32 height, u32 out_width, u32 out_height, bool hdr);
    /// bbport: creates the upscaler's pipelines and (make_context) the FSR 3 context for the expected
    /// scene size on a background thread, so the first 3D scene does not wait for them
    /// (EnsureResources adopts the context when the size matches).
    void StartContextPrecreate(u32 width, u32 height, u32 out_width, u32 out_height, bool hdr,
                               bool make_context);
    void CreatePipelines();
    /// Records the reactive mask pass; false when there is no snapshot this frame.
    bool RecordReactive(vk::ImageView color_view);
    /// FSR 4 is selected, possible in this session (not BB_RENDER_RES) and has not failed.
    [[nodiscard]] bool UseFsr4() const;
    /// bbport: DLSS selected and the bridge is ready (NVIDIA RTX, bbport_dlss.dll).
    [[nodiscard]] bool UseDlss() const;
    /// Records DLSS into `cmdbuf` (output in General). `hdr`: linear scene color input.
    bool RecordDlss(vk::CommandBuffer cmdbuf, const Dlss::Resource& color,
                    const Dlss::Resource& depth, u32 w, u32 h, u32 ow, u32 oh, float frame_ms,
                    bool hdr);
    /// bbport: Intel XeSS selected and libxess.dll is ready.
    [[nodiscard]] bool UseXess() const;
    /// Records XeSS into output_image (General). Moves color, depth and the motion vectors to
    /// ShaderReadOnlyOptimal for it and back to General; on a failure FSR 3 takes over.
    bool RecordXess(vk::CommandBuffer cmdbuf, const Xess::Resource& color,
                    const Xess::Resource& depth, u32 w, u32 h, u32 ow, u32 oh, bool hdr);
    /// Records FSR 4 into output_image; on a permanent failure FSR 3 takes over.
    bool RecordFsr4(vk::CommandBuffer cmdbuf, Fsr4Upscaler::Image color, Fsr4Upscaler::Image depth,
                    u32 w, u32 h, u32 ow, u32 oh, float frame_ms);
    void RecordTaa(vk::CommandBuffer cmdbuf, vk::ImageView color, vk::ImageView depth);
    /// Sharpness above 1 for FSR 3/4 (their RCAS stops at 1): one more RCAS pass over the target
    /// (output_image, or the 8-bit UI image with ldr) in General layout after the upscaler.
    void ExtraSharpen(vk::CommandBuffer cmdbuf, vk::Image target, bool ldr, u32 w, u32 h);

    const Instance& instance;
    Scheduler& scheduler;
    VideoCore::TextureCache& texture_cache;
    Runtime& runtime;
    CameraMotion& camera_motion;
    SceneTargets& scene_targets;
    FrameGenerator* frame_generator = nullptr;
    bool frame_gen_captured = false; ///< this frame's inputs are taken
    u64 hudless_hash = 0;
    /// Frame generation's picture without UI (not upscaled at a patched size): taken once the
    /// game's full-screen passes into the display buffer are done, i.e. at the frame's first UI
    /// draw there or, without one, when the frame is shown. The game's FXAA (6bd1e015 luma,
    /// 749bbec9 into the display buffer) runs after BB_HUDLESS_PS: a copy taken at that pass
    /// differed from the shown frame at every contrasted edge, which DLSS-G took for UI.
    void CaptureHudlessNow(VideoCore::ImageId color, const char* where);
    [[nodiscard]] bool StereoHudlessWanted() const noexcept;
    void CaptureStereoHudless(vk::CommandBuffer cmdbuf, vk::Image source, vk::Format format,
                              u32 w, u32 h);
    bool hudless_pending = false;
    VideoCore::ImageId hudless_color{};
    VAddr hudless_address = 0;
    VideoCore::UniqueImage stereo_hudless_image{};
    std::vector<std::pair<vk::Format, vk::UniqueImageView>> stereo_hudless_views{};
    vk::Format stereo_hudless_format{};
    u32 stereo_hudless_width{0};
    u32 stereo_hudless_height{0};
    bool stereo_hudless_captured{false};
    int applied_preset = -1;
    int applied_upscaler = -1;
    /// bbport: the upscaler in use (a BbSettings::Upscaler): the setting's value latched at frame
    /// boundaries by TakeUpscalerChoice. Everything here reads this one, not BbSettings::Get().upscaler
    /// (which the overlay or BB_PRESET_FILE can change at any moment): a frame's resources and its
    /// upscale dispatch always agree on the same upscaler (Mevlock/uncharted_pc-dev 27749aa7).
    std::atomic<int> upscaler_in_use{0};
    void TakeUpscalerChoice();
    bool dispatched_last_frame = false;
    bool last_active = false, last_jitter = false;


    bool enabled = false;
    bool failed = false;
    u64 trigger_hash = 0x9a9cf8a9;
    VideoCore::ImageId scene_color{};
    bool done_this_frame = false;
    u32 preset_file_frames = 0; ///< BB_PRESET_FILE polling
    int applied_output = -1;
    bool snapshot_taken = false;
    bool opaque_valid = false;
    bool mask_ready = false;
    std::array<float, 2> jitter{};
    u32 jitter_index = 0;
    bool reset = true;
    u64 frame_id = 0;
    std::chrono::steady_clock::time_point last_frame{};

    u32 width = 0, height = 0;             ///< render size
    u32 out_width = 0, out_height = 0;     ///< output size of the context
    bool context_hdr = true;
    u32 target_width = 1920, target_height = 1080; ///< output size of scaled presets
    u64 ui_trigger_vs = 0x34e8a281;
    VideoCore::ImageId ldr_target{};
    VideoCore::ImageId ui_color{}, ui_depth{};
    bool ui_phase = false;         ///< from the upscale to the next display pass
    bool display_redirect = false; ///< the display pass of an upscaled frame
    bool ui_read_barrier = false;
    VideoCore::UniqueImage ui_image;
    VideoCore::UniqueImage ui_depth_image;
    vk::UniqueImageView ui_view;
    vk::UniqueImageView ui_depth_view;
    bool depth_blit = false;
    bool scaled_session = false;
    u32 ui_width = 0, ui_height = 0;
    u32 render_width = 0, render_height = 0;
    vk::Format ui_format = vk::Format::eUndefined;
    vk::Format ui_depth_format = vk::Format::eUndefined;
    /// Views of the port's images in the formats/swizzles the game's views use.
    struct MirrorView {
        vk::Format format;
        vk::ComponentMapping mapping;
        vk::UniqueImageView view;
    };
    vk::ImageView Mirror(vk::Image image, std::vector<MirrorView>& views, vk::Format format,
                         vk::ComponentMapping mapping);
    std::vector<MirrorView> ui_views;
    struct DisplayImage {
        VideoCore::UniqueImage image;
        std::vector<MirrorView> views;
        vk::Format format{};
        u32 width = 0, height = 0;
        bool valid = false;
    };
    std::mutex display_mutex;
    std::unordered_map<VAddr, DisplayImage> displays;
    /// The host buffer for a display buffer at ui_width x ui_height (display_mutex held).
    DisplayImage& HostDisplay(VAddr address, vk::Format format);
    /// Upscales source (the finished frame at the render size) into ui_image; draws into source
    /// go to ui_image after it.
    void UpscaleToUi(VideoCore::ImageId source);
    u64 composite_ps = 0;
    u64 tonemap_ps = 0;               ///< the draw finishing the frame (BB_UI_TONEMAP_PS)
    VideoCore::ImageId tonemap_target{};
    bool tonemap_pending = false;     ///< the next draw upscales tonemap_target
    bool composite_frames = false;  ///< OnComposite replaces the frame's display copy
    bool composite_done = false;    ///< this frame's OnComposite ran: its UI draws follow
    HostPasses::FsrPass fsr1_pass;  ///< FSR 1 (EASU) at OnComposite without a temporal upscale
    bool fsr1_created = false;
    FfxVkPortableUpscaleContext* context = nullptr;
    struct PrecreatedContext {
        FfxVkPortableUpscaleContext* context = nullptr;
        u32 width = 0, height = 0, out_width = 0, out_height = 0;
        bool hdr = false;
    };
    PrecreatedContext precreated{}; ///< written by precreate_thread, read after joining it
    std::jthread precreate_thread;
    bool precreate_started = false;
    bool resources_ready = false; ///< images below match width/height/out size
    bool resources_fsr4 = false;  ///< made for FSR 4 (no FSR 3 context)
    bool resources_taa = false;
    std::unique_ptr<Fsr4Upscaler> fsr4;
    bool fsr4_failed = false;
    bool dlss_failed = false;
    bool xess_failed = false;
    VideoCore::UniqueImage motion_image;
    VideoCore::UniqueImage output_image;
    vk::UniqueImageView motion_view;
    vk::UniqueImageView output_view;
    VideoCore::UniqueImage opaque_image;   ///< scene color before the blended draws
    VideoCore::UniqueImage reactive_image; ///< R8 reactive mask
    vk::UniqueImageView opaque_view;
    vk::UniqueImageView reactive_view;
    vk::UniqueDescriptorSetLayout reactive_desc_layout;
    vk::UniquePipelineLayout reactive_pipeline_layout;
    vk::UniquePipeline reactive_pipeline;
    vk::UniqueDescriptorSetLayout merge_desc_layout;
    vk::UniquePipelineLayout merge_pipeline_layout;
    vk::UniquePipeline merge_pipeline;
    std::array<VideoCore::UniqueImage, 2> taa_history;
    std::array<vk::UniqueImageView, 2> taa_history_views;
    u32 taa_next = 0;
    vk::UniqueSampler taa_sampler;
    vk::UniqueDescriptorSetLayout taa_desc_layout;
    vk::UniquePipelineLayout taa_pipeline_layout;
    vk::UniquePipeline taa_pipeline;
    vk::UniqueDescriptorSetLayout taa_sharpen_desc_layout;
    vk::UniquePipelineLayout taa_sharpen_pipeline_layout;
    vk::UniquePipeline taa_sharpen_pipeline;
    vk::UniquePipeline taa_sharpen_ldr_pipeline;
    // ExtraSharpen: a copy of the upscaled frame (RCAS reads neighbours) and the target views.
    VideoCore::UniqueImage extra_sharpen_image;
    vk::UniqueImageView extra_sharpen_view;
    u32 extra_sharpen_width = 0, extra_sharpen_height = 0;
    vk::UniqueImageView ui_storage_view;
};

} // namespace Vulkan
