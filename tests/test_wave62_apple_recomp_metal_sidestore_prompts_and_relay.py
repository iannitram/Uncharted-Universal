# Teaching guide — What it does: Unit tests for the Wave 62 Wave 3 Apple auditor (24 tests, stdlib only, in-process CLI).
# How it fits: Verifies clean fixtures, failure modes, hygiene gates, Rust lifetime scanning, and CLI behavior in-process.
# What to read next: tools/check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
AUDITOR_PATH = TOOLS_DIR / "check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave62_wave3", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


AUDITOR = _load_auditor()


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _populate_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/recomp/src/lib.rs",
        "pub fn compile<'a>(guest_base: u64, out_dir: &'a str) -> u64 { let _ = out_dir; guest_base } // recomp-out\n",
    )
    _write(
        root,
        "docs/apple/feasibility-211.md",
        "# Apple Feasibility\nSynthetic macOS arm64 CI coverage.\nAllowlist SPDX ledger.\n",
    )
    _write(
        root,
        "apple/metal_probe.mm",
        "// Narrow M20 C ABI\nvoid run_offscreen_triangle_checksum() {}\n",
    )
    _write(
        root,
        "tools/write_ci_manifest.py",
        'PLATFORMS = ["linux", "windows", "macos"]\nASSET = "uncharted-macos.zip"\n',
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        """
        #!/usr/bin/env bash
        # save-relay v1.0.0-rc.3 a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50
        cp uncharted-1.json uncharted-2.json uncharted-3.json "$APP/Contents/Resources/"
        cp -R licenses/ "$APP/Contents/Resources/licenses/"
        """,
    )
    _write(root, "packaging/rust_faces.sh", "#!/usr/bin/env bash\necho rust_faces\n")
    _write(
        root,
        "apple/export_ipas.sh",
        """
        #!/usr/bin/env bash
        # u1 u2 u3 thin unsigned ipa
        DEST="Dropbox/_transfers/Uncharted-Universal/ios/"
        echo "$DEST"
        """,
    )
    _write(
        root,
        "apple/controller.mm",
        "// Xbox PlayStation Switch Pro Joy-Con MFi extended gamepad hot-plug didConnect\n",
    )
    _write(
        root,
        "apple/touch_overlay.mm",
        "// Auto-hide touch controls on connect; restore on disconnect.\n",
    )
    _write(
        root,
        "apple/prompts.mm",
        "// GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Joy-Con manual override\n",
    )
    _write(
        root,
        "crates/core/src/prepare.rs",
        "pub fn generate_prompt_sheets() { /* from user data */ }\n",
    )
    _write(
        root,
        "apple/first_boot_download.swift",
        """
        let prompt = "Would you like to download the rest of the game files?"
        // Keychain PKCE OAuth token reuse
        // HTTP Range .part SHA-256 checkpoint resume
        """,
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        "pub fn sync() { /* Keychain pre-launch pull, post-quit push, offline fallback */ }\n",
    )


class Wave62Wave3AuditorTests(unittest.TestCase):
    def test_01_clean_fixture_has_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            self.assertEqual(AUDITOR.run_audit(root), [])

    def test_02_issues_tuple_matches_contract(self) -> None:
        self.assertEqual(AUDITOR.ISSUES, (396, 408, 409, 410, 441, 523, 252))

    def test_03_396_hardcoded_guest_base_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/recomp/src/lib.rs", "const B: u64 = 0x7020000000; // recomp-out")
            codes = {f.code for f in AUDITOR.run_audit(root, (396,))}
            self.assertIn("RECOMP_HARDCODED_GUEST_BASE", codes)

    def test_04_396_missing_out_dir_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/recomp/src/lib.rs", "pub fn c(guest_base: u64) -> u64 { guest_base }")
            codes = {f.code for f in AUDITOR.run_audit(root, (396,))}
            self.assertIn("RECOMP_OUT_DIR_MISSING", codes)

    def test_05_396_bbnet20_forbidden_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/recomp/src/lib.rs", "// bbnet20 recomp-out guest_base")
            codes = {f.code for f in AUDITOR.run_audit(root, (396,))}
            self.assertIn("RECOMP_BBNET20_FORBIDDEN", codes)

    def test_06_396_missing_doc_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "docs/apple/feasibility-211.md").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, (396,))}
            self.assertIn("APPLE_DOC_MISSING", codes)

    def test_07_408_missing_m20_abi_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/metal_probe.mm", "void offscreen_triangle_checksum() {}")
            codes = {f.code for f in AUDITOR.run_audit(root, (408,))}
            self.assertIn("METAL_M20_ABI_MISSING", codes)

    def test_08_408_missing_checksum_probe_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/metal_probe.mm", "// M20 C ABI stub")
            codes = {f.code for f in AUDITOR.run_audit(root, (408,))}
            self.assertIn("METAL_PROBE_MISSING", codes)

    def test_09_408_bbnet20_forbidden_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/metal_probe.mm", "// M20 checksum triangle gpu/bbnet20")
            codes = {f.code for f in AUDITOR.run_audit(root, (408,))}
            self.assertIn("METAL_BBNET20_FORBIDDEN", codes)

    def test_10_409_stale_mac_1x_note_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "tools/write_ci_manifest.py", '# the Mac app is 1.x\nASSET="uncharted-macos.zip"\n')
            codes = {f.code for f in AUDITOR.run_audit(root, (409,))}
            self.assertIn("CI_MANIFEST_STALE_MAC_NOTE", codes)

    def test_11_409_missing_macos_manifest_entry_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "tools/write_ci_manifest.py", 'PLATFORMS = ["linux", "windows"]\n')
            codes = {f.code for f in AUDITOR.run_audit(root, (409,))}
            self.assertIn("CI_MANIFEST_MACOS_MISSING", codes)

    def test_12_409_missing_dropbox_ios_path_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/export_ipas.sh", "# u1 u2 u3\n")
            codes = {f.code for f in AUDITOR.run_audit(root, (409,))}
            self.assertIn("IOS_DROPBOX_PATH_MISSING", codes)

    def test_13_409_paid_entitlement_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "apple/export_ipas.sh",
                "# u1 u2 u3 Dropbox/_transfers/Uncharted-Universal/ios/ com.apple.developer.kernel.increased-memory-limit\n",
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (409,))}
            self.assertIn("IOS_PAID_ENTITLEMENT_FORBIDDEN", codes)

    def test_14_410_missing_controller_families_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/controller.mm", "// xbox hot-plug")
            codes = {f.code for f in AUDITOR.run_audit(root, (410,))}
            self.assertIn("GC_FAMILIES_INCOMPLETE", codes)

    def test_15_410_missing_touch_autohide_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/touch_overlay.mm", "// static overlay")
            codes = {f.code for f in AUDITOR.run_audit(root, (410,))}
            self.assertIn("IOS_TOUCH_AUTOHIDE_MISSING", codes)

    def test_16_410_missing_hotplug_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/controller.mm", "// xbox playstation switch joy-con mfi extended")
            codes = {f.code for f in AUDITOR.run_audit(root, (410,))}
            self.assertIn("GC_HOTPLUG_MISSING", codes)

    def test_17_441_missing_gc_prompt_class_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/prompts.mm", "// GCXboxGamepad Switch override")
            codes = {f.code for f in AUDITOR.run_audit(root, (441,))}
            self.assertIn("PROMPTS_GC_CLASS_MISSING", codes)

    def test_18_441_bundled_art_forbidden_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/prepare.rs", "pub const X: &str = \"bundled_art\";")
            codes = {f.code for f in AUDITOR.run_audit(root, (441,))}
            self.assertIn("PROMPTS_BUNDLED_ART_FORBIDDEN", codes)

    def test_19_523_missing_prompt_string_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "apple/first_boot_download.swift", "// Keychain PKCE Range .part SHA-256")
            codes = {f.code for f in AUDITOR.run_audit(root, (523,))}
            self.assertIn("IOS_DOWNLOAD_PROMPT_MISSING", codes)

    def test_20_523_missing_resume_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "apple/first_boot_download.swift",
                'let p = "Would you like to download the rest of the game files?" // Keychain OAuth',
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (523,))}
            self.assertIn("IOS_DOWNLOAD_RESUME_MISSING", codes)

    def test_21_252_stale_local_relay_stub_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/core/src/launch.rs",
                'const M: &str = "save-relay is not in this build yet"; // Keychain pull push offline',
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (252,))}
            self.assertIn("MAC_LOCAL_RELAY_STUB_PRESENT", codes)

    def test_22_252_missing_bundle_licenses_and_pin_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "packaging/macos/bundle.sh", "# uncharted-1.json uncharted-2.json uncharted-3.json\n")
            codes = {f.code for f in AUDITOR.run_audit(root, (252,))}
            self.assertIn("MAC_BUNDLE_LICENSES_MISSING", codes)
            self.assertIn("MAC_BUNDLE_RELAY_PIN_MISSING", codes)

    def test_23_hygiene_forbidden_tokens_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            bad_id = "CU" + "SA" + "54321"
            bad_dir = "dvdroot_" + "ps4"
            bad_lic = "GPL-" + "3.0"
            _write(root, "apple/metal_probe.mm", f"// M20 checksum triangle {bad_id} {bad_dir} {bad_lic}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, (408,))}
            self.assertIn("HYGIENE_TITLE_ID", codes)
            self.assertIn("HYGIENE_LEGACY_DUMP_ROOT", codes)
            self.assertIn("HYGIENE_FORBIDDEN_LICENSE", codes)

    def test_24_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = AUDITOR.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_clean, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["finding_count"], 0)

            _write(root, "crates/core/src/launch.rs", 'const M: &str = "save-relay is not in this build yet";')
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_strict = AUDITOR.main(["--repo-root", str(root), "--issues", "252", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
