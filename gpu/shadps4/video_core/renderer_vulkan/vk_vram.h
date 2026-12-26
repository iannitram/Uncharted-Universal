// bbport: video memory accounting shared by the allocators, and the test knob that makes a big
// card behave like a small one.
//   BB_TEST_VRAM_MB=N    the card has N MiB of device-local memory: the budget the port computes
//                        from, and a hard limit (an allocation over it fails with
//                        VK_ERROR_OUT_OF_DEVICE_MEMORY as on drivers that do not page to system
//                        memory).
//   BB_TEST_VRAM_SOFT=1  with it: report N but do not fail allocations (drivers that page).
//   BB_VRAM_LOG=1        a line with the memory split every 5 s.
#pragma once

#include <atomic>
#include <cstdlib>

#include "bbport_threads.h"
#include "common/types.h"

namespace Vulkan::Vram {

inline u64 EnvMiB(const char* name) {
    return name ? BbThreads::ParseEnvU64Bounded(std::getenv(name), 0, (1ull << 24), 0) : 0;
}

/// The simulated device-local size in bytes, 0 when not simulating.
inline u64 TestLimit() {
    static const u64 limit = BbThreads::ParseEnvMiBBytes(std::getenv("BB_TEST_VRAM_MB"), 0);
    return limit;
}

inline bool TestHard() {
    static const bool hard = [] {
        const char* env = std::getenv("BB_TEST_VRAM_SOFT");
        return !(env && env[0] == '1');
    }();
    return hard;
}

/// The card's video memory (Instance::CollectDeviceParameters; 0 until known).
inline std::atomic<u64> device_memory{0};

/// BB_VRAM_LEGACY=1: explicitly requested legacy behaviour (A/B tests).
inline bool ExplicitLegacy() {
    static const bool forced = [] {
        const char* env = std::getenv("BB_VRAM_LEGACY");
        return env && env[0] == '1';
    }();
    return forced;
}

/// BB_VRAM_LEGACY=1: the behaviour before the low-memory work (A/B tests), =0: the low-memory
/// work on any card. Unset: the low-memory work on cards up to 8 GiB, which it was made for
/// (above, the old behaviour ran faster in U3's Cartagena square).
inline bool Legacy() {
    static const int forced = [] {
        const char* env = std::getenv("BB_VRAM_LEGACY");
        return env ? (env[0] == '1' ? 1 : 0) : -1;
    }();
    if (forced >= 0) {
        return forced == 1;
    }
    return device_memory.load(std::memory_order_relaxed) > (8ull << 30) + (512ull << 20);
}

/// BB_TEST_VRAM_STRICT=1: an image allocation that does not fit the simulated card fails for
/// good (a driver that cannot page); otherwise the over-budget fallback is let through (the
/// usual Windows behaviour: the driver pages other memory out).
inline bool Strict() {
    static const bool strict = [] {
        const char* env = std::getenv("BB_TEST_VRAM_STRICT");
        return env && env[0] == '1';
    }();
    return strict;
}

inline bool Log() {
    static const bool log = [] {
        const char* env = std::getenv("BB_VRAM_LOG");
        return env && env[0] == '1';
    }();
    return log;
}

// Bytes by owner (device-local memory the port allocated).
inline std::atomic<u64> image_bytes{0}, image_count{0};
inline std::atomic<u64> arena_bytes{0}, arena_count{0}, arena_host_bytes{0};
inline std::atomic<u64> buffer_bytes{0}; ///< device-local VMA buffers
// Set by the instance: whether `bytes` more device-local memory fit the (simulated) card.
inline bool (*allows)(u64 bytes) = nullptr;
inline bool Allows(u64 bytes) {
    return !allows || allows(bytes);
}

inline std::atomic<bool> urgent{false}; ///< an allocation went over the budget: collect hard
inline std::atomic<u64> failed_allocs{0}, recovered_allocs{0}, host_fallbacks{0};
inline std::atomic<u64> reclaim_passes{0}, reclaimed_images{0}, reclaimed_bytes{0};

using ReclaimFn = bool (*)(void* ctx, u64 needed_bytes, bool aggressive);
inline ReclaimFn reclaim = nullptr;
inline void* reclaim_ctx = nullptr;

inline void SetReclaim(ReclaimFn fn, void* ctx) {
    reclaim = fn;
    reclaim_ctx = ctx;
}

inline void ClearReclaim(void* ctx) {
    if (reclaim_ctx == ctx) {
        reclaim = nullptr;
        reclaim_ctx = nullptr;
    }
}

/// Attempts to reclaim video memory (evict cached images, drain pending frees, trim staging)
/// before failing or falling back on an out-of-device-memory allocation. Guarded against
/// recursion (e.g. host staging allocations during synchronous texture readback).
inline bool Reclaim(u64 needed_bytes, bool aggressive = false) {
    static thread_local bool in_reclaim = false;
    if (in_reclaim || !reclaim) {
        return false;
    }
    in_reclaim = true;
    const bool ok = reclaim(reclaim_ctx, needed_bytes, aggressive);
    in_reclaim = false;
    return ok;
}

enum class ImageAllocPath {
    Direct,
    Reclaimed,
    RelaxedBudget,
    HostFallback,
    Failed,
};

struct ImageAllocPolicy {
    bool check_test_budget = false;
    bool try_reclaim = false;
    bool honor_legacy_and_strict = false;
};

/// Shared allocation / reclaim / relaxed-budget / host-fallback state machine for Vulkan images.
/// `try_alloc(bool within_budget, bool prefer_host)` attempts one allocation and returns true on
/// success; `estimate_bytes()` returns the image's byte size lazily when budget/reclaim checks
/// need it. Updates `failed_allocs`, `urgent`, and `recovered_allocs` (callers account for
/// `host_fallbacks` after inspecting actual placement when needed).
template <typename TryAllocFn, typename EstimateFn>
inline ImageAllocPath AllocateImageWithFallback(const ImageAllocPolicy& policy,
                                                TryAllocFn&& try_alloc,
                                                EstimateFn&& estimate_bytes) {
    u64 estimate = 0;
    bool have_estimate = false;
    const auto query_estimate = [&]() -> u64 {
        if (!have_estimate) {
            estimate = estimate_bytes();
            have_estimate = true;
        }
        return estimate;
    };

    bool ok = false;
    if (!policy.check_test_budget) {
        ok = try_alloc(/*within_budget=*/true, /*prefer_host=*/false);
    } else {
        if (TestLimit()) {
            query_estimate();
        }
        if (Allows(estimate)) {
            ok = try_alloc(/*within_budget=*/true, /*prefer_host=*/false);
        }
    }
    if (ok) {
        return ImageAllocPath::Direct;
    }

    failed_allocs.fetch_add(1, std::memory_order_relaxed);
    urgent.store(true, std::memory_order_relaxed);

    const u64 needed = (policy.try_reclaim || policy.check_test_budget) ? query_estimate() : 0;
    if (policy.try_reclaim) {
        for (const bool aggressive : {false, true}) {
            if (Reclaim(needed, aggressive) && (!policy.check_test_budget || Allows(needed))) {
                if (try_alloc(/*within_budget=*/true, /*prefer_host=*/false)) {
                    recovered_allocs.fetch_add(1, std::memory_order_relaxed);
                    return ImageAllocPath::Reclaimed;
                }
            }
        }
    }

    if (policy.honor_legacy_and_strict && ExplicitLegacy()) {
        return ImageAllocPath::Failed;
    }

    if (!policy.honor_legacy_and_strict || !Strict() || Allows(needed)) {
        if (try_alloc(/*within_budget=*/false, /*prefer_host=*/false)) {
            recovered_allocs.fetch_add(1, std::memory_order_relaxed);
            return ImageAllocPath::RelaxedBudget;
        }
    }

    if (!policy.honor_legacy_and_strict || !Strict() || !TestLimit()) {
        if (try_alloc(/*within_budget=*/false, /*prefer_host=*/true)) {
            return ImageAllocPath::HostFallback;
        }
    }

    return ImageAllocPath::Failed;
}

} // namespace Vulkan::Vram
