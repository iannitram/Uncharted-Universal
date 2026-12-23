# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 77 (Wave 8) invariants for Metal peer docs, pad safety markers, platform-agnostic runtime modules, single C probe, Win32 entry, patch header, and CLANG64 toolchain.
# How it fits: Runs as a read-only CLI checker matching the shared Wave 77 report contract across 7 tracked issues.
# What to read next: tests/test_wave77_adr0006_pad_safety_std_os_probe_win32_and_clang64.py and docs/wave77-m18-relay-apple-recomp-safety-stage317e-and-win32-plan.md.
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

WAVE = 77
ISSUES: tuple[int, ...] = (834, 829, 827, 619, 877, 911, 639)

PAD_FILES: tuple[str, ...] = ("crates/runtime/src/pad/hooks.rs", "crates/runtime/src/pad/u2sniper.rs")
UNSAFE_TRANSMUTE_RE = re.compile(r"transmute::<\s*usize\s*,\s*&mut")
AGNOSTIC_MODULES: tuple[str, ...] = tuple(
    f"crates/runtime/src/{n}.rs" for n in ("abi", "audio", "ajm", "display", "fiber", "kernel", "rtc", "services", "sync", "time")
)
FORBIDDEN_STD_OS: tuple[str, ...] = ("std::os::windows", "std::os::unix")


def _add(findings: list[dict[str, Any]], issue: int, severity: str, rel_path: str, msg: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": rel_path, "message": msg})


def _read_text(root: Path, rel: str, issue: int, findings: list[dict[str, Any]]) -> str | None:
    p = root / rel
    if not p.exists():
        _add(findings, issue, "error", rel, "missing required file")
        return None
    if not p.is_file():
        _add(findings, issue, "error", rel, "expected a regular file")
        return None
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"failed to read file: {exc}")
        return None


def _require_nonempty(root: Path, rel: str, issue: int, findings: list[dict[str, Any]]) -> str | None:
    text = _read_text(root, rel, issue, findings)
    if text is not None and not text.strip():
        _add(findings, issue, "error", rel, "file must be non-empty")
        return None
    return text


def _require_tokens(text: str | None, rel: str, issue: int, tokens: tuple[str, ...], findings: list[dict[str, Any]], ci: bool = False) -> None:
    if text is None:
        return
    hay = text.lower() if ci else text
    for tok in tokens:
        if (tok.lower() if ci else tok) not in hay:
            _add(findings, issue, "error", rel, f"missing required token: {tok}")


def _check_834(root: Path, findings: list[dict[str, Any]]) -> None:
    p1 = "docs/apple/metal-peers.md"
    _require_tokens(_read_text(root, p1, 834, findings), p1, 834, ("lumen", "metal"), findings, ci=True)
    p2 = "docs/apple/peer-findings-2026-11.md"
    _require_tokens(_read_text(root, p2, 834, findings), p2, 834, ("metal", "peer"), findings, ci=True)


def _check_829(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel in PAD_FILES:
        text = _read_text(root, rel, 829, findings)
        if text is None:
            continue
        _require_tokens(text, rel, 829, ("// SAFETY:",), findings)
        if UNSAFE_TRANSMUTE_RE.search(text):
            _add(findings, 829, "error", rel, "forbidden raw usize-to-mut-ref transmute detected")
        if "UNSAFE_NO_SAFETY_MARKER" in text:
            _add(findings, 829, "error", rel, "forbidden UNSAFE_NO_SAFETY_MARKER token present")


def _check_827(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_nonempty(root, "crates/runtime/src/os.rs", 827, findings)
    for rel in AGNOSTIC_MODULES:
        text = _require_nonempty(root, rel, 827, findings)
        if text is None:
            continue
        for tok in FORBIDDEN_STD_OS:
            if tok in text:
                _add(findings, 827, "error", rel, f"forbidden platform-specific import: {tok}")


def _check_619(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_nonempty(root, "src/probe.c", 619, findings)
    src_dir = root / "src"
    if src_dir.is_dir():
        c_files = sorted(p.name for p in src_dir.glob("*.c") if p.is_file())
        if c_files != ["probe.c"]:
            extra = [n for n in c_files if n != "probe.c"]
            if extra:
                _add(findings, 619, "error", "src", f"unexpected extra C files in src/: {', '.join(extra)}")
    for rel in ("crates/runtime/src/loader/entry.rs", "crates/runtime/src/loader/cli.rs"):
        _require_nonempty(root, rel, 619, findings)


def _check_877(root: Path, findings: list[dict[str, Any]]) -> None:
    m = "crates/runtime/c/uncharted_run_main.c"
    _require_tokens(_read_text(root, m, 877, findings), m, 877, ("uncharted_run",), findings)
    c = "crates/runtime/cbindgen.toml"
    _require_tokens(_read_text(root, c, 877, findings), c, 877, ("_WIN32", "exclude"), findings)


def _check_911(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_nonempty(root, "src/probe.c", 911, findings)
    _require_nonempty(root, "crates/runtime/src/loader/game_patches.rs", 911, findings)
    p = "crates/runtime/src/loader/patches.rs"
    _require_tokens(_read_text(root, p, 911, findings), p, 911, ("BBPATCH2",), findings)


def _check_639(root: Path, findings: list[dict[str, Any]]) -> None:
    env = "msys2-env.sh"
    _require_tokens(_read_text(root, env, 639, findings), env, 639, ("CLANG64",), findings)
    for rel in ("packaging/windows/README.md", "build.sh"):
        _require_tokens(_read_text(root, rel, 639, findings), rel, 639, ("CLANG64", "x86_64-pc-windows-gnullvm"), findings)
    _require_nonempty(root, "gpu/CMakeLists.txt", 639, findings)


def audit_repo(root: Path) -> dict[str, Any]:
    r = Path(root)
    findings: list[dict[str, Any]] = []
    for fn in (_check_834, _check_829, _check_827, _check_619, _check_877, _check_911, _check_639):
        fn(r, findings)
    err_n = sum(1 for f in findings if f["severity"] == "error")
    warn_n = sum(1 for f in findings if f["severity"] == "warning")
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": err_n,
        "warning_count": warn_n,
        "ok": err_n == 0,
        "clean": len(findings) == 0,
        "by_issue": {str(i): sum(1 for f in findings if f["issue"] == i) for i in ISSUES},
        "findings": findings,
    }


run_audit = audit_repo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit Wave 77 (Wave 8) invariants.")
    ap.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path("."))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Wave {report['wave']} audit: {'OK' if report['ok'] else 'FAIL'} ({report['error_count']} errors, {report['warning_count']} warnings)")
        for f in report["findings"]:
            print(f"  [#{f['issue']}][{f['severity']}] {f['path']}: {f['message']}")
    return 1 if report["error_count"] > 0 or (args.strict and not report["clean"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
