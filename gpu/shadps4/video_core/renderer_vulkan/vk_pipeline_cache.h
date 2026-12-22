// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <mutex>
#include <optional>
#include <shared_mutex>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <variant>
#include <boost/container/static_vector.hpp>
#include <tsl/robin_map.h>
#include "bbport_shader_preload.h"
#include "bbport_threads.h"
#include "bbport_toggles.h"
#include "common/shared_first_mutex.h"
#include "shader_recompiler/profile.h"
#include "shader_recompiler/recompiler.h"
#include "shader_recompiler/specialization.h"
#include "video_core/renderer_vulkan/vk_compute_pipeline.h"
#include "video_core/renderer_vulkan/vk_graphics_pipeline.h"
#include "video_core/renderer_vulkan/vk_resource_pool.h"

template <>
struct std::hash<vk::ShaderModule> {
    std::size_t operator()(const vk::ShaderModule& module) const noexcept {
        return std::hash<size_t>{}(reinterpret_cast<size_t>((VkShaderModule)module));
    }
};

namespace AmdGpu {
class Liverpool;
}

namespace Serialization {
struct Archive;
}

namespace Shader {
struct Info;
}

namespace Vulkan {

std::shared_mutex& PipelineCacheUse();

class Instance;
class Scheduler;
class ShaderCache;

/// RAII guard that arms `runtime_fault_recover` strictly around speculative guest-memory reads
/// and restores the previous recovery buffer on scope exit, exception unwind, or explicit Disarm().
/// `prev_` is captured before `sigsetjmp` and never mutated so `siglongjmp` cannot clobber it.
class ScopedFaultRecovery {
public:
    ScopedFaultRecovery() noexcept : prev_{runtime_fault_recover} {}
    explicit ScopedFaultRecovery(sigjmp_buf* buf) noexcept : prev_{runtime_fault_recover} {
        runtime_fault_recover = buf;
    }
    ~ScopedFaultRecovery() {
        runtime_fault_recover = prev_;
    }

    ScopedFaultRecovery(const ScopedFaultRecovery&) = delete;
    ScopedFaultRecovery& operator=(const ScopedFaultRecovery&) = delete;

    void Arm(sigjmp_buf* buf) noexcept {
        runtime_fault_recover = buf;
    }

    void Disarm() noexcept {
        runtime_fault_recover = prev_;
    }

private:
    sigjmp_buf* const prev_;
};

/// Temporarily clears `runtime_fault_recover` around host mutex locks, database writes, and
/// Vulkan driver calls (`CompileSPV`, `GraphicsPipeline`, `ComputePipeline`) so speculative
/// `ASSERT_MSG` longjmps or Windows VEH faults never bypass host/driver lock releases.
class SuspendFaultRecovery {
public:
    SuspendFaultRecovery() noexcept : saved_{runtime_fault_recover} {
        runtime_fault_recover = nullptr;
    }
    ~SuspendFaultRecovery() {
        runtime_fault_recover = saved_;
    }

    SuspendFaultRecovery(const SuspendFaultRecovery&) = delete;
    SuspendFaultRecovery& operator=(const SuspendFaultRecovery&) = delete;

private:
    sigjmp_buf* const saved_;
};

/// Tracks in-flight shader/pipeline compilation claims so concurrent threads wait for the active
/// builder instead of duplicating work, without risking leaked claims on faults or exceptions.
class ClaimTracker {
public:
    explicit ClaimTracker(std::atomic<u64>* gpu_wait_ns = nullptr) noexcept
        : gpu_wait_ns_{gpu_wait_ns} {}

    void Acquire(u64 id) {
        SuspendFaultRecovery no_recovery;
        std::unique_lock lock{mutex_};
        if (claims_.contains(id)) {
            // Somebody else is building it: the time spent waiting is a stall of the caller.
            const auto start = std::chrono::steady_clock::now();
            while (!cv_.wait_for(lock, std::chrono::seconds(1),
                                 [&] { return !claims_.contains(id); })) {
                std::printf("Claim wait: %016llx held for over %lld ms (%s thread)\n",
                            static_cast<unsigned long long>(id),
                            static_cast<long long>(
                                std::chrono::duration_cast<std::chrono::milliseconds>(
                                    std::chrono::steady_clock::now() - start)
                                    .count()),
                            BbThreads::IsBackground() ? "worker" : "GPU");
            }
            const auto ns = u64(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                    std::chrono::steady_clock::now() - start)
                                    .count());
            if (!BbThreads::IsBackground() && gpu_wait_ns_) {
                gpu_wait_ns_->fetch_add(ns, std::memory_order_relaxed);
            }
            static const bool log = std::getenv("BB_COMPILE_LOG") != nullptr;
            if (log && ns > 200000) {
                std::printf("Compile: wait%s %016llx 0 %.2f ms\n",
                            BbThreads::IsBackground() ? "-w" : "",
                            static_cast<unsigned long long>(id), double(ns) / 1e6);
            }
        }
        claims_.insert(id);
    }

    void Release(u64 id) noexcept {
        SuspendFaultRecovery no_recovery;
        {
            std::scoped_lock lock{mutex_};
            claims_.erase(id);
        }
        cv_.notify_all();
    }

    [[nodiscard]] bool IsClaimed(u64 id) const {
        SuspendFaultRecovery no_recovery;
        std::scoped_lock lock{mutex_};
        return claims_.contains(id);
    }

private:
    mutable std::mutex mutex_;
    std::condition_variable cv_;
    std::unordered_set<u64> claims_;
    std::atomic<u64>* gpu_wait_ns_{nullptr};
};

/// Movable RAII claim handle that guarantees `ClaimTracker::Release` on scope exit or unwind.
class [[nodiscard]] ScopedClaim {
public:
    ScopedClaim() noexcept = default;
    ScopedClaim(ClaimTracker& tracker, u64 id) : tracker_{&tracker}, id_{id} {
        tracker_->Acquire(id_);
        held_ = true;
    }

    ScopedClaim(ScopedClaim&& other) noexcept
        : tracker_{std::exchange(other.tracker_, nullptr)},
          id_{other.id_},
          held_{std::exchange(other.held_, false)} {}

    ScopedClaim& operator=(ScopedClaim&& other) noexcept {
        if (this != &other) {
            Release();
            tracker_ = std::exchange(other.tracker_, nullptr);
            id_ = other.id_;
            held_ = std::exchange(other.held_, false);
        }
        return *this;
    }

    ScopedClaim(const ScopedClaim&) = delete;
    ScopedClaim& operator=(const ScopedClaim&) = delete;

    ~ScopedClaim() {
        Release();
    }

    void Release() noexcept {
        if (held_ && tracker_) {
            held_ = false;
            ClaimTracker* tracker = std::exchange(tracker_, nullptr);
            tracker->Release(id_);
        }
    }

private:
    ClaimTracker* tracker_{nullptr};
    u64 id_{0};
    bool held_{false};
};

struct Program {
    struct Module {
        vk::ShaderModule module;
        Shader::StageSpecialization spec;
    };
    static constexpr size_t MaxPermutations = 8;
    using ModuleList = boost::container::small_vector<Module, MaxPermutations>;

    Shader::Info info;
    ModuleList modules{};
    std::atomic<size_t> last_used{0}; ///< bbport: permutation of the previous lookup, compared first
    /// bbport: `info` as translated, for draw-preparation workers (they must not read `info`,
    /// whose user data the GPU thread rewrites every draw). Guarded by programs_mutex.
    std::unique_ptr<Shader::Info> info_template;

    Program() = default;
    Program(Shader::HwStage stage, Shader::SwStage l_stage, Shader::ShaderParams params)
        : info{stage, l_stage, params} {}

    void AddPermut(vk::ShaderModule module, Shader::StageSpecialization&& spec) {
        modules.emplace_back(module, std::move(spec));
    }

    void InsertPermut(vk::ShaderModule module, Shader::StageSpecialization&& spec,
                      size_t perm_idx) {
        modules.resize(std::max(modules.size(), perm_idx + 1)); // <-- beware of realloc
        modules[perm_idx] = {module, std::move(spec)};
    }
};

struct DrawIndirectParams {
    u16 vertex_sgpr_offset;
    u32 instance_sgpr_offset;
};

} // namespace Vulkan

namespace AmdGpu {
union Regs;
struct ComputeProgram;
}

namespace Vulkan {

/// bbport: state of one graphics/compute pipeline selection. The GPU thread owns one
/// (PipelineCache::sel); draw-preparation workers use their own with their register copies.
struct PipelineSelection {
    const AmdGpu::Regs* regs{};
    std::array<Shader::RuntimeInfo, MaxShaderStages> runtime_infos{};
    std::array<const Shader::Info*, MaxShaderStages> infos{};
    std::array<vk::ShaderModule, MaxShaderStages> modules{};
    std::optional<Shader::Gcn::FetchShaderData> fetch_shader{};
    GraphicsPipelineKey graphics_key{};
    bool motion = false;
    DrawIndirectParams draw_indirect_params{};
    /// Compute program state of a worker's dispatch (the GPU thread reads its queue's own).
    const AmdGpu::ComputeProgram* cs{};
    struct PrepWorker* worker{}; ///< set: read-only selection for a draw-preparation worker
    bool indirect_dispatch{}; ///< bbport: compute: workgroup count in GPU memory (WorkgroupSplit)
};

/// bbport: a draw-preparation worker's own program state (see vk_draw_prep.h).
struct PrepWorker {
    struct Stage {
        const Program* program;
        u64 hash;
        Shader::HwStage hw_stage;
        VAddr pgm_base;
        const std::vector<u32>* flat;
    };
    // Node-based: stages keep pointers to these Infos while later stages are inserted.
    std::unordered_map<const Program*, Shader::Info> infos;
    boost::container::static_vector<Stage, MaxShaderStages> stages;
    bool failed = false;
    bool compile = false; ///< may translate missing programs and build pipelines
    std::unique_ptr<Shader::Pools> pools; ///< the worker's own translation pools
};

struct PreparedDraw;

class PipelineCache {
public:
    explicit PipelineCache(const Instance& instance, Scheduler& scheduler,
                           AmdGpu::Liverpool* liverpool, u32 sparse_page_shift);
    ~PipelineCache();

    /// bbport: starts the preload of the stored pipelines on background threads. Called by the
    /// rasterizer once the object motion buffers exist (the stored motion shaders need their
    /// addresses). Selection and creation wait for the preload to finish (EnsureWarm).
    void StartWarmUp();
    void Sync();
    /// bbport: writes the driver's pipeline cache and flushes the queued blobs; called as the
    /// process ends (the window thread ends it with _Exit).
    void SaveForExit();

    /// bbport: a pipeline or shader was compiled within the last second (draw-preparation
    /// helpers then assist; see vk_draw_prep.cpp).
    [[nodiscard]] static bool CompilingRecently();

    /// bbport: true once the preload is done (or was never started).
    [[nodiscard]] bool IsWarm() const noexcept {
        return warm_done.load(std::memory_order_acquire);
    }

    const GraphicsPipeline* GetGraphicsPipeline(const DrawIndirectParams params = {},
                                                const PreparedDraw* prepared = nullptr);

    /// bbport: worker side of draw preparation: selects the pipeline key for `sel.regs` without
    /// creating anything. False when a program or permutation does not exist yet.
    bool PrepareGraphicsPipeline(PipelineSelection& sel);
    /// bbport: builds the selected graphics pipeline for a worker when it does not exist yet.
    void EnsureWorkerPipeline(PipelineSelection& sel);

    /// bbport: GPU-thread side: the pipeline for a prepared draw after checking that registers
    /// and flattened user data match; null to take the regular path.
    const GraphicsPipeline* TryPreparedPipeline(const PreparedDraw& prepared);

    /// bbport: the prepared draw the last GetGraphicsPipeline used, or null (regular path).
    [[nodiscard]] const PreparedDraw* UsedPrepared() const noexcept {
        return used_prepared;
    }

    /// bbport: `indirect`: the workgroup count is in GPU memory (no WorkgroupSplit).
    const ComputePipeline* GetComputePipeline(bool indirect = false);

    /// bbport: worker side of a dispatch: translates the compute program and builds its pipeline
    /// when they do not exist yet, so the GPU thread finds them (sel.cs is the program state).
    void PrepareComputePipeline(PipelineSelection& sel);

    using Result = std::tuple<const Shader::Info*, vk::ShaderModule,
                              std::optional<Shader::Gcn::FetchShaderData>, u64>;
    Result GetProgram(PipelineSelection& sel, Shader::HwStage stage, Shader::SwStage l_stage,
                      const Shader::ShaderParams& params, Shader::Backend::Bindings& binding);

    std::optional<vk::ShaderModule> ReplaceShader(vk::ShaderModule module,
                                                  std::span<const u32> spv_code);

    static std::string GetShaderName(Shader::HwStage stage, u64 hash,
                                     std::optional<size_t> perm = {});

    auto& GetProfile() const {
        return profile;
    }

    void RequestWarmUpCancel() {
        warm_progress.RequestCancel();
    }

    [[nodiscard]] BbShaderPreload::WarmUpProgress::Snapshot GetWarmUpProgress() const {
        return warm_progress.GetSnapshot();
    }

private:
    bool RefreshGraphicsKey(PipelineSelection& sel);
    bool RefreshGraphicsStages(PipelineSelection& sel);
    bool RefreshComputeKey();

    void WarmUpThread();
    void EnsureWarm() {
        if (!warm_done.load(std::memory_order_acquire)) {
            WaitWarm();
        }
    }
    void WaitWarm();
    /// The driver cache blob was written by this device and driver version.
    bool DriverCacheHeaderMatches(const std::vector<char>& data) const;
    void SaveDriverCache();
    size_t DriverCacheSize();
    void DriverCacheSaver(std::stop_token stop);

    void DumpShader(std::span<const u32> code, u64 hash, Shader::HwStage stage, size_t perm_idx,
                    std::string_view ext);
    std::optional<std::vector<u32>> GetShaderPatch(u64 hash, Shader::HwStage stage, size_t perm_idx,
                                                   std::string_view ext);
    vk::ShaderModule CompileModule(Shader::Info& info, Shader::RuntimeInfo& runtime_info,
                                   const std::span<const u32>& code, size_t perm_idx,
                                   Shader::Backend::Bindings& binding,
                                   Shader::Pools& translate_pools,
                                   std::optional<Shader::StageSpecialization>* out_spec = nullptr,
                                   const Shader::Backend::Bindings* spec_start_binding = nullptr);
    struct NewProgram {
        Program* program;
        vk::ShaderModule module;
        std::optional<Shader::Gcn::FetchShaderData> fetch_shader;
        u64 perm_hash;
    };
    NewProgram CreateProgram(Shader::HwStage hw_stage, Shader::SwStage sw_stage,
                             const Shader::ShaderParams& params, Shader::RuntimeInfo& runtime_info,
                             Shader::Backend::Bindings& binding, Shader::Pools& translate_pools);
    bool WorkerTranslate(PrepWorker& worker, Shader::HwStage hw_stage, Shader::SwStage sw_stage,
                         const Shader::ShaderParams& params, Shader::RuntimeInfo& runtime_info,
                         const Shader::Backend::Bindings& binding,
                         Shader::StageSpecialization* spec);
    Program* FindProgram(u64 hash);
    /// Serializes the creation of one program/permutation or pipeline: who finds the id taken
    /// waits for the creator and then finds the result.
    [[nodiscard]] ScopedClaim Claim(u64 id) {
        return ScopedClaim{claim_tracker, id};
    }
    void AcquireClaim(u64 id);
    void ReleaseClaim(u64 id);
    const GraphicsPipeline* CreateAndRegisterGraphicsPipeline(
        PipelineSelection& target_sel,
        const std::array<const Shader::Info*, MaxShaderStages>* rebind_infos, bool is_worker);
    const ComputePipeline* CreateAndRegisterComputePipeline(const ComputePipelineKey& key,
                                                            const Shader::Info& info,
                                                            vk::ShaderModule module,
                                                            const Shader::Info* rebind_info,
                                                            bool is_worker);
    const Shader::RuntimeInfo& BuildRuntimeInfo(PipelineSelection& sel, Shader::HwStage stage,
                                                Shader::SwStage l_stage);

    [[nodiscard]] bool IsPipelineCacheDirty() const {
        return num_new_pipelines > 0;
    }

private:
    const Instance& instance;
    Scheduler& scheduler;
    AmdGpu::Liverpool* liverpool;
    DescriptorHeap desc_heap;
    vk::UniquePipelineCache pipeline_cache;
    Shader::Profile profile{};
    Shader::Pools pools;
    tsl::robin_map<size_t, std::unique_ptr<Program>> program_cache;
    /// bbport: exclusive for program/permutation insertions, shared for worker lookups.
    Common::SharedFirstMutex programs_mutex;
    u64 prepared_hits = 0, prepared_misses = 0;
    const PreparedDraw* used_prepared = nullptr;
    /// bbport: guards graphics_pipelines (draw-preparation workers insert into it).
    Common::SharedFirstMutex pipelines_mutex;
    static constexpr u64 PipelineClaimTag = 0x9E3779B97F4A7C15ull;
    ClaimTracker claim_tracker;
    bool worker_compile = true; ///< BB_PREP_COMPILE=0 keeps all compiles on the GPU thread
    tsl::robin_map<ComputePipelineKey, std::unique_ptr<ComputePipeline>> compute_pipelines;
    tsl::robin_map<GraphicsPipelineKey, std::unique_ptr<GraphicsPipeline>> graphics_pipelines;
    /// bbport: keys the driver refused (guarded by pipelines_mutex). They are not stored as null
    /// entries, so a draw never gets a null pipeline and the key is not compiled again per draw.
    std::unordered_set<ComputePipelineKey> refused_compute_pipelines;
    std::unordered_set<GraphicsPipelineKey> refused_graphics_pipelines;
    PipelineSelection sel{}; ///< GPU thread selection state
    ComputePipelineKey compute_key{};
    std::atomic<u32> num_new_pipelines{}; // new pipelines added to the cache since the game start

    // bbport: preload on background threads and the driver's pipeline cache on disk.
    std::atomic<bool> warm_done{true};
    BbShaderPreload::WarmUpProgress warm_progress;
    std::thread warm_thread;
    std::filesystem::path driver_cache_path;
    std::mutex driver_cache_mutex;
    std::atomic<u32> driver_cache_dirty{0}; ///< pipelines created since the last save
    size_t driver_cache_loaded_size = 0;
    std::jthread driver_cache_saver;

    // Only if Config::collectShadersForDebug()
    tsl::robin_map<vk::ShaderModule,
                   std::vector<std::variant<GraphicsPipelineKey, ComputePipelineKey>>>
        module_related_pipelines;
};

/// bbport: the process is about to end: saves the driver's pipeline cache, flushes the queued blobs.
void FlushPipelineCacheForExit();

} // namespace Vulkan
