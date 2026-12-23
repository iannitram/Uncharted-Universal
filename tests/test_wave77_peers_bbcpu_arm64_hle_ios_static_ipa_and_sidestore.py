# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Tests Wave 10 invariants for Wave 77 auditor across 24 unittest cases.
# How it fits: Loads tools/check_wave77_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py via importlib.
# What to read next: tools/check_wave77_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOL_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave77_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("wave77_wave10_auditor", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MOD = _load_module()


def _valid_files() -> dict[str, str]:
    return {
        "PEERS.md": "Upstream peer: shadps4-emu/shadPS4\n",
        "gpu/VENDOR.txt": "shadps4-emu/shadPS4\nWozzardman/shadp2p\n",
        "tests/test_shader_scalar_64.cpp": "int main() { return 0; }\n",
        "gpu/CMakeLists.txt": "shader-scalar-64-test\n",
        "crates/recomp/build.rs": "apple/vendor bbcpu zydis\n",
        "packaging/macos/bundle.sh": "apple/vendor bbcpu zydis check_no_game_data.sh\n",
        "apple/Runtime/module.modulemap": "module Runtime {}\n",
        "crates/runtime/cbindgen.toml": 'language = "C"\n',
        "crates/runtime/src/abi.rs": '#[cfg(target_arch = "x86_64")]\npub mod libc;\n',
        "crates/runtime/build.rs": "UNCHARTED_GPU_BUILD apple\n",
        "crates/runtime/Cargo.toml": 'crate-type = ["staticlib"]\n',
        "apple/build_ios.sh": "cargo build --target aarch64-apple-ios\n",
        ".github/workflows/check.yml": "aarch64-apple-ios\n./apple/check_games_json.py\n",
        "apple/package_ipa.sh": "./check_no_game_data.sh\n",
        "apple/export_ipas.sh": "#!/usr/bin/env bash\n",
        "apple/tests/package_ipa_test.sh": "#!/usr/bin/env bash\n",
        "apple/check_games_json.py": "# validator\n",
        "apple/ios/games.json": "[]\n",
        "apple/ios/Info.plist.in": "<plist></plist>\n",
        "apple/check_ios.sh": "#!/usr/bin/env bash\n",
    }


class TestWave77Wave10Auditor(unittest.TestCase):
    def _make_repo(self, overrides: dict[str, str | None] | None = None) -> tempfile.TemporaryDirectory:
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        data = _valid_files()
        if overrides:
            for key, val in overrides.items():
                if val is None:
                    data.pop(key, None)
                else:
                    data[key] = val
        for rel_path, content in data.items():
            dest = root / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        return td

    def _issue_paths(self, report: dict, issue: int) -> set[str]:
        return {item["path"] for item in report["findings"] if item["issue"] == issue}

    def test_constants_and_alias(self) -> None:
        self.assertEqual(MOD.WAVE, 77)
        self.assertEqual(MOD.ISSUES, (847, 929, 928, 880, 878, 874, 873))
        self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_clean_repo_report_shape(self) -> None:
        with self._make_repo() as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["wave"], 77)
        self.assertEqual(report["issues"], [847, 929, 928, 880, 878, 874, 873])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["findings"], [])
        self.assertEqual(set(report["by_issue"].keys()), {str(i) for i in MOD.ISSUES})

    def test_847_missing_peers_entry(self) -> None:
        with self._make_repo({"PEERS.md": "none\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["847"], 1)

    def test_847_missing_vendor_entries(self) -> None:
        with self._make_repo({"gpu/VENDOR.txt": "other\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["847"], 2)

    def test_847_empty_test_and_missing_cmake_target(self) -> None:
        with self._make_repo(
            {"tests/test_shader_scalar_64.cpp": "", "gpu/CMakeLists.txt": ""}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["847"], 2)

    def test_929_missing_recomp_build_tokens(self) -> None:
        with self._make_repo({"crates/recomp/build.rs": "fn main() {}\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["929"], 3)

    def test_929_missing_bundle_tokens(self) -> None:
        with self._make_repo(
            {"packaging/macos/bundle.sh": "check_no_game_data.sh\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["929"], 3)

    def test_928_missing_modulemap(self) -> None:
        with self._make_repo({"apple/Runtime/module.modulemap": None}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["928"], 1)

    def test_928_empty_cbindgen(self) -> None:
        with self._make_repo({"crates/runtime/cbindgen.toml": "  \n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["928"], 1)

    def test_880_missing_abi_guards(self) -> None:
        with self._make_repo({"crates/runtime/src/abi.rs": "pub mod other;\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["880"], 2)

    def test_880_missing_build_rs_tokens(self) -> None:
        with self._make_repo({"crates/runtime/build.rs": "fn main() {}\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["880"], 2)

    def test_878_missing_staticlib(self) -> None:
        with self._make_repo(
            {"crates/runtime/Cargo.toml": 'crate-type = ["cdylib"]\n'}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["878"], 1)

    def test_878_missing_ios_target_in_build_script(self) -> None:
        with self._make_repo({"apple/build_ios.sh": "cargo build\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["878"], 1)

    def test_878_missing_ios_target_in_workflow(self) -> None:
        with self._make_repo(
            {".github/workflows/check.yml": "./apple/check_games_json.py\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["878"], 1)

    def test_874_delegated_check_ios_passes(self) -> None:
        with self._make_repo(
            {
                "apple/package_ipa.sh": "./apple/check_ios.sh\n",
                "apple/check_ios.sh": "check_no_game_data.sh\n",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["874"], 0)

    def test_874_delegated_check_ios_missing_guard_fails(self) -> None:
        with self._make_repo(
            {
                "apple/package_ipa.sh": "./apple/check_ios.sh\n",
                "apple/check_ios.sh": "echo no guard\n",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["874"], 1)
        self.assertIn("apple/package_ipa.sh", self._issue_paths(report, 874))

    def test_874_missing_bundle_guard(self) -> None:
        with self._make_repo(
            {"packaging/macos/bundle.sh": "apple/vendor bbcpu zydis\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["874"], 1)

    def test_874_missing_ipa_scripts(self) -> None:
        with self._make_repo(
            {
                "apple/export_ipas.sh": None,
                "apple/tests/package_ipa_test.sh": "",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["874"], 2)

    def test_873_missing_metadata_files(self) -> None:
        with self._make_repo(
            {
                "apple/check_games_json.py": None,
                "apple/ios/games.json": "",
                "apple/ios/Info.plist.in": " ",
                "apple/check_ios.sh": None,
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["873"], 4)

    def test_873_missing_workflow_invocation(self) -> None:
        with self._make_repo(
            {".github/workflows/check.yml": "aarch64-apple-ios\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["873"], 1)

    def test_invalid_utf8_emits_error(self) -> None:
        with self._make_repo() as root_dir:
            bad = Path(root_dir) / "PEERS.md"
            bad.write_bytes(b"\xff\xfe\x00\x80")
            report = MOD.audit_repo(Path(root_dir))
        self.assertGreater(report["error_count"], 0)
        self.assertIn("PEERS.md", self._issue_paths(report, 847))

    def test_cli_json_and_repo_root_alias(self) -> None:
        with self._make_repo() as root_dir:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MOD.main(["--repo-root", root_dir, "--json", "--strict"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["clean"])
        self.assertEqual(parsed["wave"], 77)

    def test_cli_returns_nonzero_on_error(self) -> None:
        with self._make_repo({"apple/ios/games.json": ""}) as root_dir:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MOD.main(["--root", root_dir])
        self.assertEqual(rc, 1)
        self.assertIn("ERROR", buf.getvalue())

    def test_finding_schema_keys(self) -> None:
        with self._make_repo({"PEERS.md": "missing\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(len(report["findings"]), 1)
        self.assertEqual(
            set(report["findings"][0].keys()),
            {"issue", "severity", "path", "message"},
        )


if __name__ == "__main__":
    unittest.main()
