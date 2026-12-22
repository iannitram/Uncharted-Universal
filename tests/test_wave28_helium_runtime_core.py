"""Wave 28 Helium verification suite for #951, #952, #957, and #934."""

from pathlib import Path
import re
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]


class TestWave28HeliumRuntimeCore(unittest.TestCase):
    def test_951_movbe_uses_iced_and_forced_fault_merged(self):
        crash = (REPO / "crates/runtime/src/crash.rs").read_text(encoding="utf-8")
        self.assertIn('#[cfg(target_arch = "x86_64")]', crash)
        self.assertIn("Decoder::with_ip(64, code, rip, DecoderOptions::NONE)", crash)
        self.assertIn("Register::RIP", crash)
        self.assertIn("Register::EIP", crash)
        self.assertIn("Register::None", crash)
        self.assertIn("Register::FS | Register::GS", crash)
        self.assertIn("is_gpr32()", crash)
        self.assertNotIn("let mut size16 = false;", crash)

        self.assertFalse((REPO / "crates/runtime/tests/forced_fault.rs").exists())
        runner = (REPO / "crates/runtime/tests/uncharted_run.rs").read_text(encoding="utf-8")
        self.assertIn("assert!(fault.stdout.is_empty());", runner)
        self.assertIn(
            '["Crash: kind=fault where=0x1234 text=read access to 0x5678 (forced test fault)"]',
            runner,
        )
        self.assertIn("assert_eq!(stderr.lines().count(), 1);", runner)

    def test_952_shared_resolution_parser_rust_and_cpp_parity(self):
        render_size = (REPO / "crates/core/src/render_size.rs").read_text(encoding="utf-8")
        display = (REPO / "crates/runtime/src/display.rs").read_text(encoding="utf-8")
        bbgpu = (REPO / "gpu/shim/bbgpu.cpp").read_text(encoding="utf-8")

        self.assertIn("pub enum ParseMode", render_size)
        self.assertIn("pub fn parse_resolution(", render_size)
        self.assertIn("c.is_ascii_whitespace() || c == '\\x0b'", render_size)
        self.assertNotIn("fn parse_size(", display)
        self.assertIn("render_size::parse_resolution(", display)
        self.assertIn('#include "bbport_render_size.h"', bbgpu)
        self.assertNotIn("std::sscanf", bbgpu)

        # Extract the exact Rust ParseMode / parse_resolution block from render_size.rs.
        start = render_size.index("pub enum ParseMode")
        end = render_size.index("/// Parse \"WxH\"")
        rust_snippet = render_size[start:end]

        cases = [
            # (text, mode, expected_ok, expected_w, expected_h)
            ("2560x1440", "AlignedRender", True, 2560, 1440),
            ("1920X1080", "AlignedRender", True, 1920, 1080),
            ("1280\u00d7720", "AlignedRender", True, 1280, 720),
            (" \t\n\r\x0c\x0b960\x0b x \x0c540\r\n", "AlignedRender", True, 960, 540),
            ("\x0b1280x720\x0b", "RenderBounds", True, 1280, 720),
            ("\u00a01280x720", "RenderBounds", False, 0, 0),
            ("1280x720\u00a0", "RenderBounds", False, 0, 0),
            ("1280\u00a0x720", "RenderBounds", False, 0, 0),
            ("1280x\u00a0720", "RenderBounds", False, 0, 0),
            ("1282x720", "RenderBounds", True, 1282, 720),
            ("1282x720", "AlignedRender", False, 0, 0),
            ("16384x1", "Extent", True, 16384, 1),
            ("16385x1", "Extent", False, 0, 0),
            ("4294968576x720", "RenderBounds", False, 0, 0),
            ("1280x4294968016", "Extent", False, 0, 0),
            ("+1280x720", "RenderBounds", False, 0, 0),
            ("-1280x720", "RenderBounds", False, 0, 0),
            ("1280x720x2", "RenderBounds", False, 0, 0),
            ("1280*720", "RenderBounds", False, 0, 0),
            ("1280x720px", "RenderBounds", False, 0, 0),
            ("", "Extent", False, 0, 0),
        ]

        rust_assertions = []
        cpp_assertions = []
        for text, mode, ok, w, h in cases:
            rust_lit = text.encode("unicode_escape").decode("ascii").replace("\\x0b", "\\x0b")
            rust_lit = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t").replace("\x0c", "\\x0c").replace("\x0b", "\\x0b").replace("\u00a0", "\\u{00a0}").replace("\u00d7", "\\u{00d7}")
            expected_rs = f"Some(({w}, {h}))" if ok else "None"
            rust_assertions.append(
                f'        assert_eq!(parse_resolution("{rust_lit}", ParseMode::{mode}), {expected_rs});'
            )

            raw_bytes = text.encode("utf-8")
            arr = ", ".join(f"static_cast<char>(0x{b:02x})" for b in raw_bytes)
            arr_init = f"{{{arr}}}" if raw_bytes else "{0}"
            cpp_assertions.append(
                f'    {{ const char buf[] = {arr_init}; std::uint32_t w = 0, h = 0; '
                f'bool got = ParseResolution(std::string_view(buf, {len(raw_bytes)}), ParseMode::{mode}, w, h); '
                f'assert(got == {"true" if ok else "false"}); '
                f'if (got) {{ assert(w == {w} && h == {h}); }} }}'
            )

        rust_src = (
            "pub const MIN_SIZE: (u32, u32) = (640, 360);\n"
            "pub const MAX_SIZE: (u32, u32) = (7680, 4320);\n"
            f"{rust_snippet}\n"
            "#[cfg(test)]\nmod tests {\n    use super::*;\n"
            "    #[test]\n    fn parity() {\n"
            + "\n".join(rust_assertions)
            + "\n    }\n}\n"
        )
        cpp_src = (
            '#include <cassert>\n#include <cstdint>\n#include <string_view>\n'
            f'#include "{REPO / "gpu/shim/bbport_render_size.h"}"\n'
            "int main() {\n    using namespace BbRenderSizeParse;\n"
            + "\n".join(cpp_assertions)
            + "\n    return 0;\n}\n"
        )

        with tempfile.TemporaryDirectory(dir="/tmp" if Path("/tmp").is_dir() else None) as td:
            rs_file = Path(td) / "rs_parity.rs"
            rs_bin = Path(td) / "rs_parity"
            cpp_file = Path(td) / "cpp_parity.cpp"
            cpp_bin = Path(td) / "cpp_parity"
            rs_file.write_text(rust_src, encoding="utf-8")
            cpp_file.write_text(cpp_src, encoding="utf-8")

            rustc_bin = shutil.which("rustc")
            if rustc_bin is None:
                self.skipTest("rustc not available")
            lld_flags = ["-C", "linker-features=-lld"] if (sys.platform.startswith("linux") and not Path("/proc/self/exe").exists()) else []
            for cmd in (
                [rustc_bin, *lld_flags, "--edition", "2021", "--test", "-D", "warnings", str(rs_file), "-o", str(rs_bin)],
                [str(rs_bin)],
                ["g++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(cpp_file), "-o", str(cpp_bin)],
                [str(cpp_bin)],
            ):
                res = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"{cmd[0]} failed:\n{res.stdout}\n{res.stderr}")

    def test_957_patch_util_unified_allocators_and_scanners(self):
        pu = (REPO / "crates/runtime/src/patch_util.rs").read_text(encoding="utf-8")
        for sym in [
            "pub fn scan_branch_targets(",
            "pub fn collect_branch_targets(",
            "pub fn in_rel32_reach(",
            "pub fn alloc_near_image(",
        ]:
            self.assertIn(sym, pu)
        self.assertEqual(pu.count("pub fn alloc_rw("), 2)
        self.assertEqual(pu.count("pub fn alloc_rwx("), 2)
        self.assertEqual(pu.count("pub unsafe fn protect("), 2)
        self.assertEqual(pu.count("pub unsafe fn free("), 2)

        cpu = (REPO / "crates/runtime/src/cpu_patch.rs").read_text(encoding="utf-8")
        rz = (REPO / "crates/runtime/src/red_zone.rs").read_text(encoding="utf-8")
        hooks = (REPO / "crates/runtime/src/loader/hooks.rs").read_text(encoding="utf-8")
        image = (REPO / "crates/runtime/src/loader/image.rs").read_text(encoding="utf-8")

        self.assertIn("patch_util::alloc_near_image(", cpu)
        self.assertIn("patch_util::scan_branch_targets(", cpu)
        self.assertIn("patch_util::alloc_near_image(", rz)
        self.assertIn("patch_util::collect_branch_targets(", rz)
        self.assertNotIn("fn find_near(", rz)
        self.assertNotIn("fn in_reach(", rz)
        self.assertIn("patch_util::alloc_near_image(", hooks)
        for fn in ("host::alloc_rw", "host::alloc_rwx", "host::protect", "host::free"):
            self.assertIn(fn, image)

    def test_934_dead_fail_closed_and_core_cleanup(self):
        patches = (REPO / "crates/core/src/patches.rs").read_text(encoding="utf-8")
        prepare = (REPO / "crates/core/src/prepare.rs").read_text(encoding="utf-8")
        lib_rs = (REPO / "crates/core/src/lib.rs").read_text(encoding="utf-8")
        error_rs = (REPO / "crates/core/src/error.rs").read_text(encoding="utf-8")

        self.assertNotIn("_fail_closed", patches)
        self.assertIn("pub fn applicable<'a>(patches: &'a [Patch], target: &Target) -> Vec<&'a Patch>", patches)
        self.assertIn("patches::applicable(&all, target);", prepare)
        self.assertNotIn("#![allow(unused_variables)]", lib_rs)
        self.assertNotIn("macro_rules! not_built", lib_rs)
        self.assertNotIn("pub fn not_built", error_rs)

        # Ensure no remaining 3-arg applicable(...) calls across crates/ or app/.
        for root in ("crates", "app"):
            for rs in (REPO / root).rglob("*.rs"):
                text = rs.read_text(encoding="utf-8")
                for m in re.finditer(r"applicable\(([^;]{0,120})\)", text):
                    args = m.group(1)
                    if "patches: &'a [Patch]" in args:
                        continue
                    self.assertNotIn(", true", args, f"stale 3-arg call in {rs}: {m.group(0)}")
                    self.assertNotIn(", false", args, f"stale 3-arg call in {rs}: {m.group(0)}")


if __name__ == "__main__":
    unittest.main()
