/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Wave 17 unit tests for apple/vendor/bloodborne-recomp/tools/recomp/scan.c (Issue #694). */
#define main scan_main
#include "../tools/recomp/scan.c"
#undef main

#include <sys/stat.h>
#include <unistd.h>

static int tests_passed;

#define CHECK(cond) do { \
    if (!(cond)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
        exit(1); \
    } \
} while (0)

static void reset_scan_globals(void) {
    free(data);
    data = NULL;
    data_size = 0;
    nloads = 0;
    code_lo = 0;
    code_hi = 0;
}

static void write_file(const char *path, const void *buf, size_t len) {
    FILE *f = fopen(path, "wb");
    CHECK(f != NULL);
    if (len) CHECK(fwrite(buf, 1, len, f) == len);
    fclose(f);
}

static void test_at_overflow(void) {
    reset_scan_globals();
    data = calloc(64, 1);
    CHECK(data != NULL);
    data_size = 64;
    loads[0] = (Elf64_Phdr){
        .p_type = PT_LOAD, .p_flags = PF_X,
        .p_offset = 0, .p_vaddr = 0x1000, .p_filesz = 64, .p_memsz = 64
    };
    nloads = 1;

    CHECK(at(0x1000, 64) == data);
    CHECK(at(0x1000, 65) == NULL);
    CHECK(at(UINT64_MAX - 4, 16) == NULL);
    CHECK(at(0x1000, UINT64_MAX) == NULL);
    reset_scan_globals();
    ++tests_passed;
}

static void test_follow_seen_and_file_rem(void) {
    reset_scan_globals();
    ZydisDecoder dec;
    ZydisDecoderInit(&dec, ZYDIS_MACHINE_MODE_LONG_64, ZYDIS_STACK_WIDTH_64);
    List refs = {0};

    /* 1. Empty/inverted range guard */
    code_lo = 0x400000;
    code_hi = 0x400000;
    CHECK(follow(&dec, 0x400000, 0x400010, &refs) == 0);
    code_hi = 0x3ffff0;
    CHECK(follow(&dec, 0x400000, 0x400010, &refs) == 0);

    /* 2. High code_lo (0x400000), small span (0x100), valid function ending in ret */
    data = calloc(32, 1);
    CHECK(data != NULL);
    data_size = 32;
    data[0] = 0x90; /* nop */
    data[1] = 0xc3; /* ret */
    loads[0] = (Elf64_Phdr){
        .p_type = PT_LOAD, .p_flags = PF_X,
        .p_offset = 0, .p_vaddr = 0x400000, .p_filesz = 32, .p_memsz = 32
    };
    nloads = 1;
    code_lo = 0x400000;
    code_hi = 0x400100;
    CHECK(follow(&dec, 0x400000, 0x400020, &refs) == 2);

    /* 3. Carbon fix: incomplete instruction at very end of file buffer (2 bytes left, limit 15 bytes away)
     * Must clamp avail to file_rem and not read past data + data_size under ASan. */
    data[30] = 0x48; /* REX.W */
    data[31] = 0x89; /* MOV r/m64, r64 (missing ModRM) */
    CHECK(follow(&dec, 0x40001e, 0x400040, &refs) == 0);

    free(refs.v);
    reset_scan_globals();
    ++tests_passed;
}

static void test_elf_and_eh_frame_bounds(void) {
    char dir[] = "/tmp/wave17-scan-XXXXXX";
    CHECK(mkdtemp(dir) != NULL);
    char elf_path[256];
    snprintf(elf_path, sizeof(elf_path), "%s/test.elf", dir);
    char *argv[4] = {"scan", elf_path, dir, NULL};

    /* 1. Truncated file (< sizeof(Elf64_Ehdr)) */
    reset_scan_globals();
    write_file(elf_path, "ELF", 3);
    CHECK(scan_main(3, argv) == 1);

    /* 2. Invalid e_phentsize (< sizeof(Elf64_Phdr)) */
    reset_scan_globals();
    Elf64_Ehdr eh;
    memset(&eh, 0, sizeof(eh));
    eh.e_phoff = sizeof(eh);
    eh.e_phnum = 1;
    eh.e_phentsize = 8;
    write_file(elf_path, &eh, sizeof(eh));
    CHECK(scan_main(3, argv) == 1);

    /* 3. Program header table out of bounds */
    reset_scan_globals();
    memset(&eh, 0, sizeof(eh));
    eh.e_phoff = 1000;
    eh.e_phnum = 2;
    eh.e_phentsize = sizeof(Elf64_Phdr);
    write_file(elf_path, &eh, sizeof(eh));
    CHECK(scan_main(3, argv) == 1);

    /* 4. Truncated .eh_frame_hdr (< 12 bytes) */
    reset_scan_globals();
    uint8_t buf[256];
    memset(buf, 0, sizeof(buf));
    memset(&eh, 0, sizeof(eh));
    memcpy(eh.e_ident, "\x7f""ELF", 4);
    eh.e_phoff = 64;
    eh.e_phnum = 1;
    eh.e_phentsize = sizeof(Elf64_Phdr);
    Elf64_Phdr ph;
    memset(&ph, 0, sizeof(ph));
    ph.p_type = PT_GNU_EH_FRAME;
    ph.p_offset = 250; /* only 6 bytes left */
    ph.p_vaddr = 0x1000;
    memcpy(buf, &eh, sizeof(eh));
    memcpy(buf + 64, &ph, sizeof(ph));
    write_file(elf_path, buf, sizeof(buf));
    CHECK(scan_main(3, argv) == 1);

    /* 5. .eh_frame_hdr count out of bounds */
    reset_scan_globals();
    memset(buf, 0, sizeof(buf));
    ph.p_offset = 160;
    memcpy(buf, &eh, sizeof(eh));
    memcpy(buf + 64, &ph, sizeof(ph));
    buf[160] = 1; buf[161] = 0x1b; buf[162] = 0x03; buf[163] = 0x3b;
    uint32_t huge_count = 100000u;
    memcpy(buf + 168, &huge_count, 4);
    write_file(elf_path, buf, sizeof(buf));
    CHECK(scan_main(3, argv) == 1);

    /* 6. Carbon fix: unaligned e_phoff (65) + valid empty .eh_frame_hdr (count == 0) */
    reset_scan_globals();
    uint8_t unaligned[512];
    memset(unaligned, 0, sizeof(unaligned));
    memset(&eh, 0, sizeof(eh));
    memcpy(eh.e_ident, "\x7f""ELF", 4);
    eh.e_phoff = 65; /* intentionally unaligned */
    eh.e_phnum = 2;
    eh.e_phentsize = sizeof(Elf64_Phdr);
    Elf64_Phdr ph_load;
    memset(&ph_load, 0, sizeof(ph_load));
    ph_load.p_type = PT_LOAD;
    ph_load.p_flags = PF_X;
    ph_load.p_offset = 256;
    ph_load.p_vaddr = 0x1000;
    ph_load.p_filesz = 64;
    ph_load.p_memsz = 64;
    Elf64_Phdr ph_eh;
    memset(&ph_eh, 0, sizeof(ph_eh));
    ph_eh.p_type = PT_GNU_EH_FRAME;
    ph_eh.p_offset = 320;
    ph_eh.p_vaddr = 0x2000;
    ph_eh.p_filesz = 12;
    memcpy(unaligned, &eh, sizeof(eh));
    memcpy(unaligned + 65, &ph_load, sizeof(ph_load));
    memcpy(unaligned + 65 + sizeof(Elf64_Phdr), &ph_eh, sizeof(ph_eh));
    unaligned[320] = 1; unaligned[321] = 0x1b; unaligned[322] = 0x03; unaligned[323] = 0x3b;
    uint32_t zero_count = 0;
    memcpy(unaligned + 328, &zero_count, 4);
    write_file(elf_path, unaligned, sizeof(unaligned));
    CHECK(scan_main(3, argv) == 0);
    CHECK(data == NULL);

    /* 6b. Wave 153 (#929): overlong OUTDIR path (>= 1024 bytes) fails closed without leaking data */
    char long_dir[1040];
    memset(long_dir, 'a', sizeof(long_dir) - 1);
    long_dir[sizeof(long_dir) - 1] = '\0';
    char *argv_long[4] = {"scan", elf_path, long_dir, NULL};
    CHECK(scan_main(3, argv_long) == 1);
    CHECK(data == NULL);

    /* 6c. Wave 153 (#929): overlong comment line in POINTERS is flushed without tail injection */
    char ptr_path[256];
    snprintf(ptr_path, sizeof(ptr_path), "%s/pointers.txt", dir);
    char overlong_ptr[340];
    memset(overlong_ptr, 'x', 280);
    overlong_ptr[0] = '#';
    snprintf(overlong_ptr + 280, sizeof(overlong_ptr) - 280, " 0x1000\n0x1000 # valid\n-1\n0x1000junk\n");
    write_file(ptr_path, overlong_ptr, strlen(overlong_ptr));
    char *argv_ptr[4] = {"scan", elf_path, dir, ptr_path};
    CHECK(scan_main(4, argv_ptr) == 0);
    CHECK(data == NULL);

    /* 7. Bad ELF magic rejected by bbrecomp_elf64_valid_phdrs without leaking data (#929) */
    unaligned[0] = 'B'; unaligned[1] = 'A'; unaligned[2] = 'D'; unaligned[3] = '!';
    write_file(elf_path, unaligned, sizeof(unaligned));
    CHECK(scan_main(3, argv) == 1);
    CHECK(data == NULL);

    /* 8. Out-of-bounds PT_GNU_EH_FRAME p_filesz rejected cleanly without leaking data (#929) */
    memcpy(unaligned, "\x7f""ELF", 4);
    ph_eh.p_filesz = 4096;
    memcpy(unaligned + 65 + sizeof(Elf64_Phdr), &ph_eh, sizeof(ph_eh));
    write_file(elf_path, unaligned, sizeof(unaligned));
    CHECK(scan_main(3, argv) == 1);
    CHECK(data == NULL);

    reset_scan_globals();
    ++tests_passed;
}

static void test_eh_frame_helpers(void) {
    Elf64_Phdr ph;
    memset(&ph, 0, sizeof(ph));
    ph.p_type = PT_GNU_EH_FRAME;
    ph.p_offset = 16;
    ph.p_vaddr = 0x2000;
    ph.p_filesz = 28; /* 12-byte header + 2 entries */

    /* Segment validation */
    CHECK(!bbrecomp_elf64_valid_eh_frame_segment(NULL, 64));
    ph.p_type = PT_LOAD;
    CHECK(!bbrecomp_elf64_valid_eh_frame_segment(&ph, 64));
    ph.p_type = PT_GNU_EH_FRAME;
    ph.p_offset = 65;
    CHECK(!bbrecomp_elf64_valid_eh_frame_segment(&ph, 64));
    ph.p_offset = 16;
    ph.p_filesz = 49; /* 16 + 49 > 64 */
    CHECK(!bbrecomp_elf64_valid_eh_frame_segment(&ph, 64));
    ph.p_filesz = 28;
    CHECK(bbrecomp_elf64_valid_eh_frame_segment(&ph, 64));

    /* Build .eh_frame_hdr with 2 entries: one positive, one negative datarel offset */
    uint8_t buf[64];
    memset(buf, 0, sizeof(buf));
    uint32_t count = 0;
    unsigned char bad_enc[3] = {0, 0, 0};

    /* Truncated (< 12 bytes) */
    Elf64_Phdr ph_trunc = ph;
    ph_trunc.p_filesz = 11;
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph_trunc, &count, bad_enc) == -1);
    ph_trunc.p_offset = 56;
    ph_trunc.p_filesz = 0; /* only 8 bytes remain */
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph_trunc, &count, bad_enc) == -1);

    /* Bad version / encoding */
    buf[16] = 2; buf[17] = 0x1b; buf[18] = 0x03; buf[19] = 0x3b;
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph, &count, bad_enc) == -2);
    CHECK(bad_enc[0] == 0x1b && bad_enc[1] == 0x03 && bad_enc[2] == 0x3b);
    buf[16] = 1; buf[18] = 0x04;
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph, &count, bad_enc) == -2);
    buf[18] = 0x03; buf[19] = 0x3c;
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph, &count, bad_enc) == -2);
    buf[19] = 0x3b;

    /* Count out of bounds (available = 28 -> max 2 entries) */
    uint32_t bad_count = 3;
    memcpy(buf + 24, &bad_count, 4);
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph, &count, bad_enc) == -3);
    bad_count = UINT32_MAX;
    memcpy(buf + 24, &bad_count, 4);
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph, &count, bad_enc) == -3);

    /* Valid 2-entry table */
    uint32_t two = 2;
    int32_t loc0 = 0x100, fde0 = 0x200;
    int32_t loc1 = -0x80, fde1 = -0x40;
    memcpy(buf + 24, &two, 4);
    memcpy(buf + 28, &loc0, 4);
    memcpy(buf + 32, &fde0, 4);
    memcpy(buf + 36, &loc1, 4);
    memcpy(buf + 40, &fde1, 4);
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph, &count, bad_enc) == 0);
    CHECK(count == 2);

    /* Entry lookups: positive, negative, and OOB / UINT32_MAX */
    uint64_t initial_loc = 0, fde_vaddr = 0;
    CHECK(bbrecomp_elf64_eh_frame_entry(buf, sizeof(buf), &ph, 0, &initial_loc, &fde_vaddr) == 1);
    CHECK(initial_loc == 0x2100 && fde_vaddr == 0x2200);
    CHECK(bbrecomp_elf64_eh_frame_entry(buf, sizeof(buf), &ph, 1, &initial_loc, &fde_vaddr) == 1);
    CHECK(initial_loc == 0x1f80 && fde_vaddr == 0x1fc0);
    CHECK(bbrecomp_elf64_eh_frame_entry(buf, sizeof(buf), &ph, 2, &initial_loc, &fde_vaddr) == 0);
    CHECK(bbrecomp_elf64_eh_frame_entry(buf, sizeof(buf), &ph, UINT32_MAX, &initial_loc, &fde_vaddr) == 0);

    /* p_filesz == 0 fallback uses remaining bytes in file_size (64 - 16 = 48 -> 4 entries max) */
    Elf64_Phdr ph_zero = ph;
    ph_zero.p_filesz = 0;
    uint32_t four = 4;
    memcpy(buf + 24, &four, 4);
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph_zero, &count, bad_enc) == 0);
    CHECK(count == 4);
    uint32_t five = 5;
    memcpy(buf + 24, &five, 4);
    CHECK(bbrecomp_elf64_parse_eh_frame_hdr(buf, sizeof(buf), &ph_zero, &count, bad_enc) == -3);

    /* Wave 153 (#929): bbrecomp_join_dir_file, bbrecomp_parse_pointer_line, and disjoint-PT_LOAD c_string */
    char joined[32];
    CHECK(bbrecomp_join_dir_file("/tmp/out", "functions.tsv", joined, sizeof(joined)) == 1);
    CHECK(strcmp(joined, "/tmp/out/functions.tsv") == 0);
    CHECK(bbrecomp_join_dir_file("/tmp/out/", "calls.tsv", joined, sizeof(joined)) == 1);
    CHECK(strcmp(joined, "/tmp/out/calls.tsv") == 0);
    CHECK(bbrecomp_join_dir_file("/tmp/out", "functions.tsv", joined, 22) == 0 && joined[0] == '\0');
    CHECK(bbrecomp_join_dir_file(NULL, "a", joined, sizeof(joined)) == 0);
    CHECK(bbrecomp_join_dir_file("", "a", joined, sizeof(joined)) == 0);
    CHECK(bbrecomp_join_dir_file("/tmp", "", joined, sizeof(joined)) == 0);

    uint64_t ptr_val = 0;
    CHECK(bbrecomp_parse_pointer_line("  0x4012a0 \r\n", &ptr_val) == 1 && ptr_val == 0x4012a0ull);
    CHECK(bbrecomp_parse_pointer_line("\t4096 # vtable slot\n", &ptr_val) == 1 && ptr_val == 4096ull);
    CHECK(bbrecomp_parse_pointer_line("   # comment only\n", &ptr_val) == 0);
    CHECK(bbrecomp_parse_pointer_line(" \t\r\n", &ptr_val) == 0);
    CHECK(bbrecomp_parse_pointer_line("-1\n", &ptr_val) == -1);
    CHECK(bbrecomp_parse_pointer_line("+0x10\n", &ptr_val) == -1);
    CHECK(bbrecomp_parse_pointer_line("0x\n", &ptr_val) == -1);
    CHECK(bbrecomp_parse_pointer_line("0x10000000000000000\n", &ptr_val) == -1);
    CHECK(bbrecomp_parse_pointer_line("0x1000garbage\n", &ptr_val) == -1);

    /* Disjoint PT_LOAD segments sharing contiguous virtual addresses must NOT stitch a cross-segment C string */
    reset_scan_globals();
    data = calloc(32, 1);
    CHECK(data != NULL);
    data_size = 32;
    memcpy(data + 0, "ab\xff\xff", 4);
    memcpy(data + 16, "cde", 4); /* includes NUL at data[19] */
    loads[0] = (Elf64_Phdr){.p_type = PT_LOAD, .p_offset = 0, .p_vaddr = 0x5000, .p_filesz = 2, .p_memsz = 2};
    loads[1] = (Elf64_Phdr){.p_type = PT_LOAD, .p_offset = 16, .p_vaddr = 0x5002, .p_filesz = 4, .p_memsz = 4};
    nloads = 2;
    CHECK(c_string(0x5000) == 0);
    /* Single-segment valid string succeeds */
    memcpy(data + 16, "hello", 6);
    loads[1].p_filesz = 6;
    loads[1].p_memsz = 6;
    CHECK(c_string(0x5002) == 5 && at(0x5002, 5) == data + 16);
    reset_scan_globals();

    ++tests_passed;
}

int main(void) {
    test_at_overflow();
    test_follow_seen_and_file_rem();
    test_elf_and_eh_frame_bounds();
    test_eh_frame_helpers();
    printf("test_wave17_scan: %d/4 passed\n", tests_passed);
    printf("test_wave17_scan_wave153: join_dir_file/parse_pointer_line/c_string_segment ok\n");
    return 0;
}
