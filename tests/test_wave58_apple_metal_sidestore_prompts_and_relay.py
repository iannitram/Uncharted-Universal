# Teaching guide — What it does: Unit tests for tools/check_wave58_apple_metal_sidestore_prompts_and_relay.py covering clean repos, negative findings for all 7 Apple issues, CLI strict/non-strict modes, and source hygiene.
# How it fits: Loaded by ci_unittest.py to verify Wave 58 Wave 3 checker behavior with pure stdlib fixtures and zero external processes.
# What to read next: tools/check_wave58_apple_metal_sidestore_prompts_and_relay.py and docs/wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md.
#
# License: GPL-2.0-only

"""Unit tests for Wave 58 Wave 3 Apple Metal, SideStore, prompts, first-boot, and Save Relay checker."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave58_apple_metal_sidestore_prompts_and_relay.py"
PLAN_PATH = REPO_ROOT / "docs" / "wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave58_apple_metal_sidestore_prompts_and_relay",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/recomp/src/lib.rs",
        "// Builds macOS arm64 per-game AOT library outside repo clone (BB_RECOMP_LIB)\n"
        'extern "C" fn uu_recomp_init(guest_base: u64) -> i32 { let _ = guest_base; 0 }\n'
        "// synthetic CI test fixture with zero game bytes\n",
    )
    _write(
        root,
        "apple/metal/renderer.m",
        "// M20 C ABI extern \"C\" renderer\n"
        "// synthetic offscreen triangle + texture checksum probe\n"
        "// button_prompts override and texture_cache redraw hook\n",
    )
    _write(
        root,
        "docs/apple/allowlist.md",
        "# Apple Allowlist\nSPDX: GPL-2.0\nallowlist revision pinned.\n",
    )
    _write(
        root,
        "tools/write_ci_manifest.py",
        'PLATFORMS = ("linux", "windows", "macos")\n',
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "# Installs notice to Contents/Resources/licenses/\n"
        "# Uses macOS Keychain for credentials\n"
        "# iannitram/save-relay v1.0.0-rc.3 a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50\n",
    )
    _write(
        root,
        "packaging/macos/Info.plist",
        "<plist><dict><key>CFBundleName</key><string>Uncharted</string></dict></plist>\n",
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        "# Builds 3 separate per-game .app bundles per #1148 amendment\n",
    )
    for i in (1, 2, 3):
        _write(
            root,
            f"packaging/save-relay/uncharted-{i}.json",
            json.dumps(
                {
                    "game": f"u{i}",
                    "repo": "iannitram/save-relay",
                    "tag": "v1.0.0-rc.3",
                    "commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
                }
            ),
        )
    _write(
        root,
        "apple/sidestore/apps.json",
        json.dumps({"sidestore": True, "bundles": ["u1", "u2", "u3"]}),
    )
    _write(
        root,
        "crates/runtime/src/pad/apple.rs",
        "// Profiles: Xbox PlayStation Switch Pro Joy-Con MFi extendedGamepad\n"
        "// GCControllerDidConnect hot_plug\n"
        "// Families: GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Joy-Con\n"
        "// button_prompts override\n",
    )
    _write(
        root,
        "apple/ios/TouchOverlay.swift",
        "// auto_hide touch overlay when controller connected; hideTouch isHidden\n",
    )
    _write(
        root,
        "apple/ios/SaveRelay.swift",
        'let prompt = "Would you like to download the rest of the game files?"\n'
        "// Reuses Dropbox PKCE Keychain token\n"
        "// HTTP Range .part resume with SHA-256 verification and atomic move\n",
    )


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = CHECKER.main(argv)
    return rc, buf.getvalue()


class Wave58AppleMetalSidestoreTests(unittest.TestCase):
    def test_metadata_and_contract(self) -> None:
        self.assertEqual(CHECKER.WAVE, 58)
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.ISSUES, [396, 408, 409, 410, 441, 523, 252])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_clean_repo_passes_with_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            report = CHECKER.run_audit(root)
            self.assertTrue(report["passed"], report["findings"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["wave"], 58)

    def test_cli_non_strict_exits_zero_with_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, out = _run_cli(["--repo-root", tmp])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertFalse(payload["passed"])
            self.assertGreater(payload["finding_count"], 0)

    def test_cli_strict_exits_one_with_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, out = _run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(out)
            self.assertFalse(payload["passed"])

    def test_cli_strict_exits_zero_when_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rc, out = _run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertTrue(payload["passed"])

    def test_source_hygiene_no_forbidden_substrings(self) -> None:
        forbidden_py = ("sub" + "process", "GPL-" + "3.0", "dvdroot_" + "ps4", "0x702" + "0000000")
        cusa_re = re.compile(r"CUSA\d{5}")
        for path in (CHECKER_PATH, Path(__file__)):
            text = path.read_text(encoding="utf-8")
            for token in forbidden_py:
                self.assertNotIn(token, text, f"{token} in {path.name}")
            self.assertIsNone(cusa_re.search(text), f"literal title id in {path.name}")
        if PLAN_PATH.is_file():
            plan_text = PLAN_PATH.read_text(encoding="utf-8")
            self.assertNotIn("GPL-" + "3.0", plan_text)
            self.assertIsNone(cusa_re.search(plan_text))
            self.assertNotIn("dvdroot_" + "ps4", plan_text)

    def test_396_hardcoded_guest_base_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            base_addr = "0x702" + "0000000"
            _write(root, "crates/recomp/src/lib.rs", f"const BASE: u64 = {base_addr};\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("RECOMP803_HARDCODED_GUEST_BASE", 396), codes)

    def test_396_forbidden_gplv3_or_bbnet20_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            lic = "GPL-" + "3.0"
            _write(root, "crates/recomp/src/lib.rs", f"// {lic}\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("RECOMP803_FORBIDDEN_GPLV3_OR_BBNET20", 396), codes)

    def test_396_missing_out_of_tree_or_c_abi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/recomp/src/lib.rs", "// empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("RECOMP803_MISSING_OUT_OF_TREE_OR_C_ABI", 396), codes)

    def test_408_missing_probe_or_c_abi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/metal/renderer.m", "// empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("METAL804_MISSING_PROBE_OR_C_ABI", 408), codes)

    def test_408_bbnet20_linkage_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/metal/renderer.m", "// M20 extern \"C\" triangle checksum link gpu/bbnet20\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("METAL804_BBNET20_LINKAGE", 408), codes)

    def test_408_missing_spdx_notice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "docs/apple/allowlist.md", "# empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("METAL804_MISSING_SPDX_NOTICE", 408), codes)

    def test_409_manifest_missing_macos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "tools/write_ci_manifest.py", 'PLATFORMS = ("linux", "windows")\n')
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE805_MANIFEST_MISSING_MACOS", 409), codes)

    def test_409_stale_mac_probe_text_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "packaging/macos/Info.plist", "<string>Mac app is 1.x probe only</string>\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE805_STALE_MAC_PROBE_TEXT", 409), codes)

    def test_409_paid_ios_entitlement_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/ios/app.entitlements", "<key>com.apple.developer.kernel.increased-memory-limit</key>\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE805_PAID_IOS_ENTITLEMENT", 409), codes)

    def test_409_missing_three_thin_ipas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/sidestore/apps.json", json.dumps({"sidestore": True, "bundles": ["u1"]}))
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE805_MISSING_THREE_THIN_IPAS", 409), codes)

    def test_410_missing_controller_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/pad/apple.rs", "// Xbox only\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE806_MISSING_CONTROLLER_PROFILES", 410), codes)

    def test_410_missing_hotplug_or_autohide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/ios/TouchOverlay.swift", "// always visible\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE806_MISSING_HOTPLUG_OR_AUTOHIDE", 410), codes)

    def test_441_missing_prompt_families(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/pad/apple.rs", "// GCXboxGamepad only\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE812_MISSING_PROMPT_FAMILIES", 441), codes)

    def test_441_missing_override_or_cache_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/metal/renderer.m", "// M20 extern \"C\" triangle checksum\n")
            _write(root, "crates/runtime/src/pad/apple.rs", "// GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Joy-Con\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("APPLE812_MISSING_OVERRIDE_OR_CACHE_HOOK", 441), codes)

    def test_523_missing_firstboot_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/ios/SaveRelay.swift", "// Dropbox PKCE Keychain Range .part SHA-256\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("IOS813_MISSING_FIRSTBOOT_PROMPT", 523), codes)

    def test_523_missing_pkce_keychain_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/ios/SaveRelay.swift", 'let p = "Would you like to download the rest of the game files?"\n// Range .part SHA-256\n')
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("IOS813_MISSING_PKCE_KEYCHAIN_REUSE", 523), codes)

    def test_523_missing_resumable_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/ios/SaveRelay.swift", 'let p = "Would you like to download the rest of the game files?"\n// Dropbox PKCE Keychain\n')
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("IOS813_MISSING_RESUMABLE_SHA256", 523), codes)

    def test_252_mac_903_lock_license_stub_and_three_apps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "packaging/macos/bundle.sh", 'echo "save-relay is not in this build yet"\n')
            _write(root, "packaging/save-relay/uncharted-1.json", json.dumps({"game": "u1"}))
            _write(root, "packaging/save-relay/uncharted-2.json", json.dumps({"game": "u2"}))
            _write(root, "packaging/save-relay/uncharted-3.json", "")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("MAC903_MISSING_RELAY_LOCK", 252), codes)
            self.assertIn(("MAC903_MISSING_LICENSE_OR_KEYCHAIN", 252), codes)
            self.assertIn(("MAC903_STUB_LOCAL_RELAY", 252), codes)
            self.assertIn(("MAC903_MISSING_THREE_APP_BUNDLES", 252), codes)


if __name__ == "__main__":
    unittest.main()
