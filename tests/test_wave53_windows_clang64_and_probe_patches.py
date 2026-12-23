# Teaching guide — What it does: Unit tests for Wave 53 Windows CLANG64/gnullvm, Stage 3.17e C deletion, and 7 probe.c patches checker.
# How it fits: Wave Train 23 (Wave 53, Wave 3) stdlib-only unittest suite for #639, #641, #626, #628, #619, #877, #911 (GPL-2.0-only).
# What to read next: tools/check_wave53_windows_clang64_and_probe_patches.py and docs/wave53-apple-arm64-hle-and-win32-clang64-plan.md.

"""In-process unittest suite for check_wave53_windows_clang64_and_probe_patches."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave53_windows_clang64_and_probe_patches.py"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_wave53_windows_clang64_and_probe_patches", CHECKER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


def _populate_clean_repo(root: Path, patches: tuple[str, ...]) -> None:
    _write(
        root,
        "packaging/windows/package.sh",
        "#!/usr/bin/env bash\n"
        "export CARGO_TARGET_DIR=\"$PWD/target-pkg\"\n"
        "cargo build --target x86_64-pc-windows-gnullvm --release\n"
        "cp out/uncharted-run.exe bin/uncharted-run.exe\n"
        "ldd bin/uncharted-run.exe\n",
    )
    _write(
        root,
        "packaging/windows/README.md",
        "Run cargo test --workspace --target x86_64-pc-windows-gnullvm with CARGO_BUILD_JOBS=4.\n",
    )
    _write(
        root,
        "crates/runtime/tests/header.rs",
        "#[test] fn has_win32() { assert!(HEADER.contains(\"_WIN32\")); }\n",
    )
    _write(
        root,
        "crates/runtime/c/uncharted_run_main.c",
        "// M20 exception retained for Windows entry wrapper.\nint main(void) { return 0; }\n",
    )
    patch_lines = "\n".join(f"static void {name}(void) {{}}" for name in patches)
    _write(root, "src/probe.c", patch_lines + "\n")
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        "\n".join(f"fn {name}() {{}}" for name in patches) + "\n// mallopt(M_ARENA_MAX, 1)\n",
    )
    _write(
        root,
        "crates/runtime/build.rs",
        'fn main() { println!("cargo:rustc-link-arg=-no-pie"); }\n',
    )
    _write(
        root,
        "packaging/linux/package.sh",
        "#!/usr/bin/env bash\nUNCHARTED_GPU_BUILD=1 bash packaging/rust_faces.sh\n",
    )


class TestWave53WindowsClang64AndProbePatches(unittest.TestCase):
    def setUp(self) -> None:
        self.checker = _load_checker()

    def test_module_metadata_and_license_hygiene(self) -> None:
        self.assertEqual(self.checker.SCHEMA_VERSION, 1)
        self.assertEqual(self.checker.WAVE, 53)
        self.assertEqual(self.checker.ISSUES, [639, 641, 626, 628, 619, 877, 911])
        self.assertEqual(self.checker.CHECKER_ISSUES, self.checker.ISSUES)
        self.assertEqual(len(self.checker.PROBE_CRITICAL_GUEST_PATCHES), 7)
        self.assertEqual(len(self.checker.UNLINKED_STAGE317E_C_FILES), 5)
        self.assertNotIn(_FORBIDDEN_LICENSE, CHECKER_PATH.read_text(encoding="utf-8"))

    def test_find_missing_probe_patches_helper(self) -> None:
        all_patches = self.checker.PROBE_CRITICAL_GUEST_PATCHES
        probe_text = "\n".join(all_patches)
        rust_partial = "\n".join(all_patches[:3])
        missing = self.checker.find_missing_probe_patches_in_rust_loader(probe_text, rust_partial)
        self.assertEqual(missing, list(all_patches[3:]))
        self.assertEqual(
            self.checker.find_missing_probe_patches_in_rust_loader(probe_text, probe_text),
            [],
        )

    def test_clean_synthetic_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            report = self.checker.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(len(report["checks"]), 4)

    def test_flags_cargo_face_runtime_and_msvc_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            _write(
                root,
                "packaging/windows/package.sh",
                "#!/usr/bin/env bash\n"
                "export CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS='-C opt-level=3'\n"
                'python3 packaging/rust_licences.py --target "$rust_host"\n'
                "cp target/release/uncharted-run.exe bin/uncharted-run.exe\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("WINDOWS_PACKAGE_SHIPS_CARGO_FACE_RUNTIME", codes)
            self.assertIn("WINDOWS_FACES_DEFAULT_TO_MSVC_HOST", codes)

    def test_flags_shared_target_dir_and_missing_jobs_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            _write(
                root,
                "packaging/windows/package.sh",
                "#!/usr/bin/env bash\ncargo build --target x86_64-pc-windows-gnullvm --release\n",
            )
            _write(
                root,
                "packaging/windows/README.md",
                "Build tests for x86_64-pc-windows-gnullvm without mentioning jobs.\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("WINDOWS_PACKAGE_SHARED_CARGO_TARGET_DIR", codes)
            self.assertIn("WINDOWS_DOCS_MISSING_GNULLVM_JOBS_CAP", codes)

    def test_flags_unlinked_stage317e_c_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            _write(root, "src/runtime_memory.c", "void legacy(void) {}\n")
            _write(root, "src/red_zone.c", "void legacy_rz(void) {}\n")
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("UNLINKED_STAGE317E_C_FILE_PRESENT", codes)
            self.assertEqual(report["finding_count"], 2)

    def test_flags_missing_win32_header_test_and_m20_ruling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            _write(root, "crates/runtime/tests/header.rs", "#[test] fn ok() {}\n")
            _write(root, "crates/runtime/c/uncharted_run_main.c", "int main(void) { return 0; }\n")
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("HEADER_TEST_MISSING_WIN32_ASSERTION", codes)
            self.assertIn("WIN32_C_MAIN_MISSING_M20_RULING", codes)

    def test_flags_unported_probe_patches_no_pie_and_linux_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            _write(root, "crates/runtime/src/loader/entry.rs", "fn patch_collection_skip() {}\n")
            _write(root, "crates/runtime/build.rs", "fn main() {}\n")
            _write(
                root,
                "packaging/linux/package.sh",
                "#!/usr/bin/env bash\nbash packaging/rust_faces.sh\ncp bb-probe bin/\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("UNPORTED_PROBE_GAMEPLAY_PATCHES", codes)
            self.assertIn("LINUX_RUNTIME_MISSING_NO_PIE_OR_MALLOPT", codes)
            self.assertIn("LINUX_PACKAGE_MISSING_GPU_LINKED_RUNNER", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.checker.PROBE_CRITICAL_GUEST_PATCHES)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            _write(root, "src/cpu_patch.c", "void old(void) {}\n")
            buf_non_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_non_strict):
                rc_non_strict = self.checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)
            self.assertFalse(json.loads(buf_strict.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
