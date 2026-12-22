# Teaching guide — What it does: Verifies Wave 55 Wave 5 release gates, Apple CI/vendored bbcpu/licence checks, M18 save-relay umbrella, and docs drift checker.
# How it fits: Pure stdlib unittest suite exercising passing and failing synthetic fixtures for all 7 Wave 5 issues plus CLI --json/--strict output.
# What to read next: tools/check_wave55_release_gates_relay_umbrella_and_docs.py and docs/wave55-core-cli-dedup-release-gates-and-docs-plan.md.
"""Unit tests for Wave 55 Wave 5 release gates, save-relay M18 umbrella, and docs checker."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave55_release_gates_relay_umbrella_and_docs.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave55-core-cli-dedup-release-gates-and-docs-plan.md"

FORBIDDEN_LICENSE_TOKEN = "GPL-" + "3.0"
SYNTHETIC_TITLE_ID = "CU" + "SA" + "00001"
SYNTHETIC_DVDROOT = "dvd" + "root" + "_" + "ps4"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave55_release_gates_relay_umbrella_and_docs",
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


def _valid_manifest() -> dict[str, object]:
    return {
        "version": CHECKER.EXPECTED_SAVE_RELAY_TAG,
        "source_commit": CHECKER.EXPECTED_SOURCE_COMMIT,
        "upstream_commit": CHECKER.EXPECTED_UPSTREAM_COMMIT,
        "roles": ["save_sync", "installer_staging"],
        "sha256": "a" * 64,
        "license_notice": "LICENSE-save-relay.txt",
    }


def _valid_matrix() -> dict[str, object]:
    return {
        "platforms": {
            "windows": {"gate": "1.0", "round_trip": "9.02"},
            "linux_steamos": {"gate": "1.0", "round_trip": "9.02"},
            "macos": {"gate": "1.0", "round_trip": "9.02"},
            "ios_ipados": {"status": "not_planned", "gate": "excluded"},
            "android": {
                "gate": "1.x",
                "round_trip": "7.05",
                "build_fallback": "--no-default-features --features ffi",
            },
        }
    }


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "tools/ci_unittest.py",
        'PLATFORMS = ("linux", "windows", "macos")\n',
    )
    _write(
        root,
        "tools/expected-test-skips.json",
        json.dumps({"linux": [], "windows": [], "macos": []}),
    )
    _write(
        root,
        "tools/check_no_game_data.sh",
        "#!/usr/bin/env bash\n"
        "# scans dist/uncharted-macos.zip dist/uncharted-windows.zip dist/uncharted-linux.tar.gz\n"
        "# handles .tar.gz via tar\n",
    )
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "on:\n  push:\n    paths:\n"
        "      - crates/runtime/src/**\n"
        "      - Cargo.toml\n"
        "      - Cargo.lock\n"
        "# Simulator smoke covers u1, u2, u3\n",
    )
    _write(
        root,
        ".github/workflows/apple-nojit-synthetic.yml",
        "# Uses vendored apple/vendor/bbcpu via UU_BBCPU_DIR\n",
    )
    _write(
        root,
        "tests/recomp/CMakeLists.txt",
        "target_link_libraries(recomp_test libuncharted_runtime.a)\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "python3 tools/rust_licences.py --target aarch64-apple-darwin\n",
    )
    _write(
        root,
        "tools/rust_licences.py",
        'CRATES = ("uncharted_recomp",)\n',
    )
    _write(
        root,
        "tools/licence_check.py",
        '# scans crates/recomp and tests/recomp for bbnet20 and forbidden_v3_copyleft\n',
    )
    for name in CHECKER.GAME_MANIFEST_NAMES:
        _write(root, f"packaging/save-relay/{name}", json.dumps(_valid_manifest()))
    _write(root, "packaging/save-relay/platform-matrix.json", json.dumps(_valid_matrix()))
    _write(
        root,
        "crates/core/src/relay.rs",
        "pub fn sync() { // BB_SAVEDATA_DIRS pull_before_play push_after_quit conflict offline }\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "BbOverlay DumpRaw BB_FRAME_DUMP_TRIGGER bbgpu_movie_fit_rect bbgpu_notify_resize "
        "BbStereo #4818 #5118 #5524 #5737 #5761 BB_GC_BUDGET_CAP_MB "
        "vk_instance.cpp vk_rasterizer.cpp ScaleMotionBlur BB_STALE_CHECK bbgpu_safe_area "
        "vk_pipeline_cache.cpp BbShaderPreload\n",
    )
    _write(
        root,
        "docs/apple/overview.md",
        "See docs/adr/0006-apple-recompiled-metal.md for SideStore unsigned .ipa, "
        "Route A lumen-emu, tests/apple_metal/, and macgametest/nathan-drake-collection-macos.\n",
    )
    _write(root, "docs/README.md", "# Docs\nSpec status: pending.\n")
    _write(root, "SPEC.md", "Approval: pending\n")
    _write(root, "docs/BUILDING_LINUX.md", "# Building on Linux\n")
    _write(root, "docs/LINUX_BUILD.md", "# Linux Build\n")
    _write(root, "docs/PKG.md", "# PKG\n")
    _write(root, "docs/maps/overview.md", "# Maps\n")
    _write(root, "docs/resolution.md", "# Resolution\nM21a works across desktop.\n")
    _write(root, "docs/MODS.md", "# Mods\n")
    _write(root, "docs/ru/MODS.md", "# Моды\n")
    _write(root, "docs/continue-screen.md", "# Continue Screen\n")
    _write(root, "docs/keyboard-prompts.md", "# Keyboard Prompts\nUses pad/read.rs.\n")


class Wave55ReleaseGatesRelayUmbrellaAndDocsTests(unittest.TestCase):
    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 55)
        self.assertEqual(CHECKER.ISSUES, [913, 859, 249, 838, 834, 833, 832])
        src = CHECKER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", src)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, src)
        if PLAN_DOC_PATH.is_file():
            doc = PLAN_DOC_PATH.read_text(encoding="utf-8")
            self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, doc)
            for issue_num in CHECKER.ISSUES:
                self.assertIn(f"#{issue_num}", doc)

    def test_clean_repo_passes_all_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            report = CHECKER.audit_repo(root)
            self.assertTrue(report["ok"], report["findings"])
            self.assertEqual(report["finding_count"], 0)

    def test_913_missing_macos_and_tar_gz_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "tools/ci_unittest.py", 'PLATFORMS = ("linux", "windows")\n')
            _write(root, "tools/expected-test-skips.json", json.dumps({"linux": [], "windows": []}))
            _write(root, "tools/check_no_game_data.sh", "# dist/uncharted-windows.zip\n")
            codes = {f["code"] for f in CHECKER.audit_ci_unittest_and_release_no_game_data_gates(root)}
            self.assertIn("CI_UNITTEST_MISSING_PLATFORM", codes)
            self.assertIn("EXPECTED_SKIPS_MISSING_PLATFORM", codes)
            self.assertIn("RELEASE_NO_GAME_DATA_MISSING_ARCHIVE", codes)
            self.assertIn("RELEASE_NO_GAME_DATA_MISSING_TAR_GZ", codes)

    def test_859_apple_ios_workflow_triggers_and_continue_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                ".github/workflows/apple-ios.yml",
                "continue-on-error: true\n# only u1\n",
            )
            codes = {f["code"] for f in CHECKER.audit_apple_ci_vendored_bbcpu_and_licence_gates(root)}
            self.assertIn("APPLE_IOS_WORKFLOW_MISSING_TRIGGER", codes)
            self.assertIn("APPLE_IOS_SIMULATOR_CONTINUE_ON_ERROR", codes)
            self.assertIn("APPLE_IOS_SIMULATOR_MISSING_GAMES", codes)

    def test_859_live_git_clone_and_runtime_low_map_stub_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                ".github/workflows/apple-nojit-synthetic.yml",
                "git clone https://github.com/bloodborne-native/bbcpu\n",
            )
            _write(root, "tests/recomp/CMakeLists.txt", "add_executable(recomp_test stub.c)\n")
            _write(root, "tests/recomp/stub.c", "void runtime_low_map() {}\n")
            codes = {f["code"] for f in CHECKER.audit_apple_ci_vendored_bbcpu_and_licence_gates(root)}
            self.assertIn("APPLE_NOJIT_LIVE_GIT_CLONE", codes)
            self.assertIn("APPLE_NOJIT_MISSING_VENDORED_BBCPU", codes)
            self.assertIn("RECOMP_TESTS_LOCAL_RUNTIME_STUB", codes)
            self.assertIn("RECOMP_TESTS_MISSING_RUNTIME_LINK", codes)

    def test_859_bundle_target_rust_licences_and_licence_check_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "packaging/macos/bundle.sh", "python3 tools/rust_licences.py\n")
            _write(root, "tools/rust_licences.py", "CRATES = ()\n")
            _write(root, "tools/licence_check.py", "# empty\n")
            codes = {f["code"] for f in CHECKER.audit_apple_ci_vendored_bbcpu_and_licence_gates(root)}
            self.assertIn("MACOS_BUNDLE_MISSING_RUST_LICENCES_TARGET", codes)
            self.assertIn("RUST_LICENCES_MISSING_RECOMP", codes)
            self.assertIn("LICENCE_CHECK_MISSING_APPLE_SCANS", codes)

    def test_249_missing_manifest_and_wrong_commits_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            (root / "packaging/save-relay/uncharted-3.json").unlink()
            bad = _valid_manifest()
            bad["source_commit"] = "0" * 40
            bad["roles"] = ["save_sync"]
            _write(root, "packaging/save-relay/uncharted-1.json", json.dumps(bad))
            codes = {f["code"] for f in CHECKER.audit_m18_save_relay_every_build_umbrella(root)}
            self.assertIn("SAVE_RELAY_MISSING_GAME_MANIFEST", codes)
            self.assertIn("SAVE_RELAY_SOURCE_COMMIT_MISMATCH", codes)
            self.assertIn("SAVE_RELAY_MANIFEST_MISSING_DUAL_ROLE", codes)

    def test_249_ios_retirement_and_desktop_gate_violations_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            bad_matrix = _valid_matrix()
            bad_matrix["platforms"]["macos"] = {"gate": "1.x", "round_trip": "9.02"}
            bad_matrix["platforms"]["ios_ipados"] = {"status": "active", "gate": "1.0"}
            bad_matrix["platforms"]["android"] = {"gate": "1.x", "build_fallback": "none"}
            _write(root, "packaging/save-relay/platform-matrix.json", json.dumps(bad_matrix))
            codes = {f["code"] for f in CHECKER.audit_m18_save_relay_every_build_umbrella(root)}
            self.assertIn("SAVE_RELAY_DESKTOP_GATE_MISSING", codes)
            self.assertIn("SAVE_RELAY_IOS_RETIREMENT_VIOLATION", codes)
            self.assertIn("SAVE_RELAY_ANDROID_TRACKING_MISSING", codes)

    def test_249_slot1_only_sync_and_missing_flow_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/relay.rs", "pub fn sync_slot1() {}\n")
            codes = {f["code"] for f in CHECKER.audit_m18_save_relay_every_build_umbrella(root)}
            self.assertIn("SAVE_RELAY_SLOT1_ONLY_SYNC", codes)
            self.assertIn("SAVE_RELAY_FLOW_MISSING", codes)

    def test_838_shadps4_triage_stale_claims_and_missing_entries_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/shadps4-triage.md",
                "Screenshot and ImGui overlay removed. #4818 pending upstream. runtime_file.c\n",
            )
            codes = {f["code"] for f in CHECKER.audit_shadps4_triage_doc_accuracy(root)}
            self.assertIn("SHADPS4_TRIAGE_STALE_CLAIM", codes)
            self.assertIn("SHADPS4_TRIAGE_MISSING_ENTRY", codes)

    def test_834_apple_docs_unmarked_pre_adr0006_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/apple/overview.md",
                "Use Xcode signing over a cable. Synthetic Metal probe was not executed.\n",
            )
            codes = {f["code"] for f in CHECKER.audit_apple_docs_and_adr0006_alignment(root)}
            self.assertIn("APPLE_DOC_UNMARKED_PRE_ADR0006", codes)
            self.assertIn("APPLE_DOC_MISSING_ADR0006_ALIGNMENT", codes)

    def test_834_apple_docs_historical_marker_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/apple/overview.md",
                "See docs/adr/0006-apple-recompiled-metal.md for SideStore, lumen-emu, "
                "tests/apple_metal/, and macgametest/nathan-drake-collection-macos.\n"
                "Historical (superseded): Xcode signing over a cable.\n",
            )
            codes = {f["code"] for f in CHECKER.audit_apple_docs_and_adr0006_alignment(root)}
            self.assertEqual(codes, set())

    def test_833_readme_spec_and_pre_universal_drift_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "docs/README.md", "Follow the approved spec.\n")
            _write(root, "docs/BUILDING_LINUX.md", "git clone iannitram/uncharted_pc.git && bash run.sh\n")
            _write(root, "docs/resolution.md", "M21a is Windows-only.\n")
            codes = {f["code"] for f in CHECKER.audit_active_docs_pre_universal_and_mods_drift(root)}
            self.assertIn("DOCS_README_SPEC_APPROVAL_MISMATCH", codes)
            self.assertIn("ACTIVE_DOC_STALE_OR_DRIFTED", codes)
            self.assertIn("RESOLUTION_DOC_WINDOWS_ONLY_M21A", codes)

    def test_832_mods_bloodborne_leftovers_and_title_id_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/MODS.md",
                f'Use Bloodborne.xml with AppVer="01.09" and {SYNTHETIC_TITLE_ID}/{SYNTHETIC_DVDROOT}.\n',
            )
            codes = {f["code"] for f in CHECKER.audit_active_docs_pre_universal_and_mods_drift(root)}
            self.assertIn("ACTIVE_DOC_STALE_OR_DRIFTED", codes)
            self.assertIn("ACTIVE_DOC_BLOODBORNE_TITLE_ID", codes)
            self.assertIn("ACTIVE_DOC_DVDROOT_LEFTOVER", codes)

    def test_832_continue_screen_and_keyboard_prompts_drift_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "docs/continue-screen.md", "Uses Python launcher.\n")
            _write(root, "docs/keyboard-prompts.md", "runtime_pad.c keysym\n\n## Empty Heading\n")
            codes = {f["code"] for f in CHECKER.audit_active_docs_pre_universal_and_mods_drift(root)}
            self.assertIn("ACTIVE_DOC_STALE_OR_DRIFTED", codes)
            self.assertIn("KEYBOARD_PROMPTS_EMPTY_TRAILING_HEADING", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["finding_count"], 0)

            _write(root, "docs/PKG.md", "Run tests/test_pkg.py\n")
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_non_strict = CHECKER.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)
            payload2 = json.loads(buf2.getvalue())
            self.assertFalse(payload2["ok"])

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_strict = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
