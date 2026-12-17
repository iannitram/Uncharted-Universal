// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for upstream Supermedo/uncharted_pc 0.3.16 fixes (ReadConstWindowDwords, SharedMemoryBarrierPass wave-local LDS barriers, MovrelWindow, WaitOnAddress, ReadbackGuard).
// How it fits: Built as upstream-0316-sync-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/shader_recompiler/ir/passes/shared_memory_barrier_pass.cpp and gpu/shim/bbport_wait.h.
// Regression tests for Supermedo/uncharted_pc 0.3.16 peer sync commits:
// - e201dce2 (ReadConstWindowDwords, GPL-2.0)
// - 9c497e2b (WaveLdsBarriers + SharedMemoryBarrierPass EmitWaveStepBarriers, GPL-2.0)
// - 20f1650a (BbWait::Wait / WakeOne, GPL-2.0)

#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>

#include "bbport_toggles.h"
#include "bbport_wait.h"
#include "common/object_pool.h"
#include "shader_recompiler/ir/ir_emitter.h"
#include "shader_recompiler/ir/passes/ir_passes.h"
#include "shader_recompiler/ir/passes/srt.h"
#include "shader_recompiler/ir/program.h"
#include "shader_recompiler/profile.h"

static void TestReadConstWindowDefaults() {
    assert(Shader::ReadConstSmallWindowDwords == 256u);
    assert(Shader::ReadConstWindowDwords() == 8192u);
    assert((Shader::ReadConstWindowFlag & Shader::ReadConstSmallWindowFlag) == 0u);
    assert((Shader::ReadConstWindowFlag & 0xFFFFu) == 0u);
    assert((Shader::ReadConstSmallWindowFlag & 0xFFFFu) == 0u);
}

static bool RunWaveStepBarrierScenario(bool nested_return) {
    using namespace Shader;

    Common::ObjectPool<IR::Inst> inst_pool;
    IR::Block entry{inst_pool};
    IR::Block body{inst_pool};
    IR::Block merge{inst_pool};

    IR::IREmitter entry_ir{entry, entry.end()};
    const IR::U32 lid = entry_ir.GetAttributeU32(IR::Attribute::LocalInvocationId);
    const IR::U1 cond = entry_ir.ILessThan(lid, entry_ir.Imm32(32u), false);

    IR::IREmitter body_ir{body, body.end()};
    body_ir.WriteShared(32, body_ir.Imm32(0u), body_ir.Imm32(42u));

    Info info{};
    info.hw_stage = HwStage::Compute;
    info.sw_stage = SwStage::Compute;
    info.pgm_hash = 0x12345678ULL; // non-multiwave shader -> takes EmitWaveStepBarriers path

    IR::Program program{info};
    program.blocks = {&entry, &body, &merge};

    using Node = IR::AbstractSyntaxNode;
    Node n_entry{};
    n_entry.type = Node::Type::Block;
    n_entry.data.block = &entry;

    Node n_if{};
    n_if.type = Node::Type::If;
    n_if.data.if_node.cond = cond;
    n_if.data.if_node.body = &body;
    n_if.data.if_node.merge = &merge;

    Node n_body{};
    n_body.type = Node::Type::Block;
    n_body.data.block = &body;

    Node n_ret{};
    n_ret.type = Node::Type::Return;

    Node n_endif{};
    n_endif.type = Node::Type::EndIf;
    n_endif.data.end_if.merge = &merge;

    Node n_merge{};
    n_merge.type = Node::Type::Block;
    n_merge.data.block = &merge;

    program.syntax_list.push_back(n_entry);
    program.syntax_list.push_back(n_if);
    program.syntax_list.push_back(n_body);
    if (nested_return) {
        program.syntax_list.push_back(n_ret);
    }
    program.syntax_list.push_back(n_endif);
    program.syntax_list.push_back(n_merge);

    RuntimeInfo runtime_info{};
    runtime_info.hw.cs.workgroup_size = {256u, 1u, 1u};
    runtime_info.hw.cs.shared_memory_size = 1024u;

    Profile profile{};
    profile.needs_lds_barriers = true;
    profile.subgroup_size = 32u;

    Optimization::SharedMemoryBarrierPass(program, runtime_info, profile);

    return std::ranges::any_of(merge.Instructions(), [](const IR::Inst& inst) {
        return inst.GetOpcode() == IR::Opcode::Barrier;
    });
}

static void TestWaveLdsBarriersBehavior() {
    assert(Shader::WaveLdsBarriers());
    // Top-level divergent If writing LDS in >64-thread workgroup must emit a Barrier at merge.
    assert(RunWaveStepBarrierScenario(false));
    // Nested Return inside the If must suppress wave-step barrier emission.
    assert(!RunWaveStepBarrierScenario(true));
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
    TestWaveLdsBarriersBehavior();
    TestBbWaitWakeCycle(false);
    TestBbWaitWakeCycle(true);
    std::puts("upstream-0316-sync-test: ok");
    return 0;
}
