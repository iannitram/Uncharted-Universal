// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit tests for Liverpool::PendingFenceValue WaitRegMem shortcut (#891) and compute-ring AscLazyDrain/AscSkipGfxWaits (upstream 0.3.16 18b8e17b).
// How it fits: Built as pm4-wait-reg-mem-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/video_core/amdgpu/liverpool.cpp and gpu/shim/bbport_toggles.h.
// Unit tests for PM4CmdWaitRegMem::TestValue, Liverpool::PendingFenceValue, and
// ProcessGraphics / ProcessCompute WaitRegMem pending-fence shortcut (#885).

#define BB_LIVERPOOL_STANDALONE_TEST 1

#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <span>
#include <string_view>
#include <vector>

#include <boost/container/small_vector.hpp>
#include <fmt/core.h>
#include <magic_enum/magic_enum.hpp>

#include "bbport_toggles.h"
#include "common/types.h"
#include "video_core/amdgpu/cb_db_extent.h"

#ifdef __clang__
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wunused-variable"
#pragma clang diagnostic ignored "-Wsign-compare"
#endif
#include "video_core/amdgpu/regs.h"
#ifdef __clang__
#pragma clang diagnostic pop
#endif

#include "video_core/landing_gate.h"

namespace Core {
struct DebugStateStub {
    bool DumpingCurrentReg() const noexcept {
        return false;
    }
    void PushRegsDump(uintptr_t, uintptr_t, const AmdGpu::Regs&) {}
    void PushRegsDumpCompute(uintptr_t, uintptr_t, const AmdGpu::ComputeProgram&) {}
};
static DebugStateStub DebugState{};
} // namespace Core

using Core::DebugState;

namespace Platform {
enum class InterruptId : u32 {
    GfxFlip = 0,
    GfxEop = 1,
    GpuIdle = 2,
};
class IrqC {
public:
    static IrqC* Instance() noexcept {
        static IrqC instance;
        return &instance;
    }
    void Signal(InterruptId) noexcept {}
};
} // namespace Platform

namespace RenderDoc {
inline void StartCapture() {}
inline void EndCapture() {}
inline void TriggerCapture() {}
inline bool IsCapturing() {
    return false;
}
} // namespace RenderDoc

namespace VideoCore {
struct BufferCacheStub {
    void CheckStableBindings() {}
    void ReadMemory(VAddr, u64, bool = false, bool = false) {}
};
} // namespace VideoCore

namespace Vulkan {

struct PreparedDraw {
    u64 reg_checksum = 0;
};

struct DrawPreparation {
    void BeginSubmission(u64, const AmdGpu::Regs&, u64, const AmdGpu::ComputeProgram&) {}
    void EndSubmission() {}
    const PreparedDraw* NextDraw() const noexcept {
        return nullptr;
    }
    std::unique_ptr<int> Build(std::span<const u32>) {
        return nullptr;
    }
    void Enqueue(u64, std::unique_ptr<int>) {}
};

struct DrawPipe {
    static constexpr u32 ReasonCommands = 1;
    static constexpr u32 ReasonConstRam = 2;
    static constexpr u32 ReasonSubmissionEnd = 3;
    static constexpr u32 ReasonCompute = 4;
    static bool OnStageB() noexcept {
        return false;
    }
};

class Rasterizer {
public:
    u64 draw_pipe_head = 1;
    u64 draw_pipe_reached = 0;
    bool draw_pipe_idle = true;
    u32 drain_calls = 0;
    u32 reason_compute_drains = 0;
    u64 host_copies_issued = 0;
    u32 wait_host_copies_calls = 0;
    u32 wait_host_copies_up_to_calls = 0;
    u64 last_wait_host_copies_seq = 0;
    u32 run_in_order_calls = 0;
    bool run_in_order_returns = false;
    void (*on_drain)(Rasterizer*) = nullptr;

    u64 DrawPipeHead() const noexcept {
        return draw_pipe_head;
    }
    bool DrawPipeReached(u64 pos) const noexcept {
        return draw_pipe_reached >= pos;
    }
    bool DrawPipeIdle() const noexcept {
        return draw_pipe_idle;
    }
    void DrainDrawPipe(u32 reason) {
        ++drain_calls;
        if (reason == DrawPipe::ReasonCompute) {
            ++reason_compute_drains;
        }
        if (on_drain) {
            on_drain(this);
        }
    }
    void NotePendingGpuWrite(VAddr, u64) {}
    void OnSubmit() {}
    void RetireSubmission() {}
    void CheckConstants() {}
    void ProcessDownloadImages(bool = false) {}
    void ReadBackSmallWrittenBuffers() {}
    void OnGuestFlip() {}
    void Finish() {}
    u32 ReadDataFromGds(u32) {
        return 0;
    }
    void WaitDeferredSignals() {}
    void WaitHostCopies() {
        ++wait_host_copies_calls;
    }
    u64 HostCopiesIssued() const noexcept {
        return host_copies_issued;
    }
    void WaitHostCopiesUpTo(u64 seq) {
        ++wait_host_copies_up_to_calls;
        last_wait_host_copies_seq = seq;
    }
    void Flush() {}
    void Draw(bool, u32, const PreparedDraw* = nullptr) {}
    void DrawIndirect(bool, VAddr, u32, u32, u32 = 1, VAddr = 0, u32 = 0, u32 = 0) {}
    void DispatchDirect() {}
    void DispatchIndirect(VAddr, u32, u32) {}
    void CopyBuffer(VAddr, VAddr, u64, bool = false, bool = false) {}
    void FillBuffer(VAddr, u32, u32, bool = false) {}
    template <typename Fn>
    bool RunInOrder(Fn, const void*, size_t, u64 = 0) {
        ++run_in_order_calls;
        return run_in_order_returns;
    }
    template <typename Fn>
    void EnqueueDraw(Fn&&) {}
    void SignalAfterHostCopies(void*, u64, u32, void (*)(void*), void* = nullptr, u64 = 0,
                               bool = false) {}
    template <typename Fn>
    void SignalAfterHostCopies(void*, u64, u32, Fn&&, u64 = 0, bool = false) {}
    template <typename Fn>
    void SignalAfterHostCopies(Fn&&, u64 = 0, bool = false) {}
    void ScopeMarkerBegin(std::string_view, bool = false) {}
    void ScopeMarkerEnd(bool = false) {}
    void ScopedMarkerInsertColor(std::string_view, u32, bool = false) {}
    template <typename... Args>
    void ScopeMarker(std::string_view, Args&&...) {}
    DrawPreparation& GetDrawPreparation() noexcept {
        return draw_prep;
    }
    VideoCore::BufferCacheStub& GetBufferCache() noexcept {
        return buffer_cache;
    }

private:
    DrawPreparation draw_prep{};
    VideoCore::BufferCacheStub buffer_cache{};
};

} // namespace Vulkan

#ifdef __clang__
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wsign-compare"
#pragma clang diagnostic ignored "-Wunused-variable"
#pragma clang diagnostic ignored "-Wunused-parameter"
#endif
#define private public
#include "video_core/amdgpu/liverpool.h"
#undef private
#include "shadps4/video_core/amdgpu/liverpool.cpp"
#ifdef __clang__
#pragma clang diagnostic pop
#endif

namespace Libraries::Kernel {
s32 PS4_SYSV_ABI sceKernelIsNeoMode() {
    return 0;
}
u64 PS4_SYSV_ABI sceKernelGetTscFrequency() {
    return 1000000000ull;
}
u64 PS4_SYSV_ABI sceKernelReadTsc() {
    return 0;
}
} // namespace Libraries::Kernel

namespace Libraries::GnmDriver {
u32 PS4_SYSV_ABI sceGnmGetGpuCoreClockFrequency() {
    return 800000000u;
}
} // namespace Libraries::GnmDriver

namespace Common {
void SetCurrentThreadName(const char*) {}
} // namespace Common

namespace VideoCore {
void StartCapture() {}
void EndCapture() {}
namespace LandingGate {
u64 g_registered = 0;
u32 g_wait_calls = 0;
u64 g_last_wait = 0;
u64 Registered() {
    return g_registered;
}
u64 Pending() {
    return 0;
}
void Wait(u64 seq) {
    ++g_wait_calls;
    g_last_wait = seq;
}
} // namespace LandingGate
} // namespace VideoCore

namespace AmdGpu {
void Regs::SetDefaults() {
    reg_array.fill(0);
}
} // namespace AmdGpu

namespace BbWriteLog {
void Note(u64, const void*, u64, Source) {}
void NoteIntent(u64, const void*, u64, Source) {}
} // namespace BbWriteLog

namespace Core {
bool MemoryManager::TryWriteBacking(void* dst, const void* src, size_t size) {
    if (!dst || !src) {
        return false;
    }
    std::memcpy(dst, src, size);
    return true;
}
} // namespace Core

namespace {

AmdGpu::PM4CmdWaitRegMem MakeWaitRegMem(AmdGpu::PM4CmdWaitRegMem::Function fn,
                                        AmdGpu::PM4CmdWaitRegMem::MemSpace space, u32* addr,
                                        u32 ref, u32 mask) {
    alignas(AmdGpu::PM4CmdWaitRegMem) std::array<u8, sizeof(AmdGpu::PM4CmdWaitRegMem)> storage{};
    auto* cmd = reinterpret_cast<AmdGpu::PM4CmdWaitRegMem*>(storage.data());
    cmd->header.type.Assign(3);
    cmd->header.opcode.Assign(AmdGpu::PM4ItOpcode::WaitRegMem);
    cmd->header.count.Assign((sizeof(AmdGpu::PM4CmdWaitRegMem) / sizeof(u32)) - 2);
    cmd->raw = 0;
    cmd->function.Assign(fn);
    cmd->mem_space.Assign(space);
    const uintptr_t p = reinterpret_cast<uintptr_t>(addr);
    cmd->poll_addr_lo_raw = static_cast<u32>(p & 0xFFFFFFFFu);
    cmd->poll_addr_hi = static_cast<u32>(p >> 32);
    cmd->ref = ref;
    cmd->mask = mask;
    cmd->poll_interval = 10;
    return *cmd;
}

void TestWaitRegMemTestValue() {
    using Fn = AmdGpu::PM4CmdWaitRegMem::Function;
    using Space = AmdGpu::PM4CmdWaitRegMem::MemSpace;
    u32 dummy = 0;

    {
        auto cmd = MakeWaitRegMem(Fn::Always, Space::Memory, &dummy, 0, 0);
        assert(cmd.TestValue(0));
        assert(cmd.TestValue(0xFFFFFFFFu));
    }
    {
        auto cmd = MakeWaitRegMem(Fn::Equal, Space::Memory, &dummy, 0x12u, 0xFFu);
        assert(cmd.TestValue(0xAB12u));
        assert(!cmd.TestValue(0xAB13u));
    }
    {
        auto cmd = MakeWaitRegMem(Fn::NotEqual, Space::Memory, &dummy, 0x12u, 0xFFu);
        assert(!cmd.TestValue(0xAB12u));
        assert(cmd.TestValue(0xAB13u));
    }
    {
        auto cmd = MakeWaitRegMem(Fn::LessThan, Space::Memory, &dummy, 10u, 0xFFFFFFFFu);
        assert(cmd.TestValue(9u));
        assert(!cmd.TestValue(10u));
        assert(!cmd.TestValue(11u));
    }
    {
        auto cmd = MakeWaitRegMem(Fn::LessThanEqual, Space::Memory, &dummy, 10u, 0xFFFFFFFFu);
        assert(cmd.TestValue(9u));
        assert(cmd.TestValue(10u));
        assert(!cmd.TestValue(11u));
    }
    {
        auto cmd = MakeWaitRegMem(Fn::GreaterThanEqual, Space::Memory, &dummy, 10u, 0xFFFFFFFFu);
        assert(!cmd.TestValue(9u));
        assert(cmd.TestValue(10u));
        assert(cmd.TestValue(11u));
    }
    {
        auto cmd = MakeWaitRegMem(Fn::GreaterThan, Space::Memory, &dummy, 10u, 0xFFFFFFFFu);
        assert(!cmd.TestValue(9u));
        assert(!cmd.TestValue(10u));
        assert(cmd.TestValue(11u));
    }
}

void TestPendingFenceValueAndComputeShortcut() {
    using Fn = AmdGpu::PM4CmdWaitRegMem::Function;
    using Space = AmdGpu::PM4CmdWaitRegMem::MemSpace;

    AmdGpu::Liverpool liverpool{};
    Vulkan::Rasterizer rasterizer{};
    liverpool.BindRasterizer(&rasterizer);

    alignas(8) u32 label = 0;
    const VAddr label_addr = reinterpret_cast<VAddr>(&label);

    // 1. NotePendingWrite records a pending fence; PendingFenceValue returns latest pending value.
    std::array<u32, 6> wd_words{};
    auto* wd = reinterpret_cast<AmdGpu::PM4CmdWriteData*>(wd_words.data());
    wd->header.type.Assign(3);
    wd->header.opcode.Assign(AmdGpu::PM4ItOpcode::WriteData);
    wd->header.count.Assign(4);
    wd->Address(label_addr);
    wd_words[4] = 0x42u;
    rasterizer.draw_pipe_head = 5;
    liverpool.NotePendingWrite(*wd, sizeof(u32));

    u32 val = 0;
    assert(liverpool.PendingFenceValue(label_addr, val));
    assert(val == 0x42u);

    // 2. ProcessCompute WaitRegMem is satisfied immediately by PendingFenceValue without yielding.
    u32 ring_read_ptr = 0;
    AmdGpu::Liverpool::AscQueueInfo qinfo{};
    qinfo.read_addr = &ring_read_ptr;
    qinfo.ring_size_dw = 1024;
    const auto qid = liverpool.asc_queues.insert(qinfo);
    const auto wait_cmd = MakeWaitRegMem(Fn::Equal, Space::Memory, &label, 0x42u, 0xFFFFFFFFu);
    std::array<u32, sizeof(wait_cmd) / sizeof(u32)> acb{};
    std::memcpy(acb.data(), &wait_cmd, sizeof(wait_cmd));

    auto task = liverpool.ProcessCompute<false>(acb, qid.index);
    task.handle.resume();
    assert(task.handle.done());
    task.handle.destroy();
    assert(rasterizer.drain_calls == 0);

    // 3. When PendingFenceWaits is disabled, ProcessCompute must NOT take the shortcut:
    //    it drains the draw pipe (which simulates writing the label) and completes.
    runtime_disabled_optimizations |= BbToggle::PendingFenceWaits;
    rasterizer.draw_pipe_idle = false;
    static u32* s_target_label = nullptr;
    s_target_label = &label;
    rasterizer.on_drain = [](Vulkan::Rasterizer* r) {
        *s_target_label = 0x42u;
        r->draw_pipe_idle = true;
    };

    auto task_disabled = liverpool.ProcessCompute<false>(acb, qid.index);
    task_disabled.handle.resume();
    assert(task_disabled.handle.done());
    task_disabled.handle.destroy();
    assert(rasterizer.drain_calls >= 1);

    runtime_disabled_optimizations &= ~BbToggle::PendingFenceWaits;
    rasterizer.on_drain = nullptr;
}

} // namespace

void TestAscLazyDrainAndSkipGfxWaits() {
    AmdGpu::Liverpool liverpool{};
    Vulkan::Rasterizer rasterizer{};
    liverpool.BindRasterizer(&rasterizer);

    u32 ring_read_ptr = 0;
    AmdGpu::Liverpool::AscQueueInfo qinfo{};
    qinfo.read_addr = &ring_read_ptr;
    qinfo.ring_size_dw = 1024;
    const auto qid = liverpool.asc_queues.insert(qinfo);

    alignas(8) u32 fence_mem = 0;
    const VAddr fence_addr = reinterpret_cast<VAddr>(&fence_mem);

    auto make_release_mem = [fence_addr](u32 value) {
        alignas(AmdGpu::PM4CmdReleaseMem) std::array<u8, sizeof(AmdGpu::PM4CmdReleaseMem)> raw{};
        auto* cmd = reinterpret_cast<AmdGpu::PM4CmdReleaseMem*>(raw.data());
        cmd->header = AmdGpu::PM4Type3Header(AmdGpu::PM4ItOpcode::ReleaseMem, 5);
        cmd->data_sel.Assign(AmdGpu::DataSelect::Data32Low);
        cmd->int_sel.Assign(AmdGpu::InterruptSelect::None);
        cmd->address_lo = static_cast<u32>(fence_addr & 0xFFFF'FFFFu);
        cmd->address_hi = static_cast<u32>(fence_addr >> 32);
        cmd->data_lo = value;
        return raw;
    };

    auto run_packet = [&](const void* pkt, size_t bytes) {
        std::vector<u32> acb(bytes / sizeof(u32));
        std::memcpy(acb.data(), pkt, bytes);
        auto task = liverpool.ProcessCompute<false>(acb, qid.index);
        task.handle.resume();
        assert(task.handle.done());
        task.handle.destroy();
    };

    // (a) Default AscLazyDrain + AscSkipGfxWaits ON: ReleaseMem and WriteData on a compute ring
    //     go to RunInOrder without draining the draw pipe (ReasonCompute drain count stays 0).
    runtime_disabled_optimizations2 = 0;
    rasterizer.run_in_order_returns = true;
    const auto rel_cmd = make_release_mem(0x11u);
    run_packet(&rel_cmd, sizeof(rel_cmd));
    assert(rasterizer.drain_calls == 0);
    assert(rasterizer.reason_compute_drains == 0);
    assert(rasterizer.run_in_order_calls == 1);

    std::array<u32, 6> wd_words{};
    auto* wd = reinterpret_cast<AmdGpu::PM4CmdWriteData*>(wd_words.data());
    wd->header.type.Assign(3);
    wd->header.opcode.Assign(AmdGpu::PM4ItOpcode::WriteData);
    wd->header.count.Assign(4);
    wd->dst_sel.Assign(5);
    wd->Address(fence_addr);
    wd_words[4] = 0x22u;
    run_packet(wd_words.data(), wd_words.size() * sizeof(u32));
    assert(rasterizer.drain_calls == 0);
    assert(rasterizer.reason_compute_drains == 0);
    assert(rasterizer.run_in_order_calls == 2);

    // (b) Disable AscLazyDrain while keeping AscSkipGfxWaits ON: ProcessCompute drains eagerly
    //     with ReasonCompute and waits only for this ring's own host copy & landing marks.
    runtime_disabled_optimizations2 = BbToggle::AscLazyDrain;
    rasterizer.run_in_order_returns = false;
    VideoCore::LandingGate::g_registered = 0;
    VideoCore::LandingGate::g_wait_calls = 0;
    VideoCore::LandingGate::g_last_wait = 0;
    rasterizer.on_drain = [](Vulkan::Rasterizer* r) {
        r->host_copies_issued = 7;
        VideoCore::LandingGate::g_registered = 3;
    };
    const auto rel_skip = make_release_mem(0x33u);
    run_packet(&rel_skip, sizeof(rel_skip));
    assert(rasterizer.reason_compute_drains >= 1);
    assert(rasterizer.wait_host_copies_up_to_calls == 1);
    assert(rasterizer.last_wait_host_copies_seq == 7);
    assert(rasterizer.wait_host_copies_calls == 0);
    assert(VideoCore::LandingGate::g_wait_calls == 1);
    assert(VideoCore::LandingGate::g_last_wait == 3);
    assert(fence_mem == 0x33u);

    // (c) Disable both AscLazyDrain and AscSkipGfxWaits: restores full WaitHostCopies().
    runtime_disabled_optimizations2 = BbToggle::AscLazyDrain | BbToggle::AscSkipGfxWaits;
    rasterizer.wait_host_copies_calls = 0;
    rasterizer.wait_host_copies_up_to_calls = 0;
    const auto rel_full = make_release_mem(0x44u);
    run_packet(&rel_full, sizeof(rel_full));
    assert(rasterizer.wait_host_copies_calls == 1);
    assert(rasterizer.wait_host_copies_up_to_calls == 0);
    assert(fence_mem == 0x44u);

    runtime_disabled_optimizations2 = 0;
    rasterizer.on_drain = nullptr;
    VideoCore::LandingGate::g_registered = 0;
    VideoCore::LandingGate::g_wait_calls = 0;
    VideoCore::LandingGate::g_last_wait = 0;
}

int main() {
    TestWaitRegMemTestValue();
    TestPendingFenceValueAndComputeShortcut();
    TestAscLazyDrainAndSkipGfxWaits();
    std::printf("test_pm4_wait_reg_mem: all checks passed\n");
    return 0;
}
