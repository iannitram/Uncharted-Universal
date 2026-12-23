# Teaching guide — What it does: Unit tests for the Wave 63 Wave 2 auditor (24 tests, stdlib only, in-process CLI).
# How it fits: Verifies clean fixtures, targeted failure modes, #70 RU format/ID checks, Rust lifetime safety, hygiene gates, and CLI flags.
# What to read next: tools/check_wave63_u2_train_deck_physics_5k2k_vigembus_and_overlay_ru.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
AUDITOR_PATH = TOOLS_DIR / "check_wave63_u2_train_deck_physics_5k2k_vigembus_and_overlay_ru.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave63_wave2", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


AUDITOR = _load_auditor()


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _populate_clean_repo(root: Path) -> None:
    _write(
        root,
        "tools/soak.sh",
        "#!/usr/bin/env bash\nexport BB_FRAME_STATS=1\n# Report avg FPS and 1% low; enforce 60 FPS cap\n",
    )
    _write(
        root,
        "tools/ab.sh",
        "#!/usr/bin/env bash\nexport BB_FRAME_STATS=1\n# Gate: >= 20% (1.20) gain at <= 60 FPS, track 1% low\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        """
        // #117 30 Hz readback raycaster guard across 20 attempts
        // #109 EOP resource_lifetime diagnostics; 30 min cold/warm 60 Hz soak
        void sync_buffers() {
            // Keep iSubMesh < m_numSubMeshInstances active
        }
        """,
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "void draw_frame() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/thread.rs",
        "pub fn spawn_worker<'a>(name: &'a str) -> &'a str { name }\n",
    )
    _write(
        root,
        "crates/runtime/src/time.rs",
        "pub const TARGET_HZ: u32 = 30; // verified over 20 attempts\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "pub fn fix_defaults() -> &'static str { \"BB_READBACKS=1\" }\n",
    )
    _write(
        root,
        "crates/runtime/src/memory.rs",
        "pub fn track_eop_lifetime() {}\n",
    )
    _write(
        root,
        "crates/core/src/render_size.rs",
        "pub const MODES: [&str; 2] = [\"1920x1080\", \"5120x2160\"];\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        "pub const RES_OPTIONS: [&str; 2] = [\"1920x1080\", \"5120x2160\"];\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        """
        #include <cstdlib>
        const char* T(const char* en, const char* ru) {
            const char* lang = std::getenv("BB_LANGUAGE");
            return (lang && std::string(lang) == "8") ? ru : en;
        }
        void draw_overlay() {
            // Supports 5120x2160 with BB_RESOLUTION logging and Insert / L3+R3 nav
            const char* res = "5120x2160";
            (void)res;
            ImGui::Begin(T("Menu###menu", "Меню###menu"));
            ImGui::Checkbox(T("Sharpening (RCAS)###rcas", "Резкость (RCAS)###rcas"), nullptr);
            ImGui::BeginCombo(T("Preset###preset", "Пресет###preset"), T("FPS: %d", "FPS: %d"));
        }
        """,
    )
    _write(
        root,
        "tests/win_controller_precheck.ps1",
        "sc query ViGEmBus\n# Audit MsiInstaller 1040 and 1042 for consent.exe / msiexec.exe\n",
    )
    _write(
        root,
        "SPEC.md",
        "# Spec\n## Won't (after-1.0)\n- #167 Game Mode full-screen controller menu\n",
    )
    _write(
        root,
        "crates/runtime/src/pad.rs",
        "pub fn combo_open_menu() -> &'static str { \"L3+R3\" }\n",
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "pub fn save_dir() -> &'static str { \"saves\" }\n",
    )


class Wave63Wave2AuditorTests(unittest.TestCase):
    def test_01_clean_fixture_has_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            self.assertEqual(AUDITOR.run_audit(root), [])

    def test_02_115_missing_soak_and_ab_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "tools/soak.sh").unlink()
            (root / "tools/ab.sh").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {115})}
            self.assertIn("U2_PERF_SCRIPT_MISSING", codes)

    def test_03_115_missing_bb_frame_stats_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "tools/soak.sh", "#!/usr/bin/env bash\necho ok\n")
            _write(root, "tools/ab.sh", "#!/usr/bin/env bash\necho ok\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {115})}
            self.assertIn("U2_PERF_FRAME_STATS_MISSING", codes)

    def test_04_115_missing_gain_gate_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "tools/ab.sh", "export BB_FRAME_STATS=1\n# 1% low\n")
            _write(root, "tools/soak.sh", "export BB_FRAME_STATS=1\n# 1% low\n")
            findings = AUDITOR.run_audit(root, {115})
            self.assertTrue(any(f.code == "U2_PERF_GAIN_GATE_MISSING" and f.severity == "warning" for f in findings))

    def test_05_117_missing_time_or_run_env_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "crates/runtime/src/time.rs").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {117})}
            self.assertIn("DECK_PHYS_FILE_MISSING", codes)

    def test_06_117_missing_30hz_readback_guard_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/time.rs", "pub const HZ: u32 = 60;\n")
            _write(root, "crates/core/src/run_env.rs", "pub fn noop() {}\n")
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "void f() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {117})}
            self.assertIn("DECK_PHYS_30HZ_GUARD_MISSING", codes)

    def test_07_117_missing_20_attempt_sweep_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/time.rs", "pub const TARGET_HZ: u32 = 30;\n")
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "void f() {}\n")
            findings = AUDITOR.run_audit(root, {117})
            self.assertTrue(
                any(f.code == "DECK_PHYS_ATTEMPT_SWEEP_MISSING" and f.severity == "warning" for f in findings)
            )

    def test_08_109_missing_memory_or_buffer_cache_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "crates/runtime/src/memory.rs").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {109})}
            self.assertIn("U2_SUBMESH_FILE_MISSING", codes)

    def test_09_109_suppressed_isubmesh_assertion_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "#if 0 // iSubMesh < m_numSubMeshInstances\n#endif\n",
            )
            codes = {f.code for f in AUDITOR.run_audit(root, {109})}
            self.assertIn("U2_SUBMESH_SUPPRESSED", codes)

    def test_10_109_missing_eop_soak_diag_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/memory.rs", "pub fn noop() {}\n")
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "void f() {}\n")
            findings = AUDITOR.run_audit(root, {109})
            self.assertTrue(any(f.code == "U2_SUBMESH_DIAG_MISSING" and f.severity == "warning" for f in findings))

    def test_11_158_missing_5120x2160_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "app/src/vm/settings.rs", "pub const RES_OPTIONS: [&str; 1] = [\"1920x1080\"];\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {158})}
            self.assertIn("RES_5K2K_UNSUPPORTED", codes)

    def test_12_158_missing_bb_resolution_log_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shim/bbport_overlay.cpp", "const char* r = \"5120x2160\";\n")
            findings = AUDITOR.run_audit(root, {158})
            self.assertTrue(any(f.code == "RES_5K2K_LOG_ENV_MISSING" and f.severity == "warning" for f in findings))

    def test_13_624_missing_vigembus_helper_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "tests/win_controller_precheck.ps1").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {624})}
            self.assertIn("VIGEMBUS_HELPER_MISSING", codes)

    def test_14_624_missing_sc_query_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "tests/win_controller_precheck.ps1", "# event 1040 1042 msiexec.exe\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {624})}
            self.assertIn("VIGEMBUS_SC_QUERY_MISSING", codes)

    def test_15_624_missing_msi_event_ids_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "tests/win_controller_precheck.ps1", "sc query ViGEmBus\n")
            findings = AUDITOR.run_audit(root, {624})
            self.assertTrue(any(f.code == "VIGEMBUS_MSI_AUDIT_MISSING" and f.severity == "warning" for f in findings))

    def test_16_167_missing_spec_after_1_0_boundary_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "SPEC.md", "# Spec\nNothing here.\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {167})}
            self.assertIn("GAMEMODE_BOUNDARY_MISSING", codes)

    def test_17_167_missing_imgui_gamepad_nav_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shim/bbport_overlay.cpp", "void draw() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {167})}
            self.assertIn("GAMEMODE_NAV_MISSING", codes)

    def test_18_70_missing_ru_helper_or_lang_gate_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shim/bbport_overlay.cpp", "void draw() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {70})}
            self.assertIn("OVERLAY_RU_FUNC_MISSING", codes)

    def test_19_70_format_specifier_mismatch_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_overlay.cpp",
                """
                const char* T(const char* en, const char* ru) { return BB_LANGUAGE == "8" ? ru : en; }
                void draw() { const char* s = T("Scale: %.1f%%", "Масштаб: %d"); (void)s; }
                """,
            )
            codes = {f.code for f in AUDITOR.run_audit(root, {70})}
            self.assertIn("OVERLAY_RU_FORMAT_MISMATCH", codes)

    def test_20_70_missing_stable_imgui_id_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_overlay.cpp",
                """
                const char* T(const char* en, const char* ru) { return BB_LANGUAGE == "8" ? ru : en; }
                void draw() { ImGui::Checkbox(T("VSync", "Вертикальная синхронизация"), nullptr); }
                """,
            )
            codes = {f.code for f in AUDITOR.run_audit(root, {70})}
            self.assertIn("OVERLAY_RU_MISSING_STABLE_ID", codes)

    def test_21_70_unwrapped_english_literal_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_overlay.cpp",
                """
                const char* T(const char* en, const char* ru) { return BB_LANGUAGE == "8" ? ru : en; }
                void draw() { const char* x = "Live resolution changes"; (void)x; }
                """,
            )
            findings = AUDITOR.run_audit(root, {70})
            self.assertTrue(
                any(f.code == "OVERLAY_RU_UNWRAPPED_LITERAL" and f.severity == "warning" for f in findings)
            )

    def test_22_rust_lifetime_safe_brace_stripper(self) -> None:
        sample = "fn f<'a>(x: &'a mut str) -> &'static str { let c = '}'; \"}\" }"
        body = AUDITOR.extract_brace_body(sample, sample.index("{"))
        self.assertEqual(body, "{ let c = '}'; \"}\" }")

    def test_23_hygiene_flags_title_id_and_forbidden_license(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            bad_id = "CU" + "SA" + "12345"
            bad_lic = "GPL-" + "3.0"
            _write(root, "tools/soak.sh", f"export BB_FRAME_STATS=1\n# {bad_id} {bad_lic} 1% low\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {115})}
            self.assertIn("HYGIENE_TITLE_ID", codes)
            self.assertIn("HYGIENE_FORBIDDEN_LICENSE", codes)

    def test_24_cli_issue_filter_unknown_exit2_json_and_strict_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--issue", "115", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["issues"], [115])
            self.assertEqual(payload["finding_count"], 0)

            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_unknown = AUDITOR.main(["--repo-root", str(root), "--issue", "999999"])
            self.assertEqual(rc_unknown, 2)

            _write(root, "tests/win_controller_precheck.ps1", "sc query ViGEmBus\n")
            rc_warn = AUDITOR.main(["--repo-root", str(root), "--issue", "624", "--strict-warnings"])
            self.assertEqual(rc_warn, 1)


if __name__ == "__main__":
    unittest.main()
