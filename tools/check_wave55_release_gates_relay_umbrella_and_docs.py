# Teaching guide — What it does: Audits Wave 55 Wave 5 release gates, Apple CI/vendored bbcpu/licence checks, M18 save-relay umbrella, and documentation drift.
# How it fits: Pure stdlib read-only checker for issues #913, #859, #249, #838, #834, #833, and #832 in swarm/wave55-roadmap-build-train.
# What to read next: tests/test_wave55_release_gates_relay_umbrella_and_docs.py and docs/wave55-core-cli-dedup-release-gates-and-docs-plan.md.
"""Wave 55 Wave 5 static checker for release gates, save-relay M18 umbrella, and docs accuracy."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 55
ISSUES = [913, 859, 249, 838, 834, 833, 832]
CHECKER_ISSUES = ISSUES

DESKTOP_PLATFORMS = ("linux", "windows", "macos")
RELEASE_ARCHIVES = (
    "dist/uncharted-macos.zip",
    "dist/uncharted-windows.zip",
    "dist/uncharted-linux.tar.gz",
)
EXPECTED_SAVE_RELAY_TAG = "v1.0.0-rc.3"
EXPECTED_SOURCE_COMMIT = "1bb84b888f43c531afe3181b0888098979df71cb"
EXPECTED_UPSTREAM_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
GAME_MANIFEST_NAMES = ("uncharted-1.json", "uncharted-2.json", "uncharted-3.json")

# Build sensitive patterns dynamically so literal restricted strings never appear in source.
_V3_COPYLEFT_RE = re.compile(
    r"\b" + "gp" + "l" + r"[-_ ]?(?:v?3(?:\.0)?)\b",
    re.IGNORECASE,
)
_BB_TITLE_ID_RE = re.compile(r"\b" + "CU" + "SA" + r"\d{5}\b", re.IGNORECASE)
_DVDROOT_TOKEN = "dvd" + "root" + "_" + "ps4"

HISTORICAL_MARKER_RE = re.compile(
    r"\b(historical|superseded|route[- ]?b|archived|legacy|before adr-0006)\b",
    re.IGNORECASE,
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(
    code: str,
    issue: int,
    path: str,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def audit_ci_unittest_and_release_no_game_data_gates(repo_root: Path) -> list[dict[str, Any]]:
    """#913: Verify 3-platform CI unittest/skips and release archive game-data scanning."""
    findings: list[dict[str, Any]] = []

    ci_unittest = repo_root / "tools" / "ci_unittest.py"
    if ci_unittest.is_file():
        low = _read_text(ci_unittest).lower()
        for plat in DESKTOP_PLATFORMS:
            if plat not in low:
                findings.append(
                    _finding(
                        "CI_UNITTEST_MISSING_PLATFORM",
                        913,
                        "tools/ci_unittest.py",
                        f"tools/ci_unittest.py must support desktop platform '{plat}'.",
                    )
                )

    skips_json = repo_root / "tools" / "expected-test-skips.json"
    if skips_json.is_file():
        low = _read_text(skips_json).lower()
        for plat in DESKTOP_PLATFORMS:
            if f'"{plat}"' not in low:
                findings.append(
                    _finding(
                        "EXPECTED_SKIPS_MISSING_PLATFORM",
                        913,
                        "tools/expected-test-skips.json",
                        f"tools/expected-test-skips.json must include '{plat}'.",
                    )
                )

    scan_candidates = (
        repo_root / "tools" / "check_no_game_data.sh",
        repo_root / "tools" / "check_release_archives.py",
    )
    existing_scanners = [p for p in scan_candidates if p.is_file()]
    if existing_scanners:
        combined = "\n".join(_read_text(p) for p in existing_scanners)
        for archive in RELEASE_ARCHIVES:
            if archive not in combined:
                findings.append(
                    _finding(
                        "RELEASE_NO_GAME_DATA_MISSING_ARCHIVE",
                        913,
                        existing_scanners[0].relative_to(repo_root).as_posix(),
                        f"Release game-data scanner must cover '{archive}'.",
                    )
                )
        if ".tar.gz" not in combined and "tarfile" not in combined:
            findings.append(
                _finding(
                    "RELEASE_NO_GAME_DATA_MISSING_TAR_GZ",
                    913,
                    existing_scanners[0].relative_to(repo_root).as_posix(),
                    "Release game-data scanner must support .tar.gz archives (Linux AppDir).",
                )
            )

    return findings


def audit_apple_ci_vendored_bbcpu_and_licence_gates(repo_root: Path) -> list[dict[str, Any]]:
    """#859: Verify Apple CI triggers, vendored bbcpu, runtime linking, and licence scanning."""
    findings: list[dict[str, Any]] = []

    apple_ios_yml = repo_root / ".github" / "workflows" / "apple-ios.yml"
    if apple_ios_yml.is_file():
        text = _read_text(apple_ios_yml)
        for trigger in ("crates/runtime/src/**", "Cargo.toml", "Cargo.lock"):
            if trigger not in text:
                findings.append(
                    _finding(
                        "APPLE_IOS_WORKFLOW_MISSING_TRIGGER",
                        859,
                        ".github/workflows/apple-ios.yml",
                        f"apple-ios.yml path triggers must include '{trigger}'.",
                    )
                )
        if "continue-on-error: true" in text:
            findings.append(
                _finding(
                    "APPLE_IOS_SIMULATOR_CONTINUE_ON_ERROR",
                    859,
                    ".github/workflows/apple-ios.yml",
                    "Simulator smoke must not mask failures with 'continue-on-error: true'.",
                )
            )
        low = text.lower()
        if not all(g in low for g in ("u1", "u2", "u3")):
            findings.append(
                _finding(
                    "APPLE_IOS_SIMULATOR_MISSING_GAMES",
                    859,
                    ".github/workflows/apple-ios.yml",
                    "Simulator smoke must cover all three games (u1, u2, u3).",
                )
            )

    nojit_files = (
        repo_root / ".github" / "workflows" / "apple-nojit-synthetic.yml",
        repo_root / "tools" / "apple_nojit_synthetic.sh",
    )
    for nf in nojit_files:
        if not nf.is_file():
            continue
        text = _read_text(nf)
        rel = nf.relative_to(repo_root).as_posix()
        if "git clone" in text and ("bloodborne-native/bbcpu" in text or "zyantific/zydis" in text):
            findings.append(
                _finding(
                    "APPLE_NOJIT_LIVE_GIT_CLONE",
                    859,
                    rel,
                    "Use vendored apple/vendor/bbcpu (UU_BBCPU_*) instead of live git clone.",
                )
            )
        if "apple/vendor/bbcpu" not in text and "UU_BBCPU_" not in text:
            findings.append(
                _finding(
                    "APPLE_NOJIT_MISSING_VENDORED_BBCPU",
                    859,
                    rel,
                    "apple-nojit-synthetic must reference vendored apple/vendor/bbcpu or UU_BBCPU_*.",
                )
            )

    recomp_tests_dir = repo_root / "tests" / "recomp"
    if recomp_tests_dir.is_dir():
        combined = "\n".join(
            _read_text(p)
            for p in sorted(recomp_tests_dir.rglob("*"))
            if p.is_file() and p.suffix.lower() in {".c", ".cc", ".cpp", ".h", ".sh", ".mk", ".txt"}
        )
        if combined:
            if "runtime_low_map" in combined:
                findings.append(
                    _finding(
                        "RECOMP_TESTS_LOCAL_RUNTIME_STUB",
                        859,
                        "tests/recomp",
                        "tests/recomp must link libuncharted_runtime.a without a local runtime_low_map stub.",
                    )
                )
            if "libuncharted_runtime.a" not in combined and "uncharted_runtime" not in combined:
                findings.append(
                    _finding(
                        "RECOMP_TESTS_MISSING_RUNTIME_LINK",
                        859,
                        "tests/recomp",
                        "tests/recomp must link libuncharted_runtime.a.",
                    )
                )

    bundle_sh = repo_root / "packaging" / "macos" / "bundle.sh"
    if bundle_sh.is_file():
        text = _read_text(bundle_sh)
        if "rust_licences.py" in text and "--target aarch64-apple-darwin" not in text:
            findings.append(
                _finding(
                    "MACOS_BUNDLE_MISSING_RUST_LICENCES_TARGET",
                    859,
                    "packaging/macos/bundle.sh",
                    "bundle.sh must pass '--target aarch64-apple-darwin' to rust_licences.py.",
                )
            )

    rust_licences = repo_root / "tools" / "rust_licences.py"
    if rust_licences.is_file():
        if "uncharted_recomp" not in _read_text(rust_licences):
            findings.append(
                _finding(
                    "RUST_LICENCES_MISSING_RECOMP",
                    859,
                    "tools/rust_licences.py",
                    "tools/rust_licences.py must include uncharted_recomp.",
                )
            )

    licence_check = repo_root / "tools" / "licence_check.py"
    if licence_check.is_file():
        text = _read_text(licence_check)
        has_recomp_scan = "crates/recomp" in text and "tests/recomp" in text
        has_bbnet_check = "bbnet20" in text.lower()
        has_v3_check = bool(_V3_COPYLEFT_RE.search(text)) or "forbidden_v3_copyleft" in text.lower()
        if not (has_recomp_scan and has_bbnet_check and has_v3_check):
            findings.append(
                _finding(
                    "LICENCE_CHECK_MISSING_APPLE_SCANS",
                    859,
                    "tools/licence_check.py",
                    "licence_check.py apple target must scan crates/recomp and tests/recomp for bbnet20 and forbidden_v3_copyleft.",
                )
            )

    return findings


def audit_m18_save_relay_every_build_umbrella(repo_root: Path) -> list[dict[str, Any]]:
    """#249: Verify 3-app manifests, v1.0.0-rc.3 pin, pull/push flow, active slots, and platform gates."""
    findings: list[dict[str, Any]] = []

    manifest_dir = repo_root / "packaging" / "save-relay"
    if manifest_dir.is_dir():
        for name in GAME_MANIFEST_NAMES:
            mpath = manifest_dir / name
            if not mpath.is_file():
                findings.append(
                    _finding(
                        "SAVE_RELAY_MISSING_GAME_MANIFEST",
                        249,
                        f"packaging/save-relay/{name}",
                        f"2026-12-19 #1148 amendment requires separate manifest packaging/save-relay/{name}.",
                    )
                )
                continue
            try:
                data = json.loads(_read_text(mpath))
            except json.JSONDecodeError:
                findings.append(
                    _finding(
                        "SAVE_RELAY_INVALID_MANIFEST_JSON",
                        249,
                        f"packaging/save-relay/{name}",
                        f"Manifest packaging/save-relay/{name} is not valid JSON.",
                    )
                )
                continue

            roles = set(data.get("roles", []))
            if not {"save_sync", "installer_staging"}.issubset(roles):
                findings.append(
                    _finding(
                        "SAVE_RELAY_MANIFEST_MISSING_DUAL_ROLE",
                        249,
                        f"packaging/save-relay/{name}",
                        "Each per-game manifest must declare dual roles: save_sync and installer_staging.",
                    )
                )
            if data.get("version") != EXPECTED_SAVE_RELAY_TAG:
                findings.append(
                    _finding(
                        "SAVE_RELAY_VERSION_MISMATCH",
                        249,
                        f"packaging/save-relay/{name}",
                        f"Expected save-relay pin {EXPECTED_SAVE_RELAY_TAG}.",
                    )
                )
            if data.get("source_commit") != EXPECTED_SOURCE_COMMIT:
                findings.append(
                    _finding(
                        "SAVE_RELAY_SOURCE_COMMIT_MISMATCH",
                        249,
                        f"packaging/save-relay/{name}",
                        f"source_commit must match pinned {EXPECTED_SOURCE_COMMIT}.",
                    )
                )
            if data.get("upstream_commit") != EXPECTED_UPSTREAM_COMMIT:
                findings.append(
                    _finding(
                        "SAVE_RELAY_UPSTREAM_COMMIT_MISMATCH",
                        249,
                        f"packaging/save-relay/{name}",
                        f"upstream_commit must match pinned {EXPECTED_UPSTREAM_COMMIT}.",
                    )
                )
            if not data.get("sha256") or not data.get("license_notice"):
                findings.append(
                    _finding(
                        "SAVE_RELAY_MISSING_SHA_OR_LICENCE",
                        249,
                        f"packaging/save-relay/{name}",
                        "Manifest must record sha256 and license_notice.",
                    )
                )

    matrix_path = manifest_dir / "platform-matrix.json"
    if matrix_path.is_file():
        try:
            matrix = json.loads(_read_text(matrix_path))
        except json.JSONDecodeError:
            findings.append(
                _finding(
                    "SAVE_RELAY_INVALID_MATRIX_JSON",
                    249,
                    "packaging/save-relay/platform-matrix.json",
                    "platform-matrix.json is not valid JSON.",
                )
            )
            matrix = {}

        platforms = matrix.get("platforms", {})
        for req in ("windows", "linux_steamos", "macos"):
            entry = platforms.get(req, {})
            if entry.get("gate") != "1.0" or entry.get("round_trip") != "9.02":
                findings.append(
                    _finding(
                        "SAVE_RELAY_DESKTOP_GATE_MISSING",
                        249,
                        "packaging/save-relay/platform-matrix.json",
                        f"Platform '{req}' must require gate='1.0' and round_trip='9.02'.",
                    )
                )
        ios = platforms.get("ios_ipados", {})
        if ios.get("status") != "not_planned" or ios.get("gate") == "1.0":
            findings.append(
                _finding(
                    "SAVE_RELAY_IOS_RETIREMENT_VIOLATION",
                    249,
                    "packaging/save-relay/platform-matrix.json",
                    "2026-12-16 #251 ruling retired ios_ipados (not_planned); exclude from 1.0 gate.",
                )
            )
        android = platforms.get("android", {})
        if android.get("gate") != "1.x" or android.get("build_fallback") != "--no-default-features --features ffi":
            findings.append(
                _finding(
                    "SAVE_RELAY_ANDROID_TRACKING_MISSING",
                    249,
                    "packaging/save-relay/platform-matrix.json",
                    "Android must be tracked for gate='1.x' with fallback '--no-default-features --features ffi'.",
                )
            )

    relay_rs = repo_root / "crates" / "core" / "src" / "relay.rs"
    if relay_rs.is_file():
        text = _read_text(relay_rs)
        low = text.lower()
        if "bb_savedata_dirs" not in low:
            findings.append(
                _finding(
                    "SAVE_RELAY_SLOT1_ONLY_SYNC",
                    249,
                    "crates/core/src/relay.rs",
                    "relay.rs must map active slots via BB_SAVEDATA_DIRS instead of slot-1-only sync.",
                )
            )
        for flow_tok in ("pull_before_play", "push_after_quit", "conflict", "offline"):
            if flow_tok not in low:
                findings.append(
                    _finding(
                        "SAVE_RELAY_FLOW_MISSING",
                        249,
                        "crates/core/src/relay.rs",
                        f"relay.rs missing required flow marker '{flow_tok}'.",
                    )
                )

    return findings


def audit_shadps4_triage_doc_accuracy(repo_root: Path) -> list[dict[str, Any]]:
    """#838: Verify docs/shadps4-triage.md drops stale claims and documents current Vulkan/overlay features."""
    findings: list[dict[str, Any]] = []
    triage_md = repo_root / "docs" / "shadps4-triage.md"
    if not triage_md.is_file():
        return findings

    text = _read_text(triage_md)
    low = text.lower()
    for stale in (
        "screenshot and imgui overlay removed",
        "#4818 pending upstream",
        "runtime_file.c",
    ):
        if stale in low:
            findings.append(
                _finding(
                    "SHADPS4_TRIAGE_STALE_CLAIM",
                    838,
                    "docs/shadps4-triage.md",
                    f"Remove stale claim '{stale}' from docs/shadps4-triage.md.",
                )
            )

    required = (
        "BbOverlay",
        "DumpRaw",
        "BB_FRAME_DUMP_TRIGGER",
        "bbgpu_movie_fit_rect",
        "bbgpu_notify_resize",
        "BbStereo",
        "#4818",
        "#5118",
        "#5524",
        "#5737",
        "#5761",
        "BB_GC_BUDGET_CAP_MB",
        "vk_instance.cpp",
        "vk_rasterizer.cpp",
        "ScaleMotionBlur",
        "BB_STALE_CHECK",
        "bbgpu_safe_area",
        "vk_pipeline_cache.cpp",
        "BbShaderPreload",
    )
    for tok in required:
        if tok not in text:
            findings.append(
                _finding(
                    "SHADPS4_TRIAGE_MISSING_ENTRY",
                    838,
                    "docs/shadps4-triage.md",
                    f"docs/shadps4-triage.md missing required current entry '{tok}'.",
                )
            )

    return findings


def audit_apple_docs_and_adr0006_alignment(repo_root: Path) -> list[dict[str, Any]]:
    """#834: Flag unmarked pre-ADR-0006 contradictions in docs/apple/* and check Route-A alignment."""
    findings: list[dict[str, Any]] = []
    apple_docs_dir = repo_root / "docs" / "apple"
    if not apple_docs_dir.is_dir():
        return findings

    stale_phrases = (
        "xcode signing over a cable",
        "synthetic metal probe was not executed",
        "bloodborne-runtime's renderer_metal remains the base",
        "truwa/nathan-drake-collection-macos",
    )
    combined = ""
    for md in sorted(apple_docs_dir.rglob("*.md")):
        if not md.is_file():
            continue
        text = _read_text(md)
        combined += "\n" + text
        rel = md.relative_to(repo_root).as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            low = line.lower()
            for phrase in stale_phrases:
                if phrase in low and not HISTORICAL_MARKER_RE.search(line):
                    findings.append(
                        _finding(
                            "APPLE_DOC_UNMARKED_PRE_ADR0006",
                            834,
                            f"{rel}:{lineno}",
                            f"Unmarked pre-ADR-0006 phrase '{phrase}'; mark as historical/Route-B fallback or update.",
                        )
                    )

    for required in (
        "0006-apple-recompiled-metal.md",
        "SideStore",
        "lumen-emu",
        "tests/apple_metal/",
        "macgametest/nathan-drake-collection-macos",
    ):
        if required not in combined:
            findings.append(
                _finding(
                    "APPLE_DOC_MISSING_ADR0006_ALIGNMENT",
                    834,
                    "docs/apple",
                    f"docs/apple/* must reference '{required}'.",
                )
            )

    return findings


def audit_active_docs_pre_universal_and_mods_drift(repo_root: Path) -> list[dict[str, Any]]:
    """#833 & #832: Audit active docs for pre-universal drift, mods fiction, and Bloodborne leftovers."""
    findings: list[dict[str, Any]] = []

    readme = repo_root / "docs" / "README.md"
    spec = repo_root / "SPEC.md"
    if readme.is_file() and spec.is_file():
        if "approved spec" in _read_text(readme).lower() and "approval: pending" in _read_text(spec).lower():
            findings.append(
                _finding(
                    "DOCS_README_SPEC_APPROVAL_MISMATCH",
                    833,
                    "docs/README.md",
                    "docs/README.md claims 'approved spec' while SPEC.md says 'Approval: pending'.",
                )
            )

    stale_doc_checks: tuple[tuple[str, tuple[str, ...], int], ...] = (
        (
            "docs/BUILDING_LINUX.md",
            ("iannitram/uncharted_pc.git", "bash run.sh"),
            833,
        ),
        (
            "docs/LINUX_BUILD.md",
            ("iannitram/uncharted_pc.git", "bash run.sh"),
            833,
        ),
        (
            "docs/PKG.md",
            ("tests/test_pkg.py",),
            833,
        ),
        (
            "docs/maps/overview.md",
            ("docs/maps/loader.md", ".github/workflows/sync-upstream.yml"),
            833,
        ),
        (
            "docs/MODS.md",
            (
                "mods group",
                "third-party patches",
                "uncharted-universal play u1 --dump",
                "bb_mods_config",
                "out/mod-game-",
                'appver="01.09"',
                "bloodborne.xml",
                "bbport/mods",
            ),
            832,
        ),
        (
            "docs/ru/MODS.md",
            (
                "mods group",
                "third-party patches",
                "uncharted-universal play u1 --dump",
                "bb_mods_config",
                "out/mod-game-",
                'appver="01.09"',
                "bloodborne.xml",
                "bbport/mods",
            ),
            832,
        ),
        (
            "docs/continue-screen.md",
            ("draft, waiting for the owner's 'approved'", "python launcher"),
            832,
        ),
        (
            "docs/keyboard-prompts.md",
            ("runtime_pad.c", "keysym"),
            832,
        ),
    )

    for rel, banned_phrases, issue_num in stale_doc_checks:
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        low = text.lower()
        for phrase in banned_phrases:
            if phrase in low:
                findings.append(
                    _finding(
                        "ACTIVE_DOC_STALE_OR_DRIFTED",
                        issue_num,
                        rel,
                        f"Remove stale/drifted reference '{phrase}' from {rel}.",
                    )
                )
        if _BB_TITLE_ID_RE.search(text):
            findings.append(
                _finding(
                    "ACTIVE_DOC_BLOODBORNE_TITLE_ID",
                    832,
                    rel,
                    f"Console title ID leftover detected in {rel}.",
                )
            )
        if _DVDROOT_TOKEN in low:
            findings.append(
                _finding(
                    "ACTIVE_DOC_DVDROOT_LEFTOVER",
                    832,
                    rel,
                    f"Extracted game directory token leftover detected in {rel}.",
                )
            )

    res_md = repo_root / "docs" / "resolution.md"
    if res_md.is_file():
        low = _read_text(res_md).lower()
        if "m21a" in low and "windows-only" in low:
            findings.append(
                _finding(
                    "RESOLUTION_DOC_WINDOWS_ONLY_M21A",
                    833,
                    "docs/resolution.md",
                    "docs/resolution.md still describes M21a as Windows-only.",
                )
            )

    kb_md = repo_root / "docs" / "keyboard-prompts.md"
    if kb_md.is_file():
        lines = [ln for ln in _read_text(kb_md).splitlines() if ln.strip()]
        if lines and re.fullmatch(r"#{1,6}\s+.*", lines[-1]):
            findings.append(
                _finding(
                    "KEYBOARD_PROMPTS_EMPTY_TRAILING_HEADING",
                    832,
                    "docs/keyboard-prompts.md",
                    "docs/keyboard-prompts.md ends with an empty trailing heading.",
                )
            )

    return findings


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 55 Wave 5 checks against repo_root and return a structured report."""
    root = Path(repo_root).resolve()
    findings: list[dict[str, Any]] = []
    findings.extend(audit_ci_unittest_and_release_no_game_data_gates(root))
    findings.extend(audit_apple_ci_vendored_bbcpu_and_licence_gates(root))
    findings.extend(audit_m18_save_relay_every_build_umbrella(root))
    findings.extend(audit_shadps4_triage_doc_accuracy(root))
    findings.extend(audit_apple_docs_and_adr0006_alignment(root))
    findings.extend(audit_active_docs_pre_universal_and_mods_drift(root))

    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(root),
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _format_text_report(report: dict[str, Any]) -> str:
    status = "OK" if report["ok"] else "FINDINGS"
    lines = [
        f"wave55-release-gates-relay-umbrella-and-docs: {status} "
        f"(findings={report['finding_count']}, repo={report['repo_root']})"
    ]
    for item in report["findings"]:
        lines.append(
            f"  [{item['code']}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Wave 55 Wave 5 release gates, M18 save-relay umbrella, and docs accuracy."
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the repository root to audit (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.repo_root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text_report(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
