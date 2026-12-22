# Teaching guide — What it does: Verifies Wave 54 Wave 4 Apple Metal, SideStore, prompts, first-boot Range resume, and Mac 3-app save-relay checker plus plan doc coverage.
# How it fits: Pure stdlib unittest suite exercising metadata, pure helpers, clean/fault synthetic repos, and CLI --json/--strict flags.
# What to read next: tools/check_wave54_apple_metal_sidestore_and_prompts.py and docs/wave54-apple-metal-release-and-campaign-soak-plan.md.
"""Unit tests for Wave 54 Wave 4 Apple Metal, SideStore, prompts, and save-relay checker."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave54_apple_metal_sidestore_and_prompts.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave54-apple-metal-release-and-campaign-soak-plan.md"

FORBIDDEN_LICENSE_TOKEN = "GPL-" + "3.0"
ALL_HELIUM_ISSUES = (
    396,
    408,
    409,
    410,
    441,
    523,
    252,
    430,
    112,
    111,
    157,
    154,
    160,
    130,
    77,
    78,
)


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave54_apple_metal_sidestore_and_prompts",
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
        "// never bbnet20\npub struct GuestAddressConfig { pub guest_base: u64 }\n"
        "pub fn default_base(cfg: &GuestAddressConfig) -> u64 { let _ = 0x7020000000u64; cfg.guest_base }\n",
    )
    _write(
        root,
        "apple/metal_probe.mm",
        "// offscreen synthetic triangle MTLTexture checksum probe\n"
        "int verify_probe_checksum() { return 0; }\n",
    )
    _write(
        root,
        "tools/write_ci_manifest.py",
        "PLATFORMS = ('linux', 'windows', 'macos')\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "#!/usr/bin/env bash\n"
        "# Uses packaging/save-relay/uncharted-1.json uncharted-2.json uncharted-3.json\n"
        "# Copies notices into Contents/Resources/licenses/\n",
    )
    _write(
        root,
        "apple/ios/Entitlements.plist",
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<plist version=\"1.0\"><dict></dict></plist>\n",
    )
    _write(
        root,
        "apple/ios/ControllerBridge.swift",
        "import GameController\n"
        "func bind(_ c: GCController, overlay: AnyObject) { _ = c }\n",
    )
    _write(
        root,
        "apple/ios/TouchOverlay.swift",
        "final class TouchOverlay { var isHidden: Bool = false }\n",
    )
    _write(
        root,
        "apple/ios/FirstBootDownload.swift",
        'let prompt = "Would you like to download the rest of the game files?"\n'
        'let header = "Range: bytes=0-"\n'
        'let temp = "file.part"\n'
        "// verify sha256 before atomic move\n",
    )
    _write(
        root,
        "crates/core/src/relay.rs",
        "pub struct SaveRelayClient;\n",
    )


class Wave54AppleMetalSidestoreAndPromptsTests(unittest.TestCase):
    def test_metadata_and_plan_doc_coverage(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 54)
        self.assertEqual(CHECKER.ISSUES, [396, 408, 409, 410, 441, 523, 252])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

        checker_src = CHECKER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", checker_src)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, checker_src)

        if PLAN_DOC_PATH.is_file():
            doc = PLAN_DOC_PATH.read_text(encoding="utf-8")
            self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, doc)
            for issue_num in ALL_HELIUM_ISSUES:
                self.assertIn(f"#{issue_num}", doc)

    def test_resolve_apple_button_prompt_family(self) -> None:
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCDualSenseGamepad"),
            "playstation",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCDualShockGamepad"),
            "playstation",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCExtendedGamepad", "PlayStation"),
            "playstation",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCExtendedGamepad", "Switch Pro"),
            "nintendo",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCExtendedGamepad", "Joy-Con"),
            "nintendo",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCXboxGamepad"),
            "xbox",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family("GCExtendedGamepad", "MFi Generic"),
            "xbox",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family(
                "GCDualSenseGamepad", last_input_was_keyboard_on_mac=True
            ),
            "keyboard",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family(
                "GCDualSenseGamepad",
                manual_override="nintendo",
                last_input_was_keyboard_on_mac=True,
            ),
            "nintendo",
        )
        self.assertEqual(
            CHECKER.resolve_apple_button_prompt_family(
                "GCDualSenseGamepad", manual_override="auto"
            ),
            "playstation",
        )
        with self.assertRaises(ValueError):
            CHECKER.resolve_apple_button_prompt_family(
                "GCXboxGamepad", manual_override="steamdeck"
            )

    def test_compute_resumable_download_plan(self) -> None:
        sha_a = "a" * 64
        sha_b = "b" * 64
        sha_c = "c" * 64
        sha_d = "d" * 64
        manifest = [
            {"path": "a.pak", "size": 100, "sha256": sha_a},
            {"path": "b.pak", "size": 200, "sha256": sha_b},
            {"path": "c.pak", "size": 300, "sha256": sha_c},
            {"path": "d.pak", "size": 400, "sha256": sha_d},
        ]
        disk_state = {
            "a.pak": {"verified_size": 100, "verified_sha256": sha_a},
            "b.pak": {"verified_size": 200, "verified_sha256": "0" * 64},
            "c.pak": {"part_bytes": 120},
            "d.pak": {"part_bytes": 0},
        }
        plan = CHECKER.compute_resumable_download_plan(manifest, disk_state)
        self.assertEqual(plan["complete_files"], ["a.pak"])
        self.assertEqual(plan["corrupt_reset_files"], ["b.pak"])
        self.assertEqual(
            plan["resume_range_requests"],
            [
                {
                    "path": "c.pak",
                    "offset": 120,
                    "range_header": "bytes=120-",
                    "remaining": 180,
                }
            ],
        )
        self.assertEqual(plan["fresh_files"], ["d.pak"])
        self.assertEqual(plan["total_bytes"], 1000)
        self.assertEqual(plan["remaining_bytes"], 200 + 180 + 400)

        with self.assertRaises(ValueError):
            CHECKER.compute_resumable_download_plan(
                [{"path": "x.pak", "size": True, "sha256": sha_a}], {}
            )
        with self.assertRaises(ValueError):
            CHECKER.compute_resumable_download_plan(
                [{"path": "x.pak", "size": 10, "sha256": "short"}], {}
            )

    def test_clean_synthetic_repo_has_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            report = CHECKER.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["findings"], [])

    def test_each_finding_code_individually(self) -> None:
        cases = [
            (
                "HARDCODED_BLOODBORNE_0X7020000000_MAPPING",
                "crates/recomp/src/lib.rs",
                "pub const BASE: u64 = 0x7020000000;\n",
            ),
            (
                "FORBIDDEN_BBNET20_ADOPTION",
                "apple/net.mm",
                "use_bbnet20_socket();\n",
            ),
            (
                "APPLE_METAL_SYNTHETIC_PROBE_MISSING",
                "apple/metal_probe.mm",
                "int stub() { return 0; }\n",
            ),
            (
                "MACOS_RELEASE_MANIFEST_OR_BUNDLE_STALE_1X",
                "tools/write_ci_manifest.py",
                "PLATFORMS = ('linux', 'windows')\n",
            ),
            (
                "MACOS_RELEASE_MANIFEST_OR_BUNDLE_STALE_1X",
                "packaging/macos/bundle.sh",
                "# Mac app is 1.x\n# uncharted-1.json uncharted-2.json uncharted-3.json Contents/Resources/licenses\n",
            ),
            (
                "IOS_FREE_APPLE_ID_FORBIDDEN_ENTITLEMENT",
                "apple/ios/Entitlements.plist",
                "<plist><dict><key>com.apple.developer.kernel.increased-memory-limit</key><true/></dict></plist>\n",
            ),
            (
                "APPLE_GAMECONTROLLER_OR_TOUCH_HIDE_MISSING",
                "apple/ios/ControllerBridge.swift",
                "final class EmptyBridge {}\n",
            ),
            (
                "IOS_FIRSTBOOT_PROMPT_OR_RANGE_RESUME_MISSING",
                "apple/ios/FirstBootDownload.swift",
                "final class IncompleteFirstBoot {}\n",
            ),
            (
                "MACOS_SAVE_RELAY_LOCAL_STUB_OR_3APP_MISSING",
                "crates/core/src/relay.rs",
                'pub const MSG: &str = "save-relay is not in this build yet (roadmap 9.01)";\n',
            ),
            (
                "MACOS_SAVE_RELAY_LOCAL_STUB_OR_3APP_MISSING",
                "packaging/macos/bundle.sh",
                "#!/usr/bin/env bash\necho missing manifests\n",
            ),
        ]
        for expected_code, rel_path, bad_content in cases:
            with self.subTest(code=expected_code, path=rel_path):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_repo(root)
                    if expected_code == "APPLE_GAMECONTROLLER_OR_TOUCH_HIDE_MISSING":
                        (root / "apple/ios/TouchOverlay.swift").unlink()
                    _write(root, rel_path, bad_content)
                    report = CHECKER.audit_repo(root)
                    codes = {item["code"] for item in report["findings"]}
                    self.assertIn(expected_code, codes)
                    self.assertFalse(report["ok"])

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["finding_count"], 0)

            _write(root, "crates/core/src/relay.rs", '"save-relay is not in this build yet"')
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_non_strict = CHECKER.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)
            payload2 = json.loads(buf2.getvalue())
            self.assertFalse(payload2["ok"])

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_strict = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
