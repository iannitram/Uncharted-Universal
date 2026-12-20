# Teaching guide — What it does: Verifies the Wave 4 Apple recomp, iOS BB_NO_JIT corpus, and Dropbox payload/OAuth checker and plan doc.
# How it fits: Wave Train 22 / Wave 52 / issues #946, #944, #860, #858 / GPL-2.0-only unittest suite.
# What to read next: tools/check_wave52_apple_recomp_and_ios_payload_ffi.py and docs/wave52-apple-recomp-ios-staging-and-wave64-plan.md.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave52_apple_recomp_and_ios_payload_ffi.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave52-apple-recomp-ios-staging-and-wave64-plan.md"

_SPEC = importlib.util.spec_from_file_location("check_wave52_apple_recomp_and_ios_payload_ffi", CHECKER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
checker = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = checker
_SPEC.loader.exec_module(checker)


def _write_file(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    _write_file(
        root,
        "crates/recomp/src/main.rs",
        """
fn resolve_game_dir() -> String {
    std::env::var("BB_GAME_DIR").unwrap_or_else(|_| {
        let _own = uncharted_core::prepare::uses_own_eboot("CUSA02320");
        String::from("/games")
    })
}
fn run(bytes: &[u8]) {
    let image = load_image(bytes);
    let _inputs = recomp_inputs_from_image(&image);
    let _module = Module::from_image(&image);
}
""",
    )
    _write_file(
        root,
        "crates/recomp/Cargo.toml",
        """
[package]
name = "recomp"
version = "0.1.0"

[build-dependencies]
anyhow = "1"

[target.'cfg(target_vendor = "apple")'.build-dependencies]
cc = "1"
""",
    )
    _write_file(
        root,
        "crates/recomp/build.rs",
        """
fn main() {
    // iphonesimulator builds compile BB_NO_JIT static archive
    println!("cargo:rerun-if-changed=build.rs");
}
""",
    )
    _write_file(
        root,
        "crates/recomp/src/lib.rs",
        """
pub fn init() {}
""",
    )
    _write_file(
        root,
        "crates/recomp/tests/e2e.rs",
        """
#[test]
fn test_tls_tcb_load() {
    let _ok = bbcpu_is_tcb_load("fs:[0]");
}

#[test]
fn test_reentrant_bbcpu_call_callback() {
    // nested guest -> host -> guest callback via bbcpu_call
}

#[test]
fn test_setjmp_longjmp_unwind() {
    // setjmp and longjmp across translated frames
}
""",
    )
    _write_file(
        root,
        "apple/ios/RelayHost.swift",
        """
import Foundation
func handle(handle: FileHandle, data: Data) throws {
    try handle.write(contentsOf: data)
}
""",
    )
    _write_file(
        root,
        "save-relay/include/save_relay.h",
        """
int save_relay_download(const char *url, const char *file_path, uint64_t resume_offset);
""",
    )
    _write_file(
        root,
        "apple/ios/Info.plist.in",
        """
<dict>
  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLSchemes</key>
      <array><string>uncharted-universal</string></array>
    </dict>
  </array>
</dict>
""",
    )
    _write_file(
        root,
        "apple/ios/SceneDelegate.swift",
        """
class SceneDelegate {
    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {}
}
""",
    )


def _all_codes(report: dict) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


class TestWave52AppleRecompAndIosPayloadFfi(unittest.TestCase):
    def test_plan_doc_exists_covers_issues_and_is_gpl2_clean(self) -> None:
        self.assertTrue(PLAN_DOC_PATH.is_file(), f"Missing plan doc at {PLAN_DOC_PATH}")
        text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for issue in ("#946", "#944", "#860", "#858", "#967", "#895", "#909"):
            self.assertIn(issue, text)
        forbidden = "GPL-" + "3.0"
        self.assertNotIn(forbidden, text)

    def test_checker_metadata_and_no_forbidden_license_token(self) -> None:
        self.assertEqual(checker.SCHEMA_VERSION, 1)
        self.assertEqual(checker.WAVE, 52)
        self.assertEqual(checker.ISSUES, [946, 944, 860, 858])
        self.assertEqual(checker.CHECKER_ISSUES, checker.ISSUES)
        forbidden = "GPL-" + "3.0"
        self.assertNotIn(forbidden, CHECKER_PATH.read_text(encoding="utf-8"))

    def test_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            report = checker.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["schema_version"], 1)
            self.assertEqual(report["wave"], 52)
            self.assertEqual(report["issues"], [946, 944, 860, 858])

    def test_issue_946_hardcoded_game_dir_and_triple_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "crates/recomp/src/main.rs",
                """
const DEFAULT_GAME_DIR: &str = "~/Games/shadps4 games/CUSA02320";
fn sha256_hex(b: &[u8]) -> String { String::new() }
fn run(bytes: &[u8]) {
    let _img = load_image(bytes);
    let _inp = recomp_inputs(&bytes);
    let _mod = Module::read(&bytes);
}
""",
            )
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("RECOMP_HARDCODED_CUSA_GAME_DIR", codes)
            self.assertIn("RECOMP_TRIPLE_IMAGE_LOAD", codes)

    def test_issue_944_unconditional_cc_dead_env_and_api_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "crates/recomp/Cargo.toml",
                """
[package]
name = "recomp"

[build-dependencies]
cc = "1"
""",
            )
            _write_file(
                root,
                "crates/recomp/build.rs",
                """
fn main() {
    println!("cargo:rustc-env=UU_RECOMP_LIB_DIR=/tmp/dead");
}
""",
            )
            _write_file(
                root,
                "crates/recomp/src/lib.rs",
                """
pub const API_VERSION: u32 = 4;
""",
            )
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("RECOMP_UNCONDITIONAL_CC_BUILD_DEP", codes)
            self.assertIn("RECOMP_DEAD_UU_LIB_DIR_ENV", codes)
            self.assertIn("RECOMP_DUPLICATE_API_VERSION", codes)

    def test_issue_860_missing_e2e_cases_and_skipped_simulator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "crates/recomp/tests/e2e.rs",
                """
#[test]
fn test_basic() {}
""",
            )
            _write_file(
                root,
                "crates/recomp/build.rs",
                """
fn main() {
    // skip iphonesimulator static archive
}
""",
            )
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("RECOMP_E2E_MISSING_TLS_TCB_CASE", codes)
            self.assertIn("RECOMP_E2E_MISSING_REENTRANT_CALLBACK_CASE", codes)
            self.assertIn("RECOMP_E2E_MISSING_SETJMP_LONGJMP_CASE", codes)
            self.assertIn("RECOMP_BUILD_SKIPS_IPHONESIMULATOR_NOJIT", codes)

    def test_issue_858_relay_streaming_ffi_and_oauth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "apple/ios/RelayHost.swift",
                """
func onData(transfer: Transfer, data: Data) {
    transfer.body.append(data)
}
""",
            )
            _write_file(root, "save-relay/include/save_relay.h", "int save_relay_ping(void);\n")
            _write_file(root, "apple/ios/Info.plist.in", "<dict></dict>\n")
            _write_file(root, "apple/ios/SceneDelegate.swift", "class SceneDelegate {}\n")
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("RELAY_HOST_IN_MEMORY_BODY_APPEND", codes)
            self.assertIn("SAVE_RELAY_HEADER_MISSING_RESUMABLE_DOWNLOAD_FFI", codes)
            self.assertIn("IOS_PLIST_MISSING_OAUTH_URL_TYPES", codes)
            self.assertIn("IOS_SCENEDELEGATE_MISSING_OPEN_URL_CONTEXTS", codes)

    def test_cli_json_and_strict_exit_codes_on_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(root, "crates/recomp/src/lib.rs", "pub const API_VERSION: u32 = 4;\n")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["finding_count"], 1)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_strict = checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_cli_strict_returns_zero_when_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
