// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Shared SPIR-V opcode counting and IEEE-754 fp16 decoding helpers for shader/GPU C++ tests.
// How it fits: Header-only utility included by SPIR-V and shader tests under tests/.
// What to read next: tests/test_image_sample_dref_grad.cpp, tests/test_nan_guard.cpp, tests/test_taa_shader.cpp.
#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <unordered_map>
#include <vector>

namespace BbTest {

// Counts SPIR-V instruction opcodes in a binary SPIR-V word stream.
// Returns an empty map if the header magic is invalid or any instruction word count is malformed.
inline std::unordered_map<std::uint16_t, std::uint32_t> CountSpirvOpcodes(
    const std::vector<std::uint32_t>& spv) {
    std::unordered_map<std::uint16_t, std::uint32_t> counts;
    if (spv.size() < 5 || spv[0] != 0x07230203u) {
        return counts;
    }
    for (std::size_t i = 5; i < spv.size();) {
        const std::uint32_t wc = spv[i] >> 16;
        const std::uint16_t op = static_cast<std::uint16_t>(spv[i] & 0xffffu);
        if (wc == 0 || wc > spv.size() - i) {
            counts.clear();
            return counts;
        }
        ++counts[op];
        i += wc;
    }
    return counts;
}

// Decodes an IEEE-754 binary16 (fp16) bit pattern to a single-precision float,
// including subnormals, +/-infinity, and quiet NaN.
inline float Fp16ToFloat(std::uint16_t v) {
    const int exponent = (v >> 10) & 31;
    const float mantissa = static_cast<float>(v & 1023);
    if (exponent == 31) {
        return mantissa != 0.0f ? std::numeric_limits<float>::quiet_NaN()
                                : ((v & 0x8000u) ? -std::numeric_limits<float>::infinity()
                                                 : std::numeric_limits<float>::infinity());
    }
    return ((v & 0x8000u) ? -1.0f : 1.0f) *
           (exponent == 0 ? std::ldexp(mantissa, -24)
                          : std::ldexp(1.0f + mantissa / 1024.0f, exponent - 15));
}

} // namespace BbTest
