# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 69 Wave 2 auditor across 24 positive and negative cases.
# How it fits: Loads the auditor via importlib into sys.modules before running isolated temp-repo mutations.
# What to read next: tools/check_wave69_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py for rule definitions.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave69_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py"
)
SPEC = importlib.util.spec_from_file_location("wave69_w2_auditor", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = AUDITOR
SPEC.loader.exec_module(AUDITOR)

VALID_COMMIT = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
ALT_COMMIT = "0f1e2d3c4b5a69788796a5b4c3d2e1f001122334"


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_valid_repo(root: Path) -> None:
    lock_payload = json.dumps(
        {"save-relay": {"version": "v1.0.0-rc.3", "source_commit": VALID_COMMIT}},
        indent=2,
    )
    for rel in AUDITOR.LOCK_FILES:
        _write(root, rel, lock_payload)

    for idx in (1, 2, 3):
        manifest = json.dumps(
            {
                "format": 1,
                "id": f"uncharted-{idx}",
                "include": [f"SAVEDATA0{idx}", "param.sfo"],
            },
            indent=2,
        )
        _write(root, f"packaging/save-relay/uncharted-{idx}.json", manifest)

    _write(root, "crates/recomp/Cargo.toml", '[package]\nname = "uncharted_recomp"\n')
    for rel in AUDITOR.RECOMP_MODULES:
        _write(root, rel, "// synthetic recomp module\n")

    _write(
        root,
        "crates/recomp/build.rs",
        (
            "fn main() {\n"
            '  let vendor = std::env::var("CARGO_CFG_TARGET_VENDOR").unwrap_or_default();\n'
            '  let arch = std::env::var("CARGO_CFG_TARGET_ARCH").unwrap_or_default();\n'
            '  if vendor == "apple" && arch == "aarch64" {\n'
            '    let _dir = "apple/vendor";\n'
            "  }\n"
            "}\n"
        ),
    )
    _write(
        root,
        "tests/apple_nojit/run.sh",
        (
            "#!/usr/bin/env bash\n"
            "# SPDX-License-Identifier: GPL-2.0-only\n"
            "BB_JIT=0 ./bbcpu --synthetic\n"
        ),
    )
    _write(
        root,
        ".github/workflows/check.yml",
        (
            "jobs:\n"
            "  apple-nojit-synthetic:\n"
            "    steps:\n"
            "      - run: bash tests/apple_nojit/run.sh\n"
            "  ios:\n"
            "    steps:\n"
            "      - run: cargo build -p uncharted_runtime --lib --target aarch64-apple-ios\n"
        ),
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        (
            "#!/usr/bin/env bash\n"
            "python3 tools/rust_licences.py > LICENCES.txt\n"
            "cp save-relay-LICENSE.txt dist/\n"
        ),
    )
    _write(root, "apple/ios/App/RelayHost.swift", "import Foundation\nfinal class RelayHost {}\n")
    _write(root, "apple/ios/games.json", '{"games": ["uncharted-1"]}\n')
    _write(root, "apple/tests/relay_host_test.sh", "#!/usr/bin/env bash\necho ok\n")
    _write(root, "PIPELINE.md", "# Pipeline\nSee SPEC.md and ROADMAP.md.\n")
    _write(root, "docs/README.md", "# Docs\nSee SPEC.md and ROADMAP.md.\n")


class TestWave69Wave2Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _build_valid_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _errors(self) -> list:
        return [f for f in AUDITOR.audit_repo(self.root) if f.severity == "error"]

    def test_01_valid_repo_has_zero_errors(self) -> None:
        self.assertEqual(AUDITOR.audit_repo(self.root), [])

    def test_02_249_missing_lock_file(self) -> None:
        (self.root / "apple/ios/components.lock.json").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "apple/ios" in f.path for f in errs))

    def test_03_249_invalid_lock_json(self) -> None:
        _write(self.root, "packaging/linux/components.lock.json", "{not-json")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "Invalid JSON" in f.message for f in errs))

    def test_04_249_bad_save_relay_version(self) -> None:
        payload = json.dumps({"save-relay": {"version": "v0.9.0", "source_commit": VALID_COMMIT}})
        _write(self.root, "packaging/macos/components.lock.json", payload)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "v1." in f.message for f in errs))

    def test_05_249_bad_source_commit_hex(self) -> None:
        payload = json.dumps({"save-relay": {"version": "v1.0.0-rc.3", "source_commit": "deadbeef"}})
        _write(self.root, "packaging/windows/components.lock.json", payload)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "40-hex" in f.message for f in errs))

    def test_06_249_lock_drift_reports_info_only(self) -> None:
        payload = json.dumps({"save-relay": {"version": "v1.0.1", "source_commit": ALT_COMMIT}})
        _write(self.root, "apple/ios/components.lock.json", payload)
        findings = AUDITOR.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.severity == "info" and f.issue == "#249" for f in findings))

    def test_07_249_manifest_wrong_id(self) -> None:
        manifest = json.dumps({"format": 1, "id": "wrong-id", "include": ["SAVEDATA02"]})
        _write(self.root, "packaging/save-relay/uncharted-2.json", manifest)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "uncharted-2" in f.message for f in errs))

    def test_08_249_manifest_missing_savedata_slot(self) -> None:
        manifest = json.dumps({"format": 1, "id": "uncharted-3", "include": ["SAVEDATA01"]})
        _write(self.root, "packaging/save-relay/uncharted-3.json", manifest)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "SAVEDATA03" in f.message for f in errs))

    def test_09_249_manifest_bad_format(self) -> None:
        manifest = json.dumps({"format": 2, "id": "uncharted-1", "include": ["SAVEDATA01"]})
        _write(self.root, "packaging/save-relay/uncharted-1.json", manifest)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#249" and "format" in f.message for f in errs))

    def test_10_946_wrong_package_name(self) -> None:
        _write(self.root, "crates/recomp/Cargo.toml", '[package]\nname = "other_crate"\n')
        errs = self._errors()
        self.assertTrue(any(f.issue == "#946" and "uncharted_recomp" in f.message for f in errs))

    def test_11_946_missing_pipeline_rs(self) -> None:
        (self.root / "crates/recomp/src/pipeline.rs").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#946" and "pipeline.rs" in f.path for f in errs))

    def test_12_946_empty_guard_rs(self) -> None:
        _write(self.root, "crates/recomp/src/guard.rs", "   \n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#946" and "guard.rs" in f.path for f in errs))

    def test_13_944_missing_apple_target_gate(self) -> None:
        _write(root=self.root, rel_path="crates/recomp/build.rs", content='fn main() { let _ = "apple/vendor"; }\n')
        errs = self._errors()
        self.assertTrue(any(f.issue == "#944" and "CARGO_CFG_TARGET_VENDOR" in f.message for f in errs))

    def test_14_944_missing_build_rs(self) -> None:
        (self.root / "crates/recomp/build.rs").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#944" and "build.rs" in f.path for f in errs))

    def test_15_860_missing_runner_spdx(self) -> None:
        _write(self.root, "tests/apple_nojit/run.sh", "#!/usr/bin/env bash\nBB_JIT=0 ./bbcpu\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#860" and "GPL-2.0-only" in f.message for f in errs))

    def test_16_860_missing_nojit_job_in_ci(self) -> None:
        _write(
            self.root,
            ".github/workflows/check.yml",
            "jobs:\n  ios:\n    steps:\n      - run: cargo build -p uncharted_runtime --lib --target aarch64-apple-ios\n",
        )
        errs = self._errors()
        self.assertTrue(any(f.issue == "#860" and "apple-nojit-synthetic" in f.message for f in errs))

    def test_17_859_missing_save_relay_license(self) -> None:
        _write(self.root, "packaging/macos/bundle.sh", "python3 tools/rust_licences.py\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#859" and "save-relay-LICENSE.txt" in f.message for f in errs))

    def test_18_859_missing_ios_target_in_ci(self) -> None:
        _write(
            self.root,
            ".github/workflows/check.yml",
            "jobs:\n  apple-nojit-synthetic:\n    steps:\n      - run: bash tests/apple_nojit/run.sh\n  ios:\n    steps:\n      - run: echo ok\n",
        )
        errs = self._errors()
        self.assertTrue(any(f.issue == "#859" and "aarch64-apple-ios" in f.message for f in errs))

    def test_19_858_missing_relay_host_swift(self) -> None:
        (self.root / "apple/ios/App/RelayHost.swift").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#858" and "RelayHost.swift" in f.path for f in errs))

    def test_20_858_empty_games_json(self) -> None:
        _write(self.root, "apple/ios/games.json", "")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#858" and "games.json" in f.path for f in errs))

    def test_21_848_resurrected_run_py(self) -> None:
        _write(self.root, "run.py", "# retired\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#848" and "run.py" in f.path for f in errs))

    def test_22_848_resurrected_launcher_dir(self) -> None:
        (self.root / "launcher").mkdir(parents=True, exist_ok=True)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#848" and "launcher" in f.path for f in errs))

    def test_23_848_pipeline_missing_roadmap_ref(self) -> None:
        _write(self.root, "PIPELINE.md", "# Pipeline\nSee SPEC.md only.\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#848" and "ROADMAP.md" in f.message for f in errs))

    def test_24_cli_json_and_exit_codes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue()), [])

        (self.root / "docs/README.md").unlink()
        buf_err = io.StringIO()
        with contextlib.redirect_stdout(buf_err):
            rc_err = AUDITOR.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc_err, 1)
        data = json.loads(buf_err.getvalue())
        self.assertTrue(isinstance(data, list) and len(data) >= 1)
        self.assertEqual(set(data[0].keys()), {"issue", "severity", "path", "message"})


if __name__ == "__main__":
    unittest.main()
