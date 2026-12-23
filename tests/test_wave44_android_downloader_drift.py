#!/usr/bin/env python3
"""Unit tests for Wave 5 Android triple-stack downloader & dead JobService auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_android_downloader_drift.py"


def _load_module() -> Any:
    spec = importlib.util.spec_from_file_location("check_android_downloader_drift", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module from {TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_file(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def _run_cli(mod: Any, argv: list[str]) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        rc = mod.main(argv)
    return rc, stdout_buf.getvalue(), stderr_buf.getvalue()


class TestAndroidDownloaderDriftAuditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_module()

    def test_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/GameDownload.java",
                """package org.uncharted.universal;
public class GameDownload {
    // Removed direct content.dropboxapi.com/2/files/download call
    void start() {
        SaveRelay.downloadGameFiles();
    }
}
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/DropboxAuth.java",
                """package org.uncharted.universal;
public class DropboxAuth {
    /* api.dropboxapi.com/oauth2/token handled by save-relay */
}
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/GameInfo.java",
                """package org.uncharted.universal;
public class GameInfo {
    static final String MARKER = "game-files.json";
}
""",
            )
            _write_file(
                root,
                "android/apk/src/game.rs",
                """pub const MARKER: &str = "game-files.json";
""",
            )
            _write_file(
                root,
                "android/apk/native/save_relay.h",
                """int save_relay_download_game_files(void);
""",
            )
            _write_file(
                root,
                "android/apk/native/save_relay_jni.c",
                """int jni_dl(void) { return save_relay_download_game_files(); }
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/SaveRelay.java",
                """package org.uncharted.universal;
public class SaveRelay {
    public static native int downloadGameFiles();
}
""",
            )
            _write_file(
                root,
                "android/apk/src/save_relay.rs",
                """extern "C" { fn save_relay_download_game_files() -> i32; }
""",
            )
            _write_file(
                root,
                "android/save_relay_bridge.cpp",
                """int bridge_dl() { return save_relay_download_game_files(); }
""",
            )
            _write_file(
                root,
                "android/apk/native/android_bridge.cpp",
                """void probe() {
    bb_android_open_vulkan_driver();
}
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/Home.java",
                """package org.uncharted.universal;
public class Home {
    void schedule() {}
}
""",
            )
            _write_file(
                root,
                "android/components.lock.json",
                json.dumps(
                    {
                        "components": {
                            "save-relay": {
                                "tag": "v1.0.0-rc.3",
                                "url": "https://example.invalid/save-relay/v1.0.0-rc.3.tar.gz",
                            }
                        }
                    }
                ),
            )

            rc, out, err = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, msg=f"stderr={err} stdout={out}")
            data = json.loads(out)
            self.assertEqual(data["total_findings"], 0)
            self.assertEqual(data["findings"], [])
            self.assertEqual(data["summary"]["total"], 0)
            self.assertEqual(data["summary"]["by_rule"], {})

    def test_dirty_synthetic_repo_triggers_all_five_rules_without_secret_leak(self) -> None:
        dummy_secret = "DUMMY_TEST_APP_KEY_SECRET_98765"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/GameDownload.java",
                """package org.uncharted.universal;
public class GameDownload {
    static final String URL = "https://content.dropboxapi.com/2/files/download";
    void extractTar(String path) {}
    static final String M = ".installed";
}
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/DropboxAuth.java",
                f"""package org.uncharted.universal;
public class DropboxAuth {{
    static final String APP_KEY = "{dummy_secret}";
    static final String TOKEN_URL = "https://api.dropboxapi.com/oauth2/token";
}}
""",
            )
            _write_file(
                root,
                "android/apk/src/game.rs",
                """pub const MARKER: &str = "game-files.json";
""",
            )
            _write_file(
                root,
                "android/apk/native/save_relay.h",
                """int save_relay_sync(void);
""",
            )
            _write_file(
                root,
                "android/apk/src/save_relay.rs",
                """extern "C" { fn save_relay_download_game_files() -> i32; }
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/GameDownloadJob.java",
                """package org.uncharted.universal;
public class GameDownloadJob {}
""",
            )
            _write_file(
                root,
                "android/apk/java/org/uncharted/universal/Home.java",
                """package org.uncharted.universal;
public class Home {
    void onCreate() {}
}
""",
            )
            _write_file(
                root,
                "android/apk/native/android_bridge.cpp",
                """void probe() {
    dlopen("libvulkan.so", 0);
    vkCreateInstance(nullptr, nullptr, nullptr);
}
""",
            )
            _write_file(
                root,
                "android/components.lock.json",
                json.dumps(
                    {
                        "components": {
                            "save-relay": {
                                "tag": "v1.0.0-rc.2",
                            }
                        }
                    }
                ),
            )

            rc_strict, out_strict, err_strict = _run_cli(
                self.mod, ["--repo-root", str(root), "--json", "--strict"]
            )
            self.assertEqual(rc_strict, 1)
            self.assertNotIn(dummy_secret, out_strict)
            self.assertNotIn(dummy_secret, err_strict)

            data = json.loads(out_strict)
            rule_ids = {item["rule"] for item in data["findings"]}
            expected = {
                "java_direct_dropbox_downloader",
                "save_relay_game_files_ffi_gap",
                "disk_layout_marker_divergence",
                "dead_job_service_and_open_coded_vulkan",
                "save_relay_lock_version_drift",
            }
            self.assertEqual(rule_ids, expected)
            self.assertEqual(data["total_findings"], len(data["findings"]))
            self.assertEqual(data["summary"]["total"], data["total_findings"])

            rc_nonstrict, out_nonstrict, _ = _run_cli(self.mod, ["--repo-root", str(root), "--json"])
            self.assertEqual(rc_nonstrict, 0)
            self.assertNotIn(dummy_secret, out_nonstrict)

    def test_malformed_lock_empty_repo_and_invalid_root(self) -> None:
        # Malformed JSON does not crash
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "android/components.lock.json", "{ invalid json")
            rc, out, _ = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            data = json.loads(out)
            self.assertEqual(data["total_findings"], 1)
            self.assertEqual(data["findings"][0]["rule"], "save_relay_lock_version_drift")

        # Empty temp repo exits 0
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, _ = _run_cli(self.mod, ["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc, 0)
            data = json.loads(out)
            self.assertEqual(data["total_findings"], 0)
            self.assertGreater(len(data["missing_files"]), 0)

        # Invalid --repo-root exits 2
        with tempfile.TemporaryDirectory() as tmp:
            missing_dir = Path(tmp) / "missing-dir"
            rc, _, err = _run_cli(self.mod, ["--repo-root", str(missing_dir)])
            self.assertEqual(rc, 2)
            self.assertIn("invalid --repo-root", err)

    def test_live_repo_smoke_json(self) -> None:
        rc, out, _ = _run_cli(self.mod, ["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertIsInstance(data["findings"], list)
        self.assertIsInstance(data["missing_files"], list)
        self.assertIsInstance(data["summary"], dict)
        self.assertIsInstance(data["total_findings"], int)
        self.assertEqual(data["summary"]["total"], data["total_findings"])


if __name__ == "__main__":
    unittest.main()
