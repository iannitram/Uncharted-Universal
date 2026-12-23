// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Thread-safe primary display refresh-rate cache and normalization (#792).
// How it fits: Included by gpu/shim/bbgpu.cpp and tests/test_shim_thread_safety.cpp; avoids SDL3 video calls off bb:window.
// What to read next: gpu/shim/bbgpu.cpp and gpu/shim/core/emulator_settings.h.
#pragma once

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <limits>

namespace BbDisplayRefresh {

constexpr uint32_t kDefaultHz = 60u;

/// Normalizes a raw SDL display-mode refresh rate (in Hz) to an integer vblank rate,
/// falling back to 60 Hz when unavailable, non-positive, or non-finite, and clamping below 60 Hz.
inline uint32_t NormalizeHz(float raw_hz) noexcept {
    if (!std::isfinite(raw_hz) || raw_hz <= 0.0f) {
        return kDefaultHz;
    }
    const double rounded = std::floor(static_cast<double>(raw_hz) + 0.5);
    if (rounded >= static_cast<double>(std::numeric_limits<uint32_t>::max())) {
        return std::numeric_limits<uint32_t>::max();
    }
    const uint32_t rate = static_cast<uint32_t>(rounded);
    return std::max<uint32_t>(rate, kDefaultHz);
}

/// Lock-free refresh-rate cache written on the SDL video thread (bb:window) during window
/// creation and read from PresentThread without calling SDL3 video functions (#792).
class Cache {
public:
    /// Publishes a raw refresh rate observed on the SDL video thread and returns the stored Hz.
    uint32_t StoreRaw(float raw_hz) noexcept {
        const uint32_t hz = NormalizeHz(raw_hz);
        cached_hz_.store(hz, std::memory_order_release);
        return hz;
    }

    /// Returns the cached refresh rate, or 60 Hz before any SDL video query has run.
    uint32_t Load() const noexcept {
        return cached_hz_.load(std::memory_order_acquire);
    }

    void ResetForTest() noexcept {
        cached_hz_.store(kDefaultHz, std::memory_order_release);
    }

private:
    std::atomic<uint32_t> cached_hz_{kDefaultHz};
};

} // namespace BbDisplayRefresh
