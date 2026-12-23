#!/usr/bin/env python3
"""Unit tests for tools/check_display_resize_parity.py (Wave 2, Refs #940, #915)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_display_resize_parity.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_display_resize_parity", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {TOOL_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = MOD.main(argv)
    return code, buf.getvalue()


class TestDisplayResizeParity(unittest.TestCase):
    def _write_clean_repo(self, root: Path) -> None:
        _write(
            root,
            "crates/core/src/render_size.rs",
            """
            pub fn parse_size(s: &str) -> Option<(u32, u32)> { None }
            pub fn game_res_env() -> Option<(u32, u32)> {
                let raw = std::env::var("BB_RESOLUTION").ok()?;
                parse_size(&raw)
            }
            """,
        )
        _write(
            root,
            "crates/runtime/src/display.rs",
            """
            use uncharted_core::aspect;
            pub extern "C" fn uncharted_runtime_resize_needs_restart(w: u32, h: u32) -> bool {
                aspect::resize_needs_restart(w, h)
            }
            """,
        )
        _write(
            root,
            "gpu/shim/bbgpu.cpp",
            """
            float bbgpu_fov_scale(float w, float h) {
                return uncharted_runtime_fov_scale(w, h);
            }
            void bbgpu_notify_resize(int w, int h) {
                uncharted_runtime_notify_resize(w, h);
            }
            """,
        )
        _write(
            root,
            "gpu/shim/bbport_resize.h",
            """
            struct BbResizeTracker {
                bool needs_restart(int w, int h) {
                    return uncharted_runtime_resize_needs_restart(w, h);
                }
            };
            """,
        )
        _write(
            root,
            "android/apk/src/display.rs",
            """
            pub use uncharted_core::aspect::{fit_rect, safe_area};
            pub fn movie_fit_rect(w: u32, h: u32) {
                let _ = uncharted_core::aspect::movie_fit_rect(w, h);
            }
            """,
        )
        _write(
            root,
            "android/apk/Cargo.toml",
            """
            [package]
            name = "uncharted-android"
            version = "0.1.0"
            """,
        )
        _write(
            root,
            "android/apk/src/gamepad.rs",
            """
            pub struct PadState {
                stick_x_held: Option<Nav>,
            }
            pub fn from_android_device<'a>(name: &'a str) -> u32 {
                let n = name.to_lowercase();
                if n.contains("xbox") || n.contains("x-box") || n.contains("xinput") { return 1; }
                if n.contains("sixaxis") || n.contains("ps3 controller") { return 2; }
                if n.contains(r#"pro controller"#) { return 3; }
                0
            }
            """,
        )
        _write(
            root,
            "android/apk/src/driver.rs",
            "pub const VENDOR_ID_SAMSUNG: u32 = 0x144d;\n",
        )
        _write(
            root,
            "android/driver_loader.h",
            "#define VENDOR_ID_SAMSUNG 0x144d\n",
        )

    def test_clean_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_clean_repo(root)
            code, out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            data = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual(data["total_findings"], 0)
            self.assertEqual(data["counts"], {"m21_display": 0, "android_drift": 0})
            self.assertEqual(data["missing_files"], [])

    def test_detects_all_drift_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/core/src/render_size.rs",
                """
                pub fn parse_size(s: &str) -> Option<(u32, u32)> { None }
                pub fn game_res_env() -> Option<(u32, u32)> { Some((1920, 1080)) }
                """,
            )
            _write(
                root,
                "crates/runtime/src/display.rs",
                """
                pub extern "C" fn uncharted_runtime_resize_needs_restart(w: u32, h: u32) -> bool {
                    w != h
                }
                """,
            )
            _write(
                root,
                "gpu/shim/bbgpu.cpp",
                """
                float bbgpu_fov_scale(float w, float h) { return w / h; }
                """,
            )
            _write(
                root,
                "gpu/shim/bbport_resize.h",
                """
                struct BbResizeTracker { int w; int h; };
                """,
            )
            _write(
                root,
                "android/apk/src/display.rs",
                """
                pub fn fit_rect(w: u32, h: u32) -> (u32, u32) { (w, h) }
                """,
            )
            _write(
                root,
                "android/apk/Cargo.toml",
                """
                [workspace]
                members = ["."]
                """,
            )
            _write(
                root,
                "android/apk/src/gamepad.rs",
                """
                pub struct PadState {
                    stick_x_held: bool,
                }
                pub fn from_android_device(name: &str) -> u32 {
                    if name.contains("xbox") { 1 } else { 0 }
                }
                """,
            )
            _write(
                root,
                "android/apk/src/driver.rs",
                "pub const VENDOR_ID_SAMSUNG: u32 = 0x144d;\n",
            )
            _write(
                root,
                "android/driver_loader.h",
                "#define VENDOR_ID_ADRENO 0x5143\n",
            )

            strict_code, strict_out = _run_cli(["--root", str(root), "--json", "--strict"])
            data = json.loads(strict_out)
            self.assertEqual(strict_code, 1)

            non_strict_code, _ = _run_cli(["--root", str(root), "--json"])
            self.assertEqual(non_strict_code, 0)

            ids = {f["id"] for f in data["findings"]}
            expected = {
                "dual_wxh_parsers",
                "runtime_resize_not_delegating_to_core",
                "cpp_shim_display_duplication",
                "android_display_duplication",
                "android_standalone_workspace",
                "gamepad_missing_prompt_tokens",
                "gamepad_stick_x_held_bool",
                "driver_samsung_vendor_drift",
            }
            self.assertEqual(ids, expected)
            self.assertEqual(data["counts"]["m21_display"], 5)
            self.assertEqual(data["counts"]["android_drift"], 4)

    def test_commented_out_drift_tokens_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_clean_repo(root)
            _write(
                root,
                "android/apk/Cargo.toml",
                """
                [package]
                name = "uncharted-android"
                # [workspace]
                """,
            )
            _write(
                root,
                "android/apk/src/gamepad.rs",
                """
                /* outer /* nested stick_x_held: bool */ */
                // stick_x_held: bool
                pub fn from_android_device<'a>(name: &'a str) -> char {
                    let _brace = '{';
                    let _quote = '"';
                    let _esc = '\\'';
                    let _ = ("xbox", "x-box", "xinput", "sixaxis", "ps3 controller", r#"pro controller"#);
                    let _ = name;
                    'x'
                }
                """,
            )
            _write(
                root,
                "android/driver_loader.h",
                "// VENDOR_ID_SAMSUNG 0x144d\n",
            )
            _write(
                root,
                "android/apk/src/driver.rs",
                "/* VENDOR_ID_SAMSUNG 0x144d */\npub fn init() {}\n",
            )
            code, out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            data = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual(data["total_findings"], 0)

    def test_missing_optional_files_do_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            data = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual(data["total_findings"], 0)
            self.assertTrue(len(data["missing_files"]) > 0)

    def test_live_repo_non_strict_smoke(self) -> None:
        code, out = _run_cli(["--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertIn("findings", data)
        self.assertIn("missing_files", data)
        self.assertIn("counts", data)
        self.assertIn("total_findings", data)
        self.assertIn("m21_display", data["counts"])
        self.assertIn("android_drift", data["counts"])


if __name__ == "__main__":
    unittest.main()
