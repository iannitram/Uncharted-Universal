// Teaching guide — What it does: 1.
// How it fits: Called by gpu/CMakeLists.txt, build.sh; coordinates with cassert, chrono.
// What to read next: docs/code-map.md and build.sh.
#include <cassert>
#include <chrono>
#include <cstdlib>

#include "bbport_threads.h"
#include "portable.h"

int main() {
    // 1. EnvSpinMicros: respects explicit override, clamps negatives, falls back by core count.
    bb_test_setenv("BB_TEST_SPIN_US", nullptr);
    const int expected_default = BbThreads::Available() >= 12 ? 200 : 20;
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == expected_default);

    bb_test_setenv("BB_TEST_SPIN_US", "0");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == 0);

    bb_test_setenv("BB_TEST_SPIN_US", "75");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == 75);

    bb_test_setenv("BB_TEST_SPIN_US", "-15");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == 0);
    bb_test_setenv("BB_TEST_SPIN_US", "auto");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == expected_default);
    bb_test_setenv("BB_TEST_SPIN_US", "   ");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == expected_default);
    bb_test_setenv("BB_TEST_SPIN_US", "25us");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == expected_default);
    bb_test_setenv("BB_TEST_SPIN_US", "  90  ");
    assert(BbThreads::EnvSpinMicros("BB_TEST_SPIN_US", 200, 20) == 90);
    bb_test_setenv("BB_TEST_SPIN_US", nullptr);

    // 1b. ParseEnvIntBounded: strict decimal parsing, ERANGE clamping, and fallback preservation.
    assert(BbThreads::ParseEnvIntBounded(nullptr, 0, 16, 4) == 4);
    assert(BbThreads::ParseEnvIntBounded("", 0, 16, 4) == 4);
    assert(BbThreads::ParseEnvIntBounded("  \t ", 0, 16, 4) == 4);
    assert(BbThreads::ParseEnvIntBounded("auto", 0, 16, 4) == 4);
    assert(BbThreads::ParseEnvIntBounded("8threads", 0, 16, 4) == 4);
    assert(BbThreads::ParseEnvIntBounded("0", 0, 16, 4) == 0);
    assert(BbThreads::ParseEnvIntBounded("  12 ", 0, 16, 4) == 12);
    assert(BbThreads::ParseEnvIntBounded("-999999999999999999999999", 0, 16, 4) == 0);
    assert(BbThreads::ParseEnvIntBounded("999999999999999999999999", 0, 16, 4) == 16);

    // 1c. ParseEnvU64Bounded & ParseEnvMiBBytes: strict unsigned base-10 parsing, no sign wrap,
    // and overflow-safe MiB->bytes conversion (#17, #967).
    assert(BbThreads::ParseEnvU64Bounded(nullptr, 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("", 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("  \t\r\n ", 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("0", 0, 1024, 512) == 0);
    assert(BbThreads::ParseEnvU64Bounded("  256  ", 0, 1024, 512) == 256);
    assert(BbThreads::ParseEnvU64Bounded("5", 10, 1024, 512) == 10);
    assert(BbThreads::ParseEnvU64Bounded("2048", 0, 1024, 512) == 1024);
    assert(BbThreads::ParseEnvU64Bounded("-100", 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("+64", 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("512MB", 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("auto", 0, 1024, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("64", 100, 10, 512) == 512);
    assert(BbThreads::ParseEnvU64Bounded("99999999999999999999999", 0, 1024, 512) == 1024);

    assert(BbThreads::ParseEnvMiBBytes(nullptr, 512) == (512ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("", 512) == (512ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("  \t ", 512) == (512ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("0", 512) == 0);
    assert(BbThreads::ParseEnvMiBBytes("128", 512) == (128ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("-100", 512) == (512ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("+64", 512) == (512ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("512MB", 512) == (512ull << 20));
    assert(BbThreads::ParseEnvMiBBytes("99999999999999999999999", 512) ==
           ((1ull << 24) << 20));
    assert(BbThreads::ParseEnvMiBBytes("99999999999999999999999", 0, (1ull << 50)) ==
           ((std::numeric_limits<std::uint64_t>::max() >> 20) << 20));

    // 2. WaitBackoff: progresses through pause -> yield -> sleep and resets cleanly.
    BbThreads::WaitBackoff backoff{0, 2, 2, std::chrono::microseconds{200}};
    assert(backoff.step == 0);

    // Steps 0..1: pause phase (fast, no sleep).
    backoff.WaitOnce();
    assert(backoff.step == 1);
    backoff.WaitOnce();
    assert(backoff.step == 2);

    // Steps 2..3: yield phase.
    backoff.WaitOnce();
    assert(backoff.step == 3);
    backoff.WaitOnce();
    assert(backoff.step == 4);

    // Step 4+: sleep phase (must actually sleep >= ~100us).
    const auto t0 = std::chrono::steady_clock::now();
    backoff.WaitOnce();
    const auto elapsed = std::chrono::steady_clock::now() - t0;
    assert(backoff.step == 5);
    assert(elapsed >= std::chrono::microseconds{50});

    backoff.Reset();
    assert(backoff.step == 0);
    return 0;
}
