// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: bbport: helper thread sizing.
// How it fits: Called by gpu/shim/bbport_copy.cpp, gpu/shim/bbport_core_boundary.h; coordinates with algorithm, chrono.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: helper thread sizing. Counts follow the hardware threads this process may run on
// (the affinity mask, so `taskset` can emulate a Steam Deck), and speculative helpers run as
// SCHED_IDLE: they use cores the game leaves idle and never take time from its threads.

#pragma once

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <climits>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <thread>
#ifdef _MSC_VER
#include <intrin.h>
#endif
#ifdef _WIN32
#include <bit>
#include <windows.h>
#else
#include <sched.h>
#include <sys/resource.h>
#include <unistd.h>
#endif

namespace BbThreads {
/// Set on the helper threads (draw preparation, preload): they are not the GPU thread.
inline thread_local bool background_thread = false;
inline bool IsBackground() {
    return background_thread;
}
#ifdef _WIN32
/// Hardware threads available to the process (its affinity mask).
inline unsigned Available() {
    DWORD_PTR process = 0, system = 0;
    if (GetProcessAffinityMask(GetCurrentProcess(), &process, &system) && process) {
        return std::max(1, std::popcount(static_cast<unsigned long long>(process)));
    }
    return std::max(1u, std::thread::hardware_concurrency());
}

/// The calling thread stays out of the way of the game's own threads: below normal, so it
/// still runs when the job workers (lowest) and the rest of the game use all cores. At the
/// idle level the draw preparation was starved by them and the GPU thread fell back to doing
/// the work itself.
inline void MakeBackground() {
    background_thread = true;
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
}

/// The calling thread yields to the game's own threads but is not starved by them.
inline void MakeBelowNormal() {
    background_thread = true;
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
}

/// Normal priority while in scope (a background helper that holds something the GPU thread may
/// wait for must not be starved by busy game threads).
struct ScopedNormalPriority {
    int previous = GetThreadPriority(GetCurrentThread());
    ScopedNormalPriority() {
        SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_NORMAL);
    }
    ~ScopedNormalPriority() {
        SetThreadPriority(GetCurrentThread(), previous);
    }
};
#else

/// Hardware threads available to the process.
inline unsigned Available() {
    cpu_set_t set;
    CPU_ZERO(&set);
    if (sched_getaffinity(0, sizeof(set), &set) == 0) {
        return std::max(1, CPU_COUNT(&set));
    }
    return std::max(1u, std::thread::hardware_concurrency());
}

/// The calling thread only runs on otherwise idle cores (falls back to the lowest nice level).
inline void MakeBackground() {
    background_thread = true;
    sched_param param{};
    if (sched_setscheduler(0, SCHED_IDLE, &param) != 0) {
        setpriority(PRIO_PROCESS, static_cast<id_t>(gettid()), 19);
    }
}

/// The calling thread yields to the game's own threads but is not starved by them.
inline void MakeBelowNormal() {
    background_thread = true;
    setpriority(PRIO_PROCESS, static_cast<id_t>(gettid()), 5);
}

/// Does nothing here: a thread that went to SCHED_IDLE or nice 19 cannot raise itself again
/// without privileges, so a helper holding a claim is only slowed while every core is busy.
/// (The empty constructor keeps -Wunused-variable quiet at the call sites.)
struct ScopedNormalPriority {
    ScopedNormalPriority() {}
    ~ScopedNormalPriority() {}
};
#endif

/// Emits a CPU spin-loop hint without burning full ALU power.
inline void SpinPause() noexcept {
#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__) || defined(_M_IX86)
#ifdef _MSC_VER
    _mm_pause();
#else
    __builtin_ia32_pause();
#endif
#elif defined(__aarch64__) || defined(_M_ARM64)
    __asm__ __volatile__("yield" ::: "memory");
#endif
}

/// Portable monotonic high-resolution tick counter (RDTSC on x86-64, CNTVCT_EL0 on ARM64,
/// steady_clock nanoseconds elsewhere; #901).
inline std::uint64_t ReadTickCounter() noexcept {
#if defined(__x86_64__) || defined(_M_X64)
#ifdef _MSC_VER
    return __rdtsc();
#else
    unsigned int lo = 0, hi = 0;
    __asm__ __volatile__("rdtsc" : "=a"(lo), "=d"(hi));
    return (static_cast<std::uint64_t>(hi) << 32) | lo;
#endif
#elif defined(__aarch64__) || defined(_M_ARM64)
    std::uint64_t val = 0;
    __asm__ __volatile__("mrs %0, cntvct_el0" : "=r"(val));
    return val;
#else
    return static_cast<std::uint64_t>(
        std::chrono::steady_clock::now().time_since_epoch().count());
#endif
}

/// Returns the spin budget in microseconds for a worker/wait loop, overridden by `env_name`
/// if set (clamped to >= 0). Defaults to `default_gte12_us` when >= 12 hardware threads are
/// available, or `default_lt12_us` on smaller CPUs.
/// Parses a strict decimal integer string into `[min_val, max_val]`, returning `fallback` when
/// `raw` is null, empty/whitespace-only, or contains non-numeric trailing characters. Out-of-range
/// integers (`ERANGE` or outside `[min_val, max_val]`) clamp cleanly without `std::atoi` UB (#17, #967).
inline int ParseEnvIntBounded(const char* raw, int min_val, int max_val, int fallback) noexcept {
    if (min_val > max_val) {
        std::swap(min_val, max_val);
    }
    if (!raw) {
        return fallback;
    }
    const char* p = raw;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') {
        ++p;
    }
    if (*p == '\0') {
        return fallback;
    }
    errno = 0;
    char* end = nullptr;
    const long parsed = std::strtol(p, &end, 10);
    if (end == p) {
        return fallback;
    }
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') {
        ++end;
    }
    if (*end != '\0') {
        return fallback;
    }
    if (errno == ERANGE) {
        return parsed < 0 ? min_val : max_val;
    }
    if (parsed < static_cast<long>(min_val)) {
        return min_val;
    }
    if (parsed > static_cast<long>(max_val)) {
        return max_val;
    }
    return static_cast<int>(parsed);
}

/// Parses a strict unsigned base-10 integer string into `[min_val, max_val]`, returning
/// `fallback` when `raw` is null, empty/whitespace-only, signed (`+`/`-`), has trailing
/// non-whitespace characters, or `min_val > max_val`. Avoids `std::strtoull` wrapping negative
/// values to `ULLONG_MAX` and clamps overflow cleanly to `max_val` (#17, #967).
inline std::uint64_t ParseEnvU64Bounded(const char* raw, std::uint64_t min_val,
                                        std::uint64_t max_val,
                                        std::uint64_t fallback) noexcept {
    if (!raw || min_val > max_val) {
        return fallback;
    }
    const char* p = raw;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') {
        ++p;
    }
    if (*p == '\0' || *p == '-' || *p == '+') {
        return fallback;
    }
    if (*p < '0' || *p > '9') {
        return fallback;
    }
    std::uint64_t acc = 0;
    bool overflow = false;
    while (*p >= '0' && *p <= '9') {
        const std::uint64_t digit = static_cast<std::uint64_t>(*p - '0');
        if (!overflow) {
            if (acc > (std::numeric_limits<std::uint64_t>::max() - digit) / 10) {
                overflow = true;
            } else {
                acc = acc * 10 + digit;
            }
        }
        ++p;
    }
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') {
        ++p;
    }
    if (*p != '\0') {
        return fallback;
    }
    if (overflow || acc > max_val) {
        return max_val;
    }
    if (acc < min_val) {
        return min_val;
    }
    return acc;
}

/// Parses a strict unsigned MiB environment variable and returns the value in bytes without
/// risking shift wrap (`<< 20`) or sign-wrap bugs (#17, #967).
inline std::uint64_t ParseEnvMiBBytes(const char* raw, std::uint64_t fallback_mib,
                                      std::uint64_t max_mib = (std::uint64_t{1} << 24)) noexcept {
    constexpr std::uint64_t kHardMaxMiB = (std::numeric_limits<std::uint64_t>::max() >> 20);
    const std::uint64_t effective_max = std::min(max_mib, kHardMaxMiB);
    const std::uint64_t safe_fallback = std::min(fallback_mib, effective_max);
    return ParseEnvU64Bounded(raw, 0, effective_max, safe_fallback) << 20;
}

inline int EnvSpinMicros(const char* env_name, int default_gte12_us, int default_lt12_us) {
    const int fallback = Available() >= 12 ? default_gte12_us : default_lt12_us;
    if (!env_name) {
        return fallback;
    }
    return ParseEnvIntBounded(std::getenv(env_name), 0, INT_MAX, fallback);
}

/// Bounded spin-then-yield-then-sleep backoff for polling wait loops without a condvar.
/// Starts with `pause_limit` CPU pause hints, then `yield_limit` thread yields, then sleeps
/// for `sleep_duration` per step so stalled waits do not burn package power.
struct WaitBackoff {
    std::uint32_t step = 0;
    std::uint32_t pause_limit = 64;
    std::uint32_t yield_limit = 8;
    std::chrono::microseconds sleep_duration{50};

    // Why: Unbounded `pause` spin-waits burn handheld battery budget (20 W target, M5) and starve
    // sibling threads on 4–8 core APUs; stepping from short spins to OS yields bounds CPU power draw (#17).
    void WaitOnce() {
        if (step < pause_limit) {
            SpinPause();
        } else if (step < pause_limit + yield_limit) {
            std::this_thread::yield();
        } else {
            std::this_thread::sleep_for(sleep_duration);
        }
        ++step;
    }

    void Reset() noexcept {
        step = 0;
    }
};

} // namespace BbThreads
