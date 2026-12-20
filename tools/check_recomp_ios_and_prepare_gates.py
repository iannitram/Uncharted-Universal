# Teaching guide — What it does: Audits Apple recomp iOS static archive (.a) support and prepare/uu-recomp gate parity (Refs #874, #873).
# How it fits: Read-only Wave Train 15 Wave 3 checker complementing docs/apple-recomp-ios-static-plan.md.
# What to read next: tests/test_wave45_recomp_ios_and_prepare_gates.py, docs/apple-recomp-ios-static-plan.md, and crates/recomp/src/pipeline.rs.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

RECOMP_PIPELINE_RS = "crates/recomp/src/pipeline.rs"
RECOMP_MAIN_RS = "crates/recomp/src/main.rs"
CORE_PREPARE_RS = "crates/core/src/prepare.rs"
CORE_RECIPE_RS = "crates/core/src/recipe.rs"
BBCPU_RECOMP_C = "apple/vendor/bbcpu/src/cpu/recomp.c"
BUILD_IOS_SH = "apple/build_ios.sh"
CHECK_IOS_SH = "apple/check_ios.sh"

_DYNAMICLIB_RE = re.compile(r"-dynamiclib\b")
_IOS_TARGET_RE = re.compile(r"arm64-apple-ios|aarch64-apple-ios|isysroot")
_STATIC_ARCHIVE_RE = re.compile(r"\bar\s+rcs\b|\.a\b|libuu_recomp_")
_DLOPEN_RE = re.compile(r"\bdlopen\s*\(")
_BB_RECOMP_LIB_RE = re.compile(r"\bBB_RECOMP_LIB\b")
_TARGET_OS_IPHONE_RE = re.compile(r"\bTARGET_OS_IPHONE\b")
_INSTALL_BY_CABLE_RE = re.compile(r"\bINSTALL_BY_CABLE\b|install by cable")
_RECOMP_INVOKE_RE = re.compile(r"\buncharted_recomp\b|\buu-recomp\b|\brecomp::")
_RECOMP_GATES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("dump::check", re.compile(r"\bdump::check\b")),
    ("games::check_revision", re.compile(r"\bcheck_revision\b")),
    ("uses_own_eboot", re.compile(r"\buses_own_eboot\b")),
    ("link_modules", re.compile(r"\blink_modules\b")),
    ("render_size", re.compile(r"\brender_size\b")),
    ("patches", re.compile(r"\bpatches\b")),
)
_IOS_RECOMP_LINK_RE = re.compile(r"\blibuu_recomp\b|recomp.*\.a")
_CHECK_IOS_ALLOWLIST_RE = re.compile(r"Info\.plist|PkgInfo|allowlist|Frameworks")


def _read_text(path: Path) -> str:
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _check_ios_static_archive(root: Path) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    pipeline = root / RECOMP_PIPELINE_RS
    if pipeline.is_file():
        p_text = _read_text(pipeline)
        if _DYNAMICLIB_RE.search(p_text) and not _IOS_TARGET_RE.search(p_text):
            findings.append(
                {
                    "issue": 874,
                    "check": "pipeline_missing_ios_target",
                    "path": RECOMP_PIPELINE_RS,
                    "symbol": "-dynamiclib",
                    "message": (
                        f"{RECOMP_PIPELINE_RS} compiles with -dynamiclib and lacks "
                        "an iOS -target / -isysroot path."
                    ),
                }
            )
        if not _STATIC_ARCHIVE_RE.search(p_text):
            findings.append(
                {
                    "issue": 874,
                    "check": "pipeline_missing_static_archive",
                    "path": RECOMP_PIPELINE_RS,
                    "symbol": "libuu_recomp_<game>.a",
                    "message": (
                        f"{RECOMP_PIPELINE_RS} does not emit a static archive "
                        "(.a via ar rcs) for iOS."
                    ),
                }
            )

    recomp_c = root / BBCPU_RECOMP_C
    if recomp_c.is_file():
        c_text = _read_text(recomp_c)
        if (_DLOPEN_RE.search(c_text) or _BB_RECOMP_LIB_RE.search(c_text)) and not _TARGET_OS_IPHONE_RE.search(c_text):
            findings.append(
                {
                    "issue": 874,
                    "check": "recomp_c_unguarded_dlopen",
                    "path": BBCPU_RECOMP_C,
                    "symbol": "BB_RECOMP_LIB",
                    "message": (
                        f"{BBCPU_RECOMP_C} loads BB_RECOMP_LIB via dlopen without a "
                        "TARGET_OS_IPHONE static-registration guard."
                    ),
                }
            )

    build_ios = root / BUILD_IOS_SH
    if build_ios.is_file():
        b_text = _read_text(build_ios)
        if not _IOS_RECOMP_LINK_RE.search(b_text):
            findings.append(
                {
                    "issue": 874,
                    "check": "build_ios_missing_recomp_archive_link",
                    "path": BUILD_IOS_SH,
                    "symbol": "libuu_recomp",
                    "message": f"{BUILD_IOS_SH} does not support linking a static libuu_recomp archive.",
                }
            )

    check_ios = root / CHECK_IOS_SH
    if check_ios.is_file():
        chk_text = _read_text(check_ios)
        if not _CHECK_IOS_ALLOWLIST_RE.search(chk_text):
            findings.append(
                {
                    "issue": 874,
                    "check": "check_ios_missing_allowlist_guard",
                    "path": CHECK_IOS_SH,
                    "symbol": "Payload/*.app",
                    "message": f"{CHECK_IOS_SH} is missing expected Payload/*.app allowlist guards.",
                }
            )

    return findings


def _check_prepare_and_recomp_gates(root: Path) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    recipe = root / CORE_RECIPE_RS
    if recipe.is_file():
        r_text = _read_text(recipe)
        if _INSTALL_BY_CABLE_RE.search(r_text):
            findings.append(
                {
                    "issue": 873,
                    "check": "recipe_obsolete_install_by_cable",
                    "path": CORE_RECIPE_RS,
                    "symbol": "INSTALL_BY_CABLE",
                    "message": (
                        f"{CORE_RECIPE_RS} still lists obsolete INSTALL_BY_CABLE "
                        "for recipe_for(Os::Ios)."
                    ),
                }
            )

    prepare = root / CORE_PREPARE_RS
    if prepare.is_file():
        pr_text = _read_text(prepare)
        if not _RECOMP_INVOKE_RE.search(pr_text):
            findings.append(
                {
                    "issue": 873,
                    "check": "prepare_never_invokes_recomp",
                    "path": CORE_PREPARE_RS,
                    "symbol": "crates/recomp",
                    "message": f"{CORE_PREPARE_RS} does not invoke crates/recomp / uu-recomp.",
                }
            )

    recomp_main = root / RECOMP_MAIN_RS
    if recomp_main.is_file():
        m_text = _read_text(recomp_main)
        missing_gates = [name for name, pat in _RECOMP_GATES if not pat.search(m_text)]
        if missing_gates:
            findings.append(
                {
                    "issue": 873,
                    "check": "recomp_main_missing_prepare_gates",
                    "path": RECOMP_MAIN_RS,
                    "symbol": ", ".join(missing_gates),
                    "message": (
                        f"{RECOMP_MAIN_RS} skips prepare gate(s): "
                        f"{', '.join(missing_gates)}."
                    ),
                }
            )

    return findings


def audit(root: Path) -> dict[str, Any]:
    findings = _check_ios_static_archive(root) + _check_prepare_and_recomp_gates(root)
    return {
        "root": str(root),
        "issues": [874, 873],
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Apple recomp iOS static archive (.a) support and prepare/uu-recomp gate parity."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to inspect.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when open roadmap gaps remain.",
    )
    args = parser.parse_args(argv)

    result = audit(args.root.resolve())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"recomp_ios_and_prepare_gates: {result['finding_count']} finding(s)")
        for item in result["findings"]:
            print(f"  [#{item['issue']}] {item['check']} @ {item['path']}: {item['message']}")

    if args.strict and result["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
