# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 12 Track 1 shader recompiler & SPIR-V backend fixes (#749, #748, #738, #737).
# How it fits: Discovered by python3 -m unittest discover -s tests; guards scalar_memory.cpp, scalar_alu.cpp, inverse_ballot_elimination_pass.cpp, emit_spirv_context_get_set.cpp, and emit_spirv.cpp.
# What to read next: gpu/shadps4/shader_recompiler/frontend/translate/scalar_memory.cpp, gpu/shadps4/shader_recompiler/frontend/translate/scalar_alu.cpp, gpu/shadps4/shader_recompiler/ir/passes/inverse_ballot_elimination_pass.cpp, gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv_context_get_set.cpp, and gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv.cpp.
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECOMPILER_DIR = ROOT / "gpu" / "shadps4" / "shader_recompiler"
TRANSLATE_DIR = RECOMPILER_DIR / "frontend" / "translate"
FRONTEND_DIR = RECOMPILER_DIR / "frontend"
PASSES_DIR = RECOMPILER_DIR / "ir" / "passes"
SPIRV_DIR = RECOMPILER_DIR / "backend" / "spirv"


def extract_function_body(source: str, signature: str) -> str:
    start = source.index(signature)
    brace_start = source.index("{", start)
    depth = 0
    for idx in range(brace_start, len(source)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace_start : idx + 1]
    raise AssertionError(f"Unmatched braces for {signature}")


class TestSmrdOffsetHandling749(unittest.TestCase):
    def setUp(self):
        self.src = (TRANSLATE_DIR / "scalar_memory.cpp").read_text(encoding="utf-8")
        self.decode_src = (FRONTEND_DIR / "decode.cpp").read_text(encoding="utf-8")

    def test_s_load_dword_shifts_literal_and_uses_get_src(self):
        body = extract_function_body(
            self.src, "void Translator::S_LOAD_DWORD(int num_dwords, const GcnInst& inst)"
        )
        self.assertIn(
            "return ir.Imm32(inst.src[1].code >> 2);",
            body,
            "S_LOAD_DWORD must shift literal byte offset right by 2 to convert to dword offset",
        )
        self.assertNotIn(
            "return ir.Imm32(inst.src[1].code);",
            body,
            "S_LOAD_DWORD must not pass unshifted byte literal as dword offset",
        )
        self.assertIn(
            "return ir.ShiftRightLogical(GetSrc(inst.src[1]), ir.Imm32(2));",
            body,
            "S_LOAD_DWORD must use GetSrc(inst.src[1]) so non-SGPR scalar sources (M0, VCC, inline constants) do not assert",
        )
        self.assertNotIn(
            "ir.GetScalarReg(IR::ScalarReg(smrd.offset))",
            body,
            "S_LOAD_DWORD must not index GetScalarReg directly with raw smrd.offset",
        )

    def test_s_buffer_load_dword_shifts_literal_and_uses_get_src(self):
        body = extract_function_body(
            self.src,
            "void Translator::S_BUFFER_LOAD_DWORD(int num_dwords, const GcnInst& inst)",
        )
        self.assertIn(
            "return ir.Imm32(inst.src[1].code >> 2);",
            body,
            "S_BUFFER_LOAD_DWORD must shift literal byte offset right by 2 to convert to dword offset",
        )
        self.assertNotIn(
            "return ir.Imm32(inst.src[1].code);",
            body,
            "S_BUFFER_LOAD_DWORD must not pass unshifted byte literal as dword offset",
        )
        self.assertIn(
            "return ir.ShiftRightLogical(GetSrc(inst.src[1]), ir.Imm32(2));",
            body,
            "S_BUFFER_LOAD_DWORD must use GetSrc(inst.src[1]) for non-immediate offsets",
        )
        self.assertNotIn(
            "ir.GetScalarReg(IR::ScalarReg(smrd.offset))",
            body,
            "S_BUFFER_LOAD_DWORD must not index GetScalarReg directly with raw smrd.offset",
        )

    def test_decode_smrd_populates_src1_operand_field(self):
        body = extract_function_body(
            self.decode_src, "void GcnDecodeContext::decodeInstructionSMRD(u32 hexInstruction)"
        )
        self.assertIn("m_instruction.src[1].field = getOperandField(code);", body)
        self.assertIn("m_instruction.src[1].code = code;", body)


class TestScalarAlu64Scc748(unittest.TestCase):
    def setUp(self):
        self.alu_src = (TRANSLATE_DIR / "scalar_alu.cpp").read_text(encoding="utf-8")
        self.pass_src = (PASSES_DIR / "inverse_ballot_elimination_pass.cpp").read_text(
            encoding="utf-8"
        )

    def test_64bit_bitwise_ops_preserve_per_lane_waterfall_scc(self):
        signatures = [
            "void Translator::S_AND_B64(NegateMode negate, const GcnInst& inst)",
            "void Translator::S_OR_B64(NegateMode negate, bool is_xor, const GcnInst& inst)",
            "void Translator::S_NOT_B64(const GcnInst& inst)",
        ]
        for sig in signatures:
            with self.subTest(func=sig):
                body = extract_function_body(self.alu_src, sig)
                self.assertIn(
                    "ir.SetScc(ir.InverseBallot(result));",
                    body,
                    f"{sig} must set SCC via InverseBallot(result) so waterfall loops deactivate finished lanes",
                )
                self.assertNotIn(
                    "ir.SetScc(ir.INotEqual(result, ir.Imm64(u64(0))));",
                    body,
                    f"{sig} must not use wave-uniform (result != 0) which hangs ReadFirstLane waterfall loops",
                )

    def test_inverse_ballot_elimination_does_not_abort_on_partial_immediate_mask(self):
        body = extract_function_body(
            self.pass_src, "void InverseBallotEliminationPass(IR::Program& program)"
        )
        self.assertIn("value.U64() == 0ull", body)
        self.assertIn("std::numeric_limits<u64>::max()", body)
        self.assertNotIn(
            "Unexpected immediate argument for InverseBallot",
            body,
            "InverseBallotEliminationPass must leave partial 64-bit constant masks intact instead of aborting",
        )


class TestSpirvBufferU64AccessChain738(unittest.TestCase):
    def setUp(self):
        self.src = (SPIRV_DIR / "emit_spirv_context_get_set.cpp").read_text(encoding="utf-8")

    def test_load_and_store_buffer_u64_use_u32_struct_member_index(self):
        load_body = extract_function_body(
            self.src,
            "Id EmitLoadBufferU64(EmitContext& ctx, IR::Inst* inst, u32 handle, Id address)",
        )
        store_body = extract_function_body(
            self.src,
            "void EmitStoreBufferU64(EmitContext& ctx, IR::Inst*, u32 handle, Id address, Id value)",
        )
        for name, body in (("EmitLoadBufferU64", load_body), ("EmitStoreBufferU64", store_body)):
            with self.subTest(func=name):
                self.assertIn(
                    "ctx.OpAccessChain(pointer_type, id, ctx.u32_zero_value, address)",
                    body,
                    f"{name} must use 32-bit member index ctx.u32_zero_value for SSBO struct OpAccessChain",
                )
                self.assertNotIn(
                    "ctx.u64_zero_value",
                    body,
                    f"{name} must not pass 64-bit constant ctx.u64_zero_value as a struct member index",
                )

    def test_no_op_access_chain_uses_u64_zero_value(self):
        self.assertIsNone(
            re.search(r"OpAccessChain\([^)]*u64_zero_value", self.src),
            "No OpAccessChain in emit_spirv_context_get_set.cpp may use u64_zero_value as a struct member index",
        )


class TestSpirvGsOutputPoints737(unittest.TestCase):
    def setUp(self):
        self.src = (SPIRV_DIR / "emit_spirv.cpp").read_text(encoding="utf-8")

    def test_point_list_maps_to_output_points(self):
        body = extract_function_body(
            self.src,
            "static constexpr spv::ExecutionMode GetOutputPrimitiveType(AmdGpu::GsOutputPrimitiveType type)",
        )
        self.assertRegex(
            body,
            r"case\s+AmdGpu::GsOutputPrimitiveType::PointList:\s*return\s+spv::ExecutionMode::OutputPoints;",
            "PointList must map to spv::ExecutionMode::OutputPoints",
        )
        self.assertNotIn(
            "spv::ExecutionMode::OutputVertices",
            body,
            "GetOutputPrimitiveType must not return OutputVertices for PointList",
        )
        self.assertIn("spv::ExecutionMode::OutputLineStrip", body)
        self.assertIn("spv::ExecutionMode::OutputTriangleStrip", body)


class TestUpstreamSpdxHeadersPreserved(unittest.TestCase):
    def test_modified_upstream_files_keep_gpl2_or_later(self):
        modified_files = [
            TRANSLATE_DIR / "scalar_memory.cpp",
            TRANSLATE_DIR / "scalar_alu.cpp",
            PASSES_DIR / "inverse_ballot_elimination_pass.cpp",
            SPIRV_DIR / "emit_spirv_context_get_set.cpp",
            SPIRV_DIR / "emit_spirv.cpp",
        ]
        for path in modified_files:
            with self.subTest(file=str(path.relative_to(ROOT))):
                head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
                self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", head)


if __name__ == "__main__":
    unittest.main()
