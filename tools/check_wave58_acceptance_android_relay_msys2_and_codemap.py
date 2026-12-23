# Teaching guide — What it does: Audits Wave 58 Wave 5 acceptance, Android save-relay 3-APK lock, MSYS2 CLANG64 package hygiene, and stale docstring/code-map drift for #77, #78, #250, #851, #930, #823, and #828.
# How it fits: Pure Python 3 stdlib auditor with CI-safe non-strict report mode and strict synthetic-fixture gate mode.
# What to read next: tests/test_wave58_acceptance_android_relay_msys2_and_codemap.py and docs/wave58-campaign-soak-acceptance-and-platform-hygiene-plan.md.
#
# License: GPL-2.0-only
"""Wave 58 Wave 5 auditor for #77, #78, #250, #851, #930, #823, and #828."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 58
ISSUES = [77, 78, 250, 851, 930, 823, 828]
CHECKER_ISSUES = ISSUES

_PLAYTHROUGH_FIELDS = ("build", "game", "location", "preset", "avg_fps", "assertions")
_SAVE_RELAY_TAG = "v1.0.0-rc.3"
_SAVE_RELAY_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
_SAVE_RELAY_FLAGS = "--no-default-features --features ffi --target aarch64-linux-android"
_SAVE_RELAY_CONFIGS = (
    "packaging/save-relay/uncharted-1.json",
    "packaging/save-relay/uncharted-2.json",
    "packaging/save-relay/uncharted-3.json",
)
_LEGACY_BRIDGE_FILES = (
    "android/save_relay_bridge.h",
    "android/save_relay_bridge.cpp",
)
_MSYS2_MANIFEST_CANDIDATES = (
    "packaging/windows/msys2-clang64-deps.txt",
    "packaging/windows/install_msys2_deps.sh",
)
_LAUNCH_STALE_PATTERNS = (
    ("calls the second trait Game", "stale 'calls the second trait Game'"),
    ("BB_RESTART_COMMAND", "stale 'Not here yet: ... BB_RESTART_COMMAND'"),
    ("run.py", "deleted run.py reference"),
    ("runtime_services.c", "deleted runtime_services.c reference"),
)
_CORE_LIB_STALE_PHRASES = (
    ("The Slint app (`app/`, planned)", "stale planned Slint app docstring"),
    ("Pure Rust, no dependencies", "stale 'Pure Rust, no dependencies' claim"),
    ("#![allow(unused_variables)]", "stale skeleton #![allow(unused_variables)]"),
)
_INLINE_PACMAN_RE = re.compile(r"pacman\s+-S[^\n]*mingw-w64-clang-x86_64-")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _finding(
    code: str,
    issue: int,
    rel_path: str,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "severity": severity,
        "file": rel_path,
        "message": message,
    }


def _check_result(
    issue: int,
    findings: list[dict[str, Any]],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "issue": issue,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details or {},
    }


def _check_playthrough_acceptance(
    root: Path,
    issue: int,
    code_fields: str,
    code_readiness: str,
    game_label: str,
    blockers: tuple[str, ...],
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    logs_rel = "crates/core/src/logs.rs"
    logs = _read_text(root / logs_rel) or ""
    missing_fields = [field for field in _PLAYTHROUGH_FIELDS if field not in logs]
    if not logs or "playthrough.jsonl" not in logs or missing_fields:
        problems: list[str] = []
        if not logs:
            problems.append(f"missing {logs_rel}")
        elif "playthrough.jsonl" not in logs:
            problems.append("missing playthrough.jsonl")
        if missing_fields:
            problems.append(f"missing field(s): {', '.join(missing_fields)}")
        findings.append(
            _finding(
                code_fields,
                issue,
                logs_rel,
                f"{game_label} playthrough.jsonl contract gap: {'; '.join(problems)}.",
            )
        )

    doc_rel = "docs/handheld-acceptance.md"
    doc = _read_text(root / doc_rel) or _read_text(root / "docs/acceptance.md") or ""
    missing_items: list[str] = []
    if not doc:
        missing_items.append(f"missing {doc_rel}")
    else:
        if "BB_FRAME_STATS=1" not in doc:
            missing_items.append("BB_FRAME_STATS=1")
        if "save reload" not in doc.lower():
            missing_items.append("mid-game save reload")
        for blk in blockers:
            if blk not in doc:
                missing_items.append(f"blocker {blk}")
    if missing_items:
        findings.append(
            _finding(
                code_readiness,
                issue,
                doc_rel,
                f"{game_label} handheld acceptance tracking missing: {', '.join(missing_items)}.",
            )
        )

    return _check_result(issue, findings)


def check_77_mu2_handheld_acceptance_playthrough_contract(root: Path) -> dict[str, Any]:
    """Audit #77 U2 1.0 handheld acceptance playthrough.jsonl contract and blockers #109/#62."""
    return _check_playthrough_acceptance(
        root,
        77,
        "MU2_PLAYTHROUGH_JSONL_FIELD_MISSING",
        "MU2_ACCEPTANCE_READINESS_MISSING",
        "U2",
        ("#109", "#62"),
    )


def check_78_mu3_handheld_acceptance_playthrough_contract(root: Path) -> dict[str, Any]:
    """Audit #78 U3 1.0 handheld acceptance playthrough.jsonl contract and blockers #63/#64."""
    return _check_playthrough_acceptance(
        root,
        78,
        "MU3_PLAYTHROUGH_JSONL_FIELD_MISSING",
        "MU3_ACCEPTANCE_READINESS_MISSING",
        "U3",
        ("#63", "#64"),
    )


def check_250_android_705_save_relay_3apk_and_jni_lock(root: Path) -> dict[str, Any]:
    """Audit #250 save-relay v1.0.0-rc.3 pin, 3 thin APKs, authority isolation, and active JNI."""
    findings: list[dict[str, Any]] = []

    lock_rel = "android/components.lock.json"
    lock_raw = _read_text(root / lock_rel)
    lock_problems: list[str] = []
    if lock_raw is None:
        lock_problems.append(f"missing {lock_rel}")
    else:
        try:
            lock_data = json.loads(lock_raw)
        except json.JSONDecodeError:
            lock_data = None
            lock_problems.append("invalid JSON")
        if isinstance(lock_data, dict):
            relay = lock_data.get("save-relay") or lock_data.get("components", {}).get("save-relay")
            if not isinstance(relay, dict):
                lock_problems.append("missing save-relay entry")
            else:
                if relay.get("version") != _SAVE_RELAY_TAG and relay.get("tag") != _SAVE_RELAY_TAG:
                    lock_problems.append(f"version/tag must be {_SAVE_RELAY_TAG}")
                if relay.get("upstream_commit") != _SAVE_RELAY_COMMIT:
                    lock_problems.append(f"upstream_commit must be {_SAVE_RELAY_COMMIT}")
                if relay.get("build_from_source") is not True:
                    lock_problems.append("build_from_source must be true")
                flags = str(relay.get("cargo_flags") or relay.get("build_flags") or "")
                if _SAVE_RELAY_FLAGS not in flags:
                    lock_problems.append(f"missing cargo flags '{_SAVE_RELAY_FLAGS}'")
    if lock_problems:
        findings.append(
            _finding(
                "ANDROID_SAVE_RELAY_LOCK_DRIFT",
                250,
                lock_rel,
                f"save-relay lockfile drift: {'; '.join(lock_problems)}.",
            )
        )

    manifest_rel = "android/apk/AndroidManifest.xml.in"
    manifest = _read_text(root / manifest_rel) or ""
    build_sh_rel = "android/scripts/build_apks.sh"
    build_sh = _read_text(root / build_sh_rel) or ""
    auth_problems: list[str] = []
    if not manifest or "SharedTokenProvider" not in manifest:
        auth_problems.append(f"{manifest_rel} missing SharedTokenProvider")
    if not build_sh or "save-relay" not in build_sh:
        auth_problems.append(f"{build_sh_rel} missing save-relay build integration")

    authorities: set[str] = set()
    for cfg_rel in _SAVE_RELAY_CONFIGS:
        cfg_raw = _read_text(root / cfg_rel)
        if cfg_raw is None:
            auth_problems.append(f"missing {cfg_rel}")
            continue
        try:
            cfg = json.loads(cfg_raw)
        except json.JSONDecodeError:
            auth_problems.append(f"invalid JSON in {cfg_rel}")
            continue
        auth = cfg.get("provider_authority") or cfg.get("authority") or ""
        if not auth:
            auth_problems.append(f"{cfg_rel} missing provider_authority")
        elif auth in authorities:
            auth_problems.append(f"duplicate SharedTokenProvider authority '{auth}' in {cfg_rel}")
        else:
            authorities.add(auth)

    if auth_problems:
        findings.append(
            _finding(
                "ANDROID_SAVE_RELAY_MANIFEST_OR_AUTHORITY_DRIFT",
                250,
                manifest_rel,
                f"3-APK manifest/authority drift: {'; '.join(auth_problems)}.",
            )
        )

    jni_rel = "android/apk/native/save_relay_jni.c"
    if _read_text(root / jni_rel) is None:
        findings.append(
            _finding(
                "ANDROID_SAVE_RELAY_JNI_MISSING",
                250,
                jni_rel,
                f"Missing active JNI bridge {jni_rel}.",
            )
        )

    legacy_present = [rel for rel in _LEGACY_BRIDGE_FILES if (root / rel).is_file()]
    if legacy_present:
        findings.append(
            _finding(
                "ANDROID_LEGACY_SAVE_RELAY_BRIDGE_UNRETIRED",
                250,
                legacy_present[0],
                f"Unretired legacy save-relay bridge file(s): {', '.join(legacy_present)}.",
            )
        )

    return _check_result(250, findings)


def check_851_orphaned_single_apk_manifest_and_docs_cleanup(root: Path) -> dict[str, Any]:
    """Audit #851 orphaned single-APK manifest, driver test package paths, and Android docs."""
    findings: list[dict[str, Any]] = []

    orphan_rel = "android/apk/AndroidManifest.xml"
    orphan = _read_text(root / orphan_rel)
    if orphan is not None and (
        'package="org.uncharted.universal"' in orphan or "uncharted-u1" in orphan
    ):
        findings.append(
            _finding(
                "ANDROID_ORPHANED_SINGLE_APK_MANIFEST",
                851,
                orphan_rel,
                "Orphaned pre-split AndroidManifest.xml retains org.uncharted.universal / uncharted-u1.",
            )
        )

    driver_rel = "android/apk/src/driver.rs"
    driver = _read_text(root / driver_rel) or ""
    if "org.uncharted.universal" in driver:
        findings.append(
            _finding(
                "ANDROID_DRIVER_STALE_PACKAGE_PATH",
                851,
                driver_rel,
                "driver.rs retains stale org.uncharted.universal test package path.",
            )
        )

    android_readme_rel = "android/README.md"
    android_readme = _read_text(root / android_readme_rel) or ""
    if not android_readme or "save-relay" not in android_readme:
        findings.append(
            _finding(
                "ANDROID_README_MISSING_SAVE_RELAY",
                851,
                android_readme_rel,
                "android/README.md is missing or omits save-relay.",
            )
        )

    apk_readme_rel = "android/apk/README.md"
    apk_readme = _read_text(root / apk_readme_rel) or ""
    if "Stages 7.04-7.06" in apk_readme:
        findings.append(
            _finding(
                "ANDROID_APK_README_STALE_STAGES",
                851,
                apk_readme_rel,
                "android/apk/README.md retains stale 'Stages 7.04-7.06' placeholder prose.",
            )
        )

    return _check_result(851, findings)


def check_930_msys2_clang64_pacman_deps_single_source(root: Path) -> dict[str, Any]:
    """Audit #930 single-source MSYS2 CLANG64 pacman dependency manifest across CI and docs."""
    findings: list[dict[str, Any]] = []

    manifest_rel: str | None = None
    manifest_text = ""
    for cand in _MSYS2_MANIFEST_CANDIDATES:
        text = _read_text(root / cand)
        if text is not None:
            manifest_rel = cand
            manifest_text = text
            break

    if manifest_rel is None or (
        "mingw-w64-clang-x86_64-" not in manifest_text
        or "make" not in manifest_text
        or "nasm" not in manifest_text
    ):
        findings.append(
            _finding(
                "MSYS2_SHARED_DEPS_MANIFEST_MISSING",
                930,
                manifest_rel or _MSYS2_MANIFEST_CANDIDATES[0],
                "Missing shared MSYS2 CLANG64 package manifest/script with mingw-w64-clang-x86_64-*, make, and nasm.",
            )
        )

    ref_name = Path(manifest_rel).name if manifest_rel else "msys2-clang64-deps.txt"
    targets = (
        ".github/workflows/build.yml",
        ".github/workflows/check.yml",
        "packaging/windows/README.md",
    )
    drifts: list[str] = []
    for rel in targets:
        text = _read_text(root / rel)
        if text is None:
            drifts.append(f"missing {rel}")
        else:
            if _INLINE_PACMAN_RE.search(text):
                drifts.append(f"{rel} has inline pacman mingw-w64-clang-x86_64-* list")
            elif ref_name not in text:
                drifts.append(f"{rel} does not reference {ref_name}")
    if drifts:
        findings.append(
            _finding(
                "MSYS2_CI_OR_DOCS_DRIFT",
                930,
                targets[0],
                f"MSYS2 dependency drift: {'; '.join(drifts)}.",
            )
        )

    return _check_result(930, findings)


def check_823_stale_launch_cli_docstrings_and_hub_discover_codemap(root: Path) -> dict[str, Any]:
    """Audit #823 stale launch.rs docstrings, CLI playtest usage, and hub_discover.rs codemap."""
    findings: list[dict[str, Any]] = []

    launch_rel = "crates/core/src/launch.rs"
    launch = _read_text(root / launch_rel)
    if launch is None:
        findings.append(
            _finding("LAUNCH_RS_STALE_DOCSTRING", 823, launch_rel, f"Missing {launch_rel}.")
        )
    else:
        hits = [desc for phrase, desc in _LAUNCH_STALE_PATTERNS if phrase in launch]
        if hits:
            findings.append(
                _finding(
                    "LAUNCH_RS_STALE_DOCSTRING",
                    823,
                    launch_rel,
                    f"launch.rs retains stale docstring(s): {', '.join(hits)}.",
                )
            )

    cli_rel = "crates/cli/src/main.rs"
    cli = _read_text(root / cli_rel) or ""
    if not cli or "playtest" not in cli:
        findings.append(
            _finding(
                "CLI_MAIN_MISSING_PLAYTEST_USAGE",
                823,
                cli_rel,
                "crates/cli/src/main.rs missing playtest subcommand in usage block.",
            )
        )

    codemap_rel = "docs/code-map.md"
    codemap = _read_text(root / codemap_rel) or ""
    missing_hub = [
        name
        for name in ("hub_bundle.rs", "hub_service.rs", "hub_discover.rs")
        if name not in codemap
    ]
    if missing_hub:
        findings.append(
            _finding(
                "CODEMAP_MISSING_HUB_DISCOVER",
                823,
                codemap_rel,
                f"docs/code-map.md missing hub test file(s): {', '.join(missing_hub)}.",
            )
        )

    return _check_result(823, findings)


def check_828_stale_core_runtime_root_docstrings_and_app_vm_codemap(root: Path) -> dict[str, Any]:
    """Audit #828 stale core/runtime root docstrings and omitted app/src/vm/* codemap entries."""
    findings: list[dict[str, Any]] = []

    core_lib_rel = "crates/core/src/lib.rs"
    core_lib = _read_text(root / core_lib_rel)
    if core_lib is None:
        findings.append(
            _finding("CORE_LIB_STALE_DOCSTRING", 828, core_lib_rel, f"Missing {core_lib_rel}.")
        )
    else:
        hits = [desc for phrase, desc in _CORE_LIB_STALE_PHRASES if phrase in core_lib]
        if hits:
            findings.append(
                _finding(
                    "CORE_LIB_STALE_DOCSTRING",
                    828,
                    core_lib_rel,
                    f"crates/core/src/lib.rs retains stale text: {', '.join(hits)}.",
                )
            )

    runtime_checks: tuple[tuple[str, tuple[str, ...]], ...] = (
        (
            "crates/runtime/src/lib.rs",
            (
                "guest savedata ABI and loader are still pending",
                "no game loader yet",
                "# Remaining planned modules",
            ),
        ),
        ("crates/runtime/Cargo.toml", ("Only `--probe` is built",)),
        ("crates/runtime/src/memory/linux.rs", ("src/runtime_fault.c",)),
        ("crates/runtime/src/memory.rs", ("macOS and iOS build the table only",)),
    )
    rt_hits: list[str] = []
    for rel, phrases in runtime_checks:
        text = _read_text(root / rel)
        if text is None:
            rt_hits.append(f"missing {rel}")
            continue
        for phrase in phrases:
            if phrase in text:
                rt_hits.append(f"{rel}: '{phrase}'")
    if rt_hits:
        findings.append(
            _finding(
                "RUNTIME_ROOT_STALE_DOCSTRING",
                828,
                "crates/runtime/src/lib.rs",
                f"Runtime root docstring drift: {'; '.join(rt_hits)}.",
            )
        )

    codemap_rel = "docs/code-map.md"
    codemap = _read_text(root / codemap_rel) or ""
    missing_vm = [
        entry
        for entry in ("app/src/vm/about.rs", "app/src/vm/fleet.rs", "app/src/vm/mod.rs")
        if entry not in codemap
    ]
    if missing_vm:
        findings.append(
            _finding(
                "CODEMAP_MISSING_APP_VM_FILES",
                828,
                codemap_rel,
                f"docs/code-map.md missing app/src/vm entry/entries: {', '.join(missing_vm)}.",
            )
        )

    return _check_result(828, findings)


def run_audit(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 58 Wave 5 checks against repo_root and return structured JSON report."""
    checks = [
        check_77_mu2_handheld_acceptance_playthrough_contract(repo_root),
        check_78_mu3_handheld_acceptance_playthrough_contract(repo_root),
        check_250_android_705_save_relay_3apk_and_jni_lock(repo_root),
        check_851_orphaned_single_apk_manifest_and_docs_cleanup(repo_root),
        check_930_msys2_clang64_pacman_deps_single_source(repo_root),
        check_823_stale_launch_cli_docstrings_and_hub_discover_codemap(repo_root),
        check_828_stale_core_runtime_root_docstrings_and_app_vm_codemap(repo_root),
    ]
    finding_count = sum(c["finding_count"] for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(repo_root),
        "passed": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} Wave 5 Audit ({report['repo_root']}): "
        f"{'PASS' if report['passed'] else 'FINDINGS'} ({report['finding_count']} finding(s))"
    ]
    for chk in report["checks"]:
        status = "OK" if chk["passed"] else f"{chk['finding_count']} finding(s)"
        lines.append(f"  #{chk['issue']}: {status}")
        for f in chk["findings"]:
            lines.append(f"    - [{f['code']}] {f['file']}: {f['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 58 Wave 5 auditor (#77, #78, #250, #851, #930, #823, #828)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict", action="store_true", help="Exit 1 when any finding is present."
    )
    args = parser.parse_args(argv)

    report = run_audit(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
