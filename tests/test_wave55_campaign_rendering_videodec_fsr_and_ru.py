# Teaching guide — What it does: Verifies Wave 55 Wave 3 campaign rendering, videodec2 60 Hz cutscenes, FSR/TAA tracker, and bbport_overlay.cpp Russian T("en","ru")/###id auditor.
# How it fits: Pure stdlib unittest suite for tools/check_wave55_campaign_rendering_videodec_fsr_and_ru.py under GPL-2.0-only with zero subprocess calls.
# What to read next: tools/check_wave55_campaign_rendering_videodec_fsr_and_ru.py and docs/wave55-u2-train-physics-rendering-and-videodec-plan.md.
"""Unit tests for Wave 55 Wave 3 auditor (issues #144, #129, #128, #63, #64, #108, #70)."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CHECKER_PATH = _REPO_ROOT / "tools" / "check_wave55_campaign_rendering_videodec_fsr_and_ru.py"
_PLAN_PATH = _REPO_ROOT / "docs" / "wave55-u2-train-physics-rendering-and-videodec-plan.md"
_FORBIDDEN_LICENSE = "GPL-" + "3.0"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave55_campaign_rendering_videodec_fsr_and_ru", _CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


class TestWave55CampaignRenderingVideodecFsrAndRu(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()
        self.base = self.mod._sample_passing_payload()

    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 55)
        self.assertEqual(self.mod.ISSUES, [144, 129, 128, 63, 64, 108, 70])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

        for path in (_CHECKER_PATH, Path(__file__), _PLAN_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
        self.assertNotIn("import " + "subprocess", _CHECKER_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("import " + "subprocess", Path(__file__).read_text(encoding="utf-8"))

    def test_rdna_black_weapons_duplicate_and_fixed(self) -> None:
        self.assertTrue(self.mod.audit_u2_rdna_black_weapons(self.base["rdna_black_weapons"])["ok"])

        fixed = {
            "status": "fixed_verified",
            "gpus_tested": ["RX 6600"],
            "renderdoc_capture_verified": True,
            "target_path": "gpu/shadps4/shader_recompiler/backend/spirv/",
        }
        self.assertTrue(self.mod.audit_u2_rdna_black_weapons(fixed)["ok"])

    def test_rdna_black_weapons_rejects_missing_upstream_ref(self) -> None:
        rec = {"status": "duplicate_of_130", "duplicate_issue": 130, "upstream_ref": ""}
        res = self.mod.audit_u2_rdna_black_weapons(rec)
        self.assertFalse(res["ok"])
        self.assertIn("RDNA_MISSING_UPSTREAM_REF", _codes(res))

    def test_aim_dof_blur_pass_and_incomplete_sweep(self) -> None:
        self.assertTrue(self.mod.audit_u2_u3_aim_dof_blur(self.base["aim_dof_blur"])["ok"])

        rec = copy.deepcopy(self.base["aim_dof_blur"])
        rec["sweep_results"] = rec["sweep_results"][:-1]
        res = self.mod.audit_u2_u3_aim_dof_blur(rec)
        self.assertFalse(res["ok"])
        self.assertIn("DOF_INCOMPLETE_SWEEP", _codes(res))

    def test_aim_dof_blur_rejects_missing_unit_test_and_u3_followup(self) -> None:
        rec = copy.deepcopy(self.base["aim_dof_blur"])
        rec["unit_test_added"] = False
        rec["u3_disposition"] = "split_followup_issue"
        res = self.mod.audit_u2_u3_aim_dof_blur(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("DOF_MISSING_UNIT_TEST", codes)
        self.assertIn("DOF_MISSING_U3_FOLLOWUP", codes)

    def test_u1_blue_textures_pass_and_missing_chapter_or_assets(self) -> None:
        self.assertTrue(self.mod.audit_u1_blue_textures_and_stripes(self.base["u1_blue_textures"])["ok"])

        rec = copy.deepcopy(self.base["u1_blue_textures"])
        rec["chapters_captured"] = [2, 6]
        rec["new_format_warnings"] = 1
        rec["game_assets_committed"] = True
        res = self.mod.audit_u1_blue_textures_and_stripes(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("U1TEX_MISSING_CHAPTERS", codes)
        self.assertIn("U1TEX_NEW_FORMAT_WARNINGS", codes)
        self.assertIn("U1TEX_GAME_ASSETS_COMMITTED", codes)

    def test_u3_missing_geometry_requires_both_vendors(self) -> None:
        self.assertTrue(self.mod.audit_u3_missing_geometry_cross_vendor(self.base["u3_missing_geometry"])["ok"])

        rec = copy.deepcopy(self.base["u3_missing_geometry"])
        del rec["vendor_traces"]["nvidia"]
        rec["vendor_traces"]["amd"]["aa_off_comparison"] = False
        res = self.mod.audit_u3_missing_geometry_cross_vendor(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("U3GEOM_MISSING_VENDOR", codes)
        self.assertIn("U3GEOM_MISSING_AA_OFF", codes)

    def test_u3_videodec2_pass_and_drift_boundary(self) -> None:
        ok = copy.deepcopy(self.base["u3_videodec2"])
        ok["max_av_drift_ms"] = 50.0
        self.assertTrue(self.mod.audit_u3_videodec2_60hz_cutscenes(ok)["ok"])

        bad = copy.deepcopy(self.base["u3_videodec2"])
        bad["max_av_drift_ms"] = 50.1
        bad["video_freeze_stalls"] = 1
        bad["explicit_guest_error_codes"] = False
        res = self.mod.audit_u3_videodec2_60hz_cutscenes(bad)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("VIDEODEC_EXCESS_AV_DRIFT", codes)
        self.assertIn("VIDEODEC_FREEZE_STALL", codes)
        self.assertIn("VIDEODEC_MISSING_ERROR_CODES", codes)

    def test_u3_videodec2_rejects_fewer_than_two_cutscenes_or_wrong_hz(self) -> None:
        bad = copy.deepcopy(self.base["u3_videodec2"])
        bad["cutscenes_tested"] = 1
        bad["vblank_hz"] = 30
        res = self.mod.audit_u3_videodec2_60hz_cutscenes(bad)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("VIDEODEC_TOO_FEW_CUTSCENES", codes)
        self.assertIn("VIDEODEC_WRONG_VBLANK_HZ", codes)

    def test_fsr_taa_tracker_pass_and_failures(self) -> None:
        self.assertTrue(self.mod.audit_oct19_fsr_taa_tracker(self.base["fsr_taa_tracker"])["ok"])

        bad = copy.deepcopy(self.base["fsr_taa_tracker"])
        bad["fsr31_allowlist_verified"] = ["RADV PHOENIX"]
        bad["u3_taa_sweep_fsr_enabled"] = True
        bad["upstream_followup_pr"] = 39
        res = self.mod.audit_oct19_fsr_taa_tracker(bad)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("FSRTAA_MISSING_ALLOWLIST_DEVICE", codes)
        self.assertIn("FSRTAA_SWEEP_FSR_MUST_BE_OFF", codes)
        self.assertIn("FSRTAA_MISSING_UPSTREAM_PR_40", codes)

    def test_overlay_ru_clean_snippet_passes(self) -> None:
        res = self.mod.audit_bbport_overlay_russian_literals(self.base["overlay_cpp"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["details"]["t_calls_checked"], 5)
        self.assertEqual(res["details"]["printf_spec_mismatches"], 0)

    def test_overlay_ru_detects_unwrapped_english_literal(self) -> None:
        snippet = 'ImGui::Checkbox("FSR 4###fsr4", &cfg.fsr4);\n'
        res = self.mod.audit_bbport_overlay_russian_literals(snippet)
        self.assertFalse(res["ok"])
        self.assertIn("RU_UNWRAPPED_ENGLISH_LITERAL", _codes(res))

    def test_overlay_ru_detects_multiple_unwrapped_literals(self) -> None:
        snippet = (
            'ImGui::Text("Output resolution");\n'
            'ImGui::SeparatorText("Other");\n'
            'ImGui::Button("Apply and restart the game###restart");\n'
        )
        res = self.mod.audit_bbport_overlay_russian_literals(snippet)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["details"]["unwrapped_hits"]), 3)

    def test_overlay_ru_detects_printf_spec_mismatch(self) -> None:
        snippet = 'ImGui::Text(T("FPS: %.1f (%d ms)", "FPS: %d (%.1f мс)"), fps, ms);\n'
        res = self.mod.audit_bbport_overlay_russian_literals(snippet)
        self.assertFalse(res["ok"])
        self.assertIn("RU_PRINTF_SPEC_MISMATCH", _codes(res))
        self.assertEqual(res["details"]["printf_spec_mismatches"], 1)

    def test_overlay_ru_detects_missing_stable_id_on_stateful_widget(self) -> None:
        snippet = 'ImGui::Checkbox(T("FSR 4", "FSR 4"), &cfg.fsr4);\n'
        res = self.mod.audit_bbport_overlay_russian_literals(snippet)
        self.assertFalse(res["ok"])
        self.assertIn("RU_MISSING_STABLE_ID", _codes(res))

    def test_cli_self_test_and_json_input_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(["--self-test", "--json", "--strict"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["finding_count"], 0)

        bad_payload = copy.deepcopy(self.base)
        bad_payload["overlay_cpp"] = 'ImGui::Text("FPS counter in the corner");\n'
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "payload.json"
            p.write_text(json.dumps(bad_payload), encoding="utf-8")
            buf_bad = io.StringIO()
            with contextlib.redirect_stdout(buf_bad):
                rc_bad = self.mod.main(["--input", str(p), "--json", "--strict"])
            self.assertEqual(rc_bad, 1)
            parsed_bad = json.loads(buf_bad.getvalue())
            self.assertFalse(parsed_bad["ok"])
            self.assertGreaterEqual(parsed_bad["finding_count"], 1)


if __name__ == "__main__":
    unittest.main()
