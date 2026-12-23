# Stage 3.17e C Retirement & Windows `uncharted_run_main.c` / `cbindgen.toml` `_WIN32` Boundary Plan

> **Wave Train 16, Wave 2** — Blueprint and audit contract tracking open issues **`#619`**, **`#877`**, and **`#911`** (`SPEC.md` M6, M20; Stage 3.17e).

---

## 1. Remaining `src/` Inventory & C Retirement (`#619`)

### Verified Current State (live repo tree)
- **`src/` contains 5 files:**
  - `src/probe.c` (`119,323` bytes) — full C loader (`bb-probe`), retained until Stage 3.16 / `#911` parity cutover completes.
  - `src/runtime.h` (`4,195` bytes) — manual C declarations shared while `src/probe.c` and C harnesses remain.
  - `src/compat_win.h` (`2,212` bytes) — Windows compat header.
  - `src/cpu_patch.h` (`1,266` bytes) — x86 patch header.
  - `src/red_zone.h` (`1,945` bytes) — red-zone thunk header.
- **Already deleted from `src/`:** `src/runtime_memory.c`, `src/runtime_fiber.c`, `src/runtime_thread.c`, `src/cpu_patch.c`, `src/red_zone.c`, `src/runtime_benchmark.c`, and `src/compat_win.c` are no longer present in `src/`.
- **Build link check:** `tools/check_stage317e_and_win32_cbindgen.py` verifies whether `gpu/CMakeLists.txt` still links any `src/*.c` file into `uncharted-run`.

### Target Cutover
1. Keep `src/probe.c` and its included headers (`src/runtime.h`, `src/compat_win.h`, `src/cpu_patch.h`, `src/red_zone.h`) until `#911` closes:
   - Port the 7 unported guest binary patches in `src/probe.c` (`patch_collection_skip`, `patch_eop_tick_wait`, `patch_job_sleep`, `patch_null_binding_handler`, `patch_job_lock_wait`, `patch_u1_sticky`, `patch_job_descriptor_guard`) into `crates/runtime/src/loader/` before `protect_segments`.
   - Achieve Linux `-no-pie` / `mallopt`, Windows VEH scope / `MiniDumpWriteDump` (`user/crash.dmp`), and 16 MiB main stack / TEB bounds parity in `uncharted-run`.
2. Delete `src/probe.c` and remaining `src/*.h` files once `uncharted-run` replaces `bb-probe` across build scripts, packaging scripts, and `crates/cli/src/commands.rs::resolve_runtime`.

---

## 2. Windows `crates/runtime/c/uncharted_run_main.c` M20 Boundary (`#877` Finding 1, `#911`)

### Verified Current State
- `crates/runtime/c/uncharted_run_main.c` (`3,251` bytes) still supplies the Windows CLANG64 `main` entrypoint for `out/uncharted-run.exe`.
- `gpu/CMakeLists.txt` still declares:
  `add_executable(uncharted-run ../crates/runtime/c/uncharted_run_main.c ../packaging/windows/uncharted-run.rc)`
- `crates/runtime/src/bin/uncharted-run.rs` (`3,411` bytes) is the pure-Rust binary wrapper used on Linux with `uncharted_loader`.

### Options Before 1.0 (M20)
1. **Option A (preferred for M20 purity):** Link pure-Rust `crates/runtime/src/bin/uncharted-run.rs` directly against a C-ABI `bbgpu` DLL or CMake-exported C++ link flags on Windows, then delete `crates/runtime/c/uncharted_run_main.c`.
2. **Option B (documented exception):** Obtain an owner ruling recorded in `SPEC.md` M20 / ADR 0001–0002 permitting `crates/runtime/c/uncharted_run_main.c` as a minimal C entrypoint stub.

---

## 3. `cbindgen.toml` `_WIN32` Guard & Header Test Coverage (`#877` Finding 2)

### Verified Current State
- `crates/runtime/cbindgen.toml` **already defines** `"target_os = windows" = "_WIN32"` under `[defines]`.
- `crates/runtime/include/uncharted_runtime.h` **already emits** `#if ((defined(__linux__) || defined(_WIN32)) && defined(__x86_64__))` guards for `fiber` / `thread` exports including:
  - `runtime_thread_tcb_offset`
  - `runtime_thread_attach_host`
  - `runtime_errno`
  - `runtime_set_guest_fpu`
  - `runtime_thread_spawn`
  - `runtime_ndgi_set`
  - `runtime_ndgi_is_open`
- **Remaining regression check:** `crates/runtime/tests/header.rs` (`1,610` bytes) should explicitly assert `_WIN32` guard presence so future `cbindgen.toml` edits cannot silently hide the 16 `fiber`/`thread` exports from Windows builds once `src/runtime.h` is removed.

---

## 4. Automated Verification

```bash
# Report mode (always exits 0 for a valid repo root)
python3 tools/check_stage317e_and_win32_cbindgen.py --json

# Strict CI gate (exits 1 while open gaps remain)
python3 tools/check_stage317e_and_win32_cbindgen.py --strict

# Wave 2 unit tests
python3 -m unittest tests/test_wave46_stage317e_and_win32_cbindgen.py
```
