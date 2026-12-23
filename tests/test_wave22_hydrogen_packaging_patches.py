# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit and regression tests for shared Save Relay bundling (#1011), shared Cargo version resolution (#1011), and Bloodborne.xml/probe cleanup (#1013).
# How it fits: Called by unittest test runners; coordinates with packaging/save_relay_common.py, packaging/cargo_version.py, and tests/test_vulkan_smoke.c.
# What to read next: tests/test_save_relay_bundle.py and packaging/save_relay_common.py.
"""Unit and regression tests for Wave 22 Hydrogen (#1011 Save Relay & Cargo version unification, #1013 Bloodborne cleanup)."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

from paths import ROOT


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class SaveRelayCommonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module(ROOT / "packaging" / "save_relay_common.py", "save_relay_common_test")

    def test_load_component_lock_valid_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "components.lock.json"
            lock_path.write_text(
                json.dumps({"save-relay": {"version": "v1.0.0", "asset": "a.bin", "sha256": "0" * 64, "source": "https://example.test/repo"}}),
                encoding="utf-8",
            )
            comp = self.mod.load_component_lock(lock_path)
            self.assertEqual(comp["version"], "v1.0.0")
            self.assertEqual(
                self.mod.release_asset_url(comp),
                "https://example.test/repo/releases/download/v1.0.0/a.bin",
            )

            comp["source"] = "https://example.test/repo/"
            self.assertEqual(
                self.mod.release_asset_url(comp),
                "https://example.test/repo/releases/download/v1.0.0/a.bin",
            )

            with self.assertRaises(ValueError):
                self.mod.load_component_lock(lock_path, component_name="missing")

            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(ValueError):
                self.mod.load_component_lock(bad_path)

    def test_url_redirect_path_traversal_and_sha256_validation(self):
        for bad_source in (
            "http://example.test/repo",
            "file:///etc/passwd",
            "ftp://example.test/repo",
            "https:///no-host",
            "https://example.test/repo\n",
        ):
            with self.assertRaises(ValueError, msg=f"expected rejection for {bad_source!r}"):
                self.mod.release_asset_url({"source": bad_source, "version": "v1.0.0", "asset": "a.bin"})

        for bad_asset in ("../escape.bin", "sub/a.bin", "sub\\a.bin", "", ".."):
            with self.assertRaises(ValueError, msg=f"expected rejection for asset {bad_asset!r}"):
                self.mod.release_asset_url({"source": "https://example.test/repo", "version": "v1.0.0", "asset": bad_asset})

        for bad_version in ("../v1", "v1/v2", "", "v1 0"):
            with self.assertRaises(ValueError, msg=f"expected rejection for version {bad_version!r}"):
                self.mod.release_asset_url({"source": "https://example.test/repo", "version": bad_version, "asset": "a.bin"})

        for bad_hash in ("", None, "0" * 63, "0" * 65, "A" * 64, "g" * 64):
            with self.assertRaises(ValueError, msg=f"expected rejection for sha256 {bad_hash!r}"):
                self.mod.validate_sha256_hex(bad_hash)

        handler = self.mod._HttpsOnlyRedirectHandler()
        req = urllib.request.Request("https://example.test/releases/download/v1/a.bin")
        for unsafe_target in ("http://example.test/a.bin", "file:///etc/passwd", "ftp://example.test/a.bin"):
            with self.assertRaises(urllib.error.URLError):
                handler.redirect_request(req, None, 302, "Found", {}, unsafe_target)
        safe_req = handler.redirect_request(req, None, 302, "Found", {}, "https://objects.example.test/a.bin")
        self.assertEqual(safe_req.full_url, "https://objects.example.test/a.bin")

    def test_fetch_verified_asset_cache_hit_download_mismatch_and_size_cap(self):
        payload = b"synthetic-save-relay-payload"
        digest = hashlib.sha256(payload).hexdigest()
        component = {
            "version": "v1.0.0-rc.3",
            "asset": "save-relay-test.bin",
            "sha256": digest,
            "source": "https://example.test/save-relay",
        }
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            calls = []
            logs = []

            def fake_opener(url, timeout=None):
                calls.append((url, timeout))
                return _FakeResponse(payload)

            dest = self.mod.fetch_verified_asset(
                component, cache, timeout=45, log_fn=logs.append, opener=fake_opener
            )
            self.assertEqual(dest, cache / "save-relay-test.bin")
            self.assertEqual(dest.read_bytes(), payload)
            self.assertEqual(self.mod.sha256_file(dest), digest)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1], 45)
            self.assertTrue(any("downloading https://example.test/save-relay/releases/download/v1.0.0-rc.3/save-relay-test.bin" in m for m in logs))

            dest2 = self.mod.fetch_verified_asset(component, cache, opener=fake_opener)
            self.assertEqual(dest2, dest)
            self.assertEqual(len(calls), 1)

            dest.write_bytes(b"corrupted")
            dest3 = self.mod.fetch_verified_asset(component, cache, opener=fake_opener)
            self.assertEqual(dest3.read_bytes(), payload)
            self.assertEqual(len(calls), 2)

            bad_cache = Path(tmp) / "bad_cache"

            def bad_opener(url, timeout=None):
                return _FakeResponse(b"wrong-bytes")

            with self.assertRaises(SystemExit) as ctx:
                self.mod.fetch_verified_asset(
                    component, bad_cache, error_cls=SystemExit, opener=bad_opener
                )
            self.assertIn("SHA256 mismatch", str(ctx.exception))
            self.assertFalse((bad_cache / "save-relay-test.bin").exists())
            self.assertEqual(list(bad_cache.iterdir()), [])

            cap_cache = Path(tmp) / "cap_cache"
            with self.assertRaises(ValueError) as cap_ctx:
                self.mod.fetch_verified_asset(
                    component, cap_cache, opener=fake_opener, max_bytes=8
                )
            self.assertIn("maximum allowed size", str(cap_ctx.exception))
            self.assertEqual(list(cap_cache.iterdir()), [])

            bad_hash_comp = dict(component, sha256="not-a-valid-sha256")
            with self.assertRaises(SystemExit):
                self.mod.fetch_verified_asset(
                    bad_hash_comp, cap_cache, error_cls=SystemExit, opener=fake_opener
                )

    def test_stage_file_atomic_and_support_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src.bin"
            src.write_bytes(b"binary-v1")
            dest = tmp_path / "stage" / "save-relay"

            self.mod.stage_file_atomic(src, dest, executable=True)
            self.assertEqual(dest.read_bytes(), b"binary-v1")
            if os.name == "posix":
                self.assertTrue(os.access(dest, os.X_OK))
                self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o755)

            src.write_bytes(b"binary-v2")
            self.mod.stage_file_atomic(src, dest, executable=False)
            self.assertEqual(dest.read_bytes(), b"binary-v2")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o644)
            self.assertEqual([p.name for p in dest.parent.iterdir()], ["save-relay"])

            fake_lock = tmp_path / "components.lock.json"
            fake_lock.write_text('{"save-relay": {}}', encoding="utf-8")
            assets = ROOT / "packaging" / "save-relay"
            support_stage = tmp_path / "support"
            manifests_dir = self.mod.stage_support_files(support_stage, fake_lock, assets)
            self.assertEqual(manifests_dir, support_stage / "save-relay-manifests")
            self.assertTrue((support_stage / "components.lock.json").is_file())
            self.assertTrue((support_stage / "licenses" / "save-relay-LICENSE.txt").is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE((support_stage / "components.lock.json").stat().st_mode), 0o644)
                self.assertEqual(
                    stat.S_IMODE((support_stage / "licenses" / "save-relay-LICENSE.txt").stat().st_mode),
                    0o644,
                )
            for n in (1, 2, 3):
                self.assertTrue((manifests_dir / f"uncharted-{n}.json").is_file())

    def test_android_fetch_and_source_meta(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            payload = b"synthetic-libsave-relay-a"
            digest = hashlib.sha256(payload).hexdigest()
            lock_path = tmp_path / "android-components.lock.json"
            dest = tmp_path / "out" / "libsave_relay.a"

            lock_path.write_text(
                json.dumps({"save-relay": {"version": "v1.0.0-rc.3", "source": "https://example.test/sr", "upstream_commit": "a" * 40, "build_from_source": True}}),
                encoding="utf-8",
            )
            self.assertEqual(self.mod.fetch_android_lib(lock_path, dest), 2)
            self.assertFalse(dest.exists())

            lock_path.write_text(
                json.dumps({"save-relay": {"version": "v1.0.0-rc.3", "source": "https://example.test/sr", "asset": "libsave_relay.a", "sha256": digest}}),
                encoding="utf-8",
            )
            rc = self.mod.fetch_android_lib(
                lock_path, dest, opener=lambda url, timeout=None: _FakeResponse(payload)
            )
            self.assertEqual(rc, 0)
            self.assertEqual(dest.read_bytes(), payload)

            dest.unlink()

            def fail_net(url, timeout=None):
                raise urllib.error.URLError("offline")

            self.assertEqual(self.mod.fetch_android_lib(lock_path, dest, opener=fail_net), 2)
            self.assertFalse(dest.exists())

            with self.assertRaises(ValueError):
                self.mod.fetch_android_lib(
                    lock_path, dest, opener=lambda url, timeout=None: _FakeResponse(b"tampered")
                )
            self.assertFalse(dest.exists())

            with self.assertRaises(ValueError):
                self.mod.fetch_android_lib(
                    lock_path, dest, opener=lambda url, timeout=None: _FakeResponse(payload), max_bytes=4
                )
            self.assertFalse(dest.exists())

            proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(ROOT / "packaging" / "save_relay_common.py"),
                    "source-meta",
                    str(ROOT / "android" / "components.lock.json"),
                    str(ROOT / "packaging" / "save-relay" / "upstream.json"),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            lines = proc.stdout.strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0], "https://github.com/iannitram/save-relay")
            self.assertEqual(len(lines[1]), 40)


class CargoVersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module(ROOT / "packaging" / "cargo_version.py", "cargo_version_test")

    def test_resolves_real_workspace_cargo_toml(self):
        version = self.mod.resolve_workspace_version(ROOT / "Cargo.toml")
        self.assertRegex(version, r"^\d+\.\d+\.\d+")

        proc = subprocess.run(
            [sys.executable, "-I", str(ROOT / "packaging" / "cargo_version.py"), str(ROOT / "Cargo.toml")],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(proc.stdout.strip(), version)

    def test_ignores_dependency_versions_and_supports_fallback(self):
        toml_text = (
            "\ufeff[workspace]\r\n"
            'members = ["crates/a"]\r\n'
            "\r\n"
            "[workspace.dependencies]\r\n"
            'serde = { version = "9.9.9" }\r\n'
            "\r\n"
            "[ workspace . package ] # workspace metadata\r\n"
            "version = '1.2.3-rc.1' # inline comment\r\n"
            'edition = "2021"\r\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "Cargo.toml"
            manifest.write_text(toml_text, encoding="utf-8")
            self.assertEqual(self.mod.resolve_workspace_version(manifest), "1.2.3-rc.1")
            self.assertEqual(self.mod._parse_version_fallback(toml_text), "1.2.3-rc.1")

            pkg_only = '[package]\nname = "demo"\nversion = "0.4.5"\n'
            manifest.write_text(pkg_only, encoding="utf-8")
            self.assertEqual(self.mod.resolve_workspace_version(manifest), "0.4.5")
            self.assertEqual(self.mod._parse_version_fallback(pkg_only), "0.4.5")

            no_version = '[workspace]\nmembers = []\n'
            manifest.write_text(no_version, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.mod.resolve_workspace_version(manifest)
            self.assertIsNone(self.mod._parse_version_fallback(no_version))

            proc = subprocess.run(
                [sys.executable, "-I", str(ROOT / "packaging" / "cargo_version.py"), str(manifest)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("error:", proc.stderr)

    def test_shell_scripts_use_shared_helpers(self):
        build_ios = (ROOT / "apple" / "build_ios.sh").read_text(encoding="utf-8")
        macos_bundle = (ROOT / "packaging" / "macos" / "bundle.sh").read_text(encoding="utf-8")
        build_apks = (ROOT / "android" / "scripts" / "build_apks.sh").read_text(encoding="utf-8")

        self.assertIn("packaging/cargo_version.py", build_ios)
        self.assertNotIn("sed -n 's/^version", build_ios)
        self.assertIn("packaging/cargo_version.py", macos_bundle)
        self.assertNotIn("sed -n 's/^version", macos_bundle)
        self.assertIn("packaging/save_relay_common.py", build_apks)


class Issue1013BloodborneCleanupTests(unittest.TestCase):
    def test_dead_bloodborne_xml_is_removed(self):
        self.assertFalse(
            (ROOT / "patches" / "Bloodborne.xml").exists(),
            "dead patches/Bloodborne.xml must remain deleted (#1013)",
        )

    def test_vulkan_smoke_has_no_stale_bloodborne_probe_name_or_magic(self):
        smoke_c = (ROOT / "tests" / "test_vulkan_smoke.c").read_text(encoding="utf-8")
        self.assertNotIn("Bloodborne native probe", smoke_c)
        self.assertNotIn("bloodborne", smoke_c.lower())
        self.assertNotIn("0xb100db0e", smoke_c.lower())
        self.assertIn("Uncharted Universal", smoke_c)

    def test_active_docs_and_rust_comments_have_no_stale_bloodborne_xml_refs(self):
        for rel in ("docs/ARCHITECTURE.md", "docs/MODS.md", "docs/ru/MODS.md", "crates/core/src/patches.rs"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("patches/Bloodborne.xml", text, f"stale patches/Bloodborne.xml reference in {rel}")


if __name__ == "__main__":
    unittest.main()
