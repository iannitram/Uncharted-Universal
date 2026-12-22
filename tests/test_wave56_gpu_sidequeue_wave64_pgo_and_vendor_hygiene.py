# Teaching guide — What it does: Verifies Wave 56 Wave 3 GPU SideQueue, Wave64 16-lane, PGO/GPU tests, shadowed log.h, sirit OpNClamp, bbport markers, and AllowedShimHeaders auditor.
# How it fits: Pure stdlib unittest suite for tools/check_wave56_gpu_sidequeue_wave64_pgo_and_vendor_hygiene.py under GPL-2.0-only with zero external process calls.
# What to read next: tools/check_wave56_gpu_sidequeue_wave64_pgo_and_vendor_hygiene.py and docs/wave56-runtime-convergence-and-gpu-wave64-pgo-plan.md.
"""Unit tests for Wave 56 Wave 3 auditor (issues #967, #895, #909, #842, #845, #843, #837)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave56_gpu_sidequeue_wave64_pgo_and_vendor_hygiene.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave56-runtime-convergence-and-gpu-wave64-pgo-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_FORBIDDEN_TITLE_RE = re.compile("CUSA" + r"\d{5}")
_FORBIDDEN_DVDROOT = "dvdroot" + "_ps4"
_FORBIDDEN_PROC = "sub" + "process"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave56_gpu_sidequeue_wave64_pgo_and_vendor_hygiene",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


def _populate_clean_repo(root: Path, mod) -> None:
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "void DownloadOnSideQueue() { SubmitAndWaitSideQueue(side); }\n"
        "void ReadBackOnFaultThread() { SubmitAndWaitSideQueue(side); }\n"
        "void ExecuteLanding() { SubmitAndWaitSideQueue(side); }\n"
        "void DeferGuestCopy() { DeferGuestCopyBatch(); }\n"
        "void UploadCopies() { if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {} }\n",
    )
    _write(
        root,
        mod.WAVE64_CANONICAL_PATH,
        "void LowerWave64BallotPass() { auto shift = std::countr_zero(profile.subgroup_size); }\n",
    )
    _write(
        root,
        "build.sh",
        "#!/usr/bin/env bash\n"
        "# BB_PGO_MAX_UNMATCHED=5\n"
        "# pgo/merged.profdata\n"
        "# test_android_vulkan_loader.cpp test_save_relay_bridge.cpp test_save_relay_real.cpp\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "add_executable(shader-preload-test a.cpp)\n"
        "add_executable(shim-boundary-test b.cpp)\n",
    )
    _write(root, "docs/ci-workflows-unblock-patch.md", "# CI unblock patch\n")
    _write(root, "gpu/shadps4/common/logging/log.h", "// upstream log.h\n")
    _write(root, "gpu/shim/common/logging/log.h", "// bbport: shadow log header\n")
    _write(
        root,
        "gpu/third_party/sirit/include/sirit/sirit.h",
        "// bbport: OpNClamp declaration (5bdb6e6c)\nvoid OpNClamp();\n",
    )
    _write(
        root,
        "gpu/third_party/sirit/src/instructions/extension.cpp",
        "// bbport: GLSLstd450NClamp definition (5bdb6e6c)\nvoid GLSLstd450NClamp() {}\n",
    )
    for rel in mod.MODIFIED_SHADPS4_FILES:
        _write(root, rel, "// bbport: local modification\n")
    catalog = "\n".join(
        [
            "common/logging/log.h",
            "OpNClamp 5bdb6e6c",
            *mod.MODIFIED_SHADPS4_FILES,
        ]
    )
    _write(root, "docs/shadps4-triage.md", catalog + "\n")
    _write(root, "gpu/VENDOR.txt", catalog + "\n")
    _write(
        root,
        "gpu/shim/bbport_core_boundary.h",
        'constexpr const char* AllowedShimHeaders[] = {\n'
        '    "bbport_stereo.h",\n'
        '    "bbport_dlss_policy.h",\n'
        '    "bbport_core_boundary.h",\n'
        '};\n',
    )
    _write(
        root,
        "docs/shadps4-core-delta.md",
        "- bbport_stereo.h\n- bbport_dlss_policy.h\n- bbport_core_boundary.h\n",
    )


class TestWave56GpuSidequeueWave64PgoChecker(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(argv)
        return rc, buf.getvalue()

    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 56)
        self.assertEqual(self.mod.ISSUES, [967, 895, 909, 842, 845, 843, 837])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)
        for path in (CHECKER_PATH, Path(__file__), PLAN_DOC_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
            self.assertIsNone(_FORBIDDEN_TITLE_RE.search(text))
            self.assertNotIn(_FORBIDDEN_DVDROOT, text)
        for path in (CHECKER_PATH, Path(__file__)):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_PROC, text)
            lines = text.splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))

    def test_live_repo_non_strict_report_exits_zero(self) -> None:
        self.assertTrue(CHECKER_PATH.is_file())
        self.assertTrue(PLAN_DOC_PATH.is_file())
        rc, out = self._run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["wave"], 56)
        self.assertEqual(payload["issues"], [967, 895, 909, 842, 845, 843, 837])

    def test_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            rc, out = self._run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["total_findings"], 0)

    def test_empty_repo_non_strict_exits_zero_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc_non_strict, out = self._run_cli(["--repo-root", tmp, "--json"])
            self.assertEqual(rc_non_strict, 0)
            self.assertFalse(json.loads(out)["passed"])
            rc_strict, _ = self._run_cli(["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_sidequeue_duplicated_submit_and_missing_devicelost(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void DownloadOnSideQueue() { q.submit(); dev.waitForFences(); }\n"
                "void ReadBackOnFaultThread() { q.submit(); dev.waitForFences(); }\n"
                "void DeferGuestCopy() { setup(); }\n",
            )
            res = self.mod.audit_buffer_cache_sidequeue(root)
            codes = _codes(res)
            self.assertIn("SIDEQUEUE_DUPLICATED_SUBMIT_WAIT", codes)
            self.assertIn("SIDEQUEUE_MISSING_DEVICELOST", codes)
            self.assertIn("SIDEQUEUE_DEFER_NOT_DELEGATED", codes)

    def test_sidequeue_dead_bool_param_and_redundant_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void DeferGuestCopy(bool guest_part=false) { DeferGuestCopyBatch(); }\n"
                "void UploadCopies() {\n"
                "  if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {}\n"
                "  if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {}\n"
                "}\n",
            )
            res = self.mod.audit_buffer_cache_sidequeue(root)
            codes = _codes(res)
            self.assertIn("SIDEQUEUE_DEAD_BOOL_PARAM", codes)
            self.assertIn("SIDEQUEUE_REDUNDANT_TOGGLE_CHECK", codes)

    def test_sidequeue_direct_devicelost_check_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void DownloadOnSideQueue() { if (r == vk::Result::eErrorDeviceLost) Vulkan::DeviceLost(side.device); }\n"
                "void DeferGuestCopy() { DeferGuestCopyBatch(); }\n"
                "void UploadCopies() { if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {} }\n",
            )
            res = self.mod.audit_buffer_cache_sidequeue(root)
            self.assertTrue(res["ok"])

    def test_wave64_hardcoded_32_lanes_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(
                root,
                self.mod.WAVE64_CANONICAL_PATH,
                "void LowerWave64BallotPass() { if (num_threads <= 32) { x = lane >> 5; y = lane & 31; } }\n",
            )
            res = self.mod.audit_wave64_ballot_pass(root)
            codes = _codes(res)
            self.assertIn("WAVE64_HARDCODED_32_LANES", codes)
            self.assertIn("WAVE64_MISSING_DYNAMIC_SUBGROUP_SIZE", codes)

    def test_wave64_fallback_path_supported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            (root / self.mod.WAVE64_CANONICAL_PATH).unlink()
            fallback = self.mod.WAVE64_FALLBACK_PATHS[0]
            _write(root, fallback, "void f() { auto n = profile.subgroup_size; }\n")
            res = self.mod.audit_wave64_ballot_pass(root)
            self.assertTrue(res["ok"])
            self.assertEqual(res["details"]["resolved_path"], fallback)

    def test_pgo_sliced_tests_and_missing_budget_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "build.sh", 'for t in "${tests[@]:0:13}"; do $t; done\n')
            res = self.mod.audit_pgo_and_gpu_tests(root)
            codes = _codes(res)
            self.assertIn("PGO_BUILD_SH_SLICED_TESTS", codes)
            self.assertIn("PGO_MISSING_MAX_UNMATCHED_BUDGET", codes)
            self.assertIn("PGO_MISSING_PROFDATA_FRESHNESS", codes)
            self.assertIn("PGO_MISSING_ANDROID_CPP_TESTS", codes)

    def test_pgo_exclude_from_all_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "add_executable(shader-preload-test EXCLUDE_FROM_ALL a.cpp)\n"
                "add_executable(shim-boundary-test EXCLUDE_FROM_ALL b.cpp)\n",
            )
            res = self.mod.audit_pgo_and_gpu_tests(root)
            self.assertEqual(res["finding_count"], 2)
            self.assertIn("PGO_TEST_EXCLUDE_FROM_ALL", _codes(res))

    def test_shadowed_log_h_unguarded_spdlog_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "gpu/shadps4/common/logging/log.h", "#include <spdlog/spdlog.h>\n")
            _write(root, "gpu/shim/common/logging/log.h", "// no marker\n")
            res = self.mod.audit_shadowed_log_h(root)
            codes = _codes(res)
            self.assertIn("LOG_UNGUARDED_SPDLOG_REWRITE", codes)
            self.assertIn("LOG_SHIM_MISSING_BBPORT_MARKER", codes)

    def test_shadowed_log_h_missing_docs_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "docs/shadps4-triage.md", "# empty\n")
            _write(root, "gpu/VENDOR.txt", "# empty\n")
            res = self.mod.audit_shadowed_log_h(root)
            codes = _codes(res)
            self.assertIn("LOG_MISSING_TRIAGE_ENTRY", codes)
            self.assertIn("LOG_MISSING_VENDOR_ENTRY", codes)

    def test_sirit_opnclamp_missing_markers_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "gpu/third_party/sirit/include/sirit/sirit.h", "void OpNClamp();\n")
            _write(root, "gpu/third_party/sirit/src/instructions/extension.cpp", "void GLSLstd450NClamp() {}\n")
            _write(root, "gpu/VENDOR.txt", "common/logging/log.h\n")
            _write(root, "docs/shadps4-triage.md", "common/logging/log.h\n")
            res = self.mod.audit_sirit_opnclamp(root)
            codes = _codes(res)
            self.assertIn("SIRIT_HDR_MISSING_BBPORT_MARKER", codes)
            self.assertIn("SIRIT_SRC_MISSING_BBPORT_MARKER", codes)
            self.assertIn("SIRIT_MISSING_VENDOR_ENTRY", codes)
            self.assertIn("SIRIT_MISSING_TRIAGE_ENTRY", codes)

    def test_modified_shadps4_missing_bbport_marker_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            target = "gpu/shadps4/video_core/amdgpu/pm4_cmds.h"
            _write(root, target, "// unmarked local edit\n")
            res = self.mod.audit_modified_shadps4_markers(root)
            self.assertFalse(res["ok"])
            self.assertIn("MARKERS_MISSING_BBPORT", _codes(res))

    def test_modified_shadps4_missing_doc_catalog_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "docs/shadps4-triage.md", "# empty\n")
            _write(root, "gpu/VENDOR.txt", "# empty\n")
            res = self.mod.audit_modified_shadps4_markers(root)
            codes = _codes(res)
            self.assertIn("MARKERS_MISSING_IN_TRIAGE", codes)
            self.assertIn("MARKERS_MISSING_IN_VENDOR", codes)

    def test_core_delta_missing_boundary_header_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(
                root,
                "gpu/shim/bbport_core_boundary.h",
                'constexpr const char* AllowedShimHeaders[] = {\n'
                '    "bbport_stereo.h",\n'
                '    "bbport_dlss_policy.h",\n'
                '    "bbport_core_boundary.h",\n'
                '    "bbport_extra_guard.h",\n'
                '};\n',
            )
            _write(root, "docs/shadps4-core-delta.md", "- bbport_stereo.h\n- bbport_core_boundary.h\n")
            res = self.mod.audit_core_delta_boundary_headers(root)
            self.assertFalse(res["ok"])
            self.assertEqual(res["finding_count"], 2)
            self.assertIn("BOUNDARY_HEADER_MISSING_FROM_DOC", _codes(res))

    def test_core_delta_missing_allowed_list_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "gpu/shim/bbport_core_boundary.h", "// empty header\n")
            res = self.mod.audit_core_delta_boundary_headers(root)
            self.assertIn("BOUNDARY_MISSING_ALLOWED_LIST", _codes(res))

    def test_strict_cli_fails_when_any_check_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root, self.mod)
            _write(root, "docs/shadps4-core-delta.md", "# empty\n")
            rc, out = self._run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(out)
            self.assertFalse(payload["passed"])
            self.assertGreaterEqual(payload["total_findings"], 1)


if __name__ == "__main__":
    unittest.main()
