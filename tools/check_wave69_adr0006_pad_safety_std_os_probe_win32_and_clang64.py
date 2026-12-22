# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 69 Wave 3 contracts for peer docs, safety, portability, and Win32.
# How it fits: Pure stdlib checker invoked locally or in CI with --root and optional --json output.
# What to read next: tests/test_wave69_adr0006_pad_safety_std_os_probe_win32_and_clang64.py for fixtures.

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys

AGNOSTIC_RUNTIME_FILES = (
    "crates/runtime/src/abi.rs",
    "crates/runtime/src/audio.rs",
    "crates/runtime/src/ajm.rs",
    "crates/runtime/src/display.rs",
    "crates/runtime/src/fiber.rs",
    "crates/runtime/src/kernel.rs",
    "crates/runtime/src/rtc.rs",
    "crates/runtime/src/services.rs",
    "crates/runtime/src/sync.rs",
    "crates/runtime/src/time.rs",
)
TRACKED_UNIX_FILES = ("crates/runtime/src/file.rs", "crates/runtime/src/trophy.rs")
CLANG64_FILES = ("msys2-env.sh", "packaging/windows/README.md", "build.sh", "gpu/CMakeLists.txt")
UNSAFE_BLOCK_RE = re.compile(r"\bunsafe\s*\{")
TRANSMUTE_UB_RE = re.compile(r"transmute::<\s*usize\s*,\s*&mut")


@dataclass(frozen=True)
class Finding:
    issue: str
    severity: str
    path: str
    message: str


def _read_text(root: Path, rel_path: str) -> str | None:
    target = root / rel_path
    return target.read_text(encoding="utf-8", errors="replace") if target.is_file() else None


def _add(out: list[Finding], issue: str, severity: str, path: str, message: str) -> None:
    out.append(Finding(issue=issue, severity=severity, path=path, message=message))


def _check_834_adr0006_peer_docs(root: Path, out: list[Finding]) -> None:
    specs = (
        ("docs/apple/metal-peers.md", ("lumen", "metal")),
        ("docs/apple/peer-findings-2026-11.md", ("metal", "peer")),
    )
    for rel, reqs in specs:
        text = _read_text(root, rel)
        if text is None:
            _add(out, "#834", "error", rel, "Missing ADR 0006 Apple Metal peer doc.")
            continue
        low = text.lower()
        if any(tok not in low for tok in reqs):
            _add(out, "#834", "error", rel, f"Peer doc must mention '{reqs[0]}' and '{reqs[1]}'.")
        if "read-only" not in low and "license" not in low:
            _add(out, "#834", "error", rel, "Peer doc must note read-only license hygiene.")


def _check_829_pad_safety(root: Path, out: list[Finding]) -> None:
    for rel in ("crates/runtime/src/pad/hooks.rs", "crates/runtime/src/pad/u2sniper.rs"):
        text = _read_text(root, rel)
        if text is None or not text.strip():
            _add(out, "#829", "error", rel, "Missing or empty pad safety target file.")
            continue
        if "UNSAFE_NO_SAFETY_MARKER" in text:
            _add(out, "#829", "error", rel, "Found UNSAFE_NO_SAFETY_MARKER sentinel.")
        if TRANSMUTE_UB_RE.search(text):
            _add(out, "#829", "error", rel, "Forbidden raw transmute::<usize, &mut> pattern.")
        safety_n = text.count("// SAFETY:")
        unsafe_n = len(UNSAFE_BLOCK_RE.findall(text))
        if safety_n == 0:
            _add(out, "#829", "error", rel, "File must contain at least one '// SAFETY:' comment.")
        elif unsafe_n > safety_n:
            _add(out, "#829", "info", rel, f"Tracked delta: {unsafe_n - safety_n} unannotated unsafe block(s).")


def _has_unguarded_unix_import(text: str) -> bool:
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        cur = line.strip()
        if "use std::os::unix::" not in cur:
            continue
        prev = lines[idx - 1].strip() if idx > 0 else ""
        prev2 = lines[idx - 2].strip() if idx > 1 else ""
        if "cfg(unix)" not in prev and "cfg(unix)" not in prev2 and "cfg(unix)" not in cur:
            return True
    return False


def _check_827_std_os_routing(root: Path, out: list[Finding]) -> None:
    shim = "crates/runtime/src/os.rs"
    stext = _read_text(root, shim)
    if stext is None or not stext.strip():
        _add(out, "#827", "error", shim, "Missing or empty central host OS shim module.")
    for rel in AGNOSTIC_RUNTIME_FILES:
        text = _read_text(root, rel)
        if text is None:
            continue
        if "std::os::windows" in text:
            _add(out, "#827", "error", rel, "Agnostic module must not import std::os::windows.")
        if _has_unguarded_unix_import(text):
            _add(out, "#827", "error", rel, "Agnostic module has unguarded std::os::unix import.")
    for rel in TRACKED_UNIX_FILES:
        text = _read_text(root, rel)
        if text is None:
            continue
        if _has_unguarded_unix_import(text):
            _add(out, "#827", "error", rel, "Tracked Unix module has unguarded std::os::unix import.")
        elif "OsStrExt" in text and "cfg(unix)" in text:
            _add(out, "#827", "info", rel, "Tracked #[cfg(unix)] OsStrExt usage present.")


def _check_619_stage317e_c_retirement(root: Path, out: list[Finding]) -> None:
    src_dir = root / "src"
    if not src_dir.is_dir():
        _add(out, "#619", "error", "src", "Missing src/ directory.")
    else:
        c_files = sorted(p.relative_to(root).as_posix() for p in src_dir.glob("*.c"))
        if "src/probe.c" not in c_files:
            _add(out, "#619", "error", "src/probe.c", "Expected src/probe.c to exist.")
        for rel_c in c_files:
            if rel_c != "src/probe.c":
                _add(out, "#619", "error", rel_c, "Only src/probe.c is permitted under src/.")
    for rel_rs in ("crates/runtime/src/loader/entry.rs", "crates/runtime/src/loader/cli.rs"):
        text = _read_text(root, rel_rs)
        if text is None or not text.strip():
            _add(out, "#619", "error", rel_rs, "Missing or empty uncharted-run loader module.")


def _check_877_win32_entry_and_cbindgen(root: Path, out: list[Finding]) -> None:
    entry_c = "crates/runtime/c/uncharted_run_main.c"
    etext = _read_text(root, entry_c)
    if etext is None:
        _add(out, "#877", "error", entry_c, "Missing uncharted_run_main.c entry shim.")
    elif "uncharted_run" not in etext:
        _add(out, "#877", "error", entry_c, "Entry shim must reference 'uncharted_run'.")
    cb = "crates/runtime/cbindgen.toml"
    ctext = _read_text(root, cb)
    if ctext is None:
        _add(out, "#877", "error", cb, "Missing crates/runtime/cbindgen.toml.")
    else:
        if "_WIN32" not in ctext and "[defines]" not in ctext:
            _add(out, "#877", "error", cb, "cbindgen.toml must define '_WIN32' or '[defines]'.")
        if "exclude" not in ctext:
            _add(out, "#877", "error", cb, "cbindgen.toml must exclude internal bench/time symbols.")


def _check_911_guest_patches(root: Path, out: list[Finding]) -> None:
    probe = _read_text(root, "src/probe.c")
    if probe is None or not probe.strip():
        _add(out, "#911", "error", "src/probe.c", "Missing or empty src/probe.c.")
    p_rel = "crates/runtime/src/loader/patches.rs"
    ptext = _read_text(root, p_rel)
    if ptext is None or not ptext.strip():
        _add(out, "#911", "error", p_rel, "Missing or empty loader patches.rs.")
    elif "BBPATCH2" not in ptext:
        _add(out, "#911", "error", p_rel, "patches.rs must carry 'BBPATCH2' marker.")
    gp_rel = "crates/runtime/src/loader/game_patches.rs"
    gptext = _read_text(root, gp_rel)
    if gptext is None or not gptext.strip():
        _add(out, "#911", "error", gp_rel, "Missing or empty loader game_patches.rs.")


CLANG64_REQS = (
    ("msys2-env.sh", ("CLANG64",)),
    ("packaging/windows/README.md", ("CLANG64", "x86_64-pc-windows-gnullvm")),
    ("build.sh", ("CLANG64", "x86_64-pc-windows-gnullvm")),
    ("gpu/CMakeLists.txt", ("x86_64-pc-windows-gnullvm",)),
)


def _check_639_clang64_toolchain(root: Path, out: list[Finding]) -> None:
    for rel, reqs in CLANG64_REQS:
        text = _read_text(root, rel)
        if text is None:
            _add(out, "#639", "error", rel, "Missing Windows CLANG64 toolchain file.")
            continue
        for tok in reqs:
            if tok not in text:
                _add(out, "#639", "error", rel, f"{rel} must reference {tok}.")


def audit_repo(root: Path) -> list[Finding]:
    """Run all Wave 69 Wave 3 contract checks against the given repository root.

    Executes seven domain checks (#834 ADR 0006 peer docs, #829 pad unsafe/SAFETY
    hygiene, #827 std::os portability routing, #619 Stage 3.17e C runtime retirement,
    #877 Win32 entry shim and cbindgen target guards, #911 BBPATCH2 guest patch
    parity, and #639 MSYS2 CLANG64 toolchain contract). Returns an ordered list of
    immutable Finding records where severity=='error' drives a non-zero exit code.
    """
    repo_root = Path(root)
    out: list[Finding] = []
    _check_834_adr0006_peer_docs(repo_root, out)
    _check_829_pad_safety(repo_root, out)
    _check_827_std_os_routing(repo_root, out)
    _check_619_stage317e_c_retirement(repo_root, out)
    _check_877_win32_entry_and_cbindgen(repo_root, out)
    _check_911_guest_patches(repo_root, out)
    _check_639_clang64_toolchain(repo_root, out)
    return out


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Wave 69 Wave 3 auditing.

    Accepts --root (repository path, default '.') and --json (structured JSON output).
    Returns 1 if and only if at least one finding has severity == 'error', else 0.
    """
    parser = argparse.ArgumentParser(description="Wave 69 Wave 3 repository auditor.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")
    parser.add_argument("--json", action="store_true", help="Emit findings as JSON.")
    args = parser.parse_args(argv)
    findings = audit_repo(args.root)
    if args.json:
        sys.stdout.write(json.dumps([asdict(item) for item in findings], indent=2) + "\n")
    else:
        for item in findings:
            sys.stdout.write(f"[{item.severity}] {item.issue} {item.path}: {item.message}\n")
        if not findings:
            sys.stdout.write("Wave 69 Wave 3 audit passed with 0 findings.\n")
    return 1 if any(item.severity == "error" for item in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
