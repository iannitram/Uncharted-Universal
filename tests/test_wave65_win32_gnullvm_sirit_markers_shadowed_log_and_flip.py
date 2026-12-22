# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave65_win32_gnullvm_sirit_markers_shadowed_log_and_flip.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "check_wave65_win32_gnullvm_sirit_markers_shadowed_log_and_flip",
    _AUDITOR_PATH,
)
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
        "packaging/windows/package.sh",
        "#!/usr/bin/env bash\n"
        "cargo build --release --target x86_64-pc-windows-gnullvm\n"
        "python3 packaging/rust_licences.py --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        "#!/usr/bin/env bash\n"
        "# builds uncharted-app.exe and uncharted-universal.exe\n"
        "cargo build --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        "SPEC.md",
        "# Spec\nWindows target: x86_64-pc-windows-gnullvm confirmed.\n",
    )
    _write(
        root,
        "gpu/third_party/sirit/include/sirit/sirit.h",
        "#pragma once\n// bbport: #5257 (5bdb6e6c)\nId OpNClamp(Id min_val, Id max_val);\n",
    )
    _write(
        root,
        "gpu/third_party/sirit/src/instructions/extension.cpp",
        "// bbport: #5257 (5bdb6e6c)\n// GLSLstd450NClamp\n",
    )
    _write(
        root,
        "gpu/VENDOR.txt",
        "sirit: local OpNClamp patch #5257 (5bdb6e6c)\n"
        "common/serdes.h\n"
        "common/slot_vector.h\n"
        "common/lru_cache.h\n"
        "common/logging/log.h (shadowed by gpu/shim/common/logging/log.h)\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "# shadPS4 Triage\n"
        "sirit: local OpNClamp patch #5257 (5bdb6e6c)\n"
        "- scene_resolution.h\n"
        "- taa_sharpen.comp\n"
        "- sampler.cpp\n"
        "- serdes.h\n"
        "- slot_vector.h\n"
        "- lru_cache.h\n"
        "- logging/log.h (shadowed by gpu/shim/common/logging/log.h)\n",
    )
    _write(
        root,
        "docs/code-map.md",
        "# Code Map\n- gpu/third_party/sirit: OpNClamp #5257 (5bdb6e6c)\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        "#pragma once\n// bbport: scene resolution active_width display_width crop vs pitch\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        "// bbport: taa sharpen shader\nvoid main() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
        "// bbport: IsRecordingDeferred ReserveRecordData RecordData\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
        "#pragma once\n// bbport: TestValue\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/sampler.h",
        "#pragma once\n// bbport: extra_lod_bias\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/sampler.cpp",
        "// bbport: extra_lod_bias U2 Radeon 780M guard\n",
    )
    _write(
        root,
        "gpu/shim/common/logging/log.h",
        "#pragma once\n// shim logger override without external logging dependency\n",
    )
    _write(
        root,
        "gpu/shadps4/common/logging/log.h",
        "#pragma once\n// bbport: shadowed by gpu/shim/common/logging/log.h\n",
    )
    _write(
        root,
        "gpu/shadps4/common/serdes.h",
        "#pragma once\n// bbport: Remaining CanRead TryRead\n",
    )
    _write(
        root,
        "gpu/shadps4/common/slot_vector.h",
        "#pragma once\n// bbport: SlotVectorReservePages\n",
    )
    _write(
        root,
        "gpu/shadps4/common/lru_cache.h",
        "#pragma once\n// bbport: invoke_result_t\n",
    )
    _write(
        root,
        "docs/apple/metal-renderer-inventory.md",
        "# Inventory\n- serdes.h: 210 lines\n- slot_vector.h: 340 lines\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/landing_gate.h",
        "#pragma once\nstruct LandingGate { static bool Active(); int recording_mutex; };\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "void SignalFlip() { if (LandingGate::Active()) { EnqueueFlipOnGpuThread(); } }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
        "void SubmitExecution() { AssertOwnerThread(); current_cmdbuf.end(); }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "void PrepareFrame() { /* recording_mutex */ draw_scheduler.Flush(); "
        "int row_pitch = 1840; int client_width = 1835; }\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "// crop 1920x1088 macroblock decode to 1920x1080 active_height\n",
    )


class TestWave65Wave4Auditor(unittest.TestCase):
    def test_baseline_clean_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.audit_repo(root), [])
            report = _MOD.build_report(root)
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)

    def test_issue_641_flags_msvc_rustflags_and_host_triple(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "packaging/windows/package.sh",
                "CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS='-C foo'\n"
                "python3 packaging/rust_licences.py --target x86_64-pc-windows-msvc\n",
            )
            findings = _MOD.check_issue_641(root)
            self.assertTrue(any("gnullvm" in f.message for f in findings))
            self.assertTrue(any("MSVC" in f.message for f in findings))

    def test_issue_641_flags_spec_or_msvc_ambiguity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "SPEC.md",
                "Target: x86_64-pc-windows-gnullvm or MSVC.\n",
            )
            findings = _MOD.check_issue_641(root)
            self.assertTrue(any("or MSVC" in f.message for f in findings))

    def test_issue_641_clean_when_gnullvm_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_641(root), [])

    def test_issue_845_flags_missing_bbport_marker_in_sirit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/third_party/sirit/include/sirit/sirit.h",
                "#pragma once\nId OpNClamp(Id min_val, Id max_val);\n",
            )
            findings = _MOD.check_issue_845(root)
            self.assertTrue(any("bbport:" in f.message for f in findings))

    def test_issue_845_flags_missing_sirit_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "gpu/VENDOR.txt", "no vendor entry\n")
            findings = _MOD.check_issue_845(root)
            self.assertTrue(any(f.file == "gpu/VENDOR.txt" for f in findings))

    def test_issue_845_clean_with_markers_and_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_845(root), [])

    def test_issue_843_flags_missing_bbport_in_local_shader_and_pm4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
                "void main() {}\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
                "#pragma once\n// TestValue\n",
            )
            findings = _MOD.check_issue_843(root)
            files = {f.file for f in findings}
            self.assertIn("gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", files)
            self.assertIn("gpu/shadps4/video_core/amdgpu/pm4_cmds.h", files)

    def test_issue_843_flags_triage_missing_sampler_cpp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/shadps4-triage.md",
                "scene_resolution.h\ntaa_sharpen.comp\n",
            )
            findings = _MOD.check_issue_843(root)
            self.assertTrue(any("sampler.cpp" in f.message for f in findings))

    def test_issue_843_clean_when_all_marked_and_listed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_843(root), [])

    def test_issue_842_flags_drift_with_unconfigured_spdlog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/common/logging/log.h",
                "#include <spdlog/spdlog.h>\n// Common::Log::basename class_arg\n",
            )
            findings = _MOD.check_issue_842(root)
            self.assertTrue(any("spdlog" in f.message for f in findings))

    def test_issue_842_flags_shim_including_spdlog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shim/common/logging/log.h",
                "#include <spdlog/fmt/fmt.h>\n",
            )
            findings = _MOD.check_issue_842(root)
            self.assertTrue(any(f.file == "gpu/shim/common/logging/log.h" for f in findings))

    def test_issue_842_clean_when_shadowed_and_documented(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_842(root), [])

    def test_issue_841_flags_stale_triage_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/shadps4-triage.md",
                "Totals: 192 changed files\nserdes.h slot_vector.h lru_cache.h logging/log.h\n",
            )
            findings = _MOD.check_issue_841(root)
            self.assertTrue(any("192" in f.message for f in findings))

    def test_issue_841_flags_stale_inventory_line_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/apple/metal-renderer-inventory.md",
                "serdes.h (159 lines)\nslot_vector.h (299 lines)\n",
            )
            findings = _MOD.check_issue_841(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_issue_841_clean_when_common_headers_synced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_841(root), [])

    def test_issue_592_flags_unsynchronized_signal_flip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
                "void SignalFlip() { draw_scheduler.Flush(); }\n",
            )
            findings = _MOD.check_issue_592(root)
            self.assertTrue(any(f.file.endswith("liverpool.cpp") for f in findings))

    def test_issue_592_flags_unsynchronized_cmdbuf_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
                "void SubmitExecution() { current_cmdbuf.end(); }\n",
            )
            findings = _MOD.check_issue_592(root)
            self.assertTrue(any(f.file.endswith("vk_scheduler.cpp") for f in findings))

    def test_issue_592_clean_when_synchronized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_592(root), [])

    def test_issue_675_flags_missing_1088_to_1080_crop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
                "// return raw decoded buffer height\n",
            )
            findings = _MOD.check_issue_675(root)
            self.assertTrue(any("1088" in f.message for f in findings))

    def test_issue_675_flags_missing_pitch_vs_client_width(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
                "void PrepareFrame() { /* recording_mutex */ draw_scheduler.Flush(); }\n",
            )
            findings = _MOD.check_issue_675(root)
            self.assertTrue(any("pitch" in f.message.lower() for f in findings))

    def test_issue_675_clean_when_crop_and_pitch_handled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_675(root), [])

    def test_cli_json_report_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], 65)
            self.assertEqual(payload["issues"], list(_MOD.ISSUES))
            self.assertTrue(payload["clean"])

    def test_cli_strict_exit_codes_and_issues_contract(self) -> None:
        self.assertEqual(_MOD.ISSUES, (641, 845, 843, 842, 841, 592, 675))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            # Warning-only finding: remove rust_licences.py mention from package.sh
            _write(
                root,
                "packaging/windows/package.sh",
                "cargo build --release --target x86_64-pc-windows-gnullvm\n",
            )
            buf_normal = io.StringIO()
            with contextlib.redirect_stdout(buf_normal):
                rc_normal = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc_normal, 0)
            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = _MOD.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
