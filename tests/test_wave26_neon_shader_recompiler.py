"""Regression tests for Wave 26 Neon shader_recompiler cleanup (#974, #973, #972, #966)."""

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SR_ROOT = REPO_ROOT / "gpu" / "shadps4" / "shader_recompiler"


def _all_sr_files() -> list[Path]:
    return [
        p
        for p in SR_ROOT.rglob("*")
        if p.is_file() and p.suffix in {".h", ".hpp", ".cpp", ".inc"}
    ]


def _word_occurrences(symbol: str, files: list[Path] | None = None) -> list[str]:
    pattern = re.compile(rf"\b{re.escape(symbol)}\b")
    hits: list[str] = []
    for path in files if files is not None else _all_sr_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                rel = path.relative_to(REPO_ROOT)
                hits.append(f"{rel}:{lineno}: {line.strip()}")
    return hits


class TestIssue974MimgVcmpLegacyMulAndDeadIR(unittest.TestCase):
    """Verify #974: ReadImageHandle, LegacyMul, CommitVCmpResult, dead IREmitter/opcodes."""

    def test_read_image_handle_extracted_in_vector_memory(self) -> None:
        vm = (SR_ROOT / "frontend" / "translate" / "vector_memory.cpp").read_text(encoding="utf-8")
        th = (SR_ROOT / "frontend" / "translate" / "translate.h").read_text(encoding="utf-8")

        self.assertIn("IR::Value ReadImageHandle(const GcnInst& inst);", th)
        self.assertIn("IR::Value Translator::ReadImageHandle(const GcnInst& inst)", vm)
        # tsharp_low should only be constructed inside ReadImageHandle (1 definition + 1 use).
        self.assertEqual(vm.count("const IR::Value tsharp_low"), 1)
        self.assertEqual(vm.count("ir.ImageHandle("), 1)
        # All 7 MIMG entrypoints (IMAGE_LOAD, IMAGE_STORE, IMAGE_GET_RESINFO,
        # IMAGE_ATOMIC, IMAGE_SAMPLE, IMAGE_GATHER, IMAGE_GET_LOD) call ReadImageHandle(inst).
        self.assertGreaterEqual(vm.count("ReadImageHandle(inst)"), 7)

    def test_legacy_mul_and_commit_vcmp_result_in_vector_alu(self) -> None:
        va = (SR_ROOT / "frontend" / "translate" / "vector_alu.cpp").read_text(encoding="utf-8")
        th = (SR_ROOT / "frontend" / "translate" / "translate.h").read_text(encoding="utf-8")

        # V_MUL_LEGACY_F32 delegates to LegacyMul.
        m = re.search(r"void Translator::V_MUL_LEGACY_F32\(const GcnInst& inst\) \{(.*?)\n\}", va, re.S)
        self.assertIsNotNone(m)
        self.assertIn("LegacyMul(", m.group(1))

        # CommitVCmpResult declared, defined, and called by all 4 V_CMP_* variants.
        self.assertIn("void CommitVCmpResult(const IR::U1& result, bool set_exec, const GcnInst& inst);", th)
        self.assertIn("void Translator::CommitVCmpResult(", va)
        self.assertEqual(va.count("CommitVCmpResult(result, set_exec, inst);"), 4)
        # Only CommitVCmpResult should contain the V_CMPX set_exec masking tail.
        self.assertEqual(va.count("ir.LogicalAnd(ir.GetExec(), result)"), 1)

    def test_dead_ir_emitter_methods_removed(self) -> None:
        ir_h = SR_ROOT / "ir" / "ir_emitter.h"
        ir_cpp = SR_ROOT / "ir" / "ir_emitter.cpp"
        dead_methods = [
            "Imm8",
            "Imm16",
            "WorkgroupMemoryBarrier",
            "WarpId",
            "GroupAny",
            "CompositeInsert",
            "FPAbsNeg",
            "FPOrdered",
            "FPUnordered",
            "IAddCarry",
            "UClamp",
            "ConvertIToF",
        ]
        for sym in dead_methods:
            self.assertEqual(
                _word_occurrences(sym, [ir_h, ir_cpp]),
                [],
                f"Dead IREmitter method {sym} still present in ir_emitter.h/.cpp",
            )

    def test_unused_opcode_stubs_removed_with_zero_dangling_refs(self) -> None:
        for sym in [
            "GetVcc",
            "SetVcc",
            "UndefU8",
            "UndefU16",
            "EmitGetVcc",
            "EmitSetVcc",
            "EmitUndefU8",
            "EmitUndefU16",
        ]:
            self.assertEqual(
                _word_occurrences(sym),
                [],
                f"Removed opcode/emitter {sym} still referenced in shader_recompiler/",
            )


class TestIssue973InlineConstantsAndSdwaDpp(unittest.TestCase):
    """Verify #973: TryGetInlineConstant<T> shared across all 5 GetSrc* methods."""

    def test_try_get_inline_constant_helper_and_single_switch(self) -> None:
        text = (SR_ROOT / "frontend" / "translate" / "translate.cpp").read_text(encoding="utf-8")

        self.assertIn("TryGetInlineConstant(", text)
        # Called in all 5 GetSrc* methods (GetSrc, GetSrc16, GetSrcMix, GetSrc64, GetSrcPk).
        call_sites = re.findall(r"TryGetInlineConstant<[^\n]+>\(operand,\s*get_imm\)", text)
        self.assertEqual(len(call_sites), 5, f"Expected 5 call sites, found {len(call_sites)}")

        # Each inline-constant case appears only once in translate.cpp (inside TryGetInlineConstant).
        for field in [
            "OperandField::ConstZero",
            "OperandField::SignedConstIntPos",
            "OperandField::SignedConstIntNeg",
            "OperandField::LiteralConst",
            "OperandField::ConstFloatPos_1_0",
            "OperandField::ConstFloatPos_0_5",
            "OperandField::ConstFloatPos_2_0",
            "OperandField::ConstFloatPos_4_0",
            "OperandField::ConstFloatNeg_0_5",
            "OperandField::ConstFloatNeg_1_0",
            "OperandField::ConstFloatNeg_2_0",
            "OperandField::ConstFloatNeg_4_0",
            "OperandField::Inv2Pi",
        ]:
            self.assertEqual(
                text.count(f"case {field}:"),
                1,
                f"Expected single case for {field} in translate.cpp",
            )

        # Unified Sdwa/Dpp handling (once each, no LOG_ERROR fallback).
        self.assertEqual(text.count("case OperandField::Sdwa:"), 1)
        self.assertEqual(text.count("case OperandField::Dpp:"), 1)
        self.assertNotIn('LOG_ERROR(Render_Recompiler, "unhandled SDWA")', text)
        self.assertNotIn('LOG_ERROR(Render_Recompiler, "unhandled DPP")', text)
        # 64-bit LiteralConst shift preserved for IR::F64.
        self.assertIn("u64(operand.code) << 32", text)


class TestIssue972DeadFrontendAndPreprocessorCleanup(unittest.TestCase):
    """Verify #972: dead prototypes, unused enums, V_SAD, CFG::Dot, #if 0, unused locals."""

    def test_dead_frontend_symbols_have_zero_references(self) -> None:
        for sym in [
            "GetEncodingLength",
            "DecodeOpcode",
            "DivergentAction",
            "SystemValue",
            "InterpolationMode",
            "ImageAddrComponent",
            "V_SAD",
            "Dot",
        ]:
            self.assertEqual(
                _word_occurrences(sym),
                [],
                f"Dead symbol {sym} still referenced in shader_recompiler/",
            )

    def test_v_sad_u32_preserved(self) -> None:
        va = (SR_ROOT / "frontend" / "translate" / "vector_alu.cpp").read_text(encoding="utf-8")
        self.assertIn("void Translator::V_SAD_U32(const GcnInst& inst)", va)

    def test_if0_block_and_unused_locals_removed(self) -> None:
        translate_cpp = (SR_ROOT / "frontend" / "translate" / "translate.cpp").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("#if 0", translate_cpp)

        img_cpp = (SR_ROOT / "backend" / "spirv" / "emit_spirv_image.cpp").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("#if 0", img_cpp)
        self.assertNotIn("#if 1", img_cpp)
        self.assertNotIn("const auto sharp =", img_cpp)
        self.assertNotIn("const Id zero{ctx.f32_zero_value};", img_cpp)


class TestIssue966DeadSpirvEmittersAndContext(unittest.TestCase):
    """Verify #966: duplicate EmitSetScc, 29 dead Emit*, 13 EmitFP*16, stream overloads, GetBufferSize."""

    def test_emit_spirv_instructions_unique_and_matched_to_opcodes(self) -> None:
        opcodes_text = (SR_ROOT / "ir" / "opcodes.inc").read_text(encoding="utf-8")
        opcodes = set(re.findall(r"OPCODE\(\s*(\w+)", opcodes_text))

        esi_text = (SR_ROOT / "backend" / "spirv" / "emit_spirv_instructions.h").read_text(
            encoding="utf-8"
        )
        emits = re.findall(r"\b(Emit\w+)\s*\(", esi_text)

        self.assertEqual(emits.count("EmitSetScc"), 1, "EmitSetScc must be declared exactly once")
        self.assertEqual(len(emits), len(set(emits)), "Duplicate Emit* declaration found")
        unmatched = [fn for fn in emits if fn[4:] not in opcodes]
        self.assertEqual(unmatched, [], f"Unmatched Emit* declarations: {unmatched}")

    def test_dead_spirv_symbols_have_zero_references(self) -> None:
        dead_syms = [
            "EmitGetThreadBitScalarReg",
            "EmitSetThreadBitScalarReg",
            "EmitSetMaskLaneVariable",
            "EmitGetMaskLaneVariable",
            "EmitWorkgroupId",
            "EmitLocalInvocationId",
            "EmitInvocationId",
            "EmitInvocationInfo",
            "EmitConvertS16F32",
            "EmitConvertS16F64",
            "EmitConvertS64F32",
            "EmitConvertS64F64",
            "EmitConvertU16F32",
            "EmitConvertU16F64",
            "EmitConvertU32F64",
            "EmitConvertU64F32",
            "EmitConvertU64F64",
            "EmitConvertU32U64",
            "EmitConvertF32S8",
            "EmitConvertF32S16",
            "EmitConvertF32S64",
            "EmitConvertF32U8",
            "EmitConvertF32U64",
            "EmitConvertF64S8",
            "EmitConvertF64S16",
            "EmitConvertF64S64",
            "EmitConvertF64U8",
            "EmitConvertF64U16",
            "EmitConvertF64U64",
            "EmitFPOrdEqual16",
            "EmitFPUnordEqual16",
            "EmitFPOrdNotEqual16",
            "EmitFPUnordNotEqual16",
            "EmitFPOrdLessThan16",
            "EmitFPUnordLessThan16",
            "EmitFPOrdGreaterThan16",
            "EmitFPUnordGreaterThan16",
            "EmitFPOrdLessThanEqual16",
            "EmitFPUnordLessThanEqual16",
            "EmitFPOrdGreaterThanEqual16",
            "EmitFPUnordGreaterThanEqual16",
            "EmitFPIsNan16",
            "EmitEndPrimitive",
            "GetBufferSize",
        ]
        for sym in dead_syms:
            self.assertEqual(
                _word_occurrences(sym),
                [],
                f"Dead SPIR-V symbol {sym} still referenced in shader_recompiler/",
            )

    def test_active_geometry_and_fp32_emitters_preserved(self) -> None:
        special_cpp = (SR_ROOT / "backend" / "spirv" / "emit_spirv_special.cpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("void EmitEmitVertex(EmitContext& ctx)", special_cpp)
        self.assertIn("void EmitEmitPrimitive(EmitContext& ctx)", special_cpp)
        self.assertNotIn("const IR::Value& stream", special_cpp)

        fp_cpp = (SR_ROOT / "backend" / "spirv" / "emit_spirv_floating_point.cpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("Id EmitFPOrdEqual32(", fp_cpp)
        self.assertIn("Id EmitFPIsNan32(", fp_cpp)


if __name__ == "__main__":
    unittest.main()
