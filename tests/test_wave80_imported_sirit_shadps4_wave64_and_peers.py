# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 80 audit checks for imported sirit/shadps4 fixes, wave64 lowering, and peer metadata.
# How it fits: Exercises audit_repo and CLI flags against isolated synthetic repositories with zero external dependencies.
# What to read next: tools/check_wave80_imported_sirit_shadps4_wave64_and_peers.py and docs/wave80-imported-gpu-sirit-shadps4-and-bbcpu-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parents[1] / "tools" / "check_wave80_imported_sirit_shadps4_wave64_and_peers.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("wave80_audit_tool", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


TOOL = _load_tool()

SYNTHETIC_FILES: dict[str, str] = {
    TOOL.SIRIT_EXTENSION: (
        "// bbport: local OpNClamp / GLSLstd450NClamp support from shadPS4 PR #5257 (GCN NaN semantics, Refs #845).\n"
        "DEFINE_TRINARY(GetGLSLstd450(), OpNClamp, GLSLstd450NClamp)\n"
    ),
    TOOL.LRU_CACHE: (
        "// bbport: std::invoke_result_t fix in ForEachItemBelow so early-stop predicates compile (Refs #841).\n"
        "template <typename Func>\n"
        "void ForEachItemBelow(TickType tick, Func&& func) {\n"
        "    static constexpr bool R = std::is_same_v<std::invoke_result_t<Func, ObjectType>, bool>;\n"
        "}\n"
    ),
    TOOL.LOG_HEADER: (
        "// bbport: gpu/shim/common/logging/log.h shadows this vendored header across all CMake targets (Refs #842).\n"
        "// bbport: local basename and LOG_GENERIC edits (Refs #841).\n"
        "static constexpr const char* basename(const char* path) noexcept { return path; }\n"
        "#define LOG_GENERIC(class_arg, level_arg, fmt_arg, ...) do {} while (false)\n"
    ),
    TOOL.VK_PIPELINE_COMMON: (
        "// bbport: deferred recording chunk layout for push descriptors (IsRecordingDeferred / ReserveRecordData / RecordData, Refs #843) and RDNA4 / U-BLACKPIX (#130, #144) descriptor binding trace anchor.\n"
        "if (uses_push_descriptors) {\n"
        "    scheduler.IsRecordingDeferred();\n"
        "    scheduler.ReserveRecordData(bytes);\n"
        "    scheduler.RecordData(writes);\n"
        "}\n"
    ),
    TOOL.SAMPLER_HEADER: (
        "// bbport: custom border color helpers, deterministic SamplerKey, and extra_lod_bias support (Refs #843).\n"
        "[[nodiscard]] inline bool UsesCustomBorderColor(const AmdGpu::Sampler& s) noexcept { return false; }\n"
    ),
    TOOL.LOWER_WAVE64: (
        "#include <bit>\n"
        "// bbport: support both 16-lane (Google Tensor / Mali-G710, #895 / #536) and 32-lane subgroups.\n"
        "const u32 sg_size = profile.subgroup_size;\n"
        "if (sg_size != 16 && sg_size != 32) { return; }\n"
        "if (num_threads <= sg_size) { return; }\n"
        "const u32 sg_shift = static_cast<u32>(std::countr_zero(sg_size));\n"
        "const u32 lane_mask = sg_size - 1u;\n"
        "const u32 words_per_wave = 64u / sg_size;\n"
        "const u32 wave_stride_mask = ~(words_per_wave * 4u - 1u);\n"
        "const IR::U32 subgroup_id = ir.ShiftRightLogical(invocation_index, ir.Imm32(sg_shift));\n"
        "const IR::U32 mask16 = ir.BitwiseAnd(mask_low, ir.Imm32(0xFFFFu));\n"
        "const IR::U64 mask = ir.PackUint2x32(ir.CompositeConstruct(lo32, hi32));\n"
        "const IR::U32 lane_local = ir.BitwiseAnd(arg, ir.Imm32(lane_mask));\n"
        "const IR::U32 sub_idx = ir.ShiftRightLogical(arg, ir.Imm32(sg_shift));\n"
        "const IR::U32 base = ir.BitwiseAnd(offset, ir.Imm32(wave_stride_mask));\n"
    ),
    TOOL.PEERS_MD: (
        "- Wozzardman/shadp2p\n"
        "- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n"
    ),
    TOOL.VENDOR_TXT: (
        "sirit: OpNClamp\n"
        "shadps4: lower_wave64_pass.cpp\n"
    ),
}


class Wave80AuditTests(unittest.TestCase):
    def _write_synthetic(self, tmp: str, overrides: dict[str, str] | None = None) -> Path:
        root = Path(tmp)
        data = dict(SYNTHETIC_FILES)
        if overrides:
            data.update(overrides)
        for rel, content in data.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return root

    def test_01_wave_and_issues_constants(self) -> None:
        self.assertEqual(TOOL.WAVE, 80)
        self.assertEqual(TOOL.ISSUES, (845, 841, 842, 843, 895, 847, 144))

    def test_02_run_audit_alias_matches_audit_repo(self) -> None:
        self.assertIs(TOOL.run_audit, TOOL.audit_repo)

    def test_03_synthetic_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp))
            self.assertTrue(res["ok"])
            self.assertEqual(res["error_count"], 0)
            self.assertEqual(res["errors"], [])

    def test_04_missing_sirit_extension_comment_fails_845(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_synthetic(tmp, {TOOL.SIRIT_EXTENSION: "DEFINE_TRINARY(GetGLSLstd450(), OpNClamp, GLSLstd450NClamp)\n"})
            res = TOOL.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 845 for e in res["errors"]))

    def test_05_sirit_comment_after_define_fails_845(self) -> None:
        bad = (
            "DEFINE_TRINARY(GetGLSLstd450(), OpNClamp, GLSLstd450NClamp)\n"
            "// bbport: local OpNClamp / GLSLstd450NClamp support\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.SIRIT_EXTENSION: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 845 for e in res["errors"]))

    def test_06_missing_lru_cache_comment_fails_841(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LRU_CACHE: "void ForEachItemBelow() {}\n"}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 841 for e in res["errors"]))

    def test_07_lru_cache_comment_after_method_fails_841(self) -> None:
        bad = "void ForEachItemBelow() {}\n// bbport: std::invoke_result_t fix in ForEachItemBelow\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LRU_CACHE: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 841 for e in res["errors"]))

    def test_08_missing_log_header_shadow_note_fails_842(self) -> None:
        bad = "// bbport: basename LOG_GENERIC\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOG_HEADER: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 842 for e in res["errors"]))

    def test_09_missing_log_header_basename_fails_841(self) -> None:
        bad = "// bbport: gpu/shim/common/logging/log.h shadows LOG_GENERIC\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOG_HEADER: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 841 for e in res["errors"]))

    def test_10_missing_vk_pipeline_push_descriptor_comment_fails_843(self) -> None:
        bad = "if (uses_push_descriptors) {} // U-BLACKPIX #144\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.VK_PIPELINE_COMMON: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 843 for e in res["errors"]))

    def test_11_missing_vk_pipeline_ublackpix_fails_144(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.VK_PIPELINE_COMMON].replace("U-BLACKPIX", "OTHER")
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.VK_PIPELINE_COMMON: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 144 for e in res["errors"]))

    def test_12_vk_pipeline_comment_after_if_fails_843(self) -> None:
        bad = (
            "if (uses_push_descriptors) {}\n"
            "// bbport: deferred recording chunk layout for push descriptors IsRecordingDeferred ReserveRecordData RecordData U-BLACKPIX #144\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.VK_PIPELINE_COMMON: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 843 for e in res["errors"]))

    def test_13_missing_sampler_comment_fails_843(self) -> None:
        bad = "bool UsesCustomBorderColor() { return false; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.SAMPLER_HEADER: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 843 for e in res["errors"]))

    def test_14_wave64_missing_bit_include_fails_895(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.LOWER_WAVE64].replace("#include <bit>\n", "")
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOWER_WAVE64: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 895 for e in res["errors"]))

    def test_15_wave64_missing_sg16_guard_fails_895(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.LOWER_WAVE64].replace("if (sg_size != 16 && sg_size != 32)", "if (sg_size != 32)")
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOWER_WAVE64: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 895 for e in res["errors"]))

    def test_16_wave64_missing_0xffff_mask_fails_895(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.LOWER_WAVE64].replace("0xFFFFu", "0xFFFFFFFFu")
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOWER_WAVE64: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 895 for e in res["errors"]))

    def test_17_wave64_hardcoded_imm32_31_fails_895(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.LOWER_WAVE64] + "const auto x = ir.Imm32(31);\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOWER_WAVE64: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 895 for e in res["errors"]))

    def test_18_wave64_hardcoded_imm32_5u_fails_895(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.LOWER_WAVE64] + "const auto x = ir.Imm32(5u);\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.LOWER_WAVE64: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 895 for e in res["errors"]))

    def test_19_peers_missing_shadp2p_fails_847(self) -> None:
        bad = "- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.PEERS_MD: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 847 for e in res["errors"]))

    def test_20_peers_stale_427_partial_fails_847(self) -> None:
        bad = SYNTHETIC_FILES[TOOL.PEERS_MD] + "- old (#427, partial)\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.PEERS_MD: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 847 for e in res["errors"]))

    def test_21_vendor_missing_opnclamp_fails_847(self) -> None:
        bad = "shadps4: lower_wave64_pass.cpp\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.VENDOR_TXT: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 847 for e in res["errors"]))

    def test_22_vendor_missing_lower_wave64_fails_847(self) -> None:
        bad = "sirit: OpNClamp\n"
        with tempfile.TemporaryDirectory() as tmp:
            res = TOOL.audit_repo(self._write_synthetic(tmp, {TOOL.VENDOR_TXT: bad}))
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["issue"] == 847 for e in res["errors"]))

    def test_23_cli_json_strict_pass_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_synthetic(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = TOOL.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["wave"], 80)

    def test_24_cli_json_strict_fail_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_synthetic(tmp, {TOOL.PEERS_MD: "empty\n"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = TOOL.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["ok"])
            self.assertGreater(payload["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
