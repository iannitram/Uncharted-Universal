/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The runtime interface of recompiled game code (bloodborne-recomp's docs/RECOMPILATION.md): what the C written by
 * tools/recomp/bbrecomp.c includes, and what the program (the game, tools/recomp/replay.c) gives it.
 *
 * A recompiled function takes the guest CPU state at the function's entry (its return address on
 * top of the guest stack) and returns with cpu->rip at the address it returned to, as the guest
 * code does. Guest registers live in locals inside; the CPU flags are computed lazily (RcFlags):
 * clang drops what no instruction reads. */
#ifndef BB_RECOMP_RC_H
#define BB_RECOMP_RC_H
#include "../cpu/cpu_internal.h"
#include "../cpu/x86_sem.h"

#ifdef __cplusplus
extern "C" {
#endif

#define BB_RECOMP_API_VERSION 4u
#define BB_RECOMP_INIT "bb_recomp_init"

typedef struct {
    uint32_t version;
    uint64_t image_base;
    /* Runs the guest instruction at cpu->rip (the interpreter); returns the next rip. */
    uint64_t (*step)(BbCpu *cpu);
    /* A call of guest `target` returning to `next` (nothing pushed yet); cpu->rip is `next` after. */
    void (*call)(BbCpu *cpu, uint64_t target, uint64_t next);
    /* A tail call of cpu->rip (the function's return address on top of the stack); cpu->rip is
     * where it returned to after. */
    void (*tail)(BbCpu *cpu);
    /* The rest of the function from cpu->rip in the translator (its return address at entry_rsp);
     * cpu->rip is where it returned to after. */
    void (*bail)(BbCpu *cpu, uint64_t entry_rsp);
    /* Code generated with BB_RECOMP_TRACE=1 calls this before each instruction (its image
     * offset, the guest registers): tools/recomp/replay.c --lockstep. NULL elsewhere. */
    void (*trace)(uint64_t offset, const uint64_t r[16], const BbCpu *cpu);
} RcApi;

#ifndef BB_CPU_TRACE_H
typedef void (*RcFn)(BbCpu *cpu);
#endif
/* A recompiled function: its image offset and size, and the hash of the code it was generated
 * from (bbcpu_recomp_hash): a function the game's patches changed is left to the translator.
 * `direct`: the slot the library's own calls of it go through, NULL until the program sets it to
 * `fn` (the functions it runs); empty, they go through RcApi.call. */
typedef struct { uint64_t offset, size, hash; RcFn fn; RcFn *direct; } RcFunction;
/* The library's entry point: keeps `api`, returns its functions. */
typedef const RcFunction *(*RcInit)(const RcApi *api, size_t *count);

/* ---- for generated code ---- */

/* Lazy flags: the last flag-setting operation and its operands, or FK_CPU (in cpu->flags). */
enum { FK_CPU, FK_ADD, FK_SUB, FK_LOGIC, FK_INC, FK_DEC };
static inline uint64_t rc_mask(int size) { return bb_x86_mask(size); }

/* RFLAGS from the lazy state (as the interpreter computes them). */
static inline uint64_t rc_flags(int kind, uint64_t a, uint64_t b, uint64_t r, int size, int saved_cf,
                                uint64_t cpu_flags) {
    if (kind == FK_CPU) return cpu_flags;
    const uint64_t m = rc_mask(size), sign = bb_x86_sign(size);
    a &= m; b &= m; r &= m;
    uint64_t f = cpu_flags & ~(uint64_t)F_ARITH;
    int cf = 0, of = 0, af = 0;
    switch (kind) {
    case FK_ADD: cf = r < a; of = ((a ^ r) & (b ^ r) & sign) != 0; af = ((a ^ b ^ r) & 0x10) != 0; break;
    case FK_SUB: cf = a < b; of = ((a ^ b) & (a ^ r) & sign) != 0; af = ((a ^ b ^ r) & 0x10) != 0; break;
    case FK_INC: cf = saved_cf; of = r == sign; af = ((a ^ 1 ^ r) & 0x10) != 0; break;
    case FK_DEC: cf = saved_cf; of = r == sign - 1; af = ((a ^ 1 ^ r) & 0x10) != 0; break;
    default: break; /* FK_LOGIC: CF, OF, AF clear */
    }
    if (cf) f |= F_CF;
    if (of) f |= F_OF;
    if (af) f |= F_AF;
    return bb_x86_szp_flags(f, r, size);
}

/* Condition code cc (0 o, 1 no, 2 b, 3 nb, 4 z, ... 15 nle) of the lazy state. */
static inline int rc_cond(int cc, int kind, uint64_t a, uint64_t b, uint64_t r, int size, int saved_cf,
                          uint64_t cpu_flags) {
    const uint64_t f = rc_flags(kind, a, b, r, size, saved_cf, cpu_flags);
    return bb_x86_cc_eval(cc, !!(f & F_CF), !!(f & F_ZF), !!(f & F_SF), !!(f & F_OF), !!(f & F_PF));
}

/* Guest memory: x86 ordering between threads (bb_load/bb_store: acquire/release). The stack too:
 * other threads read and write structures on it (the game's jobs report into their creator's
 * stack), so plain accesses there let the compiler reorder or merge what another thread sees. */
static inline uint64_t rc_ld(uint64_t address, int size) { return bb_load(address, size); }
static inline void rc_st(uint64_t address, int size, uint64_t value) { bb_store(address, size, value); }
static inline uint64_t rc_lds(uint64_t address, int size) { return bb_load(address, size); }
static inline void rc_sts(uint64_t address, int size, uint64_t value) { bb_store(address, size, value); }

/* One atomic compare-and-exchange (lock prefixes; the interpreter's atomic_cas): *seen gets the
 * value the operation found. */
static inline int rc_cas(uint64_t address, int size, uint64_t expected, uint64_t desired, uint64_t *seen) {
    return bb_x86_atomic_cas(address, size, expected, desired, seen);
}

/* SZP of a result into flags f (the interpreter's set_szp). */
static inline uint64_t rc_szp(uint64_t f, uint64_t r, int size) {
    return bb_x86_szp_flags(f, r, size);
}

/* Flags after adc (sub = 0) or sbb (sub = 1) of a and b with carry giving r (the interpreter's). */
static inline uint64_t rc_carry_flags(uint64_t f, int sub, uint64_t a, uint64_t b, uint64_t carry, uint64_t r, int size) {
    return bb_x86_carry_flags(f, sub, a, b, carry, r, size);
}

/* Float to integer conversions (the interpreter's cvt_f2i32/64): out of range, the "integer
 * indefinite"; rounding from mxcsr unless truncating. */
static inline double rc_round_mxcsr(double x, uint32_t mxcsr) {
    return bb_x86_round_mxcsr(x, 0, mxcsr);
}
static inline int32_t rc_f2i32(double x, int truncate, uint32_t mxcsr) {
    return bb_x86_f2i32(x, truncate, mxcsr);
}
static inline int64_t rc_f2i64(double x, int truncate, uint32_t mxcsr) {
    return bb_x86_f2i64(x, truncate, mxcsr);
}

/* Flags after shl/shr/sar of `a` by `count` (masked, non-zero) giving `r` (the interpreter's). */
static inline uint64_t rc_shift_flags(uint64_t f, int kind, uint64_t a, unsigned count, uint64_t r, int size) {
    return bb_x86_shift_flags(f, kind, a, count, r, size);
}

/* Vector operands (the interpreter's vread/vwrite): memory loads and stores with x86 ordering;
 * a register destination gets `bytes`, VEX forms zeros above them. */
static inline BbVec rc_vld(uint64_t address, int size) {
    BbVec v;
    memset(&v, 0, sizeof(v));
    if (size <= 0) return v;
    if (size > (int)sizeof(v.b)) size = (int)sizeof(v.b);
    memcpy(v.b, (const void *)(uintptr_t)address, (size_t)size);
    bb_fence_load();
    return v;
}
static inline void rc_vst(uint64_t address, int size, BbVec v) {
    if (size <= 0) return;
    if (size > (int)sizeof(v.b)) size = (int)sizeof(v.b);
    bb_fence_store();
    memcpy((void *)(uintptr_t)address, v.b, (size_t)size);
}
static inline void rc_vset(BbVec *d, BbVec v, int bytes, int vex) {
    if (!d) return;
    if (bytes < 0) bytes = 0;
    if (bytes > (int)sizeof(d->b)) bytes = (int)sizeof(d->b);
    if (bytes > 0) memcpy(d->b, v.b, (size_t)bytes);
    if (vex && bytes < (int)sizeof(d->b)) memset(d->b + bytes, 0, (size_t)((int)sizeof(d->b) - bytes));
}
static inline BbVec rc_vgpr(uint64_t value) {
    BbVec v;
    memset(&v, 0, sizeof(v));
    v.q[0] = value;
    return v;
}

/* cmpps predicates (the interpreter's fcompare). */
static inline int rc_fcompare(double a, double b, int predicate) {
    return bb_x86_fcompare(a, b, predicate);
}

/* roundss/roundps (the interpreter's round_mode): the mode from imm, or mxcsr with imm bit 2. */
static inline double rc_round_mode(double x, int imm, uint32_t mxcsr) {
    return bb_x86_round_mode(x, imm, mxcsr);
}

/* Saturations of the pack and saturating add/sub instructions (the interpreter's). */
static inline int16_t rc_sat16(int32_t v) { return bb_x86_sat16(v); }
static inline uint16_t rc_usat16(int32_t v) { return bb_x86_usat16(v); }
static inline int8_t rc_sat8(int32_t v) { return bb_x86_sat8(v); }
static inline uint8_t rc_usat8(int32_t v) { return bb_x86_usat8(v); }

/* x86 ordered min/max and IEEE-754 F16C conversions shared with interp_vec.c (Wave 132, #928). */
static inline float rc_fminf(float a, float b) { return bb_x86_fminf(a, b); }
static inline float rc_fmaxf(float a, float b) { return bb_x86_fmaxf(a, b); }
static inline double rc_fmind(double a, double b) { return bb_x86_fmind(a, b); }
static inline double rc_fmaxd(double a, double b) { return bb_x86_fmaxd(a, b); }
static inline uint16_t rc_f32_to_f16(float value) { return bb_x86_f32_to_f16(value); }
static inline float rc_f16_to_f32(uint16_t h) { return bb_x86_f16_to_f32(h); }

/* rdtsc: the guest's 1.6 GHz counter, as bbcpu_tsc computes it (interp.c). */
#if defined(__aarch64__)
static inline uint64_t rc_tsc(void) {
    static uint64_t num, den;
    uint64_t d = __atomic_load_n(&den, __ATOMIC_ACQUIRE);
    if (!d) {
        uint64_t hz, n;
        __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
        bb_x86_tsc_scale_factors(BBCPU_TSC_HZ, hz, &n, &d);
        __atomic_store_n(&num, n, __ATOMIC_RELAXED);
        __atomic_store_n(&den, d, __ATOMIC_RELEASE);
    }
    uint64_t counter;
    __asm__ volatile("mrs %0, cntvct_el0" : "=r"(counter));
    return counter * __atomic_load_n(&num, __ATOMIC_RELAXED) / d;
}
#else
#include <time.h>
static inline uint64_t rc_tsc(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return bb_x86_tsc_from_timespec(t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0,
                                     t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0);
}
#endif

/* comiss/ucomiss flags (the interpreter's comis). */
static inline uint64_t rc_comis(uint64_t f, double a, double b) {
    return bb_x86_comis_flags(f, a, b);
}

#ifdef __cplusplus
}
#endif
#endif
