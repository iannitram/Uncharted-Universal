# Teaching guide — What it does: Unit tests for the Wave 63 Wave 4 auditor (24 tests, stdlib only, in-process CLI).
# How it fits: Verifies clean fixtures, targeted failure modes for #77/#78/#250/#851/#930/#823/#828, hygiene gates, Rust lifetimes, and CLI flags.
# What to read next: tools/check_wave63_handheld_acceptance_android_relay_msys2_and_docstrings.py.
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
AUDITOR_PATH = TOOLS_DIR / "check_wave63_handheld_acceptance_android_relay_msys2_and_docstrings.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave63_wave4", AUDITOR_PATH)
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
        "crates/core/src/logs.rs",
        'pub const PLAYTHROUGH_FILE: &str = "playthrough.jsonl";\n',
    )
    _write(
        root,
        "SPEC.md",
        "# Spec\nTarget handheld envelope: 20 W in SteamOS Game Mode at 30 Hz or 60 Hz.\n",
    )
    _write(
        root,
        "docs/acceptance/u2-handheld.md",
        "commit: abc123\npreset: 30Hz\navg_fps: 30.0\nBB_FRAME_STATS=1\nmid-game save reload: ok\ncredits roll: ok\nblockers: #109 #62\n",
    )
    _write(
        root,
        "docs/acceptance/u3-handheld.md",
        "commit: def456\npreset: 60Hz\navg_fps: 60.0\nBB_FRAME_STATS=1\nmid-game save reload: ok\ncredits roll: ok\nblockers: #63 #64\n",
    )
    lock_payload = {
        "components": [
            {
                "name": "save-relay",
                "tag": "v1.0.0-rc.3",
                "commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
                "build_from_source": True,
                "target": "aarch64-linux-android",
                "features": ["ffi"],
            }
        ]
    }
    _write(root, "android/components.lock.json", json.dumps(lock_payload, indent=2))
    _write(root, "android/LICENSES.md", "# Licenses\nsave-relay: MIT\n")
    for idx in (1, 2, 3):
        _write(root, f"packaging/save-relay/uncharted-{idx}.json", f'{{"game": "u{idx}"}}\n')
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        "<manifest><provider android:name=\"SharedTokenProvider\"/></manifest>\n",
    )
    _write(
        root,
        "android/apk/native/save_relay_jni.c",
        "/* pre-launch pull, post-quit push, conflict UI, offline fallback */\nvoid jni_sync(void) {}\n",
    )
    _write(root, "android/apk/CMakeLists.txt", "add_library(relay SHARED native/save_relay_jni.c)\n")
    _write(root, "android/apk/src/driver.rs", "pub fn pkg() -> &'static str { \"org.uncharted.u1\" }\n")
    _write(root, "android/apk/README.md", "# Thin per-game APKs\nBuilt via build_apks.sh.\n")
    _write(root, "android/README.md", "# Android\nUses save-relay and build_apks.sh.\n")
    _write(
        root,
        "packaging/windows/msys2-deps.txt",
        "make\nnasm\nmingw-w64-clang-x86_64-cmake\nmingw-w64-clang-x86_64-ninja\n",
    )
    _write(root, "packaging/windows/install_msys2_deps.sh", "#!/usr/bin/env bash\n# reads msys2-deps.txt\n")
    _write(root, ".github/workflows/build.yml", "name: build\nsteps:\n  - run: bash packaging/windows/install_msys2_deps.sh\n")
    _write(root, ".github/workflows/check.yml", "name: check\nsteps:\n  - run: bash packaging/windows/install_msys2_deps.sh\n")
    _write(root, "packaging/windows/README.md", "Run `packaging/windows/install_msys2_deps.sh`.\n")
    _write(
        root,
        "crates/core/src/launch.rs",
        "//! Launch orchestration using Relay and Runner traits.\npub trait Runner {}\n",
    )
    _write(
        root,
        "crates/cli/src/main.rs",
        "//! Usage: uncharted-cli <prepare|launch|playtest>\nfn main() {}\n",
    )
    _write(
        root,
        "docs/code-map.md",
        "- hub_bundle.rs\n- hub_discover.rs\n- hub_service.rs\n- vm/about.rs\n- vm/fleet.rs\n- vm/mod.rs\n",
    )
    _write(root, "crates/core/src/lib.rs", "//! Core launcher crate.\npub mod launch;\n")
    _write(root, "crates/runtime/src/lib.rs", "//! Runtime crate with loader and savedata ABI.\npub mod memory;\n")
    _write(root, "crates/runtime/Cargo.toml", '[package]\nname = "runtime"\ndescription = "Guest runtime"\n')
    _write(root, "crates/runtime/src/memory.rs", "//! Memory manager with AppleHost support.\n")
    _write(root, "crates/runtime/src/memory/linux.rs", "//! Linux fault handler in Rust.\n")


class Wave63Wave4AuditorTests(unittest.TestCase):
    def _run_in_temp(self, mutate=None, issue_filter=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            if mutate is not None:
                mutate(root)
            return AUDITOR.run_audit(root, issue_filter=issue_filter)

    def test_clean_repo_passes_with_zero_findings(self) -> None:
        self.assertEqual(self._run_in_temp(), [])

    def test_77_missing_playthrough_writer_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/core/src/logs.rs", "pub fn init() {}\n"),
            issue_filter={77},
        )
        self.assertIn("U2_PLAYTHROUGH_WRITER_MISSING", {f.code for f in findings})

    def test_77_missing_power_ceiling_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "SPEC.md", "# Spec\nHandheld at 30 Hz.\n"),
            issue_filter={77},
        )
        self.assertIn("U2_POWER_CEILING_MISSING", {f.code for f in findings})

    def test_77_incomplete_schema_and_untracked_blockers(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "docs/acceptance/u2-handheld.md", "commit: abc\npreset: 30Hz\n"),
            issue_filter={77},
        )
        codes = {f.code for f in findings}
        self.assertIn("U2_SCHEMA_FIELDS_MISSING", codes)
        self.assertIn("U2_BLOCKERS_UNTRACKED", codes)

    def test_78_missing_playthrough_writer_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: (r / "crates/core/src/logs.rs").unlink(),
            issue_filter={78},
        )
        self.assertIn("U3_LOGS_FILE_MISSING", {f.code for f in findings})

    def test_78_incomplete_schema_and_untracked_blockers(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "docs/acceptance/u3-handheld.md", "commit: def\n"),
            issue_filter={78},
        )
        codes = {f.code for f in findings}
        self.assertIn("U3_SCHEMA_FIELDS_MISSING", codes)
        self.assertIn("U3_BLOCKERS_UNTRACKED", codes)

    def test_250_invalid_lockfile_json_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "android/components.lock.json", "{bad json"),
            issue_filter={250},
        )
        self.assertIn("ANDROID_LOCK_INVALID_JSON", {f.code for f in findings})

    def test_250_lock_pin_mismatch_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "android/components.lock.json",
                json.dumps({"name": "save-relay", "tag": "v0.9.0", "build_from_source": False}),
            ),
            issue_filter={250},
        )
        self.assertIn("ANDROID_LOCK_PIN_MISMATCH", {f.code for f in findings})

    def test_250_missing_game_config_and_license_notice(self) -> None:
        def mutate(r: Path) -> None:
            (r / "packaging/save-relay/uncharted-2.json").unlink()
            _write(r, "android/LICENSES.md", "# Licenses\n")

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={250})}
        self.assertIn("ANDROID_GAME_CONFIG_MISSING", codes)
        self.assertIn("ANDROID_LICENSES_NOTICE_MISSING", codes)

    def test_250_retired_bridge_compiled_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "android/apk/CMakeLists.txt", "add_library(relay SHARED save_relay_bridge.cpp)\n"),
            issue_filter={250},
        )
        self.assertIn("ANDROID_RETIRED_BRIDGE_COMPILED", {f.code for f in findings})

    def test_250_incomplete_relay_flow_and_missing_shared_token(self) -> None:
        def mutate(r: Path) -> None:
            _write(r, "android/apk/native/save_relay_jni.c", "void pull_only(void) {}\n")
            _write(r, "android/apk/AndroidManifest.xml.in", "<manifest/>\n")

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={250})}
        self.assertIn("ANDROID_RELAY_FLOW_INCOMPLETE", codes)
        self.assertIn("ANDROID_SHARED_TOKEN_MISSING", codes)

    def test_851_orphaned_single_manifest_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "android/apk/AndroidManifest.xml", "<manifest/>\n"),
            issue_filter={851},
        )
        self.assertIn("ANDROID_ORPHANED_SINGLE_MANIFEST", {f.code for f in findings})

    def test_851_single_apk_test_path_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "android/apk/src/driver.rs", 'let id = "org.uncharted.universal";\n'),
            issue_filter={851},
        )
        self.assertIn("ANDROID_SINGLE_APK_TEST_PATH", {f.code for f in findings})

    def test_851_stale_packaging_doc_and_missing_readme_docs(self) -> None:
        def mutate(r: Path) -> None:
            _write(
                r,
                "android/apk/README.md",
                "Full NDK/SDK APK packaging arrives in Stages 7.04-7.06.\n",
            )
            _write(r, "android/README.md", "# Android\n")

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={851})}
        self.assertIn("ANDROID_STALE_PACKAGING_DOC", codes)
        self.assertIn("ANDROID_README_MISSING_RELAY_DOCS", codes)

    def test_930_missing_core_tools_in_msys2_deps(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "packaging/windows/msys2-deps.txt", "mingw-w64-clang-x86_64-cmake\n"),
            issue_filter={930},
        )
        self.assertIn("MSYS2_CORE_TOOL_MISSING", {f.code for f in findings})

    def test_930_inline_duplicate_pacman_flagged(self) -> None:
        pkgs = " ".join(f"mingw-w64-clang-x86_64-p{i}" for i in range(6))
        findings = self._run_in_temp(
            lambda r: _write(r, ".github/workflows/build.yml", f"run: pacman -S --noconfirm {pkgs}\n"),
            issue_filter={930},
        )
        self.assertIn("MSYS2_INLINE_DUPLICATE_PACMAN", {f.code for f in findings})

    def test_930_workflow_bypasses_script_warning(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, ".github/workflows/check.yml", "uses: msys2/setup-msys2@v2\n"),
            issue_filter={930},
        )
        self.assertIn("MSYS2_WORKFLOW_BYPASSES_SCRIPT", {f.code for f in findings})

    def test_823_stale_launch_docstring_and_missing_playtest(self) -> None:
        def mutate(r: Path) -> None:
            _write(r, "crates/core/src/launch.rs", "//! Wraps run.py and runtime_services.c\n")
            _write(r, "crates/cli/src/main.rs", "//! Usage: cli <launch>\n")

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={823})}
        self.assertIn("LAUNCH_DOCSTRING_STALE", codes)
        self.assertIn("LAUNCH_TRAIT_NOTE_MISSING", codes)
        self.assertIn("CLI_USAGE_MISSING_PLAYTEST", codes)

    def test_823_codemap_missing_hub_discover(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "docs/code-map.md", "- hub_bundle.rs\n- hub_service.rs\n"),
            issue_filter={823},
        )
        self.assertIn("CODEMAP_MISSING_HUB_DISCOVER", {f.code for f in findings})

    def test_828_stale_core_and_runtime_docstrings(self) -> None:
        def mutate(r: Path) -> None:
            _write(r, "crates/core/src/lib.rs", "//! Skeleton (2026-11-01) with no dependencies.\n")
            _write(r, "crates/runtime/src/lib.rs", "//! Only --probe is built; no game loader yet.\n")
            _write(r, "crates/runtime/Cargo.toml", 'description = "no game loader yet"\n')

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={828})}
        self.assertIn("CORE_LIB_DOCSTRING_STALE", codes)
        self.assertIn("RUNTIME_LIB_DOCSTRING_STALE", codes)
        self.assertIn("RUNTIME_CARGO_STALE", codes)

    def test_828_stale_memory_docs_and_missing_vm_modules(self) -> None:
        def mutate(r: Path) -> None:
            _write(r, "crates/runtime/src/memory.rs", "//! build the table only\n")
            _write(r, "crates/runtime/src/memory/linux.rs", "//! see src/runtime_fault.c\n")
            _write(r, "docs/code-map.md", "- hub_discover.rs\n")

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={828})}
        self.assertIn("MEMORY_DOCSTRING_STALE", codes)
        self.assertIn("MEMORY_LINUX_STALE", codes)
        self.assertIn("CODEMAP_MISSING_VM_MODULES", codes)

    def test_hygiene_flags_title_id_dump_root_and_license(self) -> None:
        bad_id = "CU" + "SA" + "00001"
        bad_root = "dvdroot_" + "ps4"
        bad_lic = "GPL-" + "3.0"
        findings = self._run_in_temp(
            lambda r: _write(r, "SPEC.md", f"20 W 30 Hz {bad_id} {bad_root} {bad_lic}\n"),
            issue_filter={77},
        )
        codes = {f.code for f in findings}
        self.assertIn("HYGIENE_TITLE_ID", codes)
        self.assertIn("HYGIENE_LEGACY_DUMP_ROOT", codes)
        self.assertIn("HYGIENE_FORBIDDEN_LICENSE", codes)

    def test_rust_lifetime_safe_brace_extraction(self) -> None:
        src = "pub fn borrow<'a>(x: &'a mut str) -> &'a str { let c = '{'; let _ = c; x }"
        brace = src.index("{")
        extracted = AUDITOR.extract_brace_body(src, brace)
        self.assertEqual(extracted, "{ let c = '{'; let _ = c; x }")

    def test_cli_issue_filter_unknown_exit2_json_and_strict_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--issue", "9999"])
            self.assertEqual(rc, 2)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["finding_count"], 0)
            self.assertEqual(payload["issues"], list(AUDITOR.ISSUES))

            _write(root, "crates/cli/src/main.rs", "//! Usage: cli <launch>\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_relaxed = AUDITOR.main(["--repo-root", str(root), "--issue", "823", "--json"])
            self.assertEqual(rc_relaxed, 0)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_strict = AUDITOR.main(["--repo-root", str(root), "--issue", "823", "--strict-warnings"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
