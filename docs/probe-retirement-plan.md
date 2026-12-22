# Stage 3.17e `src/probe.c` Retirement & Rust Cutover Plan

> **Refs:** `#1014`  
> **Companion auditor:** `tools/check_probe_retirement.py`  
> **Unit tests:** `tests/test_wave43_probe_retirement.py`

This document defines the phased cutover to retire the last remaining C host loader file (`src/probe.c`) and clear associated legacy references in `crates/runtime`.

---

## 1. Remaining src/probe.c Gap Inventory

Before `src/probe.c` can be deleted cleanly, the following duplication and hygiene gaps must be closed:

- **Duplicated C helpers (`probe_duplicate_logic`):** `src/probe.c` retains legacy C implementations of `sfo_value`, `apply_patches`, `movbe_decode`, and `runtime_fault_recover` that overlap with canonical Rust modules in `crates/core` and `crates/runtime`.
- **Multiple pattern scanners (`probe_multiple_pattern_scanners`):** `src/probe.c` defines multiple hex-wildcard byte scanners (`find_masked`, `find_pattern`, `find_unique_pattern`) instead of calling a single shared scanner.
- **Inline thunk allocation (`probe_inline_virtual_alloc_thunk`):** `install_guest_hooks` allocates hook thunks with inline `VirtualAlloc(` instead of routing through the near-image allocator (`hooks::near_image_memory`).
- **Stale legacy references (`stale_run_sh_restart`, `stale_deleted_c_refs`, `stale_bloodborne_fallback`):**
  - `RestartPlan::RunSh` and hardcoded `"run.sh"` / `"bb-probe"` launch/restart strings remain referenced in `crates/runtime/src/**/*.rs` or `src/probe.c`.
  - Comments or strings in `crates/runtime/src/loader/` or `src/probe.c` still cite deleted C files (`runtime_fault.c`, `runtime_thread.c`, `runtime_fiber.c`).
  - `"Bloodborne"` string literal title fallbacks remain in `crates/runtime/src/loader/entry.rs` or `src/probe.c`.
- **Crate-wide lint suppression (`crate_wide_allow_unused_variables`):** `crates/runtime/src/lib.rs` carries `#![allow(unused_variables)]`, masking dead bindings left behind during incremental C-to-Rust migration.

---

## 2. Rust Cutover Mapping

| Legacy `src/probe.c` / Runtime Item | Canonical Rust Target | Action |
| --- | --- | --- |
| `sfo_value` | `uncharted_core::sfo` | Replace C SFO parsing with `uncharted_core::sfo` lookups. |
| `apply_patches` | `crates/runtime/src/loader/patches.rs` (`loader::patches`) | Route all boot/runtime patch application through `loader::patches`. |
| `movbe_decode` | `crates/runtime/src/crash.rs` (`crash::movbe_decode`) | Use the single Rust `movbe_decode` decoder for fault emulation. |
| `runtime_fault_recover` | `crates/runtime/src/crash.rs` / platform exception handlers | Remove duplicate C recovery shim after confirming Rust SEH/signal coverage. |
| `find_masked`, `find_pattern`, `find_unique_pattern` | Unified `loader::find_pattern` | Consolidate hex-wildcard scanning onto one tested helper with explicit uniqueness mode. |
| Inline `VirtualAlloc(` inside `install_guest_hooks` | `hooks::near_image_memory` | Allocate all hook thunks within +/-2 GiB of the guest image through `near_image_memory`. |
| `RestartPlan::RunSh`, `"run.sh"`, `"bb-probe"` | Direct Rust runner restart path | Remove shell-script and `bb-probe` restart variants from `crates/runtime`. |
| `"Bloodborne"` title fallback | Explicit game metadata from `param.sfo` / `Game` | Remove hardcoded `"Bloodborne"` fallbacks in `loader::entry` and `src/probe.c`. |
| Deleted C file citations (`runtime_fault.c`, `runtime_thread.c`, `runtime_fiber.c`) | Current Rust module paths | Update doc comments and diagnostic strings to reference `crates/runtime/src/` modules. |
| `#![allow(unused_variables)]` in `crates/runtime/src/lib.rs` | Targeted `#[allow(...)]` or cleanup | Remove crate-wide suppression and fix or explicitly prefix genuinely unused parameters. |

---

## 3. Phased Retirement Sequence

1. **Audit baseline (read-only):** Run `tools/check_probe_retirement.py --json` to capture the exact set of remaining symbols and stale references in the current branch.
2. **Eliminate duplicated helpers:** Redirect callers of `sfo_value`, `apply_patches`, `movbe_decode`, and `runtime_fault_recover` to `uncharted_core::sfo`, `loader::patches`, and `crash::movbe_decode`.
3. **Unify pattern scanning and thunk allocation:** Replace `find_masked`/`find_unique_pattern` with unified `loader::find_pattern` and switch `install_guest_hooks` from inline `VirtualAlloc(` to `hooks::near_image_memory`.
4. **Clear legacy hygiene items:** Remove `RestartPlan::RunSh`, `"run.sh"` / `"bb-probe"` references, `"Bloodborne"` fallback literals, deleted C file citations, and crate-wide `#![allow(unused_variables)]`.
5. **Delete `src/probe.c` and CMake/build references:** Remove `src/probe.c` once parity tests pass on Windows and Linux, leaving `probe_c_present: false` with zero findings.

---

## 4. Automated Verification

Run the retirement auditor in non-strict mode for reporting or `--strict` as a CI gate once Stage 3.17e completes:

```bash
# Report current retirement status as JSON (exits 0 on valid repo root)
python3 tools/check_probe_retirement.py --repo-root . --json

# Enforce zero remaining src/probe.c duplication or legacy hygiene findings
python3 tools/check_probe_retirement.py --repo-root . --strict

# Run unit tests for the auditor and cutover plan
python3 -m unittest tests/test_wave43_probe_retirement.py
```
