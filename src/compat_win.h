/* Teaching guide — What it does: Retiring MinGW-w64 POSIX header shims used only by `src/probe.c` on Windows.
 * How it fits: Called by src/runtime.h; coordinates with stdint.h, stddef.h.
 * What to read next: crates/runtime/src/loader/entry.rs and docs/code-map.md. */
/* Windows (MSYS2 CLANG64, MinGW-w64 + winpthreads) counterparts of the POSIX calls the
 * retiring C loader (`src/probe.c`) uses. Included through runtime.h after the C library
 * headers, so the macros below only replace calls in this project's own sources. Paths are
 * UTF-8: the executable's manifest selects the UTF-8 code page (packaging/windows/bb-probe.manifest). */
#ifndef BB_COMPAT_WIN_H
#define BB_COMPAT_WIN_H
#ifdef _WIN32
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

#ifndef PATH_MAX
#define PATH_MAX 4096
#endif
/* Protection bits for runtime_low_map and the memory backend (mapped to PAGE_* there). */
#ifndef PROT_NONE
#define PROT_NONE 0
#define PROT_READ 1
#define PROT_WRITE 2
#define PROT_EXEC 4
#endif

/* setenv: the CRT has _putenv, which has no overwrite flag. */
static inline int compat_setenv(const char *name, const char *value, int overwrite) {
    if (!name || !value || !*name || strchr(name, '=')) return -1;
    if (!overwrite && getenv(name)) return 0;
    /* Put the copy on the heap: _putenv keeps the string. */
    char *entry = (char *)malloc(strlen(name) + strlen(value) + 2);
    if (!entry) return -1;
    sprintf(entry, "%s=%s", name, value);
    int rc = _putenv(entry);
    if (rc) free(entry); /* the CRT freed or rejected it */
    return rc;
}
#define setenv compat_setenv

/* setjmp/longjmp without SEH unwinding (guest frames have no unwind data) that saves every
 * Win64 callee-saved register, xmm6-15 included. clang's __builtin_longjmp restores a wrong
 * frame pointer on Win64. bb_longjmp may also be entered from the exception handler. Both are
 * Rust (crates/runtime/src/os.rs global_asm, 3.17e; formerly src/compat_win.c). */
typedef unsigned long long bb_jmp_buf[32];
__attribute__((returns_twice)) int bb_setjmp(bb_jmp_buf buffer);
__attribute__((noreturn)) void bb_longjmp(bb_jmp_buf buffer, int value);
#endif
#endif
