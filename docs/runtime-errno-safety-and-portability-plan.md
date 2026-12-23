# Runtime `ERRNO` TLS, `// SAFETY:`, `std::os::*` Portability & Docstring Hygiene Plan

> **Wave:** Train 21 (Wave 51), Wave 2
> **Issues:** `#953`, `#830`, `#829`, `#827`, `#824`
> **License:** `GPL-2.0-only`
> **Companion Checker:** `tools/check_runtime_errno_safety_and_portability.py`
> **Companion Tests:** `tests/test_wave51_runtime_errno_safety_and_portability.py`

This document records the verified findings and remediation plan for runtime `ERRNO` TLS consolidation, `unsafe` block safety comments, `std::os::*` portability boundaries, and stale deleted-script / C / `src/probe.c` references across `crates/runtime`, `crates/recomp`, and `crates/core`.

---

## 1. Verified Findings & Remediation Plan

### 1.1 Split `ERRNO` TLS & Triplicated FreeBSD Errno Mapping (`#953`)

- **Current state:**
  - `crates/runtime/src/kernel.rs` provides `pub(crate) fn errno_slot()` (backed by `runtime_errno()` under `cfg(uncharted_loader)` or `GUEST_ERRNO` TLS).
  - `crates/runtime/src/file/guest.rs` defines a second private `runtime_errno()` and a second `thread_local! static ERRNO`, splitting errno state between kernel and guest file calls.
  - `crates/runtime/src/kernel.rs`, `crates/runtime/src/file.rs` (`from_host_code`), and `crates/runtime/src/sync.rs` (`mod errno`) triplicate FreeBSD errno constants and `0x8002_0000 | e` SCE/POSIX wrappers instead of sharing a single helper.
- **Remediation:**
  1. Introduce a shared `crates/runtime/src/errno.rs` module that owns the canonical FreeBSD errno constants, `0x8002_0000 | e` SCE error-code helpers, and reuses `os::errno_from_win32`.
  2. Route `crates/runtime/src/file/guest.rs` exclusively through `kernel::errno_slot()` (or `crate::errno`) and delete the duplicate `thread_local! static ERRNO` and private `runtime_errno()` definition.
  3. Update `kernel.rs`, `file.rs`, and `sync.rs` to import shared mappings from `crate::errno`.

### 1.2 Undocumented `unsafe` Blocks in `pad/` (`#829`)

- **Current state:** `docs/code-map.md:94` requires every `unsafe` block in `crates/runtime` to carry a `// SAFETY:` comment. `crates/runtime/src/pad/hooks.rs` (`super::u2sniper::on_frame(image, 1)` / `0`) and `crates/runtime/src/pad/u2sniper.rs` contain `unsafe { ... }` blocks without an accompanying `// SAFETY:` justification.
- **Remediation:** Add concise, accurate `// SAFETY:` comments directly above (or on the same line as) every `unsafe {` block in `crates/runtime/src/pad/hooks.rs` and `crates/runtime/src/pad/u2sniper.rs` explaining the preconditions and invariants.

### 1.3 `std::os::*` Portability Boundary (`#827`)

- **Current state:** `docs/code-map.md:94` restricts `std::os::*` usage to `platform`, `steam`, and `crates/runtime/src/os.rs`. However:
  - `crates/runtime/src/file.rs`, `crates/runtime/src/file/tests.rs`, and `crates/runtime/src/trophy.rs` use `std::os::{unix,fd,windows}::*` directly.
  - `crates/recomp/src/guard.rs` uses `std::os::unix::fs::symlink` in an Apple-only unit test without a documented portability exception comment.
- **Remediation:**
  1. Route platform-specific file/trophy operations in `crates/runtime/src/file.rs` and `crates/runtime/src/trophy.rs` through helpers in `crates/runtime/src/os.rs` (or platform modules).
  2. Either move the symlink helper behind an OS-neutral utility or add an explicit `// Apple-only` / `// std::os portability exception` comment in `crates/recomp/src/guard.rs`.

### 1.4 Stale Deleted Script / C References & `runtime::loader` Cross-References (`#830`, `#824`)

- **Current state:**
  - Docstrings and a `STOP` message in `crates/runtime/src/{trophy.rs, services.rs, display.rs, file.rs, file/guest.rs, kernel.rs, time.rs}` still name deleted `run.py`, `scripts/trophies.py`, `scripts/mods.py`, `src/compat_win.c`, and `src/runtime_thread.c` without a historical qualifier (`deleted`, `removed`, `retired`, `historical`, `former`, `legacy`).
  - `crates/core/src/{patches.rs, link.rs}` cite only `src/probe.c` (`apply_patches` / `read by src/probe.c`) without citing `crates/runtime::loader`.
- **Remediation:**
  1. Update active docstrings and error messages in `crates/runtime/src/` to reference the current Rust modules (or mark historical mentions explicitly as deleted/retired).
  2. Update `crates/core/src/patches.rs` and `crates/core/src/link.rs` to reference `crates/runtime::loader` alongside or in place of `src/probe.c`.

---

## 2. Check IDs & Finding Codes

| Check ID | Issues | Finding Codes | Description |
| --- | --- | --- | --- |
| `split_errno_tls_and_freebsd_mapping_953` | `#953` | `missing_runtime_errno_targets_953`, `split_file_guest_errno_tls_953`, `triplicated_freebsd_errno_tables_953` | Verifies unified `ERRNO` TLS slot and shared `crate::errno` FreeBSD / `0x8002_0000` mapping across `kernel.rs`, `file.rs`, `file/guest.rs`, and `sync.rs`. |
| `pad_unsafe_blocks_safety_comments_829` | `#829` | `missing_pad_safety_targets_829`, `undocumented_unsafe_in_pad_hooks_829`, `undocumented_unsafe_in_pad_u2sniper_829` | Verifies every `unsafe {` block in `crates/runtime/src/pad/hooks.rs` and `crates/runtime/src/pad/u2sniper.rs` carries a `// SAFETY:` comment. |
| `std_os_portability_boundary_827` | `#827` | `missing_std_os_targets_827`, `unrouted_std_os_in_runtime_file_or_trophy_827`, `undocumented_recomp_guard_std_os_827` | Verifies `std::os::*` is not used directly in `file.rs` or `trophy.rs` and that any use in `crates/recomp/src/guard.rs` carries an explicit portability exception comment. |
| `stale_script_c_and_probe_loader_refs_830_824` | `#830`, `#824` | `missing_docstring_targets_830_824`, `stale_deleted_script_or_c_ref_in_runtime_830`, `core_patches_or_link_omits_runtime_loader_824` | Verifies runtime docstrings do not cite deleted scripts/C files without a historical qualifier and that `patches.rs` / `link.rs` cite `crates/runtime::loader` whenever citing `src/probe.c`. |

---

## 3. CLI Usage

```bash
# Report mode (exits 0 even when findings are present)
python3 tools/check_runtime_errno_safety_and_portability.py --root . --json

# Strict CI gate (exits 1 if any finding is reported)
python3 tools/check_runtime_errno_safety_and_portability.py --root . --strict

# Unit tests (in-process, pure Python 3 stdlib)
python3 -m unittest tests/test_wave51_runtime_errno_safety_and_portability.py
```
