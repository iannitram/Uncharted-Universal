# Teaching guide — What it does: Unit tests for tools/check_legacy_saves_and_release_gates.py covering #1022, #913, #859, and #828.
# How it fits: Verifies report-mode JSON exit 0 and --strict exit codes (1 on defective fixture, 0 on clean fixture).
# What to read next: tools/check_legacy_saves_and_release_gates.py.
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "check_legacy_saves_and_release_gates.py"


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "crates/core/src/saves.rs",
        "pub fn save_prefix() -> &'static str { \"SAVEDATA01\" }\n"
        "pub fn relay_saves_dir() {}\n"
        "pub fn split_saves() { /* legacy uncharted_pc #83 compat */ }\n",
    )
    _write(
        root,
        "tools/ci_unittest.py",
        'parser.add_argument("--platform", choices=("linux", "windows", "macos"), required=True)\n',
    )
    _write(
        root,
        "tools/expected-test-skips.json",
        json.dumps({"linux": [], "windows": [], "macos": []}),
    )
    _write(
        root,
        "tools/check_no_game_data.sh",
        "case \"$target\" in *.tar.gz|*.tgz|*.AppDir|*.zip) ;; esac\n",
    )
    _write(
        root,
        "packaging/linux/package.sh",
        "bash tools/check_no_game_data.sh dist/uncharted-linux.tar.gz\n",
    )
    _write(
        root,
        "packaging/windows/package.sh",
        "bash tools/check_no_game_data.sh dist/uncharted-windows.zip\n",
    )
    _write(
        root,
        "tests/apple_nojit/run.sh",
        "VENDOR_BBCPU=apple/vendor/bbcpu\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "python3 packaging/rust_licences.py --target aarch64-apple-darwin out.txt\n",
    )
    _write(
        root,
        "packaging/rust_licences.py",
        'SHIPPED = ("uncharted-app", "uncharted_cli", "uncharted_runtime", "uncharted_recomp")\n',
    )
    _write(
        root,
        "packaging/licence_check.py",
        'APPLE_DIRS = ("apple/", "crates/recomp")\n',
    )
    _write(root, "crates/core/src/lib.rs", "//! Implemented launcher core engine.\n")
    _write(root, "crates/runtime/src/lib.rs", "//! Implemented runtime and game loader.\n")
    _write(root, "crates/runtime/src/memory.rs", "//! AppleHost implements Host via mmap.\n")
    _write(root, "crates/runtime/src/memory/linux.rs", "//! Uses bbgpu_fault_recover.\n")
    _write(
        root,
        "docs/code-map.md",
        "- App VMs: vm/about.rs, vm/fleet.rs, vm/mod.rs\n",
    )


def _populate_defective_fixture(root: Path) -> None:
    _write(root, "crates/core/src/saves.rs", "pub fn noop() {}\n")
    _write(
        root,
        "tools/ci_unittest.py",
        'parser.add_argument("--platform", choices=("linux",), required=True)\n',
    )
    _write(root, "tools/expected-test-skips.json", json.dumps({"linux": []}))
    _write(
        root,
        "tools/check_no_game_data.sh",
        "case \"$target\" in *.zip) ;; esac\n",
    )
    _write(root, "packaging/linux/package.sh", "tar -czf dist/uncharted-linux.tar.gz out/\n")
    _write(root, "packaging/windows/package.sh", "zip -r dist/uncharted-windows.zip out/\n")
    _write(
        root,
        "tests/apple_nojit/run.sh",
        "git clone https://github.com/bloodborne-native/bbcpu.git\n",
    )
    _write(root, "packaging/macos/bundle.sh", "python3 packaging/rust_licences.py out.txt\n")
    _write(
        root,
        "packaging/rust_licences.py",
        'SHIPPED = ("uncharted-app", "uncharted_cli", "uncharted_runtime")\n',
    )
    _write(root, "packaging/licence_check.py", 'APPLE_DIRS = ("apple/",)\n')
    _write(root, "crates/core/src/lib.rs", "//! app/ planned, no dependencies.\n")
    _write(
        root,
        "crates/runtime/src/lib.rs",
        "//! loader are still pending. has no game loader yet. # Remaining planned modules\n",
    )
    _write(
        root,
        "crates/runtime/src/memory.rs",
        "//! macOS and iOS build the table only.\n",
    )
    _write(
        root,
        "crates/runtime/src/memory/linux.rs",
        "//! it is in `src/runtime_fault.c`.\n",
    )
    _write(root, "docs/code-map.md", "- App VMs: vm/settings.rs\n")


class TestLegacySavesAndReleaseGates(unittest.TestCase):
    def test_report_mode_exits_zero_and_valid_schema(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(REPO_ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema_version"], 1)
        ids = {chk["id"] for chk in data["checks"]}
        self.assertEqual(
            ids,
            {
                "per_game_save_folders_1022",
                "cross_platform_ci_unittest_and_m9_gates_913",
                "apple_ci_nojit_and_licence_gates_859",
                "crate_root_docstrings_and_vm_codemap_828",
            },
        )
        self.assertEqual(data["summary"]["total"], 4)

    def test_clean_synthetic_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 0)
            self.assertEqual(data["summary"]["passed"], 4)

    def test_defective_synthetic_fixture_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 4)
            self.assertEqual(data["summary"]["passed"], 0)


if __name__ == "__main__":
    unittest.main()
