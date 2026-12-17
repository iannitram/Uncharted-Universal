// SPDX-License-Identifier: GPL-2.0-only
// Regression tests for Supermedo/uncharted_pc 0.3.16 peer sync commits:
// - e201dce2 (ReadConstWindowDwords, GPL-2.0)
// - 9c497e2b (WaveLdsBarriers, GPL-2.0)
// - 20f1650a (BbWait::Wait / WakeOne, GPL-2.0)

#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>

#include "bbport_toggles.h"
#include "bbport_wait.h"
#include "shader_recompiler/ir/passes/ir_passes.h"
#include "shader_recompiler/ir/passes/srt.h"

static void TestReadConstWindowDefaults() {
    assert(Shader::ReadConstSmallWindowDwords == 256u);
    assert(Shader::ReadConstWindowDwords() == 8192u);
    assert((Shader::ReadConstWindowFlag & Shader::ReadConstSmallWindowFlag) == 0u);
    assert((Shader::ReadConstWindowFlag & 0xFFFFu) == 0u);
    assert((Shader::ReadConstSmallWindowFlag & 0xFFFFu) == 0u);
}

static void TestWaveLdsBarriersDefault() {
    assert(Shader::WaveLdsBarriers());
}

static void TestBbWaitWakeCycle(bool disable_sleeping_waits) {
    const std::uint64_t saved =
        __atomic_load_n(&runtime_disabled_optimizations, __ATOMIC_RELAXED);
    const std::uint64_t next = disable_sleeping_waits
                                   ? (saved | BbToggle::SleepingWaits)
                                   : (saved & ~BbToggle::SleepingWaits);
    __atomic_store_n(&runtime_disabled_optimizations, next, __ATOMIC_RELAXED);

    std::atomic<std::uint32_t> gate{0};
    std::atomic<bool> woke{false};

    std::thread waiter([&] {
        while (gate.load(std::memory_order_acquire) == 0) {
            BbWait::Wait(gate, 0u);
        }
        woke.store(true, std::memory_order_release);
    });

    gate.store(1u, std::memory_order_release);
    BbWait::WakeOne(gate);
    waiter.join();
    assert(woke.load(std::memory_order_acquire));

    __atomic_store_n(&runtime_disabled_optimizations, saved, __ATOMIC_RELAXED);
}

int main() {
    assert(BbToggle::SleepingWaits == (1ull << 62));
    TestReadConstWindowDefaults();
    TestWaveLdsBarriersDefault();
    TestBbWaitWakeCycle(false);
    TestBbWaitWakeCycle(true);
    std::puts("upstream-0316-sync-test: ok");
    return 0;
}
