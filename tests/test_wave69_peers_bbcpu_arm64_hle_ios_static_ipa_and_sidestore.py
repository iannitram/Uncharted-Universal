# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 69 Wave 5 auditor across positive baselines, info deltas, negative mutations, and CLI modes.
# Teaching guide — How it fits: Loads tools/check_wave69_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py via importlib against synthetic temp repos.
# Teaching guide — What to read next: tools/check_wave69_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py and docs/wave69-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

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
    / "check_wave69_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave69_w5", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

BASELINE_FILES: dict[str, str] = {
    "PEERS.md": "# Peer Forks\n## shadPS4\nSynced.\n",
    "gpu/VENDOR.txt": (
        "upstream: shadps4-emu/shadPS4 @ deadbeef\n"
        "coop: Wozzardman/shadp2p @ cafebabe\n"
    ),
    "tests/test_shader_scalar_64.cpp": "int main() { return 0; }\n",
    "gpu/CMakeLists.txt": (
        "add_executable(shader-scalar-64-test ../tests/test_shader_scalar_64.cpp)\n"
    ),
    "crates/recomp/build.rs": (
        'fn main() {\n'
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
    "apple/ios/Info.plist.in": "<plist version=\"1.0\"></plist>\n",
    "apple/check_ios.sh": 'game_data_guard=$here/../tools/check_no_game_data.sh\n',
}


class Wave69Wave5Tests(unittest.TestCase):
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

    def _remove(self, rel: str) -> None:
        (self.root / rel).unlink()

    def _errors(self, issue: str | None = None) -> list:
        found = AUDITOR.audit_repo(self.root)
        return [
            f
            for f in found
            if f.severity == "error" and (issue is None or f.issue == issue)
        ]

    def _run_cli(self, *extra: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(["--root", str(self.root), *extra])
        return code, buf.getvalue()

    def test_01_baseline_has_zero_findings(self) -> None:
        self.assertEqual(AUDITOR.audit_repo(self.root), [])

    def test_02_847_missing_peers_md_errors(self) -> None:
        self._remove("PEERS.md")
        self.assertTrue(self._errors("#847"))

    def test_03_847_missing_shadps4_provenance_errors(self) -> None:
        self._write("gpu/VENDOR.txt", "coop: Wozzardman/shadp2p @ cafebabe\n")
        self.assertTrue(self._errors("#847"))

    def test_04_847_missing_shadp2p_provenance_errors(self) -> None:
        self._write("gpu/VENDOR.txt", "upstream: shadps4-emu/shadPS4 @ deadbeef\n")
        self.assertTrue(self._errors("#847"))

    def test_05_847_missing_scalar_64_target_errors(self) -> None:
        self._write("gpu/CMakeLists.txt", "# shader-scalar-64-test commented out\n")
        self.assertTrue(self._errors("#847"))

    def test_06_847_partial_heading_emits_info_only(self) -> None:
        self._write("PEERS.md", "# Peer Forks\n## shadPS4 (partial)\n")
        found = [f for f in AUDITOR.audit_repo(self.root) if f.issue == "#847"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, "info")

    def test_07_929_recomp_missing_bbcpu_errors(self) -> None:
        self._write("crates/recomp/build.rs", 'fn main() { let _ = "apple/vendor/zydis"; }\n')
        self.assertTrue(self._errors("#929"))

    def test_08_929_recomp_missing_zydis_errors(self) -> None:
        self._write("crates/recomp/build.rs", 'fn main() { let _ = "apple/vendor/bbcpu"; }\n')
        self.assertTrue(self._errors("#929"))

    def test_09_929_macos_bundle_missing_apple_vendor_errors(self) -> None:
        self._write("packaging/macos/bundle.sh", './tools/check_no_game_data.sh "$APP"\n')
        self.assertTrue(self._errors("#929"))

    def test_10_928_missing_modulemap_errors(self) -> None:
        self._remove("apple/Runtime/module.modulemap")
        self.assertTrue(self._errors("#928"))

    def test_11_928_cbindgen_fallback_satisfies_abi_bridge(self) -> None:
        self._remove("crates/runtime/include/uncharted_runtime.h")
        self._write("crates/runtime/cbindgen.toml", 'language = "C"\n')
        self.assertEqual(self._errors("#928"), [])

    def test_12_928_missing_both_header_and_cbindgen_errors(self) -> None:
        self._remove("crates/runtime/include/uncharted_runtime.h")
        self.assertTrue(self._errors("#928"))

    def test_13_880_unguarded_libc_mod_errors(self) -> None:
        self._write(
            "crates/runtime/src/abi.rs",
            'pub mod libc;\n#[cfg(not(target_arch = "x86_64"))]\npub(crate) mod host {}\n',
        )
        self.assertTrue(self._errors("#880"))

    def test_14_880_missing_non_x86_64_host_mod_errors(self) -> None:
        self._write(
            "crates/runtime/src/abi.rs",
            '#[cfg(target_arch = "x86_64")]\npub mod libc;\n',
        )
        self.assertTrue(self._errors("#880"))

    def test_15_880_missing_apple_gpu_build_guard_errors(self) -> None:
        self._write("crates/runtime/build.rs", "fn main() {}\n")
        self.assertTrue(self._errors("#880"))

    def test_16_878_missing_staticlib_crate_type_errors(self) -> None:
        self._write("crates/runtime/Cargo.toml", '[lib]\ncrate-type = ["rlib"]\n')
        self.assertTrue(self._errors("#878"))

    def test_17_878_build_ios_missing_target_errors(self) -> None:
        self._write("apple/build_ios.sh", "cargo build --release\n")
        self.assertTrue(self._errors("#878"))

    def test_18_878_ci_missing_ios_target_errors(self) -> None:
        ci = BASELINE_FILES[".github/workflows/check.yml"].replace(
            "aarch64-apple-ios",
            "x86_64-unknown-linux-gnu",
        )
        self._write(".github/workflows/check.yml", ci)
        self.assertTrue(self._errors("#878"))

    def test_19_874_missing_export_ipas_errors(self) -> None:
        self._remove("apple/export_ipas.sh")
        self.assertTrue(self._errors("#874"))

    def test_20_874_ipa_pipeline_missing_no_game_data_gate_errors(self) -> None:
        self._write("apple/package_ipa.sh", "zip -qry out.ipa Payload\n")
        self._write("apple/check_ios.sh", "echo ok\n")
        self.assertTrue(self._errors("#874"))

    def test_21_874_macos_bundle_missing_no_game_data_gate_errors(self) -> None:
        self._write(
            "packaging/macos/bundle.sh",
            "for vend in bbcpu zydis; do echo apple/vendor/$vend; done\n",
        )
        self.assertTrue(self._errors("#874"))

    def test_22_873_missing_info_plist_template_errors(self) -> None:
        self._remove("apple/ios/Info.plist.in")
        self.assertTrue(self._errors("#873"))

    def test_23_873_ci_missing_check_games_json_exemption_errors(self) -> None:
        ci = BASELINE_FILES[".github/workflows/check.yml"].replace(
            "./apple/check_games_json.py",
            "./tools/other.py",
        )
        self._write(".github/workflows/check.yml", ci)
        self.assertTrue(self._errors("#873"))

    def test_24_cli_json_and_exit_codes(self) -> None:
        code_ok, out_ok = self._run_cli("--json")
        self.assertEqual(code_ok, 0)
        self.assertEqual(json.loads(out_ok), [])

        self._remove("PEERS.md")
        code_err, out_err = self._run_cli("--json")
        self.assertEqual(code_err, 1)
        payload = json.loads(out_err)
        self.assertTrue(any(item["issue"] == "#847" for item in payload))


if __name__ == "__main__":
    unittest.main()
