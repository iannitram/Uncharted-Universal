// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for NumberUtils SNORM/UNORM sub-word sign-extension and Format10_10_10_2 / Format2_10_10_10 clear value extraction (Issue #779).
// How it fits: Built as clear-snorm-test via gpu/CMakeLists.txt and runnable standalone with g++ -std=c++20 -Wall -Wextra -Werror.
// What to read next: gpu/shadps4/common/number_utils.cpp and gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.cpp.

#include "common/number_utils.h"

#include <array>
#include <cassert>
#include <cmath>
#include <cstdio>

namespace {

constexpr float kEps = 1e-6f;

bool ApproxEqual(float a, float b, float eps = kEps) {
    return std::fabs(a - b) <= eps;
}

void TestS2ToSnorm() {
    // 2-bit two's complement patterns passed as unsigned low bits (as in c0 & 0x3, c0 >> 30).
    assert(NumberUtils::S2ToSnorm(0x0) == 0.0f);
    assert(NumberUtils::S2ToSnorm(0x1) == 1.0f);
    assert(NumberUtils::S2ToSnorm(0x2) == -1.0f); // -2 clamped to -1.0f
    assert(NumberUtils::S2ToSnorm(0x3) == -1.0f); // -1 -> -1.0f

    // Already sign-extended s8 values.
    assert(NumberUtils::S2ToSnorm(static_cast<s8>(-2)) == -1.0f);
    assert(NumberUtils::S2ToSnorm(static_cast<s8>(-1)) == -1.0f);

    // Unmasked upper bits must be ignored.
    assert(NumberUtils::S2ToSnorm(static_cast<s8>(0x7C | 0x0)) == 0.0f);
    assert(NumberUtils::S2ToSnorm(static_cast<s8>(0x7C | 0x1)) == 1.0f);
    assert(NumberUtils::S2ToSnorm(static_cast<s8>(0x7C | 0x2)) == -1.0f);
    assert(NumberUtils::S2ToSnorm(static_cast<s8>(0x7C | 0x3)) == -1.0f);
}

void TestS10ToSnorm() {
    // 10-bit two's complement patterns passed as unsigned low bits (as in (c0 >> 2) & 0x3ff, c0 >> 22).
    assert(NumberUtils::S10ToSnorm(0x000) == 0.0f);
    assert(NumberUtils::S10ToSnorm(0x1FF) == 1.0f);
    assert(NumberUtils::S10ToSnorm(0x200) == -1.0f); // -512 clamped to -1.0f
    assert(NumberUtils::S10ToSnorm(0x201) == -1.0f); // -511 -> -1.0f
    assert(ApproxEqual(NumberUtils::S10ToSnorm(0x3FF), -1.0f / 511.0f));
    assert(ApproxEqual(NumberUtils::S10ToSnorm(0x001), 1.0f / 511.0f));
    assert(ApproxEqual(NumberUtils::S10ToSnorm(0x100), 256.0f / 511.0f));
    assert(ApproxEqual(NumberUtils::S10ToSnorm(0x300), -256.0f / 511.0f));

    // Already sign-extended s16 values.
    assert(NumberUtils::S10ToSnorm(static_cast<s16>(-512)) == -1.0f);
    assert(NumberUtils::S10ToSnorm(static_cast<s16>(-511)) == -1.0f);
    assert(ApproxEqual(NumberUtils::S10ToSnorm(static_cast<s16>(-1)), -1.0f / 511.0f));

    // Unmasked upper bits must be ignored.
    assert(NumberUtils::S10ToSnorm(static_cast<s16>(0x7C00 | 0x000)) == 0.0f);
    assert(NumberUtils::S10ToSnorm(static_cast<s16>(0x7C00 | 0x1FF)) == 1.0f);
    assert(NumberUtils::S10ToSnorm(static_cast<s16>(0x7C00 | 0x200)) == -1.0f);
    assert(ApproxEqual(NumberUtils::S10ToSnorm(static_cast<s16>(0x7C00 | 0x3FF)), -1.0f / 511.0f));
    assert(NumberUtils::S10ToSnorm(static_cast<s16>(0x0400 | 0x200)) == -1.0f);
}

void TestOtherSnormWidths() {
    // S4: 4-bit signed [-8, 7] -> [-1.0f, 1.0f]
    assert(NumberUtils::S4ToSnorm(0x0) == 0.0f);
    assert(NumberUtils::S4ToSnorm(0x7) == 1.0f);
    assert(NumberUtils::S4ToSnorm(0x8) == -1.0f);
    assert(NumberUtils::S4ToSnorm(0x9) == -1.0f);
    assert(ApproxEqual(NumberUtils::S4ToSnorm(0xF), -1.0f / 7.0f));
    assert(NumberUtils::S4ToSnorm(static_cast<s8>(0x70 | 0x7)) == 1.0f);

    // S5: 5-bit signed [-16, 15] -> [-1.0f, 1.0f]
    assert(NumberUtils::S5ToSnorm(0x00) == 0.0f);
    assert(NumberUtils::S5ToSnorm(0x0F) == 1.0f);
    assert(NumberUtils::S5ToSnorm(0x10) == -1.0f);
    assert(NumberUtils::S5ToSnorm(0x11) == -1.0f);
    assert(ApproxEqual(NumberUtils::S5ToSnorm(0x1F), -1.0f / 15.0f));
    assert(NumberUtils::S5ToSnorm(static_cast<s8>(0x60 | 0x10)) == -1.0f);

    // S6: 6-bit signed [-32, 31] -> [-1.0f, 1.0f]
    assert(NumberUtils::S6ToSnorm(0x00) == 0.0f);
    assert(NumberUtils::S6ToSnorm(0x1F) == 1.0f);
    assert(NumberUtils::S6ToSnorm(0x20) == -1.0f);
    assert(NumberUtils::S6ToSnorm(0x21) == -1.0f);
    assert(ApproxEqual(NumberUtils::S6ToSnorm(0x3F), -1.0f / 31.0f));

    // S8: 8-bit signed [-128, 127] -> [-1.0f, 1.0f]
    assert(NumberUtils::S8ToSnorm(0x00) == 0.0f);
    assert(NumberUtils::S8ToSnorm(0x7F) == 1.0f);
    assert(NumberUtils::S8ToSnorm(static_cast<s8>(0x80)) == -1.0f);
    assert(NumberUtils::S8ToSnorm(static_cast<s8>(0x81)) == -1.0f);
    assert(ApproxEqual(NumberUtils::S8ToSnorm(static_cast<s8>(0xFF)), -1.0f / 127.0f));

    // S16: 16-bit signed [-32768, 32767] -> [-1.0f, 1.0f]
    assert(NumberUtils::S16ToSnorm(0x0000) == 0.0f);
    assert(NumberUtils::S16ToSnorm(0x7FFF) == 1.0f);
    assert(NumberUtils::S16ToSnorm(static_cast<s16>(0x8000)) == -1.0f);
    assert(NumberUtils::S16ToSnorm(static_cast<s16>(0x8001)) == -1.0f);
    assert(ApproxEqual(NumberUtils::S16ToSnorm(static_cast<s16>(0xFFFF)), -1.0f / 32767.0f));
}

void TestUnormMasking() {
    assert(NumberUtils::U2ToUnorm(0x0) == 0.0f);
    assert(NumberUtils::U2ToUnorm(0x3) == 1.0f);
    assert(NumberUtils::U2ToUnorm(0xFF) == 1.0f);

    assert(NumberUtils::U4ToUnorm(0x0) == 0.0f);
    assert(NumberUtils::U4ToUnorm(0xF) == 1.0f);
    assert(NumberUtils::U4ToUnorm(0xF0) == 0.0f);

    assert(NumberUtils::U5ToUnorm(0x00) == 0.0f);
    assert(NumberUtils::U5ToUnorm(0x1F) == 1.0f);
    assert(NumberUtils::U5ToUnorm(0xE0) == 0.0f);

    assert(NumberUtils::U6ToUnorm(0x00) == 0.0f);
    assert(NumberUtils::U6ToUnorm(0x3F) == 1.0f);
    assert(NumberUtils::U6ToUnorm(0xC0) == 0.0f);

    assert(NumberUtils::U8ToUnorm(0x00) == 0.0f);
    assert(NumberUtils::U8ToUnorm(0xFF) == 1.0f);

    assert(NumberUtils::U10ToUnorm(0x000) == 0.0f);
    assert(NumberUtils::U10ToUnorm(0x3FF) == 1.0f);
    assert(NumberUtils::U10ToUnorm(0xFC00) == 0.0f);

    assert(NumberUtils::U16ToUnorm(0x0000) == 0.0f);
    assert(NumberUtils::U16ToUnorm(0xFFFF) == 1.0f);
}

// Mirrors ColorBufferClearValue Format10_10_10_2 Snorm/SnormNz extraction (liverpool_to_vk.cpp):
// bits [1:0] = 2-bit channel 0, [11:2] = 10-bit channel 1, [21:12] = 10-bit channel 2, [31:22] = 10-bit channel 3.
std::array<float, 4> ExtractFormat10_10_10_2Snorm(u32 c0) {
    return {
        NumberUtils::S2ToSnorm(static_cast<s8>(c0 & 0x3u)),
        NumberUtils::S10ToSnorm(static_cast<s16>((c0 >> 2) & 0x3ffu)),
        NumberUtils::S10ToSnorm(static_cast<s16>((c0 >> 12) & 0x3ffu)),
        NumberUtils::S10ToSnorm(static_cast<s16>(c0 >> 22)),
    };
}

// Mirrors ColorBufferClearValue Format2_10_10_10 Snorm/SnormNz extraction (liverpool_to_vk.cpp):
// bits [9:0] = 10-bit channel 0, [19:10] = 10-bit channel 1, [29:20] = 10-bit channel 2, [31:30] = 2-bit channel 3.
std::array<float, 4> ExtractFormat2_10_10_10Snorm(u32 c0) {
    return {
        NumberUtils::S10ToSnorm(static_cast<s16>(c0 & 0x3ffu)),
        NumberUtils::S10ToSnorm(static_cast<s16>((c0 >> 10) & 0x3ffu)),
        NumberUtils::S10ToSnorm(static_cast<s16>((c0 >> 20) & 0x3ffu)),
        NumberUtils::S2ToSnorm(static_cast<s8>(c0 >> 30)),
    };
}

void TestFormat10_10_10_2ClearExtraction() {
    // Pack distinct 2/10/10/10 signed values:
    // ch0 (2b)  = 0x1 (+1 -> +1.0f)
    // ch1 (10b) = 0x200 (-512 -> -1.0f)
    // ch2 (10b) = 0x3FF (-1 -> -1/511)
    // ch3 (10b) = 0x100 (+256 -> +256/511; previously mangled by S2ToSnorm(0x100) == 0.0f)
    const u32 c0 = (0x1u) | (0x200u << 2) | (0x3FFu << 12) | (0x100u << 22);
    const auto rgba = ExtractFormat10_10_10_2Snorm(c0);
    assert(rgba[0] == 1.0f);
    assert(rgba[1] == -1.0f);
    assert(ApproxEqual(rgba[2], -1.0f / 511.0f));
    assert(ApproxEqual(rgba[3], 256.0f / 511.0f));

    // Test max/min/zero on ch3 (10-bit top field):
    const u32 c0_max = (0x3u) | (0x000u << 2) | (0x1FFu << 12) | (0x1FFu << 22);
    const auto rgba_max = ExtractFormat10_10_10_2Snorm(c0_max);
    assert(rgba_max[0] == -1.0f);
    assert(rgba_max[1] == 0.0f);
    assert(rgba_max[2] == 1.0f);
    assert(rgba_max[3] == 1.0f);

    const u32 c0_neg = (0x2u) | (0x201u << 2) | (0x000u << 12) | (0x200u << 22);
    const auto rgba_neg = ExtractFormat10_10_10_2Snorm(c0_neg);
    assert(rgba_neg[0] == -1.0f);
    assert(rgba_neg[1] == -1.0f);
    assert(rgba_neg[2] == 0.0f);
    assert(rgba_neg[3] == -1.0f);
}

void TestFormat2_10_10_10ClearExtraction() {
    const u32 c0 = (0x1FFu) | (0x200u << 10) | (0x3FFu << 20) | (0x3u << 30);
    const auto rgba = ExtractFormat2_10_10_10Snorm(c0);
    assert(rgba[0] == 1.0f);
    assert(rgba[1] == -1.0f);
    assert(ApproxEqual(rgba[2], -1.0f / 511.0f));
    assert(rgba[3] == -1.0f);
}

} // namespace

int main() {
    TestS2ToSnorm();
    TestS10ToSnorm();
    TestOtherSnormWidths();
    TestUnormMasking();
    TestFormat10_10_10_2ClearExtraction();
    TestFormat2_10_10_10ClearExtraction();
    std::puts("clear-snorm-test: ok");
    return 0;
}
