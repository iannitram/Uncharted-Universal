# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (25 cases) for tools/check_wave154_156_gpu_shader_env_toggles_and_provenance.py.
# How it fits: Verifies live repository pass plus 24 synthetic negative/edge-case mutations with zero external subprocesses.
# What to read next: tools/check_wave154_156_gpu_shader_env_toggles_and_provenance.py.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools/check_wave154_156_gpu_shader_env_toggles_and_provenance.py"

SPEC = importlib.util.spec_from_file_location("check_wave154_156", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

FIXTURE_FILES = (
    "gpu/shim/bbport_shader_env.h",
    "gpu/shim/bbport_shader_preload.h",
    "gpu/shadps4/shader_recompiler/ir/passes/effect_loop_clamp_pass.cpp",
    "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_bounds_pass.cpp",
    "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_barrier_pass.cpp",
    "gpu/shadps4/shader_recompiler/frontend/control_flow_graph.cpp",
    "tests/test_shader_preload.cpp",
    "gpu/VENDOR.txt",
    "docs/shadps4-triage.md",
    "gpu/shim/bbport_core_boundary.h",
    "docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md",
)


class Wave154To156AuditorTests(unittest.TestCase):
    def _make_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="uu_w154_156_"))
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
        res = MOD.audit(REPO_ROOT, strict=True)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["failed"], 0)

    def test_02_cli_json_and_repo_root_alias(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_03_non_strict_returns_zero_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "gpu/VENDOR.txt").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)

    def test_04_strict_returns_one_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "gpu/VENDOR.txt").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 1)

    def test_05_missing_shader_env_header_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "gpu/shim/bbport_shader_env.h").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_06_missing_log_lds_constant_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_shader_env.h", 'LogLds = "BB_LOG_LDS"', 'LogLds = "OLD"')
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_07_missing_parse_bool_toggle_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_shader_env.h", "ParseBoolToggle(", "RemovedBool(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_08_missing_parse_env_bool_toggle_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_shader_env.h", "ParseEnvBoolToggle(", "RemovedEnvBool(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_09_missing_parse_exact_one_toggle_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_shader_env.h", "ParseExactOneToggle(", "RemovedOne(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_10_missing_parse_env_exact_one_toggle_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_shader_env.h", "ParseEnvExactOneToggle(", "RemovedEnvOne(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_11_missing_preload_header_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "gpu/shim/bbport_shader_preload.h").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_12_preload_untrimmed_flag_on_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shim/bbport_shader_preload.h",
            'return trimmed.empty() ? default_val : (trimmed != "0");',
            "return env[0] != '0';",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_13_preload_untrimmed_flag_is_one_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shim/bbport_shader_preload.h",
            'return trim_ws(env) == "1";',
            "return env[0] == '1';",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_14_effect_loop_clamp_missing_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shadps4/shader_recompiler/ir/passes/effect_loop_clamp_pass.cpp",
            "BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::EffectLoopClamp, true)",
            "true",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_15_shared_memory_bounds_missing_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_bounds_pass.cpp",
            "!BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::LdsBounds, true)",
            "false",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_16_shared_memory_barrier_missing_wave_buffer_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_barrier_pass.cpp",
            "BbShaderEnv::ParseEnvExactOneToggle(BbShaderEnv::WaveBufferBarriers)",
            "false",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_17_shared_memory_barrier_missing_log_lds_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_barrier_pass.cpp",
            "BbShaderEnv::ParseEnvExactOneToggle(BbShaderEnv::LogLds)",
            "false",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_18_control_flow_graph_missing_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "gpu/shadps4/shader_recompiler/frontend/control_flow_graph.cpp",
            "BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::ScopeSplitBarrier, true)",
            "true",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_19_test_shader_preload_missing_parity_test_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "tests/test_shader_preload.cpp",
            "TestShaderEnvToggleAndPreloadFlagParity()",
            "OldTest()",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_20_gpu_vendor_missing_wave154_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/VENDOR.txt", "Wave 154 (#978, #905, #895)", "Wave 000")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_21_shadps4_triage_missing_wave154_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/shadps4-triage.md", "Wave 154 (`#978`, `#905`, `#895`)", "Wave 000")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_22_core_boundary_missing_shader_env_allowlist_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_core_boundary.h", '"bbport_shader_env.h"', '"removed_env.h"')
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_23_missing_wave152_156_doc_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_24_wave_doc_missing_heading_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md",
            "Waves 152–156 (Train 66)",
            "Wrong Heading",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_25_human_readable_cli_summary_output(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Summary:", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
