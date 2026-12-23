/* Teaching guide — What it does: Retiring C runtime header bridging `src/probe.c` and C harnesses to `crates/runtime/include/uncharted_runtime.h`.
 * How it fits: Called by src/probe.c; coordinates with stdint.h, stddef.h.
 * What to read next: crates/runtime/src/loader/entry.rs and docs/code-map.md. */
#ifndef BB_RUNTIME_H
#define BB_RUNTIME_H
#include <stdint.h>
#include <stddef.h>
#ifdef _WIN32
#include "compat_win.h"
/* No signals on Windows: the exception handler resumes the thread in bb_longjmp
 * (gpu/shim/bbport_toggles.h uses the same buffer type). */
typedef bb_jmp_buf sigjmp_buf;
#define sigsetjmp(buffer, save) bb_setjmp(buffer)
#else
#include <setjmp.h>
#endif
/* Rust runtime ABI exports declared by cbindgen. */
#include "../crates/runtime/include/uncharted_runtime.h"
/* Recovery point for speculative guest memory reads on this thread (probe.c fault handler). */
extern __thread sigjmp_buf *runtime_fault_recover;
/* Restarts the game (in-game settings menu, render resolution change). */
void runtime_restart(void);
#define ABI __attribute__((sysv_abi))
int runtime_memory_set_dmem(uint32_t mb);
/* Ends the process: log flushed, shader cache saved, no destructors and (Windows) no DLL detach
 * code (TerminateProcess; ExitProcess could hang in libsrt's detach, and exit()'s destructors
 * waited for the GPU). Every exit of the game and every STOP go through it. */
__attribute__((noreturn)) void runtime_quit(int code);
void *runtime_low_map(size_t size, int prot);
void *runtime_image_map(size_t size, int prot);
/* Windows: reserves the PS4 user address range as a placeholder (no-op elsewhere). */
void runtime_memory_reserve(void);
int runtime_pad_tool(int test, int strength);
int runtime_pad_watch(int seconds);
/* Trophies (Rust: crates/runtime/src/trophy.rs, roadmap 3.05). The loader binds the user folder and
 * the in-game notice (bbgpu_trophy_notify) first, then gives the folder run.py prepared for the
 * running game (scripts/trophies.py). */
void runtime_trophy_bind(const char *(*user_dir)(void),
                         void (*notify)(int grade, const char *game, const char *name, const void *png, uint64_t png_size));
void runtime_trophy_configure(const char *dir);
/* Benchmark mode (BB_BENCHMARK=<seconds>, #173): Rust (crates/runtime/src/benchmark_run.rs). */
int runtime_benchmark_start(const char *saves_dir);
void runtime_benchmark_crash(void);
/* Host functions the loader runs at the start of matching guest functions (probe.c). The guest
 * code is found by `pattern`, not by a fixed address, so every build of a game is covered that
 * contains it: hex bytes separated by spaces, "??" for a byte that differs between builds
 * (RIP-relative displacements, call targets). The pattern must match exactly once in the
 * executable segments; the hook sits `skip` bytes into the match, and `moved` bytes of whole
 * position-independent instructions there move to the thunk. Entries with the same name are
 * variants (one per build of the code, or one per copy of the code in a build): each one that matches is
 * installed, in table order, and a site is hooked once (an entry may be a catch-all after specific ones).
 * The callback gets the guest's rdi, rsi and r14 there, the image base, and the registers the
 * thunk saved. Without a callback, `patch` (`moved` bytes) replaces the code at the hook instead
 * (a fix in the game's code). */
typedef struct {
    uint64_t r15, r13, r12, rbx, r11, r10, r9, r8, rdx, rcx, rax, rflags;
} RuntimeGuestRegs;
typedef struct {
    const char *name;
    const char *pattern;
    size_t skip, moved;
    void (__attribute__((ms_abi)) *callback)(uint64_t rdi, uint64_t rsi, uint64_t image, uint64_t r14,
                                             const RuntimeGuestRegs *regs);
    const unsigned char *patch;
} RuntimeGuestCallback;
const RuntimeGuestCallback *runtime_guest_callbacks(size_t *count);
extern int runtime_raw_mouse_hooks; /* Rust (crates/runtime pad); set by probe.c when a "(raw mouse)" hook was installed */
/* U2 chapter 21 (convoy) animation-node flag patch (crates/runtime/src/loader.rs). */
void runtime_patch_u2_convoy_sink(uint8_t *image, uint64_t image_size);
#endif
