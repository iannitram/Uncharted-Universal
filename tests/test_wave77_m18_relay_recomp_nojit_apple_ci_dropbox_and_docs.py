# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Tests all 7 Wave 7 invariants and CLI behaviors of check_wave77_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py.
# How it fits: Loads the auditor via importlib inside isolated temp dirs with zero external deps or skips.
# What to read next: tools/check_wave77_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py and docs/wave77-m18-relay-apple-recomp-safety-stage317e-and-win32-plan.md.
from __future__ import annotations

import contextlib, importlib.util, io, json, sys, tempfile, unittest
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_wave77_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py"


def _load():
    spec = importlib.util.spec_from_file_location("w77_w7", MOD_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load()


def _w(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _clean(root: Path) -> None:
    lk = json.dumps({"save-relay": "v1.0.0-rc.3"})
    for rel in MOD.LOCKFILES:
        _w(root, rel, lk)
    for i in (1, 2, 3):
        _w(root, f"packaging/save-relay/uncharted-{i}.json", json.dumps({"d": f"SAVEDATA0{i}"}))
    _w(root, "crates/recomp/Cargo.toml", 'name = "uncharted_recomp"\n')
    for rel in MOD.RECOMP_MODULES:
        _w(root, rel, "pub fn ok() {}\n")
    _w(root, "crates/recomp/build.rs", "CARGO_CFG_TARGET_VENDOR apple aarch64\n")
    _w(root, "tests/apple_nojit/run.sh", "# SPDX-License-Identifier: GPL-2.0-only\nbbcpu\n")
    _w(root, ".github/workflows/check.yml", "apple-nojit-synthetic tests/apple_nojit/run.sh aarch64-apple-ios uncharted_runtime\n")
    _w(root, "packaging/macos/bundle.sh", "rust_licences.py bundle_relay.py save-relay-LICENSE.txt\n")
    for rel in MOD.ISSUE_858_FILES:
        _w(root, rel, "ok\n")
    _w(root, "PIPELINE.md", "SPEC.md ROADMAP.md\n")
    _w(root, "docs/README.md", "SPEC.md ROADMAP.md\n")


class TestW77W7(unittest.TestCase):
    def _audit(self, mutate=None):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _clean(r)
            if mutate:
                mutate(r)
            return MOD.audit_repo(r)

    def test_01_clean_passes(self):
        rep = self._audit()
        self.assertEqual((rep["wave"], rep["issues"], rep["ok"], rep["clean"], rep["total_findings"]), (77, [249, 946, 944, 860, 859, 858, 848], True, True, 0))

    def test_02_run_audit_alias(self):
        self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_03_249_missing_lockfile(self):
        rep = self._audit(lambda r: (r / "packaging/linux/components.lock.json").unlink())
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["by_issue"]["249"], 1)

    def test_04_249_invalid_json_lockfile(self):
        rep = self._audit(lambda r: _w(r, "packaging/macos/components.lock.json", "{bad"))
        self.assertTrue(any("invalid JSON" in f["message"] for f in rep["findings"]))

    def test_05_249_missing_version_pin(self):
        rep = self._audit(lambda r: _w(r, "apple/ios/components.lock.json", '{"save-relay":"v0.1"}'))
        self.assertTrue(any("v1.0.0-rc.3" in f["message"] for f in rep["findings"]))

    def test_06_249_missing_relay_name(self):
        rep = self._audit(lambda r: _w(r, "packaging/windows/components.lock.json", '{"x":"v1.0.0-rc.3"}'))
        self.assertTrue(any("save-relay" in f["message"] for f in rep["findings"]))

    def test_07_249_manifest_wrong_slot(self):
        rep = self._audit(lambda r: _w(r, "packaging/save-relay/uncharted-2.json", '{"d":"SAVEDATA99"}'))
        self.assertTrue(any("SAVEDATA02" in f["message"] for f in rep["findings"]))

    def test_08_249_manifest_invalid_json(self):
        rep = self._audit(lambda r: _w(r, "packaging/save-relay/uncharted-3.json", "[bad"))
        self.assertEqual(rep["by_issue"]["249"], 1)

    def test_09_946_wrong_crate_name(self):
        rep = self._audit(lambda r: _w(r, "crates/recomp/Cargo.toml", 'name = "bad"\n'))
        self.assertEqual(rep["by_issue"]["946"], 1)

    def test_10_946_empty_module(self):
        rep = self._audit(lambda r: _w(r, "crates/recomp/src/guard.rs", "  \n"))
        self.assertEqual(rep["by_issue"]["946"], 1)

    def test_11_946_missing_module(self):
        rep = self._audit(lambda r: (r / "crates/recomp/src/c_flags.rs").unlink())
        self.assertEqual(rep["by_issue"]["946"], 1)

    def test_12_944_missing_vendor_gate(self):
        rep = self._audit(lambda r: _w(r, "crates/recomp/build.rs", "apple aarch64\n"))
        self.assertTrue(any("CARGO_CFG_TARGET_VENDOR" in f["message"] for f in rep["findings"]))

    def test_13_944_missing_arch_gate(self):
        rep = self._audit(lambda r: _w(r, "crates/recomp/build.rs", "CARGO_CFG_TARGET_VENDOR apple\n"))
        self.assertTrue(any("aarch64" in f["message"] for f in rep["findings"]))

    def test_14_860_run_sh_missing_tokens(self):
        rep = self._audit(lambda r: _w(r, "tests/apple_nojit/run.sh", "echo hi\n"))
        self.assertEqual(rep["by_issue"]["860"], 2)

    def test_15_860_workflow_missing_job(self):
        rep = self._audit(lambda r: _w(r, ".github/workflows/check.yml", "aarch64-apple-ios uncharted_runtime\n"))
        self.assertEqual(rep["by_issue"]["860"], 2)

    def test_16_859_bundle_missing_scripts(self):
        rep = self._audit(lambda r: _w(r, "packaging/macos/bundle.sh", "save-relay-LICENSE.txt\n"))
        self.assertEqual(rep["by_issue"]["859"], 2)

    def test_17_859_license_in_bundle_relay(self):
        def mut(r):
            _w(r, "packaging/macos/bundle.sh", "rust_licences.py bundle_relay.py\n")
            _w(r, "packaging/macos/bundle_relay.py", "save-relay-LICENSE.txt\n")
        self.assertEqual(self._audit(mut)["by_issue"]["859"], 0)

    def test_18_859_license_in_save_relay_common(self):
        def mut(r):
            _w(r, "packaging/macos/bundle.sh", "rust_licences.py bundle_relay.py\n")
            _w(r, "packaging/save_relay_common.py", "save-relay-LICENSE.txt\n")
        self.assertEqual(self._audit(mut)["by_issue"]["859"], 0)

    def test_19_859_missing_license_everywhere(self):
        rep = self._audit(lambda r: _w(r, "packaging/macos/bundle.sh", "rust_licences.py bundle_relay.py\n"))
        self.assertTrue(any("save-relay-LICENSE.txt" in f["message"] for f in rep["findings"]))

    def test_20_858_empty_and_missing_ios_files(self):
        def mut(r):
            _w(r, "apple/ios/App/RelayHost.swift", "")
            (r / "apple/tests/relay_host_test.sh").unlink()
        self.assertEqual(self._audit(mut)["by_issue"]["858"], 2)

    def test_21_848_docs_missing_refs(self):
        rep = self._audit(lambda r: _w(r, "PIPELINE.md", "empty\n"))
        self.assertEqual(rep["by_issue"]["848"], 2)

    def test_22_848_retired_paths_exist(self):
        def mut(r):
            _w(r, "run.py", "x\n")
            (r / "launcher").mkdir()
        self.assertEqual(self._audit(mut)["by_issue"]["848"], 2)

    def test_23_invalid_utf8_error(self):
        def mut(r):
            p = r / "crates/recomp/build.rs"
            p.write_bytes(b"\xff\xfe\x00")
        rep = self._audit(mut)
        self.assertTrue(any("failed to read file" in f["message"] for f in rep["findings"]))

    def test_24_cli_json_and_flags(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _clean(r)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MOD.main(["--repo-root", str(r), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["clean"])
            (r / "apple/ios/games.json").unlink()
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = MOD.main(["--root", str(r), "--json"])
            self.assertEqual(rc2, 1)


if __name__ == "__main__":
    unittest.main()
