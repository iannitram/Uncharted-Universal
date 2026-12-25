# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (25 cases) for tools/check_wave144_146_gpu_threads_pacing_and_buffercache_defer.py.
# How it fits: Verifies live repository pass plus 24 synthetic negative/hygiene mutations with zero external subprocesses.
# What to read next: tools/check_wave144_146_gpu_threads_pacing_and_buffercache_defer.py.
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
TOOL_PATH = REPO_ROOT / "tools/check_wave144_146_gpu_threads_pacing_and_buffercache_defer.py"

SPEC = importlib.util.spec_from_file_location("check_wave144_146", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

FIXTURE_FILES = (
    "gpu/shim/bbport_threads.h",
    "gpu/shim/bbport_copy.cpp",
    "gpu/shim/bbport_video_pacing.h",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
    "tests/test_wait_backoff.cpp",
    "tests/test_video_pacing.cpp",
    "gpu/VENDOR.txt",
    "docs/shadps4-triage.md",
    "PEERS.md",
    "docs/wave142-146-imported-bbcpu-tsc-flags-bbrecomp-tsv-and-gpu-pacing.md",
)


class Wave144To146AuditorTests(unittest.TestCase):
    def _make_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="uu_w144_146_"))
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
        self.assertTrue(json.loads(buf.getvalue())["ok"])

    def test_03_non_strict_returns_zero_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "PEERS.md").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)

    def test_04_strict_returns_one_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "PEERS.md").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 1)

    def test_05_missing_threads_h_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "gpu/shim/bbport_threads.h").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_06_missing_strtol_in_threads_h_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_threads.h", "std::strtol(p, &end, 10)", "0")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_07_inverted_bounds_guard_missing_in_threads_h_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_threads.h", "if (min_val > max_val)", "if (false)")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_08_std_atoi_reintroduced_in_copy_cpp_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_copy.cpp", "BbThreads::ParseEnvIntBounded(env, 0, 16, static_cast<int>(count))", "std::atoi(env)")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_09_pacing_h_missing_64bit_divisor_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_video_pacing.h", "static_cast<std::uint64_t>(flip_rate) + 1ULL", "flip_rate + 1")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_10_pacing_h_missing_u32_clamp_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shim/bbport_video_pacing.h", "0xffff'ffffULL", "1000ULL")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_11_buffer_cache_h_missing_defer_pred_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shadps4/video_core/buffer_cache/buffer_cache.h", "bool IsValidDeferredCopyRange(VAddr addr, u64 size) const;", "")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_12_buffer_cache_cpp_missing_defer_pred_def_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "bool BufferCache::IsValidDeferredCopyRange(VAddr addr, u64 size) const", "bool RemovedPred(VAddr addr, u64 size)")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_13_buffer_cache_cpp_std_atoi_reintroduced_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", 'BbThreads::ParseEnvIntBounded(std::getenv("BB_ARENA_RECLAIM_AGE_S")', "std::atoi(env) + (0")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_14_wait_backoff_test_missing_parse_env_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "tests/test_wait_backoff.cpp", "BbThreads::ParseEnvIntBounded(", "/* removed */ (")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_15_video_pacing_test_missing_int_max_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "tests/test_video_pacing.cpp", "FlipVblankDivisor(60, INT_MAX)", "FlipVblankDivisor(60, 2)")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_16_gpu_vendor_missing_wave144_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "gpu/VENDOR.txt", "Wave 144", "Wave ZZZ")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_17_triage_missing_wave144_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/shadps4-triage.md", "Wave 144", "Wave ZZZ")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_18_peers_missing_wave144_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "PEERS.md", "Wave 144", "Wave ZZZ")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_19_blueprint_missing_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / MOD.BLUEPRINT_REL).unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_20_blueprint_oversized_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + ("x" * 4500), encoding="utf-8")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_21_blueprint_horizontal_rule_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n---\n", encoding="utf-8")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_22_blueprint_br_tag_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\nline<br>break\n", encoding="utf-8")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_23_blueprint_six_col_table_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n| a | b | c | d | e | f |\n", encoding="utf-8")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_24_blueprint_working_dir_leak_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n/working_dir/leak\n", encoding="utf-8")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_25_blueprint_tmp_path_leak_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n/tmp/leak\n", encoding="utf-8")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])


if __name__ == "__main__":
    unittest.main()
