# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Train 75 (Waves 197-201) native Rust BOM stripping and atomic I/O conversions.
# How it fits: Pure Python 3 stdlib auditor invoked locally and in CI with --root/--repo-root, --strict, and --json.
# What to read next: docs/wave197-201-native-bom-atomic-and-codemap-sync.md and crates/core/src/language.rs.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

UPDATE_REL = "crates/core/src/update.rs"
LOGS_REL = "crates/core/src/logs.rs"
LAUNCH_REL = "crates/core/src/launch.rs"
PIPELINE_REL = "crates/recomp/src/pipeline.rs"
DOC_REL = "docs/wave197-201-native-bom-atomic-and-codemap-sync.md"


def _read_utf8(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _non_test_code(text: str) -> str:
    idx = text.find("#[cfg(test)]")
    return text if idx == -1 else text[:idx]


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def check_update_rs(text: str) -> tuple[bool, str]:
    body = _non_test_code(text)
    if "LINUX_BUILD_FILE" not in body:
        return False, "missing LINUX_BUILD_FILE in update.rs"
    if "strip_utf8_bom(" not in body:
        return False, "read_build_stamp must route LINUX_BUILD_FILE through strip_utf8_bom"
    return True, "update.rs routes LINUX_BUILD_FILE through strip_utf8_bom"


def check_logs_rs(text: str) -> tuple[bool, str]:
    m = re.search(r"pub fn parse_where\(.*?\n\}", text, re.S)
    if not m or "strip_utf8_bom(" not in m.group(0):
        return False, "parse_where in logs.rs must route WHERE_FILE JSON through strip_utf8_bom"
    m_red = re.search(r"fn write_redacted\(.*?\n\}", text, re.S)
    if not m_red or "write_atomic_bytes(" not in m_red.group(0) or "fs::write(" in m_red.group(0):
        return False, "write_redacted in logs.rs must use write_atomic_bytes instead of fs::write"
    if "fs::write(folder.join(part)" in text:
        return False, "create_report in logs.rs still uses raw fs::write for redacted logs"
    if text.count("write_atomic_bytes(") < 2:
        return False, "logs.rs must use write_atomic_bytes for both log copies and write_redacted"
    return True, "logs.rs routes WHERE_FILE through strip_utf8_bom and redacted writes through write_atomic_bytes"


def check_launch_rs(text: str) -> tuple[bool, str]:
    body = _non_test_code(text)
    where_idx = body.find("WHERE_FILE")
    if where_idx == -1:
        return False, "missing WHERE_FILE reference in launch.rs"
    where_window = body[max(0, where_idx - 120) : where_idx + 400]
    if "strip_utf8_bom(" not in where_window:
        return False, "launch.rs must route WHERE_FILE through strip_utf8_bom"
    m = re.search(r"fn write_guest_argv\(.*?\n\}", body, re.S)
    if not m or "write_atomic_bytes(" not in m.group(0) or "fs::write(" in m.group(0):
        return False, "write_guest_argv in launch.rs must use write_atomic_bytes instead of fs::write"
    return True, "launch.rs strips BOM on WHERE_FILE and uses write_atomic_bytes in write_guest_argv"


def check_pipeline_rs(text: str) -> tuple[bool, str]:
    body = _non_test_code(text)
    if "strip_utf8_bom(" not in body:
        return False, "pipeline.rs must route functions.tsv/slots.tsv through strip_utf8_bom"
    if "fs::write(" in body:
        return False, "pipeline.rs non-test code still calls raw fs::write instead of write_atomic_bytes"
    if body.count("write_atomic_bytes(") < 2:
        return False, "pipeline.rs must use write_atomic_bytes in both claim_output and run_with_render_patch"
    return True, "pipeline.rs routes functions.tsv/slots.tsv through strip_utf8_bom and writes atomically"


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    for check_id, rel, fn in (
        ("update_bom", UPDATE_REL, check_update_rs),
        ("logs_bom_and_atomic", LOGS_REL, check_logs_rs),
        ("launch_bom_and_atomic", LAUNCH_REL, check_launch_rs),
        ("pipeline_bom_and_atomic", PIPELINE_REL, check_pipeline_rs),
    ):
        text = _read_utf8(root / rel)
        if text is None:
            _check(checks, check_id, False, f"missing file {rel}")
            continue
        ok, detail = fn(text)
        _check(checks, check_id, ok, f"{rel}: {detail}")

    doc_text = _read_utf8(root / DOC_REL)
    required_doc_tokens = (
        "LINUX_BUILD_FILE",
        "WHERE_FILE",
        "functions.tsv",
        "slots.tsv",
        "write_guest_argv",
        "write_atomic_bytes",
        "docs/code-map.md",
        "ROADMAP.md",
        "docs/wave-trains-status.md",
    )
    doc_ok = (
        doc_text is not None
        and len(doc_text.encode("utf-8")) <= 4000
        and not re.search(r"^\s*---\s*$", doc_text, re.M)
        and all(tok in doc_text for tok in required_doc_tokens)
    )
    _check(
        checks,
        "wave197_201_doc_exists",
        doc_ok,
        f"{DOC_REL} documents all Train 75 sites and deferred large-doc syncs, <= 4000 bytes, no hr",
    )

    passed = sum(1 for c in checks if c["ok"])
    failed = len(checks) - passed
    return {
        "strict": strict,
        "passed": passed,
        "total": len(checks),
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Train 75 (Waves 197-201) native Rust BOM stripping and atomic I/O."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any check fails.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary.")
    args = parser.parse_args(argv)

    result = audit(args.repo_root.resolve(), strict=args.strict)
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        for c in result["checks"]:
            tag = "PASS" if c["ok"] else "FAIL"
            print(f"[{tag}] {c['id']}: {c['detail']}")
        print(f"Summary: {result['passed']}/{result['total']} checks passed.")

    if args.strict and not result["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
