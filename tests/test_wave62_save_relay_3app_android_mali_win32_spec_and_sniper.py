# Teaching guide — What it does: Unit tests for the Wave 62 Wave 4 auditor CLI across all 7 issues.
# How it fits: Exercises clean fixtures, drift regressions, Rust lifetime scanning, hygiene, and CLI flags in-process.
# What to read next: tools/check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py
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

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py"
)
_SPEC = importlib.util.spec_from_file_location("check_wave62_wave4", _AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
mod = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = mod
_SPEC.loader.exec_module(mod)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    _write(
        root,
        "packaging/save-relay/upstream.json",
        '{"tag": "v1.0.0-rc.3", "sha": "1bb84b888f43c531afe3181b0888098979df71cb"}\n',
    )
    _write(root, "android/LICENSES.md", "Save Relay v1.0.0-rc.3\n")
    _write(
        root,
        "crates/core/src/saves.rs",
        'const M: [&str; 3] = ["uncharted-1.json", "uncharted-2.json", "uncharted-3.json"];\n'
        'fn key(app_id: &str, peer: &str) -> String { format!("hub/{app_id}/{peer}") }\n',
    )
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        '<provider android:name=".SharedTokenProvider" android:authorities="${applicationId}.token" '
        'android:permission="${applicationId}.READ_SHARED_TOKEN" />\n',
    )
    _write(root, "android/apk/src/save_relay.rs", "pub fn init() {}\n")
    _write(root, "Cargo.toml", '[dependencies]\nuniversal-libs = { version = "0.1", optional = true }\n')

    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        "void apply(const DisplayAdaptation& d) {\n"
        "  auto s = d.safe_area; auto f = d.fov; auto m = d.movie_fit_rect;\n"
        "  auto t = d.target_render_size; auto r = d.needs_restart; auto o = d.touch_overlay;\n"
        "  if (sysconf(_SC_PAGESIZE) == 4096) { /* ok */ }\n"
        "}\n",
    )
    _write(
        root,
        "android/apk/src/entry.rs",
        "pub fn uncharted_apk_session_connect_gamepad() {}\n"
        "pub fn uncharted_apk_session_disconnect_gamepad() {}\n",
    )
    _write(root, "android/apk/src/display.rs", "pub struct DisplayAdaptation {}\n")
    for cls in ("Home.java", "Screen.java"):
        _write(
            root,
            f"android/apk/java/org/uncharted/universal/{cls}",
            "class X { WindowMetrics wm; InputDeviceListener l; void requestFocus() {} }\n",
        )

    _write(
        root,
        "android/driver_loader.cpp",
        "// 0x5143 Turnip via libadrenotools -> BB_ANDROID_DRIVER_BUNDLED / BB_ANDROID_DRIVER_CUSTOM\n"
        "// 0x13B5 Mali -> BB_ANDROID_DRIVER_SYSTEM libvulkan.so\n",
    )
    _write(
        root,
        "android/apk/src/driver.rs",
        "pub fn validate_vulkan_1_3() { /* Vulkan 1.3 fail-closed diagnostic */ }\n",
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "target: x86_64-pc-windows-gnullvm\nCARGO_BUILD_JOBS: 2\n",
    )
    _write(
        root,
        "packaging/windows/package.sh",
        'export CARGO_TARGET_DIR="$PWD/target-win"\nexport CARGO_LOG=warn\nrustc --print sysroot\n',
    )
    _write(root, "crates/core/src/trophies.rs", "pub fn load_trophies() {}\n")
    _write(root, "PIPELINE.md", "Full Rust CLI implementation.\n")
    _write(
        root,
        "SPEC.md",
        "crates/runtime launcher/uncharted_art.py Wozzardman/shadp2p np_tus.cpp bbport: 5120x2160\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "// Peer commits: e8d4a6b fc5be37 f0458df 76781d2\n"
        "pub fn update_gate(live_npcs: usize, spawn_bridge_side: bool) {}\n",
    )


class Wave62Wave4Tests(unittest.TestCase):
    def test_issues_tuple_exact(self) -> None:
        self.assertEqual(mod.ISSUES, (1148, 853, 536, 626, 628, 850, 430))

    def test_rust_lifetime_scanner_handles_lifetimes(self) -> None:
        src = "fn f<'a, 'static>(x: &'a mut str) -> &'a str { let c = 'z'; x }"
        idx = src.index("{")
        body = mod.extract_brace_body(src, idx, rust_mode=True)
        self.assertIsNotNone(body)
        assert body is not None
        self.assertIn("x", body)

    def test_1148_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_1148(root), [])

    def test_1148_stale_rc2_and_missing_flavor_isolation_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "android/LICENSES.md", "Save Relay v1.0.0-rc.2 961513cb\n")
            _write(
                root,
                "android/apk/AndroidManifest.xml.in",
                '<provider android:name=".SharedTokenProvider" android:permission="READ_SHARED_TOKEN" />\n',
            )
            codes = {f.code for f in mod.audit_1148(root)}
            self.assertIn("LICENSES_STALE_RC2", codes)
            self.assertIn("MANIFEST_AUTHORITY_COLLISION", codes)

    def test_1148_uncompiled_bridge_and_required_universal_libs_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "android/save_relay_bridge.cpp", "void stale() {}\n")
            _write(root, "Cargo.toml", '[dependencies]\nuniversal-libs = "0.1"\n')
            codes = {f.code for f in mod.audit_1148(root)}
            self.assertIn("UNCOMPILED_SAVE_RELAY_BRIDGE", codes)
            self.assertIn("UNIVERSAL_LIBS_REQUIRED", codes)

    def test_853_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_853(root), [])

    def test_853_discarded_display_adaptation_and_1280x720_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "android/apk/native/android_bridge.cpp", "void apply() { int res = 1280x720; }\n")
            codes = {f.code for f in mod.audit_853(root)}
            self.assertIn("DISPLAY_ADAPTATION_INCOMPLETE", codes)
            self.assertIn("HARDCODED_1280X720", codes)

    def test_853_non_fail_closed_page_guard_and_missing_hotplug_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                "DisplayAdaptation d; d.safe_area; d.fov; d.movie_fit_rect; d.target_render_size; "
                "d.needs_restart; d.touch_overlay; if (sysconf(_SC_PAGESIZE) < 4096) {}\n",
            )
            _write(root, "android/apk/src/entry.rs", "pub fn init() {}\n")
            codes = {f.code for f in mod.audit_853(root)}
            self.assertIn("PAGE_SIZE_GUARD_WEAK", codes)
            self.assertIn("GAMEPAD_HOOK_MISSING", codes)

    def test_536_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_536(root), [])

    def test_536_missing_mali_vendor_or_silent_adreno_fallback_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(
                root,
                "android/driver_loader.cpp",
                "// 0x5143 libadrenotools BB_ANDROID_DRIVER_BUNDLED fallback to stock\n",
            )
            codes = {f.code for f in mod.audit_536(root)}
            self.assertIn("MALI_VENDOR_MISSING", codes)
            self.assertIn("SILENT_ADRENO_FALLBACK", codes)

    def test_536_missing_vulkan_13_validation_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "android/apk/src/driver.rs", "pub fn open() {}\n")
            codes = {f.code for f in mod.audit_536(root)}
            self.assertIn("VULKAN_13_VALIDATION_MISSING", codes)

    def test_626_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_626(root), [])

    def test_626_high_cargo_build_jobs_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, ".github/workflows/check.yml", "x86_64-pc-windows-gnullvm\nCARGO_BUILD_JOBS=8\n")
            codes = {f.code for f in mod.audit_626(root)}
            self.assertIn("CARGO_BUILD_JOBS_TOO_HIGH", codes)

    def test_626_missing_gnullvm_mitigation_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, ".github/workflows/check.yml", "x86_64-pc-windows-gnullvm\n")
            codes = {f.code for f in mod.audit_626(root)}
            self.assertIn("CARGO_BUILD_JOBS_UNSET", codes)

    def test_628_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_628(root), [])

    def test_628_unisolated_target_dir_and_missing_diagnostics_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "packaging/windows/package.sh", "cargo build --release\n")
            codes = {f.code for f in mod.audit_628(root)}
            self.assertIn("TARGET_DIR_NOT_ISOLATED", codes)
            self.assertIn("DIAGNOSTIC_HOOK_MISSING", codes)

    def test_850_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_850(root), [])

    def test_850_stale_trophies_pipeline_and_spec_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(
                root,
                "crates/core/src/trophies.rs",
                "// showing trophies in the launcher is after 1.0 (src/runtime_trophy.c)\n",
            )
            _write(root, "PIPELINE.md", "skeleton CLI (every command still says not built)\n")
            _write(root, "SPEC.md", "packaging/windows/make_uncharted_art.py\n")
            codes = {f.code for f in mod.audit_850(root)}
            self.assertIn("TROPHIES_STALE_COMMENT", codes)
            self.assertIn("TROPHIES_DELETED_C_REF", codes)
            self.assertIn("PIPELINE_STALE_SKELETON", codes)
            self.assertIn("SPEC_DRIFT_TOKENS", codes)
            self.assertIn("SPEC_STALE_ART_PATH", codes)

    def test_430_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_430(root), [])

    def test_430_missing_live_npc_hold_bridge_spawn_or_provenance_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "crates/runtime/src/pad/u2sniper.rs", "pub fn noop() {}\n")
            codes = {f.code for f in mod.audit_430(root)}
            self.assertIn("LIVE_NPC_HOLD_MISSING", codes)
            self.assertIn("BRIDGE_SIDE_SPAWN_MISSING", codes)
            self.assertIn("PEER_PROVENANCE_MISSING", codes)

    def test_cli_json_non_strict_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--repo-root", td, "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], list(mod.ISSUES))
            self.assertGreater(len(payload["findings"]), 0)

    def test_cli_strict_returns_one_on_findings_and_zero_when_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = mod.main(["--repo-root", td, "--strict"])
            self.assertEqual(rc_fail, 1)

            _seed_clean_repo(Path(td))
            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                rc_ok = mod.main(["--repo-root", td, "--strict"])
            self.assertEqual(rc_ok, 0)

    def test_cli_issues_filter_limits_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--repo-root", td, "--issues", "430,628", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], [430, 628])
            self.assertTrue(all(f["issue"] in (430, 628) for f in payload["findings"]))

    def test_forbidden_token_hygiene_detected_with_split_regex(self) -> None:
        bad_title = "CU" + "SA" + "12345"
        bad_root = "dvdroot_" + "ps4"
        bad_lic = "GPL-" + "3.0"
        findings = mod.scan_forbidden_tokens("sample.rs", f"{bad_title} {bad_root} {bad_lic}", 853)
        codes = {f.code for f in findings}
        self.assertEqual(
            codes,
            {"HYGIENE_TITLE_ID_TOKEN", "HYGIENE_LEGACY_DUMP_ROOT", "HYGIENE_FORBIDDEN_LICENSE_V3"},
        )


if __name__ == "__main__":
    unittest.main()
