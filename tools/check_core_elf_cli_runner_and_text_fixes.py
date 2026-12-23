# Teaching guide — What it does: Audits core ELF/SELF parser deduplication, CLI RuntimeRunner/Cx unification, stub-era CLI test guards, and prepare/probe/README text fixes.
# How it fits: Pure Python 3 stdlib Wave 51 (Train 21, Wave 3) checker covering issues #938, #931, #925, #932, and #671 under GPL-2.0-only.
# What to read next: tests/test_wave51_core_elf_cli_runner_and_text_fixes.py and docs/wave-trains-status.md.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 51
ISSUES = [938, 931, 925, 932, 671]

_SCE_DYNAMIC_RE = re.compile(r"\b(?:DT_SCE_JMPREL|PT_SCE_DYNLIBDATA)\b")
_SHARED_ELF_HELPER_RE = re.compile(r"\b(?:crate::elf::|elf_dyn::)")
_SELF_FLAG_RE = re.compile(r"\b0x800\b")
_SHARED_SELF_HELPER_RE = re.compile(r"\b(?:self_plain|is_plain_self)\b")
_NOT_BUILT_RE = re.compile(r"\b1\s*\|\s*3\b|\bNOT_BUILT\b")
_TEMPDIR_DEF_RE = re.compile(r"\bstruct\s+(?:TempDir|Temp)\b")


def compare_xml_extension_matchers(filenames: list[str]) -> dict[str, list[str]]:
    """Compare case-sensitive `.endswith('.xml')` vs case-insensitive `.lower().endswith('.xml')`."""
    case_sensitive: list[str] = []
    case_insensitive_only: list[str] = []
    for name in filenames:
        if name.endswith(".xml"):
            case_sensitive.append(name)
        elif name.lower().endswith(".xml"):
            case_insensitive_only.append(name)
    return {
        "case_sensitive_xml": case_sensitive,
        "case_insensitive_only": case_insensitive_only,
    }


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _make_check(
    check_id: str,
    issues: list[int],
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issues": issues,
        "status": "fail" if findings else "pass",
        "findings": findings,
    }


def _check_prepare_game_dir_and_elf_dynamic_dedup(root: Path) -> dict[str, Any]:
    rels = [
        "crates/core/src/prepare.rs",
        "crates/core/src/setup.rs",
        "crates/core/src/link.rs",
        "crates/core/src/patches.rs",
        "crates/core/src/dump.rs",
    ]
    missing = [rel for rel in rels if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_prepare_elf_targets_938",
                "message": f"Missing prepare/ELF target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("prepare_game_dir_and_elf_dynamic_dedup_938", [938], findings)

    prepare_text = _read_text(root / "crates/core/src/prepare.rs")
    setup_text = _read_text(root / "crates/core/src/setup.rs")
    link_text = _read_text(root / "crates/core/src/link.rs")
    patches_text = _read_text(root / "crates/core/src/patches.rs")
    dump_text = _read_text(root / "crates/core/src/dump.rs")

    if (
        "BB_GAME_DIR_" in prepare_text
        and "BB_GAME_DIR_" in setup_text
        and "crate::setup::" not in prepare_text
        and "crate::prepare::" not in setup_text
    ):
        findings.append(
            {
                "code": "duplicated_bb_game_dir_lookup_938",
                "message": (
                    "Both prepare.rs and setup.rs independently scan BB_GAME_DIR_ "
                    "without delegating to a shared helper."
                ),
                "files": ["crates/core/src/prepare.rs", "crates/core/src/setup.rs"],
            }
        )

    if re.search(r"\bfn\s+eboot_segments\s*\(", patches_text) and "eboot_segments(" not in prepare_text:
        findings.append(
            {
                "code": "orphaned_patches_eboot_segments_938",
                "message": (
                    "crates/core/src/patches.rs defines eboot_segments() but "
                    "crates/core/src/prepare.rs does not call it."
                ),
                "files": ["crates/core/src/patches.rs", "crates/core/src/prepare.rs"],
            }
        )

    dup_sce_dyn = (
        bool(_SCE_DYNAMIC_RE.search(prepare_text))
        and bool(_SCE_DYNAMIC_RE.search(link_text))
        and not (
            bool(_SHARED_ELF_HELPER_RE.search(prepare_text))
            and bool(_SHARED_ELF_HELPER_RE.search(link_text))
        )
    )
    dup_self_plain = (
        bool(_SELF_FLAG_RE.search(dump_text))
        and bool(_SELF_FLAG_RE.search(prepare_text))
        and not (
            bool(_SHARED_SELF_HELPER_RE.search(dump_text))
            and bool(_SHARED_SELF_HELPER_RE.search(prepare_text))
        )
    )
    if dup_sce_dyn or dup_self_plain:
        files = []
        if dup_sce_dyn:
            files.extend(["crates/core/src/prepare.rs", "crates/core/src/link.rs"])
        if dup_self_plain:
            for rel in ("crates/core/src/dump.rs", "crates/core/src/prepare.rs"):
                if rel not in files:
                    files.append(rel)
        findings.append(
            {
                "code": "duplicated_self_plain_or_sce_dynamic_parser_938",
                "message": (
                    "Duplicated SELF 0x800 plain-segment or SCE dynamic table parser "
                    "detected across core modules without a shared helper."
                ),
                "files": files,
            }
        )

    return _make_check("prepare_game_dir_and_elf_dynamic_dedup_938", [938], findings)


def _check_cli_runtime_runner_and_patch_xml_parity(root: Path) -> dict[str, Any]:
    commands_rel = "crates/cli/src/commands.rs"
    setup_rel = "crates/cli/src/setup.rs"
    work_rel = "app/src/work.rs"
    missing = [rel for rel in (commands_rel, setup_rel, work_rel) if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_cli_app_targets_931_925",
                "message": f"Missing CLI/app target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("cli_runtime_runner_and_patch_xml_parity_931_925", [931, 925], findings)

    commands_text = _read_text(root / commands_rel)
    setup_text = _read_text(root / setup_rel)
    work_text = _read_text(root / work_rel)

    if re.search(r"\bstruct\s+RuntimeRunner\b", commands_text):
        findings.append(
            {
                "code": "duplicate_cli_runtime_runner_wrapper_931",
                "message": f"{commands_rel} defines a duplicate `struct RuntimeRunner` wrapper.",
                "files": [commands_rel],
            }
        )

    if re.search(r"\bfn\s+read_selection\s*\(", commands_text):
        findings.append(
            {
                "code": "divergent_patches_xml_scanner_931",
                "message": (
                    f"{commands_rel} defines `fn read_selection()` instead of sharing "
                    "`uncharted_core::patches`."
                ),
                "files": [commands_rel],
            }
        )

    defines_pub_cx = bool(re.search(r"\bpub\s+struct\s+Cx\b", setup_text))
    dup_close_steam = bool(re.search(r"\bfn\s+close_steam\s*\(", setup_text)) and bool(
        re.search(r"\bfn\s+close_steam\s*\(", work_text)
    )
    if defines_pub_cx or dup_close_steam:
        findings.append(
            {
                "code": "cli_setup_bypasses_ctx_or_duplicates_close_steam_925",
                "message": (
                    f"{setup_rel} defines `pub struct Cx` or duplicates `fn close_steam()` "
                    f"alongside {work_rel}."
                ),
                "files": [setup_rel, work_rel] if dup_close_steam else [setup_rel],
            }
        )

    return _make_check("cli_runtime_runner_and_patch_xml_parity_931_925", [931, 925], findings)


def _check_cli_tests_not_built_and_tempdir_dedup(root: Path) -> dict[str, Any]:
    cli_rel = "crates/cli/tests/cli.rs"
    hub_rel = "crates/cli/tests/hub_loopback.rs"
    missing = [rel for rel in (cli_rel, hub_rel) if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_cli_test_targets_932",
                "message": f"Missing CLI test target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("cli_tests_not_built_and_tempdir_dedup_932", [932], findings)

    cli_text = _read_text(root / cli_rel)
    hub_text = _read_text(root / hub_rel)

    if _NOT_BUILT_RE.search(cli_text):
        findings.append(
            {
                "code": "cli_test_accepts_not_built_status3_932",
                "message": f"{cli_rel} still accepts stub-era exit status 3 / NOT_BUILT.",
                "files": [cli_rel],
            }
        )

    if _TEMPDIR_DEF_RE.search(cli_text) and _TEMPDIR_DEF_RE.search(hub_text):
        findings.append(
            {
                "code": "duplicated_cli_test_tempdir_scaffolding_932",
                "message": (
                    f"Both {cli_rel} and {hub_rel} define local TempDir/Temp scaffolding "
                    "instead of importing common."
                ),
                "files": [cli_rel, hub_rel],
            }
        )

    return _make_check("cli_tests_not_built_and_tempdir_dedup_932", [932], findings)


def _check_prepare_count_probe_error_and_readme_102(root: Path) -> dict[str, Any]:
    prepare_rel = "crates/core/src/prepare.rs"
    probe_rel = "src/probe.c"
    readme_rel = "packaging/windows/README-Uncharted.txt"
    missing = [rel for rel in (prepare_rel, probe_rel, readme_rel) if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_text_fix_targets_671",
                "message": f"Missing text-fix target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("prepare_count_probe_error_and_readme_102_671", [671], findings)

    prepare_text = _read_text(root / prepare_rel)
    probe_text = _read_text(root / probe_rel)
    readme_text = _read_text(root / readme_rel)

    uncounted_install_json = False
    if '"install.json"' in prepare_text:
        if "UNCOUNTED_INSTALL_JSON" in prepare_text:
            uncounted_install_json = True
        elif "write_atomic(&install_json" in prepare_text and not re.search(
            r"files\s*\+=\s*1|count\s*\+=\s*1|install_json_counted", prepare_text
        ):
            uncounted_install_json = True
    if uncounted_install_json:
        findings.append(
            {
                "code": "prepare_file_count_excludes_install_json_671",
                "message": f"{prepare_rel} writes install.json without incrementing the written file count.",
                "files": [prepare_rel],
            }
        )

    if "run prepare.py first" in probe_text.lower():
        findings.append(
            {
                "code": "probe_error_names_deleted_prepare_py_671",
                "message": f"{probe_rel} still instructs users to `run prepare.py first`.",
                "files": [probe_rel],
            }
        )

    if "needs the 1.02 update folder" in readme_text.lower():
        findings.append(
            {
                "code": "windows_readme_claims_102_update_folder_671",
                "message": f"{readme_rel} still claims it `needs the 1.02 update folder`.",
                "files": [readme_rel],
            }
        )

    return _make_check("prepare_count_probe_error_and_readme_102_671", [671], findings)


def audit(root: Path) -> dict[str, Any]:
    checks = [
        _check_prepare_game_dir_and_elf_dynamic_dedup(root),
        _check_cli_runtime_runner_and_patch_xml_parity(root),
        _check_cli_tests_not_built_and_tempdir_dedup(root),
        _check_prepare_count_probe_error_and_readme_102(root),
    ]
    finding_count = sum(len(check["findings"]) for check in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "root": str(root),
        "finding_count": finding_count,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Audit core ELF/SELF dedup, CLI RuntimeRunner/Cx unification, "
            "stub-era CLI test guards, and prepare/probe/README text fixes."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)
    report = audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit ({report['issues']}): "
            f"{report['finding_count']} finding(s)"
        )
        for check in report["checks"]:
            print(f"  [{check['status'].upper()}] {check['id']}")
            for finding in check["findings"]:
                print(f"    - {finding['code']}: {finding['message']}")
    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
