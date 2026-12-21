# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline",
    _AUDITOR_PATH,
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    # #249
    for idx in (1, 2, 3):
        _write(
            root,
            f"packaging/save-relay/uncharted-{idx}.json",
            json.dumps({"app": f"Uncharted {idx}", "id": f"uncharted-{idx}"}),
        )
    _write(root, "crates/core/src/saves.rs", "pub fn save_slot_path() {}\n")
    lock_json = json.dumps(
        {
            "save-relay": {
                "version": "v1.0.0-rc.3",
                "commit": "1bb84b888f43c531afe3181b0888098979df71cb",
            }
        }
    )
    _write(root, "android/components.lock.json", lock_json)
    _write(root, "apple/ios/components.lock.json", lock_json)
    _write(
        root,
        "crates/core/src/launch.rs",
        "\n".join(
            [
                "pub fn pre_play_pull() {}",
                "pub fn post_quit_push() {}",
                "pub fn resolve_conflict() {}",
                "pub fn offline_fallback() {}",
                'const SAVEDATA_ENV: &str = "BB_SAVEDATA_DIRS";',
            ]
        )
        + "\n",
    )
    _write(
        root,
        "ROADMAP.md",
        "save-relay ships in every build (v1.0.0-rc.3). #251 closed as not_planned (2026-12-16 retired).\n",
    )

    # #946
    _write(
        root,
        "crates/recomp/src/main.rs",
        "\n".join(
            [
                "use uncharted_core::link::recomp_inputs_from_image;",
                "use uncharted_core::locate::executable_in;",
                "fn parse(arg: &str, next: Option<&str>) -> Option<(String, String)> {",
                "    if let Some((k, v)) = arg.split_once('=') {",
                "        return Some((k.to_string(), v.to_string()));",
                "    }",
                '    let v = next.filter(|s| !s.starts_with("--"))?;',
                "    Some((arg.to_string(), v.to_string()))",
                "}",
                "fn run() {",
                "    let _ = executable_in;",
                "    let _ = recomp_inputs_from_image;",
                "}",
            ]
        )
        + "\n",
    )
    _write(
        root,
        "crates/core/src/link.rs",
        "pub fn recomp_inputs_from_image(_img: &Image) {}\n",
    )

    # #944
    _write(
        root,
        "crates/recomp/Cargo.toml",
        "\n".join(
            [
                "[package]",
                'name = "uncharted_recomp"',
                "",
                "[target.'cfg(all(target_vendor = \"apple\", target_arch = \"aarch64\"))'.build-dependencies]",
                'cc = "1.0"',
            ]
        )
        + "\n",
    )
    _write(
        root,
        "crates/recomp/src/lib.rs",
        "pub const API_VERSION: u32 = 2;\npub mod guard;\n",
    )
    _write(
        root,
        "crates/recomp/build.rs",
        "const EXPECTED_API_VERSION: u32 = 2;\nfn main() {}\n",
    )

    # #860
    _write(root, "tests/recomp/fixture.rs", "fn test_tcb() { /* bbcpu_is_tcb_load */ }\n")
    _write(root, "tests/recomp/host.c", "extern void bbcpu_call(void);\n")
    _write(root, "crates/recomp/tests/e2e.rs", "fn unwind() { /* bbcpu_return_hook */ }\n")
    _write(
        root,
        ".github/workflows/apple-recomp.yml",
        "run: BB_NO_JIT=1 cargo test --target aarch64-apple-ios-sim # iphonesimulator\n",
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "ios:\n  run: cargo build -p uncharted_recomp --target aarch64-apple-ios\n",
    )

    # #859
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "\n".join(
            [
                "on:",
                "  push:",
                "    paths:",
                "      - crates/runtime/src/**",
                "      - Cargo.toml",
                "      - Cargo.lock",
                "jobs:",
                "  smoke:",
                "    steps:",
                "      - run: smoke u1 u2 u3",
            ]
        )
        + "\n",
    )
    _write(
        root,
        "tests/apple_nojit/run.sh",
        "#!/bin/sh\ntest -d apple/vendor/bbcpu\ngrep -q UU_BBCPU_ apple/vendor/bbcpu/bbcpu.h\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "#!/bin/sh\npython3 packaging/rust_licences.py --target aarch64-apple-darwin\n",
    )
    _write(root, "packaging/rust_licences.py", 'CRATES = ["uncharted_recomp"]\n')
    forbidden = "GPL-" + "3.0"
    _write(
        root,
        "packaging/licence_check.py",
        f'SCAN = ["crates/recomp", "tests/recomp"]\nFORBIDDEN = ["{forbidden}"]\n',
    )
    _write(root, "tools/ci_unittest.py", 'PLATFORMS = ("linux", "windows", "macos")\n')

    # #858
    _write(
        root,
        "apple/stage_dropbox_ios.sh",
        '#!/bin/sh\nprepare\necho \'{"GameAssetManifest": {"game": "u1"}}\'\n',
    )
    _write(root, "android/apk/native/save_relay.h", "int save_relay_download(const char *id);\n")
    _write(
        root,
        "apple/ios/App/RelayHost.swift",
        "\n".join(
            [
                "final class URLSessionNetwork {",
                "    func save_relay_download() {",
                '        let tmp = ".part"',
                "        let _ = URLSessionDownloadTask.self",
                "        let _ = tmp",
                "    }",
                "}",
            ]
        )
        + "\n",
    )
    _write(
        root,
        "apple/ios/Info.plist.in",
        "<key>CFBundleURLTypes</key><key>CFBundleURLSchemes</key>\n",
    )
    _write(
        root,
        "apple/ios/App/SceneDelegate.swift",
        "func scene(_ scene: UIScene, openURLContexts: Set<UIOpenURLContext>) { save_relay_sign_in_finish() }\n",
    )

    # #848
    _write(
        root,
        "PIPELINE.md",
        "Updated 2026-11-23. Uses crates/recomp and android/apk/ (Adreno, Google Tensor / Mali).\n",
    )
    _write(
        root,
        "docs/ARCHITECTURE.md",
        "Launcher uses Slint in app/. Runtime lives in crates/runtime/src/*.rs.\n",
    )


class Wave65Wave2AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_baseline_clean_tree(self) -> None:
        self.assertEqual(_MOD.audit_repo(self.root), [])
        report = _MOD.build_report(self.root)
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)

    # #249
    def test_249_missing_manifest_and_reference_only(self) -> None:
        (self.root / "packaging/save-relay/uncharted-2.json").unlink()
        _write(self.root, "ROADMAP.md", "save-relay is reference-only.\n")
        findings = _MOD.check_issue_249(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("Uncharted 2", msgs)
        self.assertIn("reference-only", msgs)

    def test_249_launch_missing_savedata_env_and_old_script(self) -> None:
        _write(self.root, "crates/core/src/launch.rs", "scripts/save_slots.py\n")
        findings = _MOD.check_issue_249(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("BB_SAVEDATA_DIRS", msgs)
        self.assertIn("save_slots.py", msgs)

    def test_249_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_249(self.root), [])

    # #946
    def test_946_hardcoded_default_dir_and_expand_home(self) -> None:
        _write(
            self.root,
            "crates/recomp/src/main.rs",
            'const DEFAULT_GAME_DIR: &str = "/x";\nfn f() { guard::expand_home(); }\n',
        )
        findings = _MOD.check_issue_946(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("DEFAULT_GAME_DIR", msgs)
        self.assertIn("guard::expand_home", msgs)

    def test_946_triple_load_recomp_inputs(self) -> None:
        text = (self.root / "crates/recomp/src/main.rs").read_text(encoding="utf-8")
        _write(self.root, "crates/recomp/src/main.rs", text + "let _ = recomp_inputs(&bytes);\n")
        findings = _MOD.check_issue_946(self.root)
        self.assertTrue(any("recomp_inputs(&bytes)" in f.message for f in findings))

    def test_946_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_946(self.root), [])

    # #944
    def test_944_unconditional_cc_build_dep(self) -> None:
        _write(
            self.root,
            "crates/recomp/Cargo.toml",
            '[package]\nname = "uncharted_recomp"\n[build-dependencies]\ncc = "1.0"\n',
        )
        findings = _MOD.check_issue_944(self.root)
        self.assertTrue(any("unconditional" in f.message for f in findings))

    def test_944_dead_env_and_api_version_drift(self) -> None:
        _write(
            self.root,
            "crates/recomp/build.rs",
            'const EXPECTED_API_VERSION: u32 = 9;\nfn main() { println!("cargo:rustc-env=UU_RECOMP_LIB_DIR=foo"); }\n',
        )
        findings = _MOD.check_issue_944(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("UU_RECOMP_LIB_DIR", msgs)
        self.assertIn("API version drift", msgs)

    def test_944_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_944(self.root), [])

    # #860
    def test_860_missing_corpus_features(self) -> None:
        _write(root=self.root, rel="tests/recomp/fixture.rs", content="// empty\n")
        _write(root=self.root, rel="tests/recomp/host.c", content="// empty\n")
        _write(root=self.root, rel="crates/recomp/tests/e2e.rs", content="// empty\n")
        findings = _MOD.check_issue_860(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("bbcpu_is_tcb_load", msgs)
        self.assertIn("bbcpu_call", msgs)
        self.assertIn("bbcpu_return_hook", msgs)

    def test_860_missing_iphonesimulator_and_check_target(self) -> None:
        _write(self.root, ".github/workflows/apple-recomp.yml", "cargo check --lib\n")
        _write(self.root, ".github/workflows/check.yml", "ios:\n  run: cargo check\n")
        findings = _MOD.check_issue_860(self.root)
        self.assertEqual(len(findings), 2)

    def test_860_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_860(self.root), [])

    # #859
    def test_859_continue_on_error_and_upstream_clone(self) -> None:
        wf = (self.root / ".github/workflows/apple-ios.yml").read_text(encoding="utf-8")
        _write(self.root, ".github/workflows/apple-ios.yml", wf + "      continue-on-error: true\n")
        _write(self.root, "tests/apple_nojit/run.sh", "git clone https://github.com/bloodborne-native/bbcpu\n")
        findings = _MOD.check_issue_859(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("continue-on-error", msgs)
        self.assertIn("must not clone", msgs)

    def test_859_local_low_map_stub_and_missing_macos_ci(self) -> None:
        _write(self.root, "tests/recomp/host.c", "void *runtime_low_map(void) { return 0; }\n")
        _write(self.root, "tools/ci_unittest.py", 'PLATFORMS = ("linux",)\n')
        findings = _MOD.check_issue_859(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("runtime_low_map", msgs)
        self.assertIn("macos", msgs)

    def test_859_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_859(self.root), [])

    # #858
    def test_858_ram_buffering_in_relay_host(self) -> None:
        _write(
            self.root,
            "apple/ios/App/RelayHost.swift",
            "transfer.body.append(data)\n",
        )
        findings = _MOD.check_issue_858(self.root)
        self.assertTrue(any("transfer.body.append(data)" in f.message for f in findings))

    def test_858_missing_url_scheme_and_scene_handler(self) -> None:
        _write(self.root, "apple/ios/Info.plist.in", "<dict/>\n")
        _write(self.root, "apple/ios/App/SceneDelegate.swift", "class SceneDelegate {}\n")
        findings = _MOD.check_issue_858(self.root)
        self.assertEqual(len(findings), 2)

    def test_858_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_858(self.root), [])

    # #848
    def test_848_stale_pipeline_claims(self) -> None:
        _write(
            self.root,
            "PIPELINE.md",
            "scope/status refreshed 2026-11-06\nAndroid (ARM64 / Adreno)\n",
        )
        findings = _MOD.check_issue_848(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("2026-11-06", msgs)
        self.assertIn("Tensor", msgs)

    def test_848_stale_architecture_launcher_and_c_files(self) -> None:
        _write(
            self.root,
            "docs/ARCHITECTURE.md",
            "GTK4 on Linux and Tkinter on Windows\nruntime_memory.c\n",
        )
        findings = _MOD.check_issue_848(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("GTK4", msgs)
        self.assertIn("runtime_memory.c", msgs)

    def test_848_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_848(self.root), [])

    # CLI contract tests
    def test_cli_json_report_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 65)
        self.assertEqual(payload["issues"], list(_MOD.ISSUES))
        self.assertTrue(payload["clean"])

    def test_cli_strict_exit_codes_and_issues_contract(self) -> None:
        self.assertEqual(_MOD.ISSUES, (249, 946, 944, 860, 859, 858, 848))
        (self.root / "PIPELINE.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--strict", "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 65)
        self.assertFalse(payload["clean"])
        self.assertGreaterEqual(payload["error_count"], 1)


if __name__ == "__main__":
    unittest.main()
