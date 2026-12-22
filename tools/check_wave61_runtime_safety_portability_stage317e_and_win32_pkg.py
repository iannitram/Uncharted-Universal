# Teaching guide — What it does: Audits Wave 61 Wave 2 invariants (#829, #827, #619, #877, #911, #639, #641).
# How it fits: Pure-stdlib CLI drift checker invoked in Wave Train 31 CI and by its unittest suite.
# What to read next: tests/test_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py and docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md
#
# License: GPL-2.0-only
"""Audit Wave 61 Wave 2 runtime safety, portability, Stage 3.17e, and Win32 packaging invariants."""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (829, 827, 619, 877, 911, 639, 641)

GAMEPLAY_PATCHES: tuple[str, ...] = (
    "patch_collection_skip",
    "patch_eop_tick_wait",
    "patch_job_sleep",
    "patch_null_binding_handler",
    "patch_job_lock_wait",
    "patch_u1_sticky",
    "patch_job_descriptor_guard",
)

STAGE_317E_RETIRED_FILES: tuple[str, ...] = (
    "src/runtime_memory.c",
    "src/runtime_memory.h",
    "src/runtime_fiber.c",
    "src/runtime_fiber.h",
    "src/runtime_thread.c",
    "src/runtime_thread.h",
    "src/cpu_patch.c",
    "src/cpu_patch.h",
    "src/red_zone.c",
    "src/red_zone.h",
    "src/runtime_benchmark.c",
    "src/compat_win.c",
)

PROBE_RETIRED_FILES: tuple[str, ...] = (
    "src/probe.c",
    "tools/gpu_capabilities.c",
    "src/" + "import_names.inc",
)


@dataclass(frozen=True)
class Finding:
    """Single audit finding emitted by a Wave 61 Wave 2 issue check."""

    issue: int
    severity: str
    file: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "issue": self.issue,
            "severity": self.severity,
            "file": self.file,
            "message": self.message,
        }


def _read_text(root: Path, rel: str, issue: int, findings: list[Finding]) -> str | None:
    path = root / rel
    if not path.is_file():
        findings.append(
            Finding(
                issue=issue,
                severity="DRIFT",
                file=rel,
                message=f"missing required file: {rel}",
            )
        )
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _read_optional(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _skip_raw_string(text: str, start: int) -> int | None:
    """If text[start:] begins a Rust raw string r#*"..."#*, return end index."""
    n = len(text)
    i = start
    if i >= n or text[i] != "r":
        return None
    if i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_"):
        return None
    i += 1
    hashes = 0
    while i < n and text[i] == "#":
        hashes += 1
        i += 1
    if i >= n or text[i] != '"':
        return None
    closing = '"' + ("#" * hashes)
    end_idx = text.find(closing, i + 1)
    if end_idx < 0:
        return n
    return end_idx + len(closing)


def _skip_char_literal(text: str, start: int) -> int | None:
    """If text[start:] is a valid single-char literal ('x' or '\\n'), return end index.

    Returns None for Rust lifetimes such as 'a, 'static, or &'a mut T so they are
    never misparsed as unclosed single-quoted strings.
    """
    n = len(text)
    if start + 2 >= n or text[start] != "'":
        return None
    nxt = text[start + 1]
    if nxt == "\\":
        # Escaped char literal: '\n', '\'', '\\', '\x41', '\u{1234}'
        j = start + 2
        if j >= n:
            return None
        if text[j] == "x" and j + 3 < n and text[j + 3] == "'":
            return j + 4
        if text[j] == "u" and j + 1 < n and text[j + 1] == "{":
            close = text.find("}", j + 2)
            if close != -1 and close + 1 < n and text[close + 1] == "'":
                return close + 2
            return None
        if j + 1 < n and text[j + 1] == "'":
            return j + 2
        return None
    if text[start + 2] == "'":
        return start + 3
    return None


def _extract_braced_body(text: str, open_brace_idx: int) -> str:
    """Return the substring inside balanced {...} starting at open_brace_idx.

    Skips // line comments, /* ... */ block comments, "..." strings with \\ escapes,
    r#"..."# raw strings, and valid single-character literals ('x' or '\\n') without
    treating Rust lifetimes ('a, 'static, &'a mut T) as unclosed quotes.
    """
    n = len(text)
    if open_brace_idx < 0 or open_brace_idx >= n or text[open_brace_idx] != "{":
        raise ValueError(f"open_brace_idx {open_brace_idx} does not point to '{{'")

    depth = 1
    i = open_brace_idx + 1
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        if ch == "r":
            raw_end = _skip_raw_string(text, i)
            if raw_end is not None:
                i = raw_end
                continue
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            char_end = _skip_char_literal(text, i)
            if char_end is not None:
                i = char_end
                continue
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : i]
        i += 1
    return text[open_brace_idx + 1 :]


def _mask_non_code(text: str) -> str:
    """Replace comments and string/char literals with spaces, preserving newlines."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i + 1 < n:
                out.append("  ")
                i += 2
            continue
        if ch == "r":
            raw_end = _skip_raw_string(text, i)
            if raw_end is not None:
                for k in range(i, raw_end):
                    out.append("\n" if text[k] == "\n" else " ")
                i = raw_end
                continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\":
                    out.append(" ")
                    if i + 1 < n:
                        out.append("\n" if text[i + 1] == "\n" else " ")
                    i += 2
                    continue
                if text[i] == '"':
                    out.append(" ")
                    i += 1
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if ch == "'":
            char_end = _skip_char_literal(text, i)
            if char_end is not None:
                for k in range(i, char_end):
                    out.append("\n" if text[k] == "\n" else " ")
                i = char_end
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _has_preceding_safety_comment(text: str, block_start_idx: int) -> bool:
    """Return True if a // SAFETY: comment precedes block_start_idx without a code gap."""
    line_start = text.rfind("\n", 0, block_start_idx) + 1
    lines_before = text[:line_start].splitlines()
    for line in reversed(lines_before[-6:]):
        stripped = line.strip()
        if not stripped:
            break
        if re.search(r"//\s*SAFETY:", stripped):
            return True
        if stripped.startswith("//"):
            continue
        break
    # Also accept inline // SAFETY: on the same line before `unsafe {`
    prefix = text[line_start:block_start_idx]
    if re.search(r"//\s*SAFETY:", prefix):
        return True
    return False


def _has_inner_safety_comment(body: str) -> bool:
    """Return True if the first non-empty line inside unsafe { ... } starts with // SAFETY:."""
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        return bool(re.match(r"//\s*SAFETY:", stripped))
    return False


def check_issue_829(root: Path, findings: list[Finding]) -> None:
    """Verify every unsafe { block in pad hooks and u2sniper has a // SAFETY: comment."""
    targets = (
        "crates/runtime/src/pad/hooks.rs",
        "crates/runtime/src/pad/u2sniper.rs",
    )
    for rel in targets:
        text = _read_text(root, rel, 829, findings)
        if text is None:
            continue
        masked = _mask_non_code(text)
        for match in re.finditer(r"\bunsafe\s*\{", masked):
            brace_idx = masked.find("{", match.start())
            if brace_idx < 0:
                continue
            body = _extract_braced_body(text, brace_idx)
            line_no = text.count("\n", 0, match.start()) + 1
            if not _has_preceding_safety_comment(text, match.start()) and not _has_inner_safety_comment(body):
                findings.append(
                    Finding(
                        issue=829,
                        severity="DRIFT",
                        file=rel,
                        message=f"line {line_no}: unsafe block missing // SAFETY: justification comment",
                    )
                )


def _is_allowed_std_os_path(rel_posix: str) -> bool:
    if rel_posix == "crates/runtime/src/os.rs":
        return True
    parts = rel_posix.split("/")
    if "platform" in parts or "steam" in parts:
        return True
    if any(p.startswith("platform") for p in parts):
        return True
    return False


def check_issue_827(root: Path, findings: list[Finding]) -> None:
    """Ban std::os::* outside platform, steam, and crates/runtime/src/os.rs."""
    explicit_targets = (
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/tests.rs",
        "crates/runtime/src/trophy.rs",
        "crates/recomp/src/guard.rs",
    )
    seen: set[str] = set()
    for rel in explicit_targets:
        text = _read_text(root, rel, 827, findings)
        if text is None:
            continue
        seen.add(rel)
        masked = _mask_non_code(text)
        for match in re.finditer(r"\bstd::os::[A-Za-z0-9_:]+", masked):
            line_no = text.count("\n", 0, match.start()) + 1
            findings.append(
                Finding(
                    issue=827,
                    severity="DRIFT",
                    file=rel,
                    message=f"line {line_no}: forbidden {match.group(0)} outside platform/steam/os.rs boundary",
                )
            )

    crates_dir = root / "crates"
    if crates_dir.is_dir():
        for path in sorted(crates_dir.rglob("*.rs")):
            rel = path.relative_to(root).as_posix()
            if rel in seen or _is_allowed_std_os_path(rel):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            masked = _mask_non_code(text)
            for match in re.finditer(r"\bstd::os::[A-Za-z0-9_:]+", masked):
                line_no = text.count("\n", 0, match.start()) + 1
                findings.append(
                    Finding(
                        issue=827,
                        severity="DRIFT",
                        file=rel,
                        message=f"line {line_no}: forbidden {match.group(0)} outside platform/steam/os.rs boundary",
                    )
                )


def check_issue_619(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 3.17e C runtime files are retired and Rust owns benchmark/compat."""
    for rel in STAGE_317E_RETIRED_FILES:
        if (root / rel).is_file():
            findings.append(
                Finding(
                    issue=619,
                    severity="DRIFT",
                    file=rel,
                    message=f"retired Stage 3.17e C runtime file still present: {rel}",
                )
            )

    bench = _read_text(root, "crates/runtime/src/benchmark.rs", 619, findings)
    if bench is not None and "pub " not in bench:
        findings.append(
            Finding(
                issue=619,
                severity="DRIFT",
                file="crates/runtime/src/benchmark.rs",
                message="crates/runtime/src/benchmark.rs must expose public benchmark implementation",
            )
        )

    os_rs = _read_optional(root, "crates/runtime/src/os.rs") or ""
    fiber_rs = _read_optional(root, "crates/runtime/src/fiber.rs") or ""
    combined = os_rs + "\n" + fiber_rs
    if not (os_rs or fiber_rs):
        findings.append(
            Finding(
                issue=619,
                severity="DRIFT",
                file="crates/runtime/src/os.rs",
                message="missing crates/runtime/src/os.rs and fiber.rs for Windows compat ownership",
            )
        )
    else:
        for symbol in ("bb_setjmp", "bb_longjmp", "pread", "pwrite"):
            if symbol not in combined:
                findings.append(
                    Finding(
                        issue=619,
                        severity="DRIFT",
                        file="crates/runtime/src/os.rs",
                        message=f"missing Rust ownership of {symbol} in os.rs or fiber.rs",
                    )
                )


def check_issue_877(root: Path, findings: list[Finding]) -> None:
    """Verify Windows M20 boundary and _WIN32 cbindgen/header/test parity."""
    cmake = _read_text(root, "gpu/CMakeLists.txt", 877, findings)
    if cmake is not None and "uncharted_run_main.c" not in cmake:
        findings.append(
            Finding(
                issue=877,
                severity="DRIFT",
                file="gpu/CMakeLists.txt",
                message="gpu/CMakeLists.txt must document or gate uncharted_run_main.c boundary",
            )
        )

    cbindgen = _read_text(root, "crates/runtime/cbindgen.toml", 877, findings)
    if cbindgen is not None and not re.search(r'"target_os\s*=\s*windows"\s*=\s*"_WIN32"', cbindgen):
        findings.append(
            Finding(
                issue=877,
                severity="DRIFT",
                file="crates/runtime/cbindgen.toml",
                message='missing "target_os = windows" = "_WIN32" mapping in cbindgen.toml',
            )
        )

    header = _read_text(root, "crates/runtime/include/uncharted_runtime.h", 877, findings)
    if header is not None:
        if "#if defined(_WIN32)" not in header:
            findings.append(
                Finding(
                    issue=877,
                    severity="DRIFT",
                    file="crates/runtime/include/uncharted_runtime.h",
                    message="missing #if defined(_WIN32) block in uncharted_runtime.h",
                )
            )
        else:
            win_block = header.split("#if defined(_WIN32)", 1)[1].split("#endif", 1)[0]
            exports = re.findall(r"\b(?:bb_fiber|bb_thread|uncharted_fiber|uncharted_thread)_[A-Za-z0-9_]+\s*\(", win_block)
            if len(exports) < 16:
                findings.append(
                    Finding(
                        issue=877,
                        severity="DRIFT",
                        file="crates/runtime/include/uncharted_runtime.h",
                        message=f"expected at least 16 fiber/thread exports under #if defined(_WIN32), found {len(exports)}",
                    )
                )

    header_test = _read_text(root, "crates/runtime/tests/header.rs", 877, findings)
    if header_test is not None and "_WIN32" not in header_test:
        findings.append(
            Finding(
                issue=877,
                severity="DRIFT",
                file="crates/runtime/tests/header.rs",
                message="crates/runtime/tests/header.rs must assert _WIN32 export parity",
            )
        )


def check_issue_911(root: Path, findings: list[Finding]) -> None:
    """Verify bb-probe/gpu_capabilities retirement, host parity, and 7 gameplay patches."""
    for rel in PROBE_RETIRED_FILES:
        if (root / rel).is_file():
            findings.append(
                Finding(
                    issue=911,
                    severity="DRIFT",
                    file=rel,
                    message=f"legacy C probe/capability file still present: {rel}",
                )
            )

    runtime_corpus_parts: list[str] = []
    for rel in (
        "gpu/CMakeLists.txt",
        "crates/runtime/src/main.rs",
        "crates/runtime/src/os.rs",
        "crates/runtime/src/probe.rs",
        "crates/runtime/src/patches.rs",
        "crates/core/src/patches.rs",
    ):
        txt = _read_optional(root, rel)
        if txt is not None:
            runtime_corpus_parts.append(txt)

    if not runtime_corpus_parts:
        findings.append(
            Finding(
                issue=911,
                severity="DRIFT",
                file="crates/core/src/patches.rs",
                message="missing runtime/patch files needed to verify #911 parity",
            )
        )
        return

    corpus = "\n".join(runtime_corpus_parts)

    for marker in ("UNCHARTED_GPU_BUILD", "-no-pie", "mallopt"):
        if marker not in corpus:
            findings.append(
                Finding(
                    issue=911,
                    severity="DRIFT",
                    file="gpu/CMakeLists.txt",
                    message=f"missing Linux uncharted-run parity marker: {marker}",
                )
            )

    for marker in ("vectored_fault", "MiniDumpWriteDump", "16"):
        if marker not in corpus:
            findings.append(
                Finding(
                    issue=911,
                    severity="DRIFT",
                    file="crates/runtime/src/os.rs",
                    message=f"missing Windows host parity marker: {marker}",
                )
            )

    patches_text = (
        (_read_optional(root, "crates/core/src/patches.rs") or "")
        + "\n"
        + (_read_optional(root, "crates/runtime/src/patches.rs") or "")
    )
    for patch in GAMEPLAY_PATCHES:
        if patch not in patches_text:
            findings.append(
                Finding(
                    issue=911,
                    severity="DRIFT",
                    file="crates/core/src/patches.rs",
                    message=f"missing gameplay patch: {patch}",
                )
            )

    if "eop_matcher" not in patches_text and "test_eop_matcher" not in patches_text:
        findings.append(
            Finding(
                issue=911,
                severity="DRIFT",
                file="crates/core/src/patches.rs",
                message="missing Rust EOP matcher test coverage replacing tests/test_eop_matcher.c",
            )
        )


def check_issue_639(root: Path, findings: list[Finding]) -> None:
    """Verify Windows GPU runtime packaging stages out/uncharted-run.exe with DLL closure."""
    pkg = _read_text(root, "packaging/windows/package.sh", 639, findings)
    if pkg is not None:
        if "out/uncharted-run.exe" not in pkg:
            findings.append(
                Finding(
                    issue=639,
                    severity="DRIFT",
                    file="packaging/windows/package.sh",
                    message="package.sh must stage CLANG64 GPU-linked out/uncharted-run.exe",
                )
            )
        if "bin/uncharted-run.exe" not in pkg:
            findings.append(
                Finding(
                    issue=639,
                    severity="DRIFT",
                    file="packaging/windows/package.sh",
                    message="package.sh must place runtime at bin/uncharted-run.exe",
                )
            )
        if re.search(r"cp\s+[^\n]*target/release/uncharted-run\.exe\s+[^\n]*bin/uncharted-run\.exe", pkg):
            findings.append(
                Finding(
                    issue=639,
                    severity="DRIFT",
                    file="packaging/windows/package.sh",
                    message="package.sh stages 2 MB stub target/release/uncharted-run.exe into bin/uncharted-run.exe",
                )
            )
        if "ldd" not in pkg:
            findings.append(
                Finding(
                    issue=639,
                    severity="DRIFT",
                    file="packaging/windows/package.sh",
                    message="package.sh must run ldd DLL closure scanning on bin/uncharted-run.exe",
                )
            )
        if "vulkan-1.dll" not in pkg and "--probe" not in pkg:
            findings.append(
                Finding(
                    issue=639,
                    severity="DRIFT",
                    file="packaging/windows/package.sh",
                    message="package.sh must check vulkan-1.dll or --probe GPU capability",
                )
            )

    cmds = _read_text(root, "crates/cli/src/commands.rs", 639, findings)
    if cmds is not None and "resolve_runtime" not in cmds:
        findings.append(
            Finding(
                issue=639,
                severity="DRIFT",
                file="crates/cli/src/commands.rs",
                message="crates/cli/src/commands.rs must define resolve_runtime aligned with bin/uncharted-run.exe",
            )
        )


def check_issue_641(root: Path, findings: list[Finding]) -> None:
    """Verify Windows Rust target-triple parity (--target x86_64-pc-windows-gnullvm)."""
    target_flag = "--target x86_64-pc-windows-gnullvm"
    for rel in ("packaging/windows/package.sh", "packaging/rust_faces.sh"):
        text = _read_text(root, rel, 641, findings)
        if text is None:
            continue
        if target_flag not in text:
            findings.append(
                Finding(
                    issue=641,
                    severity="DRIFT",
                    file=rel,
                    message=f"missing {target_flag} in {rel}",
                )
            )
        if "x86_64-pc-windows-msvc" in text:
            findings.append(
                Finding(
                    issue=641,
                    severity="DRIFT",
                    file=rel,
                    message=f"unexpected x86_64-pc-windows-msvc fallback in {rel}",
                )
            )

    licences = _read_text(root, "packaging/windows/rust_licences.py", 641, findings)
    if licences is not None and "x86_64-pc-windows-gnullvm" not in licences:
        findings.append(
            Finding(
                issue=641,
                severity="DRIFT",
                file="packaging/windows/rust_licences.py",
                message="rust_licences.py must handle x86_64-pc-windows-gnullvm target triple",
            )
        )


CHECKS = {
    829: check_issue_829,
    827: check_issue_827,
    619: check_issue_619,
    877: check_issue_877,
    911: check_issue_911,
    639: check_issue_639,
    641: check_issue_641,
}


def audit_repo(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    """Run selected Wave 61 Wave 2 checks against repo_root and return findings."""
    selected = tuple(ISSUES if issues is None else issues)
    findings: list[Finding] = []
    for issue in selected:
        fn = CHECKS.get(issue)
        if fn is None:
            raise ValueError(f"unsupported issue number: {issue}")
        fn(repo_root, findings)
    return findings


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    parsed: list[int] = []
    for token in raw.split(","):
        tok = token.strip().lstrip("#")
        if not tok:
            continue
        parsed.append(int(tok))
    return tuple(parsed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 61 Wave 2 invariants.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--issues", type=str, default=None, help="Comma-separated issue numbers")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero when findings exist")
    args = parser.parse_args(argv)

    findings = audit_repo(args.repo_root, _parse_issues(args.issues))
    if args.json:
        print(json.dumps({"findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"[#{f.issue}] {f.severity} {f.file}: {f.message}")
        if not findings:
            print("Wave 61 Wave 2 audit: clean (0 findings).")

    if args.strict and findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
