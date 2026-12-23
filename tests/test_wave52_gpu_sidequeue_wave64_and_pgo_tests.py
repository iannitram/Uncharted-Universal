# Teaching guide — What it does: Verifies the Wave 5 GPU SideQueue, Wave64 16-lane parameterization, and build.sh PGO/test checker.
# How it fits: Wave Train 22 / Wave 52 / issues #967, #895, #909 / GPL-2.0-only unittest suite.
# What to read next: tools/check_wave52_gpu_sidequeue_wave64_and_pgo_tests.py and docs/wave52-apple-recomp-ios-staging-and-wave64-plan.md.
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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave52_gpu_sidequeue_wave64_and_pgo_tests.py"

_SPEC = importlib.util.spec_from_file_location("check_wave52_gpu_sidequeue_wave64_and_pgo_tests", CHECKER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
checker = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = checker
_SPEC.loader.exec_module(checker)


def _write_file(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    _write_file(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        """
void DownloadOnSideQueue() {
    SubmitAndWaitSideQueue(side_queue);
}
void DeferGuestCopyBatch() {}
void UploadCopies() {
    if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {
        DeferGuestCopyBatch();
    }
}
""",
    )
    _write_file(
        root,
        "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
        """
void LowerWave64BallotPass(uint32_t num_threads, uint32_t subgroup_size) {
    if (num_threads <= subgroup_size) {
        return;
    }
    const uint32_t lane_shift = static_cast<uint32_t>(std::countr_zero(subgroup_size));
    const uint32_t lane_mask = subgroup_size - 1;
    const uint32_t words_per_wave64 = 64 / subgroup_size;
    (void)lane_shift;
    (void)lane_mask;
    (void)words_per_wave64;
}
""",
    )
    _write_file(
        root,
        "gpu/CMakeLists.txt",
        """
add_executable(tiny-readback-test tests/tiny_readback.cpp)
add_executable(vram-probation-test tests/vram_probation.cpp)
add_executable(shader-preload-test tests/shader_preload.cpp)
add_executable(shim-boundary-test tests/shim_boundary.cpp)
""",
    )
    _write_file(
        root,
        "build.sh",
        """
#!/usr/bin/env bash
BB_PGO_MAX_UNMATCHED="${BB_PGO_MAX_UNMATCHED:-5}"
tests=(
  tiny-readback-test
  vram-probation-test
  shader-preload-test
  shim-boundary-test
)
for t in "${tests[@]}"; do
  "./build/$t"
done
""",
    )


def _all_codes(report: dict) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


class TestWave52GpuSidequeueWave64AndPgoTests(unittest.TestCase):
    def test_checker_metadata_and_no_forbidden_license_token(self) -> None:
        self.assertEqual(checker.SCHEMA_VERSION, 1)
        self.assertEqual(checker.WAVE, 52)
        self.assertEqual(checker.ISSUES, [967, 895, 909])
        self.assertEqual(checker.CHECKER_ISSUES, checker.ISSUES)
        forbidden = "GPL-" + "3.0"
        self.assertNotIn(forbidden, CHECKER_PATH.read_text(encoding="utf-8"))

    def test_compute_wave64_subgroup_params_valid_sizes(self) -> None:
        self.assertEqual(
            checker.compute_wave64_subgroup_params(16),
            {"subgroup_size": 16, "lane_shift": 4, "lane_mask": 15, "words_per_wave64": 4},
        )
        self.assertEqual(
            checker.compute_wave64_subgroup_params(32),
            {"subgroup_size": 32, "lane_shift": 5, "lane_mask": 31, "words_per_wave64": 2},
        )
        self.assertEqual(
            checker.compute_wave64_subgroup_params(64),
            {"subgroup_size": 64, "lane_shift": 6, "lane_mask": 63, "words_per_wave64": 1},
        )

    def test_compute_wave64_subgroup_params_rejects_invalid_sizes(self) -> None:
        for bad in (0, 8, 24, 48, 128):
            with self.assertRaises(ValueError):
                checker.compute_wave64_subgroup_params(bad)

    def test_find_skipped_build_sh_gpu_tests_detects_slice_and_missing_cmake_targets(self) -> None:
        build_sh = """
tests=(
  t1 t2 t3 t4 t5 t6 t7 t8 t9 t10 t11 t12 t13
  tiny-readback-test
  vram-probation-test
  u2-stall-guards-test
  runtime-resize-test
  movie-scaling-test
)
for t in "${tests[@]:0:13}"; do
  "./build/$t"
done
"""
        cmake = """
add_executable(shader-preload-test a.cpp)
add_executable(shim-boundary-test b.cpp)
add_executable(tiny-readback-test c.cpp)
"""
        info = checker.find_skipped_build_sh_gpu_tests(build_sh, cmake)
        for skipped in (
            "tiny-readback-test",
            "vram-probation-test",
            "u2-stall-guards-test",
            "runtime-resize-test",
            "movie-scaling-test",
        ):
            self.assertIn(skipped, info["skipped_by_slice"])
        self.assertEqual(info["missing_from_build_sh"], ["shader-preload-test", "shim-boundary-test"])

    def test_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            report = checker.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["wave"], 52)
            self.assertEqual(report["issues"], [967, 895, 909])

    def test_issue_967_sidequeue_and_upload_dedup_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                """
void DownloadOnSideQueue() {
    side_queue.submit(cmd);
    side_queue.waitIdle();
}
void DeferGuestCopy(bool guest_part = false, bool gated = false) {}
void DeferGuestCopyBatch() {}
void UploadCopies() {
    if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {
        DeferGuestCopyBatch();
    }
    if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {
        DeferGuestCopy();
    }
}
""",
            )
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("SIDEQUEUE_DOWNLOAD_MISSING_DEVICE_LOST", codes)
            self.assertIn("DEFER_GUEST_COPY_DEAD_FLAGS_DUPLICATION", codes)
            self.assertIn("UPLOAD_COPIES_DUPLICATE_DEFERRED_TOGGLE", codes)

    def test_issue_895_wave64_hardcoded_32lane_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
                """
void LowerWave64BallotPass(uint32_t num_threads) {
    if (num_threads <= 32) {
        return;
    }
    auto word = ir.ShiftRightLogical32(lane, ir.Imm32(5));
    auto bit = ir.BitwiseAnd(lane, ir.Imm32(31));
    (void)word;
    (void)bit;
}
""",
            )
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("WAVE64_HARDCODED_32LANE_EARLY_RETURN", codes)
            self.assertIn("WAVE64_HARDCODED_SHIFT5_MASK31", codes)

    def test_issue_909_build_sh_slice_missing_cmake_and_pgo_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            _write_file(
                root,
                "build.sh",
                """
#!/usr/bin/env bash
tests=(
  t1 t2 t3 t4 t5 t6 t7 t8 t9 t10 t11 t12 t13
  tiny-readback-test
  vram-probation-test
)
for t in "${tests[@]:0:13}"; do
  "./build/$t"
done
""",
            )
            codes = _all_codes(checker.audit_repo(root))
            self.assertIn("BUILD_SH_PARTIAL_GPU_TEST_SLICE", codes)
            self.assertIn("BUILD_SH_MISSING_CMAKE_GPU_TESTS", codes)
            self.assertIn("BUILD_SH_MISSING_PGO_UNMATCHED_GUARD", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)

            buf_clean = io.StringIO()
            with contextlib.redirect_stdout(buf_clean):
                rc_clean = checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_clean, 0)
            self.assertTrue(json.loads(buf_clean.getvalue())["ok"])

            _write_file(root, "build.sh", "#!/usr/bin/env bash\ntests=()\n")
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_nonstrict = checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_nonstrict, 0)
            self.assertFalse(json.loads(buf_fail.getvalue())["ok"])

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
