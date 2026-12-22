# Teaching guide — What it does: Verifies Wave 55 Wave 2 U2 train perf, 30 Hz jump velocity, iSubMesh soak, ViGEmBus hygiene, and after-1.0 controller menu auditor.
# How it fits: Pure stdlib unittest suite for tools/check_wave55_u2_train_physics_streaming_and_pad_menu.py under GPL-2.0-only with zero subprocess calls.
# What to read next: tools/check_wave55_u2_train_physics_streaming_and_pad_menu.py and docs/wave55-u2-train-physics-rendering-and-videodec-plan.md.
"""Unit tests for Wave 55 Wave 2 auditor (issues #115, #117, #109, #624, #167)."""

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
_CHECKER_PATH = _REPO_ROOT / "tools" / "check_wave55_u2_train_physics_streaming_and_pad_menu.py"
_PLAN_PATH = _REPO_ROOT / "docs" / "wave55-u2-train-physics-rendering-and-videodec-plan.md"
_FORBIDDEN_LICENSE = "GPL-" + "3.0"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave55_u2_train_physics_streaming_and_pad_menu", _CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


class TestWave55U2TrainPhysicsStreamingAndPadMenu(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()
        self.base = self.mod._sample_passing_payload()

    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 55)
        self.assertEqual(self.mod.ISSUES, [115, 117, 109, 624, 167])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

        for path in (_CHECKER_PATH, Path(__file__), _PLAN_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
        self.assertNotIn("import " + "subprocess", _CHECKER_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("import " + "subprocess", Path(__file__).read_text(encoding="utf-8"))

    def test_u2_train_perf_exact_20pct_gain_passes(self) -> None:
        rec = copy.deepcopy(self.base["u2_train_perf"])
        rec["before_avg_fps"] = 23.0
        rec["after_avg_fps"] = 27.6  # exactly +20.0%
        res = self.mod.audit_u2_jungle_train_perf(rec)
        self.assertTrue(res["ok"])
        self.assertAlmostEqual(res["details"]["gain_pct"], 20.0, places=4)

    def test_u2_train_perf_19_9pct_gain_fails(self) -> None:
        rec = copy.deepcopy(self.base["u2_train_perf"])
        rec["before_avg_fps"] = 23.0
        rec["after_avg_fps"] = 23.0 * 1.199
        res = self.mod.audit_u2_jungle_train_perf(rec)
        self.assertFalse(res["ok"])
        self.assertIn("U2_TRAIN_AVG_FPS_GAIN_BELOW_20PCT", _codes(res))

    def test_u2_train_perf_p1_low_and_other_chapters_regress(self) -> None:
        rec = copy.deepcopy(self.base["u2_train_perf"])
        rec["after_p1_low_fps"] = 16.0
        rec["after_other_chapters_fps"] = 48.0  # 96% < 98%
        res = self.mod.audit_u2_jungle_train_perf(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("U2_TRAIN_P1_LOW_REGRESSED", codes)
        self.assertIn("U2_TRAIN_OTHER_CHAPTERS_REGRESSED", codes)

    def test_u2_train_perf_rejects_bool_metric(self) -> None:
        rec = copy.deepcopy(self.base["u2_train_perf"])
        rec["before_avg_fps"] = True
        res = self.mod.audit_u2_jungle_train_perf(rec)
        self.assertFalse(res["ok"])
        self.assertIn("U2_TRAIN_INVALID_METRIC", _codes(res))

    def test_jump_velocity_pass_and_insufficient_attempts(self) -> None:
        ok = self.mod.audit_steam_deck_jump_velocity(self.base["jump_velocity"])
        self.assertTrue(ok["ok"])

        rec = copy.deepcopy(self.base["jump_velocity"])
        rec["scenarios"]["u2"]["box_climb"]["attempts"] = 19
        res = self.mod.audit_steam_deck_jump_velocity(rec)
        self.assertFalse(res["ok"])
        self.assertIn("JUMP_INSUFFICIENT_ATTEMPTS", _codes(res))

    def test_jump_velocity_bisect_handoff_passes(self) -> None:
        rec = copy.deepcopy(self.base["jump_velocity"])
        rec["scenarios"]["u1"]["rock_to_rope"]["abnormal_launch_count"] = 2
        rec["alignment_verified"] = False
        rec["culprit_commit"] = "a" * 40
        rec["followup_fix_issue"] = 999
        rec["bisect_ref"] = "Bisected from #87"
        res = self.mod.audit_steam_deck_jump_velocity(rec)
        self.assertTrue(res["ok"])
        self.assertTrue(res["details"]["has_bisect_handoff"])

    def test_jump_velocity_rejects_wrong_hz_and_unexplained_abnormal(self) -> None:
        rec = copy.deepcopy(self.base["jump_velocity"])
        rec["vblank_hz"] = 60
        rec["scenarios"]["u1"]["rock_to_rope"]["abnormal_launch_count"] = 1
        rec["alignment_verified"] = False
        res = self.mod.audit_steam_deck_jump_velocity(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("JUMP_WRONG_VBLANK_HZ", codes)
        self.assertIn("JUMP_NO_FIX_OR_BISECT", codes)

    def test_submesh_soak_1799s_fails_and_1800s_passes(self) -> None:
        ok = self.mod.audit_u2_streaming_submesh_soak(self.base["submesh_soak"])
        self.assertTrue(ok["ok"])

        rec = copy.deepcopy(self.base["submesh_soak"])
        rec["cold_shader_cache"]["duration_seconds"] = 1799
        res = self.mod.audit_u2_streaming_submesh_soak(rec)
        self.assertFalse(res["ok"])
        self.assertIn("SOAK_TOO_SHORT", _codes(res))

    def test_submesh_soak_rejects_suppressed_assert_and_removed_diff(self) -> None:
        rec = copy.deepcopy(self.base["submesh_soak"])
        rec["assert_suppressed"] = True
        diff = "- assert(iSubMesh < m_numSubMeshInstances);\n"
        res = self.mod.audit_u2_streaming_submesh_soak(rec, diff)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("SOAK_ASSERT_SUPPRESSED", codes)
        self.assertIn("SOAK_ASSERT_REMOVED_IN_DIFF", codes)

    def test_submesh_soak_requires_both_cache_modes(self) -> None:
        rec = copy.deepcopy(self.base["submesh_soak"])
        del rec["warm_shader_cache"]
        res = self.mod.audit_u2_streaming_submesh_soak(rec)
        self.assertFalse(res["ok"])
        self.assertIn("SOAK_MISSING_CACHE_RUN", _codes(res))

    def test_vigembus_hygiene_pass_and_forbidden_commands(self) -> None:
        ok = self.mod.audit_vigembus_installer_hygiene(self.base["vigembus_hygiene"])
        self.assertTrue(ok["ok"])

        rec = copy.deepcopy(self.base["vigembus_hygiene"])
        rec["automated_commands"] = ["pip install vgamepad", "msiexec /i vigem.msi"]
        rec["step_status"] = "failed"
        res = self.mod.audit_vigembus_installer_hygiene(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("VIGEM_FORBIDDEN_PIP_VGAMEPAD", codes)
        self.assertIn("VIGEM_FORBIDDEN_MSIEXEC", codes)
        self.assertIn("VIGEM_MISSING_SC_QUERY", codes)
        self.assertIn("VIGEM_WRONG_MISSING_DRIVER_STATUS", codes)

    def test_vigembus_unmatched_msi_events_and_lingering_consent(self) -> None:
        rec = copy.deepcopy(self.base["vigembus_hygiene"])
        rec["msi_event_1040_count"] = 2
        rec["msi_event_1042_count"] = 1
        rec["lingering_processes"] = ["consent.exe"]
        rec["leftover_vigem_temp_dirs"] = ["pip-install-abc-vigem"]
        res = self.mod.audit_vigembus_installer_hygiene(rec)
        self.assertFalse(res["ok"])
        codes = _codes(res)
        self.assertIn("VIGEM_UNMATCHED_MSI_TRANSACTION", codes)
        self.assertIn("VIGEM_LINGERING_INSTALLER_PROCESS", codes)
        self.assertIn("VIGEM_LEFTOVER_TEMP_DIRS", codes)

    def test_controller_menu_rejects_unapproved_1_0_scope_creep(self) -> None:
        ok = self.mod.audit_game_mode_controller_menu_contract(self.base["controller_menu"])
        self.assertTrue(ok["ok"])

        rec = copy.deepcopy(self.base["controller_menu"])
        rec["target_milestone"] = "1.0"
        rec["spec_amended_first"] = False
        res = self.mod.audit_game_mode_controller_menu_contract(rec)
        self.assertFalse(res["ok"])
        self.assertIn("MENU_SPEC_WONT_SCOPE_VIOLATION", _codes(res))

        rec["spec_amended_first"] = True
        self.assertTrue(self.mod.audit_game_mode_controller_menu_contract(rec)["ok"])

    def test_controller_menu_missing_capability_fails(self) -> None:
        rec = copy.deepcopy(self.base["controller_menu"])
        rec["capabilities"] = rec["capabilities"][:-1]
        res = self.mod.audit_game_mode_controller_menu_contract(rec)
        self.assertFalse(res["ok"])
        self.assertIn("MENU_MISSING_CAPABILITIES", _codes(res))

    def test_cli_self_test_and_json_input_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(["--self-test", "--json", "--strict"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["finding_count"], 0)

        bad_payload = copy.deepcopy(self.base)
        bad_payload["submesh_soak"]["assert_suppressed"] = True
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
