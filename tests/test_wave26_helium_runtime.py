"""Unit tests verifying Wave 26 Helium runtime cleanups (#958, #956, #955, #949)."""

from pathlib import Path
import re
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "crates" / "runtime"


def read_text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TestWave26HeliumRuntime(unittest.TestCase):
    # ---- #958: Remove legacy Bloodborne sound hack & Hunter default ----

    def test_958_bloodborne_sound_hack_removed(self) -> None:
        for rel in (
            "crates/runtime/src/savedata/store.rs",
            "crates/runtime/src/savedata/guest.rs",
            "crates/runtime/src/savedata/store_tests.rs",
            "crates/runtime/include/uncharted_runtime.h",
        ):
            src = read_text(rel)
            self.assertNotIn("bloodborne_sound_hack", src, rel)
            self.assertNotIn("BB_SOUND_HACK", src, rel)
            self.assertNotIn("Bloodborne sound flag", src, rel)

        guest_src = read_text("crates/runtime/src/savedata/guest.rs")
        header_src = read_text("crates/runtime/include/uncharted_runtime.h")
        self.assertIn(
            "/// `runtime_savedata_configure`: the title id of the running game (its save folder name).",
            guest_src,
        )
        self.assertIn(
            "// `runtime_savedata_configure`: the title id of the running game (its save folder name).",
            header_src,
        )

    def test_958_default_user_and_ime_name_is_player(self) -> None:
        services = read_text("crates/runtime/src/services.rs")
        self.assertNotIn('"Hunter"', services)
        self.assertNotIn('b"Hunter\\0"', services)
        self.assertIn('env("BB_USER_NAME").unwrap_or_else(|| "Player".into())', services)
        self.assertIn('name.unwrap_or_else(|| "Player".into()).into_bytes()', services)
        self.assertIn('assert_eq!(&buffer[..7], b"Player\\0");', services)

    # ---- #956: Shared C-integer parsing utility ----

    def test_956_c_int_parse_wired_into_lib_and_callers(self) -> None:
        c_int_parse = RUNTIME / "src" / "c_int_parse.rs"
        self.assertTrue(c_int_parse.is_file())

        lib_rs = read_text("crates/runtime/src/lib.rs")
        self.assertIn("pub(crate) mod c_int_parse;", lib_rs)

        services = read_text("crates/runtime/src/services.rs")
        self.assertIn("crate::c_int_parse::parse_c_i32_wrapping(text)", services)

        pad_input = read_text("crates/runtime/src/pad/input.rs")
        self.assertIn("crate::c_int_parse::parse_c_i32_saturating(text)", pad_input)

        display = read_text("crates/runtime/src/display.rs")
        self.assertNotIn("fn c_number(", display)
        self.assertIn("crate::c_int_parse::parse_c_u64_prefix(text, radix)", display)
        self.assertIn("crate::c_int_parse::parse_c_i64_saturating(text, 10)", display)

        trophy = read_text("crates/runtime/src/trophy.rs")
        self.assertIn("crate::c_int_parse::parse_c_i32_saturating(&lossy(id))", trophy)

        memory = read_text("crates/runtime/src/memory.rs")
        self.assertIn("crate::c_int_parse::parse_c_u64(text.as_bytes(), base)", memory)

        probe = read_text("crates/runtime/src/probe.rs")
        self.assertNotIn("fn strtol(", probe)
        self.assertIn("crate::c_int_parse::parse_c_i64_saturating(text.as_bytes(), 10)", probe)

    def test_956_c_int_parse_rustc_unit_tests(self) -> None:
        rustc = shutil.which("rustc")
        if rustc is None:
            self.skipTest("rustc not available")
        with tempfile.TemporaryDirectory(prefix="wave26-cint-") as tmpdir:
            out_bin = Path(tmpdir) / "test_c_int_parse"
            lld_flags = ["-C", "linker-features=-lld"] if (sys.platform.startswith("linux") and not Path("/proc/self/exe").exists()) else []
            compile_res = subprocess.run(
                [
                    rustc,
                    *lld_flags,
                    "--edition",
                    "2021",
                    "--test",
                    "-D",
                    "warnings",
                    str(RUNTIME / "src" / "c_int_parse.rs"),
                    "-o",
                    str(out_bin),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                compile_res.returncode,
                0,
                f"rustc failed:\n{compile_res.stderr}",
            )
            run_res = subprocess.run(
                [str(out_bin)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                run_res.returncode,
                0,
                f"unit tests failed:\n{run_res.stdout}\n{run_res.stderr}",
            )

    # ---- #955: Remove unused compat_* exports, with_fault_recovery, cfg(test)-gate RDTSC ----

    def test_955_unused_compat_exports_removed(self) -> None:
        os_rs = read_text("crates/runtime/src/os.rs")
        header = read_text("crates/runtime/include/uncharted_runtime.h")
        removed = (
            "compat_errno_from_win32",
            "compat_utc_offset",
            "compat_random",
            "compat_sleep_ns",
            "compat_remove_tree",
            "compat_cpu_times",
        )
        for sym in removed:
            self.assertIsNone(
                re.search(rf"\bfn\s+{sym}\b", os_rs),
                f"{sym} still defined in os.rs",
            )
            self.assertNotIn(sym, header, f"{sym} still declared in header")

    def test_955_unused_with_fault_recovery_removed(self) -> None:
        fault_rs = read_text("crates/runtime/src/loader/fault.rs")
        for sym in (
            "with_fault_recovery",
            "FaultRecoveryBuf",
            "RUST_FAULT_RECOVER",
            "uncharted_run_with_recovery",
            "uncharted_fault_longjmp",
        ):
            self.assertNotIn(sym, fault_rs, f"{sym} still present in loader/fault.rs")
        self.assertIn("FAULT_RECOVER_FN", fault_rs)

    def test_955_need_rdtsc_and_set_tsc_scale_cfg_test_gated(self) -> None:
        cpu_patch = read_text("crates/runtime/src/cpu_patch.rs")
        self.assertIn("#[cfg(test)]\nconst NEED_RDTSC: u32 = 8;", cpu_patch)
        self.assertIn("#[cfg(test)]\npub fn set_tsc_scale(mul_32_32: u64)", cpu_patch)
        self.assertIn("#[cfg(test)]\n        Mnemonic::Rdtsc => need & NEED_RDTSC != 0,", cpu_patch)
        self.assertNotIn("NEED_BMI1 | NEED_LZCNT | NEED_MOVBE | NEED_RDTSC", cpu_patch)

    # ---- #949: Shared PCM frame writer in ajm.rs ----

    def test_949_shared_pcm_frame_writer_and_exact_allocation(self) -> None:
        ajm_rs = read_text("crates/runtime/src/ajm.rs")
        self.assertIn("fn encode_pcm_frame<F>(", ajm_rs)
        self.assertIn("vec![0u8; samples * channels * width]", ajm_rs)
        self.assertNotIn("Vec::with_capacity((samples * channels * 4) as usize)", ajm_rs)
        self.assertEqual(ajm_rs.count("encode_pcm_frame("), 2)

    def test_modified_files_have_balanced_braces(self) -> None:
        modified = (
            "crates/runtime/src/c_int_parse.rs",
            "crates/runtime/src/lib.rs",
            "crates/runtime/src/savedata/store.rs",
            "crates/runtime/src/savedata/guest.rs",
            "crates/runtime/src/savedata/store_tests.rs",
            "crates/runtime/src/services.rs",
            "crates/runtime/src/pad/input.rs",
            "crates/runtime/src/display.rs",
            "crates/runtime/src/trophy.rs",
            "crates/runtime/src/memory.rs",
            "crates/runtime/src/probe.rs",
            "crates/runtime/src/os.rs",
            "crates/runtime/src/loader/fault.rs",
            "crates/runtime/src/cpu_patch.rs",
            "crates/runtime/src/ajm.rs",
            "crates/runtime/include/uncharted_runtime.h",
        )
        def strip_comments_and_strings(code: str) -> str:
            out: list[str] = []
            i = 0
            n = len(code)
            while i < n:
                if code.startswith("//", i):
                    end = code.find("\n", i)
                    i = n if end == -1 else end + 1
                elif code.startswith("/*", i):
                    end = code.find("*/", i + 2)
                    i = n if end == -1 else end + 2
                elif code[i] == '"':
                    i += 1
                    while i < n and code[i] != '"':
                        if code[i] == "\\":
                            i += 2
                        else:
                            i += 1
                    i += 1
                elif code[i] == "'" and i + 2 < n and (code[i + 2] == "'" or (code[i + 1] == "\\" and i + 3 < n)):
                    if code[i + 1] == "\\":
                        end = code.find("'", i + 2)
                        i = n if end == -1 else end + 1
                    else:
                        i += 3
                else:
                    out.append(code[i])
                    i += 1
            return "".join(out)

        for rel in modified:
            code = strip_comments_and_strings(read_text(rel))
            self.assertEqual(code.count("{"), code.count("}"), f"unbalanced braces in {rel}")
            self.assertEqual(code.count("("), code.count(")"), f"unbalanced parens in {rel}")


if __name__ == "__main__":
    unittest.main()
