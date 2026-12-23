/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Teaching guide — What it does: Portable ELF64 header/program-header types and bounds-checked phdr validation.
 * How it fits: Included by recompiler host harnesses such as tests/recomp/host.c to avoid duplicate ELF64 definitions.
 * What to read next: tests/recomp/host.c and apple/vendor/bbcpu/src/recomp/rc.h. */
#ifndef BBRECOMP_ELF64_H
#define BBRECOMP_ELF64_H

#include <stddef.h>
#include <stdint.h>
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

#ifdef __cplusplus
}
#endif
#endif /* BBRECOMP_ELF64_H */
