# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 14 Hydrogen GPU videoout/equeue/gnmdriver fixes (#774, #761, #762, #763).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies video_out.cpp, driver.cpp, equeue.h, equeue.cpp, and gnmdriver.cpp with both source-level checks and compiled C++23 behavioral harnesses.
# What to read next: gpu/shadps4/core/libraries/videoout/video_out.cpp, driver.cpp, kernel/equeue.h, kernel/equeue.cpp, and gnmdriver/gnmdriver.cpp.
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEOOUT_DIR = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "videoout"
KERNEL_DIR = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "kernel"
GNM_DIR = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "gnmdriver"


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    if m is None:
        raise AssertionError(f"Function not found for pattern: {signature_regex}")
    return m.group(0)


def compile_and_run_cpp23(test_case: unittest.TestCase, code: str, name: str, extra_flags=None):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = ["-std=c++23", "-Wall", "-Wextra", "-Werror", "-pthread"]
    if extra_flags:
        flags.extend(extra_flags)
    with tempfile.TemporaryDirectory() as tmp:
        cpp_path = Path(tmp) / f"{name}.cpp"
        bin_path = Path(tmp) / name
        cpp_path.write_text(code, encoding="utf-8")
        compile_res = subprocess.run(
            ["g++", *flags, str(cpp_path), "-o", str(bin_path)],
            capture_output=True,
            text=True,
        )
        test_case.assertEqual(
            compile_res.returncode,
            0,
            f"C++23 compile failed for {name}:\nstdout={compile_res.stdout}\nstderr={compile_res.stderr}",
        )
        run_res = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=15)
        test_case.assertEqual(
            run_res.returncode,
            0,
            f"C++23 test binary failed for {name} (rc={run_res.returncode}):\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
        )


class TestSpdxHeaders(unittest.TestCase):
    def test_upstream_spdx_headers_preserved(self):
        files = [
            VIDEOOUT_DIR / "video_out.cpp",
            VIDEOOUT_DIR / "driver.cpp",
            KERNEL_DIR / "equeue.h",
            KERNEL_DIR / "equeue.cpp",
            GNM_DIR / "gnmdriver.cpp",
        ]
        for path in files:
            head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
            self.assertIn(
                "SPDX-License-Identifier: GPL-2.0-or-later",
                head,
                f"Missing upstream SPDX header in {path}",
            )


class TestVideoOutFixes774(unittest.TestCase):
    def setUp(self):
        self.vo_src = (VIDEOOUT_DIR / "video_out.cpp").read_text(encoding="utf-8")
        self.eqh_src = (KERNEL_DIR / "equeue.h").read_text(encoding="utf-8")

    def test_delete_flip_and_vblank_events_use_event_id_and_check_end(self):
        del_flip = extract_function(self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutDeleteFlipEvent\(")
        self.assertIn(
            "equeue->RemoveEvent(static_cast<u64>(OrbisVideoOutInternalEventId::Flip)",
            del_flip,
        )
        self.assertNotIn("equeue->RemoveEvent(handle,", del_flip)
        self.assertIn("it != port->flip_events.end()", del_flip)
        self.assertIn("port->port_mutex", del_flip)

        del_vblank = extract_function(
            self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutDeleteVblankEvent\("
        )
        self.assertIn(
            "equeue->RemoveEvent(static_cast<u64>(OrbisVideoOutInternalEventId::Vblank)",
            del_vblank,
        )
        self.assertNotIn("equeue->RemoveEvent(handle,", del_vblank)
        self.assertIn("it != port->vblank_events.end()", del_vblank)
        self.assertIn("port->vo_mutex", del_vblank)

    def test_video_out_null_pointer_and_port_checks(self):
        is_pending = extract_function(self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutIsFlipPending\(")
        self.assertRegex(
            is_pending,
            r"if\s*\(\s*(?:port\s*==\s*nullptr|!port)\s*\)\s*\{\s*return\s+ORBIS_VIDEO_OUT_ERROR_INVALID_HANDLE;",
        )

        get_res = extract_function(
            self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutGetResolutionStatus\("
        )
        self.assertRegex(
            get_res,
            r"if\s*\(\s*(?:status\s*==\s*nullptr|!status)\s*\)\s*\{\s*return\s+ORBIS_VIDEO_OUT_ERROR_INVALID_ADDRESS;",
        )

        get_cap = extract_function(
            self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutGetDeviceCapabilityInfo\("
        )
        self.assertRegex(
            get_cap,
            r"if\s*\(\s*(?:pDeviceCapabilityInfo\s*==\s*nullptr|!pDeviceCapabilityInfo)\s*\)\s*\{\s*return\s+ORBIS_VIDEO_OUT_ERROR_INVALID_ADDRESS;",
        )
        self.assertIn("driver->GetPort(handle)", get_cap)
        self.assertIn("ORBIS_VIDEO_OUT_ERROR_INVALID_HANDLE", get_cap)

        set_gamma = extract_function(
            self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutColorSettingsSetGamma\("
        )
        self.assertRegex(
            set_gamma,
            r"if\s*\(\s*(?:settings\s*==\s*nullptr|!settings)\s*\)\s*\{\s*return\s+ORBIS_VIDEO_OUT_ERROR_INVALID_ADDRESS;",
        )

        cfg_mode = extract_function(
            self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutConfigureOutputMode_\("
        )
        self.assertIn("if (mode == nullptr)", cfg_mode)

        chg_attr = extract_function(
            self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutSubmitChangeBufferAttribute\("
        )
        self.assertIn("if (attribute == nullptr)", chg_attr)

    def test_bit_cast_used_in_video_out_and_equeue_header(self):
        self.assertIn("#include <bit>", self.vo_src)
        self.assertIn("#include <bit>", self.eqh_src)

        get_count = extract_function(self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutGetEventCount\(")
        self.assertIn("std::bit_cast<OrbisVideoOutEventData>(ev->data)", get_count)
        self.assertNotIn("static_cast<OrbisVideoOutEventData>", get_count)
        self.assertIn("if (ev == nullptr)", get_count)

        self.assertIn("std::bit_cast<OrbisVideoOutEventHint>(event_hint_raw)", self.eqh_src)
        self.assertNotIn("static_cast<OrbisVideoOutEventHint>", self.eqh_src)

    def test_cpp23_bit_cast_vs_static_cast_aggregate_init_behavior(self):
        harness = r"""
#include <bit>
#include <cassert>
#include <cstdint>

using u64 = std::uint64_t;

struct OrbisVideoOutEventHint {
    u64 event_id : 8;
    u64 video_id : 8;
    u64 flip_arg : 48;
};

struct OrbisVideoOutEventData {
    u64 time : 12;
    u64 count : 4;
    u64 flip_arg : 48;
};

int main() {
    // Pack non-zero time (0x345), count (0xB), and flip_arg (0x123456789ABC)
    constexpr u64 raw_data =
        (0x345ULL) | (0xBULL << 12) | (0x123456789ABCULL << 16);

    // Under C++23 (P0960), static_cast performs parenthesized aggregate init:
    // only the first bitfield (`time`) receives raw_data; `count` and `flip_arg` are zeroed!
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wmissing-field-initializers"
#pragma GCC diagnostic ignored "-Woverflow"
    auto broken = static_cast<OrbisVideoOutEventData>(raw_data);
#pragma GCC diagnostic pop
    assert(broken.count == 0);
    assert(broken.flip_arg == 0);

    // std::bit_cast preserves every bitfield intact.
    auto fixed = std::bit_cast<OrbisVideoOutEventData>(raw_data);
    assert(fixed.time == 0x345ULL);
    assert(fixed.count == 0xBULL);
    assert(fixed.flip_arg == 0x123456789ABCULL);

    // Verify OrbisVideoOutEventHint as well.
    constexpr u64 raw_hint =
        (0x06ULL) | (0x01ULL << 8) | (0x00CAFEBABE12ULL << 16);
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wmissing-field-initializers"
#pragma GCC diagnostic ignored "-Woverflow"
    auto broken_hint = static_cast<OrbisVideoOutEventHint>(raw_hint);
#pragma GCC diagnostic pop
    assert(broken_hint.video_id == 0);
    assert(broken_hint.flip_arg == 0);

    auto fixed_hint = std::bit_cast<OrbisVideoOutEventHint>(raw_hint);
    assert(fixed_hint.event_id == 0x06ULL);
    assert(fixed_hint.video_id == 0x01ULL);
    assert(fixed_hint.flip_arg == 0x00CAFEBABE12ULL);
    return 0;
}
"""
        compile_and_run_cpp23(self, harness, "test_bit_cast_cpp23")


class TestVideoOutDriverFixes761(unittest.TestCase):
    def setUp(self):
        self.drv_src = (VIDEOOUT_DIR / "driver.cpp").read_text(encoding="utf-8")
        self.vo_src = (VIDEOOUT_DIR / "video_out.cpp").read_text(encoding="utf-8")

    def test_close_validates_handle_and_uses_scoped_lock(self):
        close_fn = extract_function(self.drv_src, r"void VideoOutDriver::Close\(")
        self.assertIn("auto* port = GetPort(handle);", close_fn)
        self.assertRegex(close_fn, r"if\s*\(\s*!port\s*\)\s*\{\s*return;\s*\}")
        self.assertIn("std::scoped_lock lock{mutex, port->port_mutex, port->vo_mutex};", close_fn)

    def test_event_vectors_mutex_protected(self):
        flip_fn = extract_function(self.drv_src, r"void VideoOutDriver::Flip\(")
        self.assertIn("flip_events = port->flip_events;", flip_fn)
        self.assertIn("port->port_mutex", flip_fn)

        add_flip = extract_function(self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutAddFlipEvent\(")
        self.assertIn("std::scoped_lock lock{port->port_mutex};", add_flip)

        add_vblank = extract_function(self.vo_src, r"s32 PS4_SYSV_ABI sceVideoOutAddVblankEvent\(")
        self.assertIn("std::scoped_lock lock{port->vo_mutex};", add_vblank)

        present_fn = extract_function(self.drv_src, r"void VideoOutDriver::PresentThread\(")
        self.assertIn("vblank_events = main_port.vblank_events;", present_fn)
        # Ensure TriggerEvent is called after the vo_mutex scoped block ends
        vo_lock_idx = present_fn.index("std::scoped_lock lock{main_port.vo_mutex};")
        notify_idx = present_fn.index("main_port.vblank_cv.notify_all();")
        trigger_idx = present_fn.index("equeue->TriggerEvent(")
        self.assertLess(vo_lock_idx, notify_idx)
        self.assertLess(notify_idx, trigger_idx)

    def test_register_unregister_change_buffer_bounds_checks(self):
        reg_fn = extract_function(self.drv_src, r"int VideoOutDriver::RegisterBuffers\(")
        self.assertIn("if (addresses == nullptr || attribute == nullptr)", reg_fn)
        self.assertIn("startIndex < 0 || bufferNum <= 0", reg_fn)
        self.assertIn("startIndex > max_buffers - bufferNum", reg_fn)

        unreg_fn = extract_function(self.drv_src, r"int VideoOutDriver::UnregisterBuffers\(")
        self.assertIn("attributeIndex < 0 || attributeIndex >= static_cast<s32>(MaxDisplayBufferGroups)", unreg_fn)

        chg_fn = extract_function(self.drv_src, r"int VideoOutDriver::ChangeBufferAttribute\(")
        self.assertIn("attributeIndex < 0 || attributeIndex >= static_cast<s32>(MaxDisplayBufferGroups)", chg_fn)

    def test_cpp23_buffer_bounds_and_overflow_rejection(self):
        harness = r"""
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <limits>

using s32 = std::int32_t;
constexpr std::size_t MaxDisplayBuffers = 16;
constexpr std::size_t MaxDisplayBufferGroups = 4;

static bool validate_register_range(s32 startIndex, s32 bufferNum) {
    constexpr s32 max_buffers = static_cast<s32>(MaxDisplayBuffers);
    if (startIndex < 0 || bufferNum <= 0 || bufferNum > max_buffers ||
        startIndex > max_buffers - bufferNum) {
        return false;
    }
    return true;
}

static bool validate_attribute_index(s32 attributeIndex) {
    if (attributeIndex < 0 || attributeIndex >= static_cast<s32>(MaxDisplayBufferGroups)) {
        return false;
    }
    return true;
}

int main() {
    constexpr s32 IMAX = std::numeric_limits<s32>::max();
    constexpr s32 IMIN = std::numeric_limits<s32>::min();

    // Valid ranges
    assert(validate_register_range(0, 1));
    assert(validate_register_range(0, 16));
    assert(validate_register_range(15, 1));
    assert(validate_register_range(8, 8));

    // Negative startIndex or non-positive bufferNum
    assert(!validate_register_range(-1, 1));
    assert(!validate_register_range(IMIN, 1));
    assert(!validate_register_range(0, 0));
    assert(!validate_register_range(0, -1));
    assert(!validate_register_range(0, IMIN));

    // Overflow & out-of-range
    assert(!validate_register_range(0, 17));
    assert(!validate_register_range(15, 2));
    assert(!validate_register_range(16, 1));
    assert(!validate_register_range(IMAX, 1));
    assert(!validate_register_range(1, IMAX));
    assert(!validate_register_range(IMAX, IMAX));

    // Attribute index bounds
    assert(!validate_attribute_index(-1));
    assert(!validate_attribute_index(IMIN));
    assert(validate_attribute_index(0));
    assert(validate_attribute_index(3));
    assert(!validate_attribute_index(4));
    assert(!validate_attribute_index(IMAX));
    return 0;
}
"""
        compile_and_run_cpp23(self, harness, "test_driver_bounds_cpp23")


class TestEqueueFixes762(unittest.TestCase):
    def setUp(self):
        self.eqh_src = (KERNEL_DIR / "equeue.h").read_text(encoding="utf-8")
        self.eqc_src = (KERNEL_DIR / "equeue.cpp").read_text(encoding="utf-8")

    def test_poll_path_acquires_mutex_and_unified_small_timer_wait(self):
        wait_fn = extract_function(self.eqc_src, r"int EqueueInternal::WaitForEvents\(")
        self.assertRegex(
            wait_fn,
            r"if\s*\(\s*timo\s*!=\s*nullptr\s*&&\s*\*timo\s*==\s*0\s*\)\s*\{[^}]*std::scoped_lock\s+lock\{m_mutex\};",
        )
        # No separate HasSmallTimer() -> WaitForSmallTimer() TOCTOU path
        self.assertNotIn("WaitForSmallTimer(", wait_fn)
        self.assertIn("CollectTriggeredEventsLocked(", wait_fn)
        self.assertIn("m_closed", wait_fn)
        self.assertIn("m_small_timer_generation", wait_fn)

        add_ev = extract_function(self.eqc_src, r"bool EqueueInternal::AddEvent\(")
        self.assertIn("if (m_closed)", add_ev)
        sched_ev = extract_function(self.eqc_src, r"bool EqueueInternal::ScheduleEvent\(")
        self.assertIn("if (m_closed)", sched_ev)
        add_st = extract_function(self.eqc_src, r"bool EqueueInternal::AddSmallTimer\(")
        self.assertIn("if (m_closed)", add_st)
        self.assertIn("++m_small_timer_generation;", add_st)

        del_hr = extract_function(self.eqc_src, r"int PS4_SYSV_ABI sceKernelDeleteHRTimerEvent\(")
        self.assertIn("equeue->RemoveSmallTimer(id) ||", del_hr)
        self.assertIn("equeue->RemoveEvent(id, OrbisKernelEvent::Filter::HrTimer)", del_hr)
        self.assertNotIn("HasSmallTimer()", del_hr)

    def test_shared_ptr_lifetime_and_weak_ptr_timer_callback(self):
        self.assertIn(
            "class EqueueInternal : public std::enable_shared_from_this<EqueueInternal>",
            self.eqh_src,
        )
        self.assertIn("std::shared_ptr<EqueueInternal> GetEqueue(OrbisKernelEqueue eq);", self.eqh_src)
        self.assertIn("std::unordered_map<s32, std::shared_ptr<EqueueInternal>> map;", self.eqc_src)

        del_eq = extract_function(self.eqc_src, r"int PS4_SYSV_ABI sceKernelDeleteEqueue\(")
        self.assertIn("kqueues.erase(", del_eq)
        self.assertIn("equeue->Close();", del_eq)
        self.assertNotIn("delete kqueues", del_eq)

        sched_fn = extract_function(self.eqc_src, r"bool EqueueInternal::ScheduleEvent\(")
        self.assertIn("std::weak_ptr<EqueueInternal>", sched_fn)
        self.assertIn("weak_from_this()", sched_fn)
        self.assertIn("weak_self.lock()", sched_fn)

    def test_wait_equeue_and_hrtimer_validation_and_unsigned_bintime(self):
        wait_api = extract_function(self.eqc_src, r"int PS4_SYSV_ABI sceKernelWaitEqueue\(")
        self.assertIn("if (ev == nullptr || out == nullptr)", wait_api)
        # Ensure null check precedes any write to *out
        self.assertLess(wait_api.index("out == nullptr"), wait_api.index("*out = 0;"))

        add_hr = extract_function(self.eqc_src, r"s32 PS4_SYSV_ABI sceKernelAddHRTimerEvent\(")
        self.assertIn("if (ts == nullptr)", add_hr)
        self.assertIn("ts->tv_sec < 0 || ts->tv_nsec < 0 || ts->tv_nsec >= 1000000000", add_hr)
        self.assertIn("TimespecOverflowsNanoseconds(ts->tv_sec, ts->tv_nsec)", add_hr)
        self.assertIn("static_cast<u64>(ts->tv_nsec) * 0x44b82fa09ULL", add_hr)
        self.assertNotIn("ts->tv_nsec * 0x44b82fa09;", add_hr)

        self.assertIn("u64 frac;", self.eqh_src)

    def test_cpp23_hrtimer_bintime_no_signed_overflow(self):
        harness = r"""
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdlib>

using s64 = std::int64_t;
using u64 = std::uint64_t;

struct OrbisKernelBintime {
    s64 sec;
    u64 frac;
};

static s64 roundtrip_nsec(s64 tv_nsec) {
    const u64 frac = static_cast<u64>(tv_nsec) * 0x44b82fa09ULL;
    OrbisKernelBintime bt{0, frac};
    return static_cast<s64>((1000000000ULL * (bt.frac >> 32)) >> 32);
}

int main() {
    const s64 cases[] = {
        0,
        1,
        1000,
        1'199'999,
        1'200'000,
        499'999'999,
        500'000'000,
        500'000'001,
        750'000'000,
        999'999'998,
        999'999'999,
    };
    for (s64 ns : cases) {
        s64 rt = roundtrip_nsec(ns);
        assert(rt >= 0);
        assert(rt <= ns);
        assert(ns - rt <= 2);
    }

    // Also verify tv_sec * 1e9 + tv_nsec overflow boundary
    constexpr s64 NS_PER_SEC = 1000000000LL;
    constexpr s64 MAX_S64 = INT64_MAX;
    auto overflows = [](s64 sec, s64 nsec) {
        if (sec < 0 || nsec < 0 || nsec >= NS_PER_SEC) return true;
        return sec > (MAX_S64 - nsec) / NS_PER_SEC;
    };
    assert(!overflows(0, 0));
    assert(!overflows(MAX_S64 / NS_PER_SEC, MAX_S64 % NS_PER_SEC));
    assert(overflows(MAX_S64 / NS_PER_SEC, (MAX_S64 % NS_PER_SEC) + 1));
    assert(overflows((MAX_S64 / NS_PER_SEC) + 1, 0));
    assert(overflows(MAX_S64, 0));
    assert(overflows(-1, 0));
    assert(overflows(0, -1));
    assert(overflows(0, NS_PER_SEC));
    return 0;
}
"""
        compile_and_run_cpp23(self, harness, "test_bintime_cpp23")

    def test_cpp23_concurrent_equeue_wait_trigger_smalltimer_delete(self):
        harness = r"""
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <thread>
#include <unordered_map>
#include <vector>

using u32 = std::uint32_t;
using u64 = std::uint64_t;
using s16 = std::int16_t;
using s32 = std::int32_t;

struct Event {
    u64 ident = 0;
    s16 filter = 0;
    bool triggered = false;
};

class MiniEqueue : public std::enable_shared_from_this<MiniEqueue> {
    struct SmallTimer {
        u64 ident;
        std::chrono::steady_clock::time_point added;
        std::chrono::nanoseconds interval;
    };

public:
    void AddEvent(u64 id, s16 filter) {
        std::scoped_lock lock{m_mutex};
        m_events.push_back(Event{id, filter, false});
    }

    void AddSmallTimer(u64 id, std::chrono::nanoseconds interval) {
        {
            std::scoped_lock lock{m_mutex};
            if (m_closed) return;
            m_small_timers[id] = SmallTimer{id, std::chrono::steady_clock::now(), interval};
            ++m_small_timer_generation;
        }
        m_cond.notify_all();
    }

    bool TriggerEvent(u64 id, s16 filter) {
        bool found = false;
        {
            std::scoped_lock lock{m_mutex};
            for (auto& e : m_events) {
                if (e.ident == id && e.filter == filter) {
                    e.triggered = true;
                    found = true;
                }
            }
        }
        m_cond.notify_all();
        return found;
    }

    void Close() {
        {
            std::scoped_lock lock{m_mutex};
            m_closed = true;
            m_events.clear();
            m_small_timers.clear();
        }
        m_cond.notify_all();
    }

    int WaitForEvents(u64* out_ids, int num, const u32* timo) {
        if (timo != nullptr && *timo == 0) {
            std::scoped_lock lock{m_mutex};
            auto dummy = std::chrono::steady_clock::time_point::max();
            return CollectLocked(out_ids, num, std::chrono::steady_clock::now(), dummy);
        }
        const auto start = std::chrono::steady_clock::now();
        const bool has_timeout = (timo != nullptr && *timo != 0);
        const auto wait_end = has_timeout ? start + std::chrono::microseconds{*timo}
                                          : std::chrono::steady_clock::time_point::max();
        std::unique_lock lock{m_mutex};
        while (true) {
            const auto now = std::chrono::steady_clock::now();
            auto next_small = std::chrono::steady_clock::time_point::max();
            const int count = CollectLocked(out_ids, num, now, next_small);
            if (count > 0 || m_closed) {
                return count;
            }
            if (has_timeout && now >= wait_end) {
                return 0;
            }
            const bool has_small = next_small != std::chrono::steady_clock::time_point::max();
            const auto wake_deadline = std::min(wait_end, next_small);
            if (!has_small) {
                auto pred = [&] {
                    if (m_closed || !m_small_timers.empty()) return true;
                    return std::ranges::any_of(m_events, [](const auto& e) { return e.triggered; });
                };
                if (!has_timeout) {
                    m_cond.wait(lock, pred);
                } else {
                    m_cond.wait_until(lock, wait_end, pred);
                }
            } else if (wake_deadline > now + std::chrono::microseconds{100}) {
                const u64 gen = m_small_timer_generation;
                m_cond.wait_until(lock, wake_deadline - std::chrono::microseconds{50}, [&] {
                    if (m_closed || m_small_timer_generation != gen) return true;
                    return std::ranges::any_of(m_events, [](const auto& e) { return e.triggered; });
                });
            } else {
                lock.unlock();
                std::this_thread::yield();
                lock.lock();
            }
        }
    }

private:
    int CollectLocked(u64* out_ids, int num, std::chrono::steady_clock::time_point now,
                      std::chrono::steady_clock::time_point& next_small) {
        int count = 0;
        for (auto& e : m_events) {
            if (e.triggered && count < num) {
                out_ids[count++] = e.ident;
                e.triggered = false;
            }
        }
        for (auto it = m_small_timers.begin(); it != m_small_timers.end();) {
            if (now - it->second.added >= it->second.interval) {
                if (count < num) {
                    out_ids[count++] = it->second.ident;
                    it = m_small_timers.erase(it);
                    continue;
                }
                next_small = std::min(next_small, now);
                ++it;
            } else {
                next_small = std::min(next_small, it->second.added + it->second.interval);
                ++it;
            }
        }
        return count;
    }

    std::mutex m_mutex;
    std::condition_variable m_cond;
    std::vector<Event> m_events;
    std::unordered_map<u64, SmallTimer> m_small_timers;
    u64 m_small_timer_generation = 0;
    bool m_closed = false;
};

int main() {
    // 1. Small timer must NOT starve normal m_events.
    {
        auto eq = std::make_shared<MiniEqueue>();
        eq->AddEvent(42, -11);
        // Add a 200ms small timer; normal event fires at 10ms.
        eq->AddSmallTimer(99, std::chrono::milliseconds{200});
        std::thread trigger([eq] {
            std::this_thread::sleep_for(std::chrono::milliseconds{10});
            eq->TriggerEvent(42, -11);
        });
        u64 ids[4]{};
        u32 timo = 500'000; // 500ms
        auto t0 = std::chrono::steady_clock::now();
        int n = eq->WaitForEvents(ids, 4, &timo);
        auto elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                              std::chrono::steady_clock::now() - t0)
                              .count();
        trigger.join();
        assert(n == 1 && ids[0] == 42);
        assert(elapsed_ms < 150); // woke on normal event well before 200ms small timer
    }

    // 2. Concurrent poll (*timo == 0) + TriggerEvent must be race-free.
    {
        auto eq = std::make_shared<MiniEqueue>();
        eq->AddEvent(7, -11);
        std::atomic<bool> stop{false};
        std::thread trig([eq, &stop] {
            for (int i = 0; i < 500; ++i) {
                eq->TriggerEvent(7, -11);
            }
            stop.store(true);
        });
        int seen = 0;
        u32 zero = 0;
        u64 ids[2]{};
        while (!stop.load()) {
            seen += eq->WaitForEvents(ids, 2, &zero);
        }
        seen += eq->WaitForEvents(ids, 2, &zero);
        trig.join();
        assert(seen >= 1);
    }

    // 3. DeleteEqueue (erase + Close) wakes blocked waiter cleanly and expires weak_ptr.
    {
        auto eq = std::make_shared<MiniEqueue>();
        std::weak_ptr<MiniEqueue> weak = eq;
        std::atomic<int> wait_ret{-1};
        std::thread waiter([eq, &wait_ret] {
            u64 ids[2]{};
            wait_ret.store(eq->WaitForEvents(ids, 2, nullptr));
        });
        std::this_thread::sleep_for(std::chrono::milliseconds{15});
        eq->Close();
        eq.reset();
        waiter.join();
        assert(wait_ret.load() == 0);
        assert(weak.expired());
    }

    // 4. Adding a shorter small timer concurrently wakes WaitForEvents promptly.
    {
        auto eq = std::make_shared<MiniEqueue>();
        eq->AddSmallTimer(100, std::chrono::milliseconds{400});
        std::thread adder([eq] {
            std::this_thread::sleep_for(std::chrono::milliseconds{10});
            eq->AddSmallTimer(101, std::chrono::milliseconds{15});
        });
        u64 ids[4]{};
        u32 timo = 800'000;
        auto t0 = std::chrono::steady_clock::now();
        int n = eq->WaitForEvents(ids, 4, &timo);
        auto elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                              std::chrono::steady_clock::now() - t0)
                              .count();
        adder.join();
        assert(n == 1 && ids[0] == 101);
        assert(elapsed_ms < 200);
    }
    return 0;
}
"""
        compile_and_run_cpp23(self, harness, "test_equeue_concurrency_cpp23")


class TestGnmDriverFixes763(unittest.TestCase):
    def setUp(self):
        self.gnm_src = (GNM_DIR / "gnmdriver.cpp").read_text(encoding="utf-8")

    def test_draw_indirect_multi_header_count_is_6(self):
        fn = extract_function(self.gnm_src, r"s32 PS4_SYSV_ABI sceGnmDrawIndirectMulti\(")
        self.assertRegex(
            fn,
            r"WriteHeader<PM4ItOpcode::DrawIndirectMulti>\(\s*cmdbuf,\s*6,",
        )
        self.assertNotRegex(
            fn,
            r"WriteHeader<PM4ItOpcode::DrawIndirectMulti>\(\s*cmdbuf,\s*4,",
        )

    def test_submit_and_flip_and_patch_flip_request_guards(self):
        submit_fn = extract_function(
            self.gnm_src, r"s32 PS4_SYSV_ABI sceGnmSubmitAndFlipCommandBuffersForWorkload\("
        )
        self.assertIn("if (count == 0 || !dcb_gpu_addrs || !dcb_sizes_in_bytes)", submit_fn)
        self.assertIn("(dcb_sizes_in_bytes[i] & 3u) != 0", submit_fn)
        self.assertIn("(ccb_sizes_in_bytes[i] & 3u) != 0", submit_fn)
        self.assertIn("if (patch_result != ORBIS_OK)", submit_fn)
        self.assertIn("ORBIS_GNM_ERROR_SUBMISSION_FAILED_INVALID_ARGUMENT", submit_fn)

        patch_fn = extract_function(self.gnm_src, r"static inline s32 PatchFlipRequest\(")
        self.assertIn("if (cmdbuf == nullptr || size < 64)", patch_fn)
        self.assertIn(
            "ORBIS_GNM_ERROR_SUBMISSION_AND_FLIP_FAILED_INVALID_COMMAND_BUFFER", patch_fn
        )
        self.assertLess(patch_fn.index("size < 64"), patch_fn.index("cmdbuf += size - 64;"))

    def test_compute_queue_vqid_bounds_and_allocation_checks(self):
        ding = extract_function(self.gnm_src, r"void PS4_SYSV_ABI sceGnmDingDong\(")
        self.assertIn("gnm_vqid == 0 || gnm_vqid > Liverpool::NumComputeRings", ding)
        self.assertIn("liverpool->asc_queues.is_allocated(Common::SlotId{vqid})", ding)

        unmap = extract_function(self.gnm_src, r"int PS4_SYSV_ABI sceGnmUnmapComputeQueue\(")
        self.assertIn("vqid == 0 || vqid > Liverpool::NumComputeRings", unmap)
        self.assertIn("std::scoped_lock lk{m_submit_lock};", unmap)
        self.assertIn("liverpool->asc_queues.is_allocated(Common::SlotId{vqid - 1})", unmap)

        map_q = extract_function(self.gnm_src, r"int PS4_SYSV_ABI sceGnmMapComputeQueue\(")
        self.assertIn("read_ptr_addr == nullptr", map_q)
        self.assertIn("std::scoped_lock lk{m_submit_lock};", map_q)
        self.assertIn("if (vqid.index >= Liverpool::NumComputeRings)", map_q)
        self.assertIn("liverpool->asc_queues.erase(vqid);", map_q)

    def test_gnm_add_and_delete_eq_event_use_shared_ptr_and_raw_uid(self):
        add_eq = extract_function(self.gnm_src, r"s32 PS4_SYSV_ABI sceGnmAddEqEvent\(")
        self.assertIn("std::weak_ptr<EqueueInternal>", add_eq)
        self.assertIn("equeue.get()", add_eq)

        del_eq = extract_function(self.gnm_src, r"s32 PS4_SYSV_ABI sceGnmDeleteEqEvent\(")
        self.assertIn("equeue.get()", del_eq)

    def test_cpp23_patch_flip_and_vqid_bounds_behavior(self):
        harness = r"""
#include <array>
#include <cassert>
#include <cstdint>

using u32 = std::uint32_t;
using s32 = std::int32_t;

constexpr u32 NumComputeRings = 64;
constexpr s32 ORBIS_OK = 0;
constexpr s32 ERR_INVALID_CB = static_cast<s32>(0x80D11080u);
constexpr s32 ERR_INVALID_ARG = static_cast<s32>(0x80D11000u);
constexpr s32 ERR_INVALID_QID = static_cast<s32>(0x80D17001u);

static s32 check_patch_flip(u32* cmdbuf, u32 size) {
    if (cmdbuf == nullptr || size < 64) {
        return ERR_INVALID_CB;
    }
    u32* tail = cmdbuf + (size - 64);
    return *tail == 0xc03e1000u ? ORBIS_OK : ERR_INVALID_CB;
}

static s32 check_submit_args(u32 count, u32* const* addrs, const u32* sizes) {
    if (count == 0 || !addrs || !sizes) {
        return ERR_INVALID_ARG;
    }
    return ORBIS_OK;
}

struct MockQueues {
    std::array<bool, NumComputeRings> allocated{};

    bool is_allocated(u32 idx) const {
        return idx < NumComputeRings && allocated[idx];
    }

    s32 unmap(u32 vqid) {
        if (vqid == 0 || vqid > NumComputeRings || !is_allocated(vqid - 1)) {
            return ERR_INVALID_QID;
        }
        allocated[vqid - 1] = false;
        return ORBIS_OK;
    }

    bool ding_dong(u32 gnm_vqid) const {
        if (gnm_vqid == 0 || gnm_vqid > NumComputeRings) {
            return false;
        }
        return is_allocated(gnm_vqid - 1);
    }
};

int main() {
    std::array<u32, 64> buf{};
    buf[0] = 0xc03e1000u;

    // PatchFlipRequest guards
    assert(check_patch_flip(nullptr, 64) == ERR_INVALID_CB);
    assert(check_patch_flip(buf.data(), 0) == ERR_INVALID_CB);
    assert(check_patch_flip(buf.data(), 63) == ERR_INVALID_CB);
    assert(check_patch_flip(buf.data(), 64) == ORBIS_OK);

    // SubmitAndFlip count == 0 guard
    u32* ptrs[1] = {buf.data()};
    u32 sizes[1] = {256};
    assert(check_submit_args(0, ptrs, sizes) == ERR_INVALID_ARG);
    assert(check_submit_args(1, nullptr, sizes) == ERR_INVALID_ARG);
    assert(check_submit_args(1, ptrs, nullptr) == ERR_INVALID_ARG);
    assert(check_submit_args(1, ptrs, sizes) == ORBIS_OK);

    // vqid bounds (0, 1, NumComputeRings, NumComputeRings + 1)
    MockQueues q;
    assert(q.unmap(0) == ERR_INVALID_QID);
    assert(q.unmap(1) == ERR_INVALID_QID);
    assert(q.unmap(NumComputeRings) == ERR_INVALID_QID);
    assert(q.unmap(NumComputeRings + 1) == ERR_INVALID_QID);
    assert(!q.ding_dong(0));
    assert(!q.ding_dong(NumComputeRings + 1));

    q.allocated[0] = true;
    q.allocated[NumComputeRings - 1] = true;
    assert(q.ding_dong(1));
    assert(q.ding_dong(NumComputeRings));
    assert(q.unmap(1) == ORBIS_OK);
    assert(!q.ding_dong(1));
    assert(q.unmap(NumComputeRings) == ORBIS_OK);
    assert(!q.ding_dong(NumComputeRings));
    return 0;
}
"""
        compile_and_run_cpp23(self, harness, "test_gnm_bounds_cpp23")


if __name__ == "__main__":
    unittest.main()
