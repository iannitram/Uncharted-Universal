/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Wave 17 unit tests for apple/vendor/bbcpu (Issues #692 and #693). */
#include "cpu/bbcpu.h"
#include "cpu/bbcpu_config.h"
#include "cpu/cpu_internal.h"
#include "recomp/rc.h"

#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

void *runtime_low_map(size_t size, int prot) {
    void *p = mmap(NULL, size, prot, MAP_PRIVATE | MAP_ANON, -1, 0);
    return p == MAP_FAILED ? NULL : p;
}

static uint8_t code_buf[4096] __attribute__((aligned(4096)));
static int tests_passed;

#define CHECK(cond) do { \
    if (!(cond)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
        exit(1); \
    } \
} while (0)

static void run_one(BbCpu *cpu, const uint8_t *bytes, size_t len) {
    memcpy(code_buf, bytes, len);
    bbcpu_invalidate((uintptr_t)code_buf, 64);
    const BbBlock *b = bbcpu_block((uint64_t)(uintptr_t)code_buf);
    CHECK(b && b->count >= 1);
    cpu->rip = (uint64_t)(uintptr_t)code_buf;
    bbcpu_step(cpu, &b->insn[0]);
}

static void test_invalidate_and_epoch(void) {
    const uint64_t e0 = bbcpu_jit_epoch();

    /* size == 0 must be a no-op and not advance epoch */
    bbcpu_invalidate((uintptr_t)code_buf, 0);
    CHECK(bbcpu_jit_epoch() == e0);

    /* Non-zero size advances epoch */
    bbcpu_invalidate((uintptr_t)code_buf, 16);
    const uint64_t e1 = bbcpu_jit_epoch();
    CHECK(e1 == e0 + 1);

    /* Overflow-safe range near UINTPTR_MAX must not wrap or hang */
    bbcpu_invalidate((uintptr_t)(UINTPTR_MAX - 8), 64);
    CHECK(bbcpu_jit_epoch() == e1 + 1);

    /* Self-modifying code: decode, modify, invalidate, re-decode */
    const uint8_t mov_eax_1[] = {0xb8, 0x01, 0x00, 0x00, 0x00}; /* mov eax, 1 */
    const uint8_t mov_eax_2[] = {0xb8, 0x02, 0x00, 0x00, 0x00}; /* mov eax, 2 */
    BbCpu cpu;
    memset(&cpu, 0, sizeof(cpu));

    memcpy(code_buf, mov_eax_1, sizeof(mov_eax_1));
    bbcpu_invalidate((uintptr_t)code_buf, 16);
    const BbBlock *b1 = bbcpu_block((uint64_t)(uintptr_t)code_buf);
    cpu.rip = (uint64_t)(uintptr_t)code_buf;
    bbcpu_step(&cpu, &b1->insn[0]);
    CHECK(cpu.r[RAX] == 1);

    memcpy(code_buf, mov_eax_2, sizeof(mov_eax_2));
    bbcpu_invalidate((uintptr_t)code_buf, 16);
    const BbBlock *b2 = bbcpu_block((uint64_t)(uintptr_t)code_buf);
    CHECK(b2 != b1);
    cpu.rip = (uint64_t)(uintptr_t)code_buf;
    bbcpu_step(&cpu, &b2->insn[0]);
    CHECK(cpu.r[RAX] == 2);

    ++tests_passed;
}

static void test_double_shift_16bit(void) {
    /* 66 0F A5 D8 : shld ax, bx, cl
     * 66 0F AD D8 : shrd ax, bx, cl */
    const uint8_t shld_ax_bx_cl[] = {0x66, 0x0f, 0xa5, 0xd8};
    const uint8_t shrd_ax_bx_cl[] = {0x66, 0x0f, 0xad, 0xd8};

    const unsigned counts[] = {0, 1, 8, 15, 16, 17, 20, 24, 31};
    for (size_t i = 0; i < sizeof(counts) / sizeof(counts[0]); ++i) {
        const unsigned c = counts[i];
        BbCpu cpu;
        memset(&cpu, 0, sizeof(cpu));
        cpu.r[RAX] = 0xdeadbeef00001234ull;
        cpu.r[RBX] = 0x5678ull;
        cpu.r[RCX] = c;
        run_one(&cpu, shld_ax_bx_cl, sizeof(shld_ax_bx_cl));
        const uint16_t got_l = (uint16_t)cpu.r[RAX];
        if (c == 0) CHECK(got_l == 0x1234u);
        else if (c < 16) CHECK(got_l == (uint16_t)((0x1234u << c) | (0x5678u >> (16 - c))));
        else if (c == 16) { CHECK(got_l == 0x5678u); CHECK((cpu.flags & F_CF) == 0); }
        else {
            const unsigned extra = c - 16, rem = 16 - extra;
            CHECK(got_l == (uint16_t)((0x5678u << extra) | (0x1234u >> rem)));
        }

        memset(&cpu, 0, sizeof(cpu));
        cpu.r[RAX] = 0xdeadbeef00008001ull;
        cpu.r[RBX] = 0x5678ull;
        cpu.r[RCX] = c;
        run_one(&cpu, shrd_ax_bx_cl, sizeof(shrd_ax_bx_cl));
        const uint16_t got_r = (uint16_t)cpu.r[RAX];
        if (c == 0) CHECK(got_r == 0x8001u);
        else if (c < 16) CHECK(got_r == (uint16_t)((0x8001u >> c) | (0x5678u << (16 - c))));
        else if (c == 16) { CHECK(got_r == 0x5678u); CHECK((cpu.flags & F_CF) != 0); }
        else {
            const unsigned extra = c - 16, rem = 16 - extra;
            CHECK(got_r == (uint16_t)((0x5678u >> extra) | (0x8001u << rem)));
        }
    }
    ++tests_passed;
}

static void test_cvt_f2i_and_rc(void) {
    /* rc.h direct checks: round-before-range-check */
    const uint32_t rc_nearest = 0u << 13;
    const uint32_t rc_floor   = 1u << 13;
    const uint32_t rc_ceil    = 2u << 13;
    const uint32_t rc_trunc   = 3u << 13;

    /* 2147483647.5 rounds to 2147483648.0 under nearest/ceil -> INT32_MIN, not UB */
    CHECK(rc_f2i32(2147483647.5, 0, rc_nearest) == INT32_MIN);
    CHECK(rc_f2i32(2147483647.5, 0, rc_ceil) == INT32_MIN);
    CHECK(rc_f2i32(2147483647.5, 0, rc_floor) == INT32_MAX);
    CHECK(rc_f2i32(2147483647.5, 0, rc_trunc) == INT32_MAX);
    CHECK(rc_f2i32(2147483647.5, 1, rc_ceil) == INT32_MAX);

    /* -2147483648.5: floor -> -2147483649 (out of range -> INT32_MIN);
     * trunc/ceil -> -2147483648 (INT32_MIN) */
    CHECK(rc_f2i32(-2147483648.5, 0, rc_floor) == INT32_MIN);
    CHECK(rc_f2i32(-2147483648.5, 1, rc_nearest) == INT32_MIN);
    CHECK(rc_f2i32(NAN, 0, rc_nearest) == INT32_MIN);
    CHECK(rc_f2i32(INFINITY, 0, rc_nearest) == INT32_MIN);
    CHECK(rc_f2i32(-INFINITY, 0, rc_nearest) == INT32_MIN);

    /* 64-bit checks */
    CHECK(rc_f2i64(9223372036854775808.0, 0, rc_nearest) == INT64_MIN);
    CHECK(rc_f2i64(-9223372036854775808.0, 0, rc_nearest) == INT64_MIN);
    CHECK(rc_f2i64(NAN, 0, rc_nearest) == INT64_MIN);
    CHECK(rc_f2i64(INFINITY, 1, rc_nearest) == INT64_MIN);
    CHECK(rc_f2i64(-1e30, 0, rc_floor) == INT64_MIN);

    /* Interpreter CVTSD2SI eax, xmm0 (F2 0F 2D C0) and CVTSD2SI rax, xmm0 (F2 48 0F 2D C0) */
    const uint8_t cvtsd2si_eax_xmm0[] = {0xf2, 0x0f, 0x2d, 0xc0};
    const uint8_t cvtsd2si_rax_xmm0[] = {0xf2, 0x48, 0x0f, 0x2d, 0xc0};
    BbCpu cpu;
    memset(&cpu, 0, sizeof(cpu));
    cpu.mxcsr = rc_nearest;
    cpu.v[0].fd[0] = 2147483647.5;
    run_one(&cpu, cvtsd2si_eax_xmm0, sizeof(cvtsd2si_eax_xmm0));
    CHECK((uint32_t)cpu.r[RAX] == (uint32_t)INT32_MIN);

    cpu.mxcsr = rc_ceil;
    cpu.v[0].fd[0] = 2147483647.1;
    run_one(&cpu, cvtsd2si_eax_xmm0, sizeof(cvtsd2si_eax_xmm0));
    CHECK((uint32_t)cpu.r[RAX] == (uint32_t)INT32_MIN);

    cpu.mxcsr = rc_floor;
    cpu.v[0].fd[0] = 2147483647.9;
    run_one(&cpu, cvtsd2si_eax_xmm0, sizeof(cvtsd2si_eax_xmm0));
    CHECK((int32_t)cpu.r[RAX] == INT32_MAX);

    cpu.mxcsr = rc_nearest;
    cpu.v[0].fd[0] = 9223372036854775808.0;
    run_one(&cpu, cvtsd2si_rax_xmm0, sizeof(cvtsd2si_rax_xmm0));
    CHECK((int64_t)cpu.r[RAX] == INT64_MIN);

    ++tests_passed;
}

static void test_pmaddwd_overflow(void) {
    /* 66 0F F5 C1 : pmaddwd xmm0, xmm1 */
    const uint8_t pmaddwd_xmm0_xmm1[] = {0x66, 0x0f, 0xf5, 0xc1};
    /* C5 F9 F5 C1 : vpmaddwd xmm0, xmm0, xmm1 */
    const uint8_t vpmaddwd_xmm0_xmm0_xmm1[] = {0xc5, 0xf9, 0xf5, 0xc1};

    BbCpu cpu;
    memset(&cpu, 0, sizeof(cpu));
    for (int i = 0; i < 8; ++i) {
        cpu.v[0].sw[i] = INT16_MIN;
        cpu.v[1].sw[i] = INT16_MIN;
    }
    run_one(&cpu, pmaddwd_xmm0_xmm1, sizeof(pmaddwd_xmm0_xmm1));
    for (int i = 0; i < 4; ++i) CHECK(cpu.v[0].d[i] == 0x80000000u);

    memset(&cpu, 0, sizeof(cpu));
    for (int i = 0; i < 8; ++i) {
        cpu.v[0].sw[i] = INT16_MIN;
        cpu.v[1].sw[i] = INT16_MIN;
    }
    run_one(&cpu, vpmaddwd_xmm0_xmm0_xmm1, sizeof(vpmaddwd_xmm0_xmm0_xmm1));
    for (int i = 0; i < 4; ++i) CHECK(cpu.v[0].d[i] == 0x80000000u);

    ++tests_passed;
}

static void test_x87_frndint_and_fist(void) {
    const uint8_t frndint[]    = {0xd9, 0xfc};       /* frndint */
    const uint8_t fist_m16[]   = {0xdf, 0x10};       /* fist word ptr [rax] */
    const uint8_t fistp_m32[]  = {0xdb, 0x18};       /* fistp dword ptr [rax] */
    const uint8_t fistp_m64[]  = {0xdf, 0x38};       /* fistp qword ptr [rax] */
    const uint8_t fisttp_m16[] = {0xdf, 0x08};       /* fisttp word ptr [rax] */
    const uint8_t fisttp_m32[] = {0xdb, 0x08};       /* fisttp dword ptr [rax] */
    const uint8_t fisttp_m64[] = {0xdd, 0x08};       /* fisttp qword ptr [rax] */

    BbCpu cpu;
    memset(&cpu, 0, sizeof(cpu));
    cpu.fcw = 0x037f; /* round nearest */

    /* FRNDINT preserves >= 2^63, +/-INF, NaN, -0.0 */
    cpu.st[0] = 1e25;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(cpu.st[0] == 1e25);

    cpu.st[0] = INFINITY;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(isinf(cpu.st[0]) && !signbit(cpu.st[0]));

    cpu.st[0] = -INFINITY;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(isinf(cpu.st[0]) && signbit(cpu.st[0]));

    cpu.st[0] = NAN;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(isnan(cpu.st[0]));

    cpu.st[0] = -0.0;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(cpu.st[0] == 0.0 && signbit(cpu.st[0]));

    /* Rounding modes for FRNDINT */
    cpu.fcw = (uint16_t)(1u << 10); /* floor */
    cpu.st[0] = -1.2;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(cpu.st[0] == -2.0);

    cpu.fcw = (uint16_t)(2u << 10); /* ceil */
    cpu.st[0] = 1.2;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(cpu.st[0] == 2.0);

    cpu.fcw = (uint16_t)(3u << 10); /* trunc */
    cpu.st[0] = -1.9;
    run_one(&cpu, frndint, sizeof(frndint));
    CHECK(cpu.st[0] == -1.0);

    /* FIST / FISTP / FISTTP bounds & indefinite values without UB */
    int16_t out16 = 0;
    int32_t out32 = 0;
    int64_t out64 = 0;

    cpu.fcw = 0x037f; /* nearest */
    cpu.top = 0;
    cpu.st[0] = 32767.6; /* rounds to 32768 -> INT16_MIN */
    cpu.r[RAX] = (uint64_t)(uintptr_t)&out16;
    run_one(&cpu, fist_m16, sizeof(fist_m16));
    CHECK(out16 == INT16_MIN);

    cpu.top = 0;
    cpu.st[0] = 32767.6; /* FISTTP truncates -> 32767 */
    cpu.r[RAX] = (uint64_t)(uintptr_t)&out16;
    run_one(&cpu, fisttp_m16, sizeof(fisttp_m16));
    CHECK(out16 == INT16_MAX);

    cpu.top = 0;
    cpu.st[0] = 2147483647.5; /* rounds to 2147483648 -> INT32_MIN */
    cpu.r[RAX] = (uint64_t)(uintptr_t)&out32;
    run_one(&cpu, fistp_m32, sizeof(fistp_m32));
    CHECK(out32 == INT32_MIN);

    cpu.top = 0;
    cpu.st[0] = 2147483647.5; /* FISTTP truncates -> INT32_MAX */
    cpu.r[RAX] = (uint64_t)(uintptr_t)&out32;
    run_one(&cpu, fisttp_m32, sizeof(fisttp_m32));
    CHECK(out32 == INT32_MAX);

    cpu.top = 0;
    cpu.st[0] = 1e25; /* huge -> INT64_MIN */
    cpu.r[RAX] = (uint64_t)(uintptr_t)&out64;
    run_one(&cpu, fistp_m64, sizeof(fistp_m64));
    CHECK(out64 == INT64_MIN);

    cpu.top = 0;
    cpu.st[0] = NAN; /* NaN -> INT64_MIN */
    cpu.r[RAX] = (uint64_t)(uintptr_t)&out64;
    run_one(&cpu, fisttp_m64, sizeof(fisttp_m64));
    CHECK(out64 == INT64_MIN);

    ++tests_passed;
}

static void test_x86_sem_parity(void) {
    const uint32_t rc_nearest = 0u << 13;
    const uint32_t rc_floor   = 1u << 13;
    const uint32_t rc_ceil    = 2u << 13;
    const uint32_t rc_trunc   = 3u << 13;

    /* Mask & sign checks */
    CHECK(bb_x86_mask(1) == 0xffull && bb_x86_sign(1) == 0x80ull);
    CHECK(bb_x86_mask(2) == 0xffffull && bb_x86_sign(2) == 0x8000ull);
    CHECK(bb_x86_mask(4) == 0xffffffffull && bb_x86_sign(4) == 0x80000000ull);
    CHECK(bb_x86_mask(8) == ~UINT64_C(0) && bb_x86_sign(8) == (UINT64_C(1) << 63));
    CHECK(rc_mask(4) == bb_x86_mask(4));

    /* FP -> int32/int64 indefinite & MXCSR rounding parity */
    const double fvals[] = {0.0, -0.0, 1.5, -1.5, 2147483647.5, -2147483648.5,
                            9223372036854775808.0, -9223372036854775808.0, NAN, INFINITY, -INFINITY};
    const uint32_t modes[] = {rc_nearest, rc_floor, rc_ceil, rc_trunc};
    for (size_t i = 0; i < sizeof(fvals) / sizeof(fvals[0]); ++i) {
        for (size_t m = 0; m < 4; ++m) {
            for (int tr = 0; tr <= 1; ++tr) {
                CHECK(bb_x86_f2i32(fvals[i], tr, modes[m]) == rc_f2i32(fvals[i], tr, modes[m]));
                CHECK(bb_x86_f2i64(fvals[i], tr, modes[m]) == rc_f2i64(fvals[i], tr, modes[m]));
            }
        }
    }
    CHECK(bb_x86_f2i32(NAN, 0, rc_nearest) == INT32_MIN);
    CHECK(bb_x86_f2i32(2147483648.0, 1, rc_nearest) == INT32_MIN);
    CHECK(bb_x86_f2i32(-2147483649.0, 1, rc_nearest) == INT32_MIN);
    CHECK(bb_x86_f2i64(NAN, 0, rc_nearest) == INT64_MIN);
    CHECK(bb_x86_f2i64(9223372036854775808.0, 1, rc_nearest) == INT64_MIN);
    CHECK(bb_x86_f2i64(-1e30, 0, rc_floor) == INT64_MIN);

    /* bb_x86_round_mode parity */
    for (int imm = 0; imm < 8; ++imm) {
        for (size_t m = 0; m < 4; ++m) {
            const double got = bb_x86_round_mode(-2.7, imm, modes[m]);
            const double exp = rc_round_mode(-2.7, imm, modes[m]);
            CHECK(got == exp);
        }
    }

    /* bb_x86_fcompare all predicates 0..31 on ordered and unordered pairs */
    const double pairs[][2] = {{1.0, 2.0}, {2.0, 1.0}, {3.0, 3.0}, {NAN, 1.0}, {1.0, NAN}, {NAN, NAN}};
    for (int pred = 0; pred < 32; ++pred) {
        for (size_t p = 0; p < sizeof(pairs) / sizeof(pairs[0]); ++p) {
            CHECK(bb_x86_fcompare(pairs[p][0], pairs[p][1], pred) == rc_fcompare(pairs[p][0], pairs[p][1], pred));
        }
    }
    CHECK(bb_x86_fcompare(1.0, 2.0, 0) == 0 && bb_x86_fcompare(2.0, 2.0, 0) == 1);
    CHECK(bb_x86_fcompare(1.0, 2.0, 1) == 1 && bb_x86_fcompare(NAN, 1.0, 3) == 1);
    CHECK(bb_x86_fcompare(NAN, 1.0, 11) == 0 && bb_x86_fcompare(NAN, 1.0, 15) == 1);

    /* Saturations */
    CHECK(bb_x86_sat16(40000) == 32767 && bb_x86_sat16(-40000) == -32768 && bb_x86_sat16(123) == 123);
    CHECK(bb_x86_usat16(70000) == 65535 && bb_x86_usat16(-5) == 0 && bb_x86_usat16(123) == 123);
    CHECK(bb_x86_sat8(200) == 127 && bb_x86_sat8(-200) == -128 && bb_x86_sat8(-42) == -42);
    CHECK(bb_x86_usat8(300) == 255 && bb_x86_usat8(-1) == 0 && bb_x86_usat8(42) == 42);
    CHECK(rc_sat16(40000) == bb_x86_sat16(40000) && rc_usat16(-5) == bb_x86_usat16(-5));
    CHECK(rc_sat8(200) == bb_x86_sat8(200) && rc_usat8(300) == bb_x86_usat8(300));

    /* COMIS flags */
    const uint64_t f_nan = bb_x86_comis_flags(F_DF | F_OF, NAN, 1.0);
    CHECK((f_nan & (F_ZF | F_PF | F_CF)) == (F_ZF | F_PF | F_CF));
    CHECK((f_nan & F_OF) == 0 && (f_nan & F_DF) != 0);
    CHECK(f_nan == rc_comis(F_DF | F_OF, NAN, 1.0));
    CHECK((bb_x86_comis_flags(0, 1.0, 2.0) & F_ARITH) == F_CF);
    CHECK((bb_x86_comis_flags(0, 2.0, 2.0) & F_ARITH) == F_ZF);
    CHECK((bb_x86_comis_flags(0, 3.0, 2.0) & F_ARITH) == 0);

    /* Carry & shift flags parity with rc_* */
    CHECK(bb_x86_carry_flags(F_DF, 0, 0x7fffffffu, 1u, 0, 0x80000000u, 4) ==
          rc_carry_flags(F_DF, 0, 0x7fffffffu, 1u, 0, 0x80000000u, 4));
    CHECK(bb_x86_carry_flags(F_DF, 1, 0u, 1u, 1, 0xfffffffeu, 4) ==
          rc_carry_flags(F_DF, 1, 0u, 1u, 1, 0xfffffffeu, 4));
    CHECK(bb_x86_shift_flags(F_DF, 0, 0x40000000u, 1, 0x80000000u, 4) ==
          rc_shift_flags(F_DF, 0, 0x40000000u, 1, 0x80000000u, 4));
    CHECK(bb_x86_shift_flags(F_DF, 1, 0x80000001u, 1, 0x40000000u, 4) ==
          rc_shift_flags(F_DF, 1, 0x80000001u, 1, 0x40000000u, 4));
    CHECK(bb_x86_shift_flags(F_DF, 2, (uint64_t)(int64_t)-8, 1, 0xfffffffcu, 4) ==
          rc_shift_flags(F_DF, 2, (uint64_t)(int64_t)-8, 1, 0xfffffffcu, 4));

    /* Carbon Wave 106 UB & dirty-upper-bit shift/mask edge cases */
    CHECK(bb_x86_mask(0) == 0 && bb_x86_mask(8) == ~UINT64_C(0) && bb_x86_sign(0) == 0 && bb_x86_sign(8) == (UINT64_C(1) << 63));
    CHECK(bb_x86_shift_flags(F_CF | F_OF | F_ZF, 1, 0xff80u, 0, 0x80u, 1) == (F_CF | F_OF | F_ZF));
    CHECK((bb_x86_shift_flags(0, 1, 0xff80u, 8, 0x00u, 1) & (F_CF | F_OF | F_ZF)) == (F_CF | F_OF | F_ZF));
    CHECK((bb_x86_shift_flags(0, 2, (uint64_t)(int64_t)-1, 70, 0xffu, 1) & (F_CF | F_OF | F_SF)) == (F_CF | F_SF));

    ++tests_passed;
}

static void test_x87_sem_and_image_base_parity(void) {
    /* FSW condition codes */
    CHECK(bb_x86_fsw_compare(0x0200u, 1.0, 2.0) == (0x0200u | BB_X86_FSW_C0));
    CHECK(bb_x86_fsw_compare(0x0200u | BB_X86_FSW_CC, 2.0, 2.0) == (0x0200u | BB_X86_FSW_C3));
    CHECK(bb_x86_fsw_compare(0x0200u | BB_X86_FSW_CC, 3.0, 2.0) == 0x0200u);
    CHECK(bb_x86_fsw_compare(0x0200u, NAN, 1.0) == (0x0200u | BB_X86_FSW_CC));
    CHECK(bb_x86_fsw_compare(0x0200u, 1.0, NAN) == (0x0200u | BB_X86_FSW_CC));

    /* FCW rounding & x87 to int */
    const uint16_t fcw_near = 0u << 10;
    const uint16_t fcw_floor = 1u << 10;
    const uint16_t fcw_ceil = 2u << 10;
    const uint16_t fcw_trunc = 3u << 10;
    CHECK(bb_x86_round_fcw(1.5, 0, fcw_near) == 2.0);
    CHECK(bb_x86_round_fcw(-1.2, 0, fcw_floor) == -2.0);
    CHECK(bb_x86_round_fcw(1.2, 0, fcw_ceil) == 2.0);
    CHECK(bb_x86_round_fcw(-1.9, 0, fcw_trunc) == -1.0);
    CHECK(bb_x86_round_fcw(1.9, 1, fcw_ceil) == 1.0);
    CHECK(bb_x86_x87_to_int(32767.6, 0, fcw_near, 2) == INT16_MIN);
    CHECK(bb_x86_x87_to_int(32767.6, 1, fcw_ceil, 2) == INT16_MAX);
    CHECK(bb_x86_x87_to_int(2147483647.5, 0, fcw_near, 4) == INT32_MIN);
    CHECK(bb_x86_x87_to_int(2147483647.5, 1, fcw_ceil, 4) == INT32_MAX);
    CHECK(bb_x86_x87_to_int(NAN, 0, fcw_near, 8) == INT64_MIN);
    CHECK(bb_x86_x87_to_int(9223372036854775808.0, 0, fcw_near, 8) == INT64_MIN);

    /* 80-bit extended-precision round-trips, denormal, -0.0, Inf, NaN */
    uint64_t mant = 0;
    uint16_t se = 0;
    const double vals[] = {0.0, -0.0, 1.0, -3.5, 123456.789, 1e-100, 1e100};
    for (size_t i = 0; i < sizeof(vals) / sizeof(vals[0]); ++i) {
        bb_x86_f64_to_f80(vals[i], &mant, &se);
        const double rt = bb_x86_f80_to_f64(mant, se);
        CHECK(rt == vals[i]);
        CHECK(!!signbit(rt) == !!signbit(vals[i]));
    }
    bb_x86_f64_to_f80(INFINITY, &mant, &se);
    CHECK(isinf(bb_x86_f80_to_f64(mant, se)) && !signbit(bb_x86_f80_to_f64(mant, se)));
    bb_x86_f64_to_f80(-INFINITY, &mant, &se);
    CHECK(isinf(bb_x86_f80_to_f64(mant, se)) && signbit(bb_x86_f80_to_f64(mant, se)));
    bb_x86_f64_to_f80(NAN, &mant, &se);
    CHECK(isnan(bb_x86_f80_to_f64(mant, se)));
    /* 80-bit denormal (exp == 0, mant != 0) */
    CHECK(bb_x86_f80_to_f64(UINT64_C(1) << 62, 0) == 0.0);

    /* Shared bbcpu_image_base() returns 0 when weak symbol is unset or zero */
    CHECK(bbcpu_image_base() == 0);

    ++tests_passed;
}

static void test_tsc_scaling_and_hooked_max(void) {
    uint64_t n = 0, d = 0;

    /* 1.6 GHz / 24 MHz -> reduced ratio 200 / 3 */
    bb_x86_tsc_scale_factors(UINT64_C(1600000000), UINT64_C(24000000), &n, &d);
    CHECK(n == 200 && d == 3);

    /* 1.6 GHz / 1 GHz -> reduced ratio 8 / 5 */
    bb_x86_tsc_scale_factors(UINT64_C(1600000000), UINT64_C(1000000000), &n, &d);
    CHECK(n == 8 && d == 5);

    /* cnt_hz == 0 falls back to 24 MHz */
    bb_x86_tsc_scale_factors(UINT64_C(1600000000), 0, &n, &d);
    CHECK(n == 200 && d == 3);

    /* tsc_hz == 0 guarded cleanly to 0 / 1 (no divide-by-zero) */
    bb_x86_tsc_scale_factors(0, UINT64_C(24000000), &n, &d);
    CHECK(n == 0 && d == 1);
    bb_x86_tsc_scale_factors(0, 0, &n, &d);
    CHECK(n == 0 && d == 1);

    /* NULL outputs are safe no-ops */
    bb_x86_tsc_scale_factors(UINT64_C(1600000000), UINT64_C(24000000), NULL, &d);
    bb_x86_tsc_scale_factors(UINT64_C(1600000000), UINT64_C(24000000), &n, NULL);

    /* Overflow-safe timespec -> 1.6 GHz TSC conversion */
    CHECK(bb_x86_tsc_from_timespec(0, 0) == 0);
    CHECK(bb_x86_tsc_from_timespec(1, 0) == UINT64_C(1600000000));
    CHECK(bb_x86_tsc_from_timespec(0, 500000000) == UINT64_C(800000000));
    CHECK(bb_x86_tsc_from_timespec(1, 999999999) ==
          UINT64_C(1600000000) + (UINT64_C(999999999) * UINT64_C(8)) / UINT64_C(5));
    /* Large tv_sec (~95 years) that overflows old ((tv_sec * 1e9 + tv_nsec) * 8) / 5 */
    const uint64_t big_sec = UINT64_C(3000000000);
    CHECK(bb_x86_tsc_from_timespec(big_sec, UINT64_C(250000000)) ==
          big_sec * UINT64_C(1600000000) + UINT64_C(400000000));

    /* rc_cas 1/2/4/8-byte success and failure paths */
    uint8_t u8 = 0x12; uint16_t u16 = 0x1234; uint32_t u32 = 0x12345678u; uint64_t u64 = UINT64_C(0x1122334455667788);
    uint64_t seen = 0;
    CHECK(rc_cas((uint64_t)(uintptr_t)&u8, 1, 0x12, 0xab, &seen) == 1 && u8 == 0xab && seen == 0x12);
    CHECK(rc_cas((uint64_t)(uintptr_t)&u8, 1, 0x12, 0xcd, &seen) == 0 && u8 == 0xab && seen == 0xab);
    CHECK(rc_cas((uint64_t)(uintptr_t)&u16, 2, 0x1234, 0x5678, &seen) == 1 && u16 == 0x5678 && seen == 0x1234);
    CHECK(rc_cas((uint64_t)(uintptr_t)&u16, 2, 0x1234, 0x9abc, &seen) == 0 && u16 == 0x5678 && seen == 0x5678);
    CHECK(rc_cas((uint64_t)(uintptr_t)&u32, 4, 0x12345678u, 0xdeadbeefu, &seen) == 1 && u32 == 0xdeadbeefu && seen == 0x12345678u);
    CHECK(rc_cas((uint64_t)(uintptr_t)&u32, 4, 0x12345678u, 0x0u, &seen) == 0 && u32 == 0xdeadbeefu && seen == 0xdeadbeefu);
    CHECK(rc_cas((uint64_t)(uintptr_t)&u64, 8, UINT64_C(0x1122334455667788), UINT64_C(0x99aabbccddeeff00), &seen) == 1 &&
          u64 == UINT64_C(0x99aabbccddeeff00) && seen == UINT64_C(0x1122334455667788));
    CHECK(rc_cas((uint64_t)(uintptr_t)&u64, 8, 0, 1, &seen) == 0 &&
          u64 == UINT64_C(0x99aabbccddeeff00) && seen == UINT64_C(0x99aabbccddeeff00));

    /* bbcpu_config.h default contract */
    CHECK(BBCPU_HOOKED_MAX == 64);

    ++tests_passed;
}

static void test_f16c_and_minmax_sem_parity(void) {
    /* Exact zeros, signs, normals, max finite half (65504), and overflow to +/-Inf */
    CHECK(bb_x86_f32_to_f16(0.0f) == 0x0000u && rc_f32_to_f16(0.0f) == 0x0000u);
    CHECK(bb_x86_f32_to_f16(-0.0f) == 0x8000u && rc_f32_to_f16(-0.0f) == 0x8000u);
    CHECK(bb_x86_f32_to_f16(1.0f) == 0x3c00u && bb_x86_f16_to_f32(0x3c00u) == 1.0f);
    CHECK(bb_x86_f32_to_f16(-2.0f) == 0xc000u && bb_x86_f16_to_f32(0xc000u) == -2.0f);
    CHECK(bb_x86_f32_to_f16(65504.0f) == 0x7bffu && rc_f16_to_f32(0x7bffu) == 65504.0f);
    /* 65520.0f = exact midpoint between 65504 (odd ulp=1) and 65536 (overflow) -> rounds to +Inf (0x7c00) */
    CHECK(bb_x86_f32_to_f16(65520.0f) == 0x7c00u);
    CHECK(bb_x86_f32_to_f16(INFINITY) == 0x7c00u && bb_x86_f32_to_f16(-INFINITY) == 0xfc00u);
    CHECK(isinf(bb_x86_f16_to_f32(0x7c00u)) && !signbit(bb_x86_f16_to_f32(0x7c00u)));
    CHECK(isinf(bb_x86_f16_to_f32(0xfc00u)) && signbit(bb_x86_f16_to_f32(0xfc00u)));

    /* Subnormal tie-to-even and subnormal-to-normal carry */
    const float two_neg25 = ldexpf(1.0f, -25); /* exact tie between 0 and 2^-24 (even=0) */
    const float above_two_neg25 = ldexpf(1.5f, -25);
    const float below_min_norm_round_up = ldexpf(2047.75f, -25); /* rounds up to 2^-14 = 0x0400 */
    CHECK(bb_x86_f32_to_f16(two_neg25) == 0x0000u);
    CHECK(bb_x86_f32_to_f16(above_two_neg25) == 0x0001u);
    CHECK(bb_x86_f16_to_f32(0x0001u) == ldexpf(1.0f, -24));
    CHECK(bb_x86_f32_to_f16(below_min_norm_round_up) == 0x0400u);

    /* Signaling NaN -> quiet NaN with payload preservation */
    uint32_t snan_bits = 0x7f802001u; /* sNaN with bit 13 set */
    float snan_f = 0.0f;
    memcpy(&snan_f, &snan_bits, sizeof(snan_f));
    CHECK(bb_x86_f32_to_f16(snan_f) == 0x7e01u);
    float back_nan = bb_x86_f16_to_f32(0x7c01u); /* f16 sNaN -> quieted f32 qNaN */
    uint32_t back_bits = 0;
    memcpy(&back_bits, &back_nan, sizeof(back_bits));
    CHECK(isnan(back_nan) && (back_bits & 0x00402000u) == 0x00402000u);

    /* x86 MINSS/MAXSS/MINSD/MAXSD ordered tie & NaN second-operand semantics */
    CHECK(rc_fminf(NAN, 3.0f) == 3.0f);
    CHECK(isnan(rc_fminf(3.0f, NAN)));
    CHECK(rc_fmaxf(NAN, -3.0f) == -3.0f);
    CHECK(isnan(rc_fmaxf(-3.0f, NAN)));
    CHECK(signbit(rc_fminf(0.0f, -0.0f)) && !signbit(rc_fminf(-0.0f, 0.0f)));
    CHECK(signbit(rc_fmaxd(0.0, -0.0)) && !signbit(rc_fmaxd(-0.0, 0.0)));

    /* rc_vld / rc_vst / rc_vset bounds clamping */
    uint8_t buf[32];
    for (int i = 0; i < 32; ++i) buf[i] = (uint8_t)(i + 1);
    BbVec zero_ld = rc_vld((uint64_t)(uintptr_t)buf, 0);
    CHECK(zero_ld.q[0] == 0 && zero_ld.q[3] == 0);
    BbVec clamped_ld = rc_vld((uint64_t)(uintptr_t)buf, 64);
    CHECK(clamped_ld.b[0] == 1 && clamped_ld.b[31] == 32);
    BbVec dst;
    memset(&dst, 0xff, sizeof(dst));
    rc_vset(&dst, clamped_ld, 16, 1);
    CHECK(dst.b[15] == 16 && dst.b[16] == 0 && dst.b[31] == 0);
    uint8_t out_buf[32];
    memset(out_buf, 0, sizeof(out_buf));
    rc_vst((uint64_t)(uintptr_t)out_buf, -4, clamped_ld);
    CHECK(out_buf[0] == 0);
    rc_vst((uint64_t)(uintptr_t)out_buf, 64, clamped_ld);
    CHECK(out_buf[0] == 1 && out_buf[31] == 32);
}

int main(void) {
    bbcpu_add_guest_code((uintptr_t)code_buf, sizeof(code_buf));
    static BbCpu warm;
    bbcpu_run(&warm, 0);
    test_invalidate_and_epoch();
    test_double_shift_16bit();
    test_cvt_f2i_and_rc();
    test_pmaddwd_overflow();
    test_x87_frndint_and_fist();
    test_x86_sem_parity();
    test_x87_sem_and_image_base_parity();
    test_tsc_scaling_and_hooked_max();
    test_f16c_and_minmax_sem_parity();
    /* Wave 142 (#928): overflow-free TSC counter scaling, lazy flags, and vector byte clamping */
    CHECK(bb_x86_tsc_scale_counter(0u, 200u, 3u) == 0u);
    CHECK(bb_x86_tsc_scale_counter(12345u, 200u, 0u) == 0u);
    CHECK(bb_x86_tsc_scale_counter(24000000u, 200u, 3u) == UINT64_C(1600000000));
    /* Large 64-bit counter where raw counter * 200 overflows uint64_t */
    const uint64_t big_cnt = (UINT64_C(1) << 57) + UINT64_C(2);
    CHECK(bb_x86_tsc_scale_counter((UINT64_C(1) << 58) + UINT64_C(2), 200u, 3u) == UINT64_MAX);
    CHECK(bb_x86_tsc_scale_counter(big_cnt, 200u, 3u) == (big_cnt / 3u) * 200u + ((big_cnt % 3u) * 200u) / 3u);
    CHECK(bb_x86_tsc_scale_counter(UINT64_MAX, 200u, 3u) == UINT64_MAX);
    /* Lazy/eager flags parity across INC/DEC/LOGIC/ADD/SUB */
    CHECK(rc_flags(FK_INC, 0x7fu, 1u, 0x80u, 1, 1, 0u) == (BB_X86_F_CF | BB_X86_F_OF | BB_X86_F_AF | BB_X86_F_SF));
    CHECK(rc_flags(FK_DEC, 0x80u, 1u, 0x7fu, 1, 0, BB_X86_F_CF) == (BB_X86_F_OF | BB_X86_F_AF));
    CHECK((rc_flags(FK_LOGIC, 0u, 0u, 0u, 4, 1, BB_X86_F_ARITH) & BB_X86_F_ARITH) == (BB_X86_F_ZF | BB_X86_F_PF));
    CHECK(bb_x86_vec_clamp_bytes(-5, 32) == 0 && bb_x86_vec_clamp_bytes(16, 32) == 16 &&
          bb_x86_vec_clamp_bytes(64, 32) == 32);
    /* Wave 152 (#928): CSV substring matcher, pow2 table bit-width, FNV-1a 64-bit, and x87 arith */
    CHECK(bb_x86_csv_contains_substr(NULL, "worker") == 0);
    CHECK(bb_x86_csv_contains_substr("render,audio", NULL) == 0);
    CHECK(bb_x86_csv_contains_substr(",,render,,audio,", "main_audio_2") == 1);
    CHECK(bb_x86_csv_contains_substr("render,audio", "physics") == 0);
    {
        char long_csv[700];
        memset(long_csv, 'x', 600);
        memcpy(long_csv + 600, ",needle_tail", 13);
        CHECK(bb_x86_csv_contains_substr(long_csv, "my_needle_tail_thread") == 1);
    }
    CHECK(bb_x86_pow2_table_bits(0u, 10, 30) == 10);
    CHECK(bb_x86_pow2_table_bits(512u, 10, 30) == 10);
    CHECK(bb_x86_pow2_table_bits(513u, 10, 30) == 11);
    CHECK(bb_x86_pow2_table_bits((size_t)1u << 29, 10, 30) == 30);
    CHECK(bb_x86_pow2_table_bits(((size_t)1u << 29) + 1u, 10, 30) == 0);
    CHECK(bb_x86_pow2_table_bits(16u, 10, 63) == 0);
    CHECK(bb_x86_fnv1a64_byte(BB_X86_FNV1A64_INIT, 0xf5u) ==
          ((BB_X86_FNV1A64_INIT ^ UINT64_C(0xf5)) * UINT64_C(0x100000001b3)));
    CHECK(bb_x86_x87_arith(BB_X86_X87_ADD, 6.0, 2.0) == 8.0);
    CHECK(bb_x86_x87_arith(BB_X86_X87_MUL, 6.0, 2.0) == 12.0);
    CHECK(bb_x86_x87_arith(BB_X86_X87_SUB, 6.0, 2.0) == 4.0);
    CHECK(bb_x86_x87_arith(BB_X86_X87_SUBR, 6.0, 2.0) == -4.0);
    CHECK(bb_x86_x87_arith(BB_X86_X87_DIV, 6.0, 2.0) == 3.0);
    CHECK(bb_x86_x87_arith(BB_X86_X87_DIVR, 8.0, 2.0) == 0.25);
    /* Wave 172 (#928): subrange containment, snprintf clamp, and bounded decimal env-int parser */
    CHECK(bb_x86_range_contains(0x1000u, 0x100u, 0x1000u, 0x100u) == 1);
    CHECK(bb_x86_range_contains(0x1000u, 0x100u, 0x10f8u, 8u) == 1);
    CHECK(bb_x86_range_contains(0x1000u, 0x100u, 0x10f9u, 8u) == 0);
    CHECK(bb_x86_range_contains(0x1000u, 0x100u, 0x0fffu, 1u) == 0);
    CHECK(bb_x86_range_contains(0x1000u, 0x100u, 0x1000u, 0u) == 1);
    CHECK(bb_x86_range_contains(0x1000u, 0u, 0x1000u, 0u) == 1);
    CHECK(bb_x86_range_contains(0x1000u, 0u, 0x1000u, 1u) == 0);
    CHECK(bb_x86_range_contains(UINT64_MAX - 4u, 10u, UINT64_MAX - 4u, 2u) == 0);
    CHECK(bb_x86_range_contains(0x1000u, 0x100u, UINT64_MAX - 2u, 8u) == 0);
    CHECK(bb_x86_range_contains(UINT64_MAX - 8u, 8u, UINT64_MAX - 8u, 8u) == 1);
    CHECK(bb_x86_snprintf_clamped_len(-1, 224u) == 0u);
    CHECK(bb_x86_snprintf_clamped_len(0, 224u) == 0u);
    CHECK(bb_x86_snprintf_clamped_len(10, 0u) == 0u);
    CHECK(bb_x86_snprintf_clamped_len(42, 224u) == 42u);
    CHECK(bb_x86_snprintf_clamped_len(223, 224u) == 223u);
    CHECK(bb_x86_snprintf_clamped_len(224, 224u) == 223u);
    CHECK(bb_x86_snprintf_clamped_len(500, 224u) == 223u);
    CHECK(bb_x86_parse_int_bounded("42", 1, 100, 7) == 42);
    CHECK(bb_x86_parse_int_bounded("  15 \t\n", 1, 100, 7) == 15);
    CHECK(bb_x86_parse_int_bounded("-5", 1, 100, 7) == 1);
    CHECK(bb_x86_parse_int_bounded("0", 1, 100, 7) == 1);
    CHECK(bb_x86_parse_int_bounded("250", 1, 100, 7) == 100);
    CHECK(bb_x86_parse_int_bounded("99999999999999999999999999999", 1, INT_MAX, 7) == INT_MAX);
    CHECK(bb_x86_parse_int_bounded("-99999999999999999999999999999", 1, INT_MAX, 7) == 1);
    CHECK(bb_x86_parse_int_bounded("10abc", 1, 100, 7) == 7);
    CHECK(bb_x86_parse_int_bounded("   ", 1, 100, 7) == 7);
    CHECK(bb_x86_parse_int_bounded("", 1, 100, 7) == 7);
    CHECK(bb_x86_parse_int_bounded(NULL, 1, 100, 7) == 7);
    CHECK(bb_x86_parse_int_bounded("50", 100, 1, 7) == 7);
    printf("test_wave17_bbcpu: %d/8 passed\n", tests_passed);
    printf("test_wave17_bbcpu_wave132: f16c/minmax/rc_vset ok\n");
    printf("test_wave17_bbcpu_wave142: tsc_scale_counter/lazy_flags/vec_clamp ok\n");
    printf("test_wave17_bbcpu_wave152: csv_substr/pow2_bits/fnv1a64/x87_arith ok\n");
    printf("test_wave17_bbcpu_wave172: range_contains/snprintf_clamp/parse_int_bounded ok\n");
    return 0;
}
