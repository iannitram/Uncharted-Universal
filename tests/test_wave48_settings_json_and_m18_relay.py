# Teaching guide — What it does: Unit tests for tools/check_settings_json_and_m18_relay.py and docs/settings-json-and-m18-save-relay-plan.md (Refs #921, #249, #250, #1148).
# How it fits: Verifies Wave Train 18 Wave 2 plan tokens, live-repo report mode, defective fixture detection, and clean fixture strict-mode pass.
# What to read next: tools/check_settings_json_and_m18_relay.py and docs/settings-json-and-m18-save-relay-plan.md.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_settings_json_and_m18_relay.py"
PLAN_PATH = REPO_ROOT / "docs" / "settings-json-and-m18-save-relay-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_settings_json_and_m18_relay", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(root, "app/src/settings_file.rs", "pub fn set_extra() { std::fs::write(p, b\"{}\").unwrap(); }\n")
    _write(root, "app/src/settings_store.rs", "pub fn set_button_prompts() { std::fs::rename(a, b).unwrap(); }\n")
    _write(root, "crates/core/src/language.rs", "pub fn write_setting() { std::fs::rename(a, b).unwrap(); }\n")
    _write(root, "crates/cli/src/commands.rs", "pub fn parse_prompts(s: &str) -> &str { s }\n")
    _write(root, "packaging/save-relay/uncharted-1.json", "{\"game\":\"u1\"}\n")
    _write(root, "packaging/save-relay/upstream.json", "{\"tag\":\"v0.9.0\",\"upstream_commit\":\"000000\"}\n")
    _write(root, "android/components.lock.json", "{\"components\":{\"save-relay\":{\"version\":\"v0.9.0\"}}}\n")
    _write(root, "android/LICENSES.md", "save-relay v1.0.0-rc.2\n")
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        "<provider android:name=\".SharedTokenProvider\" android:authorities=\"org.uncharted.universal.shared\" />\n",
    )
    _write(root, "android/save_relay_bridge.cpp", "// legacy uncompiled stub\n")
    _write(root, "crates/core/src/saves.rs", "// single slot only\n")
    _write(root, "crates/core/src/launch.rs", "// no env wiring\n")


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "app/src/settings_file.rs",
        "pub fn set_extra(path: &std::path::Path) { let tmp = path.with_extension(\"tmp\"); std::fs::rename(tmp, path).unwrap(); }\n",
    )
    _write(root, "crates/cli/src/commands.rs", "pub fn parse(id: &str) { let _ = Choice::from_id(id); }\n")
    for idx in (1, 2, 3):
        _write(root, f"packaging/save-relay/uncharted-{idx}.json", json.dumps({"game": f"u{idx}"}) + "\n")
    _write(
        root,
        "packaging/save-relay/upstream.json",
        json.dumps(
            {
                "tag": "v1.0.0-rc.3",
                "upstream_commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
            }
        )
        + "\n",
    )
    _write(
        root,
        "android/components.lock.json",
        json.dumps(
            {
                "components": {
                    "save-relay": {
                        "version": "v1.0.0-rc.3",
                        "upstream_commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
                        "build_from_source": True,
                    }
                }
            }
        )
        + "\n",
    )
    _write(root, "android/LICENSES.md", "save-relay v1.0.0-rc.3\n")
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        "<provider android:name=\".SharedTokenProvider\" android:authorities=\"${applicationId}.shared_token\" />\n",
    )
    _write(root, "android/apk/native/save_relay_jni.c", "// active JNI bridge\n")
    _write(root, "crates/core/src/saves.rs", "pub const SAVEDATA_ENV: &str = \"BB_SAVEDATA_DIRS\";\n")
    _write(root, "crates/core/src/launch.rs", "pub fn pass_slots() { let _ = \"BB_SAVEDATA_DIRS\"; }\n")


class SettingsJsonAndM18RelayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_plan_document_covers_required_tokens(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing plan doc: {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8")
        for token in (
            "#921",
            "#249",
            "#250",
            "#1148",
            "settings_file.rs",
            "Choice::from_id",
            "v1.0.0-rc.3",
            "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
            "BB_SAVEDATA_DIRS",
            "SharedTokenProvider",
            "save_relay_jni.c",
        ):
            self.assertIn(token, text, f"Plan doc missing expected token: {token}")

    def test_live_repo_report_mode_exits_zero_with_schema(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [921, 249, 250, 1148])
        self.assertIn(payload["status"], {"clean", "findings"})
        for key in (
            "settings_json_atomic_and_dedup_921",
            "m18_save_relay_pins_and_manifests_249",
            "android_705_token_provider_and_slots_250",
        ):
            self.assertIn(key, payload["checks"])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_flags_all_checks_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.checker.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            checks = {item["check"] for item in report["findings"]}
            self.assertIn("settings_file_non_atomic_write", checks)
            self.assertIn("settings_json_multiple_writers", checks)
            self.assertIn("cli_missing_shared_choice_from_id", checks)
            self.assertIn("save_relay_manifest_missing_or_invalid", checks)
            self.assertIn("save_relay_upstream_pin_drift", checks)
            self.assertIn("android_components_lock_drift", checks)
            self.assertIn("android_licenses_stale_rc2", checks)
            self.assertIn("android_token_provider_authority_not_parameterized", checks)
            self.assertIn("android_save_relay_jni_missing", checks)
            self.assertIn("android_legacy_save_relay_bridge_present", checks)
            self.assertIn("missing_bb_savedata_dirs_slot_sync", checks)

            code_default, _ = self._run_cli("--root", str(root))
            self.assertEqual(code_default, 0)

            code_strict, out_strict = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code_strict, 1)
            self.assertEqual(json.loads(out_strict)["finding_count"], report["finding_count"])

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "clean")
            self.assertEqual(payload["finding_count"], 0)


if __name__ == "__main__":
    sys.exit(unittest.main())
