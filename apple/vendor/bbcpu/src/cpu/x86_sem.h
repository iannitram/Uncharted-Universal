/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Teaching guide — What it does: Shared x86-64 condition-code and string-instruction semantic helpers.
 * How it fits: Included by interp.c, jit_arm64.c, record.c, and recomp/rc.h so all backends share one CC/string table.
 * What to read next: apple/vendor/bbcpu/src/cpu/jit_arm64.c and apple/vendor/bbcpu/src/cpu/interp.c. */
#ifndef BB_CPU_X86_SEM_H
#define BB_CPU_X86_SEM_H

#include <errno.h>
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Standard x86-64 RFLAGS arithmetic bitmasks (shared across interp, interp_vec, and rc.h, #928). */
enum {
    BB_X86_F_CF    = 0x0001u,
    BB_X86_F_PF    = 0x0004u,
    BB_X86_F_AF    = 0x0010u,
    BB_X86_F_ZF    = 0x0040u,
    BB_X86_F_SF    = 0x0080u,
    BB_X86_F_OF    = 0x0800u,
    BB_X86_F_ARITH = 0x08d5u,
};

/* x87 status-word condition code bitmasks (uu-local, Wave 112, #928). */
enum {
    BB_X86_FSW_C0 = 0x0100u,
    BB_X86_FSW_C2 = 0x0400u,
    BB_X86_FSW_C3 = 0x4000u,
    BB_X86_FSW_CC = 0x4500u,
};

static inline uint64_t bb_x86_mask(int size) {
    if (size <= 0) return 0;
    return size >= 8 ? ~UINT64_C(0) : (UINT64_C(1) << (size * 8)) - 1;
}

static inline uint64_t bb_x86_sign(int size) {
    if (size <= 0) return 0;
    return size >= 8 ? (UINT64_C(1) << 63) : (UINT64_C(1) << (size * 8 - 1));
}

/* SZP of a result into flags f. */
static inline uint64_t bb_x86_szp_flags(uint64_t f, uint64_t r, int size) {
    r &= bb_x86_mask(size);
    f &= ~(uint64_t)(BB_X86_F_ZF | BB_X86_F_SF | BB_X86_F_PF);
    if (!r) f |= BB_X86_F_ZF;
    if (r & bb_x86_sign(size)) f |= BB_X86_F_SF;
    if (!__builtin_parity((unsigned)(r & 0xff))) f |= BB_X86_F_PF;
    return f;
}

/* Flags after add/adc (sub = 0) or sub/sbb (sub = 1) of a and b with carry giving r. */
static inline uint64_t bb_x86_carry_flags(uint64_t f, int sub, uint64_t a, uint64_t b,
                                          uint64_t carry, uint64_t r, int size) {
    const uint64_t m = bb_x86_mask(size), sign = bb_x86_sign(size);
    a &= m; b &= m; r &= m;
    f &= ~(uint64_t)BB_X86_F_ARITH;
    if (sub ? (carry ? a <= b : a < b) : (carry ? r <= a : r < a)) f |= BB_X86_F_CF;
    if (sub ? ((a ^ b) & (a ^ r) & sign) : ((a ^ r) & (b ^ r) & sign)) f |= BB_X86_F_OF;
    if ((a ^ b ^ r) & 0x10) f |= BB_X86_F_AF;
    return bb_x86_szp_flags(f, r, size);
}

/* Flags after shl (0) / shr (1) / sar (2) of a by count giving r.
 * count == 0 leaves all flags unchanged; for sar (kind == 2), caller passes sign-extended `a`. */
static inline uint64_t bb_x86_shift_flags(uint64_t f, int kind, uint64_t a,
                                          unsigned count, uint64_t r, int size) {
    if (count == 0 || size <= 0) return f;
    const unsigned bits = (unsigned)(size >= 8 ? 64 : size * 8);
    const uint64_t m = bb_x86_mask(size), am = a & m, sign = bb_x86_sign(size);
    int cf;
    f &= ~(uint64_t)(BB_X86_F_CF | BB_X86_F_OF);
    if (kind == 0) { /* shl */
        cf = count <= bits ? (int)((am >> (bits - count)) & 1u) : 0;
        if (((r & sign) != 0) != cf) f |= BB_X86_F_OF;
    } else if (kind == 1) { /* shr */
        cf = count <= bits ? (int)((am >> (count - 1u)) & 1u) : 0;
        if (am & sign) f |= BB_X86_F_OF;
    } else { /* sar: a sign-extended */
        const unsigned sh = (count - 1u) < 63u ? (count - 1u) : 63u;
        cf = (int)(((int64_t)a >> sh) & 1);
    }
    if (cf) f |= BB_X86_F_CF;
    return bb_x86_szp_flags(f, r, size);
}

/* Flags after comiss/ucomiss/comisd/ucomisd. */
static inline uint64_t bb_x86_comis_flags(uint64_t f, double a, double b) {
    f &= ~(uint64_t)BB_X86_F_ARITH;
    if (a != a || b != b) f |= BB_X86_F_ZF | BB_X86_F_PF | BB_X86_F_CF;
    else if (a < b) f |= BB_X86_F_CF;
    else if (a == b) f |= BB_X86_F_ZF;
    return f;
}

/* One atomic compare-and-exchange; *seen receives the value observed in memory. */
static inline int bb_x86_atomic_cas(uint64_t address, int size, uint64_t expected,
                                    uint64_t desired, uint64_t *seen) {
    int ok;
    switch (size) {
    case 1: { uint8_t e = (uint8_t)expected; ok = __atomic_compare_exchange_n((uint8_t *)(uintptr_t)address, &e, (uint8_t)desired, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST); *seen = e; break; }
    case 2: { uint16_t e = (uint16_t)expected; ok = __atomic_compare_exchange_n((uint16_t *)(uintptr_t)address, &e, (uint16_t)desired, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST); *seen = e; break; }
    case 4: { uint32_t e = (uint32_t)expected; ok = __atomic_compare_exchange_n((uint32_t *)(uintptr_t)address, &e, (uint32_t)desired, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST); *seen = e; break; }
    default: { uint64_t e = expected; ok = __atomic_compare_exchange_n((uint64_t *)(uintptr_t)address, &e, desired, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST); *seen = e; break; }
    }
    return ok;
}

/* Rounding according to MXCSR.RC (bits 14:13), or truncate when truncate != 0. */
static inline double bb_x86_round_mxcsr(double x, int truncate, uint32_t mxcsr) {
    if (truncate) return __builtin_trunc(x);
    switch ((mxcsr >> 13) & 3) {
    case 0: return __builtin_nearbyint(x);
    case 1: return __builtin_floor(x);
    case 2: return __builtin_ceil(x);
    default: return __builtin_trunc(x);
    }
}

/* Float to signed integer conversions with round-before-range-check and integer indefinite. */
static inline int32_t bb_x86_f2i32(double x, int truncate, uint32_t mxcsr) {
    const double r = bb_x86_round_mxcsr(x, truncate, mxcsr);
    if (r != r || r >= 2147483648.0 || r < -2147483648.0) return INT32_MIN;
    return (int32_t)r;
}

static inline int64_t bb_x86_f2i64(double x, int truncate, uint32_t mxcsr) {
    const double r = bb_x86_round_mxcsr(x, truncate, mxcsr);
    if (r != r || r >= 9223372036854775808.0 || r < -9223372036854775808.0) return INT64_MIN;
    return (int64_t)r;
}

/* roundss/roundps/roundsd/roundpd: rounding mode from imm[1:0], or MXCSR.RC when imm[2] is set. */
static inline double bb_x86_round_mode(double x, int imm, uint32_t mxcsr) {
    switch ((imm & 4) ? (int)((mxcsr >> 13) & 3) : (imm & 3)) {
    case 0: return __builtin_nearbyint(x);
    case 1: return __builtin_floor(x);
    case 2: return __builtin_ceil(x);
    default: return __builtin_trunc(x);
    }
}

/* SSE/AVX floating-point compare predicates (0..31). */
static inline int bb_x86_fcompare(double a, double b, int predicate) {
    const int unordered = a != a || b != b;
    int r;
    switch (predicate & 7) {
    case 0: r = !unordered && a == b; break;
    case 1: r = !unordered && a < b; break;
    case 2: r = !unordered && a <= b; break;
    case 3: r = unordered; break;
    case 4: r = unordered || a != b; break;
    case 5: r = unordered || !(a < b); break;
    case 6: r = unordered || !(a <= b); break;
    default: r = !unordered; break;
    }
    if (predicate & 8) {
        switch (predicate & 7) {
        case 0: r = unordered || a == b; break;   /* EQ_UQ */
        case 1: r = unordered || !(a >= b); break; /* NGE */
        case 2: r = unordered || !(a > b); break;  /* NGT */
        case 3: r = 0; break;                      /* FALSE */
        case 4: r = !unordered && a != b; break;   /* NEQ_OQ */
        case 5: r = !unordered && a >= b; break;   /* GE */
        case 6: r = !unordered && a > b; break;    /* GT */
        default: r = 1; break;                     /* TRUE */
        }
    }
    return r;
}

/* Saturations for pack and saturating add/sub instructions. */
static inline int16_t bb_x86_sat16(int32_t v) { return v > 32767 ? 32767 : v < -32768 ? -32768 : (int16_t)v; }
static inline uint16_t bb_x86_usat16(int32_t v) { return v > 65535 ? 65535 : v < 0 ? 0 : (uint16_t)v; }
static inline int8_t bb_x86_sat8(int32_t v) { return v > 127 ? 127 : v < -128 ? -128 : (int8_t)v; }
static inline uint8_t bb_x86_usat8(int32_t v) { return v > 255 ? 255 : v < 0 ? 0 : (uint16_t)v; }

/* x87 status-word condition codes after FCOM/FUCOM/FTST (uu-local, Wave 112, #928). */
static inline uint16_t bb_x86_fsw_compare(uint16_t fsw, double a, double b) {
    uint16_t sw = (uint16_t)(fsw & ~(uint16_t)BB_X86_FSW_CC);
    if (a != a || b != b) sw |= (uint16_t)BB_X86_FSW_CC;
    else if (a < b) sw |= (uint16_t)BB_X86_FSW_C0;
    else if (a == b) sw |= (uint16_t)BB_X86_FSW_C3;
    return sw;
}

/* x87 rounding according to FCW.RC (bits 11:10), or truncate when truncate != 0. */
static inline double bb_x86_round_fcw(double v, int truncate, uint16_t fcw) {
    if (truncate) return __builtin_trunc(v);
    switch ((fcw >> 10) & 3) {
    case 0: return __builtin_nearbyint(v);
    case 1: return __builtin_floor(v);
    case 2: return __builtin_ceil(v);
    default: return __builtin_trunc(v);
    }
}

/* x87 float-to-integer conversion with round-before-range-check and integer indefinite. */
static inline int64_t bb_x86_x87_to_int(double v, int truncate, uint16_t fcw, int size) {
    const double r = bb_x86_round_fcw(v, truncate, fcw);
    if (size == 2) {
        if (r != r || r >= 32768.0 || r < -32768.0) return INT16_MIN;
        return (int16_t)r;
    }
    if (size == 4) {
        if (r != r || r >= 2147483648.0 || r < -2147483648.0) return INT32_MIN;
        return (int32_t)r;
    }
    if (r != r || r >= 9223372036854775808.0 || r < -9223372036854775808.0) return INT64_MIN;
    return (int64_t)r;
}

/* Portable 80-bit extended-precision float to IEEE-754 double conversion. */
static inline double bb_x86_f80_to_f64(uint64_t mant, uint16_t se) {
    const int sign = se >> 15, exp = se & 0x7fff;
    double v;
    if (exp == 0 && mant == 0) v = 0.0;
    else if (exp == 0x7fff) v = (mant << 1) ? __builtin_nan("") : __builtin_inf();
    else if (exp == 0) v = __builtin_ldexp((double)mant, 1 - 16383 - 63);
    else v = __builtin_ldexp((double)mant, exp - 16383 - 63);
    return sign ? -v : v;
}

/* Portable IEEE-754 double to 80-bit extended-precision float conversion. */
static inline void bb_x86_f64_to_f80(double v, uint64_t *mant_out, uint16_t *se_out) {
    if (!mant_out || !se_out) return;
    uint64_t mant = 0;
    uint16_t se = __builtin_signbit(v) ? 0x8000u : 0u;
    if (__builtin_isnan(v)) {
        mant = UINT64_C(0xC000000000000000);
        se |= 0x7fffu;
    } else if (__builtin_isinf(v)) {
        mant = UINT64_C(0x8000000000000000);
        se |= 0x7fffu;
    } else if (v != 0.0) {
        int exp = 0;
        const double frac = __builtin_frexp(__builtin_fabs(v), &exp);
        const int biased = exp - 1 + 16383;
        if (biased >= 0x7fff) {
            mant = UINT64_C(0x8000000000000000);
            se |= 0x7fffu;
        } else if (biased <= 0) {
            mant = (uint64_t)__builtin_ldexp(frac, 64 + biased - 1);
        } else {
            mant = (uint64_t)__builtin_ldexp(frac, 64);
            se |= (uint16_t)biased;
        }
    }
    *mant_out = mant;
    *se_out = se;
}


/* Evaluate x86-64 condition code cc (0..15: O, NO, B, NB, Z, NZ, BE, NBE, S, NS, P, NP, L, NL, LE, NLE). */
static inline int bb_x86_cc_eval(int cc, int cf, int zf, int sf, int of, int pf) {
    int r;
    switch (cc >> 1) {
    case 0: r = of; break;
    case 1: r = cf; break;
    case 2: r = zf; break;
    case 3: r = cf || zf; break;
    case 4: r = sf; break;
    case 5: r = pf; break;
    case 6: r = sf != of; break;
    default: r = zf || sf != of; break;
    }
    return (cc & 1) ? !r : r;
}

/* Reduced rational scale factor (num / den) converting cnt_hz ticks to tsc_hz ticks (#928).
 * If cnt_hz == 0, defaults to 24 MHz. If tsc_hz == 0, outputs 0 / 1 to avoid divide-by-zero. */
static inline void bb_x86_tsc_scale_factors(uint64_t tsc_hz, uint64_t cnt_hz,
                                            uint64_t *num_out, uint64_t *den_out) {
    if (!num_out || !den_out) return;
    if (tsc_hz == 0) {
        *num_out = 0;
        *den_out = 1;
        return;
    }
    const uint64_t effective_hz = cnt_hz ? cnt_hz : UINT64_C(24000000);
    uint64_t x = tsc_hz, y = effective_hz;
    while (y) {
        const uint64_t r = x % y;
        x = y;
        y = r;
    }
    *num_out = tsc_hz / x;
    *den_out = effective_hz / x;
}

/* Convert POSIX timespec (seconds, nanoseconds) to 1.6 GHz TSC ticks without overflowing
 * the intermediate (tv_sec * 1e9 + tv_nsec) * 8 product (#928). */
static inline uint64_t bb_x86_tsc_from_timespec(uint64_t tv_sec, uint64_t tv_nsec) {
    return tv_sec * UINT64_C(1600000000) + (tv_nsec * UINT64_C(8)) / UINT64_C(5);
}

#ifdef ZYDIS_H
/* Condition code of Jcc/SETcc/CMOVcc mnemonics (0..15), or -1 if not conditional. */
static inline int bb_x86_cc_of(int mnemonic) {
    static const int jcc[16] = {
        ZYDIS_MNEMONIC_JO, ZYDIS_MNEMONIC_JNO, ZYDIS_MNEMONIC_JB, ZYDIS_MNEMONIC_JNB,
        ZYDIS_MNEMONIC_JZ, ZYDIS_MNEMONIC_JNZ, ZYDIS_MNEMONIC_JBE, ZYDIS_MNEMONIC_JNBE,
        ZYDIS_MNEMONIC_JS, ZYDIS_MNEMONIC_JNS, ZYDIS_MNEMONIC_JP, ZYDIS_MNEMONIC_JNP,
        ZYDIS_MNEMONIC_JL, ZYDIS_MNEMONIC_JNL, ZYDIS_MNEMONIC_JLE, ZYDIS_MNEMONIC_JNLE,
    };
    static const int setcc[16] = {
        ZYDIS_MNEMONIC_SETO, ZYDIS_MNEMONIC_SETNO, ZYDIS_MNEMONIC_SETB, ZYDIS_MNEMONIC_SETNB,
        ZYDIS_MNEMONIC_SETZ, ZYDIS_MNEMONIC_SETNZ, ZYDIS_MNEMONIC_SETBE, ZYDIS_MNEMONIC_SETNBE,
        ZYDIS_MNEMONIC_SETS, ZYDIS_MNEMONIC_SETNS, ZYDIS_MNEMONIC_SETP, ZYDIS_MNEMONIC_SETNP,
        ZYDIS_MNEMONIC_SETL, ZYDIS_MNEMONIC_SETNL, ZYDIS_MNEMONIC_SETLE, ZYDIS_MNEMONIC_SETNLE,
    };
    static const int cmovcc[16] = {
        ZYDIS_MNEMONIC_CMOVO, ZYDIS_MNEMONIC_CMOVNO, ZYDIS_MNEMONIC_CMOVB, ZYDIS_MNEMONIC_CMOVNB,
        ZYDIS_MNEMONIC_CMOVZ, ZYDIS_MNEMONIC_CMOVNZ, ZYDIS_MNEMONIC_CMOVBE, ZYDIS_MNEMONIC_CMOVNBE,
        ZYDIS_MNEMONIC_CMOVS, ZYDIS_MNEMONIC_CMOVNS, ZYDIS_MNEMONIC_CMOVP, ZYDIS_MNEMONIC_CMOVNP,
        ZYDIS_MNEMONIC_CMOVL, ZYDIS_MNEMONIC_CMOVNL, ZYDIS_MNEMONIC_CMOVLE, ZYDIS_MNEMONIC_CMOVNLE,
    };
    for (int i = 0; i < 16; ++i) {
        if (jcc[i] == mnemonic || setcc[i] == mnemonic || cmovcc[i] == mnemonic) return i;
    }
    return -1;
}

/* True if mnemonic is an x86 string instruction (MOVS/CMPS/SCAS/STOS/LODS).
 * MOVSD and CMPSD overlap with SSE scalar-double mnemonics; disambiguate via !has_vec_op0. */
static inline int bb_x86_is_string_mnemonic(int mnemonic, int has_vec_op0) {
    switch (mnemonic) {
    case ZYDIS_MNEMONIC_MOVSD:
    case ZYDIS_MNEMONIC_CMPSD:
        return !has_vec_op0;
    case ZYDIS_MNEMONIC_MOVSB:
    case ZYDIS_MNEMONIC_MOVSW:
    case ZYDIS_MNEMONIC_MOVSQ:
    case ZYDIS_MNEMONIC_CMPSB:
    case ZYDIS_MNEMONIC_CMPSW:
    case ZYDIS_MNEMONIC_CMPSQ:
    case ZYDIS_MNEMONIC_SCASB:
    case ZYDIS_MNEMONIC_SCASW:
    case ZYDIS_MNEMONIC_SCASD:
    case ZYDIS_MNEMONIC_SCASQ:
    case ZYDIS_MNEMONIC_STOSB:
    case ZYDIS_MNEMONIC_STOSW:
    case ZYDIS_MNEMONIC_STOSD:
    case ZYDIS_MNEMONIC_STOSQ:
    case ZYDIS_MNEMONIC_LODSB:
    case ZYDIS_MNEMONIC_LODSW:
    case ZYDIS_MNEMONIC_LODSD:
    case ZYDIS_MNEMONIC_LODSQ:
        return 1;
    default:
        return 0;
    }
}

/* Element width in bytes (1, 2, 4, 8) for an x86 string mnemonic, or 0 otherwise. */
static inline int bb_x86_string_width(int mnemonic) {
    switch (mnemonic) {
    case ZYDIS_MNEMONIC_MOVSB:
    case ZYDIS_MNEMONIC_CMPSB:
    case ZYDIS_MNEMONIC_SCASB:
    case ZYDIS_MNEMONIC_STOSB:
    case ZYDIS_MNEMONIC_LODSB:
        return 1;
    case ZYDIS_MNEMONIC_MOVSW:
    case ZYDIS_MNEMONIC_CMPSW:
    case ZYDIS_MNEMONIC_SCASW:
    case ZYDIS_MNEMONIC_STOSW:
    case ZYDIS_MNEMONIC_LODSW:
        return 2;
    case ZYDIS_MNEMONIC_MOVSD:
    case ZYDIS_MNEMONIC_CMPSD:
    case ZYDIS_MNEMONIC_SCASD:
    case ZYDIS_MNEMONIC_STOSD:
    case ZYDIS_MNEMONIC_LODSD:
        return 4;
    case ZYDIS_MNEMONIC_MOVSQ:
    case ZYDIS_MNEMONIC_CMPSQ:
    case ZYDIS_MNEMONIC_SCASQ:
    case ZYDIS_MNEMONIC_STOSQ:
    case ZYDIS_MNEMONIC_LODSQ:
        return 8;
    default:
        return 0;
    }
}
#endif /* ZYDIS_H */

/* x86 ordered scalar/packed min/max (MINSS/MAXSS/MINSD/MAXSD: second operand wins on NaN or +/-0.0 tie, Wave 132, #928). */
static inline float bb_x86_fminf(float a, float b) { return a < b ? a : b; }
static inline float bb_x86_fmaxf(float a, float b) { return a > b ? a : b; }
static inline double bb_x86_fmind(double a, double b) { return a < b ? a : b; }
static inline double bb_x86_fmaxd(double a, double b) { return a > b ? a : b; }

/* IEEE-754 F16C round-to-nearest-even float32 -> float16 (VCVTPS2PH imm=0, Wave 132, #928). */
static inline uint16_t bb_x86_f32_to_f16(float value) {
    uint32_t x = 0;
    memcpy(&x, &value, sizeof(x));
    const uint32_t sign = (x >> 16) & 0x8000u;
    const uint32_t raw_exp = (x >> 23) & 0xffu;
    uint32_t mant = x & 0x7fffffu;
    if (raw_exp == 0xffu) {
        return (uint16_t)(sign | 0x7c00u | (mant ? (0x0200u | (mant >> 13)) : 0u));
    }
    const int32_t exp = (int32_t)raw_exp - 127 + 15;
    if (exp >= 31) {
        return (uint16_t)(sign | 0x7c00u);
    }
    if (exp <= 0) {
        if (exp < -10) {
            return (uint16_t)sign;
        }
        mant |= 0x800000u;
        const int shift = 14 - exp;
        uint32_t half = mant >> shift;
        const uint32_t rest = mant & ((1u << shift) - 1u);
        const uint32_t mid = 1u << (shift - 1);
        if (rest > mid || (rest == mid && (half & 1u))) {
            ++half;
        }
        return (uint16_t)(sign | half);
    }
    uint32_t half = ((uint32_t)exp << 10) | (mant >> 13);
    const uint32_t rest = mant & 0x1fffu;
    if (rest > 0x1000u || (rest == 0x1000u && (half & 1u))) {
        ++half;
    }
    return (uint16_t)(sign | half);
}

/* IEEE-754 F16C float16 -> float32 (VCVTPH2PS, quieting sNaN to qNaN, Wave 132, #928). */
static inline float bb_x86_f16_to_f32(uint16_t h) {
    const uint32_t sign = (uint32_t)(h & 0x8000u) << 16;
    uint32_t exp = (h >> 10) & 0x1fu;
    uint32_t mant = h & 0x3ffu;
    uint32_t x = 0;
    if (exp == 0u) {
        if (!mant) {
            x = sign;
        } else {
            exp = 127u - 15u + 1u;
            while (!(mant & 0x400u)) {
                mant <<= 1;
                --exp;
            }
            x = sign | (exp << 23) | ((mant & 0x3ffu) << 13);
        }
    } else if (exp == 31u) {
        x = sign | 0x7f800000u | (mant ? (0x00400000u | (mant << 13)) : 0u);
    } else {
        x = sign | ((exp - 15u + 127u) << 23) | (mant << 13);
    }
    float f = 0.0f;
    memcpy(&f, &x, sizeof(f));
    return f;
}

/* Overflow-free 64-bit TSC counter scaling: floor((counter * num) / den) without intermediate
 * uint64_t counter * num wraparound on long-running Apple Silicon hosts (Wave 142, #928). */
static inline uint64_t bb_x86_tsc_scale_counter(uint64_t counter, uint64_t num, uint64_t den) {
    if (den == 0 || num == 0) return 0;
    const uint64_t q = counter / den;
    const uint64_t r = counter % den;
#if defined(__SIZEOF_INT128__)
    const unsigned __int128 scaled = (unsigned __int128)q * (unsigned __int128)num +
                                     ((unsigned __int128)r * (unsigned __int128)num) / (unsigned __int128)den;
    return scaled > (unsigned __int128)UINT64_MAX ? UINT64_MAX : (uint64_t)scaled;
#else
    if (q > UINT64_MAX / num) return UINT64_MAX;
    const uint64_t head = q * num;
    const uint64_t tail = (r <= UINT64_MAX / num) ? ((r * num) / den) : ((r / den) * num);
    return head > UINT64_MAX - tail ? UINT64_MAX : head + tail;
#endif
}

/* Lazy/eager integer flag kinds shared between rc.h and interp.c (Wave 142, #928). */
enum {
    BB_X86_FK_CPU = 0,
    BB_X86_FK_ADD = 1,
    BB_X86_FK_SUB = 2,
    BB_X86_FK_LOGIC = 3,
    BB_X86_FK_INC = 4,
    BB_X86_FK_DEC = 5,
};

static inline uint64_t bb_x86_lazy_flags(int kind, uint64_t a, uint64_t b, uint64_t r, int size,
                                         int saved_cf, uint64_t cpu_flags) {
    if (kind == BB_X86_FK_CPU) return cpu_flags;
    const uint64_t m = bb_x86_mask(size), sign = bb_x86_sign(size);
    a &= m;
    b &= m;
    r &= m;
    uint64_t f = cpu_flags & ~(uint64_t)BB_X86_F_ARITH;
    int cf = 0, of = 0, af = 0;
    switch (kind) {
    case BB_X86_FK_ADD:
        cf = r < a;
        of = ((a ^ r) & (b ^ r) & sign) != 0;
        af = ((a ^ b ^ r) & 0x10u) != 0;
        break;
    case BB_X86_FK_SUB:
        cf = a < b;
        of = ((a ^ b) & (a ^ r) & sign) != 0;
        af = ((a ^ b ^ r) & 0x10u) != 0;
        break;
    case BB_X86_FK_INC:
        cf = saved_cf != 0;
        of = r == sign;
        af = ((a ^ UINT64_C(1) ^ r) & 0x10u) != 0;
        break;
    case BB_X86_FK_DEC:
        cf = saved_cf != 0;
        of = r == sign - UINT64_C(1);
        af = ((a ^ UINT64_C(1) ^ r) & 0x10u) != 0;
        break;
    default:
        break; /* BB_X86_FK_LOGIC: CF, OF, AF clear */
    }
    if (cf) f |= BB_X86_F_CF;
    if (of) f |= BB_X86_F_OF;
    if (af) f |= BB_X86_F_AF;
    return bb_x86_szp_flags(f, r, size);
}

/* Clamps vector memory/register byte spans to [0, cap] (Wave 142, #928). */
static inline int bb_x86_vec_clamp_bytes(int bytes, int cap) {
    if (cap <= 0 || bytes <= 0) return 0;
    return bytes > cap ? cap : bytes;
}

/* FNV-1a 64-bit code hash constants shared across recomp.c and bbrecomp.c (Wave 152, #928). */
#define BB_X86_FNV1A64_INIT UINT64_C(0xcbf29ce484222325)
static inline uint64_t bb_x86_fnv1a64_byte(uint64_t h, uint8_t byte) {
    return (h ^ (uint64_t)byte) * UINT64_C(0x100000001b3);
}

/* Thread-safe, allocation-free, truncation-free comma-delimited substring matcher for
 * BB_RECOMP_THREADS / BB_RECOMP_NOT_THREADS (replaces strtok + 512-byte stack buffer, Wave 152, #928). */
static inline int bb_x86_csv_contains_substr(const char *list, const char *name) {
    if (!list || !name) return 0;
    const size_t name_len = strlen(name);
    const char *p = list;
    while (*p != '\0') {
        const char *comma = strchr(p, ',');
        const size_t tok_len = comma ? (size_t)(comma - p) : strlen(p);
        if (tok_len > 0 && tok_len <= name_len) {
            for (size_t i = 0; i <= name_len - tok_len; ++i) {
                if (memcmp(name + i, p, tok_len) == 0) return 1;
            }
        }
        if (!comma) break;
        p = comma + 1;
    }
    return 0;
}

/* Overflow-safe power-of-two open-addressing table bit-width helper ensuring load factor <= 0.5
 * (`2 * count <= (1ULL << bits)`) within `[min_bits, max_bits]`, or 0 on invalid/overflowing count
 * so `(UINT64_C(1) << bits)` never shifts >= 63 (Wave 152, #928). */
static inline int bb_x86_pow2_table_bits(size_t count, int min_bits, int max_bits) {
    if (min_bits < 1 || max_bits < min_bits || max_bits >= 63) return 0;
    if ((uint64_t)count > (UINT64_C(1) << (max_bits - 1))) return 0;
    int bits = min_bits;
    while ((UINT64_C(1) << (bits - 1)) < (uint64_t)count) ++bits;
    return bits;
}

/* x87 binary arithmetic kinds and evaluator shared with interp_x87.c (Wave 152, #928). */
enum {
    BB_X86_X87_ADD  = 0,
    BB_X86_X87_MUL  = 1,
    BB_X86_X87_SUB  = 2,
    BB_X86_X87_SUBR = 3,
    BB_X86_X87_DIV  = 4,
    BB_X86_X87_DIVR = 5,
};

static inline double bb_x86_x87_arith(int kind, double a, double b) {
    switch (kind) {
    case BB_X86_X87_ADD:  return a + b;
    case BB_X86_X87_MUL:  return a * b;
    case BB_X86_X87_SUB:  return a - b;
    case BB_X86_X87_SUBR: return b - a;
    case BB_X86_X87_DIV:  return a / b;
    default:              return b / a;
    }
}

/* Overflow-safe range validity and half-open overlap helpers (Wave 162, #928). */
static inline int bb_x86_range_valid(uint64_t start, uint64_t size) {
    return size <= UINT64_MAX - start;
}

static inline int bb_x86_ranges_overlap(uint64_t a_start, uint64_t a_size,
                                        uint64_t b_start, uint64_t b_size) {
    if (a_size == 0 || b_size == 0) return 0;
    if (!bb_x86_range_valid(a_start, a_size) || !bb_x86_range_valid(b_start, b_size)) return 0;
    return a_start < b_start + b_size && b_start < a_start + a_size;
}

static inline int bb_x86_is_u64_delim(char ch) {
    return ch == '\0' || ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n' ||
           ch == ',' || ch == ':' || ch == '#' || ch == ';';
}

/* Strictly parses an unsigned 0x/0X hex or decimal uint64_t token, skipping leading ASCII
 * whitespace and commas, rejecting NULL, empty, leading '+'/'-', ERANGE, and non-delimiter
 * trailing characters (Wave 162, #928). */
static inline int bb_x86_parse_u64_token(const char *s, const char **end_out, uint64_t *out) {
    if (!s || !out) return 0;
    const char *tok = s;
    while (*tok == ' ' || *tok == '\t' || *tok == '\r' || *tok == '\n' || *tok == ',') ++tok;
    if (*tok == '\0' || *tok == '+' || *tok == '-') return 0;
    const int base = (tok[0] == '0' && (tok[1] == 'x' || tok[1] == 'X')) ? 16 : 10;
    errno = 0;
    char *end = NULL;
    const unsigned long long val = strtoull(tok, &end, base);
    if (errno == ERANGE || end == tok || !bb_x86_is_u64_delim(*end)) return 0;
    *out = (uint64_t)val;
    if (end_out) *end_out = end;
    return 1;
}

/* Parses an OFFSET:SIZE (colon_only=1) or OFFSET:SIZE / OFFSET SIZE (colon_only=0) pair,
 * requiring size > 0 and bb_x86_range_valid(offset, size) (Wave 162, #928). */
static inline int bb_x86_parse_offset_size_pair(const char *s, const char **end_out,
                                                uint64_t *offset_out, uint64_t *size_out,
                                                int colon_only) {
    if (!s || !offset_out || !size_out) return 0;
    const char *p = NULL;
    uint64_t offset = 0, size = 0;
    if (!bb_x86_parse_u64_token(s, &p, &offset)) return 0;
    if (colon_only) {
        if (*p != ':') return 0;
        ++p;
    } else if (*p == ':') {
        ++p;
    } else if (*p == ' ' || *p == '\t') {
        while (*p == ' ' || *p == '\t') ++p;
        if (*p == ':') {
            ++p;
            while (*p == ' ' || *p == '\t') ++p;
        }
    } else {
        return 0;
    }
    while (*p == ' ' || *p == '\t') ++p;
    if (*p == '\0' || *p == ',' || *p == '#' || *p == ';' || *p == '\r' || *p == '\n') return 0;
    if (!bb_x86_parse_u64_token(p, &p, &size)) return 0;
    if (size == 0 || !bb_x86_range_valid(offset, size)) return 0;
    *offset_out = offset;
    *size_out = size;
    if (end_out) *end_out = p;
    return 1;
}

/* Subrange containment, snprintf length clamping, and bounded decimal env-int parsing (Wave 172, #928). */
static inline int bb_x86_range_contains(uint64_t outer_base, uint64_t outer_size,
                                        uint64_t inner_base, uint64_t inner_size) {
    if (!bb_x86_range_valid(outer_base, outer_size) ||
        !bb_x86_range_valid(inner_base, inner_size)) {
        return 0;
    }
    return inner_base >= outer_base &&
           inner_size <= outer_size - (inner_base - outer_base);
}

static inline size_t bb_x86_snprintf_clamped_len(int ret, size_t cap) {
    if (ret <= 0 || cap == 0) return 0u;
    return (size_t)ret >= cap ? cap - 1u : (size_t)ret;
}

static inline int bb_x86_parse_int_bounded(const char *s, int lo, int hi, int fallback) {
    if (!s || lo > hi) return fallback;
    const char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    if (*p == '\0') return fallback;
    errno = 0;
    char *end = NULL;
    const long val = strtol(p, &end, 10);
    if (end == p) return fallback;
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') ++end;
    if (*end != '\0') return fallback;
    if (errno == ERANGE) return val == LONG_MIN ? lo : hi;
    if (val < (long)lo) return lo;
    if (val > (long)hi) return hi;
    return (int)val;
}

#ifdef __cplusplus
}
#endif
#endif /* BB_CPU_X86_SEM_H */
