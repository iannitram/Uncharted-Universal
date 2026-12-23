# Teaching guide — What it does: In-process unittest suite for check_android_signing_hub_manifest_and_msys2.py verifying parse_msys2_package_tokens, live staging report mode, defective synthetic trees, missing targets, and clean strict mode.
# How it fits: Loads the checker via importlib.util with zero subprocesses and pure Python 3 stdlib under Wave Train 21 (Wave 51), GPL-2.0-only.
# What to read next: tools/check_android_signing_hub_manifest_and_msys2.py and packaging/windows/msys2-deps.txt.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

STAGING_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = STAGING_ROOT / "tools" / "check_android_signing_hub_manifest_and_msys2.py"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location("check_android_signing_hub_manifest_and_msys2", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_finding_codes(report: dict[str, Any]) -> set[str]:
    return {f["code"] for c in report["checks"] for f in c["findings"]}


class TestWave51AndroidSigningHubManifestAndMsys2(unittest.TestCase):
    def setUp(self) -> None:
        self.checker = _load_checker()

    def test_parse_msys2_package_tokens_brace_and_comments(self) -> None:
        sample = """
        # comment with mingw-w64-clang-x86_64-ignored
        pacman -S mingw-w64-clang-x86_64-{toolchain,cmake,ninja} mingw-w64-clang-x86_64-rust
        mingw-w64-clang-x86_64-cmake
        """
        parsed = self.checker.parse_msys2_package_tokens(sample)
        self.assertEqual(
            parsed,
            [
                "mingw-w64-clang-x86_64-cmake",
                "mingw-w64-clang-x86_64-ninja",
                "mingw-w64-clang-x86_64-rust",
                "mingw-w64-clang-x86_64-toolchain",
            ],
        )

    def test_live_staging_root_report_mode(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.checker.main(["--root", str(STAGING_ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["wave"], 51)
        self.assertEqual(payload["issues"], [854, 855, 851, 930])
        self.assertGreater(payload["finding_count"], 0)

    def test_missing_targets_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = self.checker.run_checks(Path(tmp))
            self.assertEqual(
                _all_finding_codes(report),
                {
                    "missing_android_packaging_targets_854",
                    "missing_android_cpp_test_targets_855",
                    "missing_android_manifest_targets_851",
                    "missing_msys2_manifest_or_readme_930",
                },
            )

    def test_defective_tree_triggers_every_finding_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "android/scripts/build_apks.sh",
                "OUT=uncharted-$game-thin.apk\nkeytool -alias androiddebugkey\n",
            )
            _write(root, "crates/core/src/hub.rs", "pub struct Hub {}\n")
            _write(root, "crates/cli/src/commands/hub.rs", "pub fn serve() {}\n")

            _write(root, "build.sh", "#!/usr/bin/env bash\ncargo test\n")
            _write(root, "tests/test_android_vulkan_loader.cpp", "int main() { return 0; }\n")
            _write(root, "android/test_save_relay_bridge.cpp", "int main() { return 0; }\n")

            _write(root, "android/apk/AndroidManifest.xml", "<manifest/>\n")
            _write(root, "android/apk/src/driver.rs", 'let pkg = "org.uncharted.universal";\n')

            _write(
                root,
                "packaging/windows/msys2-deps.txt",
                "mingw-w64-clang-x86_64-cmake\nmingw-w64-clang-x86_64-ninja\n",
            )
            _write(
                root,
                "packaging/windows/README.md",
                "Install mingw-w64-clang-x86_64-cmake only.\n",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            report = json.loads(buf.getvalue())
            self.assertEqual(
                _all_finding_codes(report),
                {
                    "ephemeral_keystore_or_unversioned_apk_854",
                    "hub_android_manifest_unwired_in_hub_serve_854",
                    "build_sh_test_omits_android_cpp_suites_855",
                    "orphaned_single_apk_manifest_present_851",
                    "driver_rs_uses_pre_split_package_path_851",
                    "divergent_msys2_package_lists_930",
                },
            )

    def test_clean_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "android/scripts/build_apks.sh",
                'APK_VERSION="${APK_VERSION:-1.0.0}"\n'
                'OUT="uncharted-${game}-${APK_VERSION}-thin.apk"\n'
                'if [ -n "${RELEASE_KEYSTORE:-}" ]; then echo signed; fi\n',
            )
            _write(root, "crates/core/src/hub.rs", "pub struct AndroidHubManifest {}\n")
            _write(root, "crates/cli/src/commands/hub.rs", "use core::hub_android;\n")

            _write(root, "build.sh", "#!/usr/bin/env bash\nbash tests/run_host_cpp_tests.sh\n")
            _write(root, "tests/test_android_vulkan_loader.cpp", "int main() { return 0; }\n")
            _write(root, "android/test_save_relay_bridge.cpp", "int main() { return 0; }\n")

            _write(
                root,
                "android/apk/src/driver.rs",
                'let pkg = "org.uncharted.universal.u1";\n',
            )

            _write(
                root,
                "packaging/windows/msys2-deps.txt",
                "# CLANG64 deps\nmingw-w64-clang-x86_64-cmake\nmingw-w64-clang-x86_64-ninja\n",
            )
            _write(
                root,
                "packaging/windows/README.md",
                "Run `install_msys2_deps.sh` which reads `msys2-deps.txt`.\n",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
