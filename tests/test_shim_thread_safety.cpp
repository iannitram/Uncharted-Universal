// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for GPU shim thread-safety fixes: cached display refresh rate (#792) and atomic text_entry_active (#793).
// How it fits: Built as shim-thread-safety-test via gpu/CMakeLists.txt; directly exercises gpu/shim/bbport_display_refresh.h and atomic overlay flag semantics.
// What to read next: gpu/shim/bbport_display_refresh.h, gpu/shim/bbgpu.cpp, and gpu/shim/bbport_overlay.cpp.
#include <atomic>
#include <cassert>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "bbport_display_refresh.h"

namespace {

void TestNormalizeRefreshHz() {
    using BbDisplayRefresh::NormalizeHz;

    // Missing / invalid / non-finite refresh rates fall back to 60 Hz.
    assert(NormalizeHz(0.0f) == 60u);
    assert(NormalizeHz(-1.0f) == 60u);
    assert(NormalizeHz(-60.0f) == 60u);
    assert(NormalizeHz(std::numeric_limits<float>::quiet_NaN()) == 60u);
    assert(NormalizeHz(std::numeric_limits<float>::infinity()) == 60u);
    assert(NormalizeHz(-std::numeric_limits<float>::infinity()) == 60u);

    // Sub-60 Hz displays clamp to the 60 Hz vblank floor.
    assert(NormalizeHz(24.0f) == 60u);
    assert(NormalizeHz(30.0f) == 60u);
    assert(NormalizeHz(50.0f) == 60u);
    assert(NormalizeHz(59.4f) == 60u);

    // Standard and fractional NTSC/high-refresh rates round to nearest integer.
    assert(NormalizeHz(59.94f) == 60u);
    assert(NormalizeHz(60.0f) == 60u);
    assert(NormalizeHz(60.4f) == 60u);
    assert(NormalizeHz(60.5f) == 61u);
    assert(NormalizeHz(75.0f) == 75u);
    assert(NormalizeHz(90.0f) == 90u);
    assert(NormalizeHz(119.88f) == 120u);
    assert(NormalizeHz(120.0f) == 120u);
    assert(NormalizeHz(144.0f) == 144u);
    assert(NormalizeHz(165.0f) == 165u);
    assert(NormalizeHz(240.0f) == 240u);
    assert(NormalizeHz(360.0f) == 360u);

    // Huge finite values clamp cleanly without UB.
    assert(NormalizeHz(1e20f) == std::numeric_limits<uint32_t>::max());
}

void TestRefreshCacheLifecycleAndConcurrency() {
    BbDisplayRefresh::Cache cache;

    // Default before any SDL video query (e.g. external surface or early read) is 60 Hz.
    assert(cache.Load() == 60u);

    // Storing from the simulated bb:window thread updates the cached value.
    assert(cache.StoreRaw(144.0f) == 144u);
    assert(cache.Load() == 144u);

    // Null SDL_DisplayMode (passed as 0.0f) or negative rate falls back to 60 Hz.
    assert(cache.StoreRaw(0.0f) == 60u);
    assert(cache.Load() == 60u);
    assert(cache.StoreRaw(-120.0f) == 60u);
    assert(cache.Load() == 60u);

    // Startup handoff: bb:window caches refresh rate before signaling g_window_ready.
    cache.ResetForTest();
    std::mutex ready_mutex;
    std::condition_variable ready_cv;
    bool ready = false;

    std::thread window_thread([&] {
        cache.StoreRaw(119.88f);
        {
            std::scoped_lock lock{ready_mutex};
            ready = true;
        }
        ready_cv.notify_all();
    });

    {
        std::unique_lock lock{ready_mutex};
        ready_cv.wait(lock, [&] { return ready; });
    }
    assert(cache.Load() == 120u);
    window_thread.join();

    // Concurrent writer + multiple reader threads observe only valid published rates.
    constexpr uint32_t kRates[] = {60u, 120u, 144u, 240u};
    std::atomic<bool> done{false};
    std::vector<std::thread> readers;
    for (int r = 0; r < 4; ++r) {
        readers.emplace_back([&] {
            while (!done.load(std::memory_order_acquire)) {
                const uint32_t hz = cache.Load();
                assert(hz == 60u || hz == 120u || hz == 144u || hz == 240u);
            }
        });
    }
    for (int i = 0; i < 20000; ++i) {
        cache.StoreRaw(static_cast<float>(kRates[i % 4]));
    }
    done.store(true, std::memory_order_release);
    for (auto& t : readers) {
        t.join();
    }
}

void TestOverlayTextEntryAtomicSemantics() {
    // Models gpu/shim/bbport_overlay.cpp (#793):
    // - bb:window writes prompt/text under imgui_mutex, then stores text_entry_active (release).
    // - PresentThread (Visible()) and pad thread (CapturesInput()) read text_entry_active lock-free (acquire).
    // - PresentThread (Render()) locks imgui_mutex and checks text_entry_active (acquire) before reading prompt/text.
    std::mutex imgui_mutex;
    std::atomic<bool> text_entry_active{false};
    std::string text_entry_prompt;
    std::string text_entry_text;

    auto set_text_entry = [&](bool active, const std::string& prompt, const std::string& text) {
        std::scoped_lock lock{imgui_mutex};
        text_entry_prompt = prompt;
        text_entry_text = text;
        text_entry_active.store(active, std::memory_order_release);
    };
    auto captures_input = [&]() -> bool {
        return text_entry_active.load(std::memory_order_acquire);
    };

    assert(!captures_input());
    set_text_entry(true, "Profile", "Player1");
    assert(captures_input());
    set_text_entry(false, "", "");
    assert(!captures_input());

    std::atomic<bool> done{false};
    std::atomic<uint64_t> visible_true_count{0};
    std::atomic<uint64_t> render_checked_count{0};

    // Lock-free reader threads (Visible / CapturesInput).
    std::thread pad_thread([&] {
        while (!done.load(std::memory_order_acquire)) {
            if (captures_input()) {
                visible_true_count.fetch_add(1, std::memory_order_relaxed);
            }
        }
    });

    // PresentThread: fast lock-free Visible() check followed by mutex-guarded Render() check.
    std::thread present_thread([&] {
        while (!done.load(std::memory_order_acquire)) {
            if (!text_entry_active.load(std::memory_order_acquire)) {
                continue;
            }
            std::scoped_lock lock{imgui_mutex};
            if (text_entry_active.load(std::memory_order_acquire)) {
                assert(text_entry_prompt == "Name");
                assert(!text_entry_text.empty());
                render_checked_count.fetch_add(1, std::memory_order_relaxed);
            }
        }
    });

    for (int i = 0; i < 10000; ++i) {
        set_text_entry(true, "Name", "Entry");
        set_text_entry(false, "", "");
    }
    done.store(true, std::memory_order_release);
    pad_thread.join();
    present_thread.join();

    assert(!captures_input());
    // Sanity check that threads actually executed without warning/deadlock.
    (void)visible_true_count.load(std::memory_order_relaxed);
    (void)render_checked_count.load(std::memory_order_relaxed);
}

} // namespace

int main() {
    TestNormalizeRefreshHz();
    TestRefreshCacheLifecycleAndConcurrency();
    TestOverlayTextEntryAtomicSemantics();
    std::printf("shim-thread-safety-test: all assertions passed (3/3 suites)\n");
    return 0;
}
