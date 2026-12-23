# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 73 Wave 5 auditor across positive baselines, info deltas, negative mutations, and CLI/JSON modes.
# How it fits: Loads tools/check_wave73_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py via importlib against synthetic temp repos and repo root.
# What to read next: tools/check_wave73_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py and docs/wave73-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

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
AUDITOR_PATH = REPO_ROOT / "tools" / "check_wave73_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave73_w5", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

BASELINE_FILES: dict[str, str] = {
    "PEERS.md": "# Peer Forks\n## shadPS4\nSynced.\n",
    "gpu/VENDOR.txt": "upstream: shadps4-emu/shadPS4 @ deadbeef\ncoop: Wozzardman/shadp2p @ cafebabe\n",
    "tests/test_shader_scalar_64.cpp": "int main() { return 0; }\n",
    "gpu/CMakeLists.txt": "add_executable(shader-scalar-64-test ../tests/test_shader_scalar_64.cpp)\n",
    "crates/recomp/build.rs": (
        "fn main() {\n"
        '    let vendor = std::path::Path::new("../../apple/vendor");\n'
        '    let _ = (vendor.join("bbcpu/src"), vendor.join("zydis"));\n'
        "}\n"
    ),
    "packaging/macos/bundle.sh": (
        "for vend in bbcpu zydis; do echo apple/vendor/$vend; done\n"
        './tools/check_no_game_data.sh "$APP"\n'
    ),
    "apple/Runtime/module.modulemap": 'module UnchartedRuntime { header "u.h" }\n',
    "crates/runtime/include/uncharted_runtime.h": "void uncharted_init(void);\n",
    "crates/runtime/src/abi.rs": (
        '#[cfg(target_arch = "x86_64")]\n'
        "pub mod libc;\n"
        '#[cfg(not(target_arch = "x86_64"))]\n'
        "pub(crate) mod host {}\n"
    ),
    "crates/runtime/build.rs": (
        "fn main() {\n"
        '    if std::env::var("UNCHARTED_GPU_BUILD").is_ok()\n'
        '        && std::env::var("CARGO_CFG_TARGET_VENDOR").as_deref() == Ok("apple")\n'
        '    { panic!("unsupported"); }\n'
        "}\n"
    ),
    "crates/runtime/Cargo.toml": '[lib]\ncrate-type = ["rlib", "staticlib"]\n',
    "apple/build_ios.sh": "cargo build --target aarch64-apple-ios\n",
    ".github/workflows/check.yml": (
        "jobs:\n"
        "  check:\n"
        "    steps:\n"
        "      - run: '! -path ./apple/check_games_json.py'\n"
        "  ios:\n"
        "    steps:\n"
        "      - run: cargo build --target aarch64-apple-ios\n"
    ),
    "apple/package_ipa.sh": 'bash "$here/check_ios.sh" ipa "$out_ipa"\n',
    "apple/export_ipas.sh": 'bash "$here/package_ipa.sh" "$ver" "$app" "$out"\n',
    "apple/tests/package_ipa_test.sh": 'bash apple/package_ipa.sh 0.1.0 "$app" "$out"\n',
    "apple/check_games_json.py": "# SPDX-License-Identifier: GPL-2.0-only\n",
    "apple/ios/games.json": '{"games": []}\n',
    "apple/ios/Info.plist.in": '<plist version="1.0"></plist>\n',
    "apple/check_ios.sh": "game_data_guard=$here/../tools/check_no_game_data.sh\n",
}


class Wave73Wave5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for rel, content in BASELINE_FILES.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, rel: str, content: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def _errors(self) -> list:
        return [f for f in AUDITOR.audit_repo(self.root) if f.severity == "error"]

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(list(args))
        return code, buf.getvalue()

    def test_01_baseline_clean(self) -> None:
        self.assertEqual(AUDITOR.audit_repo(self.root), [])

    def test_02_report_structure_clean(self) -> None:
        target = REPO_ROOT if (REPO_ROOT / "Cargo.toml").exists() else self.root
        report = AUDITOR.build_report(target, strict=True)
        self.assertEqual(report["wave"], 73)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertTrue(report["clean"])
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["checks"]), 7)

    def test_03_847_missing_upstream_vendor(self) -> None:
        self._write("gpu/VENDOR.txt", "coop: Wozzardman/shadp2p @ cafebabe\n")
        self.assertTrue(any(f.issue == "#847" and "shadPS4" in f.message for f in self._errors()))

    def test_04_847_missing_coop_vendor(self) -> None:
        self._write("gpu/VENDOR.txt", "upstream: shadps4-emu/shadPS4 @ deadbeef\n")
        self.assertTrue(any(f.issue == "#847" and "shadp2p" in f.message for f in self._errors()))

    def test_05_847_missing_scalar_64_target(self) -> None:
        self._write("gpu/CMakeLists.txt", "# no target\n")
        self.assertTrue(any(f.issue == "#847" and "shader-scalar-64-test" in f.message for f in self._errors()))

    def test_06_847_partial_heading_emits_info_only(self) -> None:
        self._write("PEERS.md", "# Peer Forks\n## Hot files (partial)\nSynced.\n")
        findings = AUDITOR.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.issue == "#847" and f.severity == "info" for f in findings))

    def test_07_929_recomp_missing_vendor_ref(self) -> None:
        self._write("crates/recomp/build.rs", "fn main() {}\n")
        self.assertTrue(any(f.issue == "#929" and "apple/vendor" in f.message for f in self._errors()))

    def test_08_929_macos_bundle_missing_zydis(self) -> None:
        self._write("packaging/macos/bundle.sh", "echo apple/vendor/bbcpu\n./tools/check_no_game_data.sh\n")
        self.assertTrue(any(f.issue == "#929" and "zydis" in f.message for f in self._errors()))

    def test_09_928_missing_modulemap(self) -> None:
        (self.root / "apple/Runtime/module.modulemap").unlink()
        self.assertTrue(any(f.issue == "#928" and "module.modulemap" in f.message for f in self._errors()))

    def test_10_928_missing_header_and_cbindgen(self) -> None:
        (self.root / "crates/runtime/include/uncharted_runtime.h").unlink()
        self.assertTrue(any(f.issue == "#928" and "cbindgen.toml" in f.message for f in self._errors()))

    def test_11_928_cbindgen_satisfies_abi(self) -> None:
        (self.root / "crates/runtime/include/uncharted_runtime.h").unlink()
        self._write("crates/runtime/cbindgen.toml", 'language = "C"\n')
        self.assertEqual(self._errors(), [])

    def test_12_880_unguarded_libc(self) -> None:
        self._write("crates/runtime/src/abi.rs", 'pub mod libc;\n#[cfg(not(target_arch = "x86_64"))]\nmod host {}\n')
        self.assertTrue(any(f.issue == "#880" and "libc" in f.message for f in self._errors()))

    def test_13_880_missing_host_fallback(self) -> None:
        self._write("crates/runtime/src/abi.rs", '#[cfg(target_arch = "x86_64")]\npub mod libc;\n')
        self.assertTrue(any(f.issue == "#880" and "host" in f.message for f in self._errors()))

    def test_14_880_missing_apple_gpu_refusal(self) -> None:
        self._write("crates/runtime/build.rs", "fn main() {}\n")
        self.assertTrue(any(f.issue == "#880" and "UNCHARTED_GPU_BUILD" in f.message for f in self._errors()))

    def test_15_878_missing_staticlib(self) -> None:
        self._write("crates/runtime/Cargo.toml", '[lib]\ncrate-type = ["rlib"]\n')
        self.assertTrue(any(f.issue == "#878" and "staticlib" in f.message for f in self._errors()))

    def test_16_878_build_ios_missing_target(self) -> None:
        self._write("apple/build_ios.sh", "cargo build\n")
        self.assertTrue(any(f.issue == "#878" and "aarch64-apple-ios" in f.message for f in self._errors()))

    def test_17_878_ci_missing_target(self) -> None:
        self._write(".github/workflows/check.yml", "jobs:\n  check:\n    steps:\n      - run: '! -path ./apple/check_games_json.py'\n")
        self.assertTrue(any(f.issue == "#878" and "CI" in f.message for f in self._errors()))

    def test_18_874_missing_export_ipas(self) -> None:
        (self.root / "apple/export_ipas.sh").unlink()
        self.assertTrue(any(f.issue == "#874" and "export_ipas.sh" in f.message for f in self._errors()))

    def test_19_874_ipa_missing_no_game_data_guard(self) -> None:
        self._write("apple/package_ipa.sh", "echo pack\n")
        self.assertTrue(any(f.issue == "#874" and "check_no_game_data.sh" in f.message for f in self._errors()))

    def test_20_874_macos_bundle_missing_no_game_data(self) -> None:
        self._write("packaging/macos/bundle.sh", "echo apple/vendor/bbcpu apple/vendor/zydis\n")
        self.assertTrue(any(f.issue == "#874" and "check_no_game_data.sh" in f.message for f in self._errors()))

    def test_21_873_missing_games_json(self) -> None:
        (self.root / "apple/ios/games.json").unlink()
        self.assertTrue(any(f.issue == "#873" and "games.json" in f.message for f in self._errors()))

    def test_22_873_missing_ci_exemption(self) -> None:
        self._write(".github/workflows/check.yml", "jobs:\n  ios:\n    steps:\n      - run: cargo build --target aarch64-apple-ios\n")
        self.assertTrue(any(f.issue == "#873" and "check_games_json.py" in f.message for f in self._errors()))

    def test_23_cli_json_repo_root_and_strict_clean(self) -> None:
        code, out = self._run_cli("--repo-root", str(self.root), "--strict", "--json")
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["wave"], 73)
        self.assertTrue(payload["clean"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual(payload["warning_count"], 0)

    def test_24_cli_root_alias_failure_and_text(self) -> None:
        (self.root / "apple/ios/Info.plist.in").unlink()
        code, out = self._run_cli("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        self.assertIn("#873", out)


if __name__ == "__main__":
    unittest.main()
