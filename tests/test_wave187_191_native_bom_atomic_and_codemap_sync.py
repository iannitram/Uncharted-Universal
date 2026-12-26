# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Train 73 (Waves 187-191) BOM-tolerant JSON parsing and atomic-write conversions.
# How it fits: Pure Python 3 stdlib unittest suite exercising tools/check_wave187_191_native_bom_atomic_and_codemap_sync.py on synthetic fixtures and the live repo.
# What to read next: tools/check_wave187_191_native_bom_atomic_and_codemap_sync.py and docs/wave187-191-native-bom-atomic-and-codemap-sync.md.
"""Unit tests for Train 73 (Waves 187-191) BOM-tolerant JSON and atomic-write auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave187_191_native_bom_atomic_and_codemap_sync.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave187_191", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _seed(root: Path) -> None:
    _write(
        root,
        CHECKER.TUNE_REL,
        "fn parse(json: &str) {\n"
        "    let _v: Value = serde_json::from_str(crate::language::strip_utf8_bom(json)).unwrap();\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.SETUP_REL,
        "fn parse(text: &str) {\n"
        "    let _v: Value = serde_json::from_str(crate::language::strip_utf8_bom(text)).unwrap();\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.MODS_REL,
        "fn parse(text: &str) {\n"
        "    let text = crate::language::strip_utf8_bom(text);\n"
        "    let _v: Value = serde_json::from_str(text).unwrap();\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.SHADER_PRELOAD_REL,
        "fn parse(text: &str) {\n"
        "    let _v: serde_json::Value = serde_json::from_str(crate::language::strip_utf8_bom(text)).unwrap();\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.CLI_COMMANDS_REL,
        "fn read(text: String) {\n"
        "    let _v = serde_json::from_str(uncharted_core::language::strip_utf8_bom(&text)).ok();\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.APP_LOAD_REL,
        "pub fn remember_started(config: &Path, game: Game) -> std::io::Result<()> {\n"
        "    uncharted_core::language::write_atomic_bytes(&config.join(LAST_GAME), game.key().as_bytes())\n"
        "        .map_err(std::io::Error::other)\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.CHEATS_REL,
        "fn save(cheats_bin: &Path, writes: &[u8]) -> Result<()> {\n"
        "    crate::language::write_atomic_bytes(cheats_bin, &to_cheats_bin(writes))?;\n"
        "    Ok(())\n"
        "}\n",
    )
    _write(
        root,
        CHECKER.PREPARE_REL,
        "fn save(install_dir: &Path, manifest: &Manifest) -> Result<()> {\n"
        "    crate::language::write_atomic_bytes(\n"
        "        &install_dir.join(MANIFEST_FILE),\n"
        "        manifest.to_json().as_bytes(),\n"
        "    )?;\n"
        "    Ok(())\n"
        "}\n",
    )


class TestWave187To191BomAndAtomic(unittest.TestCase):
    def test_01_synthetic_valid_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            report = CHECKER.audit_repo(root)
            self.assertTrue(report["ok"], msg=json.dumps(report["failures"], indent=2))
            self.assertEqual(len(report["checks"]), 8)

    def test_02_synthetic_cli_strict_json_exit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["failure_count"], 0)

    def test_03_synthetic_cli_human_output_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.APP_LOAD_REL, "fn r() { fs::write(config.join(LAST_GAME), g); }\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("[wave187-191] FAIL", buf.getvalue())

    def test_04_tune_bare_from_str_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.TUNE_REL).read_text(encoding="utf-8") + "let _x = serde_json::from_str(json);\n"
            _write(root, CHECKER.TUNE_REL, txt)
            self.assertIn("tune_uses_strip_utf8_bom", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_05_setup_manual_strip_prefix_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.SETUP_REL, "let _ = text.strip_prefix('\\u{feff}').unwrap_or(&text);\n")
            self.assertIn("setup_uses_strip_utf8_bom", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_06_mods_missing_strip_utf8_bom_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.MODS_REL, "let _v: Value = serde_json::from_str(text).unwrap();\n")
            self.assertIn("mods_uses_strip_utf8_bom", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_07_shader_preload_bare_from_str_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.SHADER_PRELOAD_REL, "let _v: Value = serde_json::from_str(text).unwrap();\n")
            self.assertIn(
                "shader_preload_uses_strip_utf8_bom",
                [f["check"] for f in CHECKER.audit_repo(root)["failures"]],
            )

    def test_08_cli_commands_bare_from_str_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.CLI_COMMANDS_REL, "let _v = serde_json::from_str(&text).ok();\n")
            self.assertIn(
                "cli_commands_uses_strip_utf8_bom",
                [f["check"] for f in CHECKER.audit_repo(root)["failures"]],
            )

    def test_09_app_load_non_atomic_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.APP_LOAD_REL, "fs::write(config.join(LAST_GAME), game.key())\n")
            self.assertIn(
                "app_load_writes_last_game_atomically",
                [f["check"] for f in CHECKER.audit_repo(root)["failures"]],
            )

    def test_10_cheats_non_atomic_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.CHEATS_REL, "std::fs::write(cheats_bin, to_cheats_bin(&w))?;\n")
            self.assertIn(
                "cheats_writes_bin_atomically",
                [f["check"] for f in CHECKER.audit_repo(root)["failures"]],
            )

    def test_11_prepare_non_atomic_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.PREPARE_REL, "fs::write(install_dir.join(MANIFEST_FILE), manifest.to_json())?;\n")
            self.assertIn(
                "prepare_writes_manifest_atomically",
                [f["check"] for f in CHECKER.audit_repo(root)["failures"]],
            )

    def test_12_missing_file_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            (root / CHECKER.PREPARE_REL).unlink()
            report = CHECKER.audit_repo(root)
            self.assertFalse(report["ok"])
            self.assertIn("file_exists", [f["check"] for f in report["failures"]])

    def test_13_live_repo_atomic_write_sites_pass(self) -> None:
        report = CHECKER.audit_repo(REPO_ROOT)
        for check in (
            "app_load_writes_last_game_atomically",
            "cheats_writes_bin_atomically",
            "prepare_writes_manifest_atomically",
        ):
            self.assertTrue(report["checks"].get(check), msg=f"Live check failed: {check}")

    def test_14_live_repo_passes_strict_audit(self) -> None:
        report = CHECKER.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], msg=json.dumps(report["failures"], indent=2))


if __name__ == "__main__":
    unittest.main()
