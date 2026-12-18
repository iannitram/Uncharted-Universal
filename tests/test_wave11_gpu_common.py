# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 11 GPU common fixes (#746, #745, #743, #742).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies thread.cpp, slot_vector.h, path_util.cpp, and lru_cache.h.
# What to read next: gpu/shadps4/common/thread.cpp, gpu/shadps4/common/slot_vector.h, gpu/shadps4/common/path_util.cpp, and gpu/shadps4/common/lru_cache.h.
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMON_DIR = ROOT / "gpu" / "shadps4" / "common"


class TestThreadFixes746(unittest.TestCase):
    def setUp(self):
        self.src = (COMMON_DIR / "thread.cpp").read_text(encoding="utf-8")

    def test_posix_accurate_sleep_zero_initializes_and_clears_remain(self):
        matches = re.findall(
            r"bool AccurateSleep\([^)]*\)\s*\{.*?\n\}",
            self.src,
            re.DOTALL,
        )
        posix_matches = [m for m in matches if "nanosleep(&request, &remain)" in m]
        self.assertEqual(len(posix_matches), 1, "POSIX AccurateSleep implementation not found")
        body = posix_matches[0]
        self.assertIn("timespec remain{};", body)
        self.assertNotIn("timespec remain;", body)
        self.assertRegex(body, r"ret\s*==\s*0.*errno\s*!=\s*EINTR")
        self.assertIn("remain = {};", body)

    def test_precise_sleep_until_guards_x86_pause_and_has_arm_and_fallback(self):
        m = re.search(
            r"void PreciseSleepUntil\([^)]*\)\s*\{.*?\n\}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "PreciseSleepUntil implementation not found")
        body = m.group(0)
        self.assertIn(
            "#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__) || defined(_M_IX86)",
            body,
        )
        self.assertIn("__builtin_ia32_pause();", body)
        self.assertIn("defined(__aarch64__)", body)
        self.assertIn("defined(__arm__)", body)
        self.assertIn("std::this_thread::yield();", body)


class TestSlotVectorFixes745(unittest.TestCase):
    def setUp(self):
        self.src = (COMMON_DIR / "slot_vector.h").read_text(encoding="utf-8")

    def test_is_allocated_and_erase_validate_bounds_and_bit_at_runtime(self):
        is_alloc = re.search(
            r"bool is_allocated\(SlotId id\) const noexcept\s*\{.*?\n    \}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(is_alloc, "SlotVector::is_allocated not found")
        self.assertIn("if (!id || id.index >= values_capacity)", is_alloc.group(0))

        erase_fn = re.search(
            r"void erase\(SlotId id\) noexcept\s*\{.*?\n    \}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(erase_fn, "SlotVector::erase not found")
        self.assertIn(
            "if (!id || id.index >= values_capacity || !ReadStorageBit(id.index))",
            erase_fn.group(0),
        )

    def test_slot_vector_synchronizes_metadata_without_holding_lock_across_ctor_dtor(self):
        self.assertIn("#include <mutex>", self.src)
        self.assertIn("#include <shared_mutex>", self.src)
        self.assertIn("mutable std::shared_mutex mutex;", self.src)

        insert_fn = re.search(
            r"SlotId insert\(Args&&\.\.\. args\) noexcept\s*\{.*?\n    \}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(insert_fn, "SlotVector::insert not found")
        insert_body = insert_fn.group(0)
        self.assertEqual(insert_body.count("std::unique_lock"), 2)
        self.assertIn("FreeValueIndex()", insert_body)
        self.assertIn("SetStorageBit(index)", insert_body)

        erase_fn = re.search(
            r"void erase\(SlotId id\) noexcept\s*\{.*?\n    \}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(erase_fn, "SlotVector::erase not found")
        erase_body = erase_fn.group(0)
        self.assertEqual(erase_body.count("std::unique_lock"), 2)
        self.assertLess(
            erase_body.index("ResetStorageBit(id.index)"),
            erase_body.index("values[id.index].object.~T()"),
            "ResetStorageBit must run before ~T() so concurrent erase cannot double-destroy",
        )
        self.assertLess(
            erase_body.index("values[id.index].object.~T()"),
            erase_body.index("free_list.push_back(id.index)"),
            "~T() must finish before returning index to free_list",
        )


class TestPathUtilFixes743(unittest.TestCase):
    def setUp(self):
        self.src = (COMMON_DIR / "path_util.cpp").read_text(encoding="utf-8")

    def test_build_user_paths_respects_bb_gpu_user_dir_guards_home_and_creates_parents(self):
        m = re.search(
            r"static std::unordered_map<PathType, fs::path> BuildUserPaths\(\)\s*\{.*?\n\}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "BuildUserPaths not found")
        body = m.group(0)
        self.assertIn('std::getenv("BB_GPU_USER_DIR")', body)
        self.assertRegex(body, r"has_port_dir\s*=\s*port_dir\s*!=\s*nullptr\s*&&\s*port_dir\[0\]\s*!=\s*'\\0'")
        self.assertIn("if (!has_port_dir && !std::filesystem::exists(user_dir", body)
        self.assertNotIn('std::filesystem::path(getenv("HOME"))', body)
        self.assertIn("home != nullptr && home[0] != '\\0'", body)
        self.assertIn("std::filesystem::create_directories(new_path, ec);", body)
        self.assertNotIn("std::filesystem::create_directory(new_path);", body)


class TestLruCacheFixes742(unittest.TestCase):
    def setUp(self):
        self.src = (COMMON_DIR / "lru_cache.h").read_text(encoding="utf-8")

    def test_lru_cache_tracks_active_state_and_guards_touch_and_free(self):
        self.assertIn("bool active{};", self.src)
        self.assertIn("if (id == 0 || id > item_pool.size())", self.src)
        self.assertIn("if (!item.active)", self.src)
        self.assertIn("item.active = false;", self.src)

    def test_lru_cache_uses_modular_tick_comparison_in_touch_and_foreach(self):
        self.assertIn("IsTickAtOrAfter(TickType lhs, TickType rhs)", self.src)
        self.assertIn("std::make_unsigned_t<TickType>", self.src)
        self.assertIn("std::make_signed_t<TickType>", self.src)
        self.assertIn("IsTickAtOrAfter(item.tick, tick)", self.src)
        self.assertIn("IsTickAtOrAfter(tick, iterator->tick)", self.src)


if __name__ == "__main__":
    unittest.main()
