// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Verifies TemporalUpscaler latch state transitions and view_cache teardown ordering/destruction.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with video_core/renderer_vulkan/vk_temporal_upscaler.h, atomic.
// What to read next: docs/code-map.md and build.sh.

#include "video_core/renderer_vulkan/vk_temporal_upscaler.h"

#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <vector>

namespace {

struct MockViewEntry {
    vk::Image image{};
    u64 uid = 0;
    vk::Format format{};
    vk::ImageAspectFlags aspect{};
    vk::ImageView view{};
    u64 last_use = 0;
};

vk::ImageView FakeView(std::uintptr_t id) {
    return vk::ImageView(reinterpret_cast<VkImageView>(id));
}

void TestViewCacheTeardown() {
    // 1. Empty cache with needs_finish=false: finish() is NOT called, 0 views destroyed.
    {
        std::array<MockViewEntry, 6> cache{};
        assert(!Vulkan::HasCachedViews(cache));
        int finish_calls = 0;
        std::vector<vk::ImageView> destroyed;
        const std::size_t n = Vulkan::DestroyCachedViews(
            cache, false, [&] { ++finish_calls; },
            [&](vk::ImageView v) { destroyed.push_back(v); });
        assert(n == 0);
        assert(finish_calls == 0);
        assert(destroyed.empty());
    }

    // 2. Empty cache with needs_finish=true: finish() IS called once, 0 views destroyed.
    {
        std::array<MockViewEntry, 6> cache{};
        int finish_calls = 0;
        std::vector<vk::ImageView> destroyed;
        const std::size_t n = Vulkan::DestroyCachedViews(
            cache, true, [&] { ++finish_calls; },
            [&](vk::ImageView v) { destroyed.push_back(v); });
        assert(n == 0);
        assert(finish_calls == 1);
        assert(destroyed.empty());
    }

    // 3. Populated cache (sparse) with needs_finish=false: finish() MUST run before any destroy.
    {
        std::array<MockViewEntry, 6> cache{};
        cache[1].view = FakeView(0x101);
        cache[1].uid = 11;
        cache[1].last_use = 1;
        cache[4].view = FakeView(0x104);
        cache[4].uid = 44;
        cache[4].last_use = 2;
        assert(Vulkan::HasCachedViews(cache));

        int finish_calls = 0;
        std::vector<vk::ImageView> destroyed;
        const std::size_t n = Vulkan::DestroyCachedViews(
            cache, false,
            [&] {
                assert(destroyed.empty()); // finish must precede destruction
                ++finish_calls;
            },
            [&](vk::ImageView v) {
                assert(finish_calls == 1);
                destroyed.push_back(v);
            });
        assert(n == 2);
        assert(finish_calls == 1);
        assert(destroyed.size() == 2);
        assert(destroyed[0] == FakeView(0x101));
        assert(destroyed[1] == FakeView(0x104));
        assert(!Vulkan::HasCachedViews(cache));
        for (const auto& entry : cache) {
            assert(!entry.view);
            assert(entry.uid == 0);
            assert(entry.last_use == 0);
        }

        // Second teardown is a no-op (no double destroy, no extra finish).
        const std::size_t n2 = Vulkan::DestroyCachedViews(
            cache, false, [&] { ++finish_calls; },
            [&](vk::ImageView v) { destroyed.push_back(v); });
        assert(n2 == 0);
        assert(finish_calls == 1);
        assert(destroyed.size() == 2);
    }

    // 4. Full 6-entry cache with needs_finish=true: finish() runs once, all 6 views destroyed.
    {
        std::array<MockViewEntry, 6> cache{};
        for (std::size_t i = 0; i < cache.size(); ++i) {
            cache[i].view = FakeView(0x200 + i);
            cache[i].uid = i + 1;
            cache[i].last_use = i + 10;
        }
        assert(Vulkan::HasCachedViews(cache));

        int finish_calls = 0;
        std::vector<vk::ImageView> destroyed;
        const std::size_t n = Vulkan::DestroyCachedViews(
            cache, true, [&] { ++finish_calls; },
            [&](vk::ImageView v) {
                assert(finish_calls == 1);
                destroyed.push_back(v);
            });
        assert(n == 6);
        assert(finish_calls == 1);
        assert(destroyed.size() == 6);
        for (std::size_t i = 0; i < cache.size(); ++i) {
            assert(destroyed[i] == FakeView(0x200 + i));
            assert(!cache[i].view);
            assert(cache[i].uid == 0);
            assert(cache[i].last_use == 0);
        }
        assert(!Vulkan::HasCachedViews(cache));
    }
}

} // namespace

int main() {
    std::atomic<int> in_use{1};
    bool failed = true;
    bool fsr4_failed = true;
    bool dlss_failed = true;
    bool xess_failed = false;

    // Keeping the same upscaler does not clear failure flags or report a switch.
    assert(!Vulkan::LatchUpscalerChoice(1, in_use, failed, fsr4_failed, dlss_failed, xess_failed));
    assert(in_use.load() == 1);
    assert(failed);
    assert(fsr4_failed);
    assert(dlss_failed);

    // Switching to another upscaler (e.g. DLSS -> TAA) latches the new choice and resets flags.
    xess_failed = true;
    assert(Vulkan::LatchUpscalerChoice(2, in_use, failed, fsr4_failed, dlss_failed, xess_failed));
    assert(in_use.load() == 2);
    assert(!failed);
    assert(!fsr4_failed);
    assert(!dlss_failed);
    assert(!xess_failed);

    TestViewCacheTeardown();

    return 0;
}
