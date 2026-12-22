"""Tests for android/scripts/export_apks.sh local-only guard and atomic export (#854 Finding 1)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "android" / "scripts" / "export_apks.sh"


@unittest.skipUnless(shutil.which("bash"), "bash is required for export_apks.sh tests")
class ExportApksTests(unittest.TestCase):
    def _clean_env(self, dest: Path) -> dict[str, str]:
        env = dict(os.environ)
        env.pop("CI", None)
        env.pop("GITHUB_ACTIONS", None)
        env["UU_ANDROID_EXPORT"] = str(dest)
        return env

    def test_bash_syntax(self) -> None:
        proc = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_refuses_when_ci_or_github_actions_set(self) -> None:
        for var in ("CI", "GITHUB_ACTIONS"):
            with self.subTest(env_var=var):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    src = root / "apks"
                    src.mkdir()
                    (src / "uncharted-u1-1.0.0.apk").write_bytes(b"SYNTHETIC_APK")
                    dest = root / "export"
                    env = self._clean_env(dest)
                    env[var] = "true"
                    proc = subprocess.run(
                        ["bash", str(SCRIPT), str(src)],
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertIn("must not run in CI", proc.stderr)
                    self.assertFalse(dest.exists())

    def test_rejects_missing_and_invalid_apk_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty_src = root / "empty"
            empty_src.mkdir()
            dest = root / "export"
            proc = subprocess.run(
                ["bash", str(SCRIPT), str(empty_src)],
                env=self._clean_env(dest),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("no uncharted-u1/u2/u3-", proc.stderr)
            self.assertFalse(dest.exists())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_src = root / "bad"
            bad_src.mkdir()
            (bad_src / "uncharted-u1-1.0.0.apk").write_bytes(b"OK")
            (bad_src / "uncharted-u4-1.0.0.apk").write_bytes(b"BAD")
            dest = root / "export"
            proc = subprocess.run(
                ["bash", str(SCRIPT), str(bad_src)],
                env=self._clean_env(dest),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("unexpected APK filename", proc.stderr)
            self.assertFalse(dest.exists())

    def test_atomic_export_of_valid_u1_u2_u3_apks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "apks"
            src.mkdir()
            expected = {
                "uncharted-u1-0.4.0.apk": b"SYNTHETIC_U1",
                "uncharted-u2-0.4.0.apk": b"SYNTHETIC_U2",
                "uncharted-u3-0.4.0.apk": b"SYNTHETIC_U3",
            }
            for name, payload in expected.items():
                (src / name).write_bytes(payload)
            dest = root / "export"
            proc = subprocess.run(
                ["bash", str(SCRIPT), str(src)],
                env=self._clean_env(dest),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
            self.assertTrue(dest.is_dir())
            exported = {p.name: p.read_bytes() for p in dest.iterdir()}
            self.assertEqual(exported, expected)
            partials = [p for p in dest.iterdir() if p.name.endswith(".partial")]
            self.assertEqual(partials, [])


if __name__ == "__main__":
    unittest.main()
