/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Wave 17 unit tests for apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c (Issue #694). */
#define main bbrecomp_main
#include "../tools/recomp/bbrecomp.c"
#undef main

static int tests_passed;

#define CHECK(cond) do { \
    if (!(cond)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
        exit(1); \
    } \
} while (0)

static Insn make_nop(uint64_t off) {
    Insn ins;
    memset(&ins, 0, sizeof(ins));
    ins.off = off;
    ins.in.mnemonic = M(NOP);
    ins.in.length = 1;
    return ins;
}

static Insn make_jmp_reg(uint64_t off, uint8_t reg) {
    Insn ins;
    memset(&ins, 0, sizeof(ins));
    ins.off = off;
    ins.in.mnemonic = M(JMP);
    ins.in.length = 2;
    ins.in.count = 1;
    ins.in.op[0].type = OP_REG;
    ins.in.op[0].kind = RK_GPR;
    ins.in.op[0].size = 8;
    ins.in.op[0].reg = reg;
    return ins;
}

static size_t build_jump_table_seq(Insn *list, uint64_t fn_off, uint64_t table_off, uint32_t max_idx) {
    size_t n = 0;
    /* 0: cmp rsi, max_idx */
    memset(&list[n], 0, sizeof(list[n]));
    list[n].off = fn_off;
    list[n].in.mnemonic = M(CMP);
    list[n].in.length = 4;
    list[n].in.count = 2;
    list[n].in.op[0] = (BbOp){.type = OP_REG, .kind = RK_GPR, .size = 4, .reg = RSI};
    list[n].in.op[1] = (BbOp){.type = OP_IMM, .size = 4, .disp = (int64_t)max_idx};
    ++n;

    /* 1: jnbe (ja) default */
    memset(&list[n], 0, sizeof(list[n]));
    list[n].off = fn_off + 4;
    list[n].in.mnemonic = M(JNBE);
    list[n].in.length = 2;
    list[n].in.count = 1;
    list[n].in.op[0] = (BbOp){.type = OP_IMM, .size = 1, .disp = 0x20};
    ++n;

    /* 2: lea rdx, [rip + disp] -> table_off */
    memset(&list[n], 0, sizeof(list[n]));
    list[n].off = fn_off + 6;
    list[n].in.mnemonic = M(LEA);
    list[n].in.length = 7;
    list[n].in.count = 2;
    list[n].in.op[0] = (BbOp){.type = OP_REG, .kind = RK_GPR, .size = 8, .reg = RDX};
    list[n].in.op[1] = (BbOp){
        .type = OP_AGEN, .size = 8, .base = 0xfe, .index = 0xff, .scale = 1,
        .disp = (int64_t)(table_off - (fn_off + 6 + 7))
    };
    ++n;

    /* 3: movsxd rax, dword [rdx + rsi*4] */
    memset(&list[n], 0, sizeof(list[n]));
    list[n].off = fn_off + 13;
    list[n].in.mnemonic = M(MOVSXD);
    list[n].in.length = 4;
    list[n].in.count = 2;
    list[n].in.op[0] = (BbOp){.type = OP_REG, .kind = RK_GPR, .size = 8, .reg = RAX};
    list[n].in.op[1] = (BbOp){.type = OP_MEM, .size = 4, .base = RDX, .index = RSI, .scale = 4, .disp = 0};
    ++n;

    /* 4: add rax, rdx */
    memset(&list[n], 0, sizeof(list[n]));
    list[n].off = fn_off + 17;
    list[n].in.mnemonic = M(ADD);
    list[n].in.length = 3;
    list[n].in.count = 2;
    list[n].in.op[0] = (BbOp){.type = OP_REG, .kind = RK_GPR, .size = 8, .reg = RAX};
    list[n].in.op[1] = (BbOp){.type = OP_REG, .kind = RK_GPR, .size = 8, .reg = RDX};
    ++n;

    /* 5: jmp rax */
    list[n++] = make_jmp_reg(fn_off + 20, RAX);
    return n;
}

static void test_jump_table_underflow(void) {
    /* 4 instructions ending in jmp rax with no matching add rax, reg -> must not underflow list[a - 1] */
    Insn list[4];
    list[0] = make_nop(0x100);
    list[1] = make_nop(0x101);
    list[2] = make_nop(0x102);
    list[3] = make_jmp_reg(0x103, RAX);

    uint8_t seen[64] = {0};
    uint64_t work[16] = {0};
    size_t pending = 0;
    table_target_count = 0;

    CHECK(jump_table((Function){0x100, 64}, list, 4, work, &pending, 16, seen) == 0);
    CHECK(pending == 0);
    CHECK(table_target_count == 0);
    ++tests_passed;
}

static void test_jump_table_bounds_and_atomicity(void) {
    uint8_t fake_img[0x400];
    memset(fake_img, 0, sizeof(fake_img));
    base = (uint64_t)(uintptr_t)fake_img;
    image_size = sizeof(fake_img);

    const Function fn = {0x100, 0x100};
    uint8_t seen[0x100] = {0};
    uint64_t work[16] = {0};
    Insn list[8];

    /* 1. Table completely out of image_size */
    size_t n = build_jump_table_seq(list, fn.offset, 0x500, 3);
    size_t pending = 0;
    table_target_count = 0;
    CHECK(jump_table(fn, list, n, work, &pending, 16, seen) == 0);
    CHECK(pending == 0 && table_target_count == 0);

    /* 2. Table starts inside image_size but entries * 4 overflows image_size */
    n = build_jump_table_seq(list, fn.offset, 0x3f8, 3); /* 4 entries = 16 bytes > 8 bytes left */
    CHECK(jump_table(fn, list, n, work, &pending, 16, seen) == 0);
    CHECK(pending == 0 && table_target_count == 0);

    /* 3. Atomic validation: entry 0 valid, entry 1 out of function bounds -> no partial mutation */
    const uint64_t tbl = 0x200;
    int32_t rels_bad[4] = {-0xe0, 0x500, -0xd0, -0xc0}; /* entry 0 -> 0x120 (ok), entry 1 -> 0x700 (bad) */
    memcpy(fake_img + tbl, rels_bad, sizeof(rels_bad));
    n = build_jump_table_seq(list, fn.offset, tbl, 3);
    pending = 1;
    work[0] = 0x111;
    table_target_count = 0;
    CHECK(jump_table(fn, list, n, work, &pending, 16, seen) == 0);
    CHECK(pending == 1 && work[0] == 0x111 && table_target_count == 0);

    /* 4. Carbon fix: valid 4-entry table, but work_capacity too small -> no partial mutation */
    int32_t rels_ok[4] = {-0xe0, -0xd0, -0xc0, -0xb0}; /* 0x120, 0x130, 0x140, 0x150 */
    memcpy(fake_img + tbl, rels_ok, sizeof(rels_ok));
    pending = 2;
    CHECK(jump_table(fn, list, n, work, &pending, 4, seen) == 0); /* needs 4 slots, only 2 free */
    CHECK(pending == 2 && table_target_count == 0);

    /* 5. Happy path with exact capacity */
    pending = 0;
    CHECK(jump_table(fn, list, n, work, &pending, 4, seen) == 1);
    CHECK(pending == 4);
    CHECK(table_target_count == 4);
    CHECK(work[0] == 0x120 && work[1] == 0x130 && work[2] == 0x140 && work[3] == 0x150);

    free(table_targets);
    table_targets = NULL;
    table_target_capacity = 0;
    table_target_count = 0;
    ++tests_passed;
}

int main(void) {
    test_jump_table_underflow();
    test_jump_table_bounds_and_atomicity();
    printf("test_wave17_bbrecomp: %d/2 passed\n", tests_passed);
    return 0;
}
