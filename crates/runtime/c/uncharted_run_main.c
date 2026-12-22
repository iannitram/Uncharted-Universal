/* Teaching guide — What it does: `main` of the Windows CLANG64 `uncharted-run.exe` (roadmap 3.17d, #457).
 * How it fits: Called by gpu/CMakeLists.txt; coordinates with stdint.h, stdio.h.
 * What to read next: crates/runtime/src/lib.rs and gpu/CMakeLists.txt. */
/* `main` of the Windows CLANG64 `uncharted-run.exe` (roadmap 3.17d, #457).
 *
 * Everything the runner does is Rust (crates/runtime/src/loader/cli.rs). CMake links this file
 * with libuncharted_runtime.a and the static GPU library (gpu/CMakeLists.txt), because the GPU
 * library is C++ with its own dependencies and a Rust binary cannot name them. This file only
 * hands the GPU library's entry points to the Rust runner and gives the GPU library and the C
 * modules that remain the two process-control functions they call, `runtime_quit` and
 * `runtime_restart`, which are Rust (loader/entry.rs) and are not exported under those names so
 * that bb-probe (src/probe.c, which has its own) can link the same library.
 *
 * M20 tracking / exception boundary (Refs #877):
 *   M20 requires the 1.0 runtime to be Rust with no shipped C entry code outside third-party/
 *   platform C-ABI shims. This file is the sole tracked C entry-point exception for the Windows
 *   `uncharted-run.exe` executable: it owns no runtime logic, allocates no heap state, and exists
 *   only to bridge CMake's C++ GPU static library symbols into `libuncharted_runtime.a`. It must
 *   not grow new behavior; once the GPU link boundary moves behind a Rust-owned target, this shim
 *   is deleted.
 *
 * ABI / header contract (with `../include/uncharted_runtime.h` and `crates/runtime/src/loader/cli.rs`):
 *   - Calling convention: standard C ABI (x86_64 Windows/System V default); no C++ name mangling
 *     or unwinding across this boundary.
 *   - Version gate: `uncharted_runtime_version()` must match `UNCHARTED_RUNTIME_ABI_VERSION` and
 *     `hooks->version` must match `UNCHARTED_RUN_HOOKS_VERSION` before any hook is invoked.
 *   - Ownership & pointer lifetime: `hooks` is a stack-allocated, read-only struct owned by `main`
 *     that remains valid for the entire synchronous duration of `uncharted_run_main(&hooks)`; the
 *     Rust runtime must not free or retain pointers to `hooks` after returning. Hook function
 *     pointers refer to statically linked symbols valid for the lifetime of the process.
 *   - Return code semantics: `uncharted_run_main` returns the process exit code (0 on clean exit,
 *     non-zero on failure), which `main` forwards unchanged; this shim returns 1 on ABI mismatch.
 *   - Process-control symbols: `runtime_quit` / `uncharted_run_quit` are `noreturn` and terminate
 *     the process with `code`; `runtime_restart` / `uncharted_run_restart` are `noreturn` and
 *     re-exec/restart the runner without returning to the caller. */
#include <stdint.h>
#include <stdio.h>
#include "../include/uncharted_runtime.h"
#include "../../../gpu/bbgpu.h"

int bbgpu_fault_recover(int code, void *context); /* gpu/shim/common/assert.cpp */

/* Keep in step with UnchartedRunHooks in crates/runtime/src/loader/cli.rs. */
typedef struct {
    uint32_t version;
    void (*bbgpu_register_kernel)(void);
    void (*bbnet_configure)(const char *, const char *, const char *, const char *);
    int (*bbgpu_init)(const BbGpuConfig *);
    void (*bbgpu_prepare_exit)(void);
    unsigned (*bbgpu_symbol_count)(void);
    void (*bbgpu_trophy_notify)(int, const char *, const char *, const void *, uint64_t);
    int (*gpu_handle_fault)(void *, void *);
    void (*gpu_dump_writes)(void *);
    int (*fault_recover)(int, void *);
} UnchartedRunHooks;
#define UNCHARTED_RUN_HOOKS_VERSION 1u

int uncharted_run_main(const UnchartedRunHooks *hooks);
__attribute__((noreturn)) void uncharted_run_quit(int code);
__attribute__((noreturn)) void uncharted_run_restart(void);

__attribute__((noreturn)) void runtime_quit(int code) { uncharted_run_quit(code); }
void runtime_restart(void) { uncharted_run_restart(); }

int main(void) {
    /* The guest's output and the GPU library's log lines share the pipe a launcher reads. */
    setvbuf(stdout, NULL, _IONBF, 0);
    /* A library built from other sources than this header's would misbehave quietly. */
    if (uncharted_runtime_version() != UNCHARTED_RUNTIME_ABI_VERSION) {
        fprintf(stderr, "ERROR: crates/runtime has ABI version %u, this loader needs %u: rebuild both\n",
                (unsigned)uncharted_runtime_version(), (unsigned)UNCHARTED_RUNTIME_ABI_VERSION);
        return 1;
    }
    const UnchartedRunHooks hooks = {
        .version = UNCHARTED_RUN_HOOKS_VERSION,
        .bbgpu_register_kernel = bbgpu_register_kernel,
        .bbnet_configure = bbnet_configure,
        .bbgpu_init = bbgpu_init,
        .bbgpu_prepare_exit = bbgpu_prepare_exit,
        .bbgpu_symbol_count = bbgpu_symbol_count,
        .bbgpu_trophy_notify = bbgpu_trophy_notify,
        .gpu_handle_fault = bbgpu_handle_fault,
        .gpu_dump_writes = bbgpu_dump_guest_writes,
        .fault_recover = bbgpu_fault_recover,
    };
    return uncharted_run_main(&hooks);
}
