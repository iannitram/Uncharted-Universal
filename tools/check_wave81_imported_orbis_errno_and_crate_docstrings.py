# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 81 errno unification (#953), docstring cleanup (#823, #828, #830), and invariants (#827, #824, #959).
# How it fits: Executed locally or in CI; tested by tests/test_wave81_imported_orbis_errno_and_crate_docstrings.py.
# What to read next: crates/runtime/src/errno.rs and crates/runtime/src/lib.rs.
"""Wave 81 repository invariant checker for Uncharted-Universal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

WAVE = 81
ISSUES = (953, 823, 828, 830, 827, 824, 959)

REQUIRED_ERRNO_CONSTANTS = (
    "EPERM = 1",
    "ENOENT = 2",
    "ESRCH = 3",
    "EINTR = 4",
    "EIO = 5",
    "EBADF = 9",
    "EDEADLK = 11",
    "ENOMEM = 12",
    "EACCES = 13",
    "EFAULT = 14",
    "EBUSY = 16",
    "EEXIST = 17",
    "EXDEV = 18",
    "ENODEV = 19",
    "ENOTDIR = 20",
    "EISDIR = 21",
    "EINVAL = 22",
    "ENFILE = 23",
    "EMFILE = 24",
    "ENOSPC = 28",
    "ESPIPE = 29",
    "EROFS = 30",
    "EAGAIN = 35",
    "ETIMEDOUT = 60",
    "ENAMETOOLONG = 63",
    "ENOTEMPTY = 66",
    "ENOSYS = 78",
    "ECANCELED = 85",
)


def _read_text(root: Path, rel_path: str, errors: list[str]) -> str | None:
    target = root / rel_path
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"missing_or_unreadable:{rel_path}:{exc}")
        return None


def _check_errno_module(root: Path, errors: list[str]) -> None:
    rel = "crates/runtime/src/errno.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    if not text.startswith("// SPDX-License-Identifier: GPL-2.0-only\n"):
        errors.append(f"{rel}:missing_spdx_header")
    if "Teaching guide" not in text:
        errors.append(f"{rel}:missing_teaching_guide")
    for entry in REQUIRED_ERRNO_CONSTANTS:
        name, value = (part.strip() for part in entry.split("="))
        needle = f"pub(crate) const {name}: u32 = {value};"
        if needle not in text:
            errors.append(f"{rel}:missing_constant:{name}")
    for snippet, tag in (
        ("pub(crate) const ORBIS_KERNEL_ERROR_BASE: u32 = 0x8002_0000;", "missing_orbis_base"),
        ("pub(crate) const fn orbis(errno: u32) -> i32", "missing_orbis_fn"),
        ("pub(crate) const fn orbis_i64(errno: i32) -> i64", "missing_orbis_i64_fn"),
        ("pub(crate) fn errno_slot() -> *mut i32", "missing_errno_slot"),
        ("pub(crate) fn set_guest_errno(value: i32)", "missing_set_guest_errno"),
        ("pub(crate) fn get_guest_errno() -> i32", "missing_get_guest_errno"),
        ("static GUEST_ERRNO: std::cell::Cell<i32>", "missing_guest_errno_tls"),
        ("fn runtime_errno() -> *mut i32;", "missing_runtime_errno_extern"),
        ("// SAFETY:", "missing_safety_comment"),
        ("#[cfg(test)]", "missing_unit_tests"),
    ):
        if snippet not in text:
            errors.append(f"{rel}:{tag}")


def _check_runtime_lib(root: Path, errors: list[str]) -> None:
    rel = "crates/runtime/src/lib.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    if "/// cbindgen:ignore\npub(crate) mod errno;" not in text:
        errors.append(f"{rel}:missing_cbindgen_ignore_errno_mod")
    for stale in ("are still pending", "has no game loader yet"):
        if stale in text:
            errors.append(f"{rel}:stale_doc:{stale}")
    for required in ("savedata` (3.06)", "fiber` and `thread` (3.13)", "loader` (3.16"):
        if required not in text:
            errors.append(f"{rel}:missing_updated_doc:{required}")


def _check_file_guest(root: Path, errors: list[str]) -> None:
    rel = "crates/runtime/src/file/guest.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    for required, tag in (
        ("crate::errno::orbis_i64(e)", "missing_orbis_i64_delegation"),
        ("crate::errno::set_guest_errno(value)", "missing_set_errno_delegation"),
        ("crate::errno::get_guest_errno()", "missing_get_errno_delegation"),
        ("crates/runtime/src/thread.rs", "missing_thread_rs_doc"),
        ("crate::errno::errno_slot", "missing_errno_slot_doc"),
    ):
        if required not in text:
            errors.append(f"{rel}:{tag}")
    for forbidden, tag in (
        ("static ERRNO:", "duplicate_errno_tls"),
        ("runtime_thread.c", "stale_runtime_thread_c"),
    ):
        if forbidden in text:
            errors.append(f"{rel}:{tag}")


def _check_sync(root: Path, errors: list[str]) -> None:
    rel = "crates/runtime/src/sync.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    if "pub(crate) use crate::errno::{" not in text:
        errors.append(f"{rel}:missing_errno_reexport")
    if "crate::errno::orbis(errno)" not in text:
        errors.append(f"{rel}:missing_orbis_delegation")
    for os_mod in ("std::os::unix", "std::os::windows"):
        if os_mod in text:
            errors.append(f"{rel}:unexpected_os_import:{os_mod}")


def _check_time(root: Path, errors: list[str]) -> None:
    rel = "crates/runtime/src/time.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    for stale in ("src/compat_win.c", "the guest errno path is not implemented yet"):
        if stale in text:
            errors.append(f"{rel}:stale_doc:{stale}")
    for required in ("crates/runtime/src/os.rs", "crate::errno::errno_slot()"):
        if required not in text:
            errors.append(f"{rel}:missing_updated_doc:{required}")
    for os_mod in ("std::os::unix", "std::os::windows"):
        if os_mod in text:
            errors.append(f"{rel}:unexpected_os_import:{os_mod}")


def _check_launch(root: Path, errors: list[str]) -> None:
    rel = "crates/core/src/launch.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    for stale in ("calls the second trait `Game`", "Replaces `main` of `run.py`", "runtime_services.c"):
        if stale in text:
            errors.append(f"{rel}:stale_doc:{stale}")
    for required in ("`Relay` and `Runner`", "crates/core::launch", "crates/runtime::services"):
        if required not in text:
            errors.append(f"{rel}:missing_updated_doc:{required}")


def _check_cli_main(root: Path, errors: list[str]) -> None:
    rel = "crates/cli/src/main.rs"
    text = _read_text(root, rel, errors)
    if text is None:
        return
    if "uncharted-universal playtest     <route.json> [-- <runtime arguments>]" not in text:
        errors.append(f"{rel}:missing_playtest_usage")
    if "Replaces the command line of `run.py`" in text:
        errors.append(f"{rel}:stale_run_py_doc")


def _check_standing_invariants(root: Path, errors: list[str]) -> None:
    services_text = _read_text(root, "crates/runtime/src/services.rs", errors)
    if services_text is not None:
        for sym in ("playgo_chunk_count", "savedata"):
            if sym not in services_text:
                errors.append(f"crates/runtime/src/services.rs:missing_959_invariant:{sym}")

    os_text = _read_text(root, "crates/runtime/src/os.rs", errors)
    if os_text is not None and not os_text.strip():
        errors.append("crates/runtime/src/os.rs:empty_file")

    for rel in ("crates/core/src/patches.rs", "crates/core/src/link.rs"):
        text = _read_text(root, rel, errors)
        if text is not None and "crates/runtime" not in text:
            errors.append(f"{rel}:missing_824_runtime_reference")


def _check_doc(root: Path, errors: list[str]) -> None:
    rel = "docs/wave81-imported-orbis-errno-shadps4-triage-and-bbrecomp-plan.md"
    target = root / rel
    try:
        raw = target.read_bytes()
    except OSError as exc:
        errors.append(f"missing_or_unreadable:{rel}:{exc}")
        return
    if len(raw) > 4500:
        errors.append(f"{rel}:exceeds_4500_bytes:{len(raw)}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"{rel}:invalid_utf8:{exc}")
        return
    for wave_label in ("Wave 6", "Wave 7", "Wave 8", "Wave 9", "Wave 10"):
        if wave_label not in text:
            errors.append(f"{rel}:missing_section:{wave_label}")


def audit_repo(root: Path | str) -> dict[str, object]:
    """Run all Wave 81 checks against `root` and return a structured result dictionary."""
    base = Path(root)
    errors: list[str] = []
    _check_errno_module(base, errors)
    _check_runtime_lib(base, errors)
    _check_file_guest(base, errors)
    _check_sync(base, errors)
    _check_time(base, errors)
    _check_launch(base, errors)
    _check_cli_main(base, errors)
    _check_standing_invariants(base, errors)
    _check_doc(base, errors)
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": len(errors) == 0,
        "errors": errors,
    }


def run_audit(root: Path | str) -> dict[str, object]:
    """Alias for `audit_repo`."""
    return audit_repo(root)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 81 Orbis errno and crate docstrings.")
    parser.add_argument("pos_root", nargs="?", default=None)
    parser.add_argument("--root", "--repo-root", dest="opt_root", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    ns = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    root = Path(ns.opt_root or ns.pos_root or ".")
    result = audit_repo(root)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
