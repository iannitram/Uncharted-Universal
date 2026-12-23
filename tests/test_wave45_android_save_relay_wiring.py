# Teaching guide — What it does: Verifies tools/check_android_save_relay_wiring.py against the live repo and synthetic defective/clean fixtures (Refs #917).
# How it fits: Runs via unittest or pytest as part of Wave 4 validation for Android Save Relay bridge wiring and lock-pin hygiene.
# What to read next: tools/check_android_save_relay_wiring.py and packaging/save-relay/.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools/check_android_save_relay_wiring.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_android_save_relay_wiring", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(
        root,
        "android/save_relay_bridge.cpp",
        'extern "C" int bb_android_save_relay_init(void) { return 0; }\n'
        'const char* GAME_ID = "CUSA02344";\n'
        'const char* RELAY_SLUG = "uncharted-1";\n',
    )
    _write(
        root,
        "android/apk/src/save_relay.rs",
        'extern "C" { fn bb_android_save_relay_init() -> i32; }\n'
        'pub const U1_ID: &str = "CUSA09999";\n',
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/GameInfo.java",
        'class GameInfo { static final String ID = "CUSA02344"; }\n',
    )
    _write(
        root,
        "android/apk/src/game.rs",
        'pub const TITLE_SLUG: &str = "uncharted-1";\n',
    )
    _write(
        root,
        "packaging/save-relay/uncharted-1.json",
        json.dumps({"slug": "uncharted-1", "title_id": "CUSA02344"}),
    )
    _write(
        root,
        "android/components.lock.json",
        json.dumps({"save_relay": {"version": "v1.0.0-rc.2"}}),
    )
    _write(
        root,
        "packaging/linux/components.lock.json",
        json.dumps({"save_relay": {"version": "v1.0.0-rc.3"}}),
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/usr/bin/env bash\n"
        "FALLBACK=/home/deck/dev/save-relay/target/aarch64-linux-android/release/libsave_relay.a\n"
        "curl -sLO https://example.invalid/libadrenotools.tar.gz\n"
        "sha256sum libadrenotools.tar.gz\n",
    )
    _write(
        root,
        "android/scripts/build_dependencies.sh",
        "#!/usr/bin/env bash\n"
        "curl -sLO https://example.invalid/libadrenotools.tar.gz\n"
        "sha256sum libadrenotools.tar.gz\n",
    )


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "android/save_relay_bridge.cpp",
        'extern "C" int bb_android_save_relay_init(void) { return 0; }\n',
    )
    _write(
        root,
        "android/apk/src/save_relay.rs",
        'extern "C" { fn bb_android_save_relay_init() -> i32; }\n',
    )
    _write(
        root,
        "android/apk/build.rs",
        'fn main() { println!("cargo:rerun-if-changed=../save_relay_bridge.cpp"); }\n',
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/GameInfo.java",
        "class GameInfo {}\n",
    )
    _write(
        root,
        "packaging/save-relay/uncharted-1.json",
        json.dumps({"slug": "uncharted-1", "title_id": "CUSA02344"}),
    )
    _write(
        root,
        "android/components.lock.json",
        json.dumps({"save_relay": {"version": "v1.0.0-rc.3"}}),
    )
    _write(
        root,
        "packaging/linux/components.lock.json",
        json.dumps({"save_relay": {"version": "v1.0.0-rc.3"}}),
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/usr/bin/env bash\n"
        "bash android/scripts/build_dependencies.sh\n",
    )
    _write(
        root,
        "android/scripts/build_dependencies.sh",
        "#!/usr/bin/env bash\n"
        "curl -sLO https://example.invalid/libadrenotools.tar.gz\n"
        "sha256sum libadrenotools.tar.gz\n",
    )


class AndroidSaveRelayWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.auditor = _load_auditor()

    def test_live_repo_report_schema_and_default_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.auditor.main(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["issue"], "#917")
        self.assertIn(report["status"], {"clean", "findings"})
        for key in (
            "bridge_compilation",
            "manifest_duplication",
            "lock_version_drift",
            "build_script_hygiene",
        ):
            self.assertIn(key, report["checks"])
        self.assertEqual(
            report["finding_count"],
            sum(len(c["findings"]) for c in report["checks"].values()),
        )

    def test_defective_fixture_flags_all_subfindings_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.auditor.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            self.assertTrue(report["checks"]["bridge_compilation"]["findings"])
            self.assertTrue(report["checks"]["manifest_duplication"]["findings"])
            self.assertIn("android/apk/src/save_relay.rs", report["checks"]["manifest_duplication"]["divergent_title_ids"])
            self.assertTrue(report["checks"]["lock_version_drift"]["findings"])
            hygiene = report["checks"]["build_script_hygiene"]
            self.assertTrue(hygiene["has_deck_local_path"])
            self.assertTrue(hygiene["duplicated_adrenotools"])
            self.assertTrue(hygiene["duplicated_sha256_check"])

            buf_default = io.StringIO()
            with contextlib.redirect_stdout(buf_default):
                rc_default = self.auditor.main(["--root", str(root)])
            self.assertEqual(rc_default, 0)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.auditor.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc_strict, 1)
            strict_report = json.loads(buf_strict.getvalue())
            self.assertEqual(strict_report["finding_count"], report["finding_count"])

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.auditor.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["status"], "clean")
            self.assertEqual(report["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
