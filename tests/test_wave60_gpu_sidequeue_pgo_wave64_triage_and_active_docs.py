# Teaching guide — What it does: Runs 24 unittest checks for the Wave 60 Wave 3 drift auditor.
# How it fits: Executed by ci_unittest.py and python3 -m unittest to verify zero false positives and single-mutation detection.
# What to read next: tools/check_wave60_gpu_sidequeue_pgo_wave64_triage_and_active_docs.py and docs/wave60-runtime-probe-gpu-wave64-pgo-and-triage-docs-plan.md
#
# License: GPL-2.0-only
"""Unit tests for check_wave60_gpu_sidequeue_pgo_wave64_triage_and_active_docs."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import check_wave60_gpu_sidequeue_pgo_wave64_triage_and_active_docs as mod  # noqa: E402


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    """Create a minimal converged Wave 3 fixture tree with zero findings."""
    # #967
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "void DownloadOnSideQueue() { SubmitSideQueue(); }\n"
        "void ReadBackOnFaultThread() { SubmitSideQueue(); }\n"
        "void ExecuteLanding() { SubmitSideQueue(); }\n"
        "void BufferCache::DeferGuestCopy(u64 addr) { DeferGuestCopyBatch(addr); }\n"
        "void BufferCache::UploadCopies() { if (BbToggle::Disabled(BbToggle::DeferredUploads)) return; }\n",
    )

    # #909 & #895
    _write(
        root,
        ".github/workflows/build.yml",
        "env:\n  BB_PGO_MAX_UNMATCHED=50\n"
        "steps:\n  - run: pgo/merged.profdata\n"
        "  - run: shader-preload-test && shim-boundary-test\n",
    )
    _write(
        root,
        "build.sh",
        "#!/usr/bin/env bash\n"
        "BB_PGO_MAX_UNMATCHED=50\n"
        "# pgo/merged.profdata\n"
        "shader-preload-test\n"
        "shim-boundary-test\n"
        "wave64-ballot-test\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "add_executable(shader-preload-test shader_preload_test.cpp)\n"
        "add_executable(shim-boundary-test shim_boundary_test.cpp)\n"
        "add_executable(wave64-ballot-test wave64_ballot_test.cpp)\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
        "void LowerWave64BallotPass(const Profile& profile) {\n"
        "  if (num_threads <= profile.subgroup_size) {\n"
        "    const auto shift = std::countr_zero(profile.subgroup_size);\n"
        "    const auto mask = profile.subgroup_size - 1;\n"
        "    (void)shift; (void)mask;\n"
        "  }\n"
        "}\n",
    )

    # #838
    _write(
        root,
        "docs/shadps4-triage.md",
        "BbOverlay BB_FRAME_DUMP_TRIGGER bbgpu_movie_fit_rect bbgpu_notify_resize "
        "BbStereo #4818 #5118 #5737 #5761 #5524 BB_GC_BUDGET_CAP_MB "
        "VertexInputDynamicDenied LowLatency::PrepareDevice BB_GPU_CHECKPOINTS "
        "ScaleMotionBlur bbgpu_safe_area BbShaderPreload::CacheIdentity\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "// BbOverlay active\n",
    )

    # #837
    _write(
        root,
        "gpu/shim/bbport_core_boundary.h",
        "inline constexpr const char* AllowedShimHeaders[] = {\n"
        '  "bbport_core_boundary.h",\n'
        '  "bbport_stereo.h",\n'
        '  "bbport_dlss_policy.h",\n'
        "};\n",
    )
    _write(
        root,
        "docs/shadps4-core-delta.md",
        "Boundary headers: bbport_core_boundary.h, bbport_stereo.h, bbport_dlss_policy.h.\n",
    )

    # #833
    _write(root, "docs/README.md", "See SPEC.md (Approval: pending).\n")
    _write(root, "docs/BUILDING_LINUX.md", "Build with build.sh on Uncharted-Universal.\n")
    _write(root, "docs/LINUX_BUILD.md", "Run build.sh in the repo root.\n")
    _write(root, "docs/PKG.md", "Tested by Rust crates/core pkg tests.\n")
    _write(root, "docs/maps/overview.md", "Active map for Uncharted-Universal.\n")
    _write(root, "docs/resolution.md", "Linux M21a render-size; 01.02 vs 01.00 (games::SUPPORTED).\n")

    # #832 (and #833 MODS.md checks)
    _write(
        root,
        "docs/MODS.md",
        "Status: crates/core/src/mods.rs JSON overlay. Run uncharted-universal patches --patches-dir.\n",
    )
    _write(root, "docs/ru/MODS.md", "JSON overlay status documented in docs/MODS.md.\n")
    _write(
        root,
        "docs/continue-screen.md",
        "Implemented in Slint (Stages 2.04-2.06).\n",
    )
    _write(
        root,
        "docs/keyboard-prompts.md",
        "## Keyboard prompts\nHandled in Rust pad module.\n",
    )


class TestWave60Wave3Auditor(unittest.TestCase):
    """24-test contract and single-mutation regression suite for Wave 3."""

    def test_issues_order_finding_to_dict_and_clean_tree(self) -> None:
        self.assertEqual(mod.ISSUES, (967, 909, 895, 838, 837, 833, 832))
        finding = mod.Finding(issue=967, severity="DRIFT", file="a.cpp", message="msg")
        self.assertEqual(
            finding.to_dict(),
            {"issue": 967, "severity": "DRIFT", "file": "a.cpp", "message": "msg"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(mod.audit_root(root), [])

    def test_main_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], list(mod.ISSUES))
            self.assertEqual(payload["finding_count"], 0)
            self.assertEqual(payload["findings"], [])

            _write(root, "docs/README.md", "SPEC.md is the approved spec.\n")
            buf_non_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_non_strict):
                rc_non_strict = mod.main(["--root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)
            self.assertGreaterEqual(json.loads(buf_non_strict.getvalue())["finding_count"], 1)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_main_cli_missing_files_emit_drift_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertGreater(payload["finding_count"], 0)
            self.assertTrue(
                all(f["severity"] == "DRIFT" and "missing required file:" in f["message"] for f in payload["findings"])
            )

    # --- Issue #967 (3 tests) ---
    def test_967_raw_side_queue_submit_without_device_lost(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void DownloadOnSideQueue() { side.queue.submit({}); }\n",
            )
            findings = mod.check_issue_967(root)
            self.assertTrue(any(f.issue == 967 and "eErrorDeviceLost" in f.message for f in findings))

    def test_967_three_x_timeline_submit_and_dead_defer_param(self) -> None:
        with self.subTest(case="3x_timeline"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void DownloadOnSideQueue() { TimelineSemaphoreSubmitInfo a; side.queue.submit(a); /* eErrorDeviceLost */ }\n"
                "void ReadBackOnFaultThread() { TimelineSemaphoreSubmitInfo b; side.queue.submit(b); }\n"
                "void ExecuteLanding() { TimelineSemaphoreSubmitInfo c; side.queue.submit(c); }\n",
            )
            findings = mod.check_issue_967(root)
            self.assertTrue(any(f.issue == 967 and "TimelineSemaphoreSubmitInfo" in f.message for f in findings))

        with self.subTest(case="dead_param"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void BufferCache::DeferGuestCopy(u64 addr, bool guest_part = false) {}\n",
            )
            findings = mod.check_issue_967(root)
            self.assertTrue(any(f.issue == 967 and "guest_part/gated" in f.message for f in findings))

    def test_967_duplicate_deferred_uploads_in_upload_copies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void BufferCache::UploadCopies() {\n"
                "  if (BbToggle::Disabled(BbToggle::DeferredUploads)) return;\n"
                "  if (BbToggle::Disabled(BbToggle::DeferredUploads)) return;\n"
                "}\n",
            )
            findings = mod.check_issue_967(root)
            self.assertTrue(any(f.issue == 967 and "DeferredUploads" in f.message for f in findings))

    # --- Issue #909 (3 tests) ---
    def test_909_missing_pgo_threshold_or_profdata(self) -> None:
        with self.subTest(case="threshold"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, ".github/workflows/build.yml", "pgo/merged.profdata\nshader-preload-test\nshim-boundary-test\n")
            _write(root, "build.sh", "shader-preload-test\nshim-boundary-test\nwave64-ballot-test\n")
            findings = mod.check_issue_909(root)
            self.assertTrue(any(f.issue == 909 and "BB_PGO_MAX_UNMATCHED" in f.message for f in findings))

        with self.subTest(case="profdata"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, ".github/workflows/build.yml", "BB_PGO_MAX_UNMATCHED=50\nshader-preload-test\nshim-boundary-test\n")
            _write(root, "build.sh", "shader-preload-test\nshim-boundary-test\nwave64-ballot-test\n")
            findings = mod.check_issue_909(root)
            self.assertTrue(any(f.issue == 909 and "pgo/merged.profdata" in f.message for f in findings))

    def test_909_build_sh_slice_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "build.sh",
                'for t in "${tests[@]:0:13}"; do echo "$t"; done\nshader-preload-test\nshim-boundary-test\nwave64-ballot-test\n',
            )
            findings = mod.check_issue_909(root)
            self.assertTrue(any(f.issue == 909 and "${tests[@]:0:13}" in f.message for f in findings))

    def test_909_exclude_from_all_and_missing_runner(self) -> None:
        with self.subTest(case="exclude_from_all"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "add_executable(shader-preload-test EXCLUDE_FROM_ALL t.cpp)\n"
                "add_executable(shim-boundary-test t2.cpp)\n",
            )
            findings = mod.check_issue_909(root)
            self.assertTrue(any(f.issue == 909 and "EXCLUDE_FROM_ALL" in f.message for f in findings))

        with self.subTest(case="missing_runner"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, ".github/workflows/build.yml", "BB_PGO_MAX_UNMATCHED=50\npgo/merged.profdata\n")
            findings = mod.check_issue_909(root)
            self.assertTrue(any(f.issue == 909 and "shim-boundary-test" in f.message for f in findings))

    # --- Issue #895 (3 tests) ---
    def test_895_hardcoded_num_threads_32(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
                "void f(Profile profile) { if (num_threads <= 32) { (void)profile.subgroup_size; } }\n",
            )
            findings = mod.check_issue_895(root)
            self.assertTrue(any(f.issue == 895 and "num_threads <= 32" in f.message for f in findings))

    def test_895_hardcoded_imm32_shift_and_mask(self) -> None:
        cases = (
            ("shift", "auto s = Imm32(5); auto z = profile.subgroup_size;\n", "Imm32(5)"),
            ("mask", "auto m = Imm32(31); auto z = profile.subgroup_size;\n", "Imm32(31)"),
        )
        for name, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp", content)
                findings = mod.check_issue_895(root)
                self.assertTrue(any(f.issue == 895 and kw in f.message for f in findings))

    def test_895_missing_wave64_unit_test_registration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "gpu/CMakeLists.txt", "add_executable(shader-preload-test a.cpp)\n")
            findings = mod.check_issue_895(root)
            self.assertTrue(any(f.issue == 895 and "unit test target" in f.message for f in findings))

    # --- Issue #838 (3 tests) ---
    def test_838_false_overlay_trim_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
                "// screenshot and ImGui overlay removed as a port trim\n",
            )
            findings = mod.check_issue_838(root)
            self.assertTrue(any(f.issue == 838 and "removed as a port trim" in f.message for f in findings))

    def test_838_pending_4818_or_runtime_file_c(self) -> None:
        cases = (
            ("pending", "#4818 pending upstream\n", "#4818 pending upstream"),
            ("runtime_file", "see runtime_file.c\n", "runtime_file.c"),
        )
        for name, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "docs/shadps4-triage.md", content)
                findings = mod.check_issue_838(root)
                self.assertTrue(any(f.issue == 838 and kw in f.message for f in findings))

    def test_838_missing_required_triage_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/shadps4-triage.md", "BbOverlay only.\n")
            findings = mod.check_issue_838(root)
            self.assertTrue(any(f.issue == 838 and "BbShaderPreload::CacheIdentity" in f.message for f in findings))

    # --- Issue #837 (3 tests) ---
    def test_837_missing_allowed_header_in_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/shadps4-core-delta.md", "Headers: bbport_core_boundary.h, bbport_stereo.h\n")
            findings = mod.check_issue_837(root)
            self.assertTrue(any(f.issue == 837 and "bbport_dlss_policy.h" in f.message for f in findings))

    def test_837_stale_header_in_doc_absent_from_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/shadps4-core-delta.md",
                "Headers: bbport_core_boundary.h, bbport_stereo.h, bbport_dlss_policy.h, bbport_ghost.h\n",
            )
            findings = mod.check_issue_837(root)
            self.assertTrue(any(f.issue == 837 and "bbport_ghost.h" in f.message for f in findings))

    def test_837_missing_allowed_shim_headers_initializer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "gpu/shim/bbport_core_boundary.h", "#pragma once\n")
            findings = mod.check_issue_837(root)
            self.assertTrue(any(f.issue == 837 and "AllowedShimHeaders" in f.message for f in findings))

    # --- Issue #833 (3 tests) ---
    def test_833_readme_and_pkg_drift(self) -> None:
        with self.subTest(case="readme"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/README.md", "SPEC.md is the approved spec.\n")
            findings = mod.check_issue_833(root)
            self.assertTrue(any(f.issue == 833 and "approved spec" in f.message for f in findings))

        with self.subTest(case="pkg"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/PKG.md", "Run tests/test_pkg.py.\n")
            findings = mod.check_issue_833(root)
            self.assertTrue(any(f.issue == 833 and "tests/test_pkg.py" in f.message for f in findings))

    def test_833_linux_docs_and_maps_unflagged_legacy(self) -> None:
        cases = (
            ("bl", "docs/BUILDING_LINUX.md", "git clone iannitram/uncharted_pc.git\n", "uncharted_pc.git"),
            ("lb", "docs/LINUX_BUILD.md", "cd ~/uncharted_pc\n", "uncharted_pc"),
            ("ov", "docs/maps/overview.md", "see docs/maps/loader.md\n", "docs/maps/loader.md"),
        )
        for name, rel, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, rel, content)
                findings = mod.check_issue_833(root)
                self.assertTrue(any(f.issue == 833 and kw in f.message for f in findings))

    def test_833_mods_and_resolution_drift(self) -> None:
        with self.subTest(case="mods"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/MODS.md", "The launcher now has a Mods group.\n")
            findings = mod.check_issue_833(root)
            self.assertTrue(any(f.issue == 833 and "Mods group" in f.message for f in findings))

        with self.subTest(case="resolution"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/resolution.md", "Windows only.\n")
            findings = mod.check_issue_833(root)
            self.assertTrue(any(f.issue == 833 and "M21a" in f.message for f in findings))

    # --- Issue #832 (3 tests) ---
    def test_832_mods_en_and_ru_bloodborne_drift(self) -> None:
        with self.subTest(case="en"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/MODS.md", "Use " + "CUSA" + "03173" + " " + "dvdroot_" + "ps4" + ".\n")
            findings = mod.check_issue_832(root)
            self.assertTrue(any(f.issue == 832 and ("CUSA" + "03173") in f.message for f in findings))

        with self.subTest(case="ru"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/ru/MODS.md", "bash run.sh play u1 --dump\n")
            findings = mod.check_issue_832(root)
            self.assertTrue(any(f.issue == 832 and "bash run.sh" in f.message for f in findings))

    def test_832_continue_screen_stale_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/continue-screen.md", "Still waiting for the owner's 'approved' on #288.\n")
            findings = mod.check_issue_832(root)
            self.assertTrue(any(f.issue == 832 and "#288" in f.message for f in findings))

    def test_832_keyboard_prompts_legacy_and_empty_section(self) -> None:
        with self.subTest(case="runtime_pad"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/keyboard-prompts.md", "See runtime_pad.c for Tk keysym.\n")
            findings = mod.check_issue_832(root)
            self.assertTrue(any(f.issue == 832 and "runtime_pad.c" in f.message for f in findings))

        with self.subTest(case="empty_heading"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/keyboard-prompts.md", "## Steam Deck buttons (Linux fork)\n\n")
            findings = mod.check_issue_832(root)
            self.assertTrue(any(f.issue == 832 and "Steam Deck buttons" in f.message for f in findings))


if __name__ == "__main__":
    unittest.main()
