#!/usr/bin/env python3
"""Unit tests for tools/check_gpu_sidequeue_and_wave64.py (Wave 2, Refs #967, #895)."""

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
TOOL_PATH = REPO_ROOT / "tools" / "check_gpu_sidequeue_and_wave64.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_gpu_sidequeue_and_wave64", TOOL_PATH)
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


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = MOD.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestGpuSidequeueAndWave64(unittest.TestCase):
    def _write_clean_repo(self, root: Path) -> None:
        _write(
            root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
            """
            #pragma once
            class BufferCache {
            public:
                void DeferGuestCopy(VAddr addr, u64 size);
                void DownloadOnSideQueue();
                void UploadCopies();
            };
            """,
        )
        _write(
            root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
            """
            constexpr u64 kMaxCopyBytes = 1'000'000;

            vk::Result SubmitSideQueue(SideQueue& side, const vk::SubmitInfo& info) {
                const auto res = side.queue.submit(info);
                if (res == vk::Result::eErrorDeviceLost) {
                    return res;
                }
                return res;
            }

            void BufferCache::DeferGuestCopy(VAddr addr, u64 size) {
                if (size > kMaxCopyBytes) {
                    return;
                }
            }

            void BufferCache::DownloadOnSideQueue() {
                vk::SubmitInfo info{};
                const auto res = SubmitSideQueue(side, info);
                if (res == vk::Result::eErrorDeviceLost) {
                    return;
                }
            }

            void BufferCache::UploadCopies() {
                if (!BbToggle::DeferredUploads) {
                    return;
                }
                // Single guard only.
            }
            """,
        )
        _write(
            root,
            "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
            """
            void LowerWave64Pass(u32 subgroup_size) {
                const u32 lanes = subgroup_size;
                const u32 mask = lanes - 1;
                (void)mask;
            }
            """,
        )

    def _write_dirty_repo(self, root: Path) -> None:
        _write(
            root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
            """
            #pragma once
            class BufferCache {
            public:
                void DeferGuestCopy(VAddr addr, u64 size, bool guest_part, bool gated);
            };
            """,
        )
        _write(
            root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
            """
            void BufferCache::DeferGuestCopy(VAddr addr, u64 size, bool guest_part, bool gated) {
                (void)addr;
                (void)size;
            }

            void BufferCache::DownloadOnSideQueue() {
                vk::SubmitInfo info{};
                side.queue.submit(info);
            }

            void BufferCache::OtherSideQueueOp() {
                vk::SubmitInfo info{};
                side.queue.submit(info);
            }

            void BufferCache::UploadCopies() {
                if (BbToggle::DeferredUploads) {
                    // first check
                }
                int x = 1;
                if (BbToggle::DeferredUploads) {
                    x += 1;
                }
                (void)x;
            }
            """,
        )
        _write(
            root,
            "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
            """
            void LowerWave64Pass(u32 num_threads) {
                if (num_threads <= 32) {
                    return;
                }
                auto idx = ir.ShiftRightLogical(lane, ir.Imm32(5));
                auto bit = ir.BitwiseAnd(lane, ir.Imm32(0x1f));
                auto val = ir.LoadShared(64, false, offset);
                (void)idx;
                (void)bit;
                (void)val;
            }
            """,
        )

    def test_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_clean_repo(root)
            code, out, err = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, msg=err or out)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(payload["summary"]["total"], 0)
            self.assertEqual(payload["summary"]["by_rule"], {})
            self.assertEqual(payload["findings"], [])
            self.assertEqual(payload["missing_files"], [])

    def test_dirty_synthetic_repo_triggers_all_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_dirty_repo(root)
            code_strict, out_strict, _ = _run_cli(
                ["--repo-root", str(root), "--json", "--strict"]
            )
            self.assertEqual(code_strict, 1)
            payload = json.loads(out_strict)
            rules = {item["rule"] for item in payload["findings"]}
            self.assertEqual(
                rules,
                {
                    "sidequeue_submit_duplication",
                    "defer_guest_copy_unused_params",
                    "redundant_deferred_uploads_check",
                    "wave64_hardcoded_32_lane",
                },
            )
            self.assertEqual(payload["total_findings"], payload["summary"]["total"])

            code_nonstrict, out_nonstrict, _ = _run_cli(["--repo-root", str(root), "--json"])
            self.assertEqual(code_nonstrict, 0)
            self.assertEqual(json.loads(out_nonstrict)["total_findings"], payload["total_findings"])

    def test_comments_and_digit_separators_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                """
                constexpr u64 kBudget = 1'000'000;
                // side.queue.submit(info);
                /*
                 * outer /* nested comment side.queue.submit(info); */
                 * BbToggle::DeferredUploads
                 * BbToggle::DeferredUploads
                 * void DeferGuestCopy(VAddr a, bool guest_part, bool gated)
                 */
                void BufferCache::DownloadOnSideQueue() {
                    const char* note = "side.queue.submit(fake)";
                    (void)note;
                    (void)kBudget;
                    const auto res = side.queue.submit(info);
                    if (res == vk::Result::eErrorDeviceLost) {
                        return;
                    }
                }
                """,
            )
            _write(
                root,
                "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
                """
                // if (num_threads <= 32) { LoadShared(64, false, off); }
                /* /* Imm32(5) ShiftRightLogical Imm32(31) BitwiseAnd */ */
                void LowerWave64Pass(u32 subgroup_size) {
                    const u64 kLarge = 4'294'967'296ULL;
                    (void)subgroup_size;
                    (void)kLarge;
                }
                """,
            )
            code, out, err = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, msg=err or out)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)

    def test_empty_repo_and_invalid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, out, _ = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(
                set(payload["missing_files"]),
                {
                    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                    "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
                    "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
                },
            )

            missing = root / "does_not_exist"
            bad_code, _, bad_err = _run_cli(["--repo-root", str(missing)])
            self.assertEqual(bad_code, 2)
            self.assertTrue(bad_err)

    def test_live_repo_smoke_json(self) -> None:
        code, out, err = _run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(code, 0, msg=err)
        payload = json.loads(out)
        self.assertIn("findings", payload)
        self.assertIn("missing_files", payload)
        self.assertIn("summary", payload)
        self.assertIn("total_findings", payload)
        self.assertIsInstance(payload["findings"], list)
        self.assertIsInstance(payload["missing_files"], list)
        self.assertIsInstance(payload["summary"], dict)
        self.assertIsInstance(payload["summary"]["total"], int)
        self.assertIsInstance(payload["summary"]["by_rule"], dict)
        self.assertEqual(payload["total_findings"], payload["summary"]["total"])


if __name__ == "__main__":
    unittest.main()
