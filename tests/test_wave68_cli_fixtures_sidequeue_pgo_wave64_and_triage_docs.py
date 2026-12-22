# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 68 Helium (Wave 4) auditor (#932, #967, #909, #895, #838, #837, #833)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave68_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py"

spec = importlib.util.spec_from_file_location("check_wave68_wave4", TOOL_PATH)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_synthetic_root(root: Path) -> None:
    _write(
        root,
        "crates/cli/tests/common/mod.rs",
        'pub const BIN: &str = env!("CARGO_BIN_EXE_uncharted-universal");\npub struct TempDir;\npub fn code() {}\n',
    )
    _write(root, "crates/cli/tests/cli.rs", "mod common;\nuse common::{code, TempDir};\n")
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
        "class LockedRangeSet {};\nstruct SideQueue;\nbool DownloadOnSideQueue();\nstd::mutex landing_mutex;\nstd::mutex shadow_mutex;\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "struct BufferCache::SideQueue {};\nbool BufferCache::DownloadOnSideQueue() {}\nbool BufferCache::DeferGuestCopy() {}\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "\n".join(
            [
                'set(BB_PGO "off" CACHE STRING "PGO")',
                "add_compile_options(-fprofile-generate -fprofile-update=atomic)",
                "add_compile_options(-fprofile-use=${BB_PGO_DIR}/merged.profdata)",
                "add_executable(shim-boundary-test EXCLUDE_FROM_ALL ../tests/test_shim_boundary.cpp)",
                "add_executable(vram-probation-test EXCLUDE_FROM_ALL ../tests/test_vram_probation.cpp)",
                "add_executable(m21-simulated-windows-test EXCLUDE_FROM_ALL ../tests/test_m21_simulated_windows.cpp)",
            ]
        ),
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/recompiler.cpp",
        "Shader::Optimization::LowerWave64BallotPass(program, runtime_info, profile);\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h",
        "void LowerWave64BallotPass(IR::Program& program);\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
        "void LowerWave64BallotPass(IR::Program& program) {}\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "# shadPS4 triage\ngpu/shadps4/ `shadps4_gpucore_hooks.h` (#838)\n",
    )
    _write(root, "docs/MODS.md", "# File mods\n## Uncharted layouts (`crates/core`)\n")
    _write(root, "crates/runtime/src/file.rs", "// runtime file mods\n")
    _write(root, "docs/shadps4-core-delta.md", "# shadPS4 core delta\nbbport_core_boundary.h\n")
    _write(
        root,
        "gpu/shim/bbport_core_boundary.h",
        "\n".join(
            [
                "#define BBPORT_SHIM_BOUNDARY_VERSION 1",
                '#include "bbport_page_align.h"',
                '#include "bbport_shader_env.h"',
                '#include "bbport_wait.h"',
                "inline constexpr const char* const AllowedShimHeaders[] = {",
                '    "bbgpu.h",',
                '    "bbport_overlay.h",',
                '    "bbport_page_align.h",',
                '    "bbport_shader_env.h",',
                '    "bbport_wait.h",',
                "};",
            ]
        ),
    )
    _write(root, "SPEC.md", "# Specification\n" + ("Architecture invariant line.\n" * 12))
    _write(root, "docs/README.md", "[spec](../SPEC.md) [roadmap](../ROADMAP.md)\n")
    _write(root, "docs/ROADMAP.md", "This roadmap moved: see [ROADMAP.md](../ROADMAP.md).\n")


class TestWave68Wave4Auditor(unittest.TestCase):
    def test_live_repo_all_checks_pass(self) -> None:
        if not (REPO_ROOT / "SPEC.md").is_file():
            self.skipTest("standalone staging directory without full repo snapshot")
        report = mod.run_all_checks(REPO_ROOT)
        self.assertEqual(report["wave"], "68-helium-wave4")
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["error_count"], 0)

    def test_synthetic_root_all_checks_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            report = mod.run_all_checks(root)
            self.assertEqual(report["status"], "ok", report)
            self.assertEqual(report["error_count"], 0)

    def test_issue_932_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_932(root)["status"], "ok")

    def test_issue_932_missing_common_mod_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "crates/cli/tests/common/mod.rs").unlink()
            res = mod.check_issue_932(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(res["errors"])

    def test_issue_932_cli_rs_not_importing_common_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "crates/cli/tests/cli.rs", "fn main() {}\n")
            res = mod.check_issue_932(root)
            self.assertEqual(res["status"], "failed")

    def test_issue_967_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_967(root)["status"], "ok")

    def test_issue_967_missing_sidequeue_mutex_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.h", "struct SideQueue;\n")
            self.assertEqual(mod.check_issue_967(root)["status"], "failed")

    def test_issue_967_missing_cpp_defer_guest_copy_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "struct BufferCache::SideQueue {};\n")
            self.assertEqual(mod.check_issue_967(root)["status"], "failed")

    def test_issue_909_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_909(root)["status"], "ok")

    def test_issue_909_missing_bb_pgo_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "gpu/CMakeLists.txt", "project(bbgpu)\n")
            self.assertEqual(mod.check_issue_909(root)["status"], "failed")

    def test_issue_909_missing_profile_flags_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "gpu/CMakeLists.txt", 'set(BB_PGO "off")\n')
            self.assertEqual(mod.check_issue_909(root)["status"], "failed")

    def test_issue_895_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_895(root)["status"], "ok")

    def test_issue_895_missing_recompiler_call_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "gpu/shadps4/shader_recompiler/recompiler.cpp", "// removed\n")
            self.assertEqual(mod.check_issue_895(root)["status"], "failed")

    def test_issue_895_missing_pass_cpp_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp").unlink()
            self.assertEqual(mod.check_issue_895(root)["status"], "failed")

    def test_issue_838_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_838(root)["status"], "ok")

    def test_issue_838_missing_triage_doc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "docs/shadps4-triage.md").unlink()
            self.assertEqual(mod.check_issue_838(root)["status"], "failed")

    def test_issue_838_missing_mods_doc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "docs/MODS.md").unlink()
            self.assertEqual(mod.check_issue_838(root)["status"], "failed")

    def test_issue_837_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_837(root)["status"], "ok")

    def test_issue_837_missing_boundary_header_entry_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(
                root,
                "gpu/shim/bbport_core_boundary.h",
                '#define BBPORT_SHIM_BOUNDARY_VERSION 1\nAllowedShimHeaders[] = {"bbgpu.h"};\n',
            )
            self.assertEqual(mod.check_issue_837(root)["status"], "failed")

    def test_issue_833_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_833(root)["status"], "ok")

    def test_issue_833_bad_roadmap_redirect_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "docs/ROADMAP.md", "No redirect link here.\n")
            self.assertEqual(mod.check_issue_833(root)["status"], "failed")

    def test_cli_json_exit_0_on_valid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["error_count"], 0)

    def test_cli_json_exit_1_on_empty_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", tmp, "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "failed")
            self.assertGreater(payload["error_count"], 0)

    def test_spdx_and_hygiene_self_check(self) -> None:
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# SPDX-License-Identifier: GPL-2.0-only\n"))
            for bad in ("GPL-" + "3", "sub" + "process", "bloodborne-" + "native", "dvdroot_" + "ps4"):
                self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main()
