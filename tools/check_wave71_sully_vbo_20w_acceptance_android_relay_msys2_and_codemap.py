# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 71 Wave 5 invariants for Sully VBO, M-U2/M-U3 acceptance, Android relay, retired manifest cleanup, MSYS2, and code-map.
# How it fits: Upgrades Wave 67 Wave 5 checks to the #23 JSON auditor contract using only Python standard library modules.
# What to read next: tests/test_wave71_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py and docs/wave71-russian-overlay-rdna4-dof-videodec2-fsr31-and-acceptance-plan.md.
"""Static repository auditor for Wave 71 Wave 5 (#160, #77, #78, #250, #851, #930, #823)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

WAVE = 71
ISSUES = (160, 77, 78, 250, 851, 930, 823)

RETIRED_ANDROID_MANIFESTS = (
    "android/apk/AndroidManifest.xml",
    "android/apk/manifests/u2/AndroidManifest.xml",
    "android/apk/manifests/u3/AndroidManifest.xml",
)
RETIRED_CODEMAP_PATH = "docs/maps/overview.md"


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _add(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    path: str,
    message: str,
) -> None:
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": path,
            "message": message,
        }
    )


def _require_tokens(
    root: Path,
    issue: int,
    rel_path: str,
    tokens: Sequence[str],
    findings: list[dict[str, Any]],
) -> None:
    text = _read_text(root / rel_path)
    if text is None:
        _add(findings, issue, "error", rel_path, f"Missing required file: {rel_path}")
        return
    if not text.strip():
        _add(findings, issue, "error", rel_path, f"File is empty: {rel_path}")
        return
    for token in tokens:
        if token not in text:
            _add(
                findings,
                issue,
                "error",
                rel_path,
                f"Missing required token {token!r} in {rel_path}",
            )


def _require_nonempty(
    root: Path,
    issue: int,
    rel_path: str,
    findings: list[dict[str, Any]],
) -> None:
    _require_tokens(root, issue, rel_path, (), findings)


def _require_absent(
    root: Path,
    issue: int,
    rel_path: str,
    findings: list[dict[str, Any]],
) -> None:
    if (root / rel_path).exists():
        _add(
            findings,
            issue,
            "error",
            rel_path,
            f"Retired path must remain absent: {rel_path}",
        )


def check_160_sully_vbo(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #160: buffer-cache guest copy deferral and address-range merging."""
    _require_tokens(
        root,
        160,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
        findings,
    )
    _require_tokens(
        root,
        160,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        ("MergeAddressRanges", "FindAddressRangeIndex"),
        findings,
    )


def check_77_u2_acceptance(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #77: M-U2 Uncharted 2 1.0 acceptance anchors."""
    _require_nonempty(root, 77, "ROADMAP.md", findings)
    _require_tokens(root, 77, "crates/core/src/games.rs", ("pub enum Game",), findings)
    _require_nonempty(root, 77, "crates/runtime/src/benchmark.rs", findings)


def check_78_u3_acceptance(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #78: M-U3 Uncharted 3 1.0 acceptance anchors."""
    _require_nonempty(root, 78, "ROADMAP.md", findings)
    _require_nonempty(root, 78, "crates/core/src/saves.rs", findings)
    _require_tokens(
        root,
        78,
        "crates/core/src/run_env.rs",
        ("BB_TINY_READBACK", "BB_TOGGLE2"),
        findings,
    )


def check_250_android_save_relay(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #250: Android Stage 7.05 save-relay and manifest template."""
    _require_tokens(
        root,
        250,
        "android/apk/src/save_relay.rs",
        ("SAVE_SLOT_MIN",),
        findings,
    )
    _require_tokens(
        root,
        250,
        "android/apk/java/org/uncharted/universal/Relay.java",
        ("package org.uncharted.universal;",),
        findings,
    )
    _require_tokens(
        root,
        250,
        "android/components.lock.json",
        ('"arm64-v8a"',),
        findings,
    )
    _require_tokens(
        root,
        250,
        "android/apk/AndroidManifest.xml.in",
        (
            "@PACKAGE_NAME@",
            "@APP_LABEL@",
            "@GAME_ID@",
            "uncharted-@GAME_ID@",
            "@PACKAGE_NAME@.saverelay.token",
        ),
        findings,
    )


def check_851_android_docs_and_cleanup(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #851: Android docs/licenses/build script and retired manifests absent."""
    for rel_path in (
        "android/README.md",
        "android/LICENSES.md",
        "android/apk/README.md",
        "android/scripts/build_apks.sh",
    ):
        _require_nonempty(root, 851, rel_path, findings)
    for retired in RETIRED_ANDROID_MANIFESTS:
        _require_absent(root, 851, retired, findings)


def check_930_msys2_and_ffmpeg(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #930: MSYS2 CLANG64 env, CI/README deps, and LGPL-2.1 FFmpeg."""
    _require_tokens(root, 930, "msys2-env.sh", ("MSYS2_ROOT",), findings)
    for rel_path in (
        ".github/workflows/build.yml",
        ".github/workflows/check.yml",
        "packaging/windows/README.md",
    ):
        _require_tokens(root, 930, rel_path, ("mingw-w64-clang-x86_64-",), findings)
    _require_tokens(root, 930, "packaging/windows/build_ffmpeg.sh", ("LGPL-2.1",), findings)


def check_823_codemap_and_docstrings(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #823: code-map hub index, launch/CLI anchors, retired path absent."""
    _require_tokens(
        root,
        823,
        "docs/code-map.md",
        ("hub_bundle.rs", "hub_discover.rs", "hub_service.rs"),
        findings,
    )
    _require_nonempty(root, 823, "crates/core/src/launch.rs", findings)
    _require_nonempty(root, 823, "crates/cli/src/main.rs", findings)
    _require_absent(root, 823, RETIRED_CODEMAP_PATH, findings)


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 71 Wave 5 checks and return the structured JSON report."""
    findings: list[dict[str, Any]] = []
    check_160_sully_vbo(root, findings)
    check_77_u2_acceptance(root, findings)
    check_78_u3_acceptance(root, findings)
    check_250_android_save_relay(root, findings)
    check_851_android_docs_and_cleanup(root, findings)
    check_930_msys2_and_ffmpeg(root, findings)
    check_823_codemap_and_docstrings(root, findings)

    by_issue = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
        if item["severity"] == "error":
            error_count += 1
        else:
            warning_count += 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "ok": error_count == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint supporting --root/--repo-root, --json, and --strict."""
    parser = argparse.ArgumentParser(
        description="Wave 71 Wave 5 static repository auditor."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        default=".",
        help="Repository root path to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit audit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding (error or warning) is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit: "
            f"{report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(
                f"[{item['severity'].upper()}] #{item['issue']} "
                f"{item['path']}: {item['message']}"
            )

    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
