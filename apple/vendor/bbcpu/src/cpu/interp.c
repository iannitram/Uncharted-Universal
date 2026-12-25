/* SPDX-License-Identifier: GPL-2.0-or-later */
/* bbcpu interpreter: integer instructions, control flow and the guest -> host call bridge.
 * Vector and x87 instructions are in interp_vec.c and interp_x87.c. Flags are computed eagerly. */
#include "cpu_internal.h"
#include "trace.h"
#include "x86_sem.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define M(name) ZYDIS_MNEMONIC_##name

/* ---- operands ---- */

uint64_t bbcpu_addr(BbCpu *cpu, const BbInsn *in, const BbOp *op) {
    uint64_t address = (uint64_t)op->disp;
    if (op->base == 0xfe) address += cpu->rip + in->length;
    else if (op->base != 0xff) address += cpu->r[op->base];
    if (op->index != 0xff) address += cpu->r[op->index] * op->scale;
    if (op->segment == 1) address += cpu->fs_base;
    else if (op->segment == 2) address += cpu->gs_base;
    return address;
}

static uint64_t read_gpr(const BbCpu *cpu, const BbOp *op, int size) {
    if (op->high8) return (cpu->r[op->reg] >> 8) & 0xff;
    return cpu->r[op->reg] & bb_mask(size);
}

static void write_gpr(BbCpu *cpu, const BbOp *op, int size, uint64_t value) {
    uint64_t *r = &cpu->r[op->reg];
    if (op->high8) *r = (*r & ~UINT64_C(0xff00)) | ((value & 0xff) << 8);
    else if (size == 8) *r = value;
    else if (size == 4) *r = (uint32_t)value; /* 32-bit writes zero the upper half */
    else *r = (*r & ~bb_mask(size)) | (value & bb_mask(size));
}

uint64_t bbcpu_read(BbCpu *cpu, const BbInsn *in, const BbOp *op) {
    switch (op->type) {
    case OP_REG:
        if (op->kind == RK_GPR) return read_gpr(cpu, op, op->size);
        if (op->kind == RK_VEC) return cpu->v[op->reg].q[0] & bb_mask(op->size);
        bbcpu_fatal(cpu, in, "read of an unsupported register kind");
    case OP_MEM: return bb_load(bbcpu_addr(cpu, in, op), op->size);
    case OP_AGEN: return bbcpu_addr(cpu, in, op);
    case OP_IMM: return (uint64_t)op->disp & bb_mask(op->size ? op->size : 8);
    default: bbcpu_fatal(cpu, in, "read of an empty operand");
    }
}

void bbcpu_write(BbCpu *cpu, const BbInsn *in, const BbOp *op, uint64_t value) {
    if (op->type == OP_REG && op->kind == RK_GPR) write_gpr(cpu, op, op->size, value);
    else if (op->type == OP_MEM) bb_store(bbcpu_addr(cpu, in, op), op->size, value);
    else bbcpu_fatal(cpu, in, "write to an unsupported operand");
}

/* Immediates are sign-extended to the destination size. */
static uint64_t read_src(BbCpu *cpu, const BbInsn *in, const BbOp *op, int size) {
    if (op->type == OP_IMM) return (uint64_t)op->disp & bb_mask(size);
    return bbcpu_read(cpu, in, op);
}

static void push(BbCpu *cpu, uint64_t value) {
    cpu->r[RSP] -= 8;
    bb_store(cpu->r[RSP], 8, value);
}
static uint64_t pop(BbCpu *cpu) {
    const uint64_t value = bb_load(cpu->r[RSP], 8);
    cpu->r[RSP] += 8;
    return value;
}

/* ---- flags ---- */

static void set_szp(BbCpu *cpu, uint64_t result, int size) {
    cpu->flags = bb_x86_szp_flags(cpu->flags, result, size);
}

static void flags_add(BbCpu *cpu, uint64_t a, uint64_t b, uint64_t carry, uint64_t r, int size) {
    cpu->flags = bb_x86_carry_flags(cpu->flags, 0, a, b, carry, r, size);
}

static void flags_sub(BbCpu *cpu, uint64_t a, uint64_t b, uint64_t borrow, uint64_t r, int size) {
    cpu->flags = bb_x86_carry_flags(cpu->flags, 1, a, b, borrow, r, size);
}

static void flags_logic(BbCpu *cpu, uint64_t r, int size) {
    cpu->flags = bb_x86_lazy_flags(BB_X86_FK_LOGIC, 0, 0, r, size, 0, cpu->flags);
}

static int condition(const BbCpu *cpu, int cc) {
    const uint4_t_dummy:;
}
