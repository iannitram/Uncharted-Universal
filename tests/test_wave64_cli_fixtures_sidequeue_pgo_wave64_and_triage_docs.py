# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_AUDITOR_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave64_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py"
)
_SPEC = importlib.util.spec_from_file_location("wave64_w4_auditor", _AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "crates/cli/tests/common/mod.rs",
        "pub struct TempDir {}\npub fn sfo() {}\npub fn make_dump() {}\n",
    )
    _write(
        root,
        "crates/cli/tests/cli.rs",
        "mod common;\nfn test_prepare() { let code = 0; assert_eq!(code, 0); }\n",
    )
    _write(
        root,
        "crates/cli/tests/hub_loopback.rs",
        "mod common;\nfn test_hub() { let code = 0; assert_eq!(code, 0); }\n",
    )
    _write(
        root,
        "crates/cli/src/setup.rs",
        "pub fn setup() { let code = 0; assert_eq!(code, 0); }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        (
            "bool SubmitAndWaitSideQueue() { return res != vk::Result::eErrorDeviceLost; }\n"
            "void DownloadOnSideQueue() { SubmitAndWaitSideQueue(); }\n"
            "void DeferGuestCopy() {}\n"
            "void DeferGuestCopyBatch() { DeferGuestCopy(); }\n"
            "void UploadCopies() { if (BbToggle::DeferredUploads) {} }\n"
        ),
    )
    _write(
        root,
        ".github/workflows/build.yml",
        "env:\n  BB_PGO_MAX_UNMATCHED: '12'\n",
    )
    _write(
        root,
        "packaging/linux/build.sh",
        (
            "#!/usr/bin/env bash\n"
            'tests=("shader-preload-test" "shim-boundary-test")\n'
            'for t in "${tests[@]}"; do "$t"; done\n'
        ),
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir_passes/lower_wave64_pass.cpp",
        (
            "void LowerWave64BallotPass(const Profile& profile) {\n"
            "  if (profile.subgroup_size == 16) {\n"
            "    auto shift = ir.Imm32(4);\n"
            "    auto mask = lane & 15;\n"
            "  }\n"
            "}\n"
        ),
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        (
            "# Triage\n"
            "- vk_presenter ships BbOverlay, DumpRaw, M21 fit/resize, BbStereo.\n"
            "- #4818 landed alongside #5118, #5524, #5737, #5761.\n"
            "- vk_instance.cpp is tracked here.\n"
        ),
    )
    _write(
        root,
        "docs/shadps4-core-delta.md",
        (
            "# Core Delta\n"
            "## AllowedShimHeaders\n"
            "- bbport_stereo.h\n"
            "- bbport_dlss_policy.h\n"
            "- bbport_core_boundary.h\n"
        ),
    )
    _write(
        root,
        "tests/test_shim_boundary.cpp",
        (
            'const char* AllowedShimHeaders[] = {\n'
            '  "bbport_stereo.h",\n'
            '  "bbport_dlss_policy.h",\n'
            '  "bbport_core_boundary.h",\n'
            "};\n"
        ),
    )
    _write(
        root,
        "docs/README.md",
        "# Docs\n- SPEC.md is pending re-approval.\n",
    )
    _write(root, "docs/BUILDING_LINUX.md", "# Building on Linux\nUse cargo build.\n")
    _write(root, "docs/LINUX_BUILD.md", "# Linux Build\nUse packaging/linux/build.sh.\n")
    _write(root, "docs/PKG.md", "# PKG\nRust crate tests validate PKG parsing.\n")
    _write(root, "docs/maps/overview.md", "# Overview\nUses crates/runtime/src/.\n")
    _write(root, "docs/resolution.md", "# Resolution\nM21a works cross-platform.\n")


class TestWave64Wave4Auditor(unittest.TestCase):
    def test_baseline_clean_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.audit_repo(root), [])
            report = _MOD.build_report(root)
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)

    def test_932_flags_duplicate_local_tempdir_and_sfo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/cli/tests/cli.rs", "struct TempDir {}\nfn sfo() {}\n")
            findings = _MOD.check_issue_932(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_932_flags_stub_exit_code_three_assertion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/cli/tests/cli.rs",
                "fn test_prepare() { assert!(matches!(code, 0 | 3)); }\n",
            )
            findings = _MOD.check_issue_932(root)
            self.assertTrue(any("exit code 3" in f.message for f in findings))

    def test_932_passes_with_shared_common_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_932(root), [])

    def test_967_flags_missing_device_lost_and_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void DownloadOnSideQueue() { queue.wait(); }\n",
            )
            findings = _MOD.check_issue_967(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_967_flags_dead_branch_and_redundant_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                (
                    "bool SubmitAndWaitSideQueue() { return res != vk::Result::eErrorDeviceLost; }\n"
                    "void DownloadOnSideQueue() { SubmitAndWaitSideQueue(); }\n"
                    "void DeferGuestCopyBatch() { bool guest_part = false; bool gated = false; }\n"
                    "void UploadCopies() { if (BbToggle::DeferredUploads) { if (BbToggle::DeferredUploads) {} } }\n"
                ),
            )
            findings = _MOD.check_issue_967(root)
            self.assertGreaterEqual(len(findings), 3)

    def test_967_passes_with_unified_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_967(root), [])

    def test_909_flags_missing_pgo_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, ".github/workflows/build.yml", "env:\n  FOO: bar\n")
            findings = _MOD.check_issue_909(root)
            self.assertTrue(any("BB_PGO_MAX_UNMATCHED" in f.message for f in findings))

    def test_909_flags_truncated_tests_slice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "packaging/linux/build.sh",
                'for t in "${tests[@]:0:13}"; do "$t"; done\n',
            )
            findings = _MOD.check_issue_909(root)
            self.assertTrue(any("Truncated" in f.message for f in findings))

    def test_909_accepts_unblock_patch_doc_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            (root / ".github/workflows/build.yml").unlink()
            _write(
                root,
                "docs/ci-workflows-unblock-patch.md",
                "BB_PGO_MAX_UNMATCHED=15\n",
            )
            self.assertEqual(_MOD.check_issue_909(root), [])

    def test_895_flags_hardcoded_32_lane_assumption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/ir_passes/lower_wave64_pass.cpp",
                "if (num_threads <= 32) { auto s = ir.Imm32(5); auto m = lane & 31; }\n",
            )
            findings = _MOD.check_issue_895(root)
            self.assertGreaterEqual(len(findings), 3)

    def test_895_flags_missing_16_lane_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/ir_passes/lower_wave64_pass.cpp",
                "void Lower(const Profile& profile) { auto s = profile.subgroup_size; }\n",
            )
            findings = _MOD.check_issue_895(root)
            self.assertTrue(any("16-lane" in f.message for f in findings))

    def test_895_passes_with_16_lane_subgroup_lowering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_895(root), [])

    def test_838_flags_false_no_overlay_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/shadps4-triage.md",
                "vk_presenter has no overlay and no screenshot. BbOverlay DumpRaw vk_instance.cpp\n",
            )
            findings = _MOD.check_issue_838(root)
            self.assertTrue(any("vk_presenter" in f.message for f in findings))

    def test_838_flags_pending_4818_and_runtime_file_c(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/shadps4-triage.md",
                "BbOverlay DumpRaw vk_instance.cpp\n#4818 is pending.\nSee runtime_file.c.\n",
            )
            findings = _MOD.check_issue_838(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_838_passes_with_synced_triage_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_838(root), [])

    def test_837_flags_missing_header_in_core_delta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/shadps4-core-delta.md",
                "AllowedShimHeaders:\n- bbport_stereo.h\n",
            )
            findings = _MOD.check_issue_837(root)
            self.assertEqual(len(findings), 2)

    def test_837_flags_missing_header_in_boundary_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "tests/test_shim_boundary.cpp",
                'const char* AllowedShimHeaders[] = {"bbport_stereo.h", "bbport_dlss_policy.h"};\n',
            )
            findings = _MOD.check_issue_837(root)
            self.assertTrue(any("bbport_core_boundary.h" in f.message for f in findings))

    def test_837_passes_when_allowlist_in_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_837(root), [])

    def test_833_flags_approved_spec_and_retired_binary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/README.md", "SPEC.md is approved.\n")
            _write(root, "docs/BUILDING_LINUX.md", "Run uncharted_pc and bb-probe.\n")
            findings = _MOD.check_issue_833(root)
            self.assertGreaterEqual(len(findings), 3)

    def test_833_flags_deleted_pkg_test_and_stale_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/PKG.md", "Run test_pkg.py.\n")
            _write(root, "docs/maps/overview.md", "See src/runtime_file.c.\n")
            _write(root, "docs/resolution.md", "M21a is Windows-only on patch 01.02.\n")
            findings = _MOD.check_issue_833(root)
            self.assertEqual(len(findings), 4)

    def test_833_passes_with_cleaned_active_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_833(root), [])

    def test_cli_json_output_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], 64)
            self.assertEqual(payload["issues"], list(_MOD.ISSUES))
            self.assertTrue(payload["clean"])

    def test_cli_strict_exit_code_and_issues_tuple(self) -> None:
        self.assertEqual(_MOD.ISSUES, (932, 967, 909, 895, 838, 837, 833))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                (
                    "bool SubmitAndWaitSideQueue() { return res != vk::Result::eErrorDeviceLost; }\n"
                    "void DownloadOnSideQueue() { SubmitAndWaitSideQueue(); }\n"
                    "void DeferGuestCopyBatch() { bool guest_part = false; DeferGuestCopy(); }\n"
                    "void UploadCopies() { if (BbToggle::DeferredUploads) {} }\n"
                ),
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_default = _MOD.main(["--root", str(root)])
            self.assertEqual(rc_default, 0)
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_strict = _MOD.main(["--root", str(root), "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
