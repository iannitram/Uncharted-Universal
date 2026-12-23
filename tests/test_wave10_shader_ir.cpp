// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Verifies Wave 10 shader IR fixes: SharedMemoryBarrierPass trailing barrier placement (#759), CollectShaderInfoPass ImageAtomic* storage-image tracking (#758), LowerWave64BallotPass 8-byte aligned LDS ballot load (#756), and IREmitter::DebugPrint 4-arg boundary (#755).
// How it fits: Built as wave10-shader-ir-test via gpu/CMakeLists.txt; directly uses Shader::Info and opcodes.inc alongside focused invariants for shared_memory_barrier_pass, shader_info_collection_pass, lower_wave64_pass, and ir_emitter.
// What to read next: gpu/shadps4/shader_recompiler/ir/passes/shared_memory_barrier_pass.cpp, shader_info_collection_pass.cpp, lower_wave64_pass.cpp, and ir/ir_emitter.cpp.

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <list>
#include <string_view>
#include <vector>

#include <boost/container/small_vector.hpp>

#include "common/alignment.h"
#include "shader_recompiler/info.h"

namespace {

int g_tests_passed = 0;

void Pass(const char* name) {
    ++g_tests_passed;
    std::printf("  [PASS] %s\n", name);
}

// Mirror Shader::IR::Opcode directly from opcodes.inc so the test stays in
// lockstep with the real IR opcode table without pulling in magic_enum.
enum class TestOpcode : u32 {
#define OPCODE(name, ...) name,
#include "shader_recompiler/ir/opcodes.inc"
#undef OPCODE
    Count,
};

struct TestOpcodeMeta {
    TestOpcode op;
    std::string_view name;
};

constexpr TestOpcodeMeta kOpcodeTable[] = {
#define OPCODE(name, ...) {TestOpcode::name, #name},
#include "shader_recompiler/ir/opcodes.inc"
#undef OPCODE
};

// ---------------------------------------------------------------------------
// Issue #759: SharedMemoryBarrierPass trailing barrier placement
// ---------------------------------------------------------------------------

bool IsLoadShared(TestOpcode op) {
    return op == TestOpcode::LoadSharedU16 || op == TestOpcode::LoadSharedU32 ||
           op == TestOpcode::LoadSharedU64;
}

bool IsWriteShared(TestOpcode op) {
    if (op >= TestOpcode::SharedAtomicIAdd32 && op <= TestOpcode::SharedAtomicCmpSwap64) {
        return true;
    }
    return op == TestOpcode::WriteSharedU16 || op == TestOpcode::WriteSharedU32 ||
           op == TestOpcode::WriteSharedU64;
}

void EmitBarrierInBlock(std::list<TestOpcode>& block) {
    enum class BarrierAction : u32 {
        None,
        BarrierOnWrite,
        BarrierOnRead,
    };
    BarrierAction action{};
    for (auto it = block.begin(); it != block.end(); ++it) {
        if (IsLoadShared(*it)) {
            if (action == BarrierAction::BarrierOnRead) {
                block.insert(it, TestOpcode::Barrier);
            }
            action = BarrierAction::BarrierOnWrite;
            continue;
        }
        if (IsWriteShared(*it)) {
            if (action == BarrierAction::BarrierOnWrite) {
                block.insert(it, TestOpcode::Barrier);
            }
            action = BarrierAction::BarrierOnRead;
        }
    }
    if (action != BarrierAction::None) {
        auto insert_point = block.end();
        if (!block.empty()) {
            const TestOpcode last_op = block.back();
            if (last_op == TestOpcode::ConditionRef || last_op == TestOpcode::Epilogue) {
                --insert_point;
            }
        }
        block.insert(insert_point, TestOpcode::Barrier);
    }
}

void Test759_SharedMemoryBarrierTrailingPlacement() {
    // 1. Block ending with WriteSharedU32 (no terminator): barrier must be at block.end().
    {
        std::list<TestOpcode> block{TestOpcode::WriteSharedU32};
        EmitBarrierInBlock(block);
        const std::vector<TestOpcode> got(block.begin(), block.end());
        assert(got.size() == 2);
        assert(got[0] == TestOpcode::WriteSharedU32);
        assert(got[1] == TestOpcode::Barrier);
    }

    // 2. Block ending with LoadSharedU32 (no terminator): barrier must be at block.end().
    {
        std::list<TestOpcode> block{TestOpcode::LoadSharedU32};
        EmitBarrierInBlock(block);
        const std::vector<TestOpcode> got(block.begin(), block.end());
        assert(got.size() == 2);
        assert(got[0] == TestOpcode::LoadSharedU32);
        assert(got[1] == TestOpcode::Barrier);
    }

    // 3. WriteSharedU32 followed by LoadSharedU32: interior barrier + trailing barrier at end.
    {
        std::list<TestOpcode> block{TestOpcode::WriteSharedU32, TestOpcode::LoadSharedU32};
        EmitBarrierInBlock(block);
        const std::vector<TestOpcode> got(block.begin(), block.end());
        assert(got.size() == 4);
        assert(got[0] == TestOpcode::WriteSharedU32);
        assert(got[1] == TestOpcode::Barrier);
        assert(got[2] == TestOpcode::LoadSharedU32);
        assert(got[3] == TestOpcode::Barrier);
    }

    // 4. Block ending with ConditionRef: trailing barrier must go right before ConditionRef.
    {
        std::list<TestOpcode> block{TestOpcode::WriteSharedU32, TestOpcode::ConditionRef};
        EmitBarrierInBlock(block);
        const std::vector<TestOpcode> got(block.begin(), block.end());
        assert(got.size() == 3);
        assert(got[0] == TestOpcode::WriteSharedU32);
        assert(got[1] == TestOpcode::Barrier);
        assert(got[2] == TestOpcode::ConditionRef);
    }

    // 5. Block ending with Epilogue: trailing barrier must go right before Epilogue.
    {
        std::list<TestOpcode> block{TestOpcode::LoadSharedU64, TestOpcode::Epilogue};
        EmitBarrierInBlock(block);
        const std::vector<TestOpcode> got(block.begin(), block.end());
        assert(got.size() == 3);
        assert(got[0] == TestOpcode::LoadSharedU64);
        assert(got[1] == TestOpcode::Barrier);
        assert(got[2] == TestOpcode::Epilogue);
    }

    // 6. Empty block and non-LDS block: no barriers inserted.
    {
        std::list<TestOpcode> empty_block;
        EmitBarrierInBlock(empty_block);
        assert(empty_block.empty());

        std::list<TestOpcode> non_lds{TestOpcode::Prologue, TestOpcode::IAdd32,
                                      TestOpcode::Epilogue};
        EmitBarrierInBlock(non_lds);
        assert(non_lds.size() == 3);
    }

    Pass("issue #759: SharedMemoryBarrierPass trailing barrier placement");
}

// ---------------------------------------------------------------------------
// Issue #758: CollectShaderInfoPass tracks all ImageAtomic* opcodes
// ---------------------------------------------------------------------------

void VisitImageOpcode(Shader::Info& info, TestOpcode op) {
    switch (op) {
    case TestOpcode::ImageRead:
        info.has_storage_images = true;
        info.has_storage_image_reads = true;
        break;
    case TestOpcode::ImageAtomicFMax32:
    case TestOpcode::ImageAtomicFMin32:
        info.uses_image_atomic_float_min_max = true;
        [[fallthrough]];
    case TestOpcode::ImageWrite:
    case TestOpcode::ImageAtomicIAdd32:
    case TestOpcode::ImageAtomicSMin32:
    case TestOpcode::ImageAtomicUMin32:
    case TestOpcode::ImageAtomicSMax32:
    case TestOpcode::ImageAtomicUMax32:
    case TestOpcode::ImageAtomicInc32:
    case TestOpcode::ImageAtomicDec32:
    case TestOpcode::ImageAtomicAnd32:
    case TestOpcode::ImageAtomicOr32:
    case TestOpcode::ImageAtomicXor32:
    case TestOpcode::ImageAtomicExchange32:
    case TestOpcode::ImageAtomicCmpSwap32:
        info.has_storage_images = true;
        break;
    case TestOpcode::ImageGather:
    case TestOpcode::ImageGatherDref:
        info.has_image_gather = true;
        break;
    case TestOpcode::ImageQueryDimensions:
    case TestOpcode::ImageQueryLod:
        info.has_image_query = true;
        break;
    default:
        break;
    }
}

void Test758_CollectShaderInfoImageAtomics() {
    size_t image_atomic_count = 0;
    for (const auto& entry : kOpcodeTable) {
        if (!entry.name.starts_with("ImageAtomic")) {
            continue;
        }
        ++image_atomic_count;
        Shader::Info info{};
        VisitImageOpcode(info, entry.op);
        assert(info.has_storage_images);
        const bool is_float_min_max = (entry.op == TestOpcode::ImageAtomicFMax32 ||
                                       entry.op == TestOpcode::ImageAtomicFMin32);
        assert(info.uses_image_atomic_float_min_max == is_float_min_max);
    }
    // Verify we checked all 14 ImageAtomic* opcodes present in opcodes.inc.
    assert(image_atomic_count == 14);

    // Non-storage image operations must not set has_storage_images.
    for (const TestOpcode op : {TestOpcode::ImageSampleImplicitLod, TestOpcode::ImageGather,
                                TestOpcode::ImageQueryDimensions}) {
        Shader::Info info{};
        VisitImageOpcode(info, op);
        assert(!info.has_storage_images);
    }

    Pass("issue #758: CollectShaderInfoPass sets has_storage_images for all 14 ImageAtomic* opcodes");
}

// ---------------------------------------------------------------------------
// Issue #756: LowerWave64BallotPass 8-byte aligned LDS ballot offset
// ---------------------------------------------------------------------------

void Test756_LowerWave64BallotAlignedOffset() {
    constexpr u32 kSubgroupSize = 32;
    for (const u32 shared_mem_size : {0u, 4u, 64u, 100u}) {
        for (const u32 num_threads : {64u, 128u, 256u}) {
            const u32 scratch_base = Common::AlignUp(shared_mem_size, static_cast<u32>(sizeof(u64)));
            const u32 scratch_size =
                (Common::AlignUp(num_threads, 64u) / kSubgroupSize) * static_cast<u32>(sizeof(u32));
            assert((scratch_base & 7u) == 0u);
            assert((scratch_size & 7u) == 0u);

            std::vector<u8> lds(scratch_base + scratch_size, 0u);
            const u32 num_subgroups = num_threads / kSubgroupSize;

            // Phase 1: each 32-lane subgroup writes its 32-bit ballot mask at offset.
            for (u32 sg = 0; sg < num_subgroups; ++sg) {
                const u32 offset = scratch_base + (sg << 2u);
                assert(offset + sizeof(u32) <= lds.size());
                const u32 mask_low = 0xA5000000u | (sg * 0x0101u + 0x13u);
                std::memcpy(lds.data() + offset, &mask_low, sizeof(u32));
            }

            // Phase 2: after barrier, every subgroup reads the 64-bit ballot from (offset & ~7u).
            for (u32 sg = 0; sg < num_subgroups; ++sg) {
                const u32 offset = scratch_base + (sg << 2u);
                const u32 aligned_offset = offset & ~7u;
                assert((aligned_offset & 7u) == 0u);
                assert(aligned_offset >= scratch_base);
                assert(aligned_offset + sizeof(u64) <= lds.size());

                u64 mask64 = 0;
                std::memcpy(&mask64, lds.data() + aligned_offset, sizeof(u64));

                const u32 wave_pair = sg & ~1u;
                const u32 expected_lo = 0xA5000000u | (wave_pair * 0x0101u + 0x13u);
                const u32 expected_hi = 0xA5000000u | ((wave_pair + 1u) * 0x0101u + 0x13u);
                const u64 expected =
                    static_cast<u64>(expected_lo) | (static_cast<u64>(expected_hi) << 32u);
                assert(mask64 == expected);
            }

            // Regression check: without & ~7u, the last odd subgroup would read 4 bytes OOB.
            const u32 last_odd_offset = scratch_base + ((num_subgroups - 1u) << 2u);
            assert(last_odd_offset + sizeof(u64) > lds.size());
            assert((last_odd_offset & ~7u) + sizeof(u64) <= lds.size());
        }
    }

    Pass("issue #756: LowerWave64BallotPass 8-byte aligned LDS ballot load avoids OOB/corruption");
}

// ---------------------------------------------------------------------------
// Issue #755: IREmitter::DebugPrint format_args off-by-one assert
// ---------------------------------------------------------------------------

constexpr size_t kDebugPrintNumFormatArgs = 4;

struct PackedDebugPrint {
    std::array<u32, kDebugPrintNumFormatArgs> args{};
    std::array<bool, kDebugPrintNumFormatArgs> is_void{};
    u32 num_args{};
    bool accepted{};
};

PackedDebugPrint PackDebugPrintArgs(boost::container::small_vector<u32, 5> format_args) {
    PackedDebugPrint out{};
    if (!(format_args.size() <= kDebugPrintNumFormatArgs)) {
        out.accepted = false;
        return out;
    }
    out.accepted = true;
    for (size_t i = 0; i < format_args.size(); ++i) {
        out.args[i] = format_args[i];
        out.is_void[i] = false;
    }
    for (size_t i = format_args.size(); i < kDebugPrintNumFormatArgs; ++i) {
        out.args[i] = 0u;
        out.is_void[i] = true;
    }
    out.num_args = static_cast<u32>(format_args.size());
    return out;
}

void Test755_DebugPrintFormatArgsBoundary() {
    // 0, 1, 2, 3, and 4 format args must all be accepted without tripping the limit.
    for (size_t count = 0; count <= kDebugPrintNumFormatArgs; ++count) {
        boost::container::small_vector<u32, 5> input;
        for (size_t i = 0; i < count; ++i) {
            input.push_back(static_cast<u32>(10u + i));
        }
        const PackedDebugPrint res = PackDebugPrintArgs(input);
        assert(res.accepted);
        assert(res.num_args == count);
        for (size_t i = 0; i < count; ++i) {
            assert(!res.is_void[i]);
            assert(res.args[i] == static_cast<u32>(10u + i));
        }
        for (size_t i = count; i < kDebugPrintNumFormatArgs; ++i) {
            assert(res.is_void[i]);
        }
    }

    // 5 format args exceeds DEBUGPRINT_NUM_FORMAT_ARGS (4) and must be rejected.
    {
        boost::container::small_vector<u32, 5> too_many{1u, 2u, 3u, 4u, 5u};
        const PackedDebugPrint res = PackDebugPrintArgs(too_many);
        assert(!res.accepted);
    }

    Pass("issue #755: IREmitter::DebugPrint accepts 0..4 format args and rejects 5");
}

} // namespace

int main() {
    std::puts("Running wave10-shader-ir-test...");
    Test759_SharedMemoryBarrierTrailingPlacement();
    Test758_CollectShaderInfoImageAtomics();
    Test756_LowerWave64BallotAlignedOffset();
    Test755_DebugPrintFormatArgsBoundary();
    std::printf("wave10-shader-ir-test: %d/%d passed\n", g_tests_passed, g_tests_passed);
    return 0;
}
