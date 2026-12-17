// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later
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

#include <fmt/core.h>

#include "bbport_toggles.h"
#include "common/types.h"
#include "video_core/amdgpu/cb_db_extent.h"
#include "video_core/amdgpu/regs.h"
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
};
} // namespace VideoCore

namespace Vulkan {

struct PreparedDraw {
    u64 reg_checksum = 0;
};

struct DrawPreparation {
    struct Submission {
        u64 seq = 0;
    };
    const Submission* Find(u64) const noexcept {
        return nullptr;
    }
    const PreparedDraw* TakeDraw(const Submission*, u32, u64) const noexcept {
        return nullptr;
    }
};

struct DrawPipe {
    static constexpr u32 ReasonCommands = 1;
    static constexpr u32 ReasonConstRam = 2;
    static constexpr u32 ReasonSubmissionEnd = 3;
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
    void DrainDrawPipe(u32) {
        ++drain_calls;
        if (on_drain) {
            on_drain(this);
        }
    }
    void NotePendingGpuWrite(VAddr, u64) {}
    void OnSubmit() {}
    void RetireSubmission() {}
    void CheckConstants() {}
    void ProcessDownloadImages() {}
    void WaitDeferredSignals() {}
    void WaitHostCopies() {}
    void Flush() {}
    void Draw(bool, u32, const PreparedDraw* = nullptr) {}
    void DrawIndirect(bool, VAddr, u32, u32, u32 = 1, VAddr = 0, u32 = 0) {}
    void DispatchDirect() {}
    void DispatchIndirect(VAddr, u32, u32) {}
    void CopyBuffer(VAddr, VAddr, u64, bool = false, bool = false) {}
    void FillBuffer(VAddr, u32, u32, bool = false) {}
    template <typename Fn>
    bool RunInOrder(Fn, const void*, size_t, bool = false) {
        return false;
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

// Stub out BbStats::fence_write_pos and FenceWrittenSince before including liverpool.cpp if needed
#include "shadps4/video_core/amdgpu/liverpool.cpp"

namespace {

AmdGpu::PM4CmdWaitRegMem MakeWaitRegMem(AmdGpu::PM4CmdWaitRegMem::Function fn,
                                        AmdGpu::PM4CmdWaitRegMem::MemSpace space, u32* addr,
                                        u32 ref, u32 mask) {
    AmdGpu::PM4CmdWaitRegMem cmd{};
    cmd.header.type = 3;
    cmd.header.opcode = AmdGpu::PM4ItOpcode::WaitRegMem;
    cmd.header.count = (sizeof(AmdGpu::PM4CmdWaitRegMem) / sizeof(u32)) - 2;
    cmd.raw = 0;
    cmd.function = fn;
    cmd.mem_space = space;
    const uintptr_t p = reinterpret_cast<uintptr_t>(addr);
    cmd.poll_addr_lo_raw = static_cast<u32>(p & 0xFFFFFFFFu);
    cmd.poll_addr_hi = static_cast<u32>(p >> 32);
    cmd.ref = ref;
    cmd.mask = mask;
    cmd.poll_interval = 10;
    return cmd;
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
    liverpool.rasterizer = &rasterizer;

    alignas(8) u32 label = 0;
    const VAddr label_addr = reinterpret_cast<VAddr>(&label);

    // 1. NotePendingWrite records a pending fence; PendingFenceValue returns latest pending value.
    std::array<u32, 6> wd_words{};
    auto* wd = reinterpret_cast<AmdGpu::PM4CmdWriteData*>(wd_words.data());
    wd->header.type = 3;
    wd->header.opcode = AmdGpu::PM4ItOpcode::WriteData;
    wd->header.count = 4;
    wd->Address(label_addr);
    wd_words[4] = 0x42u;
    rasterizer.draw_pipe_head = 5;
    liverpool.NotePendingWrite(*wd, sizeof(u32));

    u32 val = 0;
    assert(liverpool.PendingFenceValue(label_addr, val));
    assert(val == 0x42u);

    // 2. ProcessCompute WaitRegMem is satisfied immediately by PendingFenceValue without yielding.
    const auto wait_cmd = MakeWaitRegMem(Fn::Equal, Space::Memory, &label, 0x42u, 0xFFFFFFFFu);
    std::array<u32, sizeof(wait_cmd) / sizeof(u32)> acb{};
    std::memcpy(acb.data(), &wait_cmd, sizeof(wait_cmd));

    auto task = liverpool.ProcessCompute<false>(acb, 0);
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

    auto task_disabled = liverpool.ProcessCompute<false>(acb, 0);
    assert(task_disabled.handle.done());
    task_disabled.handle.destroy();
    assert(rasterizer.drain_calls >= 1);

    runtime_disabled_optimizations &= ~BbToggle::PendingFenceWaits;
    rasterizer.on_drain = nullptr;
}

} // namespace

int main() {
    TestWaitRegMemTestValue();
    TestPendingFenceValueAndComputeShortcut();
    std::printf("test_pm4_wait_reg_mem: all checks passed\n");
    return 0;
}
