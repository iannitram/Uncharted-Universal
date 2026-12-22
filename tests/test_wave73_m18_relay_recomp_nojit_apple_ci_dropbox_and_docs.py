# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 73 Wave 2 auditor contracts across 24 unit tests.
# How it fits: Loads the auditor in-process with zero skips and exercises live or synthetic fixtures.
# What to read next: tools/check_wave73_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parents[1]
TOOL_PATH = BASE_DIR / "tools" / "check_wave73_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py"
SPEC = importlib.util.spec_from_file_location("check_wave73_w2", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

SHA_A = "a" * 40
SHA_B = "b" * 40


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    lock = json.dumps({"save-relay": {"version": "v1.0.0-rc.3", "source_commit": SHA_A}})
    for rel in MOD.LOCK_FILES:
        _write(root, rel, lock)
    for idx in (1, 2, 3):
        manifest = {"format": 1, "id": f"uncharted-{idx}", "include": [f"SAVEDATA0{idx}/SAVE.DAT"]}
        _write(root, f"packaging/save-relay/uncharted-{idx}.json", json.dumps(manifest))
    _write(root, "crates/recomp/Cargo.toml", '[package]\nname = "uncharted_recomp"\nversion = "0.1.0"\n')
    for rel in MOD.RECOMP_MODULES:
        _write(root, rel, "// wave73 stub\n")
    _write(
        root,
        "crates/recomp/build.rs",
        'fn main() { let v = std::env::var("CARGO_CFG_TARGET_VENDOR"); let _ = ("apple", "aarch64", "apple/vendor", v); }\n',
    )
    _write(root, "tests/apple_nojit/run.sh", "#!/bin/sh\n# SPDX-License-Identifier: GPL-2.0-only\nBB_NO_JIT=1 bbcpu\n")
    _write(
        root,
        ".github/workflows/check.yml",
        "jobs:\n  apple-nojit-synthetic:\n    steps:\n      - run: tests/apple_nojit/run.sh\n  ios:\n    steps:\n      - run: cargo build --target aarch64-apple-ios -p uncharted_runtime\n",
    )
    _write(root, "packaging/macos/bundle.sh", "#!/bin/sh\npython3 packaging/rust_licences.py\ncp save-relay-LICENSE.txt out/\n")
    _write(root, "apple/ios/App/RelayHost.swift", "struct RelayHost {}\n")
    _write(root, "apple/ios/games.json", '{"games": []}\n')
    _write(root, "apple/tests/relay_host_test.sh", "#!/bin/sh\nexit 0\n")
    _write(root, "PIPELINE.md", "See SPEC.md and ROADMAP.md.\n")
    _write(root, "docs/README.md", "See SPEC.md and ROADMAP.md.\n")


class TestWave73Wave2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _seed_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _errors(self) -> list[MOD.Finding]:
        return [f for f in MOD.audit_repo(self.root) if f.severity == "error"]

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(argv)
        return rc, buf.getvalue()

    def test_01_clean_baseline_zero_findings(self) -> None:
        self.assertEqual(MOD.audit_repo(self.root), [])

    def test_02_missing_lock_file_error(self) -> None:
        (self.root / MOD.LOCK_FILES[0]).unlink()
        self.assertTrue(any(f.issue == "#249" for f in self._errors()))

    def test_03_invalid_lock_json_error(self) -> None:
        _write(self.root, MOD.LOCK_FILES[1], "{bad")
        self.assertTrue(any(f.issue == "#249" and "Invalid JSON" in f.message for f in self._errors()))

    def test_04_missing_save_relay_entry_error(self) -> None:
        _write(self.root, MOD.LOCK_FILES[2], "{}")
        self.assertTrue(any(f.issue == "#249" and "save-relay" in f.message for f in self._errors()))

    def test_05_bad_version_and_sha_error(self) -> None:
        _write(self.root, MOD.LOCK_FILES[3], json.dumps({"save-relay": {"version": "v2.0", "source_commit": "1234"}}))
        errs = [f.message for f in self._errors() if f.issue == "#249"]
        self.assertEqual(len(errs), 2)

    def test_06_lock_version_and_commit_drift_info_only(self) -> None:
        _write(self.root, MOD.LOCK_FILES[0], json.dumps({"save-relay": {"version": "v1.1.0", "source_commit": SHA_B}}))
        findings = MOD.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertEqual(len([f for f in findings if f.severity == "info"]), 2)

    def test_07_manifest_missing_error(self) -> None:
        (self.root / "packaging/save-relay/uncharted-2.json").unlink()
        self.assertTrue(any(f.issue == "#249" and "uncharted-2" in f.path for f in self._errors()))

    def test_08_manifest_schema_errors(self) -> None:
        _write(self.root, "packaging/save-relay/uncharted-3.json", json.dumps({"format": 2, "id": "wrong", "include": []}))
        errs = [f for f in self._errors() if f.issue == "#249" and "uncharted-3" in f.path]
        self.assertEqual(len(errs), 3)

    def test_09_recomp_cargo_wrong_name(self) -> None:
        _write(self.root, "crates/recomp/Cargo.toml", '[package]\nname = "other"\n')
        self.assertTrue(any(f.issue == "#946" for f in self._errors()))

    def test_10_recomp_missing_module(self) -> None:
        (self.root / "crates/recomp/src/guard.rs").unlink()
        self.assertTrue(any(f.issue == "#946" and "guard.rs" in f.path for f in self._errors()))

    def test_11_recomp_empty_module(self) -> None:
        _write(self.root, "crates/recomp/src/c_flags.rs", "   \n")
        self.assertTrue(any(f.issue == "#946" and "c_flags.rs" in f.path for f in self._errors()))

    def test_12_build_rs_missing_gate(self) -> None:
        _write(self.root, "crates/recomp/build.rs", "fn main() {}\n")
        self.assertTrue(any(f.issue == "#944" and f.severity == "error" for f in self._errors()))

    def test_13_build_rs_missing_vendor_dir_info(self) -> None:
        _write(self.root, "crates/recomp/build.rs", 'fn main() { let _ = ("CARGO_CFG_TARGET_VENDOR", "apple", "aarch64"); }\n')
        findings = MOD.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.issue == "#944" and f.severity == "info" for f in findings))

    def test_14_apple_nojit_spdx_missing(self) -> None:
        _write(self.root, "tests/apple_nojit/run.sh", "#!/bin/sh\nBB_NO_JIT=1 bbcpu\n")
        self.assertTrue(any(f.issue == "#860" and "SPDX" in f.message for f in self._errors()))

    def test_15_apple_nojit_missing_bbcpu(self) -> None:
        _write(self.root, "tests/apple_nojit/run.sh", "#!/bin/sh\n# SPDX-License-Identifier: GPL-2.0-only\necho ok\n")
        self.assertTrue(any(f.issue == "#860" and "bbcpu" in f.message for f in self._errors()))

    def test_16_ci_missing_nojit_job(self) -> None:
        _write(self.root, ".github/workflows/check.yml", "jobs:\n  ios:\n    steps:\n      - run: aarch64-apple-ios uncharted_runtime\n")
        self.assertTrue(any(f.issue == "#860" for f in self._errors()))

    def test_17_bundle_missing_licenses(self) -> None:
        _write(self.root, "packaging/macos/bundle.sh", "#!/bin/sh\necho hi\n")
        errs = [f for f in self._errors() if f.issue == "#859"]
        self.assertEqual(len(errs), 2)

    def test_18_bundle_accepts_indirect_relay_license(self) -> None:
        _write(self.root, "packaging/macos/bundle.sh", "#!/bin/sh\npython3 packaging/rust_licences.py\npython3 packaging/macos/bundle_relay.py\n")
        _write(self.root, "packaging/macos/bundle_relay.py", "from save_relay_common import stage_support_files\n")
        _write(self.root, "packaging/save_relay_common.py", 'FILES = ["save-relay-LICENSE.txt"]\n')
        self.assertEqual(self._errors(), [])

    def test_19_ios_ci_missing_runtime(self) -> None:
        _write(self.root, ".github/workflows/check.yml", "jobs:\n  apple-nojit-synthetic:\n    steps:\n      - run: tests/apple_nojit/run.sh\n  ios:\n    steps:\n      - run: cargo build --target aarch64-apple-ios\n")
        self.assertTrue(any(f.issue == "#859" and "uncharted_runtime" in f.message for f in self._errors()))

    def test_20_ios_relay_host_missing(self) -> None:
        (self.root / "apple/ios/games.json").unlink()
        self.assertTrue(any(f.issue == "#858" and "games.json" in f.path for f in self._errors()))

    def test_21_docs_missing_spec_or_roadmap(self) -> None:
        _write(self.root, "PIPELINE.md", "No links here.\n")
        errs = [f for f in self._errors() if f.issue == "#848"]
        self.assertEqual(len(errs), 2)

    def test_22_retired_root_paths_rejected(self) -> None:
        _write(self.root, "run.py", "print(1)\n")
        (self.root / "launcher").mkdir()
        errs = [f.path for f in self._errors() if f.issue == "#848"]
        self.assertEqual(sorted(errs), ["launcher", "run.py"])

    def test_23_cli_json_contract_and_aliases(self) -> None:
        rc1, out1 = self._run_cli(["--repo-root", str(self.root), "--strict", "--json"])
        rc2, out2 = self._run_cli(["--root", str(self.root), "--strict", "--json"])
        self.assertEqual((rc1, rc2), (0, 0))
        data = json.loads(out1)
        self.assertEqual(data, json.loads(out2))
        self.assertEqual(data["wave"], 73)
        self.assertEqual(data["issues"], list(MOD.ISSUES))
        self.assertTrue(data["clean"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["error_count"], 0)
        self.assertEqual(data["warning_count"], 0)
        self.assertEqual(len(data["checks"]), 7)

    def test_24_live_or_clean_root_passes_strict(self) -> None:
        target = BASE_DIR if (BASE_DIR / "Cargo.toml").is_file() else self.root
        rc, out = self._run_cli(["--repo-root", str(target), "--strict", "--json"])
        data = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertTrue(data["clean"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
