// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <algorithm>
#include <half.hpp>
#include "common/number_utils.h"

constexpr u32 UF11_EXPONENT_SHIFT = 6;
constexpr u32 UF10_EXPONENT_SHIFT = 5;
constexpr u32 RGB9E5_MANTISSA_BITS = 9;
constexpr u32 RGB9E5_EXP_BIAS = 1;
constexpr u32 F32_INFINITY = 0x7f800000;

namespace NumberUtils {

float Uf11ToF32(u16 val) {
    union {
        float f;
        u32 ui;
    } f32;

    int exponent = (val & 0x07c0) >> UF11_EXPONENT_SHIFT;
    int mantissa = (val & 0x003f);

    f32.f = 0.0;

    if (exponent == 0) {
        if (mantissa != 0) {
            const float scale = 1.0 / (1 << 20);
            f32.f = scale * mantissa;
        }
    } else if (exponent == 31) {
        f32.ui = F32_INFINITY | mantissa;
    } else {
        float scale, decimal;
        exponent -= 15;
        if (exponent < 0) {
            scale = 1.0f / (1 << -exponent);
        } else {
            scale = (float)(1 << exponent);
        }
        decimal = 1.0f + (float)mantissa / 64;
        f32.f = scale * decimal;
    }

    return f32.f;
}

float Uf10ToF32(u16 val) {
    union {
        float f;
        u32 ui;
    } f32;

    int exponent = (val & 0x03e0) >> UF10_EXPONENT_SHIFT;
    int mantissa = (val & 0x001f);

    f32.f = 0.0;

    if (exponent == 0) {
        if (mantissa != 0) {
            const float scale = 1.0 / (1 << 19);
            f32.f = scale * mantissa;
        }
    } else if (exponent == 31) {
        f32.ui = F32_INFINITY | mantissa;
    } else {
        float scale, decimal;
        exponent -= 15;
        if (exponent < 0) {
            scale = 1.0f / (1 << -exponent);
        } else {
            scale = (float)(1 << exponent);
        }
        decimal = 1.0f + (float)mantissa / 32;
        f32.f = scale * decimal;
    }

    return f32.f;
}

float Uf16ToF32(u16 val) {
    return half_float::half_cast<float>(reinterpret_cast<half_float::half&>(val));
}

namespace {

template <int Bits>
constexpr float UnsignedToUnorm(u32 val) {
    static_assert(Bits >= 2 && Bits <= 16);
    constexpr u32 mask = (u32{1} << Bits) - 1;
    constexpr float denom = static_cast<float>(mask);
    return static_cast<float>(val & mask) / denom;
}

template <int Bits>
constexpr float SignedToSnorm(u32 val) {
    static_assert(Bits >= 2 && Bits <= 16);
    constexpr int shift = 32 - Bits;
    const s32 signed_val = static_cast<s32>(val << shift) >> shift;
    constexpr float denom = static_cast<float>((1 << (Bits - 1)) - 1);
    return std::max(static_cast<float>(signed_val) / denom, -1.0f);
}

} // namespace

float U2ToUnorm(u8 val) {
    return UnsignedToUnorm<2>(val);
}

float S2ToSnorm(s8 val) {
    return SignedToSnorm<2>(static_cast<u32>(val));
}

float U4ToUnorm(u8 val) {
    return UnsignedToUnorm<4>(val);
}

float S4ToSnorm(s8 val) {
    return SignedToSnorm<4>(static_cast<u32>(val));
}

float U5ToUnorm(u8 val) {
    return UnsignedToUnorm<5>(val);
}

float S5ToSnorm(s8 val) {
    return SignedToSnorm<5>(static_cast<u32>(val));
}

float U6ToUnorm(u8 val) {
    return UnsignedToUnorm<6>(val);
}

float S6ToSnorm(s8 val) {
    return SignedToSnorm<6>(static_cast<u32>(val));
}

float U8ToUnorm(u8 val) {
    return UnsignedToUnorm<8>(val);
}

float S8ToSnorm(s8 val) {
    return SignedToSnorm<8>(static_cast<u32>(val));
}

float U10ToUnorm(u16 val) {
    return UnsignedToUnorm<10>(val);
}

float S10ToSnorm(s16 val) {
    return SignedToSnorm<10>(static_cast<u32>(val));
}

float U16ToUnorm(u16 val) {
    return UnsignedToUnorm<16>(val);
}

float S16ToSnorm(s16 val) {
    return SignedToSnorm<16>(static_cast<u32>(val));
}

} // namespace NumberUtils
