# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 9 invariants for issues 641, 845, 843, 842, 841, 592, and 675.
# How it fits: Pure stdlib read-only checker exposing audit_repo, run_audit, and CLI main for Wave 77.
# What to read next: tests/test_wave77_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

WAVE = 77
ISSUES = (641, 845, 843, 842, 841, 592, 675)


def _add(findings: list[dict[str, Any]], issue: int, severity: str, path: str, message: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": path, "message": message})


def _read_text(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], cache: dict[str, str | None]) -> str | None:
    if rel in cache:
        return cache[rel]
    target = root / rel
    if not target.is_file():
        _add(findings, issue, "error", rel, f"Missing required file: {rel}")
        cache[rel] = None
        return None
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"Failed to read {rel}: {exc}")
        cache[rel] = None
        return None
    cache[rel] = text
    return text


def _non_empty(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], cache: dict[str, str | None]) -> str | None:
    text = _read_text(root, rel, issue, findings, cache)
    if text is not None and not text.strip():
        _add(findings, issue, "error", rel, f"File is empty: {rel}")
        return None
    return text


def _req(text: str | None, rel: str, issue: int, tokens: tuple[str, ...], findings: list[dict[str, Any]]) -> None:
    if text is None:
        return
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"Missing {tok!r} in {rel}")


def _forbid(text: str | None, rel: str, issue: int, tokens: tuple[str, ...], findings: list[dict[str, Any]]) -> None:
    if text is None:
        return
    for tok in tokens:
        if tok in text:
            _add(findings, issue, "error", rel, f"Forbidden {tok!r} in {rel}")


def _build_report(findings: list[dict[str, Any]]) -> dict[str, Any]:
    err_n = sum(1 for item in findings if item["severity"] == "error")
    warn_n = sum(1 for item in findings if item["severity"] == "warning")
    by_issue = {str(i): 0 for i in ISSUES}
    for item in findings:
        key = str(item["issue"])
        by_issue[key] = by_issue.get(key, 0) + 1
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": err_n,
        "warning_count": warn_n,
        "ok": err_n == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def _check_641(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _req(_read_text(root, "packaging/windows/package.sh", 641, f, c), "packaging/windows/package.sh", 641, ("rust_faces.sh", "rust_licences.py"), f)
    _req(_read_text(root, "packaging/rust_faces.sh", 641, f, c), "packaging/rust_faces.sh", 641, ("uncharted-app", "uncharted-universal", "uncharted-run"), f)
    lic_rel = "packaging/rust_licences.py"
    lic = _non_empty(root, lic_rel, 641, f, c)
    if lic is not None and not any(k in lic.lower() for k in ("gpl", "agpl", "copyleft")):
        _add(f, 641, "error", lic_rel, f"Expected 'gpl', 'agpl', or 'copyleft' in {lic_rel}")


def _check_845(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _req(_read_text(root, "gpu/third_party/sirit/include/sirit/sirit.h", 845, f, c), "gpu/third_party/sirit/include/sirit/sirit.h", 845, ("OpNClamp",), f)
    _req(_read_text(root, "gpu/third_party/sirit/src/instructions/extension.cpp", 845, f, c), "gpu/third_party/sirit/src/instructions/extension.cpp", 845, ("GLSLstd450NClamp",), f)
    _non_empty(root, "tests/test_op_nclamp.cpp", 845, f, c)
    _req(_read_text(root, "gpu/CMakeLists.txt", 845, f, c), "gpu/CMakeLists.txt", 845, ("op-nclamp-test",), f)


def _check_843(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    for rel in (
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
        "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
        "gpu/shadps4/video_core/texture_cache/sampler.h",
    ):
        _req(_read_text(root, rel, 843, f, c), rel, 843, ("SPDX-License-Identifier:",), f)


def _check_842(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    shim = "gpu/shim/common/logging/log.h"
    st = _read_text(root, shim, 842, f, c)
    _req(st, shim, 842, ("fmt",), f)
    _forbid(st, shim, 842, ("#include <spdlog",), f)
    _non_empty(root, "gpu/shadps4/common/logging/log.h", 842, f, c)
    cm = _read_text(root, "gpu/CMakeLists.txt", 842, f, c)
    _req(cm, "gpu/CMakeLists.txt", 842, ("shim/common/logging/log.cpp",), f)
    _forbid(cm, "gpu/CMakeLists.txt", 842, ("shadps4/common/logging/log.cpp",), f)


def _check_841(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _req(_read_text(root, "gpu/shadps4/common/serdes.h", 841, f, c), "gpu/shadps4/common/serdes.h", 841, ("TryRead",), f)
    _req(_read_text(root, "gpu/shadps4/common/slot_vector.h", 841, f, c), "gpu/shadps4/common/slot_vector.h", 841, ("SlotVectorReservePages",), f)
    _non_empty(root, "gpu/shadps4/common/lru_cache.h", 841, f, c)
    _non_empty(root, "docs/apple/metal-renderer-inventory.md", 841, f, c)
    _req(_read_text(root, "gpu/CMakeLists.txt", 841, f, c), "gpu/CMakeLists.txt", 841, ("lru-cache-test",), f)


def _check_592(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _non_empty(root, "tests/test_flip_handback.cpp", 592, f, c)
    for rel in ("gpu/CMakeLists.txt", "build.sh"):
        _req(_read_text(root, rel, 592, f, c), rel, 592, ("flip-handback-test",), f)


def _check_675(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _non_empty(root, "gpu/shim/bbport_movie.h", 675, f, c)
    _non_empty(root, "tests/test_movie_scaling.cpp", 675, f, c)
    for rel in ("gpu/CMakeLists.txt", "build.sh"):
        _req(_read_text(root, rel, 675, f, c), rel, 675, ("movie-scaling-test",), f)


def audit_repo(root: Path) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    cache: dict[str, str | None] = {}
    for fn in (_check_641, _check_845, _check_843, _check_842, _check_841, _check_592, _check_675):
        fn(repo_root, findings, cache)
    return _build_report(findings)


run_audit = audit_repo


def _format_text(report: dict[str, Any]) -> str:
    lines = [f"Wave {report['wave']} audit: {report['total_findings']} findings ({report['error_count']} errors, {report['warning_count']} warnings)"]
    for item in report["findings"]:
        lines.append(f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 77 Wave 9 invariant auditor")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path("."))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    report = audit_repo(args.root)
    print(json.dumps(report, indent=2) if args.json else _format_text(report))
    return 1 if report["error_count"] > 0 or (args.strict and not report["clean"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
