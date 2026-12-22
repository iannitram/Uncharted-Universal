"""Tests for android/scripts/stage_dropbox_game.sh prepared-artifact gating (#854 Finding 2)."""
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "android" / "scripts" / "stage_dropbox_game.sh"
REQUIRED_PREPARED = ("install.json", "boot-linked.bin", "content.bin", "patches.bin")


def _make_dump(root: Path, game: str = "u1") -> Path:
    exec_name = {
        "u1": "eboot.bin",
        "u2": "big2-ps4_Shipping.elf",
        "u3": "big3-ps4_Shipping.elf",
    }[game]
    dump = root / "dump"
    dump.mkdir(parents=True, exist_ok=True)
    (dump / exec_name).write_bytes(b"SYNTHETIC_EXEC")
    data_dir = dump / f"{game}data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / "placeholder.txt").write_text("synthetic\n", encoding="utf-8")
    return dump


def _make_prepared(root: Path, omit: str | None = None) -> Path:
    prep = root / "prepared"
    prep.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_PREPARED:
        if name == omit:
            continue
        payload = b"{}\n" if name.endswith(".json") else f"SYNTHETIC_{name}\n".encode("utf-8")
        (prep / name).write_bytes(payload)
    return prep


@unittest.skipUnless(shutil.which("bash"), "bash is required for stage_dropbox_game.sh tests")
class StageDropboxGameTests(unittest.TestCase):
    def _run_script(self, args: list[str], stage_tmp: Path) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, STAGE_TMP=str(stage_tmp))
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_bash_syntax(self) -> None:
        proc = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_unprepared_raw_dump_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dump = _make_dump(root, "u1")
            local_dest = root / "out"
            proc = self._run_script(
                ["--game", "u1", "--dump", str(dump), "--local-dest", str(local_dest)],
                root / "stage_tmp",
            )
            self.assertNotEqual(proc.returncode, 0, msg="expected raw dump staging to fail closed")
            combined = proc.stdout + proc.stderr
            self.assertIn("--prepared-dir", combined)
            self.assertIn("prepared artifacts", combined.lower())
            self.assertFalse(local_dest.exists())

    def test_missing_any_required_prepared_artifact_fails_closed(self) -> None:
        for omitted in REQUIRED_PREPARED:
            with self.subTest(omitted=omitted):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    dump = _make_dump(root, "u1")
                    prep = _make_prepared(root, omit=omitted)
                    local_dest = root / "out"
                    proc = self._run_script(
                        [
                            "--game",
                            "u1",
                            "--dump",
                            str(dump),
                            "--prepared-dir",
                            str(prep),
                            "--local-dest",
                            str(local_dest),
                        ],
                        root / "stage_tmp",
                    )
                    self.assertNotEqual(proc.returncode, 0, msg=f"expected missing {omitted} to fail closed")
                    self.assertIn(omitted, proc.stderr)
                    self.assertFalse(local_dest.exists())

    def test_valid_prepared_dir_packs_game_tar_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dump = _make_dump(root, "u1")
            prep = _make_prepared(root)
            local_dest = root / "out"
            proc = self._run_script(
                [
                    "--game",
                    "u1",
                    "--dump",
                    str(dump),
                    "--prepared-dir",
                    str(prep),
                    "--local-dest",
                    str(local_dest),
                ],
                root / "stage_tmp",
            )
            self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

            game_out = local_dest / "uncharted-universal-game" / "u1"
            tar_path = game_out / "game.tar"
            manifest_path = game_out / "manifest.json"
            self.assertTrue(tar_path.is_file())
            self.assertTrue(manifest_path.is_file())

            with tarfile.open(tar_path, "r") as tf:
                names = {name.lstrip("./") for name in tf.getnames()}
            for artifact in REQUIRED_PREPARED:
                self.assertIn(artifact, names)
            self.assertIn("eboot.bin", names)

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["version"], 1)
            self.assertTrue(manifest["prepared"])
            self.assertEqual(manifest["prepared_artifacts"], list(REQUIRED_PREPARED))
            self.assertEqual(len(manifest["files"]), 1)
            self.assertEqual(manifest["files"][0]["path"], "game.tar")
            self.assertEqual(manifest["files"][0]["size"], tar_path.stat().st_size)
            self.assertEqual(len(manifest["files"][0]["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
