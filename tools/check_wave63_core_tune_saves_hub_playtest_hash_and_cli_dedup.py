# Teaching guide — What it does: Read-only auditor for Wave 63 Wave 5 issues (#943, #941, #942, #937, #933, #931, #925).
# How it fits: Verifies core/CLI/app deduplication across tune, saves, hub pairing, playtest pad tokens, hashing/hex, patch loading, and setup lifecycles.
# What to read next: tests/test_wave63_core_tune_saves_hub_playtest_hash_and_cli_dedup.py and docs/wave63-handheld-acceptance-android-msys2-and-core-cli-dedup-plan.md.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Callable, Iterable, Sequence

ISSUES: tuple[int, ...] = (943, 941, 942, 937, 933, 931, 925)

TITLE_ID_RE = re.compile("CU" + "SA" + r"\d{5}")
LEGACY_DUMP_ROOT_RE = re.compile("dvdroot_" + "ps4", re.IGNORECASE)
FORBIDDEN_LICENSE_RE = re.compile(
    r"(?:" + "GPL-" + "3.0" + "|" + "GPL" + "v3" + "|" + "AG" + "PL" + r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    code: str
    path: str
    message: str


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _strip_rust_or_cpp_comments_and_strings(text: str) -> str:
    """Return text with comments and string/char literals blanked, keeping Rust lifetimes intact."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                out.append("\n" if text[i] == "\n" else " ")
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            # Rust lifetime guard: 'a, 'static, &'a mut T have no closing quote after 1 char or escape.
            if i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    out.append(" " * (j - i + 1))
                    i = j + 1
                    continue
            elif i + 2 < n and text[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            out.append("'")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_brace_body(text: str, start_brace_idx: int) -> str | None:
    """Extract content inside balanced { ... } using a Rust-lifetime-safe scanner."""
    cleaned = _strip_rust_or_cpp_comments_and_strings(text)
    if start_brace_idx < 0 or start_brace_idx >= len(cleaned) or cleaned[start_brace_idx] != "{":
        return None
    depth = 0
    for idx in range(start_brace_idx, len(cleaned)):
        if cleaned[idx] == "{":
            depth += 1
        elif cleaned[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace_idx : idx + 1]
    return None


def _check_hygiene(issue: int, path: Path, repo_root: Path, findings: list[Finding]) -> None:
    text = _read_text(path)
    rel = path.relative_to(repo_root).as_posix()
    if TITLE_ID_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_TITLE_ID", rel, "Contains raw retail PS4 title ID."))
    if LEGACY_DUMP_ROOT_RE.search(text):
        findings.append(
            Finding(issue, "error", "HYGIENE_LEGACY_DUMP_ROOT", rel, "Contains legacy dump root directory name.")
        )
    if FORBIDDEN_LICENSE_RE.search(text):
        findings.append(
            Finding(issue, "error", "HYGIENE_FORBIDDEN_LICENSE", rel, "Contains forbidden copyleft v3 reference.")
        )


def audit_943_tune_settings_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    tune = repo_root / "crates/core/src/tune.rs"
    settings = repo_root / "app/src/vm/settings.rs"

    tune_text = ""
    if not tune.is_file():
        findings.append(Finding(943, "error", "TUNE_FILE_MISSING", "crates/core/src/tune.rs", "Missing tune.rs."))
    else:
        _check_hygiene(943, tune, repo_root, findings)
        tune_text = _read_text(tune)
        cleaned_tune = _strip_rust_or_cpp_comments_and_strings(tune_text)
        legacy = []
        if re.search(r"\bpub\s+fn\s+bench_from\b", cleaned_tune):
            legacy.append("bench_from")
        if re.search(r"\bpub\s+fn\s+cards_from\b", cleaned_tune):
            legacy.append("cards_from")
        if re.search(r"\bpub\s+fn\s+pick\s*\(", cleaned_tune):
            legacy.append("pick(")
        if legacy:
            findings.append(
                Finding(
                    943,
                    "error",
                    "TUNE_UNUSED_LEGACY_API",
                    "crates/core/src/tune.rs",
                    f"Unused legacy tune APIs still present: {', '.join(legacy)}.",
                )
            )

    if not settings.is_file():
        findings.append(
            Finding(943, "error", "SETTINGS_FILE_MISSING", "app/src/vm/settings.rs", "Missing app vm/settings.rs.")
        )
    else:
        _check_hygiene(943, settings, repo_root, findings)
        stext = _read_text(settings)
        if '["avg_fps"].as_f64()' in stext or "[\"avg_fps\"].as_f64()" in stext:
            findings.append(
                Finding(
                    943,
                    "error",
                    "SETTINGS_RAW_BENCH_PARSE",
                    "app/src/vm/settings.rs",
                    "Raw unvalidated avg_fps parsing detected; delegate to tune::parse_bench.",
                )
            )
        if "parse_bench" not in stext:
            findings.append(
                Finding(
                    943,
                    "warning",
                    "SETTINGS_MISSING_PARSE_BENCH",
                    "app/src/vm/settings.rs",
                    "app/src/vm/settings.rs does not call tune::parse_bench.",
                )
            )
        for label in ("fsr411", "xess"):
            if f'"{label}"' in stext and f'"{label}"' not in tune_text:
                findings.append(
                    Finding(
                        943,
                        "error",
                        "SETTINGS_UNREACHABLE_UPSCALER_LABEL",
                        "app/src/vm/settings.rs",
                        f'Unreachable upscaler label "{label}" not offered by tune::upscalers.',
                    )
                )

    return findings


def audit_941_saves_copy_tree_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    saves = repo_root / "crates/core/src/saves.rs"

    if not saves.is_file():
        findings.append(Finding(941, "error", "SAVES_FILE_MISSING", "crates/core/src/saves.rs", "Missing saves.rs."))
    else:
        _check_hygiene(941, saves, repo_root, findings)
        stext = _read_text(saves)
        cleaned = _strip_rust_or_cpp_comments_and_strings(stext)
        unused = []
        if re.search(r"\bpub\s+fn\s+split_saves\b", cleaned):
            unused.append("split_saves")
        if re.search(r"\bpub\s+enum\s+SaveLayout\b", cleaned):
            unused.append("SaveLayout")
        if unused:
            findings.append(
                Finding(
                    941,
                    "error",
                    "SAVES_UNUSED_LEGACY_API",
                    "crates/core/src/saves.rs",
                    f"Unused legacy saves APIs still present: {', '.join(unused)}.",
                )
            )
        missing_shared = [
            name
            for name in ("synced_files", "copy_tree")
            if not re.search(rf"\bpub\s+fn\s+{name}\b", cleaned)
        ]
        if missing_shared:
            findings.append(
                Finding(
                    941,
                    "error",
                    "SAVES_SHARED_HELPERS_MISSING",
                    "crates/core/src/saves.rs",
                    f"saves.rs missing shared helpers: {', '.join(missing_shared)}.",
                )
            )

    for rel in ("crates/core/src/backup.rs", "crates/core/src/update.rs", "app/src/pages_io.rs"):
        path = repo_root / rel
        if not path.is_file():
            continue
        _check_hygiene(941, path, repo_root, findings)
        cleaned = _strip_rust_or_cpp_comments_and_strings(_read_text(path))
        dups = [
            name
            for name in ("copy_synced", "count_synced", "copy_tree")
            if re.search(rf"\bfn\s+{name}\b", cleaned)
        ]
        if dups:
            findings.append(
                Finding(
                    941,
                    "error",
                    "DUPLICATE_COPY_TREE_HELPER",
                    rel,
                    f"Duplicate private traversal helper(s): {', '.join(dups)}.",
                )
            )

    return findings


def audit_942_hub_pairing_steam_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    hub_core = repo_root / "crates/core/src/hub.rs"
    setup_core = repo_root / "crates/core/src/setup.rs"
    cli_hub = repo_root / "crates/cli/src/commands/hub.rs"
    cli_cmds = repo_root / "crates/cli/src/commands.rs"

    if not hub_core.is_file():
        findings.append(Finding(942, "error", "HUB_CORE_MISSING", "crates/core/src/hub.rs", "Missing hub.rs."))
    else:
        _check_hygiene(942, hub_core, repo_root, findings)

    if setup_core.is_file():
        _check_hygiene(942, setup_core, repo_root, findings)
        cleaned_setup = _strip_rust_or_cpp_comments_and_strings(_read_text(setup_core))
        if re.search(r"\bpub\s+fn\s+pairing_code\b", cleaned_setup):
            findings.append(
                Finding(
                    942,
                    "error",
                    "SETUP_DUPLICATE_PAIRING_CODE",
                    "crates/core/src/setup.rs",
                    "Duplicate pub fn pairing_code in setup.rs; route through hub::parse_pairing_code.",
                )
            )

    if cli_hub.is_file():
        _check_hygiene(942, cli_hub, repo_root, findings)
        htext = _read_text(cli_hub)
        cleaned_hub = _strip_rust_or_cpp_comments_and_strings(htext)
        if "is_ascii_digit" in cleaned_hub and "parse_pairing_code" not in htext:
            findings.append(
                Finding(
                    942,
                    "error",
                    "CLI_HUB_INLINE_PAIRING_PARSE",
                    "crates/cli/src/commands/hub.rs",
                    "Inline 6-digit pairing-code parsing detected; call hub::parse_pairing_code.",
                )
            )
        if re.search(r"\bfn\s+device_name\b", cleaned_hub):
            findings.append(
                Finding(
                    942,
                    "error",
                    "CLI_HUB_DUPLICATE_DEVICE_NAME",
                    "crates/cli/src/commands/hub.rs",
                    "Duplicate fn device_name in CLI hub command; reuse sanitized core helper.",
                )
            )

    if cli_cmds.is_file():
        _check_hygiene(942, cli_cmds, repo_root, findings)
        ctext = _read_text(cli_cmds)
        cleaned_cmds = _strip_rust_or_cpp_comments_and_strings(ctext)
        dups = [
            name
            for name in ("steam_running", "user_dirs")
            if re.search(rf"\bfn\s+{name}\b", cleaned_cmds)
        ]
        if dups:
            findings.append(
                Finding(
                    942,
                    "error",
                    "CLI_DUPLICATE_STEAM_HELPERS",
                    "crates/cli/src/commands.rs",
                    f"Duplicate Steam helper(s) in CLI commands: {', '.join(dups)}.",
                )
            )
        if "Os::current()" in cleaned_cmds:
            findings.append(
                Finding(
                    942,
                    "warning",
                    "CLI_BYPASSES_CTX_OS",
                    "crates/cli/src/commands.rs",
                    "CLI commands calls Os::current() instead of passing ctx.os.",
                )
            )

    return findings


def audit_937_playtest_pad_tokens_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    playtest = repo_root / "crates/core/src/playtest.rs"
    pad_read = repo_root / "crates/runtime/src/pad/read.rs"
    cli_cmds = repo_root / "crates/cli/src/commands.rs"

    pt_text = ""
    pr_text = ""
    if not playtest.is_file():
        findings.append(
            Finding(937, "error", "PLAYTEST_FILE_MISSING", "crates/core/src/playtest.rs", "Missing playtest.rs.")
        )
    else:
        _check_hygiene(937, playtest, repo_root, findings)
        pt_text = _read_text(playtest)

    if not pad_read.is_file():
        findings.append(
            Finding(937, "error", "PAD_READ_FILE_MISSING", "crates/runtime/src/pad/read.rs", "Missing pad/read.rs.")
        )
    else:
        _check_hygiene(937, pad_read, repo_root, findings)
        pr_text = _read_text(pad_read)

    if pt_text and pr_text:
        has_dup_tables = "PAD_BUTTON_TOKENS" in pt_text and re.search(r"\bconst\s+NAMES\b", pr_text) is not None
        has_parity = (
            "PAD_BUTTON_TOKENS" in pr_text
            or "pad_tokens_parity" in pt_text.lower()
            or "pad_tokens_match" in pt_text.lower()
            or "shared_pad_tokens" in pr_text.lower()
        )
        if has_dup_tables and not has_parity:
            findings.append(
                Finding(
                    937,
                    "error",
                    "PAD_TOKEN_TABLE_DUPLICATED",
                    "crates/core/src/playtest.rs",
                    "Independent PAD_BUTTON_TOKENS and NAMES tables exist without shared spec or parity check.",
                )
            )

    if pt_text and re.search(r"\bpub\s+fn\s+run_route\b", _strip_rust_or_cpp_comments_and_strings(pt_text)):
        wired = cli_cmds.is_file() and "run_route" in _read_text(cli_cmds)
        if not wired:
            findings.append(
                Finding(
                    937,
                    "error",
                    "PLAYTEST_RUN_ROUTE_UNWIRED",
                    "crates/cli/src/commands.rs",
                    "playtest::run_route is defined but never invoked by CLI commands.",
                )
            )

    return findings


def audit_933_hash_hex_patch_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    patches = repo_root / "crates/core/src/patches.rs"
    hub_android = repo_root / "crates/core/src/hub_android.rs"

    if patches.is_file():
        _check_hygiene(933, patches, repo_root, findings)
        ptext = _read_text(patches)
        if "to_cheats_bin" in ptext and "to_patches_bin" in ptext and "to_bin_with_base" not in ptext:
            findings.append(
                Finding(
                    933,
                    "error",
                    "CORE_PATCH_DUPLICATE_BIN_SERIALIZER",
                    "crates/core/src/patches.rs",
                    "to_cheats_bin and to_patches_bin exist without shared to_bin_with_base.",
                )
            )

    if hub_android.is_file():
        _check_hygiene(933, hub_android, repo_root, findings)
        htext = _read_text(hub_android)
        m = re.search(r"\bfn\s+sha256_file\b[^{]*\{", htext)
        if m:
            body = extract_brace_body(htext, m.end() - 1) or ""
            if "std::fs::read(" in body or "fs::read(" in body:
                findings.append(
                    Finding(
                        933,
                        "error",
                        "HUB_ANDROID_NON_STREAMING_SHA256",
                        "crates/core/src/hub_android.rs",
                        "sha256_file uses whole-file fs::read instead of streaming SHA-256.",
                    )
                )

    core_src = repo_root / "crates/core/src"
    if core_src.is_dir():
        hex_defs: dict[str, list[str]] = {"is_sha256_hex": [], "decode_hex": []}
        path_defs: list[str] = []
        for rs_file in sorted(core_src.rglob("*.rs")):
            cleaned = _strip_rust_or_cpp_comments_and_strings(_read_text(rs_file))
            rel = rs_file.relative_to(repo_root).as_posix()
            for fn_name in hex_defs:
                if re.search(rf"\bfn\s+{fn_name}\b", cleaned):
                    hex_defs[fn_name].append(rel)
            if re.search(r"\bfn\s+regular_file_in_tree\b", cleaned):
                path_defs.append(rel)
        for fn_name, paths in hex_defs.items():
            if len(paths) > 1:
                findings.append(
                    Finding(
                        933,
                        "error",
                        "CORE_DUPLICATE_HEX_HELPER",
                        paths[0],
                        f"Duplicate {fn_name} definitions across: {', '.join(paths)}.",
                    )
                )
        if len(path_defs) > 1:
            findings.append(
                Finding(
                    933,
                    "error",
                    "CORE_DUPLICATE_PATH_SAFETY",
                    path_defs[0],
                    f"Duplicate regular_file_in_tree definitions across: {', '.join(path_defs)}.",
                )
            )

    return findings


def audit_931_cli_runner_patches_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    cli_cmds = repo_root / "crates/cli/src/commands.rs"
    prepare = repo_root / "crates/core/src/prepare.rs"

    if not cli_cmds.is_file():
        findings.append(
            Finding(931, "error", "CLI_COMMANDS_MISSING", "crates/cli/src/commands.rs", "Missing cli commands.rs.")
        )
    else:
        _check_hygiene(931, cli_cmds, repo_root, findings)
        ctext = _read_text(cli_cmds)
        cleaned = _strip_rust_or_cpp_comments_and_strings(ctext)
        if re.search(r"\bstruct\s+RuntimeRunner\b", cleaned):
            findings.append(
                Finding(
                    931,
                    "error",
                    "CLI_DUPLICATE_RUNTIME_RUNNER",
                    "crates/cli/src/commands.rs",
                    "Duplicate struct RuntimeRunner; use uncharted_core::launch::ChildRunner directly.",
                )
            )
        if re.search(r"\bfn\s+read_selection\b", cleaned):
            findings.append(
                Finding(
                    931,
                    "error",
                    "PATCHES_DUPLICATE_READ_SELECTION",
                    "crates/cli/src/commands.rs",
                    "Duplicate fn read_selection in CLI commands; share patches::read_selection.",
                )
            )

    for rel in ("crates/cli/src/commands.rs", "crates/core/src/prepare.rs"):
        path = repo_root / rel
        if not path.is_file():
            continue
        _check_hygiene(931, path, repo_root, findings)
        text = _read_text(path)
        if 'ends_with(".xml")' in text and "eq_ignore_ascii_case" not in text:
            findings.append(
                Finding(
                    931,
                    "warning",
                    "PATCHES_CASE_SENSITIVE_XML_SCAN",
                    rel,
                    'Case-sensitive ends_with(".xml") scan detected; share case-insensitive patches::load_dir.',
                )
            )

    return findings


def audit_925_app_cli_setup_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    cli_setup = repo_root / "crates/cli/src/setup.rs"
    relay_core = repo_root / "crates/core/src/relay.rs"
    app_work = repo_root / "app/src/work.rs"
    app_settings = repo_root / "app/src/settings_file.rs"

    if cli_setup.is_file():
        _check_hygiene(925, cli_setup, repo_root, findings)
        cleaned = _strip_rust_or_cpp_comments_and_strings(_read_text(cli_setup))
        if re.search(r"\bpub\s+struct\s+Cx\b", cleaned):
            findings.append(
                Finding(
                    925,
                    "error",
                    "CLI_SETUP_STANDALONE_CX",
                    "crates/cli/src/setup.rs",
                    "Standalone pub struct Cx bypasses shared &Ctx harness.",
                )
            )

    if relay_core.is_file():
        _check_hygiene(925, relay_core, repo_root, findings)
        if "fn beside" not in _read_text(relay_core):
            findings.append(
                Finding(
                    925,
                    "warning",
                    "RELAY_MISSING_DESKTOP_BESIDE",
                    "crates/core/src/relay.rs",
                    "Missing shared DesktopRelay::beside constructor.",
                )
            )

    for rel in ("app/src/work.rs", "app/src/settings_file.rs"):
        path = repo_root / rel
        if not path.is_file():
            continue
        _check_hygiene(925, path, repo_root, findings)
        cleaned = _strip_rust_or_cpp_comments_and_strings(_read_text(path))
        if re.search(r"\bstruct\s+Temp\b", cleaned):
            findings.append(
                Finding(
                    925,
                    "error",
                    "APP_DUPLICATE_TEMP_HELPER",
                    rel,
                    "Duplicate test struct Temp helper; share a single test fixture helper.",
                )
            )

    app_src = repo_root / "app/src"
    if app_src.is_dir():
        for rs_file in sorted(app_src.rglob("*.rs")):
            text = _read_text(rs_file)
            if "not in the build yet" in text.lower():
                findings.append(
                    Finding(
                        925,
                        "warning",
                        "APP_STALE_SAVE_RELAY_COMMENT",
                        rs_file.relative_to(repo_root).as_posix(),
                        "Contains stale 'not in the build yet' save-relay comment.",
                    )
                )

    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    943: audit_943_tune_settings_dedup,
    941: audit_941_saves_copy_tree_dedup,
    942: audit_942_hub_pairing_steam_dedup,
    937: audit_937_playtest_pad_tokens_dedup,
    933: audit_933_hash_hex_patch_dedup,
    931: audit_931_cli_runner_patches_dedup,
    925: audit_925_app_cli_setup_dedup,
}


def run_audit(repo_root: Path, issue_filter: set[int] | None = None) -> list[Finding]:
    selected: Iterable[int] = [i for i in ISSUES if issue_filter is None or i in issue_filter]
    findings: list[Finding] = []
    for issue in selected:
        findings.extend(AUDITORS[issue](repo_root))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 63 Wave 5 read-only auditor.")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--issue", type=int, action="append", dest="issues")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict-warnings", action="store_true")
    args = parser.parse_args(argv)

    issue_filter: set[int] | None = None
    if args.issues:
        unknown = [i for i in args.issues if i not in ISSUES]
        if unknown:
            print(f"Unknown issue ID(s): {unknown}. Valid issues: {list(ISSUES)}")
            return 2
        issue_filter = set(args.issues)

    findings = run_audit(args.repo_root, issue_filter=issue_filter)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    ok = error_count == 0 and not (args.strict_warnings and warning_count > 0)

    if args.json:
        payload = {
            "issues": sorted(issue_filter) if issue_filter is not None else list(ISSUES),
            "ok": ok,
            "finding_count": len(findings),
            "error_count": error_count,
            "warning_count": warning_count,
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity.upper()}] #{f.issue} {f.code} ({f.path}): {f.message}")
        print(f"Summary: {len(findings)} findings ({error_count} errors, {warning_count} warnings)")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
