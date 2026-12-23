# Teaching guide — What it does: Unit tests for tools/check_non_x86_hle_and_apple_abi.py covering live repo, defective/clean synthetic fixtures, and CLI flags.
# How it fits: Verifies Wave Train 15 Wave 2 regression guards for issues #880 and #878 without mutating the repository.
# What to read next: tools/check_non_x86_hle_and_apple_abi.py and crates/runtime/src/trophy.rs.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_non_x86_hle_and_apple_abi.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_non_x86_hle_and_apple_abi", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


class NonX86HleAndAppleAbiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_repo_root_report_mode_exits_zero(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [880, 878])
        self.assertIsInstance(payload["findings"], list)
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_reports_all_gap_categories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/lib.rs",
                '#[cfg(target_arch = "x86_64")]\npub mod content;\n'
                '#[cfg(target_arch = "x86_64")]\npub mod sync;\n',
            )
            _write(
                root,
                "crates/runtime/src/abi.rs",
                '#[cfg(target_arch = "x86_64")]\npub fn runtime_resolve() -> Option<usize> { None }\n',
            )
            _write(
                root,
                "crates/runtime/src/trophy.rs",
                'macro_rules! guest { () => {}; }\nguest! { fn f() -> i32 { 0 } }\n',
            )
            _write(
                root,
                "crates/runtime/src/memory/abi.rs",
                'guest! { fn direct_size() -> u64 { 0 } }\n',
            )
            _write(
                root,
                "crates/runtime/src/memory.rs",
                '#[cfg(target_os = "linux")]\npub mod abi;\n',
            )
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                '#[cfg(not(target_arch = "x86_64"))]\npub fn run() -> i32 { std::process::exit(3); }\n',
            )
            _write(
                root,
                "crates/runtime/include/uncharted_runtime.h",
                "#if defined(__x86_64__)\nvoid *runtime_content_resolve(const char *name);\n#endif\n",
            )
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
                "#define BB_NO_JIT 0\nvoid *p = mmap(0, 4096, 7, MAP_JIT, -1, 0);\n",
            )
            _write(root, "apple/build_ios.sh", "clang libuncharted_runtime.a libsave_relay.a\n")
            _write(root, "packaging/macos/bundle.sh", "codesign --options runtime app\n")

            result = self.checker.audit(root)
            checks = {item["check"] for item in result["findings"]}
            self.assertIn("hle_module_x86_gated", checks)
            self.assertIn("runtime_resolve_x86_gated", checks)
            self.assertIn("header_x86_guarded", checks)
            self.assertIn("guest_macro_limited_adoption", checks)
            self.assertIn("memory_abi_missing_apple", checks)
            self.assertIn("runtime_low_map_missing", checks)
            self.assertIn("bbcpu_hostcall_bridge_missing", checks)
            self.assertIn("loader_non_x86_exit3_stub", checks)
            self.assertIn("macos_jit_entitlement_mismatch", checks)
            self.assertIn("apple_missing_links", checks)

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["finding_count"], result["finding_count"])

    def test_clean_bridged_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/src/lib.rs", "pub mod content;\npub mod sync;\n")
            _write(
                root,
                "crates/runtime/src/abi.rs",
                "pub fn runtime_resolve() -> Option<usize> { None }\n"
                "pub fn bbcpu_hostcall_bridge() { let _ = runtime_resolve(); }\n",
            )
            _write(root, "crates/runtime/src/trophy.rs", "guest! { fn a() -> i32 { 0 } }\n")
            _write(root, "crates/runtime/src/memory/abi.rs", "guest! { fn b() -> u64 { 0 } }\n")
            _write(root, "crates/runtime/src/pad.rs", "guest! { fn c() -> i32 { 0 } }\n")
            _write(
                root,
                "crates/runtime/src/memory.rs",
                '#[cfg(any(target_os = "macos", target_os = "ios"))]\npub mod abi;\n'
                'pub extern "C" fn runtime_low_map() {}\n',
            )
            _write(root, "crates/runtime/src/loader/entry.rs", "pub fn run() -> i32 { 0 }\n")
            _write(
                root,
                "crates/runtime/include/uncharted_runtime.h",
                "void *runtime_content_resolve(const char *name);\n",
            )
            _write(root, "apple/vendor/bbcpu/src/cpu/jit_arm64.c", "#define BB_NO_JIT 1\n")
            _write(
                root,
                "apple/build_ios.sh",
                "clang libuncharted_runtime.a libsave_relay.a libuu_bbcpu.a libuu_zydis.a -framework GameController\n",
            )
            _write(
                root,
                "packaging/macos/bundle.sh",
                "codesign --options runtime com.apple.security.cs.allow-jit "
                "libuu_bbcpu.a libuu_zydis.a -framework GameController\n",
            )

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["finding_count"], 0)
            self.assertIn("crates/runtime/src/pad.rs", payload["guest_macro_adopters"])


if __name__ == "__main__":
    sys.exit(unittest.main())
