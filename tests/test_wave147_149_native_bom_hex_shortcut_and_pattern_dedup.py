# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (25 cases) for tools/check_wave147_149_native_bom_hex_shortcut_and_pattern_dedup.py.
# How it fits: Verifies live repository pass plus 24 synthetic negative/hygiene mutations with zero external subprocesses.
# What to read next: tools/check_wave147_149_native_bom_hex_shortcut_and_pattern_dedup.py.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools/check_wave147_149_native_bom_hex_shortcut_and_pattern_dedup.py"

SPEC = importlib.util.spec_from_file_location("check_wave147_149", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

FIXTURE_FILES = (
    "crates/core/src/language.rs",
    "crates/core/src/mods.rs",
    "crates/core/src/trophies.rs",
    "crates/core/src/game_download.rs",
    "crates/core/src/shader_preload.rs",
    "crates/core/src/setup.rs",
    "crates/core/src/fleet.rs",
    "crates/cli/src/commands.rs",
    "crates/cli/src/commands/tests.rs",
    "crates/cli/src/setup.rs",
    "app/src/work.rs",
    "crates/runtime/src/loader.rs",
    "crates/runtime/src/loader/game_patches.rs",
    "crates/runtime/src/sync.rs",
    "crates/runtime/src/sync/mutex.rs",
    "crates/runtime/src/sync/rwlock.rs",
    "crates/runtime/src/sync/sema.rs",
    "android/apk/src/save_relay.rs",
)


class Wave147To149AuditorTests(unittest.TestCase):
    def _make_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="uu_w147_149_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for rel in FIXTURE_FILES:
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dst)
        return tmp

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        p = root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new), encoding="utf-8")

    def test_01_live_repo_passes_strict(self) -> None:
        report = MOD.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], 14)

    def test_02_cli_json_mode_passes(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_03_cli_repo_root_alias_passes(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("[PASS]", buf.getvalue())

    def test_04_invalid_root_returns_exit_code_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = MOD.main(["--root", str(REPO_ROOT / "nonexistent_dir_w147"), "--strict"])
        self.assertEqual(rc, 2)

    def test_05_non_strict_mode_returns_zero_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "crates/core/src/language.rs").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)
        self.assertIn("[FAIL]", buf.getvalue())

    def test_06_language_missing_strip_utf8_bom_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/core/src/language.rs", "pub fn strip_utf8_bom(", "fn hidden_bom(")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_07_mods_reintroducing_inline_bom_strip_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/core/src/mods.rs",
            "crate::language::strip_utf8_bom(text)",
            "text.strip_prefix('\\u{feff}').unwrap_or(text)",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_08_trophies_missing_bom_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/core/src/trophies.rs", "crate::language::strip_utf8_bom(text)", "text")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_09_trophies_reintroducing_from_str_radix_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/core/src/trophies.rs",
            "crate::game_download::decode_hex_bytes(text, false)",
            "u8::from_str_radix(text, 16)",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_10_game_download_missing_parse_prefixed_hex_u64_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/core/src/game_download.rs",
            "pub fn parse_prefixed_hex_u64(value: &str) -> Option<u64>",
            "fn hidden_hex(value: &str) -> Option<u64>",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_11_game_download_missing_signed_hex_rejection_test_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/core/src/game_download.rs", '"0x+10eb"', '"0x10eb"')
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_12_shader_preload_reintroducing_from_str_radix_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/core/src/shader_preload.rs",
            "crate::game_download::parse_prefixed_hex_u64(",
            "u64::from_str_radix(",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_13_core_setup_missing_resolve_shortcut_target_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/core/src/setup.rs", "pub fn resolve_shortcut_target(", "fn local_target(")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_14_core_setup_missing_trim_guard_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/core/src/setup.rs",
            "appimage_env.map(str::trim).filter(|v| !v.is_empty())",
            "appimage_env",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_15_fleet_missing_describe_drift_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/core/src/fleet.rs", "pub fn describe_drift(drift: &Drift) -> String", "fn priv_d()")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_16_cli_commands_missing_shortcut_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/cli/src/commands.rs",
            'uncharted_core::setup::resolve_shortcut_target(ctx.os, ctx.var("APPIMAGE").as_deref(), &ctx.exe)',
            "ctx.exe.clone()",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_17_cli_commands_missing_drift_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/cli/src/commands.rs", "fleet::describe_drift(drift)", 'String::from("x")')
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_18_cli_setup_missing_shortcut_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/cli/src/setup.rs",
            'setup::resolve_shortcut_target(cx.os, (cx.env)("APPIMAGE").as_deref(), &cx.app_exe)',
            "cx.app_exe.clone()",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_19_app_work_missing_shortcut_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "app/src/work.rs", "setup::resolve_shortcut_target(", "local_only(")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_20_app_work_forbidden_tr_marker_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / "app/src/work.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\n// @tr(\"forbidden\")\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_21_loader_missing_as_chunks_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "crates/runtime/src/loader.rs", "raw.as_chunks::<2>().0", "raw.chunks_exact(2)")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_22_loader_reintroducing_u8_from_str_radix_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / "crates/runtime/src/loader.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\n// u8::from_str_radix(\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_23_game_patches_reintroducing_local_parse_pattern_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / "crates/runtime/src/loader/game_patches.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\nfn parse_pattern() {}\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_24_sync_submodules_reintroducing_duplicate_hex_fn_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "crates/runtime/src/sync/mutex.rs",
            "use crate::sync::orbis_u32 as hex;",
            "fn hex(value: i32) -> u32 { value as u32 }",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_25_android_apk_missing_unnecessary_cast_allow_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "android/apk/src/save_relay.rs", "#[allow(clippy::unnecessary_cast)]", "")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])


if __name__ == "__main__":
    unittest.main()
