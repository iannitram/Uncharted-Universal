#!/usr/bin/env python3
# Teaching guide — What it does: Unit tests for tools/verify_fsr4_assets.py.
# How it fits: Called by cargo test / CMake / unittest test runners; coordinates with hashlib, json.
# What to read next: docs/code-map.md and build.sh.
"""Unit tests for tools/verify_fsr4_assets.py."""

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import verify_fsr4_assets  # noqa: E402


def build_valid_tree(root: Path, tiers: tuple[str, ...] = ("1080",)) -> None:
    root.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, dict[str, object]] = {}
    for name in verify_fsr4_assets.expected_files(tiers):
        path = root / name
        if name.endswith("_shader_manifest.json"):
            continue
        payload = f"payload:{name}".encode("utf-8")
        path.write_bytes(payload)
        if name != "LICENSE-FSR4-v07.txt":
            artifacts[name] = {
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
    for model in verify_fsr4_assets.MODELS:
        manifest = root / f"fsr4_model_v07_i8_{model}_shader_manifest.json"
        manifest.write_text(json.dumps({"artifacts": artifacts}), encoding="utf-8")


class VerifyFsr4AssetsTests(unittest.TestCase):
    def test_valid_tree_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fsr4_shaders"
            build_valid_tree(root, ("1080", "2160"))
            self.assertEqual(verify_fsr4_assets.verify_dir(root, ("1080", "2160")), [])

    def test_missing_directory_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            errors = verify_fsr4_assets.verify_dir(Path(tmp) / "missing", ("1080",))
            self.assertEqual(len(errors), 1)
            self.assertIn("missing asset directory", errors[0])

    def test_missing_and_empty_files_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fsr4_shaders"
            build_valid_tree(root, ("1080",))
            (root / "rcas.spv").unlink()
            (root / "spd_auto_exposure.spv").write_bytes(b"")
            errors = verify_fsr4_assets.verify_dir(root, ("1080",))
            joined = "\n".join(errors)
            self.assertIn("missing or empty: rcas.spv", joined)
            self.assertIn("missing or empty: spd_auto_exposure.spv", joined)

    def test_sha256_and_size_mismatch_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fsr4_shaders"
            build_valid_tree(root, ("1080",))
            (root / "rcas.spv").write_bytes(b"corrupted-different-size")
            same_len = b"X" * len(b"payload:spd_auto_exposure.spv")
            (root / "spd_auto_exposure.spv").write_bytes(same_len)
            errors = verify_fsr4_assets.verify_dir(root, ("1080",))
            joined = "\n".join(errors)
            self.assertIn("size mismatch for rcas.spv", joined)
            self.assertIn("sha256 mismatch for spd_auto_exposure.spv", joined)

    def test_corrupt_manifest_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fsr4_shaders"
            build_valid_tree(root, ("1080",))
            (root / "fsr4_model_v07_i8_native_shader_manifest.json").write_text("{bad", encoding="utf-8")
            errors = verify_fsr4_assets.verify_dir(root, ("1080",))
            self.assertTrue(any("invalid manifest" in e for e in errors))

    def test_list_mode_outputs_canonical_filenames_without_disk_files(self) -> None:
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"BB_FSR4_DIR": "/nonexistent/fsr4", "BB_FSR4_TIERS": "1080 2160"}):
            with mock.patch("sys.stdout", buf):
                rc = verify_fsr4_assets.main(["--list"])
        self.assertEqual(rc, 0)
        lines = buf.getvalue().splitlines()
        expected = verify_fsr4_assets.expected_files(("1080", "2160"))
        self.assertEqual(lines, expected)
        self.assertEqual(len(lines), 189)

    def test_list_mode_respects_tiers_flag(self) -> None:
        script = str(ROOT / "tools" / "verify_fsr4_assets.py")
        result = subprocess.run(
            [sys.executable, script, "--list", "--tiers", "1080"],
            capture_output=True,
            text=True,
            check=True,
        )
        lines = result.stdout.splitlines()
        self.assertEqual(lines, verify_fsr4_assets.expected_files(("1080",)))
        self.assertEqual(len(lines), 105)

    def test_fetch_script_delegates_to_verify_list(self) -> None:
        fetch_script = ROOT / "tools" / "fetch_fsr4_assets.sh"
        body = fetch_script.read_text(encoding="utf-8")
        self.assertIn("verify_fsr4_assets.py --list", body)
        self.assertNotIn("fsr4_model_v07_i8_", body)
        self.assertNotIn("seq 1 12", body)

        syntax = subprocess.run(
            ["bash", "-n", str(fetch_script)],
            env={**os.environ, "BASH_ENV": ""},
            capture_output=True,
            text=True,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fsr4 shaders"
            build_valid_tree(root, ("1080",))
            verify = subprocess.run(
                ["bash", str(fetch_script), "--verify"],
                cwd=tmp,
                env={**os.environ, "BASH_ENV": "", "BB_FSR4_DIR": str(root), "BB_FSR4_TIERS": "1080"},
                capture_output=True,
                text=True,
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)
            self.assertIn("105 files", verify.stdout)

            # Fetch mode with all files already present skips curl, exercises the --list loop,
            # handles spaces in BB_FSR4_DIR, and works when invoked outside the repo root.
            fetch = subprocess.run(
                ["bash", str(fetch_script)],
                cwd=tmp,
                env={**os.environ, "BASH_ENV": "", "BB_FSR4_DIR": str(root), "BB_FSR4_TIERS": "1080"},
                capture_output=True,
                text=True,
            )
            self.assertEqual(fetch.returncode, 0, fetch.stderr)
            self.assertIn("105 files", fetch.stdout)
            self.assertIn("(0 downloaded)", fetch.stdout)

            if os.name != "nt":
                # Missing python3 must fail closed via set -euo pipefail.
                no_py_bin = Path(tmp) / "no_py_bin"
                no_py_bin.mkdir()
                for tool in ("dirname", "mkdir"):
                    resolved = shutil.which(tool)
                    if resolved:
                        (no_py_bin / tool).symlink_to(resolved)
                bash_bin = shutil.which("bash") or "/bin/bash"
                missing_py = subprocess.run(
                    [bash_bin, str(fetch_script)],
                    cwd=tmp,
                    env={"PATH": str(no_py_bin), "BASH_ENV": "", "BB_FSR4_DIR": str(root), "BB_FSR4_TIERS": "1080"},
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(missing_py.returncode, 0)


if __name__ == "__main__":
    unittest.main()
