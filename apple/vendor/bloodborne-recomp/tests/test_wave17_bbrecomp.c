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

static void test_elf64_load_vaddr_and_gpr64_helpers(void) {
    /* Valid PT_LOAD segment */
    Elf64_Phdr ph = {0};
    ph.p_type = PT_LOAD;
    ph.p_offset = 0x100;
    ph.p_filesz = 0x200;
    ph.p_memsz = 0x300;
    ph.p_vaddr = 0x1000;
    CHECK(bbrecomp_elf64_valid_load_segment(&ph, 0x400) == 1);
    CHECK(bbrecomp_elf64_valid_load_segment(NULL, 0x400) == 0);

    /* Reject overflowing p_offset + p_filesz */
    ph.p_offset = 0x300;
    ph.p_filesz = 0x200;
    CHECK(bbrecomp_elf64_valid_load_segment(&ph, 0x400) == 0);

    /* Reject p_filesz > p_memsz */
    ph.p_offset = 0x100;
    ph.p_filesz = 0x200;
    ph.p_memsz = 0x100;
    CHECK(bbrecomp_elf64_valid_load_segment(&ph, 0x400) == 0);

    /* Reject overflowing p_vaddr + p_memsz */
    ph.p_memsz = 0x300;
    ph.p_vaddr = UINT64_MAX - 0x100;
    CHECK(bbrecomp_elf64_valid_load_segment(&ph, 0x400) == 0);

    /* bbrecomp_elf64_vaddr_to_offset: valid range, BSS tail rejection, multi-byte span boundary */
    unsigned char elf[0x400];
    memset(elf, 0, sizeof(elf));
    Elf64_Ehdr eh = {0};
    memcpy(eh.e_ident, "\x7f""ELF", 4);
    eh.e_ehsize = sizeof(Elf64_Ehdr);
    eh.e_phentsize = sizeof(Elf64_Phdr);
    eh.e_phnum = 1;
    eh.e_phoff = sizeof(Elf64_Ehdr);
    Elf64_Phdr valid_ph = {0};
    valid_ph.p_type = PT_LOAD;
    valid_ph.p_offset = 0x100;
    valid_ph.p_filesz = 0x200;
    valid_ph.p_memsz = 0x300;
    valid_ph.p_vaddr = 0x1000;
    memcpy(elf, &eh, sizeof(eh));
    memcpy(elf + eh.e_phoff, &valid_ph, sizeof(valid_ph));

    uint64_t off = 0;
    CHECK(bbrecomp_elf64_vaddr_to_offset(elf, sizeof(elf), 0x1010, 4, &off) == 1 && off == 0x110);
    /* Exact end of p_filesz */
    CHECK(bbrecomp_elf64_vaddr_to_offset(elf, sizeof(elf), 0x11fc, 4, &off) == 1 && off == 0x2fc);
    /* Span crosses end of p_filesz into BSS */
    CHECK(bbrecomp_elf64_vaddr_to_offset(elf, sizeof(elf), 0x11fd, 4, &off) == 0);
    /* BSS tail [p_filesz, p_memsz) rejected */
    CHECK(bbrecomp_elf64_vaddr_to_offset(elf, sizeof(elf), 0x1200, 1, &off) == 0);
    /* Out of range / NULL guards */
    CHECK(bbrecomp_elf64_vaddr_to_offset(NULL, sizeof(elf), 0x1000, 1, &off) == 0);
    CHECK(bbrecomp_elf64_vaddr_to_offset(elf, sizeof(elf), 0x1000, 1, NULL) == 0);

    /* Unaligned e_phoff (65) must work without misaligned pointer UB */
    eh.e_phoff = 65;
    memcpy(elf, &eh, sizeof(eh));
    memcpy(elf + eh.e_phoff, &valid_ph, sizeof(valid_ph));
    off = 0;
    CHECK(bbrecomp_elf64_vaddr_to_offset(elf, sizeof(elf), 0x1010, 4, &off) == 1 && off == 0x110);

    /* bbrecomp_gpr64_index_range */
    CHECK(bbrecomp_gpr64_index_range(ZYDIS_REGISTER_RAX, ZYDIS_REGISTER_RAX, ZYDIS_REGISTER_R15) == 0);
    CHECK(bbrecomp_gpr64_index_range(ZYDIS_REGISTER_RSP, ZYDIS_REGISTER_RAX, ZYDIS_REGISTER_R15) == 4);
    CHECK(bbrecomp_gpr64_index_range(ZYDIS_REGISTER_R15, ZYDIS_REGISTER_RAX, ZYDIS_REGISTER_R15) == 15);
    CHECK(bbrecomp_gpr64_index_range(ZYDIS_REGISTER_XMM0, ZYDIS_REGISTER_RAX, ZYDIS_REGISTER_R15) == -1);
    CHECK(bbrecomp_gpr64_index_range(ZYDIS_REGISTER_NONE, ZYDIS_REGISTER_RAX, ZYDIS_REGISTER_R15) == -1);

    ++tests_passed;
}

static void test_rip_window_helpers(void) {
    const uint64_t code_at = UINT64_C(0x30000000000);
    const uint64_t scratch_at = UINT64_C(0x31000000000);
    const size_t rip_size = 1u << 15; /* 32 KiB */
    const size_t scratch_size = 1u << 16; /* 64 KiB */
    uint64_t page = 0;

    /* Valid target inside 32 KiB window */
    CHECK(bbrecomp_valid_rip_window(UINT64_C(0x32000001234), 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 1 &&
          page == UINT64_C(0x32000000000));
    /* Exact boundary: target + 32 == page + rip_size */
    CHECK(bbrecomp_valid_rip_window(UINT64_C(0x32000000000) + rip_size - 32u, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 1);
    /* Span crosses end of window (Note: target = base + 0x7fe1 aligns to page = base + 0x4000 -> ok;
     * target = base + 0x3fe1 aligns to base -> offset 0x3fe1 + 32 <= 0x8000 ok;
     * when window_bytes == page_size == 0x4000, offset 0x3fe1 + 32 > 0x4000 fails!) */
    CHECK(bbrecomp_valid_rip_window(UINT64_C(0x32000003fe1), 32u, 0x4000u, 0x4000u,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    /* NULL page rejected */
    CHECK(bbrecomp_valid_rip_window(0x100u, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    /* UINT64_MAX wraparound (~0ull and ~0ull - 15) rejected */
    CHECK(bbrecomp_valid_rip_window(UINT64_MAX, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    CHECK(bbrecomp_valid_rip_window(UINT64_MAX - 15u, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    CHECK(bbrecomp_valid_rip_window(UINT64_C(0xffffffffffff8010), 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    /* Overlap with CODE_AT (including page just below CODE_AT whose 32 KiB window reaches CODE_AT) */
    CHECK(bbrecomp_valid_rip_window(code_at + 0x100u, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    CHECK(bbrecomp_valid_rip_window(code_at - 0x4000u + 0x10u, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    /* Overlap with SCRATCH_AT */
    CHECK(bbrecomp_valid_rip_window(scratch_at + 0x8000u, 32u, 0x4000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, &page) == 0);
    /* Invalid page_size (non-power-of-two or 0) */
    CHECK(bbrecomp_valid_rip_window(UINT64_C(0x32000001000), 32u, 0x3000u, rip_size,
                                    code_at, 0x4000u, scratch_at, scratch_size, NULL) == 0);
}

int main(void) {
    test_jump_table_underflow();
    test_jump_table_bounds_and_atomicity();
    test_elf64_load_vaddr_and_gpr64_helpers();
    test_rip_window_helpers();
    /* Wave 143 (#929): setjmp symbol classifier, truncation-safe parent dir, and strict TSV pair parser */
    CHECK(bbrecomp_is_setjmp_symbol("setjmp") == 1 &&
          bbrecomp_is_setjmp_symbol("_setjmp") == 1 &&
          bbrecomp_is_setjmp_symbol("__setjmp") == 1 &&
          bbrecomp_is_setjmp_symbol("sigsetjmp") == 1 &&
          bbrecomp_is_setjmp_symbol("__sigsetjmp") == 1 &&
          bbrecomp_is_setjmp_symbol("longjmp") == 0 &&
          bbrecomp_is_setjmp_symbol(NULL) == 0);
    char dir_buf[16];
    CHECK(bbrecomp_parent_dir_prefix("out/functions.tsv", dir_buf, sizeof(dir_buf)) == 1 &&
          strcmp(dir_buf, "out/") == 0);
    CHECK(bbrecomp_parent_dir_prefix("functions.tsv", dir_buf, sizeof(dir_buf)) == 1 &&
          strcmp(dir_buf, "") == 0);
    CHECK(bbrecomp_parent_dir_prefix("/very/long/directory/path/functions.tsv", dir_buf, sizeof(dir_buf)) == 0);
    uint64_t col_a = 0, col_b = 0;
    CHECK(bbrecomp_parse_tsv_u64_pair("0x1040\t256\n", 16, 10, &col_a, &col_b) == 1 &&
          col_a == 0x1040u && col_b == 256u);
    CHECK(bbrecomp_parse_tsv_u64_pair("1040\t2080\r\n", 16, 16, &col_a, &col_b) == 1 &&
          col_a == 0x1040u && col_b == 0x2080u);
    CHECK(bbrecomp_parse_tsv_u64_pair("-1\t64\n", 16, 10, &col_a, &col_b) == 0);
    CHECK(bbrecomp_parse_tsv_u64_pair("0x100\t18446744073709551616\n", 16, 10, &col_a, &col_b) == 0);
    CHECK(bbrecomp_parse_tsv_u64_pair("0x100\t64junk\n", 16, 10, &col_a, &col_b) == 0);
    CHECK(bbrecomp_parse_tsv_u64_pair("0x1040\t256\t12\t3\n", 16, 10, &col_a, &col_b) == 1 &&
          col_a == 0x1040ULL && col_b == 256ULL);
    CHECK(bbrecomp_parse_tsv_u64_pair("0x100\t64 junk\n", 16, 10, &col_a, &col_b) == 0);
    /* Wave 173 (#929): hex byte-line decoder, bounded hex-span, bounded int, and buf-append advance */
    {
        uint8_t out_bytes[16];
        CHECK(bbrecomp_parse_hex_bytes_line("4889e5\n", out_bytes, 15u) == 3u &&
              out_bytes[0] == 0x48u && out_bytes[1] == 0x89u && out_bytes[2] == 0xe5u);
        CHECK(bbrecomp_parse_hex_bytes_line("4889E5 comment\n", out_bytes, 15u) == 3u &&
              out_bytes[2] == 0xe5u);
        CHECK(bbrecomp_parse_hex_bytes_line(" 4889e5\n", out_bytes, 15u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("+489e5\n", out_bytes, 15u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("-489e5\n", out_bytes, 15u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("4\n", out_bytes, 15u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("48a\n", out_bytes, 15u) == 1u && out_bytes[0] == 0x48u);
        CHECK(bbrecomp_parse_hex_bytes_line(NULL, out_bytes, 15u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("4889e5", NULL, 15u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("4889e5", out_bytes, 0u) == 0u);
        CHECK(bbrecomp_parse_hex_bytes_line("00112233445566778899aabbccddeeff00\n", out_bytes, 15u) == 15u &&
              out_bytes[14] == 0xeeu);
        uint64_t hv = 0;
        CHECK(bbrecomp_parse_hex_span("1a2B3c", 6u, &hv) == 1 && hv == UINT64_C(0x1a2b3c));
        CHECK(bbrecomp_parse_hex_span("deadbeef_extra", 8u, &hv) == 1 && hv == UINT64_C(0xdeadbeef));
        CHECK(bbrecomp_parse_hex_span("0x10", 4u, &hv) == 0);
        CHECK(bbrecomp_parse_hex_span(" 10", 3u, &hv) == 0);
        CHECK(bbrecomp_parse_hex_span("+10", 3u, &hv) == 0);
        CHECK(bbrecomp_parse_hex_span("", 0u, &hv) == 0);
        CHECK(bbrecomp_parse_hex_span("10000000000000000", 17u, &hv) == 0);
        CHECK(bbrecomp_parse_hex_span(NULL, 4u, &hv) == 0);
        CHECK(bbrecomp_parse_int_bounded("200", 1, 10000000, 50) == 200);
        CHECK(bbrecomp_parse_int_bounded("  -3\n", 1, 10000000, 50) == 1);
        CHECK(bbrecomp_parse_int_bounded("999999999999999999999999", 1, 10000000, 50) == 10000000);
        CHECK(bbrecomp_parse_int_bounded("20x", 1, 10000000, 50) == 50);
        CHECK(bbrecomp_parse_int_bounded(NULL, 1, 10000000, 50) == 50);
        CHECK(bbrecomp_parse_int_bounded("5", 10, 1, 50) == 50);
        CHECK(bbrecomp_buf_append_advance(0u, 16u, 5) == 5u);
        CHECK(bbrecomp_buf_append_advance(10u, 16u, 10) == 15u);
        CHECK(bbrecomp_buf_append_advance(15u, 16u, 4) == 15u);
        CHECK(bbrecomp_buf_append_advance(5u, 16u, -1) == 5u);
        CHECK(bbrecomp_buf_append_advance(5u, 16u, 0) == 5u);
        CHECK(bbrecomp_buf_append_advance(0u, 0u, 5) == 0u);
    }
    printf("test_wave17_bbrecomp: %d/3 passed\n", tests_passed);
    printf("test_wave17_bbrecomp_wave133: rip_window ok\n");
    printf("test_wave17_bbrecomp_wave143: tsv_and_parent_dir ok\n");
    printf("test_wave17_bbrecomp_wave173: hex_bytes/hex_span/parse_int/buf_append ok\n");
    return 0;
}
