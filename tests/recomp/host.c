/* SPDX-License-Identifier: GPL-2.0-only */
/* Teaching guide — What it does: tests/recomp/host.c: a minimal bbcpu host for the recompiler tests (crates/recomp/tests/e2e.rs).
 * How it fits: Called by cargo test / CMake / unittest test runners; coordinates with cpu/bbcpu.h, inttypes.h.
 * What to read next: docs/code-map.md and build.sh. */
/* tests/recomp/host.c: a minimal bbcpu host for the recompiler tests (crates/recomp/tests/e2e.rs).
 *
 *   uu-recomp-host ELF [--patch OFFSET:BYTE]... [--import OFFSET]... -- CALL...
 *
 * Maps the PT_LOAD segments of the authored x86-64 ELF anywhere, applies the patches (so a
 * library generated from the original no longer matches), fills each --import slot with a host
 * function, loads the library BB_RECOMP_LIB names (if any), then makes each CALL:
 * OFFSET:ARG,ARG,... (up to 6 integer arguments, numbers or @scratch, a zeroed 4 KiB buffer
 * shared by all calls). Output, one line each:
 *   recompiled N            how many functions the library replaced (bbcpu_recomp_functions)
 *   call OFFSET rax=HEX     the result
 *   scratch HEX             the first 32 bytes of the buffer after that call
 * A guest the interpreter refuses ends the process through bbcpu (STOP: ..., status 30). */
#include "cpu/bbcpu.h"
#include "../../apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
#include <inttypes.h>
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

/* Provided by bbcpu's weak default runtime_low_map/bb_image_base (cpu.c). */
extern uint64_t bb_image_base;

/* Synthetic authored setjmp/longjmp unwind test exercising bbcpu_return_hook across nested
 * frames without any game bytes (#860). */
static jmp_buf g_unwind_env;
static int g_unwind_hits;
static void synthetic_return_hook(void *cpu) {
    (void)cpu;
    ++g_unwind_hits;
    longjmp(g_unwind_env, 1);
}
static int run_synthetic_longjmp_test(void) {
    extern void (*bbcpu_return_hook)(void *);
    void (*saved)(void *) = bbcpu_return_hook;
    g_unwind_hits = 0;
    bbcpu_return_hook = synthetic_return_hook;
    if (setjmp(g_unwind_env) == 0) {
        bbcpu_return_hook(NULL);
        bbcpu_return_hook = saved;
        fprintf(stderr, "longjmp test: return_hook did not unwind\n");
        return 1;
    }
    bbcpu_return_hook = saved;
    if (g_unwind_hits != 1) {
        fprintf(stderr, "longjmp test: expected 1 hit, got %d\n", g_unwind_hits);
        return 1;
    }
    printf("longjmp unwind ok (hits=%d)\n", g_unwind_hits);
    return 0;
}

/* What an import slot points at: the guest calls it as a host function (SysV arguments). */
static uint8_t *g_image;
static uint64_t g_reenter_offset;
static int g_use_reenter;
static uint64_t host_import(uint64_t a, uint64_t b) {
    if (g_use_reenter && g_image) {
        uint64_t args[3] = {a, b, 10};
        return bbcpu_call((uintptr_t)g_image + g_reenter_offset, 3, args);
    }
    return a * 1000 + b + 7;
}

static uint8_t *map_image(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(2); }
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); exit(2); }
    const long size = ftell(f);
    if (size < (long)sizeof(Elf64_Ehdr) || fseek(f, 0, SEEK_SET) != 0) { fclose(f); exit(2); }
    const size_t file_size = (size_t)size;
    uint8_t *data = malloc(file_size);
    if (!data || fread(data, 1, file_size, f) != file_size) { free(data); fclose(f); exit(2); }
    fclose(f);
    const Elf64_Ehdr *eh = (const Elf64_Ehdr *)data;
    if (!bbrecomp_elf64_valid_phdrs(eh, file_size)) { free(data); exit(2); }
    uint64_t end = 0;
    for (int i = 0; i < eh->e_phnum; ++i) {
        const Elf64_Phdr *ph = (const Elf64_Phdr *)(data + eh->e_phoff + (uint64_t)i * eh->e_phentsize);
        if (ph->p_type != PT_LOAD) continue;
        if (ph->p_filesz > ph->p_memsz || ph->p_offset > file_size ||
            ph->p_filesz > file_size - ph->p_offset || ph->p_vaddr > UINT64_MAX - ph->p_memsz) {
            free(data);
            exit(2);
        }
        if (ph->p_vaddr + ph->p_memsz > end) end = ph->p_vaddr + ph->p_memsz;
    }
    if (end == 0 || end > UINT64_MAX - UINT64_C(16383)) { free(data); exit(2); }
    uint8_t *image = mmap(NULL, (size_t)((end + 16383) & ~UINT64_C(16383)), PROT_READ | PROT_WRITE,
                          MAP_PRIVATE | MAP_ANON, -1, 0);
    if (image == MAP_FAILED) { free(data); exit(2); }
    for (int i = 0; i < eh->e_phnum; ++i) {
        const Elf64_Phdr *ph = (const Elf64_Phdr *)(data + eh->e_phoff + (uint64_t)i * eh->e_phentsize);
        if (ph->p_type != PT_LOAD) continue;
        memcpy(image + ph->p_vaddr, data + ph->p_offset, (size_t)ph->p_filesz);
        if (ph->p_flags & PF_X) bbcpu_add_guest_code((uintptr_t)image + ph->p_vaddr, ph->p_memsz);
    }
    free(data);
    return image;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--test-longjmp")) return run_synthetic_longjmp_test();
    if (argc < 2) { fprintf(stderr, "usage: %s ELF [--patch OFF:BYTE] [--import OFF] -- CALL...\n", argv[0]); return 2; }
    uint8_t *image = map_image(argv[1]);
    g_image = image;
    bb_image_base = (uint64_t)(uintptr_t)image;
    static uint64_t g_tcb[4];
    g_tcb[0] = (uint64_t)(uintptr_t)&g_tcb[0];
    bbcpu_set_thread_pointer((uintptr_t)&g_tcb[0]);
    int i = 2;
    for (; i < argc && strcmp(argv[i], "--"); ++i) {
        if (!strcmp(argv[i], "--patch") && i + 1 < argc) {
            const char *arg = argv[++i];
            char *colon = NULL;
            const uint64_t offset = strtoull(arg, &colon, 0);
            if (colon == arg || *colon != ':' || colon[1] == '\0') {
                fprintf(stderr, "%s: expected OFFSET:BYTE\n", arg);
                return 2;
            }
            char *end = NULL;
            const unsigned long byte = strtoul(colon + 1, &end, 0);
            if (end == colon + 1 || *end != '\0' || byte > 0xff) {
                fprintf(stderr, "%s: invalid patch byte\n", arg);
                return 2;
            }
            image[offset] = (uint8_t)byte;
        } else if (!strcmp(argv[i], "--reenter") && i + 1 < argc) {
            g_reenter_offset = strtoull(argv[++i], NULL, 0);
            g_use_reenter = 1;
        } else if (!strcmp(argv[i], "--import") && i + 1 < argc) {
            const uint64_t pointer = (uint64_t)(uintptr_t)&host_import;
            memcpy(image + strtoull(argv[++i], NULL, 0), &pointer, 8);
        } else {
            fprintf(stderr, "%s: unknown argument\n", argv[i]);
            return 2;
        }
    }
    bbcpu_recomp_load(bb_image_base); /* a no-op without BB_RECOMP_LIB */
    printf("recompiled %zu\n", bbcpu_recomp_functions());
    printf("tcb %" PRIx64 "\n", g_tcb[0]);
    static uint8_t scratch[4096];
    for (++i; i < argc; ++i) {
        char *colon = NULL;
        const uint64_t offset = strtoull(argv[i], &colon, 0);
        if (colon == argv[i] || (*colon != '\0' && *colon != ':')) {
            fprintf(stderr, "%s: invalid call specification\n", argv[i]);
            return 2;
        }
        uint64_t args[6];
        int count = 0;
        for (char *p = *colon == ':' ? colon + 1 : colon; *p;) {
            if (count >= 6) {
                fprintf(stderr, "%s: too many arguments (max 6)\n", argv[i]);
                return 2;
            }
            if (!strncmp(p, "@scratch", 8) && (p[8] == ',' || p[8] == '\0')) {
                args[count++] = (uint64_t)(uintptr_t)scratch;
                p += 8;
            } else {
                char *end = NULL;
                args[count++] = strtoull(p, &end, 0);
                if (end == p || (*end != ',' && *end != '\0')) {
                    fprintf(stderr, "%s: invalid call argument near '%s'\n", argv[i], p);
                    return 2;
                }
                p = end;
            }
            if (*p == ',') ++p;
        }
        const uint64_t rax = bbcpu_call((uintptr_t)image + offset, count, args);
        printf("call %#" PRIx64 " rax=%" PRIx64 "\nscratch ", offset, rax);
        for (int b = 0; b < 32; ++b) printf("%02x", scratch[b]);
        printf("\n");
        fflush(stdout);
    }
    return 0;
}
