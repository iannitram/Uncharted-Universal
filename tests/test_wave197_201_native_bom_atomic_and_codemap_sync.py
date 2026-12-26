# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for Train 75 (Waves 197-201) native Rust BOM/atomic I/O auditor.
# How it fits: Runs via `python3 -m unittest tests/test_wave197_201_native_bom_atomic_and_codemap_sync.py`.
# What to read next: tools/check_wave197_201_native_bom_atomic_and_codemap_sync.py.
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools/check_wave197_201_native_bom_atomic_and_codemap_sync.py"

spec = importlib.util.spec_from_file_location("check_wave197_201", CHECKER_PATH)
assert spec is not None and spec.loader is not None
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)


class TestWave197To201NativeBomAtomic(unittest.TestCase):
    def test_live_repo_passes_strict_audit(self) -> None:
        result = checker.audit(REPO_ROOT, strict=True)
        self.assertTrue(result["ok"], msg=result["checks"])
        self.assertEqual(result["passed"], 5)
        self.assertEqual(result["total"], 5)

    def test_update_rs_rejects_missing_bom_strip(self) -> None:
        bad = """
        pub const LINUX_BUILD_FILE: &str = "LINUX_BUILD";
        pub fn read_build_stamp(dir: &Path) -> Option<String> {
            fs::read_to_string(dir.join(LINUX_BUILD_FILE)).ok().map(|s| s.trim().to_owned())
        }
        """
        ok, _ = checker.check_update_rs(bad)
        self.assertFalse(ok)

    def test_logs_rs_rejects_raw_fs_write_and_unstripped_where(self) -> None:
        bad = """
        fn write_redacted(path: &Path, text: &str, what: &Redact) -> Result<()> {
            fs::write(path, redact(text, what) + "\\n")?;
            Ok(())
        }
        pub fn parse_where(json: &str) -> Option<Where> {
            let value: Value = serde_json::from_str(json).ok()?;
            None
        }
        """
        ok, _ = checker.check_logs_rs(bad)
        self.assertFalse(ok)

    def test_launch_rs_rejects_raw_fs_write_in_guest_argv(self) -> None:
        bad = """
        fn env() {
            if let Ok(where_json) = fs::read_to_string(save_dir.join(crate::logs::WHERE_FILE)) {
                let _ = crate::language::strip_utf8_bom(&where_json);
            }
        }
        fn write_guest_argv(file: &Path, argv: &[String]) -> Result<()> {
            fs::write(file, argv.join("\\n") + "\\n")?;
            Ok(())
        }
        """
        ok, _ = checker.check_launch_rs(bad)
        self.assertFalse(ok)

    def test_pipeline_rs_rejects_raw_fs_write_and_accepts_hardened_code(self) -> None:
        bad = """
        fn claim_output(out: &Path) -> Result<(), String> {
            fs::write(out.join(".uu-recomp"), "x").map_err(|e| e.to_string())
        }
        """
        ok, _ = checker.check_pipeline_rs(bad)
        self.assertFalse(ok)

        good = """
        fn imports_tsv(a: &str, b: &str) {
            let _ = uncharted_core::language::strip_utf8_bom(a);
        }
        fn claim_output(out: &Path) -> Result<(), String> {
            uncharted_core::language::write_atomic_bytes(&out.join(".uu-recomp"), b"x")
                .map_err(|e| e.to_string())
        }
        fn run() {
            let _ = uncharted_core::language::write_atomic_bytes(Path::new("a"), b"b");
        }
        #[cfg(test)]
        mod tests {
            fn t() { fs::write("x", b"y").unwrap(); }
        }
        """
        ok, _ = checker.check_pipeline_rs(good)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
