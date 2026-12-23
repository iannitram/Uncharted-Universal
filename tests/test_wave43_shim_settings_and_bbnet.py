#!/usr/bin/env python3
"""Unit tests for tools/check_shim_settings_and_bbnet.py (Wave 3, Refs #1000, #963)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_shim_settings_and_bbnet.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_shim_settings_and_bbnet", TOOL_PATH)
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


class TestShimSettingsAndBbnet(unittest.TestCase):
    def _write_aligned_repo(self, root: Path) -> None:
        _write(
            root,
            "gpu/shim/bbport_settings.h",
            """
            constexpr int kMaxSamples = 1'000'000;
            constexpr int OutputWidths[] = { 1920, 2560, 3840, 5120 };
            constexpr int OutputHeights[] = { 1080, 1440, 2160, 2160 };
            """,
        )
        _write(
            root,
            "gpu/shim/bbport_settings.cpp",
            """
            int default_vblank_hz() { return 60; }
            """,
        )
        _write(
            root,
            "app/src/vm/settings.rs",
            """
            pub const RESOLUTIONS: &[&str] = &[
                "1920x1080",
                "2560x1440",
                "3840x2160",
                "5120x2160",
            ];
            """,
        )
        _write(
            root,
            "gpu/CMakeLists.txt",
            """
            option(BB_ONLINE "Enable bbnet online play" OFF)
            if(BB_ONLINE)
                target_link_libraries(bbgpu PRIVATE bbnet)
            endif()
            add_executable(uncharted-run src/main.cpp)
            add_library(atrac9 STATIC third_party/LibAtrac9/C/src/decoder.c)
            """,
        )
        _write(
            root,
            "gpu/shim/bbgpu.cpp",
            """
            void init_gpu() {
            #ifdef BB_ONLINE
                bbnet_register();
            #endif
            }
            """,
        )
        _write(
            root,
            "crates/runtime/build.rs",
            """
            fn main() {
                println!("cargo:rerun-if-changed=build.rs");
            }
            """,
        )
        _write(
            root,
            "build.sh",
            """
            #!/usr/bin/env bash
            cmake --build build
            """,
        )

    def test_aligned_gated_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_aligned_repo(root)

            code, output = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, msg=output)
            report = json.loads(output)
            self.assertEqual(report["total_findings"], 0)
            self.assertEqual(report["findings"], [])
            self.assertEqual(report["missing_files"], [])
            self.assertEqual(
                report["counts"],
                {"shim_settings": 0, "build_graph": 0},
            )

    def test_drifting_repo_triggers_all_seven_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/shim/bbport_settings.h",
                """
                constexpr int kTimeout = 1'000'000;
                constexpr int OutputWidths[] = { 1920, 3840 };
                enum Mode { Normal, StereoAnaglyph };
                struct Cheats {
                    bool cheat_no_death = false;
                    bool cheat_rally_no_decay = false;
                };
                """,
            )
            _write(
                root,
                "gpu/shim/bbport_settings.cpp",
                """
                bool is_legacy(int vblank_hz) {
                    return vblank_hz == 45 || false;
                }
                bool tweak_no_rally = false;
                bool tweak_ragdoll = false;
                """,
            )
            _write(
                root,
                "app/src/vm/settings.rs",
                """
                pub const RESOLUTIONS: &[&str] = &["1920x1080", "3840x2160", "5120x2160"];
                """,
            )
            _write(
                root,
                "gpu/CMakeLists.txt",
                """
                target_link_libraries(bbgpu PRIVATE bbnet)
                add_executable(bb-probe src/probe.c)
                add_executable(uncharted-run src/main.cpp)
                target_sources(bbgpu PRIVATE third_party/LibAtrac9/C/src/decoder.c)
                """,
            )
            _write(
                root,
                "gpu/shim/bbgpu.cpp",
                """
                void init_gpu() {
                    bbnet_register();
                }
                """,
            )
            _write(
                root,
                "crates/runtime/build.rs",
                """
                fn main() {
                    let _ = "third_party/LibAtrac9/C/src/decoder.c";
                }
                """,
            )
            _write(
                root,
                "build.sh",
                """
                #!/usr/bin/env bash
                cc -c third_party/atrac9/decoder.c
                """,
            )

            strict_code, strict_out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(strict_code, 1)
            report = json.loads(strict_out)
            self.assertEqual(report["total_findings"], 7, msg=strict_out)

            found_ids = {f["id"] for f in report["findings"]}
            self.assertEqual(
                found_ids,
                {
                    "shim_resolution_table_drift",
                    "shim_legacy_vblank_or_anaglyph",
                    "dead_bloodborne_settings",
                    "cmake_unconditional_bbnet_link",
                    "shim_unguarded_bbnet_register",
                    "cmake_dual_windows_loaders",
                    "duplicate_atrac9_build_defs",
                },
            )
            self.assertEqual(
                report["counts"],
                {"shim_settings": 3, "build_graph": 4},
            )

            non_strict_code, _ = _run_cli(["--repo-root", str(root), "--json"])
            self.assertEqual(non_strict_code, 0)

    def test_comments_and_digit_separators_do_not_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/shim/bbport_settings.h",
                """
                constexpr int kBig = 1'000'000;
                // cheat_no_death tweak_ragdoll StereoAnaglyph
                /* /* nested */ vblank_hz == 45 cheat_rally_no_decay tweak_no_rally */
                constexpr int OutputWidths[] = { 1'920, 5'120 };
                """,
            )
            _write(
                root,
                "app/src/vm/settings.rs",
                """
                pub const RESOLUTIONS: &[&str] = &["1920x1080", "5120x2160"];
                """,
            )
            _write(
                root,
                "gpu/CMakeLists.txt",
                """
                # target_link_libraries(bbgpu PRIVATE bbnet)
                # add_executable(bb-probe src/probe.c)
                # add_executable(uncharted-run src/main.cpp)
                # target_sources(bbgpu PRIVATE LibAtrac9/C/src/decoder.c)
                """,
            )
            _write(
                root,
                "gpu/shim/bbgpu.cpp",
                """
                void ok() {
                    const int n = 1'000'000;
                    // bbnet_register();
                    /* bbnet_register(); */
                    (void)n;
                }
                """,
            )
            _write(
                root,
                "crates/runtime/build.rs",
                """
                // LibAtrac9/C/src/decoder.c
                fn main() {}
                """,
            )
            _write(
                root,
                "build.sh",
                """
                #!/usr/bin/env bash
                # cc -c third_party/atrac9/decoder.c
                """,
            )

            code, output = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            report = json.loads(output)
            self.assertEqual(report["total_findings"], 0, msg=output)
            self.assertEqual(code, 0)

    def test_empty_repo_and_invalid_repo_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            empty.mkdir()
            code, output = _run_cli(["--repo-root", str(empty), "--json", "--strict"])
            self.assertEqual(code, 0)
            report = json.loads(output)
            self.assertEqual(report["total_findings"], 0)
            self.assertGreaterEqual(len(report["missing_files"]), 1)

            missing = Path(tmp) / "missing"
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                bad_code = MOD.main(["--repo-root", str(missing)])
            self.assertEqual(bad_code, 2)

    def test_live_repo_non_strict_json_smoke(self) -> None:
        code, output = _run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(code, 0)
        report = json.loads(output)
        self.assertIsInstance(report["findings"], list)
        self.assertIsInstance(report["missing_files"], list)
        self.assertEqual(report["total_findings"], len(report["findings"]))
        self.assertEqual(
            sum(report["counts"].values()),
            report["total_findings"],
        )


if __name__ == "__main__":
    unittest.main()
