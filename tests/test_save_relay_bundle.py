# Teaching guide — What it does: Verify Save Relay upstream pin, sync tool, component locks, manifests, and release/from-source bundling scripts.
# How it fits: Called by cargo test / CMake / unittest test runners; coordinates with packaging/save-relay/sync_upstream.py and packaging/{linux,macos,windows}/bundle_relay.py.
# What to read next: docs/code-map.md and packaging/save-relay/sync_upstream.py.
"""Verify Save Relay upstream pin, sync tool, component locks, manifests, and bundling scripts."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from paths import ROOT, requires_symlinks, symlinks_available
REQUIRED_LOCK_KEYS = {
    "version",
    "source_commit",
    "upstream_commit",
    "asset",
    "sha256",
    "source",
    "license",
    "license_source",
}


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SaveRelayBundleTests(unittest.TestCase):
    def test_upstream_json_and_sync_check(self):
        upstream_path = ROOT / "packaging" / "save-relay" / "upstream.json"
        self.assertTrue(upstream_path.is_file(), "missing packaging/save-relay/upstream.json")
        upstream = json.loads(upstream_path.read_text(encoding="utf-8"))
        self.assertEqual(upstream["repo"], "https://github.com/iannitram/save-relay")
        self.assertEqual(upstream["upstream_commit"], "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50")
        self.assertEqual(upstream["release_tag"], "v1.0.0-rc.3")
        self.assertEqual(upstream["release_commit"], "1bb84b888f43c531afe3181b0888098979df71cb")
        self.assertEqual(upstream["license"], "MIT")
        self.assertIn("packaging/save-relay/LICENSE", upstream["synced_files"])
        self.assertIn("android/apk/native/save_relay.h", upstream["synced_files"])

        sync_mod = load_module(ROOT / "packaging" / "save-relay" / "sync_upstream.py", "sync_upstream")
        self.assertEqual(sync_mod.check_consistency(ROOT), [])

        proc = subprocess.run(
            [sys.executable, str(ROOT / "packaging" / "save-relay" / "sync_upstream.py"), "--check"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertIn("OK:", proc.stdout)

    def test_android_component_lock_is_valid_and_not_stale_rc2(self):
        upstream = json.loads((ROOT / "packaging" / "save-relay" / "upstream.json").read_text(encoding="utf-8"))
        lock_path = ROOT / "android" / "components.lock.json"
        self.assertTrue(lock_path.is_file())
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        self.assertIn("save-relay", data)
        entry = data["save-relay"]
        self.assertNotEqual(entry["version"], "v1.0.0-rc.2")
        self.assertEqual(entry["version"], upstream["release_tag"])
        self.assertEqual(entry["upstream_commit"], upstream["upstream_commit"])
        self.assertEqual(entry["source"], upstream["repo"])
        self.assertEqual(entry["license"], "MIT")
        self.assertTrue(entry.get("build_from_source"))
        self.assertIn(
            "cargo build --release --lib --no-default-features --features ffi --target aarch64-linux-android",
            entry.get("build_command", ""),
        )

        build_apks = (ROOT / "android" / "scripts" / "build_apks.sh").read_text(encoding="utf-8")
        self.assertNotIn("/home/", build_apks)
        self.assertIn("SAVE_RELAY_SOURCE_DIR", build_apks)

    def test_component_locks_have_valid_pinned_entries(self):
        for platform, expected_asset in (
            ("linux", "save-relay-1.0.0-rc.3-x86_64-unknown-linux-musl"),
            ("windows", "save-relay-1.0.0-rc.3-x86_64-pc-windows-msvc.exe"),
            ("macos", "save-relay-1.0.0-rc.3-aarch64-apple-darwin"),
        ):
            lock_path = ROOT / "packaging" / platform / "components.lock.json"
            self.assertTrue(lock_path.is_file(), f"missing {lock_path}")
            data = json.loads(lock_path.read_text(encoding="utf-8"))
            self.assertIn("save-relay", data)
            entry = data["save-relay"]
            self.assertTrue(REQUIRED_LOCK_KEYS.issubset(entry.keys()), platform)
            self.assertEqual(entry["version"], "v1.0.0-rc.3")
            self.assertEqual(entry["asset"], expected_asset)
            self.assertEqual(len(entry["sha256"]), 64)
            int(entry["sha256"], 16)
            self.assertEqual(entry["source"], "https://github.com/iannitram/save-relay")
            self.assertEqual(entry["license"], "MIT")
            self.assertEqual(len(entry["source_commit"]), 40)
            self.assertEqual(len(entry["upstream_commit"]), 40)

    def test_manifests_follow_launcher_saves_dir_contract(self):
        for number, title in (
            (1, "Uncharted: Drake's Fortune"),
            (2, "Uncharted 2: Among Thieves"),
            (3, "Uncharted 3: Drake's Deception"),
        ):
            path = ROOT / "packaging" / "save-relay" / f"uncharted-{number}.json"
            raw = path.read_text(encoding="utf-8").rstrip("\n")
            self.assertNotIn("\n", raw)
            doc = json.loads(raw)
            self.assertEqual(doc["format"], 1)
            self.assertEqual(doc["id"], f"uncharted-{number}")
            self.assertEqual(doc["name"], title)
            self.assertEqual(doc["saves"], {})
            self.assertEqual(doc["saves_from"], "launcher")
            self.assertEqual(doc["include"], [f"SAVEDATA0{number}*/**"])
            self.assertEqual(doc["exclude"], ["**/*.tmp", "**/.save-relay-*"])

    def test_bundle_relay_stages_binary_lock_license_and_manifests(self):
        for platform, binary_name in (
            ("linux", "save-relay"),
            ("windows", "save-relay.exe"),
        ):
            mod = load_module(
                ROOT / "packaging" / platform / "bundle_relay.py",
                f"bundle_relay_{platform}",
            )
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                payload = f"synthetic-{platform}-relay".encode()
                digest = hashlib.sha256(payload).hexdigest()
                lock = {
                    "save-relay": {
                        "version": "v1.0.0-rc.3",
                        "asset": f"save-relay-{platform}",
                        "sha256": digest,
                        "source": "https://127.0.0.1:0",
                    }
                }
                fake_lock = tmp_path / "components.lock.json"
                fake_lock.write_text(json.dumps(lock), encoding="utf-8")
                cache = tmp_path / "cache"
                cache.mkdir()
                (cache / f"save-relay-{platform}").write_bytes(payload)
                stage = tmp_path / "stage"

                orig_lock = mod.LOCK
                try:
                    mod.LOCK = fake_lock
                    mod.bundle(stage, cache)
                finally:
                    mod.LOCK = orig_lock

                staged_bin = stage / binary_name
                self.assertTrue(staged_bin.is_file())
                self.assertEqual(staged_bin.read_bytes(), payload)
                if platform == "linux" and os.name == "posix":
                    self.assertTrue(os.access(staged_bin, os.X_OK))
                self.assertEqual(
                    json.loads((stage / "components.lock.json").read_text(encoding="utf-8")),
                    lock,
                )
                self.assertTrue((stage / "licenses" / "save-relay-LICENSE.txt").is_file())
                for number in range(1, 4):
                    self.assertTrue(
                        (stage / "save-relay-manifests" / f"uncharted-{number}.json").is_file()
                    )

    @requires_symlinks
    def test_macos_bundle_relay_stages_helper_beside_the_app_and_lock_in_resources(self):
        mod = load_module(ROOT / "packaging" / "macos" / "bundle_relay.py", "bundle_relay_macos")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            payload = b"synthetic-macos-relay"
            lock = {
                "save-relay": {
                    "version": "v1.0.0-rc.3",
                    "asset": "save-relay-macos",
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "source": "https://127.0.0.1:0",
                }
            }
            fake_lock = tmp_path / "components.lock.json"
            fake_lock.write_text(json.dumps(lock), encoding="utf-8")
            cache = tmp_path / "cache"
            cache.mkdir()
            (cache / "save-relay-macos").write_bytes(payload)
            macos, resources = tmp_path / "MacOS", tmp_path / "Resources"
            orig_lock = mod.LOCK
            try:
                mod.LOCK = fake_lock
                mod.bundle(macos, resources, cache)
            finally:
                mod.LOCK = orig_lock
            self.assertEqual((macos / "save-relay").read_bytes(), payload)
            self.assertTrue(os.access(macos / "save-relay", os.X_OK))
            for number in range(1, 4):
                self.assertTrue((macos / "save-relay-manifests" / f"uncharted-{number}.json").is_file())
                self.assertTrue((resources / "save-relay-manifests" / f"uncharted-{number}.json").is_file())
            # codesign treats files in Contents/MacOS as code: the folder there is only a link.
            self.assertTrue((macos / "save-relay-manifests").is_symlink())
            self.assertEqual(
                json.loads((resources / "components.lock.json").read_text(encoding="utf-8")), lock
            )
            self.assertTrue((resources / "licenses" / "save-relay-LICENSE.txt").is_file())

    def test_macos_bundle_relay_refuses_a_download_that_does_not_match_the_lock(self):
        mod = load_module(ROOT / "packaging" / "macos" / "bundle_relay.py", "bundle_relay_macos_bad")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lock = {"save-relay": {"version": "v1", "asset": "x", "sha256": "0" * 64, "source": "https://127.0.0.1:0"}}
            fake_lock = tmp_path / "components.lock.json"
            fake_lock.write_text(json.dumps(lock), encoding="utf-8")
            cache = tmp_path / "cache"
            cache.mkdir()
            (cache / "x").write_bytes(b"tampered")
            orig_lock = mod.LOCK
            mod.LOCK = fake_lock
            try:
                # The cached file fails the hash, so it would be downloaded again: no network here.
                with self.assertRaises(Exception):
                    mod.bundle(tmp_path / "MacOS", tmp_path / "Resources", cache)
            finally:
                mod.LOCK = orig_lock
            self.assertFalse((tmp_path / "MacOS" / "save-relay").exists())

    def test_bundle_relay_from_source_local_checkout_staging(self):
        for platform, binary_name in (
            ("linux", "save-relay"),
            ("windows", "save-relay.exe"),
            ("macos", "save-relay"),
        ):
            if platform == "macos" and not symlinks_available():
                continue
            mod = load_module(
                ROOT / "packaging" / platform / "bundle_relay.py",
                f"bundle_relay_{platform}_from_source",
            )
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                checkout = tmp_path / "save-relay-checkout"
                (checkout / "target" / "release").mkdir(parents=True)
                (checkout / "Cargo.toml").write_text('[package]\nname = "save-relay"\n', encoding="utf-8")
                payload = f"from-source-{platform}-relay".encode()
                (checkout / "target" / "release" / binary_name).write_bytes(payload)
                cache = tmp_path / "cache"

                with mock.patch.object(mod.subprocess, "run") as mock_run:
                    if platform == "macos":
                        macos_dir = tmp_path / "MacOS"
                        res_dir = tmp_path / "Resources"
                        with mock.patch.dict(
                            os.environ,
                            {"SAVE_RELAY_FROM_SOURCE": "1", "SAVE_RELAY_SOURCE_DIR": str(checkout)},
                        ):
                            mod.bundle(macos_dir, res_dir, cache)
                        staged_bin = macos_dir / "save-relay"
                        self.assertEqual(staged_bin.read_bytes(), payload)
                        self.assertTrue((macos_dir / "save-relay-manifests").is_symlink())
                        self.assertTrue((res_dir / "licenses" / "save-relay-LICENSE.txt").is_file())
                        self.assertTrue((res_dir / "components.lock.json").is_file())
                    else:
                        stage = tmp_path / "stage"
                        mod.bundle(stage, cache, from_source=True, source_dir=checkout)
                        staged_bin = stage / binary_name
                        self.assertEqual(staged_bin.read_bytes(), payload)
                        self.assertTrue((stage / "licenses" / "save-relay-LICENSE.txt").is_file())
                        self.assertTrue((stage / "components.lock.json").is_file())
                        for number in range(1, 4):
                            self.assertTrue(
                                (stage / "save-relay-manifests" / f"uncharted-{number}.json").is_file()
                            )

                    mock_run.assert_called_once()
                    cargo_cmd = mock_run.call_args[0][0]
                    self.assertEqual(cargo_cmd[:5], ["cargo", "build", "--release", "--bin", "save-relay"])
                    self.assertEqual(cargo_cmd[5:], ["--manifest-path", str(checkout / "Cargo.toml")])


    def test_bundle_relay_from_source_honors_cargo_target_dir(self):
        mod = load_module(ROOT / "packaging" / "linux" / "bundle_relay.py", "bundle_relay_linux_ctd")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            checkout = tmp_path / "checkout"
            checkout.mkdir()
            (checkout / "Cargo.toml").write_text('[package]\nname = "save-relay"\n', encoding="utf-8")
            custom_target = tmp_path / "shared-target"
            (custom_target / "release").mkdir(parents=True)
            payload = b"from-custom-cargo-target-dir"
            (custom_target / "release" / "save-relay").write_bytes(payload)
            stage = tmp_path / "stage"
            cache = tmp_path / "cache"
            with mock.patch.object(mod.subprocess, "run") as mock_run:
                with mock.patch.dict(os.environ, {"CARGO_TARGET_DIR": str(custom_target)}):
                    mod.bundle(stage, cache, from_source=True, source_dir=checkout)
                mock_run.assert_called_once()
            self.assertEqual((stage / "save-relay").read_bytes(), payload)

    def test_sync_from_release_validates_all_desktop_assets_before_writing(self):
        sync_mod = load_module(ROOT / "packaging" / "save-relay" / "sync_upstream.py", "sync_upstream_preval")
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            (fake_root / "packaging" / "save-relay").mkdir(parents=True)
            orig_upstream = (ROOT / "packaging" / "save-relay" / "upstream.json").read_text(encoding="utf-8")
            (fake_root / "packaging" / "save-relay" / "upstream.json").write_text(orig_upstream, encoding="utf-8")
            sums = fake_root / "SHA256SUMS"
            sums.write_text("0" * 64 + "  save-relay-1.0.0-rc.4-x86_64-unknown-linux-musl\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                sync_mod.sync_from_release(
                    "v1.0.0-rc.4",
                    release_commit="2" * 40,
                    checksums=str(sums),
                    root=fake_root,
                )
            self.assertEqual(
                (fake_root / "packaging" / "save-relay" / "upstream.json").read_text(encoding="utf-8"),
                orig_upstream,
            )


if __name__ == "__main__":
    unittest.main()
