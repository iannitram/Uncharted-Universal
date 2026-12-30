// SPDX-FileCopyrightText: Copyright 2024-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <cmath>
#include <mutex>
#include <unordered_map>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <map>
#include <mutex>
#include "core/libraries/videoout/driver.h"
#include <xxhash.h>
#include "video_core/renderer_vulkan/ui_composition.h"
#include "bbgpu.h"
#include "bbport_toggles.h"
#include "video_core/renderer_vulkan/vk_frame_capture.h"
#include "common/debug.h"
#include "core/debug_state.h"
#include "core/emulator_settings.h"
#include "core/memory.h"
#include "shader_recompiler/runtime_info.h"
#include "video_core/amdgpu/liverpool.h"
#include "video_core/amdgpu/pm4_cmds.h"
#include "video_core/buffer_cache/buffer.h"
#include "video_core/buffer_cache/buffer_cache.h"
#include "video_core/renderer_vulkan/liverpool_to_vk.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_pipeline_cache.h"
#include "video_core/renderer_vulkan/vk_rasterizer.h"
#include "video_core/renderer_vulkan/vk_frame_generation.h"
#include "video_core/renderer_vulkan/vk_gpu_profiler.h"
#include "bbport_threads.h"
#include "video_core/renderer_vulkan/vk_runtime.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/renderer_vulkan/vk_vram.h"
#include "video_core/renderer_vulkan/vk_shader_hle.h"
#include "video_core/texture_cache/image_view.h"
#include "video_core/texture_cache/texture_cache.h"

namespace Vulkan {

// bbport diagnosis: BB_CONST_CHECK=<shader hash>: the constants of that shader's draws as they
// were packed for recording (user data, the flattened resource table read through it, constant
// ring copies), compared again before the next fence the guest can see: changes are printed.
namespace {
struct ConstSnapshot {
    std::vector<u32> user_data, flat;
    Shader::PFN_SrtWalker walker;
    std::vector<std::pair<VAddr, std::vector<u8>>> rings;
};
std::mutex const_mutex;
std::vector<ConstSnapshot> const_pending;
u64 const_checked = 0, const_changed = 0, const_printed = 0;
u32 ConstCheckHash() {
    static const u32 hash = [] {
        const char* env = std::getenv("BB_CONST_CHECK");
        return env ? static_cast<u32>(std::strtoull(env, nullptr, 16)) : 0u;
    }();
    return hash;
}
} // namespace

extern bool (*g_draw_pipe_busy)();
extern bool g_gpu_checkpoints;
extern bool g_gpu_markers_amd;
extern VkQueue g_crash_queue;
extern void (*g_gpu_checkpoint_report)();
} // namespace Vulkan
namespace VideoCore {
void EnableFaultHistory();
void PrintFaultHistory(VAddr address, u64 size);
} // namespace VideoCore
namespace Vulkan {

// bbport diagnosis: BB_GPU_CHECKPOINTS=1 — a checkpoint (VK_NV_device_diagnostic_checkpoints)
// before every draw and dispatch; a GPU crash prints the last one each pipeline stage reached,
// with the commands after it (the one the GPU was running when it hung or faulted).
namespace {
struct CheckpointRecord {
    u64 seq;
    const char* kind;
    u64 hashes[2];
    u32 counts[3];
    VAddr args;
    struct Range {
        VAddr address;
        u32 size;
        bool written;
    } buffers[8];
    u32 num_buffers;
};
// The buffers of the command being recorded (Rasterizer::bound_buffers as guest ranges).
thread_local CheckpointRecord::Range checkpoint_buffers[8];
thread_local u32 num_checkpoint_buffers = 0;
constexpr u64 CheckpointRingSize = 1u << 16;
std::unique_ptr<CheckpointRecord[]> checkpoint_ring;
std::atomic<u64> checkpoint_seq{0};

const void* NoteCheckpoint(const char* kind, u64 hash0, u64 hash1, u32 a, u32 b, u32 c,
                           VAddr args) {
    if (!g_gpu_checkpoints) {
        return nullptr;
    }
    const u64 seq = checkpoint_seq.fetch_add(1, std::memory_order_relaxed) + 1;
    auto& record = checkpoint_ring[seq % CheckpointRingSize];
    record = {seq, kind, {hash0, hash1}, {a, b, c}, args};
    record.num_buffers = num_checkpoint_buffers;
    std::copy_n(checkpoint_buffers, num_checkpoint_buffers, record.buffers);
    return reinterpret_cast<const void*>(static_cast<uintptr_t>(seq));
}

void PrintCheckpoint(u64 seq) {
    const auto& r = checkpoint_ring[seq % CheckpointRingSize];
    if (r.seq != seq) {
        std::printf("GPU crash:   #%llu (overwritten)\n", static_cast<unsigned long long>(seq));
        return;
    }
    std::printf("GPU crash:   #%llu %s %016llx %016llx counts %u %u %u",
                static_cast<unsigned long long>(seq), r.kind,
                static_cast<unsigned long long>(r.hashes[0]),
                static_cast<unsigned long long>(r.hashes[1]), r.counts[0], r.counts[1],
                r.counts[2]);
    if (r.args) {
        const auto* words = reinterpret_cast<const u32*>(r.args);
        std::printf(" args 0x%llx = %08x %08x %08x %08x %08x (guest copy)",
                    static_cast<unsigned long long>(r.args), words[0], words[1], words[2],
                    words[3], words[4]);
    }
    std::printf("\n");
    for (u32 i = 0; i < r.num_buffers; ++i) {
        const auto& b = r.buffers[i];
        std::printf("GPU crash:     buffer 0x%llx size 0x%x%s\n",
                    static_cast<unsigned long long>(b.address), b.size,
                    b.written ? " (written)" : "");
        // Linux fork: the guest copy of small buffers (a hung shader's loop counts and limits).
        if (b.size && b.size <= 0x400 && b.address) {
            const auto* words = reinterpret_cast<const u32*>(b.address);
            for (u32 w = 0; w < b.size / 4; w += 8) {
                std::printf("GPU crash:       [%3u]", w);
                for (u32 k = w; k < w + 8 && k < b.size / 4; ++k) {
                    std::printf(" %08x", words[k]);
                }
                std::printf("\n");
            }
        }
        VideoCore::PrintFaultHistory(b.address, b.size);
    }
    if (r.args) {
        VideoCore::PrintFaultHistory(r.args, 64);
    }
}

// Linux fork: AMD markers. Word 0: the last command the GPU started (top of pipe), word 1: the
// last one it finished (bottom of pipe); the low 32 bits of the checkpoint numbers.
std::unique_ptr<VideoCore::Buffer> marker_buffer;

void BeginCheckpoint(vk::CommandBuffer cmdbuf, const void* checkpoint) {
    if (!checkpoint) {
        return;
    }
    if (g_gpu_markers_amd) {
        cmdbuf.writeBufferMarkerAMD(vk::PipelineStageFlagBits::eTopOfPipe, marker_buffer->Handle(),
                                    0, static_cast<u32>(reinterpret_cast<uintptr_t>(checkpoint)));
    } else {
        cmdbuf.setCheckpointNV(checkpoint);
    }
}

void EndCheckpoint(vk::CommandBuffer cmdbuf, const void* checkpoint) {
    if (checkpoint && g_gpu_markers_amd) {
        cmdbuf.writeBufferMarkerAMD(vk::PipelineStageFlagBits::eBottomOfPipe,
                                    marker_buffer->Handle(), 4,
                                    static_cast<u32>(reinterpret_cast<uintptr_t>(checkpoint)));
    }
}

void ReportMarkers() {
    const auto* words = reinterpret_cast<const volatile u32*>(marker_buffer->mapped_data.data());
    const u64 latest = checkpoint_seq.load();
    // Back to full checkpoint numbers: the latest recorded one is never far ahead of the GPU.
    const auto full = [&](u32 low) { return (latest & ~0xffffffffull) | low; };
    const u64 started = full(words[0]), finished = full(words[1]);
    std::printf("GPU crash: the GPU started #%llu and finished #%llu (latest recorded #%llu)\n",
                static_cast<unsigned long long>(started), static_cast<unsigned long long>(finished),
                static_cast<unsigned long long>(latest));
    std::printf("GPU crash: commands after the last finished one (the hang is among them):\n");
    for (u64 s = finished + 1; s && s <= started + 2 && s <= latest && s <= finished + 12; ++s) {
        PrintCheckpoint(s);
    }
}

void ReportCheckpoints() {
    if (g_gpu_markers_amd) {
        ReportMarkers();
        return;
    }
    const auto get = VULKAN_HPP_DEFAULT_DISPATCHER.vkGetQueueCheckpointDataNV;
    if (!g_crash_queue || !get) {
        return;
    }
    u32 count = 0;
    get(g_crash_queue, &count, nullptr);
    std::vector<VkCheckpointDataNV> data(count, {VK_STRUCTURE_TYPE_CHECKPOINT_DATA_NV});
    get(g_crash_queue, &count, data.data());
    const u64 latest = checkpoint_seq.load();
    std::printf("GPU crash: %u checkpoints reached; the latest recorded is #%llu\n", count,
                static_cast<unsigned long long>(latest));
    for (u32 i = 0; i < count; ++i) {
        const u64 seq = reinterpret_cast<uintptr_t>(data[i].pCheckpointMarker);
        std::printf("GPU crash: stage 0x%x reached #%llu:\n", data[i].stage,
                    static_cast<unsigned long long>(seq));
        for (u64 s = seq; s && s <= seq + 3 && s <= latest; ++s) {
            PrintCheckpoint(s);
        }
    }
}
} // namespace

static Shader::PushData MakeUserData(const AmdGpu::Regs& regs) {
    // TODO(roamic): Add support for multiple viewports and geometry shaders when ViewportIndex
    // is encountered and implemented in the recompiler.
    Shader::PushData push_data{};
    push_data.xoffset = regs.viewport_control.xoffset_enable ? regs.viewports[0].xoffset : 0.f;
    push_data.xscale = regs.viewport_control.xscale_enable ? regs.viewports[0].xscale : 1.f;
    push_data.yoffset = regs.viewport_control.yoffset_enable ? regs.viewports[0].yoffset : 0.f;
    push_data.yscale = regs.viewport_control.yscale_enable ? regs.viewports[0].yscale : 1.f;
    return push_data;
}

Rasterizer::Rasterizer(const Instance& instance_, Scheduler& scheduler_, Runtime& runtime_,
                       AmdGpu::Liverpool* liverpool_)
    : instance{instance_}, scheduler{scheduler_}, runtime{runtime_}, page_manager{this},
      buffer_cache{instance, scheduler, runtime, liverpool_, texture_cache, page_manager},
      texture_cache{instance, scheduler, runtime, liverpool_, buffer_cache, page_manager},
      liverpool{liverpool_}, memory{Core::Memory::Instance()},
      pipeline_cache{instance, scheduler, liverpool, buffer_cache.GetSparsePageShift()},
      host_markers_enabled{EmulatorSettings.IsVkHostMarkersEnabled()},
      guest_markers_enabled{EmulatorSettings.IsVkGuestMarkersEnabled()} {
    // Before the rasterizer is bound: Liverpool enqueues buffers only once it sees it.
    draw_prep = std::make_unique<DrawPreparation>(pipeline_cache);
    scene_targets = std::make_unique<SceneTargets>(instance, scheduler, runtime, texture_cache);
    // Object motion first: it fixes the buffer addresses the motion shader variants embed.
    object_motion = std::make_unique<ObjectMotion>(instance, scheduler);
    // bbport: from here the stored pipelines load on background threads (the motion shaders
    // among them need the buffer addresses fixed just above).
    pipeline_cache.StartWarmUp();
    camera_motion = std::make_unique<CameraMotion>(instance, scheduler, texture_cache, runtime);
    camera_motion->SetObjectMotion(object_motion.get());
    upscaler = std::make_unique<TemporalUpscaler>(instance, scheduler, texture_cache, runtime,
                                                  *camera_motion, *scene_targets);
    if (!EmulatorSettings.IsNullGPU()) {
        liverpool->BindRasterizer(this);
    }
    memory->SetRasterizer(this);

    GpuProfiler::Init(instance, scheduler);
    if (g_gpu_checkpoints) {
        checkpoint_ring = std::make_unique<CheckpointRecord[]>(CheckpointRingSize);
        g_gpu_checkpoint_report = &ReportCheckpoints;
        if (g_gpu_markers_amd) {
            marker_buffer = std::make_unique<VideoCore::Buffer>(
                instance, 0, 256, VideoCore::MemoryType::HostCached, "bbport GPU markers");
            std::memset(marker_buffer->mapped_data.data(), 0, 8);
            std::printf("GPU checkpoints: AMD buffer markers before and after every draw and dispatch\n");
        }
        VideoCore::EnableFaultHistory();
    }
    if (DrawPipeWanted()) {
        constant_ring = std::make_unique<ConstantRing>(instance, scheduler);
        draw_pipe = std::make_unique<DrawPipe>(&RunDrawPacket, this);
    }
    // bbport: this thread joins the texture binding helper before it changes image state.
    runtime.SetImageAccessHook(&JoinBindHelper, this);
    scheduler.SetSubmitCallback([this](Vulkan::SubmitInfo& info) {
        runtime.FlushBarriers();
        buffer_cache.SubmitPendingArenaBinds(info);
    });
    static Rasterizer* busy_check;
    busy_check = this;
    g_draw_pipe_busy = [] { return busy_check->OnStageA() && !busy_check->DrawPipeIdle(); };
    Vulkan::Vram::SetReclaim(
        [](void* ctx, u64 needed_bytes, bool aggressive) {
            return static_cast<Rasterizer*>(ctx)->ReclaimVideoMemory(needed_bytes, aggressive);
        },
        this);
}

Rasterizer::~Rasterizer() {
    Vulkan::Vram::ClearReclaim(this);
}

bool Rasterizer::ReclaimVideoMemory(u64 needed_bytes, bool aggressive) {
    if (!IsGpuSideThread()) {
        Vulkan::Vram::urgent.store(true, std::memory_order_relaxed);
        return false;
    }
    DrainDrawPipe();
    return texture_cache.ReclaimMemory(needed_bytes, aggressive) > 0;
}

inline const AmdGpu::Regs& Rasterizer::Regs() const {
    return stage_regs ? *stage_regs : liverpool->regs;
}

inline AmdGpu::CbDbExtent Rasterizer::CbExtent(u32 index) const {
    return stage_regs ? pipe_cb_extent[index] : liverpool->last_cb_extent[index];
}

inline const AmdGpu::ComputeProgram& Rasterizer::CsRegs() const {
    return stage_cs ? *stage_cs : liverpool->GetCsRegs();
}

inline AmdGpu::CbDbExtent Rasterizer::DbExtent() const {
    return stage_regs ? pipe_db_extent : liverpool->last_db_extent;
}

namespace {
/// A tile mode the GPU has (0-26, 31): a T# with another (27-30) is garbage, a resource
/// table read before the game filled it (it reached GetArrayMode's unreachable and stopped
/// the game: tile mode 28, 2026-11-11).
bool IsKnownTileMode(AmdGpu::TileMode mode) {
    const u32 value = static_cast<u32>(mode);
    return value <= static_cast<u32>(AmdGpu::TileMode::Thick3DXThick) ||
           mode == AmdGpu::TileMode::DisplayLinearGeneral;
}
/// magic_enum::enum_contains, from a table: it scans every enumerator (per texture per draw).
bool IsKnownFormat(AmdGpu::DataFormat data_fmt, AmdGpu::NumberFormat num_fmt) {
    static const auto tables = [] {
        std::pair<std::array<bool, 256>, std::array<bool, 256>> t{};
        for (const auto value : magic_enum::enum_values<AmdGpu::DataFormat>()) {
            if (static_cast<u32>(value) < 256) {
                t.first[static_cast<u32>(value)] = true;
            }
        }
        for (const auto value : magic_enum::enum_values<AmdGpu::NumberFormat>()) {
            if (static_cast<u32>(value) < 256) {
                t.second[static_cast<u32>(value)] = true;
            }
        }
        return t;
    }();
    const u32 d = static_cast<u32>(data_fmt), n = static_cast<u32>(num_fmt);
    return d < 256 && n < 256 && tables.first[d] && tables.second[n];
}

enum class DrawFilterAction {
    Pass,
    EliminateFastClear,
    FmaskDecompress,
    Resolve,
    SkipPrimitiveNone,
    DepthStencilCopy,
};

struct DrawFilterDecision {
    DrawFilterAction action{DrawFilterAction::Pass};
    bool depth_copy{false};
    bool stencil_copy{false};
};

DrawFilterDecision ClassifyDrawFilter(const AmdGpu::Regs& regs) {
    using Mode = AmdGpu::ColorControl::OperationMode;
    switch (regs.color_control.mode) {
    case Mode::EliminateFastClear:
        return {DrawFilterAction::EliminateFastClear};
    case Mode::FmaskDecompress:
        return {DrawFilterAction::FmaskDecompress};
    case Mode::Resolve:
        return {DrawFilterAction::Resolve};
    default:
        break;
    }
    if (regs.primitive_type == AmdGpu::PrimitiveType::None) {
        return {DrawFilterAction::SkipPrimitiveNone};
    }
    const bool cb_disabled = regs.color_control.mode == Mode::Disable;
    const bool depth_copy =
        regs.depth_render_override.force_z_dirty && regs.depth_render_override.force_z_valid &&
        regs.depth_buffer.DepthValid() && regs.depth_buffer.DepthWriteValid() &&
        regs.depth_buffer.DepthAddress() != regs.depth_buffer.DepthWriteAddress();
    const bool stencil_copy =
        regs.depth_render_override.force_stencil_dirty &&
        regs.depth_render_override.force_stencil_valid && regs.depth_buffer.StencilValid() &&
        regs.depth_buffer.StencilWriteValid() &&
        regs.depth_buffer.StencilAddress() != regs.depth_buffer.StencilWriteAddress();
    if (cb_disabled && (depth_copy || stencil_copy)) {
        return {DrawFilterAction::DepthStencilCopy, depth_copy, stencil_copy};
    }
    return {DrawFilterAction::Pass};
}

/// Returns the scheduler's BindState when BindStateCache dedup is enabled, or invalidates it and
/// returns nullptr when disabled so callers always emit the bind command.
BindState* ActiveBindState(Scheduler& scheduler) {
    auto& bind_state = scheduler.GetBindState();
    if (BbToggle::Disabled2(BbToggle::BindStateCache)) {
        bind_state.Invalidate();
        return nullptr;
    }
    return &bind_state;
}

bool ShouldBindPipeline(Scheduler& scheduler, vk::PipelineBindPoint bind_point,
                        vk::Pipeline handle) {
    auto* bind_state = ActiveBindState(scheduler);
    return !bind_state || bind_state->ShouldBindPipeline(bind_point, handle);
}
} // namespace

bool Rasterizer::FilterDraw() {
    const auto decision = ClassifyDrawFilter(Regs());
    switch (decision.action) {
    case DrawFilterAction::EliminateFastClear:
        // Clears the render target if FCE is launched before any draws
        EliminateFastClear();
        return false;
    case DrawFilterAction::FmaskDecompress:
        // TODO: check for a valid MRT1 to promote the draw to the resolve pass.
        LOG_TRACE(Render_Vulkan, "FMask decompression pass skipped");
        ScopedMarkerInsert("FmaskDecompress");
        return false;
    case DrawFilterAction::Resolve:
        LOG_TRACE(Render_Vulkan, "Resolve pass");
        Resolve();
        return false;
    case DrawFilterAction::SkipPrimitiveNone:
        LOG_TRACE(Render_Vulkan, "Primitive type 'None' skipped");
        ScopedMarkerInsert("PrimitiveTypeNone");
        return false;
    case DrawFilterAction::DepthStencilCopy:
        // Games may disable color buffer and enable force depth/stencil dirty and valid to
        // do a copy from one depth-stencil surface to another, without a pixel shader.
        // We need to detect this case and perform the copy, otherwise it will have no effect.
        LOG_TRACE(Render_Vulkan, "Performing depth-stencil override copy");
        DepthStencilCopy(decision.depth_copy, decision.stencil_copy);
        return false;
    case DrawFilterAction::Pass:
        return true;
    }
    return true;
}

template <typename... Parts>
VideoCore::ImageId Rasterizer::FindTargetMemoized(VideoCore::TextureCache::ImageDesc& desc,
                                                  LastTarget& last, auto&& make_desc,
                                                  const Parts&... parts) {
    static_assert((sizeof(Parts) + ...) <= 256, "target memo key too large");
    std::array<u8, 256> key{};
    u32 key_size = 0;
    const auto append = [&](const auto& part) {
        std::memcpy(key.data() + key_size, &part, sizeof(part));
        key_size += sizeof(part);
    };
    (append(parts), ...);
    const u64 generation = texture_cache.RegistryGeneration();
    const bool memo_enabled = !BbToggle::Disabled(BbToggle::TextureBindingMemo);
    if (memo_enabled && last.generation == generation && last.key_size == key_size &&
        std::memcmp(last.key.data(), key.data(), key_size) == 0) {
        texture_cache.MarkFound(last.image_id);
        return last.image_id;
    }
    const auto remember = [&](VideoCore::ImageId image_id) {
        last.key = key;
        last.key_size = key_size;
        last.generation = generation;
        last.image_id = image_id;
    };
    u64 hash = 0xCBF29CE484222325ull;
    for (u32 i = 0; i < key_size; i += 8) {
        u64 word;
        std::memcpy(&word, key.data() + i, 8);
        hash = (hash ^ word) * 0x100000001B3ull;
        hash ^= hash >> 29;
    }
    auto& memo = target_memo[hash % target_memo.size()];
    if (memo.generation == generation && memo.key_size == key_size &&
        std::memcmp(memo.key.data(), key.data(), key_size) == 0 && memo_enabled) {
        desc = memo.desc;
        texture_cache.MarkFound(memo.image_id);
        remember(memo.image_id);
        return memo.image_id;
    }
    make_desc();
    const VideoCore::ImageId image_id = texture_cache.FindImage(desc);
    if (generation == texture_cache.RegistryGeneration()) {
        memo.key = key;
        memo.key_size = key_size;
        memo.generation = generation;
        memo.image_id = image_id;
        memo.desc = desc;
        remember(image_id);
    } else {
        last.generation = ~0ULL;
    }
    return image_id;
}

void Rasterizer::PrepareRenderState(const GraphicsPipeline* pipeline) {
    // Prefetch render targets to handle overlaps with bound textures (e.g. mipgen)
    const auto& key = pipeline->GetGraphicsKey();
    const auto& regs = Regs();
    if (regs.color_control.degamma_enable) {
        LOG_WARNING(Render_Vulkan, "Color buffers require gamma correction");
    }

    const bool skip_cb_binding =
        regs.color_control.mode == AmdGpu::ColorControl::OperationMode::Disable;
    for (s32 cb = 0; cb < std::bit_width(key.mrt_mask); ++cb) {
        auto& [image_id, desc] = cb_descs[cb];
        const auto& col_buf = regs.color_buffers[cb];
        const u32 target_mask = regs.color_target_mask.GetMask(cb);
        if (skip_cb_binding || !col_buf || !target_mask || (key.mrt_mask & (1 << cb)) == 0) {
            image_id = {};
            continue;
        }
        const auto& hint = CbExtent(cb);
        const u32 tag = 1;
        image_id = bound_images.emplace_back(FindTargetMemoized(
            desc, last_targets[cb], [&] { std::construct_at(&desc, col_buf, hint); }, tag,
            col_buf, hint));
        auto& image = texture_cache.GetImage(image_id);
        image.binding.is_target = 1u;
    }

    if ((regs.depth_control.depth_enable && regs.depth_buffer.DepthValid()) ||
        (regs.depth_control.stencil_enable && regs.depth_buffer.StencilValid())) {
        const auto htile_address = regs.depth_htile_data_base.GetAddress();
        const auto& hint = DbExtent();
        auto& [image_id, desc] = db_desc;
        const u32 tag = 2;
        image_id = bound_images.emplace_back(FindTargetMemoized(
            desc, last_targets[AmdGpu::NUM_COLOR_BUFFERS],
            [&] {
                std::construct_at(&desc, regs.depth_buffer, regs.depth_view, regs.depth_control,
                                  htile_address, hint);
            },
            tag, regs.depth_buffer, regs.depth_view, regs.depth_control, htile_address, hint));
        auto& image = texture_cache.GetImage(image_id);
        image.binding.is_target = 1u;
    } else {
        db_desc.first = {};
    }
    // bbport: the G-buffer pass (5+ color targets) holds the scene depth, and its constants the
    // main camera (shadow passes bind the same layout with the light's camera).
    gbuffer_draw = camera_motion->Enabled() && std::popcount(key.mrt_mask) >= 5 && db_desc.first;
    if (gbuffer_draw) {
        camera_motion->OnGBufferPass(db_desc.first);
    } else if (camera_motion->VelocityMode() && db_desc.first && !camera_motion->Depth()) {
        // Uncharted: no G-buffer of 5 targets. The frame's first pass at the render size that
        // is depth-only (U1's prepass) or draws RGBA16F color (U2's first scene pass) holds the
        // scene depth. The render size is the patched one (BB_SCENE_SIZE, render resolution).
        const auto& depth = texture_cache.GetImage(db_desc.first);
        const auto [scene_w, scene_h] = camera_motion->SceneSize();
        bool scene_pass = !cb_descs[0].first;
        if (cb_descs[0].first) {
            const auto& color = texture_cache.GetImage(cb_descs[0].first);
            scene_pass = color.info.pixel_format == vk::Format::eR16G16B16A16Sfloat &&
                         color.info.size.width == scene_w && color.info.size.height == scene_h;
        }
        if (scene_pass && depth.info.size.width == scene_w && depth.info.size.height == scene_h &&
            (depth.info.pixel_format == vk::Format::eD32SfloatS8Uint ||
             depth.info.pixel_format == vk::Format::eD32Sfloat)) {
            camera_motion->OnGBufferPass(db_desc.first);
        }
    }
    if (upscaler->Enabled() && cb_descs[0].first) {
        upscaler->OnColorTarget(cb_descs[0].first);
    }
    // bbport: scene color: a full-size RGBA16F target drawn with the scene depth.
    if (upscaler->Enabled() && db_desc.first && db_desc.first == camera_motion->Depth() &&
        cb_descs[0].first && std::popcount(key.mrt_mask) <= 2) {
        const auto& color = texture_cache.GetImage(cb_descs[0].first);
        const auto& depth = texture_cache.GetImage(db_desc.first);
        if (color.info.pixel_format == vk::Format::eR16G16B16A16Sfloat &&
            color.info.size.width == depth.info.size.width &&
            color.info.size.height == depth.info.size.height) {
            upscaler->OnSceneColor(cb_descs[0].first);
            // Blended geometry without depth writes (not full-screen passes): transparents and
            // effects start. Blended layers writing depth (decals, wet/blood ground) are
            // surfaces and stay in the history.
            if (regs.blend_control[0].enable && !regs.color_buffers[0].info.blend_bypass &&
                !regs.depth_control.depth_write_enable &&
                (regs.num_indices > 6 || regs.num_instances.NumInstances() > 1)) {
                upscaler->OnBlendedSceneDraw();
            } else if (regs.num_indices <= 6 && regs.num_instances.NumInstances() <= 1) {
                // A full-screen pass over the scene (the fog composite): the transparents are in.
                upscaler->OnSceneComposite();
            }
        }
    }
}

static std::pair<u32, u32> GetDrawOffsets(
    const AmdGpu::Regs& regs, const Shader::Info& info,
    const std::optional<Shader::Gcn::FetchShaderData>& fetch_shader) {
    u32 vertex_offset = regs.index_offset;
    u32 instance_offset = 0;
    if (fetch_shader) {
        if (vertex_offset == 0 && fetch_shader->vertex_offset_sgpr != -1) {
            vertex_offset = info.UserData()[fetch_shader->vertex_offset_sgpr];
        }
        if (fetch_shader->instance_offset_sgpr != -1) {
            instance_offset = info.UserData()[fetch_shader->instance_offset_sgpr];
        }
    }
    return {vertex_offset, instance_offset};
}

void Rasterizer::EliminateFastClear() {
    auto& col_buf = Regs().color_buffers[0];
    if (!col_buf || !col_buf.info.fast_clear) {
        return;
    }
    VideoCore::TextureCache::ImageDesc desc(col_buf, CbExtent(0));
    const auto image_id = texture_cache.FindImage(desc);
    const auto& image_view = texture_cache.FindRenderTarget(image_id, desc);
    if (!texture_cache.IsMetaCleared(col_buf.CmaskAddress(), col_buf.view.slice_start)) {
        return;
    }
    for (u32 slice = col_buf.view.slice_start; slice <= col_buf.view.slice_max; ++slice) {
        texture_cache.TouchMeta(col_buf.CmaskAddress(), slice, false);
    }
    auto& image = texture_cache.GetImage(image_id);
    const auto clear_value = LiverpoolToVK::ColorBufferClearValue(col_buf);

    ScopeMarkerBegin(fmt::format("EliminateFastClear:MRT={:#x}:M={:#x}", col_buf.Address(),
                                 col_buf.CmaskAddress()));
    runtime.ClearImage(&image, desc.view_info.range, clear_value);
    ScopeMarkerEnd();
}

// bbport: two-stage draw pipeline (vk_draw_pipe.h). Packet layout, 8-byte aligned parts:
// DrawPacket, u16 block indices, u32 block words (RegDirty::BlockWords each), then per stage a
// PacketStage with its user data and flattened user data, then (verification) the full file.
namespace {
enum class PacketKind : u32 { Draw, Task, Dispatch, Special, Indirect, IndirectDispatch };
struct TaskPacket {
    PacketKind kind;
    u32 size;
    Rasterizer::OrderedTask task;
};
struct DrawPacket {
    PacketKind kind;
    const Pipeline* pipeline;
    const PreparedDraw* prepared;
    u32 index_offset;
    u8 is_indexed;
    u8 regs_reset;
    u16 num_blocks;
    u32 num_stages;
    u32 verify;
    std::array<AmdGpu::CbDbExtent, AmdGpu::NUM_COLOR_BUFFERS> cb_extent;
    AmdGpu::CbDbExtent db_extent;
    u64 ring_end; ///< constant ring position after this packet's copies
};
struct PacketStage {
    const Shader::Info* info;
    VAddr pgm_base;
    u32 ud_size;
    u32 flat_size;
    u32 num_ring;
    u32 pad;
};
constexpr u32 AlignPacket(u32 size) {
    return (size + 7) & ~7u;
}
u32 VerifyInterval() {
    static const u32 interval = [] {
        const char* env = std::getenv("BB_PIPE_VERIFY");
        return env ? static_cast<u32>(std::strtoul(env, nullptr, 10)) : 0u;
    }();
    return interval;
}
} // namespace

bool Rasterizer::DrawPipeWanted() {
    const char* env = std::getenv("BB_DRAW_PIPE");
    if (env && env[0]) {
        return env[0] == '1';
    }
    // Stage B spins while draws flow. Measured ahead with 16 threads (+19%) and with 4 cores /
    // 8 threads (taskset, Steam Deck-like: +18%).
    return BbThreads::Available() >= 8;
}

bool Rasterizer::UseDrawPipe() const {
    return draw_pipe && !host_markers_enabled && !BbToggle::Disabled(BbToggle::DrawPipeline);
}

bool Rasterizer::OnStageA() const {
#ifdef _WIN32
    // bbport (Windows): libc++ compares std::thread::id through winpthreads' pthread_equal,
    // which asks the kernel (GetThreadId) for both threads: two system calls per check, many
    // per draw. The numeric thread id comes from the TEB.
    return static_cast<u32>(gettid()) == liverpool->GetGpuCommandProcessorThreadId();
#else
    return std::this_thread::get_id() == liverpool->GetGpuCommandProcessorThread();
#endif
}

namespace {
/// Stage A: cycles waited per drain site (BB_FRAME_STATS), keyed by function name and line.
std::unordered_map<const char*, std::unordered_map<u32, u64>> drain_sites;
} // namespace

void Rasterizer::TimedHostWait(bool deferred_signals, u32 line, const char* function) {
    deferred_signals ? scheduler.WaitDeferredSignals(line, function)
                     : scheduler.WaitHostCopies(line, function);
}

void Rasterizer::DrainDrawPipe(u32 reason, u32 line, const char* function) {
    if (!draw_pipe || !OnStageA()) {
        return;
    }
    static const bool stats = std::getenv("BB_FRAME_STATS") != nullptr;
    if (!stats) {
        draw_pipe->Drain(reason);
        return;
    }
    const u64 before = draw_pipe->drain_cycles;
    draw_pipe->Drain(reason);
    if (const u64 waited = draw_pipe->drain_cycles - before) {
        drain_sites[function][line] += waited;
    }
}

bool Rasterizer::IsGpuSideThread() const {
    return OnStageA() || DrawPipe::OnStageB();
}

bool Rasterizer::IsGpuSideThreadId(u32 tid) const {
    // The userfaultfd thread handles the fault while the faulting thread waits: without locks
    // only if that thread owns the caches. The GPU command thread does not while the draw
    // recording thread may be running, so its faults take the locked path of guest threads.
    if (draw_pipe) {
        return tid == draw_pipe->StageBThreadId();
    }
    return tid == liverpool->GetGpuCommandProcessorThreadId();
}

void Rasterizer::NotePendingGpuWrite(VAddr address, u64 size) {
    if (!draw_pipe || !size) {
        return;
    }
    // Draws write the same buffers over and over: an entry for the range only moves on.
    // bbport (Mevlock, U2 chapter 1 train flash): Head() is where the packet being prepared
    // starts, and Reached(Head()) holds as soon as the packet before it has run. A write noted by
    // PostDraw before its packet is committed (a draw's or dispatch's written resources) counted
    // as done while that packet had not run: a copy shader the recording thread runs on the CPU
    // wrote a material constant after stage A had walked the resource tables holding it into a
    // later draw, and the train's platform flashed white for a frame. One past the start: done
    // once this packet has run. BB_PENDING_NOTE_FIX=0: as before.
    static const bool note_fix = [] {
        const char* env = std::getenv("BB_PENDING_NOTE_FIX");
        return !(env && env[0] == '0');
    }();
    const u64 position = draw_pipe->Head() + (note_fix && notes_before_commit ? 1 : 0);
    const VAddr end = address + size;
    for (auto& write : pending_writes) {
        if (address <= write.end && write.begin <= end) {
            write.begin = std::min(write.begin, address);
            write.end = std::max(write.end, end);
            write.position = position;
            pending_min = std::min(pending_min, address);
            pending_max = std::max(pending_max, end);
            return;
        }
    }
    pending_writes.push_back({address, end, position});
    pending_min = std::min(pending_min, address);
    pending_max = std::max(pending_max, end);
}

bool Rasterizer::PendingWriteOverlaps(VAddr address, u64 size) {
    if (pending_writes.empty() || address >= pending_max || address + size <= pending_min) {
        return false;
    }
    // Now and then drop entries whose writes the recording thread has done: the bounds shrink.
    if ((++pending_checks & 63) == 0) {
        std::erase_if(pending_writes, [&](const PendingWrite& write) {
            return draw_pipe->Reached(write.position);
        });
        pending_min = ~VAddr{0};
        pending_max = 0;
        for (const auto& write : pending_writes) {
            pending_min = std::min(pending_min, write.begin);
            pending_max = std::max(pending_max, write.end);
        }
    }
    const VAddr end = address + size;
    for (const auto& write : pending_writes) {
        if (address < write.end && write.begin < end && !draw_pipe->Reached(write.position)) {
            return true;
        }
    }
    return false;
}

namespace {

// M21c (#897): scales the 864-byte scene camera projection (and inverse / pre-multiplied VP blocks)
// in GPU-bound constant copies so taller-than-16:9 screens expand vertical FOV (Vert+, 1 / fov.vertical)
// instead of cropping horizontally (Hor-), while leaving guest RAM and shadow cascades untouched.
bool ScaleSceneConstantsForFov(float* c) {
    static const bool enabled = [] {
        const char* env = std::getenv("BB_FOV_PROJ_SCALE");
        return !(env && env[0] == '0');
    }();
    if (!enabled || c[0] != 3000.0f || c[4] < 64.0f || c[5] < 64.0f ||
        std::abs(c[1] * c[0] - 1.0f) > 1e-3f) {
        return false;
    }
    const float orig_px = c[52];
    const float orig_py = c[57];
    if (!std::isfinite(orig_px) || !std::isfinite(orig_py) || orig_px == 0.0f || orig_py == 0.0f) {
        return false;
    }
    const BbFovScale fov = bbgpu_fov_scale();
    constexpr float kNativeAspect = 16.0f / 9.0f;
    const float proj_aspect = std::abs(orig_py / orig_px);
    float sx = 1.0f;
    float sy = 1.0f;
    if (fov.mode == 2 && fov.vertical > 1.0f) {
        const float inv_v = 1.0f / fov.vertical;
        sx = proj_aspect < kNativeAspect * 0.99f ? inv_v : 1.0f;
        sy = inv_v;
    } else if (fov.mode == 1 && fov.horizontal > 1.0f) {
        if (std::abs(proj_aspect - kNativeAspect) <= kNativeAspect * 0.015f) {
            sx = 1.0f / fov.horizontal;
        }
    }
    if (sx == 1.0f && sy == 1.0f) {
        return false;
    }
    const float orig_inv_px = c[36];
    const float orig_inv_py = c[41];
    for (const u32 base : {20u, 68u, 84u, 96u}) {
        float* m = c + base;
        const bool row3_matches_v2 =
            std::abs(m[12] - c[16]) < 1e-3f && std::abs(m[13] - c[17]) < 1e-3f &&
            std::abs(m[14] - c[18]) < 1e-3f && std::abs(m[15] - c[19]) < 1e-2f;
        const float exp_m0 = orig_px * c[8] + c[54] * c[16];
        const float exp_m4 = orig_py * c[12] + c[58] * c[16];
        if (row3_matches_v2 && std::abs(m[0] - exp_m0) < 1e-2f &&
            std::abs(m[4] - exp_m4) < 1e-2f) {
            for (u32 col = 0; col < 4; ++col) {
                const float jx = c[54] * c[16 + col];
                const float jy = c[58] * c[16 + col];
                m[col] = (m[col] - jx) * sx + jx;
                m[4 + col] = (m[4 + col] - jy) * sy + jy;
            }
            continue;
        }
        if (orig_inv_px != 0.0f && orig_inv_py != 0.0f &&
            std::abs(m[0] - c[180] * orig_inv_px) < 1e-3f &&
            std::abs(m[4] - c[184] * orig_inv_px) < 1e-3f &&
            std::abs(m[8] - c[188] * orig_inv_px) < 1e-3f &&
            std::abs(m[1] - c[181] * orig_inv_py) < 1e-3f &&
            std::abs(m[5] - c[185] * orig_inv_py) < 1e-3f &&
            std::abs(m[9] - c[189] * orig_inv_py) < 1e-3f) {
            for (u32 row = 0; row < 4; ++row) {
                m[row * 4 + 0] /= sx;
                m[row * 4 + 1] /= sy;
            }
        }
    }
    c[52] = orig_px * sx;
    c[57] = orig_py * sy;
    if (std::abs(orig_inv_px * orig_px - 1.0f) < 2e-2f) {
        c[36] = orig_inv_px / sx;
    }
    if (std::abs(orig_inv_py * orig_py - 1.0f) < 2e-2f) {
        c[41] = orig_inv_py / sy;
    }
    return true;
}

} // namespace

void Rasterizer::CollectRingBindings(const Shader::Info& stage, const PreparedDraw* prepared,
                           boost::container::static_vector<RingBinding, Shader::NUM_BUFFERS>& out) {
    const PreparedStage* prepared_stage = nullptr;
    if (prepared && !BbToggle::Disabled(BbToggle::PreparedResources)) {
        for (u32 i = 0; i < prepared->num_stages; ++i) {
            const auto& candidate = prepared->stages[i];
            if (&candidate.program->info == &stage &&
                candidate.num_buffers == stage.buffers.size()) {
                prepared_stage = &candidate;
                break;
            }
        }
    }
    const u64 alignment = std::max<u64>(instance.StorageMinAlignment(),
                                        instance.UniformMinAlignment());
    const auto copy = [&](u32 index, const void* source, VAddr address, u64 size) {
        const auto offset = constant_ring->Allocate(size, alignment);
        if (!offset) {
            return;
        }
        u8* dst = constant_ring->Data(*offset);
        if (source) {
            std::memcpy(dst, source, size);
        } else {
            memory->CopySparseMemory(address, dst, size);
        }
        if (address && size == 864) {
            ScaleSceneConstantsForFov(reinterpret_cast<float*>(dst));
        }
        constant_ring->Flush(*offset, size);
        out.push_back({index, static_cast<u32>(size), *offset, address});
    };
    for (u32 index = 0; index < stage.buffers.size(); ++index) {
        const auto& desc = stage.buffers[index];
        if (desc.IsSpecial()) {
            if (desc.buffer_type == Shader::BufferType::Flatbuf &&
                !stage.flattened_ud_buf.empty()) {
                copy(index, stage.flattened_ud_buf.data(), 0,
                     stage.flattened_ud_buf.size() * sizeof(u32));
            }
            continue;
        }
        const auto vsharp = prepared_stage ? prepared_stage->buffer_sharps[index]
                                           : desc.GetSharp(stage);
        const VAddr address = vsharp.base_address;
        if (address == 0 || vsharp.GetSize() == 0) {
            continue;
        }
        const u64 size = memory->ClampRangeSize(address, vsharp.GetSize());
        if (desc.is_written) {
            NotePendingGpuWrite(address, size);
            continue;
        }
        // The stream path of BufferCache::ObtainBuffer, taken here: small, read-only, not
        // written by the GPU (now or by work still queued for the recording thread).
        if (size == 0 || size > VideoCore::BufferCache::STREAM_THRESHOLD ||
            buffer_cache.IsRegionGpuModified(address, size) || PendingWriteOverlaps(address, size)) {
            continue;
        }
        copy(index, nullptr, address, size);
    }
}

void Rasterizer::PostDraw(const Pipeline* pipeline, const PreparedDraw* used_prepared,
                          bool is_indexed, u32 index_offset, const AmdGpu::ComputeProgram* cs,
                          const IndirectDraw* indirect) {
    auto& dirty = liverpool->pipe_dirty;
    if (!pipe_synced) {
        // Stage B has not run yet: its register copy starts as this one.
        pipe_regs = liverpool->regs;
        dirty.Clear();
        pipe_synced = true;
    }
    std::array<u16, AmdGpu::RegDirty::NumBlocks> blocks;
    u32 num_blocks = 0;
    // RegDirty::ForEachBlock walks marked bits with countr_zero instead of scanning all blocks.
    dirty.ForEachBlock([&](u32 block) { blocks[num_blocks++] = static_cast<u16>(block); });
    const auto stages =
        pipeline ? pipeline->GetStages() : std::span<const Shader::Info* const>{};
    // Constants: copied here into the ring, the recording thread only binds them.
    thread_local std::array<boost::container::static_vector<RingBinding, Shader::NUM_BUFFERS>,
                            Shader::MaxStageTypes>
        rings;
    u32 num_stages = 0;
    u32 size = sizeof(DrawPacket) + AlignPacket(num_blocks * sizeof(u16)) +
               num_blocks * AmdGpu::RegDirty::BlockWords * sizeof(u32);
    notes_before_commit = true;
    for (const auto* stage : stages) {
        if (stage) {
            auto& ring = rings[num_stages];
            ring.clear();
            if (constant_ring && !BbToggle::Disabled(BbToggle::ConstantRing)) {
                CollectRingBindings(*stage, used_prepared, ring);
            }
            ++num_stages;
            size += sizeof(PacketStage) +
                    AlignPacket(u32(stage->user_data.size() + stage->flattened_ud_buf.size()) *
                                sizeof(u32)) +
                    u32(ring.size() * sizeof(RingBinding));
        }
    }
    if (cs) {
        size += AlignPacket(sizeof(AmdGpu::ComputeProgram));
    }
    if (indirect) {
        size += AlignPacket(sizeof(IndirectDraw));
    }
    const u32 interval = VerifyInterval();
    const bool verify = interval && (draw_pipe->packets % interval) == 0;
    if (verify) {
        size += sizeof(AmdGpu::Regs);
    }

    u8* out = draw_pipe->Begin(size);
    u8* const start = out;
    auto& packet = *reinterpret_cast<DrawPacket*>(out);
    packet.kind = cs         ? (indirect ? PacketKind::IndirectDispatch : PacketKind::Dispatch)
                  : indirect ? PacketKind::Indirect
                  : pipeline ? PacketKind::Draw
                             : PacketKind::Special;
    packet.pipeline = pipeline;
    packet.prepared = used_prepared;
    packet.index_offset = index_offset;
    packet.is_indexed = is_indexed;
    packet.regs_reset = dirty.reset;
    packet.num_blocks = static_cast<u16>(num_blocks);
    packet.num_stages = num_stages;
    packet.verify = verify;
    packet.cb_extent = liverpool->last_cb_extent;
    packet.db_extent = liverpool->last_db_extent;
    packet.ring_end = constant_ring ? constant_ring->Position() : 0;
    out += sizeof(DrawPacket);
    std::memcpy(out, blocks.data(), num_blocks * sizeof(u16));
    out += AlignPacket(num_blocks * sizeof(u16));
    for (u32 i = 0; i < num_blocks; ++i) {
        std::memcpy(out,
                    liverpool->regs.reg_array.data() + blocks[i] * AmdGpu::RegDirty::BlockWords,
                    AmdGpu::RegDirty::BlockWords * sizeof(u32));
        out += AmdGpu::RegDirty::BlockWords * sizeof(u32);
    }
    u32 stage_index = 0;
    for (const auto* stage : stages) {
        if (!stage) {
            continue;
        }
        const auto& ring = rings[stage_index++];
        auto& header = *reinterpret_cast<PacketStage*>(out);
        header = {stage,
                  stage->pgm_base,
                  static_cast<u32>(stage->user_data.size()),
                  static_cast<u32>(stage->flattened_ud_buf.size()),
                  static_cast<u32>(ring.size()),
                  0};
        out += sizeof(PacketStage);
        std::memcpy(out, ring.data(), ring.size() * sizeof(RingBinding));
        out += ring.size() * sizeof(RingBinding);
        std::memcpy(out, stage->user_data.data(), stage->user_data.size_bytes());
        std::memcpy(out + stage->user_data.size_bytes(), stage->flattened_ud_buf.data(),
                    stage->flattened_ud_buf.size() * sizeof(u32));
        if (ConstCheckHash() && u32(stage->pgm_hash) == ConstCheckHash()) {
            ConstSnapshot snapshot{
                {stage->user_data.begin(), stage->user_data.end()},
                stage->flattened_ud_buf,
                stage->srt_info.walker_func,
                {}};
            for (const auto& binding : ring) {
                if (binding.address && binding.size &&
                    memory->IsValidGpuMapping(binding.address, binding.size)) {
                    const auto* bytes = reinterpret_cast<const u8*>(binding.address);
                    snapshot.rings.emplace_back(binding.address,
                                                std::vector<u8>(bytes, bytes + binding.size));
                }
            }
            std::scoped_lock lk{const_mutex};
            const_pending.push_back(std::move(snapshot));
        }
        out += AlignPacket(u32(stage->user_data.size() + stage->flattened_ud_buf.size()) *
                           sizeof(u32));
    }
    if (cs) {
        std::memcpy(out, cs, sizeof(AmdGpu::ComputeProgram));
        out += AlignPacket(sizeof(AmdGpu::ComputeProgram));
    }
    if (indirect) {
        std::memcpy(out, indirect, sizeof(IndirectDraw));
        out += AlignPacket(sizeof(IndirectDraw));
    }
    if (verify) {
        std::memcpy(out, &liverpool->regs, sizeof(AmdGpu::Regs));
        out += sizeof(AmdGpu::Regs);
    }
    dirty.Clear();
    draw_pipe->Commit(static_cast<u32>(out - start));
    notes_before_commit = false;
    PrintPipeStats();
}

void Rasterizer::RetireSubmission() {
    if (!draw_pipe || !OnStageA()) {
        return;
    }
    while (!pipe_keepalive.empty() && draw_pipe->Reached(pipe_keepalive.front().first)) {
        pipe_keepalive.pop_front();
    }
    if (!draw_pipe->Idle()) {
        pipe_keepalive.emplace_back(draw_pipe->Head(), draw_prep->KeepCurrent());
    }
}

bool Rasterizer::RunInOrder(OrderedTask task, const void* data, u32 size, u64 toggle) {
    if (!UseDrawPipe() || BbToggle::Disabled(toggle)) {
        DrainDrawPipe(DrawPipe::ReasonRasterizer);
        task(*this, static_cast<const u8*>(data));
        return false;
    }
    const u32 total = sizeof(TaskPacket) + AlignPacket(size);
    u8* out = draw_pipe->Begin(total);
    *reinterpret_cast<TaskPacket*>(out) = {PacketKind::Task, size, task};
    std::memcpy(out + sizeof(TaskPacket), data, size);
    draw_pipe->Commit(total);
    return true;
}

void Rasterizer::RunDrawPacket(void* context, const u8* data, u32 size) {
    auto& self = *static_cast<Rasterizer*>(context);
    if (*reinterpret_cast<const PacketKind*>(data) == PacketKind::Task) {
        const auto& task = *reinterpret_cast<const TaskPacket*>(data);
        task.task(self, data + sizeof(TaskPacket));
        return;
    }
    const auto& packet = *reinterpret_cast<const DrawPacket*>(data);
    // A draw binds its resources (vertex buffers, descriptors) into the command buffer before its
    // render pass: the chain closes first, or those bindings stay in the chain's command buffer
    // and the draw reads garbage addresses (device lost picking up a treasure, U1, 2026-11-10).
    if (packet.kind != PacketKind::Dispatch && packet.kind != PacketKind::IndirectDispatch &&
        self.scheduler.ChainOpen()) [[unlikely]] {
        self.scheduler.CloseChain(Vulkan::Scheduler::ChainCloseDraw);
    }
    const u8* in = data + sizeof(DrawPacket);
    const auto* blocks = reinterpret_cast<const u16*>(in);
    in += AlignPacket(packet.num_blocks * sizeof(u16));
    auto& regs = self.pipe_regs;
    if (packet.regs_reset) {
        regs.SetDefaults();
    }
    for (u32 i = 0; i < packet.num_blocks; ++i) {
        std::memcpy(regs.reg_array.data() + blocks[i] * AmdGpu::RegDirty::BlockWords, in,
                    AmdGpu::RegDirty::BlockWords * sizeof(u32));
        in += AmdGpu::RegDirty::BlockWords * sizeof(u32);
    }
    ASSERT(packet.num_stages <= Shader::Info::MaxUdSnapshots);
    for (u32 i = 0; i < packet.num_stages; ++i) {
        const auto& stage = *reinterpret_cast<const PacketStage*>(in);
        in += sizeof(PacketStage);
        self.ring_stages[i] = {stage.info, reinterpret_cast<const RingBinding*>(in),
                               stage.num_ring};
        in += stage.num_ring * sizeof(RingBinding);
        const auto* words = reinterpret_cast<const u32*>(in);
        Shader::Info::ud_snapshots[i] = {stage.info, words, stage.ud_size, words + stage.ud_size,
                                         stage.flat_size, stage.pgm_base};
        in += AlignPacket((stage.ud_size + stage.flat_size) * sizeof(u32));
    }
    Shader::Info::num_ud_snapshots = packet.num_stages;
    self.num_ring_stages = packet.num_stages;
    const AmdGpu::ComputeProgram* cs = nullptr;
    if (packet.kind == PacketKind::Dispatch || packet.kind == PacketKind::IndirectDispatch) {
        cs = reinterpret_cast<const AmdGpu::ComputeProgram*>(in);
        in += AlignPacket(sizeof(AmdGpu::ComputeProgram));
    }
    const IndirectDraw* indirect = nullptr;
    if (packet.kind == PacketKind::Indirect || packet.kind == PacketKind::IndirectDispatch) {
        indirect = reinterpret_cast<const IndirectDraw*>(in);
        in += AlignPacket(sizeof(IndirectDraw));
    }
    if (packet.verify) {
        // The resource tables the GPU thread walked must read the same now: else a write
        // still queued here (WriteData, DMA) changed them after that thread read them.
        static u32 flat_reports = 0;
        for (u32 i = 0; i < packet.num_stages && flat_reports < 32; ++i) {
            const auto& snapshot = Shader::Info::ud_snapshots[i];
            const auto& srt = snapshot.info->srt_info;
            // Stages the pipeline selection did not refresh (no user data) keep their tables.
            if (!srt.walker_func || snapshot.flat_size == 0 || snapshot.user_data_size == 0) {
                continue;
            }
            std::vector<u32> flat(snapshot.flat_size);
            std::memcpy(flat.data(), snapshot.user_data,
                        std::min(snapshot.user_data_size, snapshot.flat_size) * sizeof(u32));
            // Pointers in the tables may be stale by now: a fault only skips the check.
            sigjmp_buf recover;
            if (sigsetjmp(recover, 0)) {
                runtime_fault_recover = nullptr;
                continue;
            }
            runtime_fault_recover = &recover;
            srt.walker_func(snapshot.user_data, flat.data());
            runtime_fault_recover = nullptr;
            if (std::memcmp(flat.data(), snapshot.flat, snapshot.flat_size * sizeof(u32)) != 0) {
                u32 first = 0, count = 0;
                for (u32 w = 0; w < snapshot.flat_size; ++w) {
                    if (flat[w] != snapshot.flat[w]) {
                        first = count++ ? first : w;
                    }
                }
                std::printf("Draw pipe: resource tables of shader %016llx changed after the GPU "
                            "thread read them (%u of %u words, first %u: %#x -> %#x, user data "
                            "%u words)\n",
                            static_cast<unsigned long long>(snapshot.info->pgm_hash), count,
                            snapshot.flat_size, first, snapshot.flat[first], flat[first],
                            snapshot.user_data_size);
                ++flat_reports;
            }
        }
        const auto* live = reinterpret_cast<const AmdGpu::Regs*>(in);
        in += sizeof(AmdGpu::Regs);
        static u32 reports = 0;
        for (u32 block = 0; block < AmdGpu::RegDirty::NumBlocks && reports < 32; ++block) {
            const u32 at = block * AmdGpu::RegDirty::BlockWords;
            if (std::memcmp(regs.reg_array.data() + at, live->reg_array.data() + at,
                            AmdGpu::RegDirty::BlockWords * sizeof(u32)) != 0) {
                for (u32 w = at; w < at + AmdGpu::RegDirty::BlockWords; ++w) {
                    if (regs.reg_array[w] != live->reg_array[w]) {
                        std::printf("Draw pipe: register copy differs at word %#x (%#x vs %#x)\n",
                                    w, regs.reg_array[w], live->reg_array[w]);
                        ++reports;
                        break;
                    }
                }
            }
        }
    }
    ASSERT(static_cast<u32>(in - data) == size);
    stage_regs = &regs;
    self.pipe_cb_extent = packet.cb_extent;
    self.pipe_db_extent = packet.db_extent;
    if (packet.kind == PacketKind::Special) {
        // A draw FilterDraw handles (fast clear elimination, resolve, depth copy, skip).
        self.scheduler.PopPendingOperations();
        self.FilterDraw();
    } else if (cs) {
        stage_cs = cs;
        const auto* pipeline = static_cast<const ComputePipeline*>(packet.pipeline);
        if (indirect) {
            self.DispatchIndirectRecord(pipeline, indirect->args, indirect->stride);
        } else {
            self.DispatchRecord(pipeline);
        }
        stage_cs = nullptr;
    } else if (indirect) {
        self.DrawIndirectRecord(static_cast<const GraphicsPipeline*>(packet.pipeline),
                                packet.is_indexed, *indirect);
    } else {
        self.DrawRecord(static_cast<const GraphicsPipeline*>(packet.pipeline), packet.prepared,
                        packet.is_indexed, packet.index_offset);
    }
    Shader::Info::num_ud_snapshots = 0;
    self.num_ring_stages = 0;
    if (self.constant_ring) {
        self.constant_ring->Stamp(packet.ring_end);
    }
}

void Rasterizer::PrintPipeStats() {
    static const bool stats = std::getenv("BB_FRAME_STATS") != nullptr;
    if (!stats || (draw_pipe->packets & 1023) != 0) {
        return;
    }
    static auto window = std::chrono::steady_clock::now();
    static u64 last_packets = 0, last_drains = 0, last_drain_cycles = 0, last_busy = 0;
    static u64 last_tsc = BbThreads::ReadTickCounter();
    const auto now = std::chrono::steady_clock::now();
    const double seconds = std::chrono::duration<double>(now - window).count();
    if (seconds < 5.0) {
        return;
    }
    const u64 tsc = BbThreads::ReadTickCounter();
    const double cycles = double(tsc - last_tsc);
    const u64 busy = draw_pipe->busy_cycles.load(std::memory_order_relaxed);
    std::printf("Draw pipe: %.0f draws/s pipelined, %.0f drains/s that waited, stage A waited "
                "%.1f%%, stage B busy %.1f%%\n",
                (draw_pipe->packets - last_packets) / seconds,
                (draw_pipe->drains - last_drains) / seconds,
                100.0 * (draw_pipe->drain_cycles - last_drain_cycles) / cycles,
                100.0 * (busy - last_busy) / cycles);
    std::printf("  drains by reason/s:");
    for (u32 r = 0; r < DrawPipe::NumReasons; ++r) {
        if (const u64 n = draw_pipe->drains_by_reason[r]) {
            static constexpr const char* names[] = {"ConstRam", "commands", "compute",
                                                    "submission end", "draw", "rasterizer"};
            const double share = 100.0 * draw_pipe->cycles_by_reason[r] / cycles;
            draw_pipe->cycles_by_reason[r] = 0;
            if (r < 256) {
                std::printf(" %s=%.0f (%.1f%%)",
                            magic_enum::enum_name(AmdGpu::PM4ItOpcode(r)).data(), n / seconds,
                            share);
            } else {
                std::printf(" %s=%.0f (%.1f%%)", names[r - 256], n / seconds, share);
            }
        }
    }
    std::printf("\n  stage A waits over 0.5%%:");
    for (const auto& [function, lines] : drain_sites) {
        for (const auto& [line, waited] : lines) {
            if (waited * 200 > cycles) {
                std::printf(" %s:%u %.1f%%", function, line, 100.0 * waited / cycles);
            }
        }
    }
    std::printf("\n  host copy waits over 0.5%% (signals: deferred fences):");
    for (const auto& [function, key, ns] : Scheduler::TakeHostWaitSites()) {
        const double share = 100.0 * double(ns) / (seconds * 1e9);
        if (share > 0.5) {
            std::printf(" %s:%u%s %.1f%%", function, key & 0x7fffffffu,
                        key >> 31 ? " signals" : "", share);
        }
    }
    std::printf("\n");
    drain_sites.clear();
    draw_pipe->drains_by_reason = {};
    window = now;
    last_tsc = tsc;
    last_packets = draw_pipe->packets;
    last_drains = draw_pipe->drains;
    last_drain_cycles = draw_pipe->drain_cycles;
    last_busy = busy;
}

bool Rasterizer::FilterDrawPasses() const {
    // FilterDraw's checks without its side effects: false when it would skip the draw or run
    // a pass of its own (fast clear elimination, resolve, depth/stencil copy).
    return ClassifyDrawFilter(Regs()).action == DrawFilterAction::Pass;
}

void Rasterizer::Draw(bool is_indexed, u32 index_offset, const PreparedDraw* prepared) {
    RENDERER_TRACE;
    MaybeSubmitEarly();
    BbStats::draws.fetch_add(1, std::memory_order_relaxed);

    // bbport: with the draw pipeline this thread only selects the pipeline and hands the draw
    // to the recording thread (DrawRecord there); draws FilterDraw handles itself run here.
    const bool pipelined = UseDrawPipe();
    if (pipelined && !FilterDrawPasses() &&
        !BbToggle::Disabled(BbToggle::PipelinedMemoryWrites)) {
        PostDraw(nullptr, nullptr, false, 0);
        return;
    }
    if (!pipelined || !FilterDrawPasses()) {
        DrainDrawPipe(DrawPipe::ReasonDraw);
        scheduler.PopPendingOperations();
        if (!FilterDraw()) {
            return;
        }
    }
    const GraphicsPipeline* pipeline = pipeline_cache.GetGraphicsPipeline({}, prepared);
    const PreparedDraw* used_prepared = pipeline_cache.UsedPrepared();
    if (prepared) {
        draw_prep->Count(pipeline != nullptr &&
                         prepared->state.load(std::memory_order_acquire) == PreparedDraw::Ready &&
                         prepared->reg_checksum == liverpool->gfx_reg_checksum);
    }
    if (!pipeline) {
        return;
    }
    if (pipelined && FilterDrawPasses()) {
        PostDraw(pipeline, used_prepared, is_indexed, index_offset);
        return;
    }
    DrawRecord(pipeline, used_prepared, is_indexed, index_offset);
}

// bbport diagnosis: BB_STALE_CHECK=<hex low>:<hex high> ("1": U3's deformed vertex area
// 0x1100000000-0x1101000000). Each compute dispatch writing there records its output slot; the
// guest's flip starts a new frame. Draws whose vertex inputs there lie in no slot written since
// the last flip are printed (recording thread only: dispatches, draws and the flip run there in
// stream order).
namespace {
struct StaleTracker {
    VAddr low = 0, high = 0;
    struct Slot {
        VAddr start, end;
        u32 stride, cs_hash;
        VAddr input; ///< the dispatch's first input buffer (the mesh it deforms)
    };
    /// Draws: their first buffer outside the area (a fixed per-mesh stream) -> the input mesh of
    /// the slot they read, as first seen. A different pairing later is printed.
    std::unordered_map<VAddr, VAddr> pairing;
    u64 pair_changes = 0;
    std::vector<Slot> slots; ///< this frame's output slots
    u64 frames = 0, checked = 0, stale = 0, printed = 0;
    std::chrono::steady_clock::time_point window = std::chrono::steady_clock::now();
};
StaleTracker& Stale() {
    static StaleTracker tracker = [] {
        StaleTracker t;
        if (const char* env = std::getenv("BB_STALE_CHECK")) {
            if (env[0] == '1' && env[1] == 0) {
                t.low = 0x1100000000ull;
                t.high = 0x1101000000ull;
            } else {
                char* end;
                t.low = std::strtoull(env, &end, 16);
                t.high = *end == ':' ? std::strtoull(end + 1, nullptr, 16) : 0;
            }
        }
        return t;
    }();
    return tracker;
}
bool StaleCheckEnabled() {
    return Stale().high != 0;
}
/// One dispatch's output: the lowest written buffer and its size (the interleaved streams of a
/// slot start at +0, +0xc, +0x14).
void NoteComputeSlot(VAddr start, u64 size, u32 stride, u32 cs_hash, VAddr input) {
    auto& t = Stale();
    if (start >= t.high || start + size <= t.low) {
        return;
    }
    t.slots.push_back({start, start + size, stride, cs_hash, input});
}
void CheckStaleRead(VAddr address, u64 size, u32 vs_hash) {
    auto& t = Stale();
    if (address >= t.high || address + size <= t.low) {
        return;
    }
    ++t.checked;
    const bool found = std::ranges::any_of(t.slots, [address](const auto& slot) {
        return address >= slot.start && address < slot.end;
    });
    if (!found) {
        ++t.stale;
        if (t.printed++ < 300) {
            std::printf("Stale check: vs %08x reads %#llx (%llu bytes), in no output slot of frame "
                        "%llu (%zu slots)\n",
                        vs_hash, static_cast<unsigned long long>(address),
                        static_cast<unsigned long long>(size),
                        static_cast<unsigned long long>(t.frames), t.slots.size());
        }
    }
    const auto now = std::chrono::steady_clock::now();
    if (now - t.window >= std::chrono::seconds(5)) {
        std::printf("Stale check: %llu of %llu vertex reads in no slot of the current frame (5 s, "
                    "%llu frames)\n",
                    static_cast<unsigned long long>(t.stale),
                    static_cast<unsigned long long>(t.checked),
                    static_cast<unsigned long long>(t.frames));
        t.checked = t.stale = 0;
        t.window = now;
    }
}
} // namespace


void Rasterizer::CheckConstants() {
    if (!ConstCheckHash()) {
        return;
    }
    std::scoped_lock lk{const_mutex};
    for (const auto& snapshot : const_pending) {
        ++const_checked;
        std::vector<u32> flat(snapshot.flat.size());
        std::memcpy(flat.data(), snapshot.user_data.data(),
                    std::min(flat.size(), snapshot.user_data.size()) * sizeof(u32));
        if (snapshot.walker) {
            snapshot.walker(snapshot.user_data.data(), flat.data());
        }
        std::string changes;
        for (size_t i = 0; i < flat.size(); ++i) {
            if (flat[i] != snapshot.flat[i] && changes.size() < 300) {
                changes += fmt::format(" flat[{}] {:08x}->{:08x}", i, snapshot.flat[i], flat[i]);
            }
        }
        for (const auto& [address, bytes] : snapshot.rings) {
            if (memory->IsValidGpuMapping(address, bytes.size()) &&
                std::memcmp(reinterpret_cast<const void*>(address), bytes.data(), bytes.size())) {
                changes += fmt::format(" ring {:#x} ({} bytes)", address, bytes.size());
            }
        }
        if (!changes.empty()) {
            ++const_changed;
            if (const_printed++ < 300) {
                std::printf("Const check: shader %08x constants changed before the fence:%s\n",
                            ConstCheckHash(), changes.c_str());
            }
        }
    }
    const_pending.clear();
    static auto window = std::chrono::steady_clock::now();
    if (std::chrono::steady_clock::now() - window >= std::chrono::seconds(5)) {
        window = std::chrono::steady_clock::now();
        std::printf("Const check: %llu draws checked, %llu with changed constants\n",
                    static_cast<unsigned long long>(const_checked),
                    static_cast<unsigned long long>(const_changed));
    }
}

// bbport diagnosis: BB_FORCE_UPLOAD_VS=<vertex shader hash>[:index|:buffers]: that shader's
// draws upload their index data and/or read-only buffers from guest memory again (as
// BB_FORCE_VB_UPLOAD does for every draw).
static u32 ForceUploadVs(bool index) {
    static const std::pair<u32, int> setting = [] {
        const char* env = std::getenv("BB_FORCE_UPLOAD_VS");
        if (!env) {
            return std::pair<u32, int>{0, 0};
        }
        char* end;
        const u32 hash = static_cast<u32>(std::strtoull(env, &end, 16));
        const int kind = !std::strcmp(end, ":index") ? 1 : !std::strcmp(end, ":buffers") ? 2 : 3;
        return std::pair<u32, int>{hash, kind};
    }();
    return (setting.second & (index ? 1 : 2)) ? setting.first : 0;
}

// bbport diagnosis: BB_SHADER_DEBUG_FILE=<file>, re-read every 250 ms while the game runs, so a
// visual problem can be bisected without restarting: "skip <hash>,..." works like
// BB_SKIP_SHADERS, "trace <hash>" like BB_TRACE_SHADER (the next 8 draws after each change).
namespace {
struct LiveShaderDebug {
    static constexpr u32 MaxSkipped = 256;
    std::array<std::atomic<u64>, MaxSkipped> skipped{};
    std::atomic<u32> num_skipped{0};
    std::atomic<u64> trace{0};
    std::atomic<u32> trace_generation{0};
    // "jitter <hash>,...": full-screen passes of these pixel shaders get the upscaler's jitter.
    static constexpr u32 MaxJittered = 16;
    std::array<std::atomic<u64>, MaxJittered> jittered{};
    std::atomic<u32> num_jittered{0};
    std::atomic<s64> next_read_ns{0};
    std::mutex read_mutex;
};

const char* LiveShaderDebugFile() {
    static const char* path = std::getenv("BB_SHADER_DEBUG_FILE");
    return path;
}

LiveShaderDebug& LiveDebug() {
    static LiveShaderDebug state;
    const char* path = LiveShaderDebugFile();
    // Called for every draw (SkipShader): the clock is read once every 256 calls of a thread
    // (U1 chapter 2: QueryPerformanceCounter per draw was 1.6% of the draw recording thread).
    static thread_local u32 calls = 0;
    if (!path || (++calls & 255) != 1) {
        return state;
    }
    const s64 now = std::chrono::steady_clock::now().time_since_epoch().count();
    if (!path || now < state.next_read_ns.load(std::memory_order_relaxed) ||
        !state.read_mutex.try_lock()) {
        return state;
    }
    std::scoped_lock lk{std::adopt_lock, state.read_mutex};
    state.next_read_ns.store(now + 250'000'000, std::memory_order_relaxed);
    std::vector<u64> skip, jitter;
    u64 trace = 0;
    if (FILE* f = std::fopen(path, "r")) {
        char line[4096];
        while (std::fgets(line, sizeof(line), f)) {
            const bool is_skip = std::strncmp(line, "skip ", 5) == 0;
            const bool is_jitter = std::strncmp(line, "jitter ", 7) == 0;
            if (!is_skip && !is_jitter && std::strncmp(line, "trace ", 6) != 0) {
                continue;
            }
            for (const char* p = line + (is_skip ? 5 : is_jitter ? 7 : 6); *p;) {
                char* end;
                const u64 value = std::strtoull(p, &end, 16);
                if (end == p) {
                    break;
                }
                if (is_skip) {
                    skip.push_back(value);
                } else if (is_jitter) {
                    jitter.push_back(value);
                } else {
                    trace = value;
                }
                p = *end == ',' ? end + 1 : end;
            }
        }
        std::fclose(f);
    }
    const u32 count = std::min<u32>(u32(skip.size()), LiveShaderDebug::MaxSkipped);
    state.num_skipped.store(0, std::memory_order_release);
    for (u32 i = 0; i < count; ++i) {
        state.skipped[i].store(skip[i], std::memory_order_relaxed);
    }
    state.num_skipped.store(count, std::memory_order_release);
    const u32 jitter_count = std::min<u32>(u32(jitter.size()), LiveShaderDebug::MaxJittered);
    if (jitter_count != state.num_jittered.load(std::memory_order_relaxed)) {
        std::printf("Shader debug: jittering %u full-screen shaders\n", jitter_count);
    }
    state.num_jittered.store(0, std::memory_order_release);
    for (u32 i = 0; i < jitter_count; ++i) {
        state.jittered[i].store(jitter[i], std::memory_order_relaxed);
    }
    state.num_jittered.store(jitter_count, std::memory_order_release);
    if (state.trace.exchange(trace, std::memory_order_relaxed) != trace) {
        state.trace_generation.fetch_add(1, std::memory_order_relaxed);
        std::printf("Shader debug: skipping %u shaders, tracing %08x\n", count, u32(trace));
    }
    return state;
}
} // namespace

// bbport: BB_JITTER_PS=<pixel shader hash>,... (Uncharted profile): full-screen passes that
// rebuild positions from the scene depth through an interpolated texture coordinate, jittered
// like the scene geometry. Unjittered, they reconstructed each pixel from depth that was
// rendered half a pixel away: the sun shadow pass (f614041e) moved against the geometry with
// every jitter step and flickered under FSR and TAA, worst on the largest steps (every 4th
// frame). The live "jitter" line of BB_SHADER_DEBUG_FILE adds shaders for tests.
static bool JitterFullScreenPass(u64 hash) {
    static const std::vector<u64> listed = [] {
        std::vector<u64> list;
        if (const char* env = std::getenv("BB_JITTER_PS")) {
            for (const char* p = env; *p;) {
                char* end;
                const u64 value = std::strtoull(p, &end, 16);
                if (end == p) {
                    break;
                }
                list.push_back(u64(u32(value)));
                p = *end == ',' ? end + 1 : end;
            }
        }
        return list;
    }();
    if (std::find(listed.begin(), listed.end(), u64(u32(hash))) != listed.end()) {
        return true;
    }
    if (!LiveShaderDebugFile()) {
        return false;
    }
    auto& live = LiveDebug();
    const u32 count = live.num_jittered.load(std::memory_order_acquire);
    for (u32 i = 0; i < count; ++i) {
        if (u32(live.jittered[i].load(std::memory_order_relaxed)) == u32(hash)) {
            return true;
        }
    }
    return false;
}

// bbport: BB_SKIP_SHADERS=<hash>,...: draws and dispatches of these pixel/compute shaders
// are not recorded (diagnostic: which pass of a frame causes a visual problem).
static bool SkipShader(u64 hash) {
    if (hash && LiveShaderDebugFile()) {
        auto& live = LiveDebug();
        const u32 count = live.num_skipped.load(std::memory_order_acquire);
        for (u32 i = 0; i < count; ++i) {
            if (u32(live.skipped[i].load(std::memory_order_relaxed)) == u32(hash)) {
                return true;
            }
        }
    }
    static const std::vector<u64> skipped = [] {
        std::vector<u64> list;
        if (const char* env = std::getenv("BB_SKIP_SHADERS")) {
            for (const char* p = env; *p;) {
                char* end;
                const u64 value = std::strtoull(p, &end, 16);
                if (end == p) {
                    break;
                }
                list.push_back(value);
                p = *end == ',' ? end + 1 : end;
            }
        }
        return list;
    }();
    return hash && std::find(skipped.begin(), skipped.end(), hash) != skipped.end();
}

void Rasterizer::DrawRecord(const GraphicsPipeline* pipeline, const PreparedDraw* used_prepared,
                            bool is_indexed, u32 index_offset) {
    // Before any binding (see RunDrawPacket): drawn on the GPU command thread as well.
    if (scheduler.ChainOpen()) [[unlikely]] {
        scheduler.CloseChain(Vulkan::Scheduler::ChainCloseDraw);
    }
    if (DrawPipe::OnStageB()) {
        scheduler.PopPendingOperations();
    }
    if (const auto* skip_ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        skip_ps && SkipShader(skip_ps->pgm_hash)) {
        return;
    }
    if (SkipShader(pipeline->GetStage(Shader::SwStage::Vertex).pgm_hash)) {
        return; // bbport: BB_SKIP_SHADERS also matches vertex shaders
    }
    const auto& regs = Regs();
    const auto frame_start = [&] {
        scene_started = false;
        camera_motion->OnDisplayPass(cb_descs[0].first);
        if (upscaler->OnFrameStart()) {
            object_motion->InvalidateHistory();
            camera_motion->InvalidateHistory();
        }
        camera_motion->SetJitter(upscaler->Jitter());
        object_motion->OnFrameStart();
        NoteFrameStart();
        static const char* scene_debug = std::getenv("BB_SCENE_DEBUG");
        scene_debug_frame = scene_debug && std::remove(scene_debug) == 0;
        scene_targets->debug = scene_debug_frame;
    };
    // bbport: the pass copying a finished frame to a display buffer; the previous draw's
    // target is that frame. After BilalReloaded's Uncharted PC port (from Supermedo/uncharted_pc
    // #261): Uncharted draws twice into the same display buffer per frame (484cdbf5, then
    // 749bbec9): only the first starts a frame. The second reset the upscaler's history every
    // frame (shimmer on every edge under TAA, FSR and DLAA) and skipped every other jitter
    // phase. BB_ONE_FRAME_START=0 brings the old behaviour back. With an upscaling preset
    // (TemporalUpscaler::OnComposite) the frames start at the upscale instead.
    static const bool every_display_draw = [] {
        const char* env = std::getenv("BB_ONE_FRAME_START");
        return env && env[0] == '0';
    }();
    if (camera_motion->Enabled() && !upscaler->CompositeFrames() && regs.color_buffers[0] &&
        FrameCapture::IsDisplayBuffer(regs.color_buffers[0].Address()) &&
        (scene_started || regs.color_buffers[0].Address() != frame_display_address ||
         every_display_draw)) {
        frame_display_address = regs.color_buffers[0].Address();
        frame_start();
    }
    bind_prepared = used_prepared;
    motion_draw = pipeline->GetGraphicsKey().motion_vectors;
    motion_geometry = 0;

    PrepareRenderState(pipeline);
    if (upscaler->CompositeFrames()) {
        const auto* fragment = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        if (fragment && upscaler->OnComposite(fragment->pgm_hash, cb_descs[0].first)) {
            bind_prepared = nullptr; // as after a draw: later dispatches bind without its sharps
            frame_start();           // the guest's copy is replaced by the upscale
            return;
        }
    }
    if (upscaler->Enabled() && std::popcount(pipeline->GetGraphicsKey().mrt_mask) == 1) {
        const auto& viewport = Regs().viewports[0];
        upscaler->OnDraw(pipeline->GetStage(Shader::SwStage::Vertex).pgm_hash,
                         cb_descs[0].first, db_desc.first,
                         UiComposition::NativeViewport(viewport.xscale * 2, viewport.yscale * 2));
    }
    const PreparedDraw* draw_prepared = bind_prepared;
    // bbport: vertex and index buffers are resolved while the helper binds textures (their
    // commands are recorded after BeginRendering, as before).
    draw_inputs = {pipeline, draw_prepared, index_offset, is_indexed, true, false};
    current_vs_hash = u32(pipeline->GetStage(Shader::SwStage::Vertex).pgm_hash);
    const bool bound = BindResources(pipeline);
    bind_prepared = nullptr; // indirect draws and dispatches bind without prepared sharps
    const bool inputs_resolved = draw_inputs.resolved;
    draw_inputs.pending = false;
    if (!bound) {
        return;
    }
    const auto state = BeginRendering(pipeline);

    if (!inputs_resolved) {
        ResolveVertexBuffers(pipeline, draw_prepared);
        if (is_indexed) {
            ResolveIndexBuffer(index_offset);
        }
    }
    EmitVertexBuffers();
    if (is_indexed) {
        EmitIndexBuffer();
    }

    if (needs_barrier) {
        runtime.FlushBarriers();
    }

    // bbport: screen-space (clip disabled) draws into the upscaler's output-size images.
    push_data.xscale *= target_scale[0];
    push_data.xoffset = push_data.xoffset * target_scale[0] + target_offset[0];
    push_data.yscale *= target_scale[1];
    push_data.yoffset = push_data.yoffset * target_scale[1] + target_offset[1];
    // bbport diagnosis: BB_VERTEX_CHECK=N, every Nth frame: vertex shader buffers (elements of
    // 12 to 64 bytes) whose elements start with impossible positions (NaN, infinity, beyond 1e5)
    // or with many exact zero triples, in guest memory as the draw is recorded.
    static const u64 vertex_check = [] {
        const char* env = std::getenv("BB_VERTEX_CHECK");
        return env ? std::max<u64>(1, std::strtoull(env, nullptr, 10)) : 0ull;
    }();
    if (StaleCheckEnabled()) {
        const auto& vs = pipeline->GetStage(Shader::SwStage::Vertex);
        auto& t = Stale();
        // The mesh: its index data (the draw's first index), the same every frame.
        const auto& index_regs = Regs();
        const VAddr fixed =
            is_indexed ? index_regs.index_base_address.Address<VAddr>() +
                             u64(index_offset) *
                                 (index_regs.index_buffer_type.index_type ==
                                          AmdGpu::IndexType::Index16 ? 2u : 4u)
                       : 0;
        VAddr slot_input = 0, slot_start = 0;
        for (const auto& resource : vs.buffers) {
            if (!resource.IsSpecial() && !resource.is_written) {
                const auto sharp = resource.GetSharp(vs);
                CheckStaleRead(sharp.base_address, sharp.GetSize(), u32(vs.pgm_hash));
                const VAddr address = sharp.base_address;
                if (address >= t.low && address < t.high) {
                    for (const auto& slot : t.slots) {
                        if (address >= slot.start && address < slot.end) {
                            slot_input = slot.input;
                            slot_start = slot.start;
                        }
                    }
                }
            }
        }
        if (fixed && slot_input) {
            const auto [it, inserted] = t.pairing.try_emplace(fixed, slot_input);
            if (!inserted && it->second != slot_input && t.pair_changes++ < 300) {
                std::printf("Pairing check: frame %llu vs %08x mesh stream %#llx reads slot %#llx "
                            "deformed from %#llx, before from %#llx\n",
                            static_cast<unsigned long long>(t.frames), u32(vs.pgm_hash),
                            static_cast<unsigned long long>(fixed),
                            static_cast<unsigned long long>(slot_start),
                            static_cast<unsigned long long>(slot_input),
                            static_cast<unsigned long long>(it->second));
            }
        }
    }
    if (vertex_check && BbStats::gpu_frames.load(std::memory_order_relaxed) % vertex_check == 0) {
        const auto& vs = pipeline->GetStage(Shader::SwStage::Vertex);
        for (u32 b = 0; b < vs.buffers.size(); ++b) {
            const auto& resource = vs.buffers[b];
            if (resource.IsSpecial()) continue;
            const auto buffer = resource.GetSharp(vs);
            const u32 stride = buffer.GetStride();
            const u32 size = buffer.GetSize();
            if (!buffer.Valid() || stride < 12 || stride > 64 || stride % 4 || size < stride) {
                continue;
            }
            const VAddr address = buffer.base_address;
            if (!memory->IsValidGpuMapping(address, 0) ||
                memory->ClampRangeSize(address, size) != size ||
                buffer_cache.IsRegionGpuModified(address, size)) {
                continue;
            }
            const u32 elements = std::min<u32>(size / stride, 65536);
            u32 bad = 0, zero = 0, first_bad = 0;
            for (u32 e = 0; e < elements; ++e) {
                const auto* f = reinterpret_cast<const float*>(address + u64(e) * stride);
                const bool insane = !(std::fabs(f[0]) < 1e5f && std::fabs(f[1]) < 1e5f &&
                                      std::fabs(f[2]) < 1e5f);
                first_bad = bad ? first_bad : e;
                bad += insane;
                zero += f[0] == 0.0f && f[1] == 0.0f && f[2] == 0.0f;
            }
            static std::atomic<u32> reports{0};
            if ((bad || (zero > 8 && zero * 8 > elements)) && reports.fetch_add(1) < 400) {
                std::printf("Vertex check: frame %llu vs %08x buffer %u at %#llx stride %u, %u "
                            "elements: %u insane (first %u), %u zero\n",
                            static_cast<unsigned long long>(BbStats::gpu_frames.load()),
                            u32(vs.pgm_hash), b, static_cast<unsigned long long>(address),
                            stride, elements, bad, bad ? first_bad : 0, zero);
            }
        }
    }
    // bbport diagnosis: BB_BONE_CHECK=1 reports vertex shader bone palettes (stride-16 buffers)
    // holding values no bone matrix has (NaN, infinity, beyond 1e5) as the draw is recorded.
    static const bool bone_check = std::getenv("BB_BONE_CHECK") != nullptr;
    if (bone_check) {
        const auto& vs = pipeline->GetStage(Shader::SwStage::Vertex);
        for (u32 b = 0; b < vs.buffers.size(); ++b) {
            const auto& resource = vs.buffers[b];
            if (resource.IsSpecial()) continue;
            const auto buffer = resource.GetSharp(vs);
            const u32 size = buffer.GetSize();
            if (!buffer.Valid() || (buffer.GetStride() != 16 && buffer.GetStride() != 0) ||
                size < 48 * 4 || size > 16384 ||
                size % 48) {
                continue;
            }
            const VAddr address = buffer.base_address;
            if (!memory->IsValidGpuMapping(address, 0) ||
                memory->ClampRangeSize(address, size) != size) {
                continue;
            }
            const auto* f = reinterpret_cast<const float*>(address);
            u32 bad = 0, first = 0, zero_bones = 0, bones = size / 48;
            for (u32 i = 0; i < size / 4; ++i) {
                if (!(std::fabs(f[i]) < 1e5f)) {
                    first = bad++ ? first : i;
                }
            }
            for (u32 bone = 0; bone < bones; ++bone) {
                bool zero = true;
                for (u32 i = 0; i < 12 && zero; ++i) zero = f[bone * 12 + i] == 0.0f;
                zero_bones += zero;
            }
            static std::atomic<u32> reports{0};
            if ((bad || zero_bones) && reports.fetch_add(1) < 400) {
                std::printf("Bone check: vs %08x buffer %u at %#llx size %u: %u bad floats, first "
                            "at %u (%g), %u of %u bones zero, gpu modified %d\n",
                            u32(vs.pgm_hash), b, static_cast<unsigned long long>(address), size,
                            bad, first, f[first], zero_bones, bones,
                            int(buffer_cache.IsRegionGpuModified(address, size)));
            }
        }
    }
    if (motion_draw && motion_geometry) {
        const auto& vs = pipeline->GetStage(Shader::SwStage::Vertex);
        const auto [base_vertex, first_instance] =
            GetDrawOffsets(regs, vs, pipeline->GetFetchShader());
        const u32 index_size =
            regs.index_buffer_type.index_type == AmdGpu::IndexType::Index16 ? 2u : 4u;
        const VAddr index_address = is_indexed
            ? regs.index_base_address.Address<VAddr>() + u64(index_offset) * index_size : 0;
        // Without a character-size skeleton the draw is gated on its bone palette changing
        // since last frame (model constants follow the camera, the palette does not). The
        // check comes first: most gated draws are static world pieces with long index lists.
        static const bool all_motion = [] {
            const char* value = std::getenv("BB_OBJECT_MOTION_ALL");
            return value && value[0] == '1';
        }();
        bool gated = !all_motion;
        u64 palette = 0;
        for (const auto& resource : vs.buffers) {
            if (resource.IsSpecial()) continue;
            const auto buffer = resource.GetSharp(vs);
            const u32 size = buffer.GetSize();
            if (!buffer.Valid()) continue;
            const auto role = Motion::ClassifyConstantBuffer(size, buffer.GetStride());
            if (role == Motion::BufferRole::Skeleton) {
                gated = false;
                break;
            }
            const VAddr address = buffer.base_address;
            if (role == Motion::BufferRole::SmallSkeleton &&
                memory->IsValidGpuMapping(address, 0) &&
                memory->ClampRangeSize(address, size) == size) {
                palette = XXH3_64bits_withSeed(reinterpret_cast<const void*>(address), size,
                                               palette);
            }
        }
        push_data.motion_param = 0;
        if (!gated || object_motion->Moving({.shader = vs.pgm_hash,
                                             .geometry = motion_geometry,
                                             .indices = index_address,
                                             .index_count = regs.num_indices,
                                             .instances = regs.num_instances.NumInstances(),
                                             .first_instance = first_instance},
                                            palette)) {
            Motion::VertexRange range{base_vertex, regs.num_indices};
            u64 topology = 0;
            if (is_indexed) {
                range = {};
                const u64 bytes = u64(regs.num_indices) * index_size;
                if (index_address && memory->IsValidGpuMapping(index_address, 0) &&
                    memory->ClampRangeSize(index_address, bytes) == bytes) {
                    const bool restart = regs.enable_primitive_restart != 0;
                    const u32 count = regs.num_indices;
                    const auto scanned = object_motion->IndexRange(
                        {index_address, count, index_size, s32(base_vertex), restart}, [&] {
                            const auto* data = reinterpret_cast<const void*>(index_address);
                            const auto scan_range =
                                index_size == 2
                                    ? Motion::IndexedRange(
                                          std::span(static_cast<const u16*>(data), count),
                                          s32(base_vertex), restart)
                                    : Motion::IndexedRange(
                                          std::span(static_cast<const u32*>(data), count),
                                          s32(base_vertex), restart);
                            return Motion::IndexRangeCache::Result{scan_range,
                                                                   XXH3_64bits(data, bytes)};
                        });
                    range = scanned.range;
                    topology = scanned.topology;
                }
            }
            push_data.motion_param = object_motion->PrepareDraw({
                .shader = vs.pgm_hash,
                .geometry = motion_geometry,
                .indices = index_address,
                .topology = topology,
                .index_count = regs.num_indices,
                .instances = regs.num_instances.NumInstances(),
                .first_instance = first_instance,
                .vertices = range,
            });
        }
    }
    pipeline->BindResources(set_writes, push_data);
    // bbport: jitter geometry drawn with the scene depth, not full-screen passes (a shifted
    // full-screen quad leaves an edge column unwritten).
    draw_jitter = {};
    // bbport (Mevlock): a draw of up to 6 indices is usually a full-screen quad (not jittered), but
    // a quad that writes depth or tests it for equality is scene geometry: U3's chateau wall panels
    // are single quads. Left unjittered, they sat a fraction of a pixel off their jittered
    // neighbours and the seams opened into pinholes showing the scene colour's clear (0, 0, 1, 0):
    // rows of bright blue dots, only with an upscaler on. BB_JITTER_SMALL=0: off.
    static const bool jitter_small = [] {
        const char* env = std::getenv("BB_JITTER_SMALL");
        return !(env && env[0] == '0');
    }();
    const auto small_scene_geometry = [&] {
        if (!jitter_small || !regs.depth_control.depth_enable) {
            return false;
        }
        // Full-screen depth copies and resolves write depth with an always-passing test: not these.
        const auto func = LiverpoolToVK::CompareOp(regs.depth_control.depth_func);
        return func != vk::CompareOp::eAlways &&
               (bool(regs.depth_control.depth_write_enable) || func == vk::CompareOp::eEqual);
    };
    if (upscaler->Enabled() && db_desc.first && db_desc.first == camera_motion->Depth() &&
        (regs.num_indices > 6 || regs.num_instances.NumInstances() > 1 || small_scene_geometry())) {
        draw_jitter = upscaler->Jitter();
    } else if (const auto* ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
               ps && upscaler->Enabled() && JitterFullScreenPass(ps->pgm_hash)) {
        draw_jitter = upscaler->Jitter();
    }
    UpdateDynamicState(pipeline, is_indexed);
    MarkPass(pipeline, state);
    scheduler.BeginRendering(state);

    const auto& vs_info = pipeline->GetStage(Shader::SwStage::Vertex);
    const auto& fetch_shader = pipeline->GetFetchShader();
    const auto [vertex_offset, instance_offset] = GetDrawOffsets(regs, vs_info, fetch_shader);

    const vk::Pipeline handle = pipeline->Handle();
    const u32 num_indices = regs.num_indices;
    const u32 num_instances = regs.num_instances.NumInstances();
    const u32 first_vertex = vertex_offset;
    const u32 first_instance = instance_offset;
    const void* checkpoint = nullptr;
    if (g_gpu_checkpoints) {
        const auto* ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        checkpoint = NoteCheckpoint("draw", vs_info.pgm_hash, ps ? ps->pgm_hash : 0, num_indices,
                                    num_instances, 0, 0);
    }
    const bool bind_pipeline =
        ShouldBindPipeline(scheduler, vk::PipelineBindPoint::eGraphics, handle);
    scheduler.Record([=](vk::CommandBuffer cmdbuf) {
        if (checkpoint) {
            BeginCheckpoint(cmdbuf, checkpoint);
        }
        if (bind_pipeline) {
            cmdbuf.bindPipeline(vk::PipelineBindPoint::eGraphics, handle);
        }
        if (is_indexed) {
            cmdbuf.drawIndexed(num_indices, num_instances, 0, s32(first_vertex), first_instance);
        } else {
            cmdbuf.draw(num_indices, num_instances, first_vertex, first_instance);
        }
        EndCheckpoint(cmdbuf, checkpoint);
    });
    if (upscaler->Enabled() && cb_descs[0].first) {
        const auto* ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        upscaler->OnDrawRecorded(ps ? ps->pgm_hash : 0, cb_descs[0].first);
    }
    // bbport: the camera of the game's velocity pass (BB_VELOCITY_PS, Uncharted): its constant
    // buffer, as this draw reads it, for the upscaler's and frame generation's motion vectors.
    if (camera_motion->VelocityMode()) {
        const auto* ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        if (ps && camera_motion->IsVelocityShader(ps->pgm_hash) && !ps->buffers.empty() &&
            !ps->buffers[0].IsSpecial()) {
            const PreparedStage* prepared_stage = nullptr;
            for (u32 i = 0; draw_prepared && i < draw_prepared->num_stages; ++i) {
                const auto& candidate = draw_prepared->stages[i];
                if (&candidate.program->info == ps && candidate.num_buffers == ps->buffers.size()) {
                    prepared_stage = &candidate;
                }
            }
            const auto sharp = prepared_stage ? prepared_stage->buffer_sharps[0]
                                              : ps->buffers[0].GetSharp(*ps);
            const u32 bytes = sharp.GetSize();
            if (sharp.base_address && bytes >= 64 * sizeof(float) &&
                memory->IsValidGpuMapping(sharp.base_address, bytes)) {
                camera_motion->OnVelocityConstants(
                    reinterpret_cast<const float*>(sharp.base_address), bytes / sizeof(float));
            }
        }
    }
    if (FrameCapture::Active()) {
        const auto* ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        FrameCapture::Draw(vs_info.pgm_hash, ps ? ps->pgm_hash : 0, num_indices, num_instances);
        if (const auto& bc = regs.blend_control[0]; bc.enable && regs.color_buffers[0]) {
            char note[128];
            std::snprintf(note, sizeof(note), "\n  blend ps %08x idx %u: src %u dst %u func %u z %u%u",
                          u32(ps ? ps->pgm_hash : 0), num_indices, u32(bc.color_src_factor),
                          u32(bc.color_dst_factor), u32(bc.color_func),
                          u32(regs.depth_control.depth_enable),
                          u32(regs.depth_control.depth_write_enable));
            FrameCapture::Note(note);
        }
    }
    DebugState.IncDrawCall();

    ResetBindings(false);
    scheduler.KickRecording();
}

void Rasterizer::DrawIndirect(bool is_indexed, VAddr arg_address, u32 offset, u32 stride,
                              u32 max_count, VAddr count_address, u16 vertex_sgpr_offset,
                              u16 instance_sgpr_offset) {
    RENDERER_TRACE;
    MaybeSubmitEarly();
    // bbport: like direct draws, handed to the recording thread after the pipeline selection
    // (else the GPU thread waited here for a whole frame of queued draws).
    const bool pipelined = UseDrawPipe() && FilterDrawPasses() &&
                           !BbToggle::Disabled(BbToggle::PipelinedIndirectDraws);
    if (!pipelined) {
        DrainDrawPipe();
        scheduler.PopPendingOperations();
        if (!FilterDraw()) {
            return;
        }
    }

    const DrawIndirectParams params = {
        .vertex_sgpr_offset = vertex_sgpr_offset,
        .instance_sgpr_offset = instance_sgpr_offset,
    };
    const GraphicsPipeline* pipeline = pipeline_cache.GetGraphicsPipeline(params);
    if (!pipeline) {
        return;
    }
    const IndirectDraw indirect = {arg_address + offset, count_address, stride, max_count};
    if (pipelined) {
        PostDraw(pipeline, nullptr, is_indexed, 0, nullptr, &indirect);
        return;
    }
    DrawIndirectRecord(pipeline, is_indexed, indirect);
}

void Rasterizer::DrawIndirectRecord(const GraphicsPipeline* pipeline, bool is_indexed,
                                    const IndirectDraw& indirect) {
    if (scheduler.ChainOpen()) [[unlikely]] {
        scheduler.CloseChain(Vulkan::Scheduler::ChainCloseDraw);
    }
    if (DrawPipe::OnStageB()) {
        scheduler.PopPendingOperations();
    }
    const VAddr count_address = indirect.count;
    const u32 stride = indirect.stride;
    const u32 max_count = indirect.max_count;

    // Indirect arguments may be GPU-written: leave these draws on camera fallback.
    motion_draw = false;
    motion_geometry = 0;
    PrepareRenderState(pipeline);
    if (upscaler->Enabled() && std::popcount(pipeline->GetGraphicsKey().mrt_mask) == 1) {
        const auto& viewport = Regs().viewports[0];
        upscaler->OnDraw(pipeline->GetStage(Shader::SwStage::Vertex).pgm_hash,
                         cb_descs[0].first, db_desc.first,
                         UiComposition::NativeViewport(viewport.xscale * 2, viewport.yscale * 2));
    }
    if (!BindResources(pipeline)) {
        return;
    }
    const auto state = BeginRendering(pipeline);

    BindVertexBuffers(pipeline);
    if (is_indexed) {
        BindIndexBuffer();
    }

    const auto [buffer, base] =
        buffer_cache.ObtainBuffer(indirect.args, stride * max_count, false);
    needs_barrier |= runtime.IsBufferAccessed(buffer, base, stride * max_count);

    const VideoCore::Buffer* count_buffer;
    u64 count_offset;
    if (count_address != 0) {
        std::tie(count_buffer, count_offset) = buffer_cache.ObtainBuffer(count_address, 4, false);
        needs_barrier |= runtime.IsBufferAccessed(count_buffer, count_offset, 4);
    }

    if (needs_barrier) {
        runtime.FlushBarriers();
    }

    // bbport: screen-space (clip disabled) draws into the upscaler's output-size images.
    push_data.xscale *= target_scale[0];
    push_data.xoffset = push_data.xoffset * target_scale[0] + target_offset[0];
    push_data.yscale *= target_scale[1];
    push_data.yoffset = push_data.yoffset * target_scale[1] + target_offset[1];
    pipeline->BindResources(set_writes, push_data);
    draw_jitter = {};
    if (upscaler->Enabled() && db_desc.first && db_desc.first == camera_motion->Depth()) {
        draw_jitter = upscaler->Jitter();
    }
    UpdateDynamicState(pipeline, is_indexed);
    MarkPass(pipeline, state);
    scheduler.BeginRendering(state);

    ASSERT(stride == (is_indexed ? sizeof(VkDrawIndexedIndirectCommand)
                                 : sizeof(VkDrawIndirectCommand)));
    const vk::Pipeline handle = pipeline->Handle();
    const vk::Buffer args = buffer->Handle();
    const u64 args_offset = base;
    const vk::Buffer counts = count_address != 0 ? count_buffer->Handle() : vk::Buffer{};
    const u64 counts_offset = count_address != 0 ? count_offset : 0;
    const void* checkpoint = nullptr;
    if (g_gpu_checkpoints) {
        const auto* ps = pipeline->GetStages()[u32(Shader::SwStage::Fragment)];
        checkpoint = NoteCheckpoint(is_indexed ? "indexed indirect draw" : "indirect draw",
                                    pipeline->GetStage(Shader::SwStage::Vertex).pgm_hash,
                                    ps ? ps->pgm_hash : 0, max_count, stride,
                                    count_address != 0, indirect.args);
    }
    const bool bind_pipeline =
        ShouldBindPipeline(scheduler, vk::PipelineBindPoint::eGraphics, handle);
    scheduler.Record([=](vk::CommandBuffer cmdbuf) {
        if (checkpoint) {
            BeginCheckpoint(cmdbuf, checkpoint);
        }
        if (bind_pipeline) {
            cmdbuf.bindPipeline(vk::PipelineBindPoint::eGraphics, handle);
        }
        if (is_indexed) {
            if (counts) {
                cmdbuf.drawIndexedIndirectCount(args, args_offset, counts, counts_offset, max_count,
                                                stride);
            } else {
                cmdbuf.drawIndexedIndirect(args, args_offset, max_count, stride);
            }
        } else if (counts) {
            cmdbuf.drawIndirectCount(args, args_offset, counts, counts_offset, max_count, stride);
        } else {
            cmdbuf.drawIndirect(args, args_offset, max_count, stride);
        }
        EndCheckpoint(cmdbuf, checkpoint);
    });
    DebugState.IncDrawCall();

    ResetBindings(false);
    scheduler.KickRecording();
}

void Rasterizer::NoteSmallWrittenBuffers(const Shader::Info& stage) {
    static const bool env_sync = [] {
        const char* env = std::getenv("BB_READBACK_SMALL_BUFFERS");
        return env && std::string_view{env} == "sync";
    }();
    static const bool env_enabled = [] {
        const char* env = std::getenv("BB_READBACK_SMALL_BUFFERS");
        return !(env && env[0] == '0');
    }();
    if (!env_sync &&
        !BbToggle::ChapterOverride(BbToggle::ChapterSmallBuffersOn,
                                   BbToggle::ChapterSmallBuffersOff, env_enabled)) {
        return;
    }
    boost::container::small_vector<std::pair<VAddr, u32>, 4> candidates;
    for (const auto& desc : stage.buffers) {
        if (desc.IsSpecial() || !desc.is_written) {
            continue;
        }
        const auto sharp = desc.GetSharp(stage);
        const u32 size = sharp.GetSize();
        if (!sharp.base_address || size == 0 || size > 64) {
            continue;
        }
        candidates.emplace_back(sharp.base_address, size);
    }
    if (candidates.empty()) {
        return;
    }
    std::scoped_lock lk{small_written_mutex};
    for (const auto& range : candidates) {
        if (small_written_buffers.size() >= 16) {
            break;
        }
        if (std::ranges::find(small_written_buffers, range) == small_written_buffers.end()) {
            small_written_buffers.push_back(range);
        }
    }
}

namespace {
/// BB_COPY64_EOP_READBACK=1 (on in Uncharted 3 profile), from drakolordx7's community build, based
/// on BilalReloaded's GOW3_COPY64_EOP_READBACK. The 64-dword copy shader 6a6422a9 (the scalar copy
/// HLE, vk_shader_hle.cpp) moves the mesh raycaster results into the record arrays the game's CPU
/// code reads. Where its source holds GPU-written bytes it runs on the GPU only unless
/// BB_SCALAR_COPY64_SYNC asks for a guest copy (off in U3: 94 -> 54 FPS), so the guest read stale
/// records: U3 characters sank into the ground, NPCs floated and legs twitched (#727, #745, #751).
/// With this on, only the dwords such a dispatch writes (i < min(groups * 64, user data 6,
/// records)) are read back, and only copies of 64 KiB or less (the game reads values in 0.5-1 KiB
/// blocks; its two large copies a frame are never read): they land on the landing thread once the
/// GPU is done (Copy64Gated: the next end-of-pipe label waits for them).
constexpr u64 Copy64ShaderHash = 0x6a6422a9;
constexpr u64 Copy64ReadbackMax = 64_KB;
constexpr size_t Copy64ReadbackRanges = 256; ///< per end-of-pipe event

bool Copy64Gated();

bool Copy64EopReadback() {
    static const bool env_on = [] {
        const char* env = std::getenv("BB_COPY64_EOP_READBACK");
        const bool enabled = env && env[0] == '1';
        if (enabled) {
            std::printf("COPY64EOP: on: what copy shader 6a6422a9 writes, up to 64 KiB a "
                        "dispatch, lands in guest memory once the GPU is done (%s)\n",
                        Copy64Gated() ? "the end-of-pipe label waits for it"
                                      : "the label does not wait; BB_COPY64_EOP_GATE=1 to wait");
            std::fflush(stdout);
        }
        return enabled;
    }();
    return BbToggle::ChapterOverride(BbToggle::ChapterCopy64EopOn, BbToggle::ChapterCopy64EopOff,
                                     env_on);
}

/// BB_COPY64_EOP_GATE=1: the end-of-pipe label waits for these landings (exact timing, but the
/// game then waits for the GPU every frame: U3 market 88 -> 66 FPS). Default: they land as soon
/// as the GPU is done, without holding the label.
bool Copy64Gated() {
    static const bool env_on = [] {
        const char* env = std::getenv("BB_COPY64_EOP_GATE");
        return env && env[0] == '1';
    }();
    return BbToggle::ChapterOverride(BbToggle::ChapterCopy64EopOn, BbToggle::ChapterCopy64EopOff,
                                     env_on);
}

/// bbport (issue #764, toggle AsyncChain): Uncharted 1's mesh raycaster compute chain,
/// 308607aa -> c92150ba -> the 64-dword copy 6a6422a9 (traced in "Sanctuary?" with bodies on
/// the ground), submitted on a queue of its own: its results no longer wait for the frame.
constexpr u32 ChainStartHash = 0x308607aa;
constexpr u32 ChainMidHash = 0xc92150ba;
/// Writes the meshes the raycaster tests (the skinned bodies). On the graphics queue the chain
/// waited for it, and so for the frame.
constexpr u32 ChainSkinHash = 0x8f067540;

/// More compute shaders that open the chain. In U1 before "Sanctuary?" 67921bad runs right
/// before each 308607aa and writes 1 KiB next to its 8 KiB output, in the same 4 KiB page:
/// write ticks are per page, so on the graphics queue it made the chain wait for the whole
/// command buffer (7.8 ms of an 8 ms landing). BB_CHAIN_PREP=<hash>,... replaces the list
/// (BB_CHAIN_PREP=0: none).
constexpr u32 ChainPrepDefaultHash = 0x67921bad;
bool ChainPrepHash(u32 h) {
    static const std::vector<u32> hashes = [] {
        std::vector<u32> list;
        const char* env = std::getenv("BB_CHAIN_PREP");
        if (!env) {
            list.push_back(ChainPrepDefaultHash);
        } else {
            for (const char* p = env; *p;) {
                char* end;
                const u64 value = std::strtoull(p, &end, 16);
                if (end == p) {
                    break;
                }
                list.push_back(u32(value));
                p = *end == ',' ? end + 1 : end;
            }
        }
        return list;
    }();
    return std::find(hashes.begin(), hashes.end(), h) != hashes.end();
}

/// A 64-dword copy writing what the chain's first dispatch read before opens the chain itself.
/// U1 before "Sanctuary?": the raycaster's 512-byte inputs are copied from CPU-written guest
/// memory (never GPU-written) on the graphics queue right before the chain, which then waited
/// ~8 ms for that command buffer. On by default (BB_CHAIN_FEED_COPY=0: off).
bool ChainFeedCopyOn() {
    static const bool on = [] {
        const char* env = std::getenv("BB_CHAIN_FEED_COPY");
        return !(env && env[0] == '0');
    }();
    return on;
}

/// The latest 256 distinct ranges the chain's first dispatch read, oldest replaced first: the
/// raycaster's buffers move as the game goes on (a list that only filled up stopped learning
/// after a while of play).
std::mutex chain_input_mutex;
std::array<std::pair<VAddr, u64>, 256> chain_inputs{};
u32 chain_input_next = 0;

void NoteChainInput(VAddr address, u64 size) {
    if (!ChainFeedCopyOn() || !address || !size) {
        return;
    }
    std::scoped_lock lk{chain_input_mutex};
    for (const auto& [a, s] : chain_inputs) {
        if (a == address && s == size) {
            return;
        }
    }
    chain_inputs[chain_input_next++ % chain_inputs.size()] = {address, size};
}

bool FeedsChain(VAddr address, u64 size) {
    std::scoped_lock lk{chain_input_mutex};
    for (const auto& [a, s] : chain_inputs) {
        if (s && address < a + s && a < address + size) {
            return true;
        }
    }
    return false;
}

bool AsyncChainDispatch(Vulkan::Scheduler& scheduler, u64 hash) {
    if (!scheduler.ChainAvailable() || BbToggle::Disabled2(BbToggle::AsyncChain)) {
        return false;
    }
    const u32 h = static_cast<u32>(hash);
    return h == ChainStartHash || h == ChainSkinHash || ChainPrepHash(h) ||
           (scheduler.ChainOpen() && (h == ChainMidHash || h == u32(Copy64ShaderHash)));
}

/// Ends a chain dispatch (BeginAsyncChain) when it goes out of scope; the copy closes the chain.
struct ChainScope {
    Vulkan::Scheduler* scheduler;
    u32 hash;
    ~ChainScope() {
        if (!scheduler) {
            return;
        }
        scheduler->EndChainDispatch();
        if (hash == u32(Copy64ShaderHash)) {
            scheduler->CloseChain(Vulkan::Scheduler::ChainCloseEnd);
        }
    }
};
} // namespace

bool Rasterizer::NoteCopy64Readback(const Shader::Info& stage) {
    if (!Copy64EopReadback()) {
        return false;
    }
    const auto copy = RaycasterCopyRange(stage, CsRegs());
    if (!copy || copy->size == 0 || copy->size > Copy64ReadbackMax) {
        return false;
    }
    std::scoped_lock lk{small_written_mutex};
    for (const auto& [address, bytes] : copy64_readbacks) {
        if (address == copy->dst && bytes == copy->size) {
            return true;
        }
    }
    if (copy64_readbacks.size() >= Copy64ReadbackRanges) {
        static std::atomic<bool> told{false};
        if (!told.exchange(true, std::memory_order_relaxed)) {
            std::printf("COPY64EOP: more than %zu copies before an end-of-pipe event, the rest "
                        "not read back\n", Copy64ReadbackRanges);
        }
        return false;
    }
    copy64_readbacks.emplace_back(copy->dst, static_cast<u32>(copy->size));
    return Copy64Gated();
}

void Rasterizer::ReadBackSmallWrittenBuffers() {
    // Linux fork: copied without waiting for the GPU (BufferCache::ReadMemoryAsync): the game
    // gets the value once the GPU is past the event instead of right at it. Waiting for the GPU
    // at every end-of-pipe event (ReadMemory) cost Uncharted 1 on the Steam Deck 40% of its
    // frame rate. BB_READBACK_SMALL_BUFFERS=sync: the waiting copy.
    static const bool sync = [] {
        const char* env = std::getenv("BB_READBACK_SMALL_BUFFERS");
        return env && std::string_view{env} == "sync";
    }();
    std::vector<std::pair<VAddr, u32>> ranges;
    std::vector<std::pair<VAddr, u32>> copy64;
    {
        std::scoped_lock lk{small_written_mutex};
        ranges.swap(small_written_buffers);
        copy64.swap(copy64_readbacks);
    }
    // The read back waits for the whole GPU queue (U3 pub: 27 instead of 46 FPS with the other
    // run of the pair at the same time). The bytes land on the landing thread instead, once the
    // work that wrote them is done, and the end-of-pipe label waits for them (landing_gate.h):
    // the guest sees the same data in the same order without a thread waiting for the GPU.
    // BB_READBACK_SMALL_DEFER=0: wait here as before.
    static const bool defer = [] {
        const char* env = std::getenv("BB_READBACK_SMALL_DEFER");
        return !(env && env[0] == '0');
    }();
    // Gated: the end-of-pipe label waits for the landing, i.e. for the GPU to finish that work
    // (the guest then never reads it early, but loses the overlap with the GPU: U3 pub 46 of 60
    // FPS). Default: the bytes land when the GPU is done and the label does not wait.
    // BB_READBACK_SMALL_GATE=1: gated.
    static const bool gated = [] {
        const char* env = std::getenv("BB_READBACK_SMALL_GATE");
        return env && env[0] == '1';
    }();
    bool queued_async = false;
    if (!sync && defer) {
        std::vector<std::pair<VAddr, u32>> unhandled;
        buffer_cache.DeferGuestCopyBatch(ranges, gated, unhandled);
        for (const auto& [address, size] : unhandled) {
            buffer_cache.ReadMemoryAsync(address, size);
            queued_async = true;
        }
    } else {
        for (const auto& [address, size] : ranges) {
            if (sync) {
                buffer_cache.ReadMemory(address, size, false, true);
            } else {
                buffer_cache.ReadMemoryAsync(address, size);
                queued_async = true;
            }
        }
    }
    // ReadMemoryAsync defers completion via PriorityPendingOpsThread, which waits directly on
    // work_semaphore without flushing; flush once so the copy tick is always submitted.
    if (queued_async) {
        scheduler.Flush();
    }
    // BB_COPY64_EOP_READBACK (NoteCopy64Readback): gated with BB_COPY64_EOP_GATE=1.
    const bool copy64_gated = Copy64Gated();
    if (defer) {
        std::vector<std::pair<VAddr, u32>> copy64_unhandled;
        buffer_cache.DeferGuestCopyBatch(copy64, copy64_gated, copy64_unhandled);
        for (const auto& [address, size] : copy64_unhandled) {
            buffer_cache.ReadMemory(address, size, false, true);
        }
    } else {
        for (const auto& [address, size] : copy64) {
            if (!buffer_cache.IsRangeGpuWritten(address, size)) {
                continue; // nothing GPU-written there: the guest copy is current
            }
            buffer_cache.ReadMemory(address, size, false, true);
        }
    }
}

/// bbport (AsyncChainDispatch): opens or continues the chain for this dispatch, recorded into a
/// command buffer submitted on a queue of its own; true then. Inputs written by graphics work
/// still running are waited for; what an earlier dispatch of the same chain wrote is ordered
/// inside it. Any other dispatch closes an open chain. `extra`/`extra_size`: a further input
/// (indirect arguments).
/// The thread recording opens, fills and closes it: the draw recording thread for pipelined
/// dispatches, in order with the draws, or the GPU command thread once the pipe is drained
/// (never both at once), so its dispatches do not drain the pipe.
bool Rasterizer::BeginAsyncChain(const Shader::Info& cs, VAddr extra, u64 extra_size) {
    // A copy feeding the chain opens it (ChainFeedCopyOn; the copy closes it again,
    // ChainScope), so the chain's first dispatch finds its input on the chain queue.
    const auto feeds_chain = [&] {
        if (!ChainFeedCopyOn() || u32(cs.pgm_hash) != u32(Copy64ShaderHash) ||
            cs.buffers.size() != 2 || scheduler.ChainOpen() || !scheduler.ChainAvailable() ||
            BbToggle::Disabled2(BbToggle::AsyncChain)) {
            return false;
        }
        const auto src = cs.buffers[0].GetSharp(cs);
        const auto dst = cs.buffers[1].GetSharp(cs);
        const u64 bytes = std::min<u64>(src.GetSize(), dst.GetSize());
        return bytes && FeedsChain(dst.base_address, bytes);
    };
    if (!IsGpuSideThread() || !cs.images.empty() ||
        (!AsyncChainDispatch(scheduler, cs.pgm_hash) && !feeds_chain())) {
        if (scheduler.ChainOpen()) {
            scheduler.CloseChain(Vulkan::Scheduler::ChainCloseDispatch);
        }
        return false;
    }
    // Write ticks are the timeline value once done: the writing command buffer's + 1. Ticks of
    // the open chain itself are ordered inside it; those of earlier chains on its queue.
    const u64 own_tick = scheduler.ChainOpen() ? scheduler.CurrentTick() : ~u64{0};
    u64 wait_tick = 0;
    const auto input = [&](VAddr address, u64 size) {
        const u64 done = buffer_cache.LatestGpuWriteTick(address, size);
        const u64 tick = done ? done - 1 : 0;
        if (tick && tick < own_tick && !scheduler.IsChainTick(tick) && !scheduler.IsFree(tick)) {
            wait_tick = std::max(wait_tick, tick);
        }
    };
    if (extra_size) {
        input(extra, extra_size);
    }
    for (const auto& desc : cs.buffers) {
        if (desc.IsSpecial()) {
            continue;
        }
        const auto sharp = desc.GetSharp(cs);
        if (sharp.base_address && sharp.GetSize() != 0) {
            if (!desc.is_written && u32(cs.pgm_hash) == ChainStartHash) {
                NoteChainInput(sharp.base_address, sharp.GetSize());
            }
            input(sharp.base_address, sharp.GetSize());
        }
    }
    scheduler.BeginChainDispatch(wait_tick);
    return true;
}

void Rasterizer::DispatchDirect() {
    RENDERER_TRACE;
    BbStats::dispatches.fetch_add(1, std::memory_order_relaxed);
    // bbport: like draws, handed to the draw recording thread after the pipeline selection.
    const bool pipelined = UseDrawPipe() && !BbToggle::Disabled(BbToggle::PipelinedDispatch);
    if (!pipelined) {
        DrainDrawPipe();
    }
    const ComputePipeline* pipeline = pipeline_cache.GetComputePipeline();
    if (!pipeline) {
        return;
    }
    const auto& cs = pipeline->GetStage(Shader::SwStage::Compute);
    if (pipelined && !IsGuestMemoryShaderHLE(cs.pgm_hash)) {
        PostDraw(pipeline, nullptr, false, 0, &CsRegs());
        return;
    }
    if (pipelined) {
        if (const auto stage_b = GuestCopyOnStageB(cs)) {
            PostDraw(pipeline, nullptr, false, 0, &CsRegs());
            // Constants overlapping the destination are bound on the recording thread, after
            // it. Noted once the dispatch is queued: the position is the dispatch's own.
            NotePendingGpuWrite(stage_b->dst, stage_b->size);
            return;
        }
    }
    DrainDrawPipe();
    DispatchRecord(pipeline);
}

std::optional<Rasterizer::StageBCopy> Rasterizer::GuestCopyOnStageB(const Shader::Info& cs) {
    // bbport: U2 runs ~10 raycaster copies a frame (a 64-dword copy shader). Done here, each
    // drained the draw pipe: the GPU command thread waited for the recording thread to run dry
    // (~30% of it in the Borneo jungle) and the recording thread then idled. A copy of GPU data
    // (results of raycaster dispatches already recorded) writes guest memory only for the record
    // arrays the game's CPU code reads, and only through DeferGuestCopy, never the constants the
    // SRT walkers here read, so it runs in order on the recording thread. Only then, though:
    // the guest memory copy the HLE makes otherwise (BB_SCALAR_COPY64_SYNC=1, or =2 without
    // BB_SCALAR_COPY64_DEFER=1, or a source with no GPU-written bytes yet, such as one only a
    // queued write overlaps) would land after the SRT walkers here read the destination for
    // the draws behind it (the stale constants of U3's exploded cloth, ExecuteScalarCopyHLE).
    // Those still drain and copy here. BB_HLE_PIPE=0 or toggle2 PipelinedRaycasterCopies: off.
    static const bool enabled = [] {
        const char* env = std::getenv("BB_HLE_PIPE");
        return !(env && env[0] == '0');
    }();
    if (!enabled || BbToggle::Disabled2(BbToggle::PipelinedRaycasterCopies)) {
        return std::nullopt;
    }
    // bbport: also pipeline SCALAR_COPY (0x2d215c3b) dispatches that never touch guest memory
    // (e.g. >= 1 MiB depth copies and GPU-written sources) and SCALAR_COPY64 dispatches that do
    // not need DeferGuestCopy (>= 1 MiB or sync_64 == 0 / !both), avoiding Stage A DrainDrawPipe()
    // stalls at DispatchDirect. Only thread-safe LockedRangeSet queries (IsRangeGpuWritten) and
    // 40-bit bounds checks (IsValidGpuMapping) are used here on Stage A while Stage B mutates
    // MemoryTracker. BB_SCALAR_COPY_PIPE=0: off (A/B).
    static const bool scalar_pipe = [] {
        const char* env = std::getenv("BB_SCALAR_COPY_PIPE");
        return !(env && env[0] == '0');
    }();
    static constexpr u64 ScalarCopyHash = 0x2d215c3b;
    static constexpr u64 OneMiB = 1ull << 20;

    if (cs.pgm_hash == ScalarCopyHash) {
        if (!scalar_pipe || cs.buffers.size() != 2 ||
            BbToggle::Disabled(BbToggle::MultiCopyShader)) {
            return std::nullopt;
        }
        const auto ud = cs.UserData();
        if (ud.size() <= 6) {
            return std::nullopt;
        }
        const auto src = cs.buffers[0].GetSharp(cs);
        const auto dst = cs.buffers[1].GetSharp(cs);
        if (src.GetStride() != 4 || dst.GetStride() != 4 || !src.base_address ||
            !dst.base_address) {
            return std::nullopt;
        }
        const u64 count =
            std::min<u64>({u64(CsRegs().dim_x), ud[6], src.num_records, dst.num_records});
        const u64 size = count * 4;
        if (size == 0) {
            return StageBCopy{}; // the HLE takes it and writes nothing
        }
        if (!memory->IsValidGpuMapping(src.base_address, size) ||
            !memory->IsValidGpuMapping(dst.base_address, size)) {
            return std::nullopt;
        }
        if (size >= OneMiB) {
            // ExecuteScalarCopyHLE never writes guest memory for >= 1 MiB when either side holds
            // GPU-written data (depth/RT copies after SyncImageToBuffer / ObtainBuffer): it syncs
            // the source image and runs on the GPU. IsRangeGpuWritten uses LockedRangeSet
            // (std::shared_mutex) and implies IsRegionGpuModified without racing Stage B's
            // MemoryTracker or bleeding across 4K/16K page boundaries.
            if (buffer_cache.IsRangeGpuWritten(src.base_address, size) ||
                buffer_cache.IsRangeGpuWritten(dst.base_address, size)) {
                return StageBCopy{dst.base_address, size};
            }
            return std::nullopt;
        }
        const auto& cfg = ScalarCopySwitches();
        // For group_size == 1 and size < 1 MiB, ExecuteScalarCopyHLE leaves guest memory untouched
        // iff src has GPU-written bytes (never CPU-only U3 cloth/blood constants) and neither
        // small_sync nor sync_all is set.
        if (!cfg.small_sync && !cfg.sync_all &&
            buffer_cache.IsRangeGpuWritten(src.base_address, size)) {
            return StageBCopy{dst.base_address, size};
        }
        return std::nullopt;
    }

    const auto copy = RaycasterCopyRange(cs, CsRegs());
    if (!copy) {
        return std::nullopt;
    }
    if (copy->size == 0) {
        return StageBCopy{}; // the HLE takes it and writes nothing
    }
    if (!memory->IsValidGpuMapping(copy->src, copy->size) ||
        !memory->IsValidGpuMapping(copy->dst, copy->size)) {
        return std::nullopt;
    }
    if (scalar_pipe && copy->size >= OneMiB) {
        if (buffer_cache.IsRangeGpuWritten(copy->src, copy->size) ||
            buffer_cache.IsRangeGpuWritten(copy->dst, copy->size)) {
            return StageBCopy{copy->dst, copy->size};
        }
        return std::nullopt;
    }
    const auto& cfg = ScalarCopySwitches();
    const bool needs_defer =
        !scalar_pipe || (copy->size < OneMiB && cfg.both && cfg.sync_64 == 2);
    // A source with GPU-written bytes stays so when the copy runs (writes queued meanwhile
    // only add to them); one that only a queued write overlaps is copied in guest memory.
    if (!buffer_cache.IsRangeGpuWritten(copy->src, copy->size) ||
        !RaycasterCopyLeavesGuestMemory(copy->size) ||
        (needs_defer && !buffer_cache.CanDeferGuestCopy(copy->src, copy->dst, copy->size))) {
        return std::nullopt;
    }
    return StageBCopy{copy->dst, copy->size};
}

// bbport: NVIDIA's DLSS-FG Programming Guide (p.17): with frame generation the game's motion blur
// is shortened by the multiplier (1/2 for 2x, 1/4 for 4x). Compute 19367542 samples along each
// pixel's motion for max(0, c12 |v|^2 + c13) / |v| pixels; scaling constants 12 and 13 by
// 1 / (frames generated + 1) shortens the blur without changing shaders.
// BB_FG_MOTION_BLUR_SCALE=0: leave the blur at full length with frame generation (comparison).
void Rasterizer::ScaleMotionBlur(const Shader::Info& cs) {
    static const bool enabled = [] {
        const char* env = std::getenv("BB_FG_MOTION_BLUR_SCALE");
        return !(env && env[0] == '0');
    }();
    const u32 generated = g_frame_gen_shown.load(std::memory_order_relaxed);
    const u32 multiplier = enabled ? generated + 1 : 1;
    static u32 told_multiplier = 1;
    static int tells = 0;
    if (multiplier != told_multiplier && tells < 12) {
        ++tells;
        told_multiplier = multiplier;
        if (multiplier > 1) {
            std::printf("Frame generation: the game's motion blur at 1/%u (NVIDIA's rule)\n",
                        multiplier);
        } else {
            std::printf("Frame generation: the game's motion blur at full length (no frames "
                        "generated)\n");
        }
        std::fflush(stdout);
    }
    if (!enabled && generated) {
        static bool noted = false;
        if (!noted) {
            noted = true;
            std::printf("Frame generation: the game's motion blur at full length "
                        "(BB_FG_MOTION_BLUR_SCALE=0)\n");
            std::fflush(stdout);
        }
    }
    if (multiplier == 1) {
        return;
    }
    const auto skip = [](const char* why) {
        static int noted = 0;
        if (noted++ < 3) {
            std::printf("Frame generation: motion blur left at full length (%s)\n", why);
            std::fflush(stdout);
        }
    };
    if (cs.buffers.empty() || cs.buffers[0].IsSpecial() || cs.buffers[0].is_written) {
        skip("other constant binding");
        return;
    }
    vk::WriteDescriptorSet* write = nullptr;
    for (auto& candidate : set_writes) {
        if (candidate.dstBinding == 0 && candidate.descriptorCount == 1 &&
            candidate.descriptorType == vk::DescriptorType::eStorageBuffer &&
            candidate.pBufferInfo) {
            write = &candidate;
            break;
        }
    }
    constexpr u32 ScaledFirst = 12, ScaledLast = 13, MaxBytes = 1024;
    const u32 adjust = push_data.buf_offsets[0];
    std::array<u8, MaxBytes + 256> bytes{};
    u32 size = 0;
    if (const RingBinding* ring = num_ring_stages ? FindRingBinding(cs, 0) : nullptr) {
        size = std::min<u32>(ring->size, MaxBytes) & ~15u;
        if (adjust == 0 && size >= 16) {
            std::memcpy(bytes.data(), constant_ring->Data(ring->offset), size);
        } else {
            size = 0;
        }
    } else {
        const auto sharp = cs.buffers[0].GetSharp(cs);
        size = u32(std::min<u64>(sharp.GetSize(), MaxBytes));
        if (!sharp.base_address || size == 0 ||
            buffer_cache.IsRegionGpuModified(sharp.base_address, size) ||
            !memory->IsValidGpuMapping(sharp.base_address, size)) {
            size = 0;
        } else {
            std::memcpy(bytes.data() + adjust, reinterpret_cast<const u8*>(sharp.base_address),
                        size);
            size += adjust;
        }
    }
    if (!write || size < adjust + (ScaledLast + 1) * 4) {
        skip("constants not readable");
        return;
    }
    const float factor = 1.0f / float(multiplier);
    for (u32 k = ScaledFirst; k <= ScaledLast; ++k) {
        float value;
        std::memcpy(&value, bytes.data() + adjust + k * 4, 4);
        value *= factor;
        std::memcpy(bytes.data() + adjust + k * 4, &value, 4);
    }
    static int shown = 0;
    if (shown++ < 2) {
        float c12, c13;
        std::memcpy(&c12, bytes.data() + adjust + 48, 4);
        std::memcpy(&c13, bytes.data() + adjust + 52, 4);
        std::printf("Frame generation: motion blur constants 12/13 now %g %g (x%g)\n", c12, c13,
                    factor);
        std::fflush(stdout);
    }
    auto& stream = buffer_cache.GetStreamBuffer();
    const u64 offset = stream.Copy(bytes.data(), size, instance.StorageMinAlignment());
    blur_scale_info = vk::DescriptorBufferInfo{stream.Handle(), offset, size};
    write->pBufferInfo = &blur_scale_info;
}

void Rasterizer::DispatchRecord(const ComputePipeline* pipeline) {
    gbuffer_draw = false;

    scheduler.PopPendingOperations();

    const auto& cs_program = CsRegs();

    const auto& cs = pipeline->GetStage(Shader::SwStage::Compute);
    if (SkipShader(cs.pgm_hash)) {
        return;
    }
    // After the resource binding: its transfers (image uploads, downloads) mark themselves.
    const auto mark = [&] {
        if (auto* profiler = GpuProfiler::Get()) {
            profiler->Mark(cs.pgm_hash ^ 0xD15Aull, [&] {
                return fmt::format("dispatch cs {:016x} ({}x{}x{} groups)", cs.pgm_hash,
                                   cs_program.dim_x, cs_program.dim_y, cs_program.dim_z);
            });
        }
    };
    // bbport (AsyncChainDispatch): the raycaster's chain on a queue of its own.
    ChainScope chain_scope{BeginAsyncChain(cs, 0, 0) ? &scheduler : nullptr,
                           static_cast<u32>(cs.pgm_hash)};
    if (upscaler->Enabled()) {
        upscaler->OnDispatch(cs.pgm_hash);
    }
    if (ExecuteShaderHLE(cs, Regs(), cs_program, *this)) {
        return;
    }
    // bbport diagnosis: BB_TRACE_CS=<hash>: that compute shader's buffers (first 200 dispatches),
    // with the buffer cache's view of them before binding.
    static const u64 trace_cs = [] {
        const char* env = std::getenv("BB_TRACE_CS");
        return env ? std::strtoull(env, nullptr, 16) : 0ull;
    }();
    if (trace_cs && u32(cs.pgm_hash) == u32(trace_cs)) {
        static std::atomic<u32> traced{0};
        if (traced.load() == 0) {
            std::printf("Trace cs %08x: workgroup %ux%ux%u, LDS %u bytes, subgroup %u; lane id %d, "
                        "shuffle %d, ballot %d, quad %d, readconst %d, dma %d\n",
                        u32(cs.pgm_hash), cs_program.num_thread_x.full, cs_program.num_thread_y.full,
                        cs_program.num_thread_z.full, cs_program.SharedMemSize(),
                        instance.SubgroupSize(), int(cs.uses_lane_id), int(cs.uses_group_shuffle),
                        int(cs.uses_group_ballot), int(cs.uses_group_quad), int(cs.has_readconst),
                        int(cs.uses_dma));
        }
        if (traced.fetch_add(1) < 200) {
            for (u32 i = 0; i < cs.buffers.size(); ++i) {
                const auto& desc = cs.buffers[i];
                if (desc.IsSpecial()) continue;
                const auto sharp = desc.GetSharp(cs);
                std::printf("Trace cs %08x buffer %u: %#llx size %u stride %u written %d gpu %d "
                            "cpu %d\n",
                            u32(cs.pgm_hash), i,
                            static_cast<unsigned long long>(sharp.base_address),
                            u32(sharp.GetSize()), u32(sharp.GetStride()), int(desc.is_written),
                            int(buffer_cache.IsRegionGpuModified(sharp.base_address,
                                                                 sharp.GetSize())),
                            int(buffer_cache.IsRegionCpuModified(sharp.base_address,
                                                                 sharp.GetSize())));
            }
        }
    }

    if (!BindResources(pipeline)) {
        return;
    }
    if (u32(cs.pgm_hash) == 0x19367542u) [[unlikely]] {
        ScaleMotionBlur(cs);
    }
    NoteSmallWrittenBuffers(cs);
    // Gated (BB_COPY64_EOP_GATE=1): submitted at once below, so the landing waits for this dispatch alone.
    const bool copy64_readback = NoteCopy64Readback(cs);
    if (StaleCheckEnabled()) {
        VAddr slot = ~VAddr{0};
        u64 slot_size = 0;
        u32 slot_stride = 0;
        for (const auto& desc : cs.buffers) {
            if (!desc.IsSpecial() && desc.is_written) {
                const auto sharp = desc.GetSharp(cs);
                if (sharp.base_address < slot) {
                    slot = sharp.base_address;
                    slot_size = sharp.GetSize();
                    slot_stride = sharp.GetStride();
                }
            }
        }
        if (slot_size) {
            VAddr input = 0;
            for (const auto& desc : cs.buffers) {
                if (!desc.IsSpecial() && !desc.is_written) {
                    input = desc.GetSharp(cs).base_address;
                    break;
                }
            }
            NoteComputeSlot(slot, slot_size, slot_stride, u32(cs.pgm_hash), input);
        }
    }
    // bbport diagnosis: BB_CS_BONE_CHECK=<cs hash>: that compute shader's small read-only
    // buffers of 3x4 matrices (multiples of 48 bytes up to 64 KiB) with values no transform has
    // (NaN, infinity, beyond 1e5) or all-zero matrices, in guest memory at the dispatch.
    static const u64 cs_bone_check = [] {
        const char* env = std::getenv("BB_CS_BONE_CHECK");
        return env ? std::strtoull(env, nullptr, 16) : 0ull;
    }();
    if (cs_bone_check && u32(cs.pgm_hash) == u32(cs_bone_check)) {
        static u64 checked = 0, reports = 0;
        for (u32 b = 0; b < cs.buffers.size(); ++b) {
            const auto& desc = cs.buffers[b];
            if (desc.IsSpecial() || desc.is_written) continue;
            const auto sharp = desc.GetSharp(cs);
            const u32 size = sharp.GetSize();
            const VAddr address = sharp.base_address;
            if (size < 48 || size > 65536 || size % 48 || !memory->IsValidGpuMapping(address, 0) ||
                memory->ClampRangeSize(address, size) != size) {
                continue;
            }
            ++checked;
            const auto* f = reinterpret_cast<const float*>(address);
            u32 bad = 0, zero_matrices = 0;
            for (u32 i = 0; i < size / 4; ++i) {
                bad += !(std::fabs(f[i]) < 1e5f);
            }
            for (u32 m = 0; m < size / 48; ++m) {
                bool zero = true;
                for (u32 i = 0; i < 12 && zero; ++i) zero = f[m * 12 + i] == 0.0f;
                zero_matrices += zero;
            }
            if ((bad || zero_matrices) && reports++ < 300) {
                std::string where;
                for (u32 m = 0, listed = 0; m < size / 48 && listed < 6; ++m) {
                    for (u32 i = 0; i < 12; ++i) {
                        if (!(std::fabs(f[m * 12 + i]) < 1e5f)) {
                            where += fmt::format(" m{}[{}]={:g}", m, i, f[m * 12 + i]);
                            ++listed;
                            break;
                        }
                    }
                }
                std::printf("CS bone check: frame %llu buffer %u at %#llx (%u bytes): %u bad floats, "
                            "%u of %u matrices zero, gpu modified %d (%llu checked):%s\n",
                            static_cast<unsigned long long>(BbStats::gpu_frames.load()), b,
                            static_cast<unsigned long long>(address), size, bad, zero_matrices,
                            size / 48, int(buffer_cache.IsRegionGpuModified(address, size)),
                            static_cast<unsigned long long>(checked), where.c_str());
            }
            // With BB_STALE_CHECK (flip-delimited frames): each instance's matrices against the
            // previous frame (instance = mesh, the first input buffer, and its ordinal in the
            // frame). One matrix jumping while the others barely move is printed.
            if (!StaleCheckEnabled() || cs.buffers.empty()) {
                continue;
            }
            static std::unordered_map<u64, std::vector<float>> previous;
            static std::unordered_map<VAddr, u32> ordinals;
            static u64 ordinals_frame = ~0ull, jumps = 0;
            const u64 frame = Stale().frames;
            if (frame != ordinals_frame) {
                ordinals.clear();
                ordinals_frame = frame;
            }
            const VAddr mesh = cs.buffers[0].GetSharp(cs).base_address;
            const u64 key = (mesh << 8) ^ ordinals[mesh]++;
            auto& last = previous[key];
            const u32 matrices = size / 48;
            if (last.size() == size / 4) {
                float largest = 0.0f, typical = 0.0f;
                u32 largest_at = 0;
                for (u32 m = 0; m < matrices; ++m) {
                    float diff = 0.0f;
                    for (u32 i = 0; i < 12; ++i) {
                        diff = std::max(diff, std::fabs(f[m * 12 + i] - last[m * 12 + i]));
                    }
                    if (diff > largest) {
                        largest = diff;
                        largest_at = m;
                    }
                    typical += diff / matrices;
                }
                if (largest > 1.0f && largest > 8.0f * typical && jumps++ < 300) {
                    std::printf("CS bone jump: frame %llu mesh %#llx instance %u matrix %u of %u "
                                "moved %.2f (others %.3f on average) at %#llx\n",
                                static_cast<unsigned long long>(frame),
                                static_cast<unsigned long long>(mesh), ordinals[mesh] - 1,
                                largest_at, matrices, largest, typical,
                                static_cast<unsigned long long>(address));
                }
            }
            last.assign(f, f + size / 4);
        }
    }

    if (needs_barrier || runtime.TrackerFull()) {
        runtime.FlushBarriers();
    }

    scheduler.EndRendering();
    mark();
    pipeline->BindResources(set_writes, push_data);

    const vk::Pipeline handle = pipeline->Handle();
    // bbport: workgroups compiled as smaller ones (Shader::WorkgroupSplit): that many times the
    // workgroups in X.
    const Shader::HwComputeRuntimeInfo hw_cs = {
        .workgroup_size = {cs_program.num_thread_x.full, cs_program.num_thread_y.full,
                           cs_program.num_thread_z.full},
        .indirect = false,
    };
    const u32 workgroup_split = Shader::WorkgroupSplit(cs.cs_split_eligible, hw_cs);
    const u32 dim_x = cs_program.dim_x * workgroup_split, dim_y = cs_program.dim_y,
              dim_z = cs_program.dim_z;
    if (FrameCapture::Active()) {
        FrameCapture::Dispatch(cs.pgm_hash, dim_x, dim_y, dim_z);
    }
    // bbport diagnosis: BB_FULL_BARRIER=1 — every dispatch is followed by a barrier from all
    // commands to all commands (a missing compute -> later read dependency shows as gone);
    // BB_FULL_BARRIER=2 also precedes it with one (earlier reads -> its writes).
    static const int full_barrier = [] {
        const char* env = std::getenv("BB_FULL_BARRIER");
        return env ? std::atoi(env) : 0;
    }();
    const void* checkpoint = NoteCheckpoint("dispatch", cs.pgm_hash, 0, dim_x, dim_y, dim_z, 0);
    const bool bind_pipeline =
        ShouldBindPipeline(scheduler, vk::PipelineBindPoint::eCompute, handle);
    scheduler.Record([=](vk::CommandBuffer cmdbuf) {
        const vk::MemoryBarrier2 barrier = {
            .srcStageMask = vk::PipelineStageFlagBits2::eAllCommands,
            .srcAccessMask = vk::AccessFlagBits2::eMemoryWrite | vk::AccessFlagBits2::eMemoryRead,
            .dstStageMask = vk::PipelineStageFlagBits2::eAllCommands,
            .dstAccessMask = vk::AccessFlagBits2::eMemoryRead | vk::AccessFlagBits2::eMemoryWrite,
        };
        const vk::DependencyInfo dependency{
            .memoryBarrierCount = 1,
            .pMemoryBarriers = &barrier,
        };
        if (full_barrier >= 2) {
            cmdbuf.pipelineBarrier2(dependency);
        }
        if (checkpoint) {
            BeginCheckpoint(cmdbuf, checkpoint);
        }
        if (bind_pipeline) {
            cmdbuf.bindPipeline(vk::PipelineBindPoint::eCompute, handle);
        }
        cmdbuf.dispatch(dim_x, dim_y, dim_z);
        EndCheckpoint(cmdbuf, checkpoint);
        if (full_barrier >= 1) {
            cmdbuf.pipelineBarrier2(dependency);
        }
    });
    DebugState.IncDispatch();

    ResetBindings(true);
    scheduler.KickRecording();
    if (copy64_readback) {
        scheduler.Flush();
    }
}

#include "video_core/renderer_vulkan/vk_rasterizer_tail.inc"
