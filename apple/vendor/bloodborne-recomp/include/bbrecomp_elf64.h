/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Teaching guide — What it does: Portable ELF64 header/program-header types and bounds-checked phdr validation.
 * How it fits: Included by recompiler host harnesses such as tests/recomp/host.c to avoid duplicate ELF64 definitions.
 * What to read next: tests/recomp/host.c and apple/vendor/bbcpu/src/recomp/rc.h. */
#ifndef BBRECOMP_ELF64_H
#define BBRECOMP_ELF64_H

#include <errno.h>
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#if !defined(_ELF_H) && !defined(_SYS_ELF64_H_) && !defined(_SYS_ELF_H)
typedef struct {
    unsigned char e_ident[16];
    uint16_t e_type, e_machine;
    uint32_t e_version;
    uint64_t e_entry, e_phoff, e_shoff;
    uint32_t e_flags;
    uint16_t e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx;
} Elf64_Ehdr;

typedef struct {
    uint32_t p_type, p_flags;
    uint64_t p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align;
} Elf64_Phdr;

enum {
    PT_LOAD = 1,
    PT_GNU_EH_FRAME = 0x6474e550,
    PF_X = 1,
};
#endif

static inline int bbrecomp_elf64_valid_phdrs(const Elf64_Ehdr *eh, size_t file_size) {
    if (!eh || file_size < sizeof(Elf64_Ehdr)) return 0;
    if (memcmp(eh->e_ident, "\x7f""ELF", 4) != 0) return 0;
    if (eh->e_phnum > 0) {
        if (eh->e_phentsize < sizeof(Elf64_Phdr)) return 0;
        if (eh->e_phoff > file_size) return 0;
        if ((uint64_t)eh->e_phnum * (uint64_t)eh->e_phentsize > file_size - eh->e_phoff) return 0;
    }
    return 1;
}

static inline int bbrecomp_elf64_valid_load_segment(const Elf64_Phdr *ph, size_t file_size) {
    return ph != NULL &&
           ph->p_type == PT_LOAD &&
           ph->p_offset <= file_size &&
           ph->p_filesz <= file_size - ph->p_offset &&
           ph->p_filesz <= ph->p_memsz &&
           ph->p_vaddr <= UINT64_MAX - ph->p_memsz;
}

static inline int bbrecomp_elf64_vaddr_to_offset(const void *elf_bytes, size_t file_size,
                                                 uint64_t vaddr, size_t span,
                                                 uint64_t *file_off_out) {
    if (!elf_bytes || !file_off_out || file_size < sizeof(Elf64_Ehdr)) return 0;
    const unsigned char *bytes = (const unsigned char *)elf_bytes;
    Elf64_Ehdr eh;
    memcpy(&eh, bytes, sizeof(eh));
    if (!bbrecomp_elf64_valid_phdrs(&eh, file_size)) return 0;
    for (uint16_t i = 0; i < eh.e_phnum; ++i) {
        Elf64_Phdr ph;
        memcpy(&ph, bytes + eh.e_phoff + (uint64_t)i * (uint64_t)eh.e_phentsize, sizeof(ph));
        if (!bbrecomp_elf64_valid_load_segment(&ph, file_size)) continue;
        if (vaddr >= ph.p_vaddr && vaddr - ph.p_vaddr <= ph.p_filesz &&
            span <= ph.p_filesz - (vaddr - ph.p_vaddr)) {
            *file_off_out = ph.p_offset + (vaddr - ph.p_vaddr);
            return 1;
        }
    }
    return 0;
}

static inline int bbrecomp_elf64_valid_eh_frame_segment(const Elf64_Phdr *ph, size_t file_size) {
    return ph != NULL &&
           ph->p_type == PT_GNU_EH_FRAME &&
           ph->p_offset <= file_size &&
           ph->p_filesz <= file_size - ph->p_offset;
}

/* Parse .eh_frame_hdr (version 1, fde_count_enc 0x03, table_enc 0x3b).
 * Returns: 0 on success, -1 if truncated (< 12 bytes or OOB), -2 on unexpected version/encodings
 * (writing hdr[1..3] into bad_enc_out when non-NULL), -3 if fde_count exceeds available bytes. */
static inline int bbrecomp_elf64_parse_eh_frame_hdr(const void *elf_bytes, size_t file_size,
                                                    const Elf64_Phdr *eh_ph,
                                                    uint32_t *fde_count_out,
                                                    unsigned char bad_enc_out[3]) {
    if (!elf_bytes || !eh_ph || !fde_count_out) return -1;
    if (eh_ph->p_offset > file_size || eh_ph->p_filesz > file_size - eh_ph->p_offset) return -1;
    const uint64_t avail = eh_ph->p_filesz ? eh_ph->p_filesz : (uint64_t)(file_size - eh_ph->p_offset);
    if (file_size - eh_ph->p_offset < 12 || avail < 12) return -1;
    const unsigned char *hdr = (const unsigned char *)elf_bytes + eh_ph->p_offset;
    if (hdr[0] != 1 || hdr[2] != 0x03 || hdr[3] != 0x3b) {
        if (bad_enc_out) {
            bad_enc_out[0] = hdr[1];
            bad_enc_out[1] = hdr[2];
            bad_enc_out[2] = hdr[3];
        }
        return -2;
    }
    uint32_t count = 0;
    memcpy(&count, hdr + 8, 4);
    if ((uint64_t)count > (avail - 12) / 8) return -3;
    *fde_count_out = count;
    return 0;
}

/* Read one .eh_frame_hdr search-table entry (signed 32-bit datarel offsets from eh_ph->p_vaddr).
 * Returns 1 on success, 0 if out of bounds or invalid arguments. */
static inline int bbrecomp_elf64_eh_frame_entry(const void *elf_bytes, size_t file_size,
                                                const Elf64_Phdr *eh_ph, uint32_t index,
                                                uint64_t *initial_loc_out,
                                                uint64_t *fde_vaddr_out) {
    if (!elf_bytes || !eh_ph || !initial_loc_out || !fde_vaddr_out) return 0;
    if (eh_ph->p_offset > file_size || eh_ph->p_filesz > file_size - eh_ph->p_offset) return 0;
    const uint64_t avail = eh_ph->p_filesz ? eh_ph->p_filesz : (uint64_t)(file_size - eh_ph->p_offset);
    if (avail < 12 || (uint64_t)index >= (avail - 12) / 8) return 0;
    const unsigned char *hdr = (const unsigned char *)elf_bytes + eh_ph->p_offset;
    int32_t loc = 0, fde_rel = 0;
    memcpy(&loc, hdr + 12 + (uint64_t)8 * index, 4);
    memcpy(&fde_rel, hdr + 16 + (uint64_t)8 * index, 4);
    *initial_loc_out = eh_ph->p_vaddr + (uint64_t)(int64_t)loc;
    *fde_vaddr_out = eh_ph->p_vaddr + (uint64_t)(int64_t)fde_rel;
    return 1;
}

static inline int bbrecomp_gpr64_index_range(int reg, int reg_rax, int reg_r15) {
    return (reg >= reg_rax && reg <= reg_r15) ? (reg - reg_rax) : -1;
}

/* Overflow-safe RIP-relative fuzzing page-window validator (Wave 133, #929).
 * Rejects NULL pages, uint64_t wraparound near UINT64_MAX (~0ull), access spans crossing the end
 * of the mapped window, and half-open overlaps with the code or scratch arenas. */
static inline int bbrecomp_valid_rip_window(uint64_t target, size_t access_bytes,
                                            uint64_t page_size, size_t window_bytes,
                                            uint64_t code_at, size_t code_bytes,
                                            uint64_t scratch_at, size_t scratch_bytes,
                                            uint64_t *page_out) {
    if (page_size == 0 || (page_size & (page_size - UINT64_C(1))) != 0) return 0;
    if ((uint64_t)window_bytes < page_size || access_bytes > window_bytes) return 0;
    const uint64_t page = target & ~(page_size - UINT64_C(1));
    if (page == 0) return 0;
    if (page > UINT64_MAX - (uint64_t)window_bytes) return 0;
    if (target > UINT64_MAX - (uint64_t)access_bytes) return 0;
    if (target - page > (uint64_t)window_bytes - (uint64_t)access_bytes) return 0;
    const uint64_t win_end = page + (uint64_t)window_bytes;
    if (code_bytes > 0) {
        if (code_at > UINT64_MAX - (uint64_t)code_bytes) return 0;
        if (page < code_at + (uint64_t)code_bytes && win_end > code_at) return 0;
    }
    if (scratch_bytes > 0) {
        if (scratch_at > UINT64_MAX - (uint64_t)scratch_bytes) return 0;
        if (page < scratch_at + (uint64_t)scratch_bytes && win_end > scratch_at) return 0;
    }
    if (page_out) *page_out = page;
    return 1;
}

/* True when an imported symbol name is a setjmp family function that must stay in the translator
 * so longjmp never returns into an exited C frame (Wave 143, #929). */
static inline int bbrecomp_is_setjmp_symbol(const char *name) {
    if (!name) return 0;
    return strcmp(name, "setjmp") == 0 ||
           strcmp(name, "_setjmp") == 0 ||
           strcmp(name, "__setjmp") == 0 ||
           strcmp(name, "sigsetjmp") == 0 ||
           strcmp(name, "__sigsetjmp") == 0;
}

/* Writes the trailing-'/' parent directory prefix of `path` (or "" when `path` contains no '/')
 * into `out[0..out_cap)`. Returns 0 on NULL arguments, zero capacity, or truncation so callers
 * never open sibling TSV files from a silently truncated parent path (Wave 143, #929). */
static inline int bbrecomp_parent_dir_prefix(const char *path, char *out, size_t out_cap) {
    if (!path || !out || out_cap == 0) return 0;
    const char *slash = strrchr(path, '/');
    const size_t prefix_len = slash ? (size_t)(slash - path + 1) : 0u;
    if (prefix_len >= out_cap) {
        out[0] = '\0';
        return 0;
    }
    if (prefix_len > 0) memcpy(out, path, prefix_len);
    out[prefix_len] = '\0';
    return 1;
}

static inline int bbrecomp_parse_u64_token(const char *s, int base, uint64_t *val_out,
                                           const char **end_out) {
    if (!s || !val_out || (base != 10 && base != 16)) return 0;
    if (base == 16 && s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s += 2;
    uint64_t acc = 0;
    size_t digits = 0;
    for (;; ++s) {
        unsigned d = 0;
        const unsigned char c = (unsigned char)*s;
        if (c >= '0' && c <= '9') d = (unsigned)(c - '0');
        else if (base == 16 && c >= 'a' && c <= 'f') d = 10u + (unsigned)(c - 'a');
        else if (base == 16 && c >= 'A' && c <= 'F') d = 10u + (unsigned)(c - 'A');
        else break;
        if (acc > (UINT64_MAX - (uint64_t)d) / (uint64_t)base) return 0;
        acc = acc * (uint64_t)base + (uint64_t)d;
        ++digits;
    }
    if (digits == 0) return 0;
    *val_out = acc;
    if (end_out) *end_out = s;
    return 1;
}

/* Strictly parses the leading two unsigned integer columns of a TSV row
 * (`first<TAB/SPACE>second[<TAB>extra...]`), rejecting leading '+'/'-' signs, uint64_t
 * overflow, missing column separators, and trailing non-whitespace garbage attached to
 * column 2 while allowing optional subsequent TAB-delimited columns such as scan.c's
 * 4-column `functions.tsv` rows (Wave 143, #929). */
static inline int bbrecomp_parse_tsv_u64_pair(const char *line, int base_a, int base_b,
                                              uint64_t *a_out, uint64_t *b_out) {
    if (!line || !a_out || !b_out) return 0;
    const char *p = line;
    while (*p == ' ' || *p == '\t') ++p;
    uint64_t a = 0, b = 0;
    const char *after_a = NULL;
    if (!bbrecomp_parse_u64_token(p, base_a, &a, &after_a)) return 0;
    if (*after_a != '\t' && *after_a != ' ') return 0;
    p = after_a;
    while (*p == ' ' || *p == '\t') ++p;
    const char *after_b = NULL;
    if (!bbrecomp_parse_u64_token(p, base_b, &b, &after_b)) return 0;
    p = after_b;
    while (*p == ' ') ++p;
    if (*p == '\t') {
        ++p;
        while (*p != '\0' && *p != '\r' && *p != '\n') ++p;
    }
    while (*p == '\r' || *p == '\n') ++p;
    if (*p != '\0') return 0;
    *a_out = a;
    *b_out = b;
    return 1;
}

/* Truncation-checked `<dir>/<file>` path builder for scan.c TSV outputs (Wave 153, #929).
 * Avoids duplicate slashes when `dir` already ends in '/' and fails closed (0) on NULL,
 * empty components, or truncation so callers never open a truncated output filename. */
static inline int bbrecomp_join_dir_file(const char *dir, const char *file,
                                         char *out, size_t out_cap) {
    if (!out || out_cap == 0) return 0;
    out[0] = '\0';
    if (!dir || !file || dir[0] == '\0' || file[0] == '\0') return 0;
    const size_t dir_len = strlen(dir);
    const size_t file_len = strlen(file);
    const size_t sep_len = (dir[dir_len - 1] == '/') ? 0u : 1u;
    if (dir_len >= out_cap || sep_len >= out_cap - dir_len ||
        file_len >= out_cap - dir_len - sep_len) {
        return 0;
    }
    memcpy(out, dir, dir_len);
    if (sep_len) out[dir_len] = '/';
    memcpy(out + dir_len + sep_len, file, file_len);
    out[dir_len + sep_len + file_len] = '\0';
    return 1;
}

/* Parses one line of `pointers.txt` (unsigned `0x`/`0X` hex or base-10 integer, optional
 * surrounding whitespace and `#` comments). Returns:
 *   1 on valid unsigned uint64_t pointer,
 *   0 on blank or comment-only line,
 *  -1 on NULL arguments, leading sign, uint64_t overflow, or trailing garbage (Wave 153, #929). */
static inline int bbrecomp_parse_pointer_line(const char *line, uint64_t *addr_out) {
    if (!line || !addr_out) return -1;
    const char *p = line;
    while (*p == ' ' || *p == '\t') ++p;
    if (*p == '\0' || *p == '\r' || *p == '\n' || *p == '#') return 0;
    int base = 10;
    if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) base = 16;
    uint64_t val = 0;
    const char *after = NULL;
    if (!bbrecomp_parse_u64_token(p, base, &val, &after)) return -1;
    while (*after == ' ' || *after == '\t') ++after;
    if (*after == '#') {
        while (*after != '\0' && *after != '\r' && *after != '\n') ++after;
    }
    while (*after == '\r' || *after == '\n') ++after;
    if (*after != '\0') return -1;
    *addr_out = val;
    return 1;
}

/* Overflow-checked array reallocation core shared by scan.c and bbrecomp.c (Wave 163, #929). */
static inline void *bbrecomp_realloc_checked(void *ptr, size_t count, size_t elem_size) {
    if (elem_size != 0 && count > SIZE_MAX / elem_size) {
        fprintf(stderr, "bbrecomp: allocation size overflow\n");
        free(ptr);
        exit(1);
    }
    const size_t total = count * elem_size;
    void *next = realloc(ptr, total ? total : 1u);
    if (!next) {
        fprintf(stderr, "bbrecomp: out of memory\n");
        free(ptr);
        exit(1);
    }
    return next;
}

#ifndef BBRECOMP_CUSTOM_XREALLOC
static inline void *bbrecomp_xrealloc_array(void *ptr, size_t count, size_t elem_size) {
    if (elem_size != 0 && count > SIZE_MAX / elem_size) {
        fprintf(stderr, "bbrecomp: allocation size overflow\n");
        free(ptr);
        exit(1);
    }
    return bbrecomp_realloc_checked(ptr, count, elem_size);
}
#endif

/* Consumes the remainder of an overlong line read by fgets when no '\n' is present (Wave 163, #929). */
static inline void bbrecomp_flush_line_tail(const char *buf, FILE *f) {
    if (!buf || !f || strchr(buf, '\n') != NULL) return;
    int ch;
    while ((ch = fgetc(f)) != EOF && ch != '\n') {}
}

/* Strict ASCII hex nibble, hex byte-line, bounded hex-span, bounded decimal int,
 * and overflow-safe snprintf buffer-append helpers (Wave 173, #929). */
static inline int bbrecomp_hex_nibble(unsigned char c) {
    if (c >= '0' && c <= '9') return (int)(c - '0');
    if (c >= 'a' && c <= 'f') return 10 + (int)(c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (int)(c - 'A');
    return -1;
}

static inline size_t bbrecomp_parse_hex_bytes_line(const char *line, uint8_t *out, size_t max_bytes) {
    if (!line || !out || max_bytes == 0) return 0u;
    size_t len = 0u;
    for (const char *p = line; p[0] && p[1] && len < max_bytes; p += 2) {
        const int hi = bbrecomp_hex_nibble((unsigned char)p[0]);
        const int lo = bbrecomp_hex_nibble((unsigned char)p[1]);
        if (hi < 0 || lo < 0) break;
        out[len++] = (uint8_t)((hi << 4) | lo);
    }
    return len;
}

static inline int bbrecomp_parse_hex_span(const char *s, size_t len, uint64_t *val_out) {
    if (!s || !val_out || len == 0) return 0;
    uint64_t acc = 0;
    for (size_t i = 0; i < len; ++i) {
        const int d = bbrecomp_hex_nibble((unsigned char)s[i]);
        if (d < 0) return 0;
        if (acc > (UINT64_MAX - (uint64_t)d) / 16u) return 0;
        acc = (acc << 4) | (uint64_t)d;
    }
    *val_out = acc;
    return 1;
}

static inline int bbrecomp_parse_int_bounded(const char *s, int lo, int hi, int fallback) {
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

static inline size_t bbrecomp_buf_append_advance(size_t pos, size_t cap, int snprintf_ret) {
    if (cap == 0) return 0u;
    if (pos >= cap - 1u) return cap - 1u;
    if (snprintf_ret <= 0) return pos;
    if ((size_t)snprintf_ret >= cap - pos) return cap - 1u;
    return pos + (size_t)snprintf_ret;
}

#ifdef __cplusplus
}
#endif
#endif /* BBRECOMP_ELF64_H */
