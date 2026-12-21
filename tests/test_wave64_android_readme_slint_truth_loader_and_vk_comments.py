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
    / "check_wave64_android_readme_slint_truth_loader_and_vk_comments.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "check_wave64_android_readme_slint_truth_loader_and_vk_comments",
    _AUDITOR_PATH,
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(
        root,
        "android/README.md",
        "\n".join(
            [
                "# Android",
                "- `save-relay` pinned in `android/components.lock.json`.",
                "- Per-game APK workspace: `android/apk/` (`u1`, `u2`, `u3`).",
                "- Scripts: `build_apks.sh`, `stage_dropbox_game.sh`.",
                "- Native bridges: `driver_loader`, `fex_bridge`, `save_relay_jni` (`save_relay_bridge` retired).",
                "- Host C++ tests: `test_save_relay_bridge.cpp`, `test_save_relay_real.cpp`.",
            ]
        ),
    )
    _write(root, "android/components.lock.json", '{"save-relay": {"rev": "deadbeef"}}\n')
    _write(
        root,
        "android/apk/README.md",
        "\n".join(
            [
                "# Android APK",
                "Native Java/JNI UI surface:",
                "- `Home.java`, `Screen.java`",
                "- `android_bridge.cpp`, `save_relay_jni.c`",
                "- `src/display.rs`, `src/save_relay.rs`, `res/`",
            ]
        ),
    )
    _write(root, "android/apk/Cargo.toml", '[package]\nname = "uncharted-apk"\n[dependencies]\njni = "0.21"\n')
    _write(root, "ROADMAP.md", "# Roadmap\nAndroid uses native Java/JNI (`Home.java`, `Screen.java`).\n")
    _write(
        root,
        "crates/core/src/patches.rs",
        "//! BBPATCH2 parsed by `crates/runtime` (`runtime::loader` / `loader/patches.rs`, MAX_PATCH_BYTES = 4096).\n",
    )
    _write(
        root,
        "crates/core/src/link.rs",
        "//! BBPROBE5 consumed by `crates/runtime` (`runtime::loader`).\n",
    )
    for rel in (
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/display.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/time.rs",
    ):
        _write(root, rel, "//! Clean Rust runtime module.\n")
    _write(
        root,
        "gpu/CMakeLists.txt",
        "\n".join(
            [
                "# Trophy handling lives in crates/runtime/src/trophy.rs (Stage 3.05 #326).",
                "# Explicitly exclude np_trophy.cpp and trophy_ui.cpp from bbnet.",
            ]
        ),
    )
    _write(
        root,
        "docs/code-map.md",
        "Trophy runtime: `crates/runtime/src/trophy.rs`; `bbnet` excludes `np_trophy.cpp` and `trophy_ui.cpp`.\n",
    )
    _write(
        root,
        "gpu/shadps4/common/path_util.cpp",
        "// #646: BB_GPU_USER_DIR is read lazily on first use in BuildUserPaths() / bbgpu_init.\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
        "// BB_JITTER_PS default is set in crates/core/src/run_env.rs.\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// BB_COPY64_EOP_READBACK default is set in crates/core/src/run_env.rs.\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// BB_TINY_READBACK default is set in crates/core/src/run_env.rs.\n",
    )


class TestWave64AndroidDocTruth(unittest.TestCase):
    def test_baseline_clean_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.audit_repo(root), [])
            report = _MOD.build_report(root)
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)

    def test_issue_819_missing_readme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            findings = _MOD.check_issue_819(root)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].file, "android/README.md")

    def test_issue_819_missing_inventory_and_lock_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/README.md", "# Android\nMinimal doc.\n")
            _write(root, "android/components.lock.json", "{}\n")
            findings = _MOD.check_issue_819(root)
            files = {f.file for f in findings}
            self.assertIn("android/README.md", files)
            self.assertIn("android/components.lock.json", files)

    def test_issue_819_documented_inventory_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_819(root), [])

    def test_issue_820_false_slint_claim_and_stage_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "android/apk/README.md",
                "Uses slint::android::init in Stages 7.04–7.06.\n",
            )
            findings = _MOD.check_issue_820(root)
            msgs = " ".join(f.message for f in findings)
            self.assertIn("Slint", msgs)
            self.assertIn("7.04", msgs)

    def test_issue_820_cargo_slint_dep_and_roadmap_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "android/apk/Cargo.toml", "[dependencies]\nslint = \"1.0\"\n")
            _write(root, "ROADMAP.md", "Uses slint::android::init on Android.\n")
            findings = _MOD.check_issue_820(root)
            files = {f.file for f in findings}
            self.assertIn("android/apk/Cargo.toml", files)
            self.assertIn("ROADMAP.md", files)

    def test_issue_820_native_java_jni_truth_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_820(root), [])

    def test_issue_824_legacy_probe_only_in_patches_and_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/core/src/patches.rs", "//! BBPATCH2 parsed in src/probe.c.\n")
            _write(root, "crates/core/src/link.rs", "//! BBPROBE5 parsed in src/probe.c.\n")
            findings = _MOD.check_issue_824(root)
            self.assertGreaterEqual(len(findings), 4)

    def test_issue_824_missing_max_patch_bytes_and_loader_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/core/src/patches.rs", "//! BBPATCH2 in runtime::loader.\n")
            findings = _MOD.check_issue_824(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("MAX_PATCH_BYTES", findings[0].message)

    def test_issue_824_runtime_loader_attribution_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_824(root), [])

    def test_issue_830_deleted_python_and_c_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/runtime/src/trophy.rs", "//! Calls scripts/trophies.py and run.py.\n")
            _write(root, "crates/runtime/src/kernel.rs", "//! Replaced runtime_thread.c and compat_win.c.\n")
            findings = _MOD.check_issue_830(root)
            self.assertEqual(len(findings), 4)

    def test_issue_830_stale_thread_errno_and_stop_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                '//! errno is not yet in Rust\nconst MSG: &str = "STOP: check run.py";\n',
            )
            findings = _MOD.check_issue_830(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_issue_830_clean_rust_docstrings_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_830(root), [])

    def test_issue_839_stale_c_runtime_trophy_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "gpu/CMakeLists.txt", "# Trophies stay in C runtime.\n")
            findings = _MOD.check_issue_839(root)
            self.assertGreaterEqual(len(findings), 3)

    def test_issue_839_missing_bbnet_exclusions_and_doc_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            (root / "docs" / "code-map.md").unlink()
            _write(root, "gpu/CMakeLists.txt", "# crates/runtime/src/trophy.rs\n")
            findings = _MOD.check_issue_839(root)
            files = {f.file for f in findings}
            self.assertIn("gpu/CMakeLists.txt", files)
            self.assertIn("docs/code-map.md", files)

    def test_issue_839_rust_trophy_ownership_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_839(root), [])

    def test_issue_840_stale_pre_main_run_py_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/common/path_util.cpp",
                "// Set pre-main by run.py.\n",
            )
            findings = _MOD.check_issue_840(root)
            self.assertEqual(len(findings), 2)

    def test_issue_840_missing_build_user_paths_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "gpu/shadps4/common/path_util.cpp", "// lazy init\n")
            findings = _MOD.check_issue_840(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("BuildUserPaths()", findings[0].message)

    def test_issue_840_first_use_init_comment_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_840(root), [])

    def test_issue_844_run_py_attribution_in_vulkan_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
                "// BB_JITTER_PS set in run.py\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// BB_TINY_READBACK set in run.py\n",
            )
            findings = _MOD.check_issue_844(root)
            self.assertEqual(len(findings), 4)

    def test_issue_844_missing_run_env_attribution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// BB_COPY64_EOP_READBACK default enabled\n",
            )
            findings = _MOD.check_issue_844(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("run_env.rs", findings[0].message)

    def test_issue_844_run_env_attribution_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_844(root), [])

    def test_cli_json_report_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], 64)
            self.assertEqual(payload["issues"], list(_MOD.ISSUES))
            self.assertTrue(payload["clean"])

    def test_cli_strict_exit_codes_and_issues_contract(self) -> None:
        self.assertEqual(_MOD.ISSUES, (819, 820, 824, 830, 839, 840, 844))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertGreater(payload["total_findings"], 0)
            self.assertFalse(payload["clean"])


if __name__ == "__main__":
    unittest.main()
