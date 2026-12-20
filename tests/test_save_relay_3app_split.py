# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for the 3-app Save Relay split (#1148, #1022): manifest isolation, --game filtering, and sync_upstream checks.
# How it fits: Called by unittest test runners; coordinates with packaging/save_relay_common.py, packaging/{linux,windows,macos}/bundle_relay.py, and packaging/save-relay/sync_upstream.py.
# What to read next: tests/test_save_relay_bundle.py and packaging/save-relay/sync_upstream.py.
"""Regression tests for the 3-app save-relay split (Refs #1148, #1022)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SAVE_RELAY_DIR = REPO_ROOT / "packaging" / "save-relay"
ANDROID_LICENSES = REPO_ROOT / "android" / "LICENSES.md"
SYNC_UPSTREAM_PATH = SAVE_RELAY_DIR / "sync_upstream.py"

EXPECTED_MANIFESTS = {
    1: ("uncharted-1.json", "uncharted-1", "Uncharted: Drake's Fortune", ["SAVEDATA01*/**"]),
    2: ("uncharted-2.json", "uncharted-2", "Uncharted 2: Among Thieves", ["SAVEDATA02*/**"]),
    3: ("uncharted-3.json", "uncharted-3", "Uncharted 3: Drake's Deception", ["SAVEDATA03*/**"]),
}

DESKTOP_BUNDLERS = (
    ("linux", REPO_ROOT / "packaging" / "linux" / "bundle_relay.py"),
    ("windows", REPO_ROOT / "packaging" / "windows" / "bundle_relay.py"),
    ("macos", REPO_ROOT / "packaging" / "macos" / "bundle_relay.py"),
)

PINNED_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
PINNED_TAG = "v1.0.0-rc.3"
PINNED_REPO = "https://github.com/iannitram/save-relay"
ZERO_SHA256 = "0" * 64


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module {name} from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _write_synthetic_repo(root: pathlib.Path) -> None:
    """Create a minimal valid synthetic repo tree for sync_upstream.check_consistency."""
    save_relay_dir = root / "packaging" / "save-relay"
    save_relay_dir.mkdir(parents=True, exist_ok=True)
    (save_relay_dir / "upstream.json").write_text(
        json.dumps(
            {
                "repo": PINNED_REPO,
                "upstream_commit": PINNED_COMMIT,
                "upstream_date": "2026-11-01",
                "release_tag": PINNED_TAG,
                "release_commit": PINNED_COMMIT,
                "license": "MIT",
                "synced_files": [
                    "packaging/save-relay/LICENSE",
                    "android/apk/native/save_relay.h",
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (save_relay_dir / "LICENSE").write_text("MIT License\n", encoding="utf-8")

    header_path = root / "android" / "apk" / "native" / "save_relay.h"
    header_path.parent.mkdir(parents=True, exist_ok=True)
    header_path.write_text(
        "// Teaching guide — synthetic\nint save_relay_interface_version(void);\n",
        encoding="utf-8",
    )

    for num, (filename, expected_id, title, include) in EXPECTED_MANIFESTS.items():
        manifest = {
            "format": 1,
            "id": expected_id,
            "name": title,
            "saves": {},
            "saves_from": "launcher",
            "include": include,
        }
        (save_relay_dir / filename).write_text(
            json.dumps(manifest, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )

    for platform in ("linux", "macos", "windows"):
        lock_path = root / "packaging" / platform / "components.lock.json"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(
            json.dumps(
                {
                    "save-relay": {
                        "source": PINNED_REPO,
                        "version": PINNED_TAG,
                        "upstream_commit": PINNED_COMMIT,
                        "source_commit": PINNED_COMMIT,
                        "license": "MIT",
                        "asset": f"save-relay-{platform}",
                        "sha256": ZERO_SHA256,
                    }
                }
            )
            + "\n",
            encoding="utf-8",
        )

    android_lock = root / "android" / "components.lock.json"
    android_lock.write_text(
        json.dumps(
            {
                "save-relay": {
                    "source": PINNED_REPO,
                    "version": PINNED_TAG,
                    "upstream_commit": PINNED_COMMIT,
                    "license": "MIT",
                    "build_from_source": True,
                    "build_command": (
                        "cargo build --release --lib --no-default-features "
                        "--features ffi --target aarch64-linux-android"
                    ),
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )

    (root / "android" / "LICENSES.md").write_text(
        f"| save-relay | {PINNED_REPO}/tree/{PINNED_COMMIT} ({PINNED_TAG}) | MIT |\n",
        encoding="utf-8",
    )


class TestPerGameManifestIsolation(unittest.TestCase):
    def test_manifests_exist_with_distinct_ids_and_disjoint_includes(self) -> None:
        seen_ids: set[str] = set()
        seen_includes: set[str] = set()

        for num, (filename, expected_id, _title, expected_include) in EXPECTED_MANIFESTS.items():
            path = SAVE_RELAY_DIR / filename
            self.assertTrue(path.is_file(), f"Missing manifest: {path}")

            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data.get("format"), 1, filename)
            self.assertEqual(data.get("id"), expected_id, filename)
            self.assertEqual(data.get("saves_from"), "launcher", filename)
            self.assertEqual(data.get("include"), expected_include, filename)

            self.assertNotIn(data["id"], seen_ids, f"Duplicate id for u{num}")
            seen_ids.add(data["id"])

            for pattern in data["include"]:
                self.assertNotIn(
                    pattern,
                    seen_includes,
                    f"Overlapping include pattern {pattern!r} in {filename}",
                )
                seen_includes.add(pattern)

        self.assertEqual(seen_ids, {"uncharted-1", "uncharted-2", "uncharted-3"})
        self.assertEqual(
            seen_includes,
            {"SAVEDATA01*/**", "SAVEDATA02*/**", "SAVEDATA03*/**"},
        )


class TestDesktopGameFiltering(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        packaging_dir = str(REPO_ROOT / "packaging")
        if packaging_dir not in sys.path:
            sys.path.insert(0, packaging_dir)
        cls.common = _load_module(
            "save_relay_common_test",
            REPO_ROOT / "packaging" / "save_relay_common.py",
        )
        cls.bundlers = {
            platform: _load_module(f"bundle_relay_{platform}_test", path)
            for platform, path in DESKTOP_BUNDLERS
        }

    def test_game_manifest_numbers_mapping(self) -> None:
        self.assertEqual(
            self.common.GAME_MANIFEST_NUMBERS,
            {
                "u1": (1,),
                "u2": (2,),
                "u3": (3,),
                "all": (1, 2, 3),
            },
        )
        self.assertEqual(self.common.manifest_numbers_for_game("u1"), (1,))
        self.assertEqual(self.common.manifest_numbers_for_game("u2"), (2,))
        self.assertEqual(self.common.manifest_numbers_for_game("u3"), (3,))
        self.assertEqual(self.common.manifest_numbers_for_game("all"), (1, 2, 3))
        self.assertEqual(self.common.manifest_numbers_for_game(), (1, 2, 3))

        with self.assertRaises((KeyError, ValueError)):
            self.common.manifest_numbers_for_game("u4")

    def test_add_desktop_game_arg_defaults_to_all(self) -> None:
        parser = argparse.ArgumentParser()
        self.common.add_desktop_game_arg(parser)

        self.assertEqual(parser.parse_args([]).game, "all")
        for choice in ("u1", "u2", "u3", "all"):
            self.assertEqual(parser.parse_args(["--game", choice]).game, choice)

        with self.assertRaises(SystemExit):
            parser.parse_args(["--game", "u9"])

    def test_all_desktop_bundlers_wire_game_arg(self) -> None:
        for _platform, bundler in DESKTOP_BUNDLERS:
            source = bundler.read_text(encoding="utf-8")
            self.assertIn("add_desktop_game_arg", source, str(bundler))
            self.assertIn("manifest_numbers_for_game", source, str(bundler))

    def test_bundle_relay_game_u1_stages_strictly_one_manifest(self) -> None:
        for platform, bundler in self.bundlers.items():
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as tmp:
                tmp_path = pathlib.Path(tmp)
                fake_bin = tmp_path / "save-relay-bin"
                fake_bin.write_bytes(b"fake-binary")
                cache = tmp_path / "cache"
                with mock.patch.object(
                    bundler.save_relay_common,
                    "resolve_desktop_binary",
                    return_value=fake_bin,
                ):
                    if platform == "macos":
                        macos_dir = tmp_path / "Contents" / "MacOS"
                        resources_dir = tmp_path / "Contents" / "Resources"
                        try:
                            bundler.bundle(macos_dir, resources_dir, cache, game="u1")
                        except OSError:
                            if os.name == "nt":
                                self.skipTest("symlinks unavailable on Windows")
                            raise
                        manifests_dir = resources_dir / "save-relay-manifests"
                        self.assertTrue((macos_dir / "save-relay-manifests").is_symlink())
                    else:
                        stage = tmp_path / "stage"
                        bundler.bundle(stage, cache, game="u1")
                        manifests_dir = stage / "save-relay-manifests"

                staged = sorted(p.name for p in manifests_dir.iterdir())
                self.assertEqual(staged, ["uncharted-1.json"])

    def test_bundle_relay_default_game_all_stages_three_manifests(self) -> None:
        for platform, bundler in self.bundlers.items():
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as tmp:
                tmp_path = pathlib.Path(tmp)
                fake_bin = tmp_path / "save-relay-bin"
                fake_bin.write_bytes(b"fake-binary")
                cache = tmp_path / "cache"
                with mock.patch.object(
                    bundler.save_relay_common,
                    "resolve_desktop_binary",
                    return_value=fake_bin,
                ):
                    if platform == "macos":
                        macos_dir = tmp_path / "Contents" / "MacOS"
                        resources_dir = tmp_path / "Contents" / "Resources"
                        try:
                            bundler.bundle(macos_dir, resources_dir, cache)
                        except OSError:
                            if os.name == "nt":
                                self.skipTest("symlinks unavailable on Windows")
                            raise
                        manifests_dir = resources_dir / "save-relay-manifests"
                    else:
                        stage = tmp_path / "stage"
                        bundler.bundle(stage, cache)
                        manifests_dir = stage / "save-relay-manifests"

                staged = sorted(p.name for p in manifests_dir.iterdir())
                self.assertEqual(
                    staged,
                    ["uncharted-1.json", "uncharted-2.json", "uncharted-3.json"],
                )


class TestSyncUpstreamChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sync_upstream = _load_module(
            "sync_upstream_test",
            SYNC_UPSTREAM_PATH,
        )

    def test_stale_android_license_refs_defined(self) -> None:
        self.assertIn("v1.0.0-rc.2", self.sync_upstream.STALE_ANDROID_LICENSE_REFS)
        self.assertIn("961513cb", self.sync_upstream.STALE_ANDROID_LICENSE_REFS)

    def test_check_consistency_synthetic_valid_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _write_synthetic_repo(root)
            self.assertEqual(self.sync_upstream.check_consistency(root), [])

    def test_check_consistency_flags_overlapping_include_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _write_synthetic_repo(root)
            mpath = root / "packaging" / "save-relay" / "uncharted-2.json"
            doc = json.loads(mpath.read_text(encoding="utf-8"))
            doc["include"] = ["SAVEDATA01*/**"]
            mpath.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")

            errors = self.sync_upstream.check_consistency(root)
            self.assertTrue(
                any("overlapping include pattern 'SAVEDATA01*/**'" in err for err in errors),
                f"Expected overlapping include error, got: {errors}",
            )

    def test_check_consistency_flags_stale_android_licenses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _write_synthetic_repo(root)
            (root / "android" / "LICENSES.md").write_text(
                "| save-relay | v1.0.0-rc.2 @ 961513cb | MIT |\n",
                encoding="utf-8",
            )

            errors = self.sync_upstream.check_consistency(root)
            self.assertTrue(
                any("v1.0.0-rc.2" in err for err in errors),
                f"Expected v1.0.0-rc.2 stale ref error, got: {errors}",
            )
            self.assertTrue(
                any("961513cb" in err for err in errors),
                f"Expected 961513cb stale ref error, got: {errors}",
            )

    def test_android_licenses_flags_stale_save_relay_refs(self) -> None:
        self.assertTrue(ANDROID_LICENSES.is_file())
        lines = [
            line
            for line in ANDROID_LICENSES.read_text(encoding="utf-8").splitlines()
            if "save-relay" in line.lower()
        ]
        stale_hits = [
            line
            for line in lines
            if any(ref in line for ref in self.sync_upstream.STALE_ANDROID_LICENSE_REFS)
        ]
        self.assertEqual(
            stale_hits,
            [],
            "android/LICENSES.md still contains stale save-relay references: "
            + "; ".join(stale_hits),
        )


if __name__ == "__main__":
    unittest.main()
