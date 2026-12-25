/* SPDX-License-Identifier: GPL-2.0-or-later */
/* tools/recomp/scan.c ELF OUTDIR [POINTERS]: the game's function table for the recompiler (docs/RECOMPILATION.md).
 * Functions come from the unwind tables (PT_GNU_EH_FRAME: every function the compiler emitted
 * unwind information for, with its exact start and size), then from what reaches code outside
 * them: direct calls, jumps, lea of a code address, and POINTERS (tools/recomp/pointers.py: the
 * code addresses relocations put into data, vtables). Leaf functions often have no unwind entry;
 * those are decoded by following their control flow, up to the next known function. Each one is
 * decoded with Zydis:
 *   OUTDIR/functions.tsv  address, size, instructions, undecodable bytes
 *   OUTDIR/calls.tsv      caller, callee (direct calls, and jumps to another function's start)
 *   OUTDIR/slots.tsv      caller, slot (calls and jumps through a RIP-relative pointer: imports)
 *   OUTDIR/strings.tsv    function, string address, string (RIP-relative references to C strings)
 * Addresses are image offsets (the image is loaded at a base the runtime picks). */
/* Teaching header (vendored bloodborne-native/bloodborne-recomp @ c60ccf8, GPL-2.0): scans normalized
 * x86-64 ELF images to discover function entry points and jump pointers for uu-bbrecomp.
 * Read next: apple/vendor/bloodborne-recomp/VENDOR.txt and crates/recomp/src/pipeline.rs. */
#include <Zydis/Zydis.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../../include/bbrecomp_elf64.h"

static unsigned char *data;
static long data_size;

static void free_scan_data(void) {
    free(data);
    data = NULL;
    data_size = 0;
}
static Elf64_Phdr loads[8];
static int nloads;

/* The file bytes at image address `va` with at least `len` bytes after them, or NULL. */
static const unsigned char *at(uint64_t va, uint64_t len) {
    for (int i = 0; i < nloads; ++i) {
        const Elf64_Phdr *p = &loads[i];
        if (va >= p->p_vaddr && va - p->p_vaddr <= p->p_filesz &&
            len <= p->p_filesz - (va - p->p_vaddr))
            return data + p->p_offset + (va - p->p_vaddr);
    }
    return NULL;
}

typedef struct { uint64_t start, size; } Function;
static int by_start(const void *a, const void *b) {
    const Function *x = a, *y = b;
    return x->start < y->start ? -1 : x->start > y->start;
}

/* A C string at `va` wholly within one PT_LOAD segment: at least 4 printable bytes (UTF-8 allowed)
 * and a NUL; its length, or 0 (hardened against disjoint PT_LOAD boundary crossings, Wave 153, #929). */
static size_t c_string(uint64_t va) {
    if (!at(va, 1)) return 0;
    size_t n = 0;
    for (;;) {
        if (va > UINT64_MAX - (uint64_t)n) return 0;
        const unsigned char *p = at(va + (uint64_t)n, 1);
        if (!p) return 0;
        if (*p == '\0') break;
        if (*p < 0x20 && *p != '\t' && *p != '\n' && *p != '\r') return 0;
        if (++n > 4096) return 0;
    }
    return (n >= 4 && at(va, (uint64_t)n + 1)) ? n : 0;
}

static void write_string(FILE *f, const unsigned char *s, size_t n) {
    for (size_t i = 0; i < n; ++i) {
        if (s[i] == '\t') fputs("\\t", f);
        else if (s[i] == '\n') fputs("\\n", f);
        else if (s[i] == '\r') fputs("\\r", f);
        else if (s[i] == '\\') fputs("\\\\", f);
        else fputc(s[i], f);
    }
}

/* ---- functions the unwind tables do not list ---- */

static uint64_t code_lo, code_hi; /* the executable segment */

/* The function containing `va` (start <= va < start + size), or NULL. */
static const Function *containing(const Function *f, uint32_t n, uint64_t va) {
    uint32_t lo = 0, hi = n;
    while (lo < hi) {
        const uint32_t mid = (lo + hi) / 2;
        if (f[mid].start <= va) lo = mid + 1; else hi = mid;
    }
    if (!lo) return NULL;
    const Function *c = &f[lo - 1];
    return va < c->start + (c->size ? c->size : 1) ? c : NULL;
}

/* The first function starting after `va`, or code_hi. */
static uint64_t next_start(const Function *f, uint32_t n, uint64_t va) {
    uint32_t lo = 0, hi = n;
    while (lo < hi) {
        const uint32_t mid = (lo + hi) / 2;
        if (f[mid].start <= va) lo = mid + 1; else hi = mid;
    }
    return lo < n ? f[lo].start : code_hi;
}

typedef struct { uint64_t *v; size_t n, cap; } List;
static void push(List *l, uint64_t x) {
    if (l->n == l->cap) {
        size_t new_cap = l->cap ? l->cap : 1024;
        if (l->cap) {
            if (l->cap > SIZE_MAX / 2) { fprintf(stderr, "out of memory\n"); exit(1); }
            new_cap = l->cap * 2;
        }
        if (new_cap > SIZE_MAX / sizeof(*l->v)) { fprintf(stderr, "out of memory\n"); exit(1); }
        uint64_t *next = realloc(l->v, new_cap * sizeof(*l->v));
        if (!next) { fprintf(stderr, "out of memory\n"); exit(1); }
        l->v = next;
        l->cap = new_cap;
    }
    l->v[l->n++] = x;
}
static int by_u64(const void *a, const void *b) {
    const uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

/* Code addresses an instruction refers to: call/jmp targets, lea of code. */
static void references(const ZydisDecodedInstruction *ins, const ZydisDecodedOperand *ops, uint64_t next, List *out) {
    for (int o = 0; o < ins->operand_count_visible; ++o) {
        const ZydisDecodedOperand *op = &ops[o];
        uint64_t t;
        if ((ins->mnemonic == ZYDIS_MNEMONIC_CALL || ins->mnemonic == ZYDIS_MNEMONIC_JMP) &&
            op->type == ZYDIS_OPERAND_TYPE_IMMEDIATE && op->imm.is_relative)
            t = next + op->imm.value.s;
        else if (ins->mnemonic == ZYDIS_MNEMONIC_LEA && op->type == ZYDIS_OPERAND_TYPE_MEMORY &&
                 op->mem.base == ZYDIS_REGISTER_RIP && op->mem.index == ZYDIS_REGISTER_NONE)
            t = next + op->mem.disp.value;
        else
            continue;
        if (t >= code_lo && t < code_hi) push(out, t);
    }
}

/* The extent of a function without unwind information: its instructions reached from `start`
 * (branches followed, not past `limit`); 0 if its first instruction does not decode. */
static uint64_t follow(ZydisDecoder *dec, uint64_t start, uint64_t limit, List *refs) {
    if (code_hi <= code_lo || start < code_lo || start >= code_hi) return 0;
    if (limit > code_hi) limit = code_hi;
    if (limit <= start) return 0;
    const uint64_t span = code_hi - code_lo;
    static uint8_t *seen;
    static uint64_t seen_size;
    if (seen_size < span) {
        uint8_t *next_seen = calloc(span, 1);
        if (!next_seen) {
            fprintf(stderr, "out of memory allocating seen (%llu bytes)\n", (unsigned long long)span);
            exit(1);
        }
        free(seen);
        seen = next_seen;
        seen_size = span;
    }
    List work = {0};
    push(&work, start);
    uint64_t end = start;
    List touched = {0};
    while (work.n) {
        uint64_t pc = work.v[--work.n];
        for (;;) {
            if (pc < start || pc >= limit || seen[pc - code_lo]) break;
            const unsigned char *code = at(pc, 1);
            if (!code) break;
            ZydisDecodedInstruction ins;
            ZydisDecodedOperand ops[ZYDIS_MAX_OPERAND_COUNT];
            uint64_t avail = limit - pc < 15 ? limit - pc : 15;
            const uint64_t file_rem = (uint64_t)data_size - (uint64_t)(code - data);
            if (avail > file_rem) avail = file_rem;
            if (!ZYAN_SUCCESS(ZydisDecoderDecodeFull(dec, code, avail, &ins, ops))) {
                if (pc == start) {
                    for (size_t i = 0; i < touched.n; ++i) seen[touched.v[i] - code_lo] = 0;
                    free(work.v); free(touched.v);
                    return 0;
                }
                break;
            }
            seen[pc - code_lo] = 1; push(&touched, pc);
            const uint64_t next = pc + ins.length;
            if (next > end) end = next;
            references(&ins, ops, next, refs);
            const int m = ins.mnemonic;
            if (m == ZYDIS_MNEMONIC_RET || m == ZYDIS_MNEMONIC_UD2 || m == ZYDIS_MNEMONIC_HLT || m == ZYDIS_MNEMONIC_INT3) break;
            if (ins.meta.category == ZYDIS_CATEGORY_COND_BR || m == ZYDIS_MNEMONIC_JMP) {
                if (ops[0].type == ZYDIS_OPERAND_TYPE_IMMEDIATE && ops[0].imm.is_relative) {
                    const uint64_t t = next + ops[0].imm.value.s;
                    if (t >= start && t < limit) push(&work, t);
                }
                if (m == ZYDIS_MNEMONIC_JMP) break;
            }
            pc = next;
        }
    }
    for (size_t i = 0; i < touched.n; ++i) seen[touched.v[i] - code_lo] = 0;
    free(work.v); free(touched.v);
    return end - start;
}

/* The executable segment also holds the read-only data, which pointers reach as well. Code ends with
 * the import stubs, 16 bytes each after a 16-byte header, just past the last unwound function. */
static uint64_t end_of_code(const Function *f, uint32_t n) {
    uint64_t end = 0;
    for (uint32_t i = 0; i < n; ++i) {
        const uint64_t fn_end = f[i].start <= UINT64_MAX - f[i].size ? f[i].start + f[i].size : UINT64_MAX;
        if (fn_end > end) end = fn_end;
    }
    for (uint64_t pc = end; pc < code_hi && code_hi - pc >= 16 && pc - end < 0x10000; ++pc) {
        const unsigned char *b = at(pc, 16);
        if (!b) break;
        if (b[0] == 0xff && b[1] == 0x35 && b[6] == 0xff && b[7] == 0x25) {
            pc += 16;
            for (b = at(pc, 2); pc <= code_hi && code_hi - pc >= 16 && b && b[0] == 0xff && b[1] == 0x25; b = at(pc, 2))
                pc += 16;
            return pc;
        }
    }
    return end;
}

/* Adds the functions reached from the known ones and from the pointers, until none is new. */
static uint32_t discover(Function **functions, uint32_t n, const char *pointers) {
    for (int i = 0; i < nloads; ++i)
        if (loads[i].p_flags & PF_X) { code_lo = loads[i].p_vaddr; code_hi = loads[i].p_vaddr + loads[i].p_filesz; }
    code_hi = end_of_code(*functions, n);
    ZydisDecoder dec;
    ZydisDecoderInit(&dec, ZYDIS_MACHINE_MODE_LONG_64, ZYDIS_STACK_WIDTH_64);
    List candidates = {0};
    if (pointers) {
        FILE *f = fopen(pointers, "r");
        if (!f) { perror(pointers); exit(1); }
        char line[256];
        while (fgets(line, sizeof(line), f)) {
            if (!strchr(line, '\n') && !feof(f)) {
                int ch;
                while ((ch = fgetc(f)) != EOF && ch != '\n') {}
                continue;
            }
            uint64_t t = 0;
            if (bbrecomp_parse_pointer_line(line, &t) > 0 && t >= code_lo && t < code_hi)
                push(&candidates, t);
        }
        fclose(f);
    }
    /* References from the unwound functions (linear: their extent is exact). */
    for (uint32_t i = 0; i < n; ++i) {
        const Function fn = (*functions)[i];
        const unsigned char *code = at(fn.start, fn.size);
        if (!code) continue;
        for (uint64_t off = 0; off < fn.size;) {
            ZydisDecodedInstruction ins;
            ZydisDecodedOperand ops[ZYDIS_MAX_OPERAND_COUNT];
            if (!ZYAN_SUCCESS(ZydisDecoderDecodeFull(&dec, code + off, fn.size - off, &ins, ops))) { ++off; continue; }
            references(&ins, ops, fn.start + off + ins.length, &candidates);
            off += ins.length;
        }
    }
    for (int round = 1; candidates.n; ++round) {
        qsort(candidates.v, candidates.n, sizeof(uint64_t), by_u64);
        List fresh = {0};
        for (size_t i = 0; i < candidates.n; ++i) {
            const uint64_t t = candidates.v[i];
            if ((i && t == candidates.v[i - 1]) || containing(*functions, n, t)) continue;
            push(&fresh, t);
        }
        candidates.n = 0;
        if (!fresh.n) break;
        /* Each new start is bounded by the next known or new start. */
        if (fresh.n > SIZE_MAX - n || ((size_t)n + fresh.n) > SIZE_MAX / sizeof(Function)) {
            fprintf(stderr, "out of memory\n");
            exit(1);
        }
        Function *grown = realloc(*functions, ((size_t)n + fresh.n) * sizeof(Function));
        if (!grown) {
            fprintf(stderr, "out of memory\n");
            exit(1);
        }
        *functions = grown;
        uint32_t added = 0;
        for (size_t i = 0; i < fresh.n; ++i) {
            const uint64_t t = fresh.v[i];
            uint64_t limit = next_start(*functions, n, t);
            if (i + 1 < fresh.n && fresh.v[i + 1] < limit) limit = fresh.v[i + 1];
            const uint64_t size = follow(&dec, t, limit, &candidates);
            if (size) (*functions)[n + added++] = (Function){t, size};
        }
        n += added;
        if (n > 1) qsort(*functions, n, sizeof(Function), by_start);
        fprintf(stderr, "round %d: %u new functions\n", round, added);
        free(fresh.v);
    }
    free(candidates.v);
    return n;
}

int main(int argc, char **argv) {
    if (argc != 3 && argc != 4) {
        fprintf(stderr, "usage: %s ELF OUTDIR [POINTERS]\n", argv[0]);
        return 2;
    }
    FILE *in = fopen(argv[1], "rb");
    if (!in) { perror(argv[1]); return 1; }
    if (fseek(in, 0, SEEK_END) != 0) { perror(argv[1]); fclose(in); return 1; }
    data_size = ftell(in);
    if (data_size < (long)sizeof(Elf64_Ehdr) || fseek(in, 0, SEEK_SET) != 0) {
        fprintf(stderr, "invalid ELF size\n");
        fclose(in);
        return 1;
    }
    const uint64_t file_size = (uint64_t)data_size;
    data = malloc((size_t)file_size);
    if (!data) { fprintf(stderr, "out of memory\n"); fclose(in); return 1; }
    if (fread(data, 1, (size_t)file_size, in) != (size_t)file_size) { fclose(in); free_scan_data(); return 1; }
    fclose(in);
    Elf64_Ehdr eh;
    memcpy(&eh, data, sizeof(eh));
    if (!bbrecomp_elf64_valid_phdrs(&eh, (size_t)file_size)) {
        fprintf(stderr, "invalid ELF64 header or program headers out of bounds\n");
        free_scan_data();
        return 1;
    }
    Elf64_Phdr eh_frame = {0};
    int has_eh_frame = 0;
    for (uint16_t p = 0; p < eh.e_phnum; ++p) {
        Elf64_Phdr ph;
        memcpy(&ph, data + eh.e_phoff + (uint64_t)p * (uint64_t)eh.e_phentsize, sizeof(ph));
        if (bbrecomp_elf64_valid_load_segment(&ph, (size_t)file_size) && nloads < 8)
            loads[nloads++] = ph;
        if (ph.p_type == PT_GNU_EH_FRAME &&
            ph.p_offset <= file_size && ph.p_filesz <= file_size - ph.p_offset &&
            bbrecomp_elf64_valid_eh_frame_segment(&ph, (size_t)file_size)) {
            eh_frame = ph;
            has_eh_frame = 1;
        }
    }
    if (!has_eh_frame) { fprintf(stderr, "no PT_GNU_EH_FRAME\n"); free_scan_data(); return 1; }

    /* .eh_frame_hdr: version, eh_frame_ptr_enc, fde_count_enc, table_enc, then the search table
     * of (initial location, FDE address) pairs, both datarel sdata4 (0x3b) from the header. */
    const uint64_t eh_avail = eh_frame.p_filesz;
    if (eh_avail < 12) { fprintf(stderr, "truncated .eh_frame_hdr\n"); free_scan_data(); return 1; }
    uint32_t count = 0;
    unsigned char bad_enc[3] = {0, 0, 0};
    const int eh_rc = bbrecomp_elf64_parse_eh_frame_hdr(data, (size_t)file_size, &eh_frame, &count, bad_enc);
    if (eh_rc == -1) {
        fprintf(stderr, "truncated .eh_frame_hdr\n");
        free_scan_data();
        return 1;
    }
    if (eh_rc == -2) {
        fprintf(stderr, "unexpected .eh_frame_hdr encodings %#x %#x %#x\n", bad_enc[0], bad_enc[1], bad_enc[2]);
        free_scan_data();
        return 1;
    }
    if (eh_rc == -3) {
        fprintf(stderr, ".eh_frame_hdr table out of bounds\n");
        free_scan_data();
        return 1;
    }
    Function *functions = count ? calloc(count, sizeof(Function)) : NULL;
    if (count && !functions) { fprintf(stderr, "out of memory\n"); free_scan_data(); return 1; }
    uint32_t nfunctions = 0;
    for (uint32_t i = 0; i < count; ++i) {
        uint64_t initial_loc = 0, fde = 0;
        if (!bbrecomp_elf64_eh_frame_entry(data, (size_t)file_size, &eh_frame, i, &initial_loc, &fde))
            break;
        /* FDE: length, CIE pointer, pc_begin (pcrel sdata4: augmentation "zR" with 0x1b), pc_range. */
        const unsigned char *f = at(fde, 16);
        if (!f) continue;
        uint32_t range;
        memcpy(&range, f + 12, 4);
        functions[nfunctions++] = (Function){initial_loc, range};
    }
    if (nfunctions > 1) qsort(functions, nfunctions, sizeof(Function), by_start);
    const uint32_t unwound = nfunctions;
    nfunctions = discover(&functions, nfunctions, argc > 3 ? argv[3] : NULL);

    char path[1024];
    FILE *out_functions = NULL, *out_calls = NULL, *out_slots = NULL, *out_strings = NULL;
#define OPEN(var, name)                                                                   \
    if (!bbrecomp_join_dir_file(argv[2], name, path, sizeof(path))) {                     \
        fprintf(stderr, "output path too long: %s/%s\n", argv[2], name);                  \
        if (out_functions) fclose(out_functions);                                         \
        if (out_calls) fclose(out_calls);                                                 \
        if (out_slots) fclose(out_slots);                                                 \
        free(functions);                                                                  \
        free_scan_data();                                                                 \
        return 1;                                                                         \
    }                                                                                     \
    if (!(var = fopen(path, "w"))) {                                                      \
        perror(path);                                                                     \
        if (out_functions) fclose(out_functions);                                         \
        if (out_calls) fclose(out_calls);                                                 \
        if (out_slots) fclose(out_slots);                                                 \
        free(functions);                                                                  \
        free_scan_data();                                                                 \
        return 1;                                                                         \
    }
    OPEN(out_functions, "functions.tsv");
    OPEN(out_calls, "calls.tsv");
    OPEN(out_slots, "slots.tsv");
    OPEN(out_strings, "strings.tsv");
    fputs("address\tsize\tinstructions\tundecodable\n", out_functions);
    fputs("caller\tcallee\n", out_calls);
    fputs("caller\tslot\n", out_slots);
    fputs("function\taddress\tstring\n", out_strings);

    ZydisDecoder dec;
    ZydisDecoderInit(&dec, ZYDIS_MACHINE_MODE_LONG_64, ZYDIS_STACK_WIDTH_64);
    uint64_t total_instructions = 0, total_calls = 0, total_strings = 0;
    for (uint32_t i = 0; i < nfunctions; ++i) {
        const Function fn = functions[i];
        const unsigned char *code = at(fn.start, fn.size);
        if (!code) continue;
        uint64_t off = 0, instructions = 0, undecodable = 0;
        ZydisDecodedInstruction ins;
        ZydisDecodedOperand ops[ZYDIS_MAX_OPERAND_COUNT];
        while (off < fn.size) {
            if (!ZYAN_SUCCESS(ZydisDecoderDecodeFull(&dec, code + off, fn.size - off, &ins, ops))) {
                ++undecodable; ++off;
                continue;
            }
            ++instructions;
            const uint64_t next = fn.start + off + ins.length;
            const int is_call = ins.mnemonic == ZYDIS_MNEMONIC_CALL;
            const int is_jmp = ins.mnemonic == ZYDIS_MNEMONIC_JMP;
            if ((is_call || is_jmp) && ins.operand_count_visible) {
                const ZydisDecodedOperand *op = &ops[0];
                if (op->type == ZYDIS_OPERAND_TYPE_IMMEDIATE && op->imm.is_relative) {
                    const uint64_t target = next + op->imm.value.s;
                    if (is_call || target < fn.start || target >= fn.start + fn.size) {
                        fprintf(out_calls, "%#llx\t%#llx\n", (unsigned long long)fn.start,
                                (unsigned long long)target);
                        ++total_calls;
                    }
                } else if (op->type == ZYDIS_OPERAND_TYPE_MEMORY && op->mem.base == ZYDIS_REGISTER_RIP &&
                           op->mem.index == ZYDIS_REGISTER_NONE) {
                    fprintf(out_slots, "%#llx\t%#llx\n", (unsigned long long)fn.start,
                            (unsigned long long)(next + op->mem.disp.value));
                }
            } else {
                for (int o = 0; o < ins.operand_count_visible; ++o) {
                    const ZydisDecodedOperand *op = &ops[o];
                    if (op->type != ZYDIS_OPERAND_TYPE_MEMORY || op->mem.base != ZYDIS_REGISTER_RIP ||
                        op->mem.index != ZYDIS_REGISTER_NONE)
                        continue;
                    const uint64_t target = next + op->mem.disp.value;
                    const size_t n = ins.mnemonic == ZYDIS_MNEMONIC_LEA ? c_string(target) : 0;
                    const unsigned char *str_bytes = n ? at(target, (uint64_t)n) : NULL;
                    if (str_bytes) {
                        fprintf(out_strings, "%#llx\t%#llx\t", (unsigned long long)fn.start,
                                (unsigned long long)target);
                        write_string(out_strings, str_bytes, n);
                        fputc('\n', out_strings);
                        ++total_strings;
                    }
                }
            }
            off += ins.length;
        }
        total_instructions += instructions;
        fprintf(out_functions, "%#llx\t%llu\t%llu\t%llu\n", (unsigned long long)fn.start,
                (unsigned long long)fn.size, (unsigned long long)instructions,
                (unsigned long long)undecodable);
    }
    fclose(out_functions); fclose(out_calls); fclose(out_slots); fclose(out_strings);
    free(functions);
    free_scan_data();
    printf("%u functions (%u from the unwind tables), %llu instructions, %llu direct calls, %llu string references\n",
           nfunctions, unwound, (unsigned long long)total_instructions, (unsigned long long)total_calls,
           (unsigned long long)total_strings);
    return 0;
}
