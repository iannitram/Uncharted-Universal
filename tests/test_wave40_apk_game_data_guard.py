"""Cross-platform unit tests for tools/check_apk_no_game_data.py (Refs #854)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "tools" / "check_apk_no_game_data.py"

ELF_BYTES = b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 16
SELF_BYTES = b"\x4f\x15\x3d\x1d" + b"\x00" * 16


def _write_apk(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, mode="w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def _run_guard(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class ApkGameDataGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clean_thin_apk_passes_with_allowed_native_lib(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "uncharted-u1-dev.apk",
            {
                "AndroidManifest.xml": b"\x03\x00\x08\x00",
                "classes.dex": b"dex\n035\x00",
                "lib/arm64-v8a/libuncharted_runtime.so": ELF_BYTES,
                "assets/config.json": b'{"game": "u1"}',
            },
        )
        proc = _run_guard(str(apk))
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertIn("[ok]", proc.stdout)

    def test_strict_no_elf_rejects_native_lib(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "strict.apk",
            {
                "lib/arm64-v8a/libuncharted_runtime.so": ELF_BYTES,
            },
        )
        proc = _run_guard("--strict-no-elf", "--json", str(apk))
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["strict_no_elf"])
        self.assertTrue(any(v["rule"] == "forbidden_magic_elf" for v in payload["violations"]))

    def test_non_lib_elf_is_rejected(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "bad_elf.apk",
            {
                "assets/payload.bin": ELF_BYTES,
                "lib/missing_abi.so": ELF_BYTES,
            },
        )
        proc = _run_guard("--json", str(apk))
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        elf_entries = {v["entry"] for v in payload["violations"] if v["rule"] == "forbidden_magic_elf"}
        self.assertEqual(elf_entries, {"assets/payload.bin", "lib/missing_abi.so"})

    def test_ps4_self_magic_is_rejected_even_in_lib_dir(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "bad_self.apk",
            {
                "lib/arm64-v8a/libguest.so": SELF_BYTES,
            },
        )
        proc = _run_guard("--json", str(apk))
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertTrue(any(v["rule"] == "forbidden_magic_self" for v in payload["violations"]))

    def test_forbidden_game_data_paths_and_extensions_rejected(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "game_data.apk",
            {
                "assets/eboot.bin": b"not-elf",
                "assets/EBOOT.BIN": b"upper-case",
                "assets/sce_sys/param.sfo": b"\x00PSF",
                "sce_module/libc.prx": b"module",
                "assets/data.psarc": b"PSAR",
                "assets/update.PKG": b"pkg",
                "assets/core.self": b"self",
            },
        )
        proc = _run_guard("--json", str(apk))
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        entries = {v["entry"] for v in payload["violations"]}
        self.assertTrue(
            {
                "assets/eboot.bin",
                "assets/EBOOT.BIN",
                "assets/sce_sys/param.sfo",
                "sce_module/libc.prx",
                "assets/data.psarc",
                "assets/update.PKG",
                "assets/core.self",
            }.issubset(entries)
        )

    def test_zip_slip_entries_rejected(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "zipslip.apk",
            {
                "../evil.bin": b"boom",
                "assets/../../escape.txt": b"boom",
                "/etc/passwd": b"root:x:0:0",
            },
        )
        proc = _run_guard("--json", str(apk))
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        slip_entries = {v["entry"] for v in payload["violations"] if v["rule"] == "zip_slip"}
        self.assertEqual(slip_entries, {"../evil.bin", "assets/../../escape.txt", "/etc/passwd"})

    def test_json_output_on_clean_archive(self) -> None:
        apk = _write_apk(
            self.tmp_dir / "clean.apk",
            {"assets/readme.txt": b"thin apk"},
        )
        proc = _run_guard("--json", str(apk))
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["violations"], [])
        self.assertEqual(payload["errors"], [])
        self.assertEqual(payload["scanned"], [str(apk)])

    def test_missing_or_corrupt_archive_returns_exit_2(self) -> None:
        missing = self.tmp_dir / "does_not_exist.apk"
        proc_missing = _run_guard(str(missing))
        self.assertEqual(proc_missing.returncode, 2, msg=proc_missing.stderr + proc_missing.stdout)

        corrupt = self.tmp_dir / "corrupt.apk"
        corrupt.write_bytes(b"definitely not a zip archive")
        proc_corrupt = _run_guard("--json", str(corrupt))
        self.assertEqual(proc_corrupt.returncode, 2, msg=proc_corrupt.stderr + proc_corrupt.stdout)
        payload = json.loads(proc_corrupt.stdout)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["errors"])


if __name__ == "__main__":
    unittest.main()
