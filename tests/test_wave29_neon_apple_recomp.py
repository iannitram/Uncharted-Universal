# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Wave 29 Neon regression tests for Apple recomp macOS/Unix gating, shared c_flags, games.json, and IPA checks (#945, #947, #926, #927).
# How it fits: Executed by tools/ci_unittest.py against crates/recomp and apple/ packaging scripts.
# What to read next: crates/recomp/build.rs and crates/recomp/src/lib.rs.
"""Wave 29 Neon regression tests for issues #945, #947, #926, and #927."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


def _load_check_games_json():
    spec = importlib.util.spec_from_file_location(
        "check_games_json", ROOT / "apple" / "check_games_json.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestWave29Issue945MacOnlyGating(unittest.TestCase):
    def test_cargo_toml_gates_host_driver_deps_on_macos(self) -> None:
        cargo_toml = (ROOT / "crates/recomp/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn(
            '[target.\'cfg(all(target_os = "macos", target_arch = "aarch64"))\'.dependencies]',
            cargo_toml,
        )
        self.assertNotIn(
            '[target.\'cfg(all(target_vendor = "apple", target_arch = "aarch64"))\'.dependencies]',
            cargo_toml,
        )
        self.assertIn("uncharted_core", cargo_toml)
        self.assertIn("serde_json", cargo_toml)

    def test_lib_rs_gates_host_modules_on_macos(self) -> None:
        lib_rs = (ROOT / "crates/recomp/src/lib.rs").read_text(encoding="utf-8")
        self.assertNotIn('#![cfg(all(target_vendor = "apple", target_arch = "aarch64"))]', lib_rs)
        for mod_name in ("c_flags", "pipeline", "tools"):
            self.assertIn(
                f'#[cfg(all(target_os = "macos", target_arch = "aarch64"))]\npub mod {mod_name};',
                lib_rs,
            )
        self.assertIn("#[cfg(unix)]\npub mod guard;", lib_rs)

    def test_main_and_tests_gate_on_macos(self) -> None:
        for rel in (
            "crates/recomp/src/main.rs",
            "crates/recomp/tests/e2e.rs",
            "crates/recomp/tests/snippets.rs",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn('target_os = "macos"', text, rel)
            self.assertNotIn('target_vendor = "apple"', text, rel)

    def test_build_rs_builds_staticlibs_on_ios_and_returns_before_mac_env(self) -> None:
        build_rs = (ROOT / "crates/recomp/build.rs").read_text(encoding="utf-8")
        self.assertIn('env::var("CARGO_CFG_TARGET_VENDOR").as_deref() == Ok("apple")', build_rs)
        self.assertIn('z.compile("uu_zydis");', build_rs)
        self.assertIn('b.compile("uu_bbcpu");', build_rs)

        bbcpu_idx = build_rs.index('b.compile("uu_bbcpu");')
        gate_idx = build_rs.index('if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("macos")')
        vendor_env_idx = build_rs.index('println!("cargo:rustc-env=UU_RECOMP_VENDOR=')
        tools_env_idx = build_rs.index('println!("cargo:rustc-env=UU_RECOMP_TOOLS_DIR=')

        self.assertNotIn("UU_RECOMP_LIB_DIR", build_rs)
        self.assertLess(bbcpu_idx, gate_idx)
        self.assertLess(gate_idx, vendor_env_idx)
        self.assertLess(gate_idx, tools_env_idx)


class TestWave29Issue947SharedCFlags(unittest.TestCase):
    def test_c_flags_defines_single_source_of_truth(self) -> None:
        c_flags = (ROOT / "crates/recomp/src/c_flags.rs").read_text(encoding="utf-8")
        for sym in (
            "pub const ZYDIS_DEFINES",
            "pub const ZYDIS_DEFINE_FLAGS",
            "pub fn build_include_dirs",
            "pub fn generated_include_dirs",
            "pub fn clang_c_args",
        ):
            self.assertIn(sym, c_flags)
        self.assertIn("-DZYDIS_STATIC_BUILD", c_flags)
        self.assertIn("-DZYCORE_STATIC_BUILD", c_flags)
        self.assertGreaterEqual(c_flags.count("#[allow(dead_code)]"), 5)

    def test_build_tools_pipeline_and_snippets_use_c_flags(self) -> None:
        build_rs = (ROOT / "crates/recomp/build.rs").read_text(encoding="utf-8")
        self.assertIn('#[path = "src/c_flags.rs"]\nmod c_flags;', build_rs)
        self.assertIn('println!("cargo:rerun-if-changed=src/c_flags.rs");', build_rs)
        self.assertIn("c_flags::build_include_dirs", build_rs)
        self.assertIn("c_flags::ZYDIS_DEFINES", build_rs)
        self.assertIn("c_flags::ZYDIS_DEFINE_FLAGS", build_rs)

        tools_rs = (ROOT / "crates/recomp/src/tools.rs").read_text(encoding="utf-8")
        self.assertIn("crate::c_flags::generated_include_dirs", tools_rs)

        pipeline_rs = (ROOT / "crates/recomp/src/pipeline.rs").read_text(encoding="utf-8")
        self.assertIn('crate::c_flags::clang_c_args("-O2", true)', pipeline_rs)
        self.assertNotIn('"-DZYDIS_STATIC_BUILD"', pipeline_rs)

        snippets_rs = (ROOT / "crates/recomp/tests/snippets.rs").read_text(encoding="utf-8")
        self.assertIn('c_flags::clang_c_args("-O1", false)', snippets_rs)
        self.assertNotIn('"-DZYDIS_STATIC_BUILD"', snippets_rs)


class TestWave29Issue926GamesJsonCheck(unittest.TestCase):
    def test_real_games_json_matches_core(self) -> None:
        res = subprocess.run(
            [sys.executable, "-I", str(ROOT / "apple/check_games_json.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertIn("ok:", res.stdout)

    def test_detects_mismatched_metadata(self) -> None:
        mod = _load_check_games_json()
        original = json.loads((ROOT / "apple/ios/games.json").read_text(encoding="utf-8"))
        original["games"]["u2"]["name"] = "Uncharted Wrong"
        original["games"]["u2"]["number"] = 99
        original["games"]["u3"]["relay_manifest"] = "wrong.json"
        original["games"]["u1"]["bundle_suffix"] = "wrong"

        with tempfile.TemporaryDirectory() as tmp:
            bad_json = Path(tmp) / "games.json"
            bad_json.write_text(json.dumps(original), encoding="utf-8")
            errors = mod.check_games_json(
                bad_json,
                ROOT / "crates/core/src/games.rs",
                ROOT / "crates/core/src/relay.rs",
            )
        joined = "\n".join(errors)
        self.assertIn("u2: number", joined)
        self.assertIn("u2: name", joined)
        self.assertIn("u3: relay_manifest", joined)
        self.assertIn("u1: bundle_suffix", joined)

    def test_build_ios_invokes_check_games_json_before_cargo_build(self) -> None:
        build_ios = (ROOT / "apple/build_ios.sh").read_text(encoding="utf-8")
        check_idx = build_ios.index('python3 -I "$here/check_games_json.py"')
        cargo_idx = build_ios.index("cargo build --release --locked -p uncharted_runtime")
        self.assertLess(check_idx, cargo_idx)


class TestWave29Issue927PackageIpaDedup(unittest.TestCase):
    def test_package_ipa_delegates_lipo_and_vtool_to_check_ios(self) -> None:
        package_ipa = (ROOT / "apple/package_ipa.sh").read_text(encoding="utf-8")
        self.assertNotIn("lipo -archs", package_ipa)
        self.assertNotIn("vtool -show-build", package_ipa)
        self.assertEqual(package_ipa.count('check_ios.sh" ipa'), 1)

    def test_check_ios_preserves_iphoneos_failure_text(self) -> None:
        check_ios = (ROOT / "apple/check_ios.sh").read_text(encoding="utf-8")
        self.assertIn("lipo -archs", check_ios)
        self.assertIn("vtool -show-build", check_ios)
        self.assertIn("iphoneos", check_ios)


if __name__ == "__main__":
    unittest.main()
