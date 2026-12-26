# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for Train 74 (Waves 192-196) imported GPU env-parsing audit.
# How it fits: Runs via `python3 -m unittest tests/test_wave192_196_imported_gpu_env_parsing.py`.
# What to read next: tools/check_wave192_196_imported_gpu_env_parsing.py.
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools/check_wave192_196_imported_gpu_env_parsing.py"

spec = importlib.util.spec_from_file_location("check_wave192_196", CHECKER_PATH)
assert spec is not None and spec.loader is not None
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)


class TestWave192To196ImportedGpuEnvParsing(unittest.TestCase):
    def test_live_repo_passes_strict_audit(self) -> None:
        result = checker.audit(REPO_ROOT, strict=True)
        self.assertTrue(result["ok"], msg=result["checks"])
        self.assertEqual(result["passed"], 6)
        self.assertEqual(result["total"], 6)

    def test_vk_dlss_rejects_raw_atoi_and_missing_single_char_guard(self) -> None:
        bad_atoi = """
        const char* env = std::getenv("BB_DLSS_PRESET");
        const u32 value = u32(std::atoi(env));
        """
        ok, _ = checker.check_vk_dlss(bad_atoi)
        self.assertFalse(ok)

        missing_guard = """
        const char* env = std::getenv("BB_DLSS_PRESET");
        const u32 value = static_cast<u32>(BbThreads::ParseEnvU64Bounded(env, 0, 15, 0));
        """
        ok, _ = checker.check_vk_dlss(missing_guard)
        self.assertFalse(ok)

    def test_vk_dlss_accepts_hardened_snippet(self) -> None:
        good = """
        const char* env = std::getenv("BB_DLSS_PRESET");
        const u32 value = (env[1] == '\\0' && c >= 'A' && c <= 'O')
                              ? u32(c - 'A' + 1)
                              : static_cast<u32>(BbThreads::ParseEnvU64Bounded(env, 0ull, 0xFFFFFFFFull, 0ull));
        """
        ok, _ = checker.check_vk_dlss(good)
        self.assertTrue(ok)

    def test_vk_shader_util_rejects_raw_strtoul_and_missing_cap(self) -> None:
        bad = """
        static const char* salt_env = std::getenv("BB_TEST_SPV_SALT");
        u32 x = u32(std::strtoul(salt_env, nullptr, 0));
        """
        ok, _ = checker.check_vk_shader_util(bad)
        self.assertFalse(ok)

        uncapped = """
        static const std::optional<u32> salt = []() -> std::optional<u32> {
            const char* env = std::getenv("BB_TEST_SPV_SALT");
            errno = 0;
            const auto parsed = std::strtoull(env, &end, 0);
            return static_cast<u32>(parsed);
        }();
        """
        ok, _ = checker.check_vk_shader_util(uncapped)
        self.assertFalse(ok)

    def test_bbport_write_log_rejects_atoi(self) -> None:
        bad = """
        int Mode() {
            const char* env = std::getenv("BB_WRITE_LOG");
            return env ? std::atoi(env) : 0;
        }
        """
        ok, _ = checker.check_bbport_write_log(bad)
        self.assertFalse(ok)

    def test_bbport_write_log_accepts_bounded_helper(self) -> None:
        good = """
        int Mode() {
            return BbThreads::ParseEnvIntBounded(std::getenv("BB_WRITE_LOG"), 0, INT_MAX, 0);
        }
        """
        ok, _ = checker.check_bbport_write_log(good)
        self.assertTrue(ok)

    def test_emit_spirv_image_rejects_unvalidated_parse(self) -> None:
        bad = """
        if (const char* env = std::getenv("BB_FORCE_IMAGE")) {
            char* end;
            f.hash = u32(std::strtoull(env, &end, 16));
            if (*end == ':') {
                f.image = u32(std::strtoul(end + 1, &end, 10));
                if (*end == ':') {
                    f.value = std::strtof(end + 1, nullptr);
                }
            }
        }
        """
        ok, _ = checker.check_emit_spirv_image(bad)
        self.assertFalse(ok)

    def test_vk_camera_motion_rejects_break_on_invalid_token(self) -> None:
        bad = """
        for (const char* list = std::getenv("BB_VELOCITY_PS"); list && *list;) {
            char* end = nullptr;
            const u64 hash = std::strtoull(list, &end, 16);
            if (end == list) {
                break;
            }
        }
        """
        ok, _ = checker.check_vk_camera_motion(bad)
        self.assertFalse(ok)

    def test_vk_camera_motion_accepts_skip_to_next_comma(self) -> None:
        good = """
        for (const char* list = std::getenv("BB_VELOCITY_PS"); list && *list;) {
            const char* next_comma = std::strchr(list, ',');
            errno = 0;
            const auto hash = std::strtoull(p, &end, 16);
            if (end == trimmed_end && errno == 0 && hash <= 0xFFFFFFFFull) {
                velocity_shaders.push_back(u64(u32(hash)));
            }
            list = next_comma ? next_comma + 1 : token_end;
        }
        """
        ok, _ = checker.check_vk_camera_motion(good)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
