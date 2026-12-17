# Teaching guide — What it does: tools/check_no_game_data.sh: clean trees pass; generic game-data patterns fail.
# How it fits: Called by cargo test / CMake / unittest test runners; coordinates with os, pathlib.
# What to read next: docs/code-map.md and build.sh.
"""tools/check_no_game_data.sh: clean trees pass; generic game-data patterns fail. Synthetic files only."""
from pathlib import Path
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_no_game_data.sh"


def check(*targets, **env):
    return subprocess.run(
        ["bash", str(SCRIPT), *map(str, targets)],
        capture_output=True, text=True, env={**os.environ, **env},
    )


@unittest.skipUnless(shutil.which("bash") and shutil.which("od"), "needs bash")
class CheckNoGameDataTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def assertExit(self, result, code, note=""):
        """Compare the exit status; on a mismatch, show the script's own output."""
        self.assertEqual(result.returncode, code, f"{note} stdout={result.stdout!r} stderr={result.stderr!r}")

    def tree(self, files):
        folder = self.root / "tree"
        folder.mkdir()
        for name, data in files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return folder

    def make_tar_gz(self, filename, members):
        archive = self.root / filename
        with tarfile.open(archive, "w:gz") as tf:
            for member_name, payload in members.items():
                info = tarfile.TarInfo(name=member_name)
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
        return archive

    def test_a_plain_bundle_passes(self):
        folder = self.tree({"Contents/MacOS/app": b"\xcf\xfa\xed\xfe", "Contents/Info.plist": b"<plist/>"})
        self.assertExit(check(folder), 0)

    def test_executable_container_magic_fails(self):
        for magic in (bytes.fromhex("4f153d1d"), bytes.fromhex("7f434e54")):
            folder = self.tree({"data.bin": magic + b"\0" * 8})
            self.assertExit(check(folder), 1, magic)
            shutil.rmtree(folder)

    def test_names_that_only_dumps_carry_fail(self):
        for name in ("eboot.bin", "x/module.PRX", "a.sprx", "b.self", "c.elf", "sce_sys/param.sfo", "CUSA12345/x.txt"):
            folder = self.tree({name: b"text"})
            self.assertExit(check(folder), 1, name)
            shutil.rmtree(folder)

    def test_size_limits_fail(self):
        folder = self.tree({"big.dat": b"\0" * 2048})
        self.assertExit(check(folder, MAX_FILE_BYTES="1024"), 1)
        self.assertExit(check(folder, MAX_TOTAL_BYTES="1024"), 1)
        self.assertExit(check(folder), 0)

    def test_zip_and_ipa_are_unpacked_and_scanned(self):
        import zipfile
        for suffix, member, ok in (("zip", "Payload/a.app/exe", True), ("ipa", "Payload/a.app/eboot.bin", False)):
            archive = self.root / f"pkg.{suffix}"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr(member, b"x")
            self.assertExit(check(archive), 0 if ok else 1, suffix)

    def test_tar_gz_and_tgz_are_unpacked_and_scanned(self):
        clean_tar_gz = self.make_tar_gz(
            "uncharted-linux.tar.gz",
            {"uncharted-linux/uncharted-app": b"\x7fELF\x02\x01\x01\x00", "uncharted-linux/README.txt": b"ok"},
        )
        clean_tgz = self.make_tar_gz("uncharted-linux.tgz", {"uncharted-linux/bin/bb-probe": b"binary"})
        self.assertExit(check(clean_tar_gz, clean_tgz), 0, "clean .tar.gz and .tgz")

        bad_name = self.make_tar_gz("bad-name.tar.gz", {"uncharted-linux/eboot.bin": b"text"})
        res_name = check(bad_name)
        self.assertExit(res_name, 1, "eboot.bin inside .tar.gz")
        self.assertIn("has a game-package file name", res_name.stderr)

        bad_folder = self.make_tar_gz("bad-folder.tgz", {"uncharted-linux/CUSA12345/data.txt": b"text"})
        res_folder = check(bad_folder)
        self.assertExit(res_folder, 1, "CUSA folder inside .tgz")
        self.assertIn("is a game folder name", res_folder.stderr)

        bad_magic = self.make_tar_gz(
            "bad-magic.tar.gz",
            {"uncharted-linux/innocent.bin": bytes.fromhex("4f153d1d") + b"\0" * 8},
        )
        res_magic = check(bad_magic)
        self.assertExit(res_magic, 1, "SELF magic inside .tar.gz")
        self.assertIn("starts with the PS4 SELF magic", res_magic.stderr)

        bad_size = self.make_tar_gz("bad-size.tar.gz", {"uncharted-linux/big.dat": b"\0" * 2048})
        res_size = check(bad_size, MAX_FILE_BYTES="1024")
        self.assertExit(res_size, 1, "MAX_FILE_BYTES inside .tar.gz")
        self.assertIn("limit 1024", res_size.stderr)

    def test_appdir_is_scanned(self):
        clean_appdir = self.root / "Uncharted.AppDir"
        (clean_appdir / "bin").mkdir(parents=True)
        (clean_appdir / "AppRun").write_bytes(b"#!/bin/sh\n")
        (clean_appdir / "uncharted-linux.desktop").write_bytes(b"[Desktop Entry]\n")
        (clean_appdir / "bin" / "bb-probe").write_bytes(b"\x7fELF\x02\x01\x01\x00")
        self.assertExit(check(clean_appdir), 0, "clean .AppDir")

        bad_name = self.root / "BadName.AppDir"
        bad_name.mkdir()
        (bad_name / "eboot.bin").write_bytes(b"text")
        res_name = check(bad_name)
        self.assertExit(res_name, 1, "eboot.bin inside .AppDir")
        self.assertIn("has a game-package file name", res_name.stderr)

        bad_magic = self.root / "BadMagic.AppDir"
        bad_magic.mkdir()
        (bad_magic / "payload.bin").write_bytes(bytes.fromhex("4f153d1d") + b"\0" * 8)
        res_magic = check(bad_magic)
        self.assertExit(res_magic, 1, "SELF magic inside .AppDir")
        self.assertIn("starts with the PS4 SELF magic", res_magic.stderr)

    def test_missing_target_and_no_argument_fail(self):
        self.assertNotEqual(check(self.root / "absent").returncode, 0)
        self.assertExit(check(), 2)


if __name__ == "__main__":
    unittest.main()
