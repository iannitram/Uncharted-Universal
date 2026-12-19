import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_text(rel_path: str) -> str:
    return (ROOT / rel_path).read_text(encoding="utf-8")


def civil_from_days(days: int) -> tuple[int, int, int]:
    """Python mirror of crates/runtime/src/rtc.rs::civil_from_days."""
    z = days + 306
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + 3 if mp < 10 else mp - 9
    return (yoe + era * 400 + (1 if month <= 2 else 0), month, day)


class TestWave30NeonIssue1005(unittest.TestCase):
    def test_tile_manager_uses_shared_helpers(self):
        header = read_text("gpu/shadps4/video_core/texture_cache/tile_manager.h")
        source = read_text("gpu/shadps4/video_core/texture_cache/tile_manager.cpp")
        self.assertIn("PrepareTiling(", header)
        self.assertIn("DispatchTiling(", header)
        self.assertEqual(source.count("TilingInfo params{};"), 1)
        self.assertEqual(source.count("RecordTilingDispatch("), 2)  # definition + DispatchTiling
        self.assertEqual(source.count("PrepareTiling("), 3)  # def + Detile + Tile
        self.assertEqual(source.count("DispatchTiling("), 3)  # def + Detile + Tile

    def test_convert_image_type_deduplicated(self):
        header = read_text("gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h")
        vk_runtime = read_text("gpu/shadps4/video_core/renderer_vulkan/vk_runtime.cpp")
        image_cpp = read_text("gpu/shadps4/video_core/texture_cache/image.cpp")
        self.assertIn("static inline vk::ImageType ConvertImageType(", header)
        self.assertNotIn("static vk::ImageType ConvertImageType(", vk_runtime)
        self.assertNotIn("static vk::ImageType ConvertImageType(", image_cpp)
        self.assertIn("using LiverpoolToVK::ConvertImageType;", vk_runtime)
        self.assertIn("using LiverpoolToVK::ConvertImageType;", image_cpp)

    def test_video_out_pixel_format_deduplicated_and_preserves_view_swap(self):
        header = read_text("gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h")
        image_info = read_text("gpu/shadps4/video_core/texture_cache/image_info.cpp")
        presenter = read_text("gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp")
        self.assertIn("static inline vk::Format VideoOutPixelFormat(", header)
        self.assertIn("for_frame_view ? vk::Format::eB8G8B8A8Srgb : vk::Format::eR8G8B8A8Srgb", header)
        self.assertIn(
            "for_frame_view ? vk::Format::eA2R10G10B10UnormPack32",
            header,
        )
        self.assertNotIn("static vk::Format ConvertPixelFormat(", image_info)
        self.assertIn("LiverpoolToVK::VideoOutPixelFormat(attrib.pixel_format, false)", image_info)
        self.assertIn("LiverpoolToVK::VideoOutPixelFormat(format, true)", presenter)

    def test_texture_cache_gc_room_marks_deduplicated(self):
        source = read_text("gpu/shadps4/video_core/texture_cache/texture_cache.cpp")
        self.assertIn("const auto compute_room_marks =", source)
        self.assertEqual(source.count("room / 100 * 70"), 1)
        self.assertEqual(source.count("room / 100 * 85"), 1)
        self.assertEqual(source.count("compute_room_marks("), 2)  # 2 call sites

        # Verify pure math of compute_room_marks for small card & big card cases
        def room_marks(budget: int, total_used: int, live_images: int) -> tuple[int, int, int]:
            images = min(live_images, total_used)
            others = total_used - images
            limit = (budget // 100) * 90
            room = limit - others if limit > others else 0
            room = max(room, max(512 * 1024 * 1024, budget // 5))
            return (others + (room // 100) * 70, others + (room // 100) * 85, others + room)

        gb = 1024 * 1024 * 1024
        t, p, c = room_marks(4 * gb, 3 * gb, 2 * gb)
        self.assertLess(t, p)
        self.assertLess(p, c)
        self.assertEqual(c, 1 * gb + ((4 * gb // 100) * 90 - 1 * gb))


class TestWave30NeonIssue948(unittest.TestCase):
    def test_random_u64_uses_os_random_bytes(self):
        libc_rs = read_text("crates/runtime/src/abi/libc.rs")
        self.assertIn("crate::os::random_bytes(&mut bytes)", libc_rs)
        self.assertNotIn('"/dev/urandom"', libc_rs)
        self.assertNotIn("fn rand_s(", libc_rs)

    def test_c_int_parse_reused(self):
        memory_rs = read_text("crates/runtime/src/memory.rs")
        probe_rs = read_text("crates/runtime/src/probe.rs")
        self.assertIn("crate::c_int_parse::parse_c_u64(", memory_rs)
        self.assertIn("crate::c_int_parse::parse_c_i64_saturating(", probe_rs)

    def test_flush_consolidated_and_quit_process_removed(self):
        host_rs = read_text("crates/runtime/src/abi/host.rs")
        entry_rs = read_text("crates/runtime/src/loader/entry.rs")
        self.assertIn("std::io::stdout().flush()", host_rs)
        self.assertIn("std::io::stderr().flush()", host_rs)
        self.assertIn("fflush(std::ptr::null_mut())", host_rs)
        self.assertIn("crate::abi::host::flush();", entry_rs)
        self.assertNotIn("fn fflush(", entry_rs)
        self.assertNotIn("pub fn quit_process(", entry_rs)

    def test_page_size_helper_shared(self):
        os_rs = read_text("crates/runtime/src/os.rs")
        entry_rs = read_text("crates/runtime/src/loader/entry.rs")
        apple_rs = read_text("crates/runtime/src/memory/apple.rs")
        self.assertIn("pub fn page_size() -> u64", os_rs)
        self.assertNotIn("_SC_PAGESIZE", entry_rs)
        self.assertNotIn("_SC_PAGESIZE", apple_rs)
        self.assertEqual(entry_rs.count("crate::os::page_size()"), 2)
        self.assertIn("crate::os::page_size()", apple_rs)


class TestWave30NeonIssue950(unittest.TestCase):
    def test_audio_reuses_kernel_monotonic_and_os_sleep(self):
        audio_rs = read_text("crates/runtime/src/audio.rs")
        self.assertIn("crate::kernel::monotonic_ns()", audio_rs)
        self.assertIn("crate::os::sleep_ns(deadline - now)", audio_rs)
        self.assertNotIn("std::thread::sleep(", audio_rs)

    def test_guest_time_structs_defined_once_in_time_rs(self):
        time_rs = read_text("crates/runtime/src/time.rs")
        kernel_rs = read_text("crates/runtime/src/kernel.rs")
        file_rs = read_text("crates/runtime/src/file.rs")
        sync_rs = read_text("crates/runtime/src/sync.rs")
        for struct_name in ("GuestTimespec", "GuestTimeval", "GuestTimezone"):
            self.assertEqual(len(re.findall(rf"pub struct {struct_name}\b", time_rs)), 1)
            self.assertNotRegex(kernel_rs, rf"struct {struct_name}\b")
        self.assertNotRegex(file_rs, r"struct GuestTimespec\b")
        self.assertNotRegex(sync_rs, r"struct GuestTimespec\b")
        self.assertIn("pub use crate::time::GuestTimespec;", file_rs)
        self.assertIn("pub use crate::time::GuestTimespec;", sync_rs)
        self.assertIn("pub(super) use crate::time::{GuestTimespec, GuestTimeval, GuestTimezone};", kernel_rs)
        file_tests = read_text("crates/runtime/src/file/tests.rs")
        self.assertNotRegex(file_tests, r"\.(?:atime|mtime|ctime|birthtime)\.(?:sec|nsec)\b")
        self.assertIn("file.mtime.seconds", file_tests)

    def test_rtc_calendar_and_epoch_constant_reused(self):
        rtc_rs = read_text("crates/runtime/src/rtc.rs")
        savedata_rs = read_text("crates/runtime/src/savedata.rs")
        trophy_rs = read_text("crates/runtime/src/trophy.rs")
        self.assertIn("pub const UNIX_EPOCH_TICKS: u64 = 0xdc_bffe_ff2b_c000;", rtc_rs)
        self.assertEqual(0xDC_BFFE_FF2B_C000, 62_135_596_800_000_000)
        self.assertIn("use crate::rtc::UNIX_EPOCH_TICKS as RTC_UNIX_EPOCH_US;", trophy_rs)
        self.assertNotIn("62_135_596_800_000_000", trophy_rs)
        self.assertIn("crate::rtc::civil_from_days(", savedata_rs)
        self.assertNotIn("let leap =", savedata_rs)

        # Verify pure Gregorian conversion edge cases against Unix epoch day offset
        unix_epoch_days = 719_162
        self.assertEqual(civil_from_days(unix_epoch_days), (1970, 1, 1))
        self.assertEqual(civil_from_days(unix_epoch_days + 10_957), (2000, 1, 1))
        self.assertEqual(civil_from_days(unix_epoch_days + 11_016), (2000, 2, 29))
        self.assertEqual(civil_from_days(unix_epoch_days + 19_782), (2024, 2, 29))
        self.assertEqual(civil_from_days(unix_epoch_days + 47_540), (2100, 2, 28))
        self.assertEqual(civil_from_days(unix_epoch_days + 47_541), (2100, 3, 1))
        self.assertEqual(civil_from_days(unix_epoch_days + (253_402_300_799 // 86_400)), (9999, 12, 31))


if __name__ == "__main__":
    unittest.main()
