# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 59 Wave 2 checker contracts and repo hygiene.
# How it fits: Executed by ci_unittest.py to verify check_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py cleanly across clean and mutated synthetic repos.
# What to read next: tools/check_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py and docs/wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md
#
# License: GPL-2.0-only
"""Unit tests for Wave 59 Wave 2 checker."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py"
PLAN_PATH = REPO_ROOT / "docs" / "wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave59_u2_train_deck_physics_5k2k_and_pad_ru",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "tools/soak.sh",
        "#!/bin/sh\n# BB_FRAME_STATS 1%_low p99 avg_fps >= 20% (1.20) gain gate\n",
    )
    _write(
        root,
        "tools/ab.sh",
        "#!/bin/sh\n# BB_FRAME_STATS 1%_low p99 avg_fps >= 20% baseline compare\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// train_perf BB_FRAME_STATS readback_stall raycaster BB_READBACKS eop lifetime copy_sync 30m_soak\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// train_perf BB_FRAME_STATS draw_stall raycaster readback_sync\n",
    )
    _write(
        root,
        "crates/runtime/src/thread.rs",
        "// train_perf BB_FRAME_STATS cpu_wait counter\n",
    )
    _write(
        root,
        "crates/runtime/src/time.rs",
        "// 30Hz vblank_30 delta_time fixed_step clamp for jump/climb\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// BB_READBACKS per-game U1/U2 raycaster ordering\n",
    )
    _write(
        root,
        "crates/runtime/src/memory.rs",
        "// bounded lifetime eop raycaster 30m_soak cold_warm_shader_cache\n",
    )
    _write(
        root,
        "crates/runtime/src/loader.rs",
        "// streaming loader ownership verified\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'const RESOLUTIONS: &[&str] = &["1920x1080", "5120x2160"];\n',
    )
    _write(
        root,
        "crates/core/src/render_size.rs",
        'const SUPPORTED: &[&str] = &["5120x2160"]; // BB_RESOLUTION BB_GAME_RES\n',
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        """// 5120x2160 ImGuiConfigFlags_NavEnableGamepad
static const char* T(const char* en, const char* ru) {
    const char* lang = getenv("BB_LANGUAGE");
    return (lang && strcmp(lang, "8") == 0) ? ru : en;
}
void SetupFonts() { io.Fonts->GetGlyphRangesCyrillic(); }
void DrawMenu() {
    ImGui::Checkbox(T("Sharpening (RCAS)###rcas", "Резкость (RCAS)###rcas"), &rcas);
    ImGui::BeginCombo(T("Output resolution###out_res", "Выходное разрешение###out_res"), "5120x2160");
    ImGui::Button(T("Apply and restart the game", "Применить и перезапустить игру"));
    ImGui::Text(T("FPS: %d", "Кадры: %d"), fps);
}
""",
    )
    _write(
        root,
        "docs/windows-testing.md",
        "Pre-check: sc query ViGEmBus (1060 missing). Audit MsiInstaller 1040/1042; ensure consent.exe and msiexec.exe absent.\n",
    )
    _write(
        root,
        "SPEC.md",
        "Game Mode full-screen controller menu is scoped as after-1.0.\n",
    )
    _write(
        root,
        "crates/runtime/src/pad.rs",
        "// DualSense gyro and L3+R3 overlay boundary\n",
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "// save_relay and game_switch exit_code contract\n",
    )


def _run_cli(args: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = CHECKER.main(args)
    return rc, json.loads(buf.getvalue())


def _codes(result: dict) -> set[str]:
    return {f["code"] for f in result["findings"]}


class Wave59Wave2CheckerTest(unittest.TestCase):
    def test_metadata_constants(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 59)
        self.assertEqual(CHECKER.CHECKER_NAME, "check_wave59_u2_train_deck_physics_5k2k_and_pad_ru")
        self.assertEqual(CHECKER.ISSUES, [115, 117, 109, 158, 624, 167, 70])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_teaching_header_and_hygiene(self) -> None:
        forbidden_literals = (
            "sub" + "process",
            "GPL-" + "3.0",
            "dvdroot_" + "ps4",
        )
        title_id_re = re.compile("CUSA" + r"\d{5}")
        targets = [CHECKER_PATH, Path(__file__).resolve()]
        if PLAN_PATH.is_file():
            targets.append(PLAN_PATH)
        for path in targets:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".py":
                lines = text.splitlines()
                self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"), path.name)
                self.assertTrue(lines[1].startswith("# How it fits:"), path.name)
                self.assertTrue(lines[2].startswith("# What to read next:"), path.name)
                self.assertEqual(lines[3], "#", path.name)
                self.assertEqual(lines[4], "# License: GPL-2.0-only", path.name)
            for token in forbidden_literals:
                self.assertNotIn(token, text, f"Forbidden token in {path.name}")
            self.assertIsNone(title_id_re.search(text), f"Literal title ID in {path.name}")

    def test_live_repo_non_strict_exits_zero(self) -> None:
        rc, payload = _run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(payload["wave"], 59)
        self.assertEqual(payload["issues"], CHECKER.ISSUES)

    def test_empty_repo_non_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, payload = _run_cli(["--repo-root", tmp])
            self.assertEqual(rc, 0)
            self.assertFalse(payload["passed"])
            self.assertGreater(payload["finding_count"], 0)

    def test_empty_repo_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, payload = _run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 1)
            self.assertFalse(payload["passed"])

    def test_clean_synthetic_repo_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rc, payload = _run_cli(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["finding_count"], 0)

    def test_u2_train_soak_missing_metrics_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "tools/soak.sh", "#!/bin/sh\n# >= 20% gain gate only\n")
            self.assertIn("U2_TRAIN_SOAK_OR_AB_HARNESS_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u2_train_ab_harness_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            (root / "tools/ab.sh").unlink()
            self.assertIn("U2_TRAIN_SOAK_OR_AB_HARNESS_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u2_train_legacy_runtime_thread_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/thread.rs", "// BB_FRAME_STATS legacy src/runtime_thread.c\n")
            self.assertIn("U2_TRAIN_DRAW_READBACK_PROFILING_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u2_train_regression_budget_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "tools/soak.sh", "#!/bin/sh\n# BB_FRAME_STATS 1%_low p99 avg_fps\n")
            _write(root, "tools/ab.sh", "#!/bin/sh\n# BB_FRAME_STATS 1%_low p99 avg_fps\n")
            self.assertIn("U2_TRAIN_REGRESSION_BUDGET_MISSING", _codes(CHECKER.run_audit(root)))

    def test_deck30_physics_timestep_clamp_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/time.rs", "// uncapped frame time\n")
            self.assertIn("DECK30_PHYSICS_TIMESTEP_CLAMP_MISSING", _codes(CHECKER.run_audit(root)))

    def test_deck30_raycaster_legacy_time_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", "// BB_READBACKS src/runtime_time.c\n")
            self.assertIn("DECK30_RAYCASTER_READBACK_SYNC_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u2_isubmesh_assert_suppressed_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/loader.rs", "// suppress_isubmesh_assert\n")
            self.assertIn("U2_ISUBMESH_ASSERT_SUPPRESSED", _codes(CHECKER.run_audit(root)))

    def test_u2_streaming_eop_lifetime_diag_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/memory.rs", "// plain allocator\n")
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "// train_perf BB_FRAME_STATS readback_stall raycaster BB_READBACKS\n",
            )
            self.assertIn("U2_STREAMING_EOP_LIFETIME_DIAG_MISSING", _codes(CHECKER.run_audit(root)))

    def test_ultrawide_5k2k_missing_in_settings_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "app/src/vm/settings.rs", 'const RESOLUTIONS: &[&str] = &["1920x1080"];\n')
            self.assertIn("ULTRAWIDE_5K2K_UI_OR_CORE_MISSING", _codes(CHECKER.run_audit(root)))

    def test_ultrawide_5k2k_cap_in_render_size_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/render_size.rs",
                'const SUPPORTED: &[&str] = &["5120x2160"]; // BB_RESOLUTION max_width = 3200\n',
            )
            self.assertIn("ULTRAWIDE_5K2K_UI_OR_CORE_MISSING", _codes(CHECKER.run_audit(root)))

    def test_ultrawide_5k2k_overlay_mismatch_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            overlay = (root / "gpu/shim/bbport_overlay.cpp").read_text(encoding="utf-8")
            _write(root, "gpu/shim/bbport_overlay.cpp", overlay.replace("5120x2160", "3840x2160"))
            self.assertIn("ULTRAWIDE_5K2K_OVERLAY_MISMATCH", _codes(CHECKER.run_audit(root)))

    def test_vigembus_auto_driver_install_hazard_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "tools/win_pad.ps1", "pip install vgamepad\n")
            self.assertIn("VIGEMBUS_AUTO_DRIVER_INSTALL_HAZARD", _codes(CHECKER.run_audit(root)))

    def test_vigembus_precheck_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "docs/windows-testing.md", "No ViGEmBus pre-check documented.\n")
            self.assertIn("VIGEMBUS_PRECHECK_OR_MSI_AUDIT_MISSING", _codes(CHECKER.run_audit(root)))

    def test_gamemode_spec_boundary_drift_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "SPEC.md", "Unscoped replacement UI.\n")
            self.assertIn("GAMEMODE_MENU_SPEC_BOUNDARY_DRIFT", _codes(CHECKER.run_audit(root)))

    def test_gamemode_switch_exit_contract_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/saves.rs", "// unrelated saves module\n")
            self.assertIn("GAMEMODE_SWITCH_EXIT_CONTRACT_MISSING", _codes(CHECKER.run_audit(root)))

    def test_overlay_ru_wrapper_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shim/bbport_overlay.cpp", "// 5120x2160 ImGuiConfigFlags_NavEnableGamepad\n")
            self.assertIn("OVERLAY_RU_WRAPPER_MISSING", _codes(CHECKER.run_audit(root)))

    def test_overlay_ru_untranslated_literal_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            overlay = (root / "gpu/shim/bbport_overlay.cpp").read_text(encoding="utf-8")
            _write(
                root,
                "gpu/shim/bbport_overlay.cpp",
                overlay + '\nvoid Extra() { ImGui::Checkbox("Live resolution changes", &live); }\n',
            )
            self.assertIn("OVERLAY_RU_UNTRANSLATED_LITERALS", _codes(CHECKER.run_audit(root)))

    def test_overlay_ru_format_specifier_mismatch_and_widget_id_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            overlay = (root / "gpu/shim/bbport_overlay.cpp").read_text(encoding="utf-8")
            mutated = overlay.replace(
                'ImGui::Text(T("FPS: %d", "Кадры: %d"), fps);',
                'ImGui::Text(T("FPS: %d", "Кадры: %s"), fps);',
            ).replace(
                'T("Sharpening (RCAS)###rcas", "Резкость (RCAS)###rcas")',
                'T("Sharpening (RCAS)", "Резкость (RCAS)")',
            )
            _write(root, "gpu/shim/bbport_overlay.cpp", mutated)
            result = CHECKER.run_audit(root)
            self.assertIn("OVERLAY_RU_UNTRANSLATED_LITERALS", _codes(result))
            details = [f["details"] for f in result["findings"] if f["code"] == "OVERLAY_RU_UNTRANSLATED_LITERALS"][0]
            self.assertTrue(details["missing_widget_ids"])
            self.assertTrue(details["format_spec_mismatches"])


if __name__ == "__main__":
    unittest.main()
