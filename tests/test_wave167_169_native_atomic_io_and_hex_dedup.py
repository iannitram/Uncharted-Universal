# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for check_wave167_169_native_atomic_io_and_hex_dedup.py (25 tests).
# How it fits: Verifies both positive repo invariants (Waves 167-169) and negative mutation catches using synthetic temp trees.
# What to read next: tools/check_wave167_169_native_atomic_io_and_hex_dedup.py.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = ROOT / "tools" / "check_wave167_169_native_atomic_io_and_hex_dedup.py"
SPEC = importlib.util.spec_from_file_location("check_wave167_169", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = AUDITOR
SPEC.loader.exec_module(AUDITOR)


def _write_synthetic_tree(base: Path) -> None:
    files = {
        "crates/core/src/language.rs": (
            'pub fn write_atomic_bytes(path: &Path, bytes: &[u8]) -> Result<()> {\n'
            '    let file_name = path.file_name().ok_or_else(|| Error::Io("target path has no file name".to_owned()))?;\n'
            '    let folder = match path.parent() { Some(p) => p, _ => Path::new(".") };\n'
            '    let mut file = OpenOptions::new().write(true).create_new(true).open(&tmp)?;\n'
            '    // Err(err) if err.kind() == ErrorKind::AlreadyExists => continue\n'
            '    file.sync_all()?;\n'
            '    std::fs::rename(&tmp, path)\n'
            '    let _ = std::fs::remove_file(&tmp);\n'
            '}\n'
            'pub fn write_json_object(path: &Path, map: &Map) -> Result<()> {\n'
            '    if path.file_name().is_none() { return Err(Error::Io("JSON path has no file name".to_owned())); }\n'
            '    let mut text = serde_json::to_string_pretty(map).expect("infallible");\n'
            "    text.push('\\n');\n"
            '    write_atomic_bytes(path, text.as_bytes())\n'
            '}\n'
            'pub fn update_json_object() {}\n'
        ),
        "crates/core/src/saves.rs": (
            "fn load(user_dir: &Path) -> Map<String, Value> {\n"
            "    crate::language::read_existing_json_object(&user_dir.join(STATE)).unwrap_or_default()\n"
            "}\n"
            "fn store(user_dir: &Path, state: &Map<String, Value>) -> Result<()> {\n"
            "    crate::language::write_json_object(&user_dir.join(STATE), state)\n"
            "}\n"
        ),
        "crates/core/src/fleet.rs": (
            "pub fn write_records(path: &Path, records: &[DeviceRecord]) -> Result<()> {\n"
            "    crate::language::write_atomic_bytes(path, out.as_bytes())\n"
            "}\n"
            "pub fn upsert_file() {}\n"
        ),
        "crates/core/src/shader_preload.rs": (
            "pub fn write_manifest(path: &Path, manifest: &PreloadManifest) -> Result<()> {\n"
            "    let json = manifest.to_json_string()?;\n"
            "    crate::language::write_atomic_bytes(path, json.as_bytes())\n"
            "}\n"
            "pub fn read_manifest() {}\n"
        ),
        "crates/core/src/mods.rs": (
            "fn write_list(game: &Path, out: &Path, overlay: &Overlay) -> Result<()> {\n"
            "    crate::language::write_atomic_bytes(out, text.as_bytes())\n"
            "}\n"
            "#[cfg(test)]\n"
        ),
        "crates/core/src/patches.rs": (
            "fn parse_u64(value: &str) -> std::result::Result<u64, ()> {\n"
            '    if trimmed.starts_with("0x") || trimmed.starts_with("0X") {\n'
            "        return crate::game_download::parse_prefixed_hex_u64(trimmed).ok_or(());\n"
            "    }\n"
            "    if trimmed.is_empty() || !trimmed.bytes().all(|b| b.is_ascii_digit()) { return Err(()); }\n"
            "    trimmed.parse::<u64>().map_err(|_| ())\n"
            "}\n"
            "fn decode_hex() {}\n"
        ),
        "crates/core/src/hub.rs": (
            "fn peer_key(peer: &Peer) -> Result<[u8; 32]> {\n"
            "    if peer.key_hex.len() != 64 { return Err(unpaired()); }\n"
            "    let bytes = crate::game_download::decode_hex_bytes(&peer.key_hex, false).map_err(|_| unpaired())?;\n"
            "    bytes.try_into().map_err(|_| unpaired())\n"
            "}\n"
            "fn pairing_mac() {}\n"
            "fn hex(bytes: &[u8]) -> String {\n"
            "    crate::game_download::encode_hex_lower(bytes)\n"
            "}\n"
            "fn prepare_staging_root() {}\n"
        ),
        "app/src/input_settings.rs": (
            "fn assignment(line: &str) -> Option<(&str, &str)> {\n"
            "    let (key, value) = uncharted_core::language::strip_utf8_bom(line).split_once('=')?;\n"
            "    Some((uncharted_core::language::strip_utf8_bom(key.trim()).trim(), value))\n"
            "}\n"
            "pub fn save(data: &Path, settings: Settings) -> io::Result<()> {\n"
            "    uncharted_core::language::write_atomic_bytes(&data.join(FILE), output.as_bytes())\n"
            "        .map_err(|err| io::Error::other(err.to_string()))\n"
            "}\n"
        ),
        "crates/recomp/build.rs": (
            "fn parse_address(name: &str, value: &str) -> u64 {\n"
            '    match value.strip_prefix("0x").or_else(|| value.strip_prefix("0X")) {\n'
            "        Some(hex) => { let _ = hex.bytes().all(|b| b.is_ascii_hexdigit()); 0 }\n"
            "        None => { let _ = value.bytes().all(|b| b.is_ascii_digit()); 0 }\n"
            "    }\n"
            "}\n"
            "fn build_apple() {}\n"
        ),
        "crates/recomp/tests/common/mod.rs": (
            "pub fn tcb(&self) -> u64 {\n"
            "    uncharted_core::game_download::parse_hex_u64(hex.trim()).unwrap()\n"
            "}\n"
            "pub fn rax(&self) -> Vec<u64> {\n"
            "    uncharted_core::game_download::parse_hex_u64(hex.trim()).unwrap()\n"
            "}\n"
        ),
        "crates/runtime/src/os.rs": (
            "pub(crate) fn write_atomic_file(path: &Path, bytes: &[u8]) -> io::Result<()> { Ok(()) }\n"
        ),
        "crates/runtime/src/savedata.rs": (
            "fn save() { let _ = crate::os::write_atomic_file(path, data); }\n"
        ),
        "crates/runtime/src/benchmark.rs": (
            "fn save() { let _ = crate::os::write_atomic_file(path, data); }\n"
        ),
    }
    for rel, content in files.items():
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave167169AuditorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write_synthetic_tree(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mutate(self, rel: str, old: str, new: str) -> None:
        p = self.root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new, 1), encoding="utf-8")

    # 1. All checks pass on valid synthetic tree
    def test_01_all_checks_pass_on_valid_tree(self) -> None:
        results = AUDITOR.run_audit(self.root)
        self.assertEqual(len(results), 11)
        self.assertTrue(all(r["ok"] for r in results), results)

    # 2. CLI exits 0 with valid JSON output
    def test_02_cli_json_output_success(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["checks"]), 11)

    # 3. CLI exits 1 when a check fails
    def test_03_cli_failure_exit_code(self) -> None:
        self._mutate("crates/core/src/fleet.rs", "write_atomic_bytes", "fs::write")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root)])
        self.assertEqual(rc, 1)
        self.assertIn("[FAIL] fleet_delegates", buf.getvalue())

    # 4. write_atomic_bytes missing AlreadyExists retry
    def test_04_language_atomic_missing_already_exists(self) -> None:
        self._mutate("crates/core/src/language.rs", "ErrorKind::AlreadyExists", "ErrorKind::Other")
        ok, _ = AUDITOR._check_language_write_atomic_bytes(self.root)
        self.assertFalse(ok)

    # 5. write_atomic_bytes missing sync_all
    def test_05_language_atomic_missing_sync_all(self) -> None:
        self._mutate("crates/core/src/language.rs", "file.sync_all()?;", "")
        ok, _ = AUDITOR._check_language_write_atomic_bytes(self.root)
        self.assertFalse(ok)

    # 6. write_atomic_bytes missing remove_file cleanup
    def test_06_language_atomic_missing_cleanup(self) -> None:
        self._mutate("crates/core/src/language.rs", "std::fs::remove_file(&tmp);", "")
        ok, _ = AUDITOR._check_language_write_atomic_bytes(self.root)
        self.assertFalse(ok)

    # 7. write_json_object preserves wave117 error string
    def test_07_language_json_missing_error_message(self) -> None:
        self._mutate("crates/core/src/language.rs", "JSON path has no file name", "missing name")
        ok, _ = AUDITOR._check_language_write_json_object_delegates(self.root)
        self.assertFalse(ok)

    # 8. write_json_object rejects duplicated OpenOptions
    def test_08_language_json_rejects_open_options(self) -> None:
        self._mutate("crates/core/src/language.rs", "text.push('\\n');", "let _ = OpenOptions::new(); text.push('\\n');")
        ok, _ = AUDITOR._check_language_write_json_object_delegates(self.root)
        self.assertFalse(ok)

    # 9. saves.rs rejects fixed save_slots.tmp
    def test_09_saves_rejects_fixed_tmp(self) -> None:
        self._mutate("crates/core/src/saves.rs", "write_json_object", 'write_json_object // save_slots.tmp')
        ok, _ = AUDITOR._check_saves_delegates(self.root)
        self.assertFalse(ok)

    # 10. saves.rs requires read_existing_json_object
    def test_10_saves_requires_read_existing_json_object(self) -> None:
        self._mutate("crates/core/src/saves.rs", "read_existing_json_object", "read_to_string")
        ok, _ = AUDITOR._check_saves_delegates(self.root)
        self.assertFalse(ok)

    # 11. fleet.rs rejects txt.tmp
    def test_11_fleet_rejects_fixed_tmp(self) -> None:
        self._mutate("crates/core/src/fleet.rs", "out.as_bytes())", 'out.as_bytes()) // txt.tmp')
        ok, _ = AUDITOR._check_fleet_delegates(self.root)
        self.assertFalse(ok)

    # 12. shader_preload.rs rejects unguarded create_dir_all
    def test_12_shader_preload_rejects_create_dir_all(self) -> None:
        self._mutate("crates/core/src/shader_preload.rs", "let json =", "fs::create_dir_all(path)?; let json =")
        ok, _ = AUDITOR._check_shader_preload_delegates(self.root)
        self.assertFalse(ok)

    # 13. mods.rs rejects fixed .tmp write
    def test_13_mods_rejects_fixed_tmp(self) -> None:
        self._mutate("crates/core/src/mods.rs", "text.as_bytes())", 'text.as_bytes()) // temp.push(".tmp")')
        ok, _ = AUDITOR._check_mods_delegates(self.root)
        self.assertFalse(ok)

    # 14. patches.rs requires parse_prefixed_hex_u64
    def test_14_patches_requires_prefixed_hex(self) -> None:
        self._mutate("crates/core/src/patches.rs", "parse_prefixed_hex_u64", "from_str_radix")
        ok, _ = AUDITOR._check_patches_parse_u64(self.root)
        self.assertFalse(ok)

    # 15. patches.rs requires is_ascii_digit guard
    def test_15_patches_requires_digit_guard(self) -> None:
        self._mutate("crates/core/src/patches.rs", "is_ascii_digit()", "is_alphanumeric()")
        ok, _ = AUDITOR._check_patches_parse_u64(self.root)
        self.assertFalse(ok)

    # 16. hub.rs peer_key rejects from_str_radix
    def test_16_hub_peer_key_rejects_from_str_radix(self) -> None:
        self._mutate("crates/core/src/hub.rs", "decode_hex_bytes", "from_str_radix")
        ok, _ = AUDITOR._check_hub_hex_delegation(self.root)
        self.assertFalse(ok)

    # 17. hub.rs peer_key requires 64-char check
    def test_17_hub_peer_key_requires_len_64(self) -> None:
        self._mutate("crates/core/src/hub.rs", "peer.key_hex.len() != 64", "peer.key_hex.is_empty()")
        ok, _ = AUDITOR._check_hub_hex_delegation(self.root)
        self.assertFalse(ok)

    # 18. hub.rs hex requires encode_hex_lower
    def test_18_hub_hex_requires_encode_hex_lower(self) -> None:
        self._mutate("crates/core/src/hub.rs", "encode_hex_lower", "format_hex")
        ok, _ = AUDITOR._check_hub_hex_delegation(self.root)
        self.assertFalse(ok)

    # 19. input_settings.rs rejects literal BOM trim
    def test_19_input_settings_rejects_literal_bom(self) -> None:
        self._mutate("app/src/input_settings.rs", "key.trim()", "key.trim().trim_start_matches('\\u{feff}')")
        ok, _ = AUDITOR._check_input_settings_delegates(self.root)
        self.assertFalse(ok)

    # 20. input_settings.rs rejects forbidden translation tokens
    def test_20_input_settings_rejects_tr_tokens(self) -> None:
        self._mutate("app/src/input_settings.rs", "fn assignment(", '// .tr("x")\nfn assignment(')
        ok, _ = AUDITOR._check_input_settings_delegates(self.root)
        self.assertFalse(ok)

    # 21. input_settings.rs rejects fixed input.ini.tmp
    def test_21_input_settings_rejects_fixed_tmp(self) -> None:
        self._mutate("app/src/input_settings.rs", "output.as_bytes())", "output.as_bytes()) // input.ini.tmp")
        ok, _ = AUDITOR._check_input_settings_delegates(self.root)
        self.assertFalse(ok)

    # 22. recomp build.rs rejects forbidden licence strings
    def test_22_recomp_rejects_forbidden_licence_string(self) -> None:
        self._mutate("crates/recomp/build.rs", "fn build_apple()", "// bbnet20\nfn build_apple()")
        ok, _ = AUDITOR._check_recomp_build_and_common(self.root)
        self.assertFalse(ok)

    # 23. recomp tests/common/mod.rs requires two parse_hex_u64 calls
    def test_23_recomp_common_requires_both_parse_hex_u64(self) -> None:
        self._mutate("crates/recomp/tests/common/mod.rs", "parse_hex_u64(hex.trim())", "from_str_radix(hex.trim(), 16)")
        ok, _ = AUDITOR._check_recomp_build_and_common(self.root)
        self.assertFalse(ok)

    # 24. runtime Wave 169 contract fails if os.rs helper missing
    def test_24_runtime_contract_missing_os_helper(self) -> None:
        self._mutate("crates/runtime/src/os.rs", "pub(crate) fn write_atomic_file(", "fn other(")
        ok, _ = AUDITOR._check_runtime_wave169_contract(self.root)
        self.assertFalse(ok)

    # 25. runtime Wave 169 contract fails if savedata.rs or benchmark.rs skips helper
    def test_25_runtime_contract_missing_caller(self) -> None:
        self._mutate("crates/runtime/src/savedata.rs", "crate::os::write_atomic_file(", "std::fs::write(")
        ok, _ = AUDITOR._check_runtime_wave169_contract(self.root)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
