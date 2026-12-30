// SPDX-FileCopyrightText: Copyright 2024-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <atomic>
#include <chrono>
#include <cstring>
#include <pthread.h>
#ifndef _WIN32
#include <sys/resource.h>
#endif
#include <time.h>
#include "bbport_copy.h"
#include "bbport_threads.h"
#include "bbport_toggles.h"
#include <cstdio>
#include <cstdlib>
#include <string_view>
#include <boost/preprocessor/stringize.hpp>

#include "common/assert.h"
#include "common/debug.h"
#include "common/polyfill_thread.h"
#include "common/thread.h"
#ifndef BB_LIVERPOOL_STANDALONE_TEST
#include "core/debug_state.h"
#endif
#include "core/emulator_settings.h"
#include "core/libraries/kernel/process.h"
#include "core/libraries/videoout/driver.h"
#include "core/memory.h"
#ifndef BB_LIVERPOOL_STANDALONE_TEST
#include "core/platform.h"
#endif
#include "video_core/amdgpu/liverpool.h"
#include "bbport_write_log.h"
#include "video_core/amdgpu/pm4_cmds.h"
#include "video_core/landing_gate.h"
#include "video_core/renderdoc.h"
#ifndef BB_LIVERPOOL_STANDALONE_TEST
#include "video_core/renderer_vulkan/vk_rasterizer.h"
#endif

namespace AmdGpu {

// bbport diagnosis: BB_SUBMIT_DELAY_US=<us> starts each submission no earlier than that long
// after the guest submitted it, as a GPU still busy with earlier work would. Tests whether the
// guest finishes data a command buffer reads only after submitting it.
static std::chrono::microseconds SubmitDelay() {
    static const std::chrono::microseconds delay{
        static_cast<std::int64_t>(BbThreads::ParseEnvU64Bounded(
            std::getenv("BB_SUBMIT_DELAY_US"), 0, 60'000'000ull, 0))};
    return delay;
}

// Linux fork: a fence the draw recording thread has passed counts as written until its label
// actually is (after the GPU work and its copies to guest memory: SignalAfterHostCopies), and so
// do compute queue fences handed to that thread, so a graphics WaitRegMem on them goes on in
// stream order instead of waiting for the GPU (Uncharted 2: 25-45 ms of each frame on the Steam
// Deck, about 15% more FPS in busy scenes). BB_FENCE_SHORTCUT=0 waits as before.
static bool FenceShortcut() {
    static const bool enabled = [] {
        const char* env = std::getenv("BB_FENCE_SHORTCUT");
        return !env || env[0] != '0';
    }();
    return enabled;
}

static const char* dcb_task_name{"DCB_TASK"};
static const char* ccb_task_name{"CCB_TASK"};

#define MAX_NAMES 56
static_assert(Liverpool::NumComputeRings <= MAX_NAMES);

#define NAME_NUM(z, n, name) BOOST_PP_STRINGIZE(name) BOOST_PP_STRINGIZE(n),
#define NAME_ARRAY(name, num) {BOOST_PP_REPEAT(num, NAME_NUM, name)}

static const char* acb_task_name[] = NAME_ARRAY(ACB_TASK, MAX_NAMES);

#define YIELD(name)                                                                                \
    FIBER_EXIT;                                                                                    \
    co_yield {};                                                                                   \
    FIBER_ENTER(name);

#define YIELD_CE() YIELD(ccb_task_name)
#define YIELD_GFX() YIELD(dcb_task_name)
#define YIELD_ASC(id) YIELD(acb_task_name[id])

#define RESUME(task, name)                                                                         \
    FIBER_EXIT;                                                                                    \
    task.handle.resume();                                                                          \
    FIBER_ENTER(name);

#define RESUME_CE(task) RESUME(task, ccb_task_name)
#define RESUME_GFX(task) RESUME(task, dcb_task_name)
#define RESUME_ASC(task, id) RESUME(task, acb_task_name[id])

std::array<u8, 48_KB> Liverpool::ConstantEngine::constants_heap;

// bbport: WAIT_ON_DE_COUNTER_DIFF compares as shadPS4 #5406 (by @mavethee) does; our first
// back-port had the counters the wrong way round (#67).
// WAIT_ON_DE_COUNTER_DIFF: the CE waits while it is `diff` or more increments ahead of the DE.
// The CE normally runs ahead (see ConstantEngine::Diff); the first test keeps u32 from wrapping.
static constexpr bool CeMustWaitOnDe(u32 ce_count, u32 de_count, u32 diff) {
    return ce_count >= de_count && (ce_count - de_count) >= diff;
}
static_assert(CeMustWaitOnDe(5, 2, 3));  // CE 3 ahead, diff 3: wait
static_assert(!CeMustWaitOnDe(4, 2, 3)); // CE 2 ahead, diff 3: go
static_assert(!CeMustWaitOnDe(2, 5, 1)); // DE ahead: go, no wrap

static std::span<const u32> NextPacket(std::span<const u32> span, size_t offset) {
    if (offset > span.size()) {
        LOG_ERROR(
            Lib_GnmDriver,
            ": packet length exceeds remaining submission size. Packet dword count={}, remaining "
            "submission dwords={}",
            offset, span.size());
        // Return empty subspan so check for next packet bails out
        return {};
    }

    return span.subspan(offset);
}

Liverpool::Liverpool() : guest_markers_enabled{EmulatorSettings.IsVkGuestMarkersEnabled()} {
    num_counter_pairs = Libraries::Kernel::sceKernelIsNeoMode() ? 16 : 8;
    process_thread = std::jthread{std::bind_front(&Liverpool::Process, this)};
}

Liverpool::~Liverpool() {
    process_thread.request_stop();
    process_thread.join();
}

void Liverpool::ProcessCommands() {
    // bbport: commands touch the caches and record into the draw scheduler, so the draw
    // recording thread has to be idle first. A command queued after the check used to run
    // without the drain (both threads recorded into one command buffer: a crash in the driver).
    if (!num_commands) {
        return;
    }
    if (rasterizer) {
        rasterizer->DrainDrawPipe(Vulkan::DrawPipe::ReasonCommands);
    }
    // Process incoming commands with high priority
    while (num_commands) {
        Common::UniqueFunction<void> callback{};
        {
            std::scoped_lock lk{submit_mutex};
            callback = std::move(command_queue.front());
            command_queue.pop();
            --num_commands;
        }
        callback();
    }
}

void Liverpool::Process(std::stop_token stoken) {
    Common::SetCurrentThreadName("shadPS4:GpuCommandProcessor");
    on_processor_thread = true;
#ifndef _WIN32
    if (clockid_t clock; pthread_getcpuclockid(pthread_self(), &clock) == 0) {
        BbStats::gpu_thread_clock.store(static_cast<int>(clock));
    }
#endif
    gpu_id = std::this_thread::get_id();
#if defined(__linux__) || defined(_WIN32)
    gpu_tid = gettid();
#endif

    while (!stoken.stop_requested()) {
        {
            const auto idle_start = std::chrono::steady_clock::now();
            std::unique_lock lk{submit_mutex};
            Common::CondvarWait(submit_cv, lk, stoken,
                                [this] { return num_commands || num_submits || submit_done; });
            BbStats::gpu_idle_ns.fetch_add(
                std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now() - idle_start).count(),
                std::memory_order_relaxed);
        }
        if (stoken.stop_requested()) {
            break;
        }

        VideoCore::StartCapture();

        curr_qid = -1;
        // Queue visits since a task last finished: once past every queue, all are waiting.
        u32 waiting_visits = 0;
        std::chrono::steady_clock::time_point spin_start{};
        static const auto gpu_spin_time =
            std::chrono::microseconds(BbThreads::EnvSpinMicros("BB_GPU_SPIN_US", 50, 20));
        BbThreads::WaitBackoff wait_backoff{0, 0, 4, std::chrono::microseconds{50}};
        const auto end_spin = [&] {
            if (waiting_visits > num_mapped_queues) {
                BbStats::queue_spin_ns.fetch_add(
                    std::chrono::duration_cast<std::chrono::nanoseconds>(
                        std::chrono::steady_clock::now() - spin_start).count(),
                    std::memory_order_relaxed);
            }
            waiting_visits = 0;
            wait_backoff.Reset();
        };

        while (num_submits || num_commands) {
            if (num_commands) {
                end_spin();
            }
            ProcessCommands();

            curr_qid = (curr_qid + 1) % num_mapped_queues;
            if (++waiting_visits == num_mapped_queues + 1) {
                spin_start = std::chrono::steady_clock::now();
            } else if (waiting_visits > num_mapped_queues &&
                       (waiting_visits - 1) % num_mapped_queues == 0 &&
                       std::chrono::steady_clock::now() - spin_start >= gpu_spin_time) {
                // All queues have been polled past the spin budget without progress; yield briefly
                // then sleep so an idle/fence-waiting GPU thread does not burn CPU package power.
                wait_backoff.WaitOnce();
            }

            auto& queue = mapped_queues[curr_qid];

            Task::Handle task{};
            std::chrono::steady_clock::time_point not_before{};
            {
                std::scoped_lock lock{queue.m_access};
                if (queue.submits.empty()) {
                    continue;
                }
                task = queue.submits.front();
                if (!queue.front_started && !queue.submit_times.empty()) {
                    not_before = queue.submit_times.front() + SubmitDelay();
                }
                queue.front_started = true;
            }
            if (not_before > std::chrono::steady_clock::now()) {
                std::this_thread::sleep_until(not_before);
            }
            task.resume();

            if (task.done()) {
                end_spin();
                task.destroy();

                std::scoped_lock lock{queue.m_access};
                queue.submits.pop();
                if (!queue.submit_times.empty()) {
                    queue.submit_times.pop();
                }
                queue.front_started = false;

                --num_submits;
                std::scoped_lock lock2{submit_mutex};
                submit_cv.notify_all();
            }
        }

        if (submit_done.exchange(false, std::memory_order_acq_rel)) {
            VideoCore::EndCapture();
            if (rasterizer) {
                rasterizer->OnSubmit();
                rasterizer->Flush();
            }
        }

        // bbport: the guest takes GPU idle (sceGnmSubmitDone) as its work being done and frees
        // the objects that hold its fence labels. The labels must be written before: the draw
        // recording thread and the fences it deferred to the Vulkan recording thread
        // (RecorderFences). Else a late fence write lands in freed memory (a corrupted guest
        // heap free list after minutes of play).
        // The same holds when sceGnmSubmitDone finds the GPU idle and does not block at all:
        // decoded (num_submits 0) is not done until then (work_retired).
        if (rasterizer) {
            rasterizer->DrainDrawPipe(Vulkan::DrawPipe::ReasonSubmissionEnd);
            rasterizer->WaitDeferredSignals();
        }
        // bbport: deferred EOP flips hand their frame preparation back to the GPU command thread
        // (SendCommand, #592). Run them now while Stage B is drained, before GpuIdle/work_retired,
        // so the frame is presented promptly without waiting for the next loop iteration.
        ProcessCommands();
        {
            std::scoped_lock lk{submit_mutex};
            if (num_submits == 0) {
                work_retired = true;
            }
        }
        Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
    }
}

namespace {
/// bbport: packets the GPU command thread handles while the draw recording thread may still
/// work on earlier draws (register state, draws it hands over, nested buffers). Every other
/// packet first waits for that thread to run dry (Rasterizer::DrainDrawPipe).
bool PipelinedOpcode(PM4ItOpcode opcode) {
    switch (opcode) {
    case PM4ItOpcode::Nop:
    case PM4ItOpcode::ContextControl:
    case PM4ItOpcode::ClearState:
    case PM4ItOpcode::SetConfigReg:
    case PM4ItOpcode::SetContextReg:
    case PM4ItOpcode::SetShReg:
    case PM4ItOpcode::SetUconfigReg:
    case PM4ItOpcode::IndexType:
    case PM4ItOpcode::NumInstances:
    case PM4ItOpcode::IndexBase:
    case PM4ItOpcode::IndexBufferSize:
    case PM4ItOpcode::SetBase:
    case PM4ItOpcode::DrawIndex2:
    case PM4ItOpcode::DrawIndexOffset2:
    case PM4ItOpcode::DrawIndexAuto:
    case PM4ItOpcode::IndirectBuffer:
    case PM4ItOpcode::AcquireMem:
    case PM4ItOpcode::PfpSyncMe:
    case PM4ItOpcode::IncrementDeCounter:
    case PM4ItOpcode::WaitOnCeCounter:
    case PM4ItOpcode::EventWrite:     // occlusion results only, no rasterizer state
    case PM4ItOpcode::EventWriteEop:  // runs in order on the recording thread (RunInOrder)
    case PM4ItOpcode::EventWriteEos:
    case PM4ItOpcode::WaitRegMem:     // waits for the recording thread only while unmet
    case PM4ItOpcode::DispatchDirect: // handed over like draws (PipelinedDispatch)
    case PM4ItOpcode::DrawIndirect:   // likewise (PipelinedIndirectDraws; else drains itself)
    case PM4ItOpcode::DrawIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirect:
    case PM4ItOpcode::DrawIndexIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirectCountMulti:
    case PM4ItOpcode::DispatchIndirect:
    case PM4ItOpcode::WriteData:     // run in order on the recording thread (RunInOrder)
    case PM4ItOpcode::DmaData:
        return true;
    default:
        return false;
    }
}
} // namespace

namespace {
void StoreFenceRelease(void* address, u64 data, u32 num_bytes) {
    const auto addr = reinterpret_cast<uintptr_t>(address);
    if (num_bytes == sizeof(u32) && (addr % alignof(u32)) == 0) {
        std::atomic_ref<u32>{*reinterpret_cast<u32*>(address)}.store(
            static_cast<u32>(data), std::memory_order_release);
    } else if (num_bytes == sizeof(u64) && (addr % alignof(u64)) == 0) {
        std::atomic_ref<u64>{*reinterpret_cast<u64*>(address)}.store(
            data, std::memory_order_release);
    } else {
        std::memcpy(address, &data, num_bytes);
        std::atomic_thread_fence(std::memory_order_release);
    }
}

void WriteFenceBacking(void* address, u64 data, u32 num_bytes, BbStats::FenceKind kind) {
    BbWriteLog::Note(reinterpret_cast<u64>(address), &data, num_bytes, BbWriteLog::Fence);
    BbStats::NoteFenceWrite(reinterpret_cast<u64>(address), kind);
    if (!Core::Memory::Instance()->TryWriteBacking(address, &data, num_bytes)) {
        StoreFenceRelease(address, data, num_bytes);
    }
}

void SignalEop(const PM4CmdEventWriteEop& eop) {
    eop.SignalFence(
        [](void* address, u64 data, u32 num_bytes) {
            WriteFenceBacking(address, data, num_bytes, BbStats::FenceEop);
        },
        [] { Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxEop); });
}

// bbport: end-of-pipe/-shader events run in order with the draws (Rasterizer::RunInOrder: on
// the draw recording thread when the draw pipeline is in use).
void RunEventWriteEop(Vulkan::Rasterizer& rasterizer, const u8* data) {
    const auto eop = *reinterpret_cast<const PM4CmdEventWriteEop*>(data);
    // Raycaster copies deferred before this packet land before its label shows (landing_gate.h).
    u64 landing_seq = VideoCore::LandingGate::Pending();
    rasterizer.ProcessDownloadImages(true);
    rasterizer.GetBufferCache().CheckStableBindings();
    rasterizer.CheckConstants();
    // bbport diagnosis: BB_READBACK_RANGE=<hex address>:<hex size>: GPU data there is copied back
    // to guest memory before each end-of-pipe fence.
    static const std::pair<u64, u64> readback = [] {
        std::pair<u64, u64> range{};
        if (const char* env = std::getenv("BB_READBACK_RANGE")) {
            char* end;
            range.first = std::strtoull(env, &end, 16);
            if (*end == ':') {
                range.second = std::strtoull(end + 1, nullptr, 16);
            }
        }
        return range;
    }();
    if (readback.second) {
        rasterizer.GetBufferCache().ReadMemory(readback.first, readback.second, false, true);
    }
    // bbport: small buffers compute shaders wrote since the last event (see
    // Rasterizer::NoteSmallWrittenBuffers): the game reads them from guest memory.
    rasterizer.ReadBackSmallWrittenBuffers();
    landing_seq = VideoCore::LandingGate::Pending(); // the ones just deferred included
    // Guest memory copies on the copy threads precede the fence the guest sees.
    // BB_ASYNC_FENCES=1 writes it once they are done instead of waiting for them; measured
    // slower (79 vs 83 FPS): the guest waits on these fences, and later fences stall it more
    // than the wait costs.
    static const bool async_fences = [] {
        const char* env = std::getenv("BB_ASYNC_FENCES");
        return env && env[0] == '1';
    }();
    if (async_fences && !BbToggle::Disabled(BbToggle::AsyncFences)) {
        VideoCore::LandingGate::Wait(landing_seq);
        BbCopy::AfterCopies([eop] { SignalEop(eop); });
    } else if (Vulkan::DrawPipe::OnStageB() && !BbToggle::Disabled(BbToggle::RecorderFences)) {
        // The draw recording thread does not wait: the Vulkan recording thread signals the
        // fence after the copies queued before it.
        rasterizer.SignalAfterHostCopies([eop] { SignalEop(eop); }, landing_seq);
    } else {
        // Labels are written in order: not before the ones deferred to the recording thread.
        rasterizer.WaitHostCopies();
        rasterizer.WaitDeferredSignals();
        VideoCore::LandingGate::Wait(landing_seq);
        SignalEop(eop);
    }
}

template <typename MemCopyOverride>
void DispatchDmaData(Vulkan::Rasterizer& rasterizer, const PM4DmaData& dma_data,
                     MemCopyOverride&& try_intercept_mem_copy) {
    ASSERT(dma_data.command.das == 0);
    const bool src_mem = dma_data.src_sel == DmaDataSrc::Memory ||
                         dma_data.src_sel == DmaDataSrc::MemoryUsingL2;
    const bool dst_mem = dma_data.dst_sel == DmaDataDst::Memory ||
                         dma_data.dst_sel == DmaDataDst::MemoryUsingL2;
    if (dma_data.src_sel == DmaDataSrc::Data && dma_data.dst_sel == DmaDataDst::Gds) {
        rasterizer.FillBuffer(dma_data.dst_addr_lo, dma_data.NumBytes(), dma_data.data, true);
    } else if (src_mem && dma_data.dst_sel == DmaDataDst::Gds) {
        rasterizer.CopyBuffer(dma_data.dst_addr_lo, dma_data.SrcAddress<VAddr>(),
                              dma_data.NumBytes(), true, false);
    } else if (dma_data.src_sel == DmaDataSrc::Data && dst_mem) {
        rasterizer.FillBuffer(dma_data.DstAddress<VAddr>(), dma_data.NumBytes(), dma_data.data,
                              false);
    } else if (dma_data.src_sel == DmaDataSrc::Gds && dst_mem) {
        rasterizer.CopyBuffer(dma_data.DstAddress<VAddr>(), dma_data.src_addr_lo,
                              dma_data.NumBytes(), false, true);
    } else if (src_mem && dst_mem) {
        const u32 num_bytes = dma_data.NumBytes();
        const VAddr src_addr = dma_data.SrcAddress<VAddr>();
        const VAddr dst_addr = dma_data.DstAddress<VAddr>();
        if (!try_intercept_mem_copy(dst_addr, src_addr, num_bytes)) {
            rasterizer.CopyBuffer(dst_addr, src_addr, num_bytes, false, false);
        }
    } else {
        UNREACHABLE_MSG("DmaData src_sel = {}, dst_sel = {}", u32(dma_data.src_sel),
                        u32(dma_data.dst_sel));
    }
}

void DispatchDmaData(Vulkan::Rasterizer& rasterizer, const PM4DmaData& dma_data) {
    DispatchDmaData(rasterizer, dma_data, [](VAddr, VAddr, u32) { return false; });
}

void RunDmaData(Vulkan::Rasterizer& rasterizer, const u8* data) {
    DispatchDmaData(rasterizer, *reinterpret_cast<const PM4DmaData*>(data));
}

void SignalFlip(Vulkan::Rasterizer& rasterizer, const u8*) {
    // Raycaster copies deferred before the flip land before the guest hears of it (the labels
    // before it wait for them as well, landing_gate.h).
    const u64 landing_seq = VideoCore::LandingGate::Pending();
    // bbport: #592 moved deferred EOP flip frame preparation back onto the GPU command thread
    // (PrepareEopFlipInline -> Liverpool::SendCommand), so deferring GfxFlip on Stage B is safe
    // even when no raycaster landing is pending. Without this, Stage B stalls in
    // WaitDeferredSignals() for 16-25% of frame time waiting for the Vulkan recording thread to
    // finish recording the frame's command buffer (and Stage A waits behind it in OnSubmit).
    // BB_DEFER_FLIP=0: restore gate-only deferral (A/B).
    static const bool defer_all_flips = [] {
        const char* env = std::getenv("BB_DEFER_FLIP");
        return !(env && env[0] == '0');
    }();
    const bool gate_active = VideoCore::LandingGate::Active();
    if (ShouldDeferFlipSignal(gate_active || defer_all_flips, Vulkan::DrawPipe::OnStageB(),
                              !BbToggle::Disabled(BbToggle::RecorderFences))) {
        // Behind the deferred fences, which the interrupt must not overtake, without waiting.
        rasterizer.OnGuestFlip();
        rasterizer.GetBufferCache().CheckStableBindings();
        rasterizer.CheckConstants();
        // On the landing thread, never inline on the recording or a copy thread: an EOP flip's
        // interrupt handler prepares the frame and waits for the recording thread
        // (Scheduler::SyncRecording), which would wait for itself (Uncharted 1, cutscenes).
        // The landing thread only raises the interrupt: the handler hands the frame back to the
        // GPU command thread (VideoOutDriver::SubmitFlip, PrepareEopFlipInline), which must not
        // be recording into the draw scheduler while it is ended and submitted (#592).
        rasterizer.SignalAfterHostCopies(
            [] { Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxFlip); }, landing_seq,
            true);
        return;
    }
    rasterizer.WaitDeferredSignals();
    VideoCore::LandingGate::Wait(landing_seq);
    rasterizer.OnGuestFlip();
    rasterizer.GetBufferCache().CheckStableBindings();
    rasterizer.CheckConstants();
    Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxFlip);
}

void ExecuteWriteDataSync(Vulkan::Rasterizer* rasterizer, const PM4CmdWriteData& write_data,
                          u32 num_bytes, bool check_bindings, bool note_fence_stat,
                          bool use_asc_marks = false, u64 asc_host_copy_mark = 0,
                          u64 asc_landing_mark = 0) {
    if (rasterizer) {
        // Copies deferred to the recording thread, and fences deferred to it (RecorderFences),
        // precede writes the guest sees.
        if (use_asc_marks) {
            rasterizer->WaitHostCopiesUpTo(asc_host_copy_mark);
            rasterizer->WaitDeferredSignals();
            VideoCore::LandingGate::Wait(asc_landing_mark);
        } else {
            rasterizer->WaitHostCopies();
            rasterizer->WaitDeferredSignals();
            VideoCore::LandingGate::Wait(VideoCore::LandingGate::Pending());
        }
        if (check_bindings) {
            rasterizer->GetBufferCache().CheckStableBindings();
            rasterizer->CheckConstants();
        }
    }
    if (note_fence_stat) {
        BbStats::NoteFenceWrite(write_data.Address<u64>(), BbStats::FenceWriteData);
    }
    BbWriteLog::Note(write_data.Address<u64>(), write_data.data, num_bytes, BbWriteLog::WriteData);
    std::memcpy(write_data.Address<void*>(), write_data.data, num_bytes);
}

void RunWriteData(Vulkan::Rasterizer& rasterizer, const u8* data) {
    const auto* header = reinterpret_cast<const PM4Header*>(data);
    const auto* write_data = reinterpret_cast<const PM4CmdWriteData*>(data);
    if (header->type3.count.Value() < 2) {
        return;
    }
    const u32 num_bytes = (header->type3.count.Value() - 2) * sizeof(u32);
#ifndef BB_LIVERPOOL_STANDALONE_TEST
    // bbport: chain small graphics-ring label/fence writes behind deferred host copies and
    // landings on stage B (like RunAscWriteData / RunEventWriteEos) instead of stalling stage B
    // on WaitHostCopies() (~8-17% of wall time across U1/U2/U3). Host-heap VO buffer labels
    // (>= 40-bit GPU address limit) skip IsRegionGpuModified so top_tier is never indexed OOB.
    // BB_WRITEDATA_CHAIN=0: off (A/B).
    static const bool chain_write_data = [] {
        const char* env = std::getenv("BB_WRITEDATA_CHAIN");
        return !(env && env[0] == '0');
    }();
    const VAddr dst_addr = write_data->Address<VAddr>();
    if (chain_write_data && num_bytes <= 8 && Vulkan::DrawPipe::OnStageB() &&
        !BbToggle::Disabled(BbToggle::RecorderFences) &&
        (!Core::Memory::Instance()->IsValidGpuMapping(dst_addr, num_bytes) ||
         !rasterizer.GetBufferCache().IsRegionGpuModified(dst_addr, num_bytes))) {
        auto* address = write_data->Address<u8*>();
        const u64 landing_seq = VideoCore::LandingGate::Pending();
        rasterizer.GetBufferCache().CheckStableBindings();
        rasterizer.CheckConstants();
        u64 value = 0;
        std::memcpy(&value, write_data->data, num_bytes);
        rasterizer.SignalAfterHostCopies(
            [address, dst_addr, value, num_bytes] {
                BbStats::NoteFenceWrite(dst_addr, BbStats::FenceWriteData);
                BbWriteLog::Note(dst_addr, &value, num_bytes, BbWriteLog::WriteData);
                if (!Core::Memory::Instance()->TryWriteBacking(address, &value, num_bytes)) {
                    StoreFenceRelease(address, value, num_bytes);
                }
            },
            landing_seq);
        return;
    }
#endif
    ExecuteWriteDataSync(&rasterizer, *write_data, num_bytes, /*check_bindings=*/true,
                         /*note_fence_stat=*/true);
}

// bbport (AscLazyDrain, issue #764): a compute ring's WriteData, in order with the work handed
// to the draw recording thread instead of draining it first (~500 a frame in U1 "Sanctuary?").
// There it joins the deferred fences without waiting: written once the copies before it are done
// and the raycaster copies registered before it have landed.
void RunAscWriteData(Vulkan::Rasterizer& rasterizer, const u8* data) {
    const auto* header = reinterpret_cast<const PM4Header*>(data);
    const auto* write_data = reinterpret_cast<const PM4CmdWriteData*>(data);
    if (header->type3.count.Value() < 2) {
        return;
    }
    const u32 num_bytes = (header->type3.count.Value() - 2) * sizeof(u32);
    if (Vulkan::DrawPipe::OnStageB() && !BbToggle::Disabled(BbToggle::RecorderFences)) {
        auto* address = write_data->Address<u8*>();
        const u64 landing_seq = VideoCore::LandingGate::Pending();
        rasterizer.GetBufferCache().CheckStableBindings();
        rasterizer.CheckConstants();
        const auto* bytes = reinterpret_cast<const u8*>(write_data->data);
        rasterizer.SignalAfterHostCopies(
            [address, value = std::vector<u8>(bytes, bytes + num_bytes)] {
                BbWriteLog::Note(reinterpret_cast<u64>(address), value.data(),
                                 static_cast<u32>(value.size()), BbWriteLog::WriteData);
                if (!Core::Memory::Instance()->TryWriteBacking(address, value.data(),
                                                               value.size())) {
                    std::memcpy(address, value.data(), value.size());
                }
            },
            landing_seq);
        return;
    }
    ExecuteWriteDataSync(&rasterizer, *write_data, num_bytes, /*check_bindings=*/true,
                         /*note_fence_stat=*/false);
}

// bbport (AscLazyDrain): a compute ring's ReleaseMem (~33000 a second in U1 "Sanctuary?", each
// draining the draw pipe before), likewise in order on the draw recording thread. The fence and
// its interrupt follow the copies before it there; GDS stores copy on the GPU at once, as before.
struct AscReleaseMem {
    PM4CmdReleaseMem packet;
    u32 pipe_id;
};

void RunAscReleaseMem(Vulkan::Rasterizer& rasterizer, const u8* data) {
    const auto release = *reinterpret_cast<const AscReleaseMem*>(data);
    rasterizer.ProcessDownloadImages();
    rasterizer.GetBufferCache().CheckStableBindings();
    rasterizer.CheckConstants();
    const auto irq = [pipe_id = release.pipe_id] {
        Platform::IrqC::Instance()->Signal(static_cast<Platform::InterruptId>(pipe_id));
    };
    if (release.packet.data_sel.Value() != DataSelect::GdsMemStore &&
        Vulkan::DrawPipe::OnStageB() && !BbToggle::Disabled(BbToggle::RecorderFences)) {
        // As SignalFence, but written like the deferred graphics fences (this may run on the
        // landing or a copy thread: no raw store into write-tracked guest memory).
        rasterizer.SignalAfterHostCopies(
            [packet = release.packet, irq] {
                u64 value = 0;
                u32 num_bytes = 8;
                switch (packet.data_sel.Value()) {
                case DataSelect::None:
                    num_bytes = 0;
                    break;
                case DataSelect::Data32Low:
                    value = packet.DataDWord();
                    num_bytes = 4;
                    break;
                case DataSelect::Data64:
                    value = packet.DataQWord();
                    break;
                case DataSelect::GpuClock64:
                    value = GetGpuClock64();
                    break;
                case DataSelect::PerfCounter:
                    value = GetGpuPerfCounter();
                    break;
                default:
                    UNREACHABLE();
                }
                if (num_bytes > 0) {
                    WriteFenceBacking(packet.Address<void*>(), value, num_bytes,
                                      BbStats::FenceCompute);
                }
                switch (packet.int_sel.Value()) {
                case InterruptSelect::None:
                case InterruptSelect::DataAfterWriteConfirm:
                    break;
                case InterruptSelect::IrqOnly:
                    ASSERT(packet.data_sel == DataSelect::None);
                    [[fallthrough]];
                case InterruptSelect::IrqWhenWriteConfirm:
                    irq();
                    break;
                default:
                    UNREACHABLE();
                }
            },
            VideoCore::LandingGate::Pending());
        return;
    }
    rasterizer.WaitHostCopies();
    rasterizer.WaitDeferredSignals();
    VideoCore::LandingGate::Wait(VideoCore::LandingGate::Pending());
    release.packet.SignalFence(irq, [&rasterizer](VAddr dst, u16 gds_index, u16 num_dwords) {
        rasterizer.CopyBuffer(dst, gds_index, num_dwords * sizeof(u32), false, true);
    });
}

void RunEventWriteEos(Vulkan::Rasterizer& rasterizer, const u8* data) {
    const auto event_eos = *reinterpret_cast<const PM4CmdEventWriteEos*>(data);
    // Raycaster copies deferred before this packet land before its label shows (landing_gate.h).
    const u64 landing_seq = VideoCore::LandingGate::Pending();
    // Copies deferred to the recording thread precede writes the guest sees.
    // bbport: the label goes behind them like the end-of-pipe fence's (RunEventWriteEop), not
    // only while raycaster copies are pending. Waiting here for the Vulkan recording thread to
    // signal the fences before it was ~16% of the draw recording thread in U2's Borneo jungle
    // (compute shader done events after the skinning dispatches). BB_EOS_CHAIN=0 or toggle2
    // ChainedEosLabels: wait here unless the landing gate is active, as before.
    static const bool chain_always = [] {
        const char* env = std::getenv("BB_EOS_CHAIN");
        return !(env && env[0] == '0');
    }();
    const bool chained = ((chain_always && !BbToggle::Disabled2(BbToggle::ChainedEosLabels)) ||
                          VideoCore::LandingGate::Active()) &&
                         event_eos.command != PM4CmdEventWriteEos::Command::GdsStore &&
                         Vulkan::DrawPipe::OnStageB() &&
                         !BbToggle::Disabled(BbToggle::RecorderFences);
    if (!chained) {
        rasterizer.WaitHostCopies();
        rasterizer.WaitDeferredSignals();
    }
    rasterizer.ProcessDownloadImages();
    rasterizer.GetBufferCache().CheckStableBindings();
    rasterizer.CheckConstants();
    const auto write = [](void* address, u64 value, u32 num_bytes) {
        WriteFenceBacking(address, value, num_bytes, BbStats::FenceEos);
    };
    if (chained) {
        // The label is written once the copies have landed, in order with the other deferred
        // fences (later guest-visible writes wait for it): this thread does not block.
        rasterizer.SignalAfterHostCopies([event_eos, write] { event_eos.SignalFence(write); },
                                         landing_seq);
        return;
    }
    VideoCore::LandingGate::Wait(landing_seq);
    event_eos.SignalFence(write);
    if (event_eos.command == PM4CmdEventWriteEos::Command::GdsStore) {
        ASSERT(event_eos.size == 1);
        rasterizer.Finish();
        const u32 value = rasterizer.ReadDataFromGds(event_eos.gds_index);
        auto* address = event_eos.Address();
        constexpr u32 num_bytes = sizeof(u32);
        StoreFenceRelease(address, value, num_bytes);
    }
}
} // namespace

void Liverpool::NotePendingFences(const auto& event) {
    const u64 position = rasterizer ? rasterizer->DrawPipeHead() : 0;
    DropWrittenFences();
    constexpr bool is_eop = requires { event.SignalFence([](void*, u64, u32) {}, [] {}); };
    const auto note = [&](void* address, u64 data, u32 num_bytes) {
        BbWriteLog::NoteIntent(reinterpret_cast<u64>(address), &data, num_bytes,
                               is_eop ? BbWriteLog::FenceIntent : BbWriteLog::EosIntent);
        pending_fences.push_back({reinterpret_cast<VAddr>(address), data, num_bytes, position,
                                  BbStats::fence_write_pos.load(std::memory_order_acquire)});
        if (rasterizer) {
            rasterizer->NotePendingGpuWrite(reinterpret_cast<VAddr>(address), num_bytes);
        }
    };
    if constexpr (requires { event.SignalFence(note, [] {}); }) {
        event.SignalFence(note, [] {});
    } else {
        event.SignalFence(note);
    }
}

template void Liverpool::NotePendingFences<PM4CmdEventWriteEop>(const PM4CmdEventWriteEop&);
template void Liverpool::NotePendingFences<PM4CmdEventWriteEos>(const PM4CmdEventWriteEos&);

void Liverpool::NotePendingWrite(const PM4CmdWriteData& write_data, u32 num_bytes) {
    if (num_bytes > sizeof(u64)) {
        return; // labels are small; larger writes are not waited on
    }
    u64 data = 0;
    std::memcpy(&data, write_data.data, num_bytes);
    const u64 position = rasterizer ? rasterizer->DrawPipeHead() : 0;
    pending_fences.push_back({write_data.Address<VAddr>(), data, num_bytes, position,
                              BbStats::fence_write_pos.load(std::memory_order_acquire)});
}

void Liverpool::DropWrittenFences() {
    while (!pending_fences.empty() && rasterizer &&
           rasterizer->DrawPipeReached(pending_fences.front().position) &&
           (!FenceShortcut() || pending_fences.size() > 256 ||
            BbStats::FenceWrittenSince(pending_fences.front().address,
                                       pending_fences.front().writes_before))) {
        pending_fences.pop_front();
    }
}

void Liverpool::NotePendingComputeFence(const PM4CmdReleaseMem& release_mem) {
    u64 data = 0;
    u32 num_bytes = 0;
    if (release_mem.data_sel.Value() == DataSelect::Data32Low) {
        data = release_mem.DataDWord();
        num_bytes = sizeof(u32);
    } else if (release_mem.data_sel.Value() == DataSelect::Data64) {
        data = release_mem.DataQWord();
        num_bytes = sizeof(u64);
    } else {
        return;
    }
    DropWrittenFences();
    const u64 position = rasterizer ? rasterizer->DrawPipeHead() : 0;
    pending_fences.push_back({release_mem.Address<VAddr>(), data, num_bytes, position,
                              BbStats::fence_write_pos.load(std::memory_order_acquire)});
}

bool Liverpool::PendingFenceValue(VAddr address, u32& value) {
    for (auto it = pending_fences.rbegin(); it != pending_fences.rend(); ++it) {
        if (rasterizer && rasterizer->DrawPipeReached(it->position) &&
            (!FenceShortcut() || BbStats::FenceWrittenSince(it->address, it->writes_before))) {
            break; // written already: memory holds it (or a later write)
        }
        if (address >= it->address && address + sizeof(u32) <= it->address + it->num_bytes) {
            u64 data = it->data;
            value = static_cast<u32>(data >> ((address - it->address) * 8));
            return true;
        }
    }
    return false;
}

Liverpool::Task Liverpool::ProcessCeUpdate(std::span<const u32> ccb) {
    FIBER_ENTER(ccb_task_name);

    while (!ccb.empty()) {
        ProcessCommands();

        const auto* header = reinterpret_cast<const PM4Header*>(ccb.data());
        const u32 type = header->type;
        if (type != 3) {
            // No other types of packets were spotted so far
            UNREACHABLE_MSG("Invalid PM4 type {}", type);
        }

        const PM4ItOpcode opcode = header->type3.opcode;
        const auto* it_body = reinterpret_cast<const u32*>(header) + 1;
        switch (opcode) {
        case PM4ItOpcode::Nop: {
            // const auto* nop = reinterpret_cast<const PM4CmdNop*>(header);
            break;
        }
        case PM4ItOpcode::WriteConstRam: {
            const auto* write_const = reinterpret_cast<const PM4WriteConstRam*>(header);
            memcpy(cblock.constants_heap.data() + write_const->Offset(), &write_const->data,
                   write_const->Size());
            break;
        }
        case PM4ItOpcode::DumpConstRam: {
            // bbport: earlier draws on the recording thread may still read constants here.
            if (rasterizer) {
                rasterizer->DrainDrawPipe(Vulkan::DrawPipe::ReasonConstRam);
            }
            const auto* dump_const = reinterpret_cast<const PM4DumpConstRam*>(header);
            memcpy(dump_const->Address<void*>(),
                   cblock.constants_heap.data() + dump_const->Offset(), dump_const->Size());
            break;
        }
        case PM4ItOpcode::IncrementCeCounter: {
            ++cblock.ce_count;
            break;
        }
        case PM4ItOpcode::WaitOnDeCounterDiff: {
            const auto diff = it_body[0];
            while (CeMustWaitOnDe(cblock.ce_count, cblock.de_count, diff)) {
                YIELD_CE();
            }
            break;
        }
        case PM4ItOpcode::IndirectBufferConst: {
            const auto* indirect_buffer = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
            auto task =
                ProcessCeUpdate({indirect_buffer->Address<const u32>(), indirect_buffer->ib_size});
            RESUME_CE(task);

            while (!task.handle.done()) {
                YIELD_CE();
                RESUME_CE(task);
            }
            // The nested task's coroutine frame is ours to free (final_suspend keeps it); without
            // this the host heap grew by one frame per indirect buffer for the whole session.
            task.handle.destroy();
            break;
        }
        default:
            const u32 count = header->type3.NumWords();
            UNREACHABLE_MSG("Unknown PM4 type 3 opcode {:#x} with count {}",
                            static_cast<u32>(opcode), count);
        }
        ccb = NextPacket(ccb, header->type3.NumWords() + 1);
    }

    FIBER_EXIT;
}

// bbport: graphics-register effects of a type-3 packet. The GPU thread and the draw-preparation
// workers both go through this function, and both fold every register-writing packet into a
// running checksum: equal checksums at a draw mean equal register files.
u64 Liverpool::HashRegisterPacket(u64 checksum, const u32* words, u32 count) {
    for (u32 i = 0; i < count; ++i) {
        checksum = (checksum ^ words[i]) * 0x9E3779B97F4A7C15ull;
        checksum ^= checksum >> 29;
    }
    return checksum;
}

void Liverpool::ApplyComputeRegisterPacket(ComputeProgram& cs, const PM4Header* header) {
    if (header->type3.opcode != PM4ItOpcode::SetShReg) {
        return;
    }
    const u32 count = header->type3.NumWords();
    if (count <= 1) {
        return;
    }
    const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
    const u32 num_words = count - 1;
    const u32 reg_offset = set_data->reg_offset;
    constexpr u32 CsRegStart = 0x200;
    constexpr u32 CsRegCount = sizeof(ComputeProgram) / sizeof(u32);
    constexpr u32 CsRegEnd = CsRegStart + CsRegCount;
    if (reg_offset >= CsRegEnd || reg_offset + num_words <= CsRegStart) {
        return;
    }
    const u32 overlap_start = std::max(reg_offset, CsRegStart);
    const u32 overlap_end = std::min(reg_offset + num_words, CsRegEnd);
    const u32 dst_word = overlap_start - CsRegStart;
    const u32 src_word = overlap_start - reg_offset;
    const u32 copy_words = overlap_end - overlap_start;
    std::memcpy(reinterpret_cast<u32*>(&cs) + dst_word,
                reinterpret_cast<const u32*>(header + 2) + src_word,
                copy_words * sizeof(u32));
}

void Liverpool::ApplyGraphicsRegisterPacket(Regs& regs, const PM4Header* header, u64& checksum,
                                             RegDirty* dirty) {
    const u32 count = header->type3.NumWords();
    const auto* payload = reinterpret_cast<const u32*>(header + 2);
    const auto mark = [&](u32 word, u32 words) {
        if (dirty) {
            dirty->Mark(word, words);
        }
    };
    const auto mark_field = [&](const auto& field) {
        if (dirty) {
            dirty->MarkField(regs, field);
        }
    };
    const auto write_regs = [&](u32 base_word, const u32* src, u32 num_words) {
        if (num_words == 0 || base_word >= Regs::NumRegs) {
            return;
        }
        const u32 copy_words = std::min(num_words, Regs::NumRegs - base_word);
        std::memcpy(&regs.reg_array[base_word], src, copy_words * sizeof(u32));
        mark(base_word, copy_words);
    };
    switch (header->type3.opcode) {
    case PM4ItOpcode::ClearState:
        regs.SetDefaults();
        if (dirty) {
            dirty->Clear();
            dirty->reset = true;
        }
        break;
    case PM4ItOpcode::SetConfigReg: {
        if (count <= 1) {
            break;
        }
        const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
        write_regs(Regs::ConfigRegWordOffset + set_data->reg_offset, payload, count - 1);
        break;
    }
    case PM4ItOpcode::SetContextReg: {
        if (count <= 1) {
            break;
        }
        const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
        write_regs(Regs::ContextRegWordOffset + set_data->reg_offset, payload, count - 1);
        break;
    }
    case PM4ItOpcode::SetShReg: {
        if (count <= 1) {
            break;
        }
        const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
        const u32 num_words = count - 1;
        const u32 reg_offset = set_data->reg_offset;
        constexpr u32 CsRegStart = 0x200;
        constexpr u32 CsRegEnd = CsRegStart + sizeof(ComputeProgram) / sizeof(u32);
        // The compute program range goes to the queue's cs_state, not to regs.
        if (reg_offset < CsRegStart) {
            write_regs(Regs::ShRegWordOffset + reg_offset, payload,
                       std::min(num_words, CsRegStart - reg_offset));
        }
        if (reg_offset + num_words > CsRegEnd) {
            const u32 suffix_start = std::max(reg_offset, CsRegEnd);
            const u32 suffix_skip = suffix_start - reg_offset;
            write_regs(Regs::ShRegWordOffset + suffix_start, payload + suffix_skip,
                       num_words - suffix_skip);
        }
        break;
    }
    case PM4ItOpcode::SetUconfigReg: {
        if (count <= 1) {
            break;
        }
        const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
        write_regs(Regs::UconfigRegWordOffset + set_data->reg_offset, payload, count - 1);
        break;
    }
    case PM4ItOpcode::IndexType:
        regs.index_buffer_type.raw = reinterpret_cast<const PM4CmdDrawIndexType*>(header)->raw;
        mark_field(regs.index_buffer_type);
        break;
    case PM4ItOpcode::DrawIndex2: {
        const auto* draw_index = reinterpret_cast<const PM4CmdDrawIndex2*>(header);
        regs.max_index_size = draw_index->max_size;
        regs.index_base_address.base_addr_lo = draw_index->index_base_lo;
        regs.index_base_address.base_addr_hi = draw_index->index_base_hi;
        regs.num_indices = draw_index->index_count;
        mark_field(regs.max_index_size);
        mark_field(regs.index_base_address);
        mark_field(regs.num_indices);
        regs.draw_initiator = draw_index->draw_initiator;
        mark_field(regs.draw_initiator);
        break;
    }
    case PM4ItOpcode::DrawIndexOffset2: {
        const auto* draw_index_off = reinterpret_cast<const PM4CmdDrawIndexOffset2*>(header);
        regs.max_index_size = draw_index_off->max_size;
        regs.num_indices = draw_index_off->index_count;
        regs.draw_initiator = draw_index_off->draw_initiator;
        mark_field(regs.max_index_size);
        mark_field(regs.num_indices);
        mark_field(regs.draw_initiator);
        break;
    }
    case PM4ItOpcode::DrawIndexAuto: {
        const auto* draw_index = reinterpret_cast<const PM4CmdDrawIndexAuto*>(header);
        mark_field(regs.num_indices);
        mark_field(regs.draw_initiator);
        regs.num_indices = draw_index->index_count;
        regs.draw_initiator = draw_index->draw_initiator;
        break;
    }
    case PM4ItOpcode::NumInstances:
        regs.num_instances.num_instances =
            reinterpret_cast<const PM4CmdDrawNumInstances*>(header)->num_instances;
        mark_field(regs.num_instances);
        break;
    case PM4ItOpcode::IndexBase: {
        const auto* index_base = reinterpret_cast<const PM4CmdDrawIndexBase*>(header);
        regs.index_base_address.base_addr_lo = index_base->addr_lo;
        regs.index_base_address.base_addr_hi = index_base->addr_hi;
        mark_field(regs.index_base_address);
        break;
    }
    case PM4ItOpcode::IndexBufferSize:
        regs.num_indices = reinterpret_cast<const PM4CmdDrawIndexBufferSize*>(header)->num_indices;
        mark_field(regs.num_indices);
        break;
    case PM4ItOpcode::EventWrite: {
        const auto* event = reinterpret_cast<const PM4CmdEventWrite*>(header);
        if (event->event_type.Value() != EventType::SoVgtStreamoutFlush) {
            return;
        }
        // TODO: handle proper synchronization, for now signal that update is done immediately
        regs.cp_strmout_cntl.offset_update_done = 1;
        mark_field(regs.cp_strmout_cntl);
        break;
    }
    default:
        return;
    }
    checksum = HashRegisterPacket(checksum, reinterpret_cast<const u32*>(header), count + 1);
}

// bbport: BB_DCB_STATS=1 — structure of graphics command buffers (read-only scan, printed every
// 5 s): how many buffers, draws per buffer, state set before the first draw. Input for
// processing command buffers on several threads.
namespace {
struct DcbStats {
    u64 buffers[2]{}, with_draws[2]{}, draws[2]{}, dispatches[2]{}, max_draws[2]{};
    u64 clear_first[2]{}, ctx_before[2]{}, sh_before[2]{}, ibs[2]{}, dwords[2]{};
    u64 hist[2][6]{}; // draws per buffer: 0, 1-9, 10-99, 100-499, 500-1999, 2000+
    std::chrono::steady_clock::time_point window = std::chrono::steady_clock::now();
};
DcbStats g_dcb_stats;
int g_dcb_depth;

bool IsDrawOpcode(PM4ItOpcode op) {
    switch (op) {
    case PM4ItOpcode::DrawIndex2:
    case PM4ItOpcode::DrawIndexOffset2:
    case PM4ItOpcode::DrawIndexAuto:
    case PM4ItOpcode::DrawIndirect:
    case PM4ItOpcode::DrawIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirect:
    case PM4ItOpcode::DrawIndexIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirectCountMulti:
        return true;
    default:
        return false;
    }
}

void ScanDcb(std::span<const u32> dcb, int depth) {
    auto& st = g_dcb_stats;
    const int d = depth > 0 ? 1 : 0;
    u64 draws = 0, dispatches = 0, ctx = 0, sh = 0, ibs = 0;
    bool clear_first = false;
    st.dwords[d] += dcb.size();
    for (size_t at = 0; at < dcb.size();) {
        const auto* header = reinterpret_cast<const PM4Header*>(dcb.data() + at);
        if (header->type == 2) {
            ++at;
            continue;
        }
        if (header->type != 3) {
            break;
        }
        const PM4ItOpcode op = header->type3.opcode;
        if (IsDrawOpcode(op)) {
            ++draws;
        } else if (op == PM4ItOpcode::DispatchDirect || op == PM4ItOpcode::DispatchIndirect) {
            ++dispatches;
        } else if (op == PM4ItOpcode::IndirectBuffer) {
            ++ibs;
        } else if (draws == 0) {
            if (op == PM4ItOpcode::ClearState) {
                clear_first = true;
            } else if (op == PM4ItOpcode::SetContextReg && header->type3.NumWords() > 1) {
                ctx += header->type3.NumWords() - 1;
            } else if (op == PM4ItOpcode::SetShReg && header->type3.NumWords() > 1) {
                sh += header->type3.NumWords() - 1;
            }
        }
        at += header->type3.NumWords() + 1;
    }
    ++st.buffers[d];
    st.draws[d] += draws;
    st.dispatches[d] += dispatches;
    st.ibs[d] += ibs;
    st.max_draws[d] = std::max(st.max_draws[d], draws);
    if (draws) {
        ++st.with_draws[d];
        st.clear_first[d] += clear_first;
        st.ctx_before[d] += ctx;
        st.sh_before[d] += sh;
    }
    const int bucket = draws == 0 ? 0 : draws < 10 ? 1 : draws < 100 ? 2 : draws < 500 ? 3
                     : draws < 2000 ? 4 : 5;
    ++st.hist[d][bucket];

    const auto now = std::chrono::steady_clock::now();
    const double secs = std::chrono::duration<double>(now - st.window).count();
    if (depth == 0 && secs >= 5.0) {
        for (int k = 0; k < 2; ++k) {
            const double with = std::max<u64>(st.with_draws[k], 1);
            std::printf("DCB stats %s: %.0f buffers/s (%.0f with draws), %.0f draws/s, %.0f "
                        "dispatches/s, max %llu draws in one buffer, %.0f IBs/s, %.0f kdw/s; "
                        "draw buffers: %.0f%% start with ClearState, %.0f ctx + %.0f sh reg "
                        "writes before first draw; draws/buffer hist 0:%llu 1-9:%llu 10-99:%llu "
                        "100-499:%llu 500-1999:%llu 2000+:%llu\n",
                        k ? "indirect" : "submitted", st.buffers[k] / secs, st.with_draws[k] / secs,
                        st.draws[k] / secs, st.dispatches[k] / secs,
                        static_cast<unsigned long long>(st.max_draws[k]), st.ibs[k] / secs,
                        st.dwords[k] / secs / 1000.0, 100.0 * st.clear_first[k] / with,
                        st.ctx_before[k] / with, st.sh_before[k] / with,
                        static_cast<unsigned long long>(st.hist[k][0]),
                        static_cast<unsigned long long>(st.hist[k][1]),
                        static_cast<unsigned long long>(st.hist[k][2]),
                        static_cast<unsigned long long>(st.hist[k][3]),
                        static_cast<unsigned long long>(st.hist[k][4]),
                        static_cast<unsigned long long>(st.hist[k][5]));
        }
        st = DcbStats{};
    }
}
} // namespace

Liverpool::Task Liverpool::ProcessGraphics(std::span<const u32> dcb, std::span<const u32> ccb,
                                           u64 seq) {
    FIBER_ENTER(dcb_task_name);
    // Top-level buffers enqueued for the draw preparation workers (nested IBs are not).
    Vulkan::DrawPreparation* draw_prep =
        seq != NoSeq && rasterizer ? &rasterizer->GetDrawPreparation() : nullptr;
    if (draw_prep) {
        draw_prep->BeginSubmission(seq, regs, gfx_reg_checksum, mapped_queues[GfxQueueId].cs_state);
    }
    static const bool dcb_stats = EmulatorSettingsImpl::Flag("BB_DCB_STATS", false);
    const int dcb_depth = g_dcb_depth;
    if (dcb_stats) {
        ScanDcb(dcb, dcb_depth);
    }

    if (seq != NoSeq) {
        cblock.Reset();
    }

    // TODO: potentially, ASCs also can depend on CE and in this case the
    // CE task should be moved into more global scope
    Task ce_task{};

    if (!ccb.empty()) {
        // In case of CCB provided kick off CE asap to have the constant heap ready to use
        ce_task = ProcessCeUpdate(ccb);
        RESUME_GFX(ce_task);
    }

    const auto base_addr = reinterpret_cast<uintptr_t>(dcb.data());
    while (!dcb.empty()) {
        ProcessCommands();

        const auto* header = reinterpret_cast<const PM4Header*>(dcb.data());
        const u32 type = header->type;

        switch (type) {
        default:
        case 0:
            // bbport: a garbage dword read as a packet header (a command buffer the game was
            // already reusing: "Unimplemented PM4 type 0 ... size: 15810") stopped the whole
            // game. The rest of this buffer is dropped instead; the loop ends normally, so the
            // submission's cleanup below still runs. Idea from parsifal295 (PR #57).
            if (static int reported = 0; reported < 16) {
                ++reported;
                LOG_WARNING(Render, "PM4 header {:#010x} (type {}) at +{:#x}: rest of the buffer "
                                    "dropped",
                            header->raw, type, reinterpret_cast<uintptr_t>(dcb.data()) - base_addr);
            }
            dcb = {};
            continue;
        case 2:
            // Type-2 packet are used for padding purposes
            dcb = NextPacket(dcb, 1);
            continue;
        case 3:
            const u32 count = header->type3.NumWords();
            const PM4ItOpcode opcode = header->type3.opcode;
            ApplyGraphicsRegisterPacket(regs, header, gfx_reg_checksum, &pipe_dirty);
            // DmaData to 0x3022C does nothing here (skipped below): no need to wait.
            if (rasterizer && !PipelinedOpcode(opcode) &&
                !(opcode == PM4ItOpcode::DmaData &&
                  reinterpret_cast<const PM4DmaData*>(header)->dst_addr_lo == 0x3022C)) {
                rasterizer->DrainDrawPipe(static_cast<u32>(opcode));
                // They may write guest memory: not before fences deferred earlier.
                rasterizer->WaitDeferredSignals();
            }
            switch (opcode) {
            case PM4ItOpcode::Nop: {
                const auto* nop = reinterpret_cast<const PM4CmdNop*>(header);
                if (nop->header.count.Value() == 0) {
                    break;
                }

                switch (nop->data_block[0]) {
                case PM4CmdNop::PayloadType::PatchedFlip: {
                    // There is no evidence that GPU CP drives flip events by parsing
                    // special NOP packets. For convenience lets assume that it does.
                    // bbport: after the writes before it (the buffer label: WriteData, which
                    // may still be queued on the draw recording thread).
                    if (rasterizer) {
                        rasterizer->RunInOrder(&SignalFlip, header, sizeof(u32),
                                               BbToggle::PipelinedMemoryWrites);
                    } else {
                        Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxFlip);
                    }
                    break;
                }
                case PM4CmdNop::PayloadType::DebugMarkerPush: {
                    if (guest_markers_enabled && rasterizer) {
                        const auto* str = reinterpret_cast<const char*>(&nop->data_block[1]);
                        const size_t max_payload_dw = dcb.size() > 2 ? dcb.size() - 2 : 0;
                        const size_t payload_bytes =
                            std::min<size_t>(nop->header.count.Value(), max_payload_dw) *
                            sizeof(u32);
                        const auto* nul =
                            static_cast<const char*>(std::memchr(str, '\0', payload_bytes));
                        const size_t label_len =
                            nul ? static_cast<size_t>(nul - str) : payload_bytes;
                        rasterizer->ScopeMarkerBegin(std::string_view{str, label_len}, true);
                    }
                    break;
                }
                case PM4CmdNop::PayloadType::DebugColorMarkerPush: {
                    if (guest_markers_enabled && rasterizer) {
                        const auto* str = reinterpret_cast<const char*>(&nop->data_block[1]);
                        const size_t max_payload_dw = dcb.size() > 2 ? dcb.size() - 2 : 0;
                        const size_t payload_bytes =
                            std::min<size_t>(nop->header.count.Value(), max_payload_dw) *
                            sizeof(u32);
                        const auto* nul =
                            static_cast<const char*>(std::memchr(str, '\0', payload_bytes));
                        const size_t label_len =
                            nul ? static_cast<size_t>(nul - str) : payload_bytes;
                        u32 color = 0;
                        const size_t color_offset = label_len + 1 + 8;
                        if (nul && color_offset + sizeof(u32) <= payload_bytes) {
                            std::memcpy(&color, reinterpret_cast<const u8*>(str) + color_offset,
                                        sizeof(color));
                        }
                        rasterizer->ScopedMarkerInsertColor(std::string_view{str, label_len}, color,
                                                            true);
                    }
                    break;
                }
                case PM4CmdNop::PayloadType::DebugMarkerPop: {
                    if (guest_markers_enabled && rasterizer) {
                        rasterizer->ScopeMarkerEnd(true);
                    }
                    break;
                }
                default:
                    break;
                }
                break;
            }
            case PM4ItOpcode::ContextControl: {
                break;
            }
            case PM4ItOpcode::ClearState:
            case PM4ItOpcode::SetConfigReg: {
                break; // registers: ApplyGraphicsRegisterPacket
            }
            case PM4ItOpcode::SetContextReg: {
                const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
                const auto reg_addr = Regs::ContextRegWordOffset + set_data->reg_offset;
                const auto* payload = reinterpret_cast<const u32*>(header + 2);

                // In the case of HW, render target memory has alignment as color block operates on
                // tiles. There is no information of actual resource extents stored in CB context
                // regs, so any deduction of it from slices/pitch will lead to a larger surface
                // created. The same applies to the depth targets. Fortunately, the guest always
                // sends a trailing NOP packet right after the context regs setup, so we can use the
                // heuristic below and extract the hint to determine actual resource dims.

                switch (reg_addr) {
                case ContextRegs::CbColor0Base:
                case ContextRegs::CbColor1Base:
                case ContextRegs::CbColor2Base:
                case ContextRegs::CbColor3Base:
                case ContextRegs::CbColor4Base:
                case ContextRegs::CbColor5Base:
                case ContextRegs::CbColor6Base:
                case ContextRegs::CbColor7Base: {
                    const auto col_buf_id = (reg_addr - ContextRegs::CbColor0Base) /
                                            (ContextRegs::CbColor1Base - ContextRegs::CbColor0Base);
                    ASSERT(col_buf_id < NUM_COLOR_BUFFERS);

                    const auto nop_offset = header->type3.count;
                    if (nop_offset == 0x0e || nop_offset == 0x0d || nop_offset == 0x0b) {
                        ASSERT_MSG(payload[nop_offset] == 0xc0001000,
                                   "NOP hint is missing in CB setup sequence");
                        last_cb_extent[col_buf_id].raw = payload[nop_offset + 1];
                    } else {
                        last_cb_extent[col_buf_id].raw = 0;
                    }
                    break;
                }
                case ContextRegs::CbColor0Cmask:
                case ContextRegs::CbColor1Cmask:
                case ContextRegs::CbColor2Cmask:
                case ContextRegs::CbColor3Cmask:
                case ContextRegs::CbColor4Cmask:
                case ContextRegs::CbColor5Cmask:
                case ContextRegs::CbColor6Cmask:
                case ContextRegs::CbColor7Cmask: {
                    const auto col_buf_id =
                        (reg_addr - ContextRegs::CbColor0Cmask) /
                        (ContextRegs::CbColor1Cmask - ContextRegs::CbColor0Cmask);
                    ASSERT(col_buf_id < NUM_COLOR_BUFFERS);

                    const auto nop_offset = header->type3.count;
                    if (nop_offset == 0x04) {
                        ASSERT_MSG(payload[nop_offset] == 0xc0001000,
                                   "NOP hint is missing in CB setup sequence");
                        last_cb_extent[col_buf_id].raw = payload[nop_offset + 1];
                    }
                    break;
                }
                case ContextRegs::DbZInfo: {
                    if (header->type3.count == 8) {
                        ASSERT_MSG(payload[20] == 0xc0001000,
                                   "NOP hint is missing in DB setup sequence");
                        last_db_extent.raw = payload[21];
                    } else {
                        last_db_extent.raw = 0;
                    }
                    break;
                }
                default:
                    break;
                }
                break;
            }
            case PM4ItOpcode::SetShReg: {
                ApplyComputeRegisterPacket(mapped_queues[GfxQueueId].cs_state, header);
                // other SH registers: ApplyGraphicsRegisterPacket
                break;
            }
            case PM4ItOpcode::SetUconfigReg: {
                break; // registers: ApplyGraphicsRegisterPacket
            }
            case PM4ItOpcode::SetPredication: {
                LOG_WARNING(Render, "Unimplemented IT_SET_PREDICATION");
                break;
            }
            case PM4ItOpcode::IndexType: {
                break; // registers: ApplyGraphicsRegisterPacket
            }
            case PM4ItOpcode::DrawIndex2: {
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                const auto* prepared = draw_prep ? draw_prep->NextDraw() : nullptr;
                rasterizer->ScopeMarker("gfx:{}:DrawIndex2", fmt::make_format_args(cmd_address),
                                        [&] { rasterizer->Draw(true, 0, prepared); });
                break;
            }
            case PM4ItOpcode::DrawIndexOffset2: {
                const auto* draw_index_off =
                    reinterpret_cast<const PM4CmdDrawIndexOffset2*>(header);
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                const auto* prepared = draw_prep ? draw_prep->NextDraw() : nullptr;
                rasterizer->ScopeMarker(
                    "gfx:{}:DrawIndexOffset2", fmt::make_format_args(cmd_address),
                    [&] { rasterizer->Draw(true, draw_index_off->index_offset, prepared); });
                break;
            }
            case PM4ItOpcode::DrawIndexAuto: {
                const auto* draw_index = reinterpret_cast<const PM4CmdDrawIndexAuto*>(header);
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                const auto* prepared = draw_prep ? draw_prep->NextDraw() : nullptr;
                rasterizer->ScopeMarker("gfx:{}:DrawIndexAuto", fmt::make_format_args(cmd_address),
                                        [&] { rasterizer->Draw(false, 0, prepared); });
                break;
            }
            case PM4ItOpcode::DrawIndirect: {
                const auto* draw_indirect = reinterpret_cast<const PM4CmdDrawIndirect*>(header);
                const auto offset = draw_indirect->data_offset;
                const auto stride = sizeof(DrawIndirectArgs);
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker(
                    "gfx:{}:DrawIndirect", fmt::make_format_args(cmd_address), [&] {
                        rasterizer->DrawIndirect(false, indirect_args_addr, offset, stride, 1, 0,
                                                 draw_indirect->base_vtx_loc,
                                                 draw_indirect->start_inst_loc);
                    });
                break;
            }
            case PM4ItOpcode::DrawIndirectMulti: {
                const auto* draw_indirect =
                    reinterpret_cast<const PM4CmdDrawIndirectMulti*>(header);
                const auto offset = draw_indirect->data_offset;
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker(
                    "gfx:{}:DrawIndirectMulti", fmt::make_format_args(cmd_address), [&] {
                        rasterizer->DrawIndirect(false, indirect_args_addr, offset,
                                                 draw_indirect->stride, draw_indirect->count, 0,
                                                 draw_indirect->base_vtx_loc,
                                                 draw_indirect->start_inst_loc);
                    });
                break;
            }
            case PM4ItOpcode::DrawIndexIndirect: {
                const auto* draw_index_indirect =
                    reinterpret_cast<const PM4CmdDrawIndexIndirect*>(header);
                const auto offset = draw_index_indirect->data_offset;
                const auto stride = sizeof(DrawIndexedIndirectArgs);
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker(
                    "gfx:{}:DrawIndexIndirect", fmt::make_format_args(cmd_address), [&] {
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset, stride, 1, 0,
                                                 draw_index_indirect->base_vtx_loc,
                                                 draw_index_indirect->start_inst_loc);
                    });
                break;
            }
            case PM4ItOpcode::DrawIndexIndirectMulti: {
                const auto* draw_index_indirect =
                    reinterpret_cast<const PM4CmdDrawIndexIndirectMulti*>(header);
                const auto offset = draw_index_indirect->data_offset;
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker(
                    "gfx:{}:DrawIndexIndirectMulti", fmt::make_format_args(cmd_address), [&] {
                        rasterizer->DrawIndirect(
                            true, indirect_args_addr, offset, draw_index_indirect->stride,
                            draw_index_indirect->count, 0, draw_index_indirect->base_vtx_loc,
                            draw_index_indirect->start_inst_loc);
                    });
                break;
            }
            case PM4ItOpcode::DrawIndexIndirectCountMulti: {
                const auto* draw_index_indirect =
                    reinterpret_cast<const PM4CmdDrawIndexIndirectCountMulti*>(header);
                const auto offset = draw_index_indirect->data_offset;
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (!rasterizer) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker(
                    "gfx:{}:DrawIndexIndirectCountMulti", fmt::make_format_args(cmd_address), [&] {
                        rasterizer->DrawIndirect(
                            true, indirect_args_addr, offset, draw_index_indirect->stride,
                            draw_index_indirect->count,
                            draw_index_indirect->count_indirect_enable.Value()
                                ? draw_index_indirect->count_addr
                                : 0,
                            draw_index_indirect->base_vtx_loc, draw_index_indirect->start_inst_loc);
                    });
                break;
            }
            case PM4ItOpcode::DispatchDirect: {
                const auto* dispatch_direct = reinterpret_cast<const PM4CmdDispatchDirect*>(header);
                auto& cs_program = GetCsRegs();
                cs_program.dim_x = dispatch_direct->dim_x;
                cs_program.dim_y = dispatch_direct->dim_y;
                cs_program.dim_z = dispatch_direct->dim_z;
                cs_program.dispatch_initiator = dispatch_direct->dispatch_initiator;
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                                   cs_program);
                }
                if (!rasterizer || (cs_program.dispatch_initiator & 1) == 0) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker("gfx:{}:DispatchDirect", fmt::make_format_args(cmd_address),
                                        [&] { rasterizer->DispatchDirect(); });
                break;
            }
            case PM4ItOpcode::DispatchIndirect: {
                const auto* dispatch_indirect =
                    reinterpret_cast<const PM4CmdDispatchIndirect*>(header);
                auto& cs_program = GetCsRegs();
                const auto offset = dispatch_indirect->data_offset;
                const auto size = sizeof(PM4CmdDispatchIndirect::GroupDimensions);
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                                   cs_program);
                }
                if (!rasterizer || (cs_program.dispatch_initiator & 1) == 0) {
                    break;
                }
                const auto cmd_address = reinterpret_cast<const void*>(header);
                rasterizer->ScopeMarker(
                    "gfx:{}:DispatchIndirect", fmt::make_format_args(cmd_address),
                    [&] { rasterizer->DispatchIndirect(indirect_args_addr, offset, size); });
                break;
            }
            case PM4ItOpcode::NumInstances:
            case PM4ItOpcode::IndexBase:
            case PM4ItOpcode::IndexBufferSize: {
                break; // registers: ApplyGraphicsRegisterPacket
            }
            case PM4ItOpcode::SetBase: {
                const auto* set_base = reinterpret_cast<const PM4CmdSetBase*>(header);
                ASSERT(set_base->base_index == PM4CmdSetBase::BaseIndex::DrawIndexIndirPatchTable);
                indirect_args_addr = set_base->Address<u64>();
                break;
            }
            case PM4ItOpcode::EventWrite: {
                const auto* event = reinterpret_cast<const PM4CmdEventWrite*>(header);
                LOG_DEBUG(Render, "Encountered EventWrite: event_type = {}, event_index = {}",
                          magic_enum::enum_name(event->event_type.Value()),
                          magic_enum::enum_name(event->event_index.Value()));
                if (event->event_type.Value() == EventType::SoVgtStreamoutFlush) {
                    // registers: ApplyGraphicsRegisterPacket
                } else if (event->event_index.Value() == EventIndex::ZpassDone) {
                    if (event->event_type.Value() == EventType::PixelPipeStatDump) {
                        static constexpr u64 OcclusionCounterValidMask = 0x8000000000000000ULL;
                        static constexpr u64 OcclusionCounterStep = 0x2FFFFFFULL;
                        u64* results = event->Address<u64*>();
                        for (s32 i = 0; i < num_counter_pairs; ++i, results += 2) {
                            *results = pixel_counter | OcclusionCounterValidMask;
                        }
                        pixel_counter += OcclusionCounterStep;
                    }
                }
                break;
            }
            case PM4ItOpcode::EventWriteEos: {
                const auto* event_eos = reinterpret_cast<const PM4CmdEventWriteEos*>(header);
                if (rasterizer &&
                    rasterizer->RunInOrder(&RunEventWriteEos, event_eos, sizeof(*event_eos))) {
                    NotePendingFences(*event_eos);
                }
                break;
            }
            case PM4ItOpcode::EventWriteEop: {
                const auto* event_eop = reinterpret_cast<const PM4CmdEventWriteEop*>(header);
                if (rasterizer) {
                    if (rasterizer->RunInOrder(&RunEventWriteEop, event_eop, sizeof(*event_eop))) {
                        NotePendingFences(*event_eop);
                    }
                } else {
                    SignalEop(*event_eop);
                }
                break;
            }
            case PM4ItOpcode::DmaData: {
                const auto* dma_data = reinterpret_cast<const PM4DmaData*>(header);
                if (dma_data->dst_addr_lo == 0x3022C || !rasterizer) {
                    break;
                }
                if (rasterizer->RunInOrder(&RunDmaData, dma_data, sizeof(PM4DmaData),
                                           BbToggle::PipelinedMemoryWrites) &&
                    (dma_data->dst_sel == DmaDataDst::Memory ||
                     dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                    rasterizer->NotePendingGpuWrite(dma_data->DstAddress<VAddr>(),
                                                    dma_data->NumBytes());
                }
                break;
            }
            case PM4ItOpcode::WriteData: {
                const auto* write_data = reinterpret_cast<const PM4CmdWriteData*>(header);
                ASSERT(write_data->dst_sel.Value() == 2 || write_data->dst_sel.Value() == 5);
                ASSERT(!write_data->wr_one_addr.Value());
                if (count < 3) {
                    break;
                }
                const u32 data_size = (count - 3) * sizeof(u32);
                if (rasterizer) {
                    // In order with the draws (on the draw recording thread when in use).
                    BbWriteLog::NoteIntent(write_data->Address<u64>(), write_data->data, data_size,
                                           BbWriteLog::WriteDataIntent);
                    if (rasterizer->RunInOrder(&RunWriteData, header, (count + 1) * sizeof(u32),
                                               BbToggle::PipelinedMemoryWrites)) {
                        NotePendingWrite(*write_data, data_size);
                        rasterizer->NotePendingGpuWrite(write_data->Address<VAddr>(), data_size);
                    }
                } else {
                    std::memcpy(write_data->Address<u64*>(), write_data->data, data_size);
                }
                break;
            }
            case PM4ItOpcode::CopyData: {
                const auto* copy_data = reinterpret_cast<const PM4CmdCopyData*>(header);
                LOG_WARNING(Render,
                            "unhandled IT_COPY_DATA src_sel = {}, dst_sel = {}, "
                            "count_sel = {}, wr_confirm = {}, engine_sel = {}",
                            u32(copy_data->src_sel.Value()), u32(copy_data->dst_sel.Value()),
                            copy_data->count_sel.Value(), copy_data->wr_confirm.Value(),
                            u32(copy_data->engine_sel.Value()));
                break;
            }
            case PM4ItOpcode::MemSemaphore: {
                const auto* mem_semaphore = reinterpret_cast<const PM4CmdMemSemaphore*>(header);
                if (mem_semaphore->IsSignaling()) {
                    mem_semaphore->Signal();
                } else {
                    if (!mem_semaphore->Signaled()) {
                        const auto wait_start = std::chrono::steady_clock::now();
                        while (!mem_semaphore->Signaled()) {
                            YIELD_GFX();
                        }
                        BbStats::NoteQueueWait(BbStats::gfx_wait_ns, BbStats::gfx_waits, wait_start,
                                               mem_semaphore->Address<VAddr>());
                    }
                    mem_semaphore->Decrement();
                }
                break;
            }
            case PM4ItOpcode::AcquireMem: {
                // const auto* acquire_mem = reinterpret_cast<PM4CmdAcquireMem*>(header);
                break;
            }
            case PM4ItOpcode::Rewind: {
                if (!rasterizer) {
                    break;
                }
                const PM4CmdRewind* rewind = reinterpret_cast<const PM4CmdRewind*>(header);
                while (!rewind->Valid()) {
                    YIELD_GFX();
                }
                break;
            }
            case PM4ItOpcode::WaitRegMem: {
                const auto* wait_reg_mem = reinterpret_cast<const PM4CmdWaitRegMem*>(header);
                // ASSERT(wait_reg_mem->engine.Value() == PM4CmdWaitRegMem::Engine::Me);
                // Optimization: VO label waits are special because the emulator
                // will write to the label when presentation is finished. So if
                // there are no other submits to yield to we can sleep the thread
                // instead and allow other tasks to run.
                const u64* wait_addr = wait_reg_mem->Address<u64*>();
                bool is_only_gfx_submits = false;
                if (vo_port && vo_port->IsVoLabel(wait_addr)) {
                    std::scoped_lock lock{mapped_queues[GfxQueueId].m_access};
                    is_only_gfx_submits = (num_submits == mapped_queues[GfxQueueId].submits.size());
                }
                if (is_only_gfx_submits) {
                    // bbport: a display buffer the presenter has released already needs no
                    // drain: the recording thread goes on with the previous frame while this one
                    // is decoded. The presenter writes the label on its own, so an unmet wait
                    // drains and sleeps as before. Toggle2 VoLabelNoDrain: always drain.
                    if (!BbToggle::Disabled2(BbToggle::VoLabelNoDrain) &&
                        wait_reg_mem->Test(regs.reg_array)) {
                        break;
                    }
                    if (rasterizer) {
                        rasterizer->DrainDrawPipe(static_cast<u32>(opcode));
                    }
                    vo_port->WaitVoLabel([&] { return wait_reg_mem->Test(regs.reg_array); });
                    break;
                }
                // bbport: a fence handed to the draw recording thread counts as written: that
                // thread runs everything in stream order.
                if (u32 value; wait_reg_mem->mem_space.Value() ==
                                   PM4CmdWaitRegMem::MemSpace::Memory &&
                               !BbToggle::Disabled(BbToggle::PendingFenceWaits) &&
                               PendingFenceValue(wait_reg_mem->Address<VAddr>(), value) &&
                               wait_reg_mem->TestValue(value)) {
                    break;
                }
                // Else the value may come from a fence that thread has yet to write: let it
                // catch up before yielding to other queues.
                if (!wait_reg_mem->Test(regs.reg_array)) {
                    const auto wait_start = std::chrono::steady_clock::now();
                    while (!wait_reg_mem->Test(regs.reg_array)) {
                        if (rasterizer && !rasterizer->DrawPipeIdle()) {
                            rasterizer->DrainDrawPipe(static_cast<u32>(opcode));
                            continue;
                        }
                        YIELD_GFX();
                    }
                    BbStats::NoteQueueWait(BbStats::gfx_wait_ns, BbStats::gfx_waits, wait_start,
                                           wait_reg_mem->Address<VAddr>());
                    // Ended by a label the GPU emulation wrote, or by the guest's CPU code.
                    if (const auto kind = BbStats::RecentFenceWrite(wait_reg_mem->Address<VAddr>());
                        kind != BbStats::FenceKinds) {
                        BbStats::gfx_fence_wait_ns[kind].fetch_add(
                            std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - wait_start).count(),
                            std::memory_order_relaxed);
                        BbStats::gfx_fence_waits[kind].fetch_add(1, std::memory_order_relaxed);
                    }
                }
                break;
            }
            case PM4ItOpcode::IndirectBuffer: {
                const auto* indirect_buffer = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
                auto task = ProcessGraphics(
                    {indirect_buffer->Address<const u32>(), indirect_buffer->ib_size}, {});
                // Tasks start suspended: the nested body (and its scan) runs on this resume.
                g_dcb_depth = dcb_depth + 1;
                RESUME_GFX(task);
                g_dcb_depth = dcb_depth;

                while (!task.handle.done()) {
                    YIELD_GFX();
                    RESUME_GFX(task);
                }
                task.handle.destroy(); // see IndirectBufferConst (CE)
                break;
            }
            case PM4ItOpcode::IncrementDeCounter: {
                ++cblock.de_count;
                break;
            }
            case PM4ItOpcode::WaitOnCeCounter: {
                while (cblock.ce_count <= cblock.de_count && ce_task.handle &&
                       !ce_task.handle.done()) {
                    RESUME_GFX(ce_task);
                }
                break;
            }
            case PM4ItOpcode::PfpSyncMe: {
                break;
            }
            case PM4ItOpcode::StrmoutBufferUpdate: {
                const auto* strmout = reinterpret_cast<const PM4CmdStrmoutBufferUpdate*>(header);
                LOG_WARNING(Render_Vulkan,
                            "Unimplemented IT_STRMOUT_BUFFER_UPDATE, update_memory = {}, "
                            "source_select = {}, buffer_select = {}",
                            strmout->update_memory.Value(),
                            magic_enum::enum_name(strmout->source_select.Value()),
                            strmout->buffer_select.Value());
                break;
            }
            case PM4ItOpcode::GetLodStats: {
                LOG_WARNING(Render_Vulkan, "Unimplemented IT_GET_LOD_STATS");
                break;
            }
            case PM4ItOpcode::CondExec: {
                const auto* cond_exec = reinterpret_cast<const PM4CmdCondExec*>(header);
                if (cond_exec->command.Value() != 0) {
                    LOG_WARNING(Render, "IT_COND_EXEC used a reserved command");
                }
                u32* cond_addr = cond_exec->Address();
                const bool skip = !cond_addr ||
                                  std::atomic_ref<u32>{*cond_addr}.load(std::memory_order_acquire) == 0;
                if (skip) {
                    dcb = NextPacket(dcb,
                                     header->type3.NumWords() + 1 + cond_exec->exec_count.Value());
                    continue;
                }
                break;
            }
            default:
                UNREACHABLE_MSG("Unknown PM4 type 3 opcode {:#x} with count {}",
                                static_cast<u32>(opcode), count);
            }
            dcb = NextPacket(dcb, header->type3.NumWords() + 1);
            break;
        }
    }

    if (ce_task.handle) {
        while (!ce_task.handle.done()) {
            RESUME_GFX(ce_task);
        }
        ce_task.handle.destroy();
    }

    if (rasterizer && seq != NoSeq) {
        rasterizer->RetireSubmission(); // prepared draws live until the recording thread is past
    }
    if (draw_prep) {
        draw_prep->EndSubmission();
    }
    if (seq != NoSeq && BbStats::enabled) {
        BbStats::submissions.fetch_add(1, std::memory_order_relaxed);
#ifdef RUSAGE_THREAD // bbport: per-thread rusage statistics are Linux-only (#884)
        if (rusage usage{}; getrusage(RUSAGE_THREAD, &usage) == 0) {
            BbStats::gpu_user_us.store(u64(usage.ru_utime.tv_sec) * 1000000 + usage.ru_utime.tv_usec,
                                       std::memory_order_relaxed);
            BbStats::gpu_sys_us.store(u64(usage.ru_stime.tv_sec) * 1000000 + usage.ru_stime.tv_usec,
                                      std::memory_order_relaxed);
            BbStats::gpu_invol_switches.store(usage.ru_nivcsw, std::memory_order_relaxed);
            BbStats::gpu_vol_switches.store(usage.ru_nvcsw, std::memory_order_relaxed);
            BbStats::gpu_minor_faults.store(usage.ru_minflt, std::memory_order_relaxed);
        }
#endif
    }

    FIBER_EXIT;
}


template <bool is_indirect>
Liverpool::Task Liverpool::ProcessCompute(std::span<const u32> acb, u32 vqid) {
    FIBER_ENTER(acb_task_name[vqid]);
    auto& queue = asc_queues[{vqid}];

    struct IndirectPatch {
        const PM4Header* header;
        VAddr indirect_addr;
    };
    boost::container::small_vector<IndirectPatch, 4> indirect_patches;

    auto base_addr = reinterpret_cast<VAddr>(acb.data());
    size_t acb_size = acb.size_bytes();
    // bbport (AscSkipGfxWaits): host copies and landings registered since the previous packet
    // of this ring began are its own (or, after a yield, possibly the graphics ring's: waited
    // for too, which is only slower). Its fences wait for these marks, not for everything.
    u64 own_copies_from = rasterizer ? rasterizer->HostCopiesIssued() : 0;
    u64 own_landings_from = VideoCore::LandingGate::Registered();
    const auto mark_own = [&] {
        if (!rasterizer) {
            return;
        }
        if (const u64 issued = rasterizer->HostCopiesIssued(); issued != own_copies_from) {
            asc_host_copy_mark = std::max(asc_host_copy_mark, issued);
        }
        if (const u64 registered = VideoCore::LandingGate::Registered();
            registered != own_landings_from) {
            asc_landing_mark = std::max(asc_landing_mark, registered);
        }
    };
    // bbport: compute work uses the caches; the draw recording thread must be done first.
    // What the recording thread issued while draining (this ring's dispatches among it) is marked
    // before the next packet starts counting.
    const auto drain = [&] {
        if (rasterizer) {
            rasterizer->DrainDrawPipe(Vulkan::DrawPipe::ReasonCompute);
            mark_own();
            own_copies_from = rasterizer->HostCopiesIssued();
            own_landings_from = VideoCore::LandingGate::Registered();
        }
    };
    // AscLazyDrain (issue #764): only before the packets that write or wait on memory the guest
    // sees. Register writes go to this ring's own state (copied into the draw pipe with each
    // dispatch), dispatches and DMA drain by themselves where needed (rasterizer).
    // Read per packet: the ring's task lives as long as the game (toggled live).
    while (!acb.empty()) {
        const bool lazy_drain = !BbToggle::Disabled2(BbToggle::AscLazyDrain);
        mark_own();
        ProcessCommands();
        if (!lazy_drain) {
            drain();
        }

        if constexpr (!is_indirect) {
            if (queue.skip_dwords > 0) [[unlikely]] {
                const size_t consume_dw = std::min<size_t>(acb.size(), queue.skip_dwords);
                queue.skip_dwords -= static_cast<u32>(consume_dw);
                acb = NextPacket(acb, consume_dw);
                *queue.read_addr += static_cast<u32>(consume_dw);
                *queue.read_addr %= queue.ring_size_dw;
                continue;
            }
        }

        const PM4Header* header = nullptr;
        u32 next_dw_off = 0;

        // If we have a buffered ring packet, append from this chunk until complete.
        if (!is_indirect && queue.tmp_dwords > 0) [[unlikely]] {
            header = reinterpret_cast<const PM4Header*>(queue.tmp_packet.data());
            const u32 total_dw = header->type3.NumWords() + 1;
            if (total_dw <= queue.tmp_dwords || total_dw > AscQueueInfo::Pm4BufferSize) {
                LOG_ERROR(Render, "Split compute PM4 packet exceeds buffer ({} > {} dwords)",
                          total_dw, AscQueueInfo::Pm4BufferSize);
                const u32 rem = total_dw > queue.tmp_dwords ? total_dw - queue.tmp_dwords : 0;
                const size_t consume_dw = std::min<size_t>(acb.size(), rem);
                queue.tmp_dwords = 0;
                queue.skip_dwords = rem - static_cast<u32>(consume_dw);
                acb = NextPacket(acb, consume_dw);
                if constexpr (!is_indirect) {
                    *queue.read_addr += static_cast<u32>(consume_dw);
                    *queue.read_addr %= queue.ring_size_dw;
                }
                continue;
            }
            const u32 remaining_dw = total_dw - queue.tmp_dwords;
            const size_t copy_dw = std::min<size_t>(acb.size(), remaining_dw);
            std::memcpy(queue.tmp_packet.data() + queue.tmp_dwords, acb.data(),
                        copy_dw * sizeof(u32));
            queue.tmp_dwords += static_cast<u32>(copy_dw);
            if (queue.tmp_dwords < total_dw) {
                if constexpr (!is_indirect) {
                    *queue.read_addr += static_cast<u32>(copy_dw);
                    *queue.read_addr %= queue.ring_size_dw;
                }
                break;
            }
            queue.tmp_dwords = 0;
            next_dw_off = static_cast<u32>(copy_dw);
        } else {
            header = reinterpret_cast<const PM4Header*>(acb.data());
            if (header->type == 2) {
                // Type-2 packets are 1-dword padding packets; handle before Type-3 length decoding.
                acb = NextPacket(acb, 1);
                if constexpr (!is_indirect) {
                    *queue.read_addr += 1;
                    *queue.read_addr %= queue.ring_size_dw;
                }
                continue;
            }
            if (header->type != 3) {
                // No other types of packets were spotted so far
                UNREACHABLE_MSG("Invalid PM4 type {}", header->type.Value());
            }
            next_dw_off = header->type3.NumWords() + 1;
            // If the packet is split across ring boundary, buffer until next submission.
            if (next_dw_off > acb.size()) [[unlikely]] {
                if constexpr (is_indirect) {
                    LOG_ERROR(Render, "Indirect compute PM4 packet truncated ({} > {} dwords)",
                              next_dw_off, acb.size());
                    break;
                }
                if (next_dw_off > AscQueueInfo::Pm4BufferSize) {
                    LOG_ERROR(Render, "Split compute PM4 packet exceeds buffer ({} > {} dwords)",
                              next_dw_off, AscQueueInfo::Pm4BufferSize);
                    queue.skip_dwords = next_dw_off - static_cast<u32>(acb.size());
                    *queue.read_addr += static_cast<u32>(acb.size());
                    *queue.read_addr %= queue.ring_size_dw;
                    break;
                }
                std::memcpy(queue.tmp_packet.data(), acb.data(), acb.size_bytes());
                queue.tmp_dwords = static_cast<u32>(acb.size());
                *queue.read_addr += static_cast<u32>(acb.size());
                *queue.read_addr %= queue.ring_size_dw;
                break;
            }
        }

        const PM4ItOpcode opcode = header->type3.opcode;
        if (lazy_drain) {
            switch (opcode) {
            // WaitRegMem drains lazily inside its handler only if PendingFenceValue does not
            // already satisfy the wait (#891).
            case PM4ItOpcode::MemSemaphore:
            case PM4ItOpcode::Rewind:
                drain();
                break;
            default:
                break;
            }
        }

        const auto* it_body = reinterpret_cast<const u32*>(header) + 1;
        switch (opcode) {
        case PM4ItOpcode::Nop: {
            const auto* nop = reinterpret_cast<const PM4CmdNop*>(header);
            break;
        }
        case PM4ItOpcode::IndirectBuffer: {
            const auto* indirect_buffer = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
            auto task = ProcessCompute<true>(
                {indirect_buffer->Address<const u32>(), indirect_buffer->ib_size}, vqid);
            RESUME_ASC(task, vqid);

            while (!task.handle.done()) {
                YIELD_ASC(vqid);
                RESUME_ASC(task, vqid);
            }
            task.handle.destroy(); // see IndirectBufferConst (CE)
            break;
        }
        case PM4ItOpcode::DmaData: {
            const auto* dma_data = reinterpret_cast<const PM4DmaData*>(header);
            if (dma_data->dst_addr_lo == 0x3022C || !rasterizer) {
                break;
            }
            DispatchDmaData(
                *rasterizer, *dma_data, [&](VAddr dst_addr, VAddr src_addr, u32 num_bytes) {
                    if (num_bytes == sizeof(PM4CmdDispatchIndirect::GroupDimensions) &&
                        (dst_addr % alignof(PM4Header)) == 0 &&
                        dst_addr >= base_addr + sizeof(PM4Header) &&
                        dst_addr <= base_addr + acb_size &&
                        num_bytes <= (base_addr + acb_size) - dst_addr) {
                        const PM4Header* patch_header =
                            reinterpret_cast<const PM4Header*>(dst_addr - sizeof(PM4Header));
                        if (patch_header->type == 3 &&
                            patch_header->type3.opcode == PM4ItOpcode::DispatchDirect) {
                            indirect_patches.emplace_back(patch_header, src_addr);
                            return true;
                        }
                    }
                    return false;
                });
            break;
        }
        case PM4ItOpcode::AcquireMem: {
            break;
        }
        case PM4ItOpcode::Rewind: {
            if (!rasterizer) {
                break;
            }
            const PM4CmdRewind* rewind = reinterpret_cast<const PM4CmdRewind*>(header);
            while (!rewind->Valid()) {
                YIELD_ASC(vqid);
            }
            break;
        }
        case PM4ItOpcode::SetShReg: {
            const u32 count = header->type3.NumWords();
            if (count <= 1) {
                break;
            }
            ApplyComputeRegisterPacket(mapped_queues[vqid + 1].cs_state, header);
            const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
            const u32 num_words = count - 1;
            const u32 reg_offset = set_data->reg_offset;
            constexpr u32 CsRegStart = 0x200;
            constexpr u32 CsRegEnd = CsRegStart + sizeof(ComputeProgram) / sizeof(u32);
            const auto* payload = reinterpret_cast<const u32*>(header + 2);
            bool wrote_gfx = false;
            if (reg_offset < CsRegStart) {
                const u32 base_word = Regs::ShRegWordOffset + reg_offset;
                const u32 prefix_words = std::min(num_words, CsRegStart - reg_offset);
                if (prefix_words > 0 && base_word < Regs::NumRegs) {
                    const u32 copy_words = std::min(prefix_words, Regs::NumRegs - base_word);
                    std::memcpy(&regs.reg_array[base_word], payload, copy_words * sizeof(u32));
                    wrote_gfx = true;
                }
            }
            if (reg_offset + num_words > CsRegEnd) {
                const u32 suffix_start = std::max(reg_offset, CsRegEnd);
                const u32 suffix_skip = suffix_start - reg_offset;
                const u32 suffix_words = num_words - suffix_skip;
                const u32 base_word = Regs::ShRegWordOffset + suffix_start;
                if (suffix_words > 0 && base_word < Regs::NumRegs) {
                    const u32 copy_words = std::min(suffix_words, Regs::NumRegs - base_word);
                    std::memcpy(&regs.reg_array[base_word], payload + suffix_skip,
                                copy_words * sizeof(u32));
                    wrote_gfx = true;
                }
            }
            if (wrote_gfx) {
                // bbport: interleaves with the graphics stream at an unpredictable point, so
                // draw-preparation workers cannot reproduce it: make their checksums differ.
                gfx_reg_checksum = HashRegisterPacket(gfx_reg_checksum ^ 0xA5C0A5C0A5C0ull,
                                                      reinterpret_cast<const u32*>(header),
                                                      count + 1);
            }
            break;
        }
        case PM4ItOpcode::SetQueueReg: {
            const auto* set_data = reinterpret_cast<const PM4CmdSetQueueReg*>(header);
            LOG_WARNING(Render, "Encountered compute SetQueueReg: vqid = {}, reg_offset = {:#x}",
                        set_data->vqid.Value(), set_data->reg_offset.Value());
            break;
        }
        case PM4ItOpcode::DispatchDirect: {
            const auto* dispatch_direct = reinterpret_cast<const PM4CmdDispatchDirect*>(header);
            auto& cs_program = GetCsRegs();
            cs_program.dim_x = dispatch_direct->dim_x;
            cs_program.dim_y = dispatch_direct->dim_y;
            cs_program.dim_z = dispatch_direct->dim_z;
            cs_program.dispatch_initiator = dispatch_direct->dispatch_initiator;
            if (DebugState.DumpingCurrentReg()) {
                DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                               cs_program);
            }
            if (!rasterizer || (cs_program.dispatch_initiator & 1) == 0) {
                break;
            }
            const auto cmd_address = reinterpret_cast<const void*>(header);
            if (auto it = std::ranges::find(indirect_patches, header, &IndirectPatch::header);
                it != indirect_patches.end()) {
                const auto size = sizeof(PM4CmdDispatchIndirect::GroupDimensions);
                rasterizer->ScopeMarker(
                    "asc[{}]:{}:DispatchIndirect", fmt::make_format_args(vqid, cmd_address),
                    [&] { rasterizer->DispatchIndirect(it->indirect_addr, 0, size); });
                break;
            }
            rasterizer->ScopeMarker("asc[{}]:{}:DispatchDirect",
                                    fmt::make_format_args(vqid, cmd_address),
                                    [&] { rasterizer->DispatchDirect(); });
            break;
        }
        case PM4ItOpcode::DispatchIndirect: {
            const auto* dispatch_indirect =
                reinterpret_cast<const PM4CmdDispatchIndirectMec*>(header);
            auto& cs_program = GetCsRegs();
            const auto ib_address = dispatch_indirect->Address<VAddr>();
            const auto size = sizeof(PM4CmdDispatchIndirect::GroupDimensions);
            if (DebugState.DumpingCurrentReg()) {
                DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                               cs_program);
            }
            if (!rasterizer || (cs_program.dispatch_initiator & 1) == 0) {
                break;
            }
            const auto cmd_address = reinterpret_cast<const void*>(header);
            rasterizer->ScopeMarker("asc[{}]:{}:DispatchIndirect",
                                    fmt::make_format_args(vqid, cmd_address),
                                    [&] { rasterizer->DispatchIndirect(ib_address, 0, size); });
            break;
        }
        case PM4ItOpcode::WriteData: {
            const auto* write_data = reinterpret_cast<const PM4CmdWriteData*>(header);
            if (header->type3.count.Value() < 2) {
                break;
            }
            const u32 data_size = (header->type3.count.Value() - 2) * sizeof(u32);
            // AscLazyDrain: in order with the work handed to the draw recording thread.
            if (lazy_drain && rasterizer) {
                ASSERT(write_data->dst_sel.Value() == 2 || write_data->dst_sel.Value() == 5);
                ASSERT(!write_data->wr_one_addr.Value());
                if (rasterizer->RunInOrder(&RunAscWriteData, header,
                                           (header->type3.NumWords() + 1) * sizeof(u32),
                                           BbToggle::PipelinedMemoryWrites)) {
                    NotePendingWrite(*write_data, data_size);
                    rasterizer->NotePendingGpuWrite(write_data->Address<VAddr>(), data_size);
                }
                break;
            }
            ASSERT(write_data->dst_sel.Value() == 2 || write_data->dst_sel.Value() == 5);
            if (write_data->wr_one_addr.Value()) {
                UNREACHABLE();
            }
            // bbport: copies deferred to the recording thread precede writes the guest sees, and
            // so do graphics fences deferred to it (the pipe was drained before this packet).
            const bool use_asc_marks =
                rasterizer && !BbToggle::Disabled2(BbToggle::AscSkipGfxWaits);
            if (use_asc_marks) {
                mark_own();
            }
            ExecuteWriteDataSync(rasterizer, *write_data, data_size, /*check_bindings=*/false,
                                 /*note_fence_stat=*/false, use_asc_marks, asc_host_copy_mark,
                                 asc_landing_mark);
            break;
        }
        case PM4ItOpcode::MemSemaphore: {
            const auto* mem_semaphore = reinterpret_cast<const PM4CmdMemSemaphore*>(header);
            if (mem_semaphore->IsSignaling()) {
                mem_semaphore->Signal();
            } else {
                if (!mem_semaphore->Signaled()) {
                    const auto wait_start = std::chrono::steady_clock::now();
                    while (!mem_semaphore->Signaled()) {
                        YIELD_ASC(vqid);
                    }
                    BbStats::NoteQueueWait(BbStats::asc_wait_ns, BbStats::asc_waits, wait_start,
                                           mem_semaphore->Address<VAddr>());
                }
                mem_semaphore->Decrement();
            }
            break;
        }
        case PM4ItOpcode::WaitRegMem: {
            const auto* wait_reg_mem = reinterpret_cast<const PM4CmdWaitRegMem*>(header);
            ASSERT(wait_reg_mem->engine.Value() == PM4CmdWaitRegMem::Engine::Me);
            const auto satisfied_by_pending = [&] {
                u32 value = 0;
                return wait_reg_mem->mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Memory &&
                       !BbToggle::Disabled(BbToggle::PendingFenceWaits) &&
                       PendingFenceValue(wait_reg_mem->Address<VAddr>(), value) &&
                       wait_reg_mem->TestValue(value);
            };
            if (satisfied_by_pending()) {
                break;
            }
            if (!wait_reg_mem->Test(regs.reg_array)) {
                const auto wait_start = std::chrono::steady_clock::now();
                while (!satisfied_by_pending() && !wait_reg_mem->Test(regs.reg_array)) {
                    if (rasterizer && !rasterizer->DrawPipeIdle()) {
                        rasterizer->DrainDrawPipe(static_cast<u32>(opcode));
                        continue;
                    }
                    YIELD_ASC(vqid);
                }
                BbStats::NoteQueueWait(BbStats::asc_wait_ns, BbStats::asc_waits, wait_start,
                                       wait_reg_mem->Address<VAddr>());
            }
            break;
        }
        case PM4ItOpcode::ReleaseMem: {
            // AscLazyDrain: in order with the work handed to the draw recording thread.
            if (lazy_drain && rasterizer) {
                const AscReleaseMem release{*reinterpret_cast<const PM4CmdReleaseMem*>(header),
                                            queue.pipe_id};
                if (rasterizer->RunInOrder(&RunAscReleaseMem, &release, sizeof(release),
                                           BbToggle::PipelinedMemoryWrites)) {
                    // A WaitRegMem on this label waits for the recording thread while unmet.
                    const auto& packet = release.packet;
                    const bool dword = packet.data_sel.Value() == DataSelect::Data32Low;
                    if (dword || packet.data_sel.Value() == DataSelect::Data64) {
                        const u32 num_bytes = dword ? 4 : 8;
                        pending_fences.push_back(
                            {packet.Address<VAddr>(),
                             dword ? packet.DataDWord() : packet.DataQWord(), num_bytes,
                             rasterizer->DrawPipeHead(),
                             BbStats::fence_write_pos.load(std::memory_order_acquire)});
                        rasterizer->NotePendingGpuWrite(packet.Address<VAddr>(), num_bytes);
                    }
                }
                break;
            }
            // bbport: copies deferred to the recording thread precede writes the guest sees, and
            // so do graphics fences deferred to it (the pipe was drained before this packet).
            if (rasterizer) {
                // AscSkipGfxWaits (issue #764): this ring's own copies and landings only.
                if (!BbToggle::Disabled2(BbToggle::AscSkipGfxWaits)) {
                    mark_own();
                    rasterizer->WaitHostCopiesUpTo(asc_host_copy_mark);
                    rasterizer->WaitDeferredSignals();
                    VideoCore::LandingGate::Wait(asc_landing_mark);
                } else {
                    rasterizer->WaitHostCopies();
                    rasterizer->WaitDeferredSignals();
                    VideoCore::LandingGate::Wait(VideoCore::LandingGate::Pending());
                }
                rasterizer->GetBufferCache().CheckStableBindings();
                rasterizer->CheckConstants();
            }
            const auto* release_mem = reinterpret_cast<const PM4CmdReleaseMem*>(header);
            if (rasterizer) {
                rasterizer->ProcessDownloadImages();
            }
            release_mem->SignalFence(
                [pipe_id = queue.pipe_id] {
                    Platform::IrqC::Instance()->Signal(static_cast<Platform::InterruptId>(pipe_id));
                },
                [this](VAddr dst, u16 gds_index, u16 num_dwords) {
                    rasterizer->CopyBuffer(dst, gds_index, num_dwords * sizeof(u32), false, true);
                });
            break;
        }
        case PM4ItOpcode::EventWrite: {
            // const auto* event = reinterpret_cast<const PM4CmdEventWrite*>(header);
            break;
        }
        default:
            UNREACHABLE_MSG("Unknown PM4 type 3 opcode {:#x} with count {}",
                            static_cast<u32>(opcode), header->type3.NumWords());
        }

        acb = NextPacket(acb, next_dw_off);

        if constexpr (!is_indirect) {
            *queue.read_addr += next_dw_off;
            *queue.read_addr %= queue.ring_size_dw;
        }
    }
    mark_own();

    FIBER_EXIT;
}

Liverpool::CmdBuffer Liverpool::CopyCmdBuffers(std::span<const u32> dcb, std::span<const u32> ccb) {
    auto& queue = mapped_queues[GfxQueueId];
    ASSERT_MSG(queue.dcb_buffer.capacity() >= queue.dcb_buffer_offset + dcb.size(),
               "dcb copy buffer out of reserved space");
    ASSERT_MSG(queue.ccb_buffer.capacity() >= queue.ccb_buffer_offset + ccb.size(),
               "ccb copy buffer out of reserved space");

    queue.dcb_buffer.resize(
        std::max(queue.dcb_buffer.size(), queue.dcb_buffer_offset + dcb.size()));
    queue.ccb_buffer.resize(
        std::max(queue.ccb_buffer.size(), queue.ccb_buffer_offset + ccb.size()));

    const u32 prev_dcb_buffer_offset = queue.dcb_buffer_offset;
    const u32 prev_ccb_buffer_offset = queue.ccb_buffer_offset;
    if (!dcb.empty()) {
        std::memcpy(queue.dcb_buffer.data() + queue.dcb_buffer_offset, dcb.data(),
                    dcb.size_bytes());
        queue.dcb_buffer_offset += dcb.size();
        dcb = std::span<const u32>{queue.dcb_buffer.begin() + prev_dcb_buffer_offset,
                                   queue.dcb_buffer.begin() + queue.dcb_buffer_offset};
    }

    if (!ccb.empty()) {
        std::memcpy(queue.ccb_buffer.data() + queue.ccb_buffer_offset, ccb.data(),
                    ccb.size_bytes());
        queue.ccb_buffer_offset += ccb.size();
        ccb = std::span<const u32>{queue.ccb_buffer.begin() + prev_ccb_buffer_offset,
                                   queue.ccb_buffer.begin() + queue.ccb_buffer_offset};
    }

    return std::make_pair(dcb, ccb);
}

void Liverpool::SubmitGfx(std::span<const u32> dcb, std::span<const u32> ccb) {
    auto& queue = mapped_queues[GfxQueueId];

    if (EmulatorSettings.IsCopyGpuBuffers()) {
        std::tie(dcb, ccb) = CopyCmdBuffers(dcb, ccb);
    }

    // The copy for the draw preparation workers is made before taking the queue lock, which
    // the GPU thread needs to pick up work.
    auto* draw_prep = rasterizer ? &rasterizer->GetDrawPreparation() : nullptr;
    auto prep_submission = draw_prep ? draw_prep->Build(dcb) : nullptr;
    {
        // Numbering, enqueueing and queueing under one lock keep the three orders identical.
        std::scoped_lock lock{queue.m_access};
        if (gfx_submit_seq == NoSeq) {
            ++gfx_submit_seq;
        }
        const u64 seq = gfx_submit_seq++;
        if (draw_prep) {
            draw_prep->Enqueue(seq, std::move(prep_submission));
        }
        auto task = ProcessGraphics(dcb, ccb, seq);
        queue.submits.emplace(task.handle);
        if (SubmitDelay().count()) {
            queue.submit_times.push(std::chrono::steady_clock::now());
        }
    }

    std::scoped_lock lk{submit_mutex};
    ++num_submits;
    work_retired = false;
    submit_cv.notify_one();
}

void Liverpool::SubmitAsc(u32 gnm_vqid, std::span<const u32> acb) {
    ASSERT_MSG(gnm_vqid > 0 && gnm_vqid < NumTotalQueues, "Invalid virtual ASC queue index");
    auto& queue = mapped_queues[gnm_vqid];

    const auto vqid = gnm_vqid - 1;
    const auto& task = ProcessCompute(acb, vqid);
    {
        std::scoped_lock lock{queue.m_access};
        queue.submits.emplace(task.handle);
        if (SubmitDelay().count()) {
            queue.submit_times.push(std::chrono::steady_clock::now());
        }
    }

    std::scoped_lock lk{submit_mutex};
    num_mapped_queues = std::max(num_mapped_queues, gnm_vqid + 1);
    ++num_submits;
    work_retired = false;
    submit_cv.notify_one();
}

} // namespace AmdGpu
