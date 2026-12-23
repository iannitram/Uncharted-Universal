# Teaching guide — What it does: Audits Wave 56 Wave 5 repo contracts for uu-recomp core reuse (#946), Apple-gated cc/API_VERSION (#944), iOS sim recomp tests (#860), Mac-hub iOS Dropbox staging/OAuth (#858), PIPELINE/ARCHITECTURE doc parity (#848), Stage 0.01 cleanup (#821), and governance rules (#23).
# How it fits: Pure Python 3 stdlib auditor with CI-safe non-strict report mode and strict synthetic-fixture gate mode under GPL-2.0-only.
# What to read next: tests/test_wave56_apple_recomp_ios_staging_pipeline_and_rules.py and docs/wave56-l10n-m19-android-apple-recomp-and-governance-plan.md.
"""Wave 56 Wave 5 auditor for #946, #944, #860, #858, #848, #821, and #23."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 56
ISSUES = [946, 944, 860, 858, 848, 821, 23]
CHECKER_ISSUES = ISSUES

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot" + "_ps4"
_PS4_SELF_MAGIC_BYTES = b"\x4f\x15\x3d\x1d"

_STALE_PIPELINE_PHRASES = (
    "refreshed 2026-11-06",
    "retain the legacy C/C++/Python path",
    "every command still says not built",
    "Apple and Android engine/app adoption is still planned",
)
_STALE_ARCH_PHRASES = (
    "The launcher is GTK4 on Linux and Tkinter on Windows",
)
_STALE_BUG_REPORT_PHRASES = (
    "in the Linux port",
    "Advanced -> Copy log for GitHub",
)
_UNLOCK_60_PLUS_RE = re.compile(r"\b(?:unlock|uncap(?:ped)?)\s+(?:past|above|beyond)\s+60\s*fps\b|\b(?:80|120)\s*fps\s+(?:default|supported|target)\b", re.IGNORECASE)
_APPLE_CC_HEADER_RE = re.compile(
    r"\[target\.'cfg\(all\(target_vendor\s*=\s*\"apple\",\s*target_arch\s*=\s*\"aarch64\"\)\)'\.build-dependencies\]"
)
_UNCOND_BUILD_DEPS_RE = re.compile(r"(?ms)^\[build-dependencies\]\s*(.*?)(?=^\[|\Z)")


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


def _check_result(issue: int, findings: list[dict[str, Any]], details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "issue": issue,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details or {},
    }


def check_946_uu_recomp_reuse_and_single_parse(root: Path) -> dict[str, Any]:
    """Audit #946 uu-recomp core dump resolution, CLI flag parsing, and single-parse recomp_inputs_from_image."""
    findings: list[dict[str, Any]] = []

    main_rel = "crates/recomp/src/main.rs"
    guard_rel = "crates/recomp/src/guard.rs"
    link_rel = "crates/core/src/link.rs"
    main_text = _read_text(root / main_rel)
    guard_text = _read_text(root / guard_rel)
    link_text = _read_text(root / link_rel)

    if main_text is None:
        findings.append(_finding("RECOMP_MAIN_MISSING", 946, main_rel, f"Missing {main_rel}."))
    else:
        if "DEFAULT_GAME_DIR" in main_text and ("~/Games/shadps4 games/" in main_text or _TITLE_ID_RE.search(main_text)):
            findings.append(
                _finding(
                    "RECOMP_HARDCODED_GAME_DIR",
                    946,
                    main_rel,
                    "main.rs hardcodes DEFAULT_GAME_DIR with local shadps4 path or title ID.",
                )
            )
        if "game_dir.join(args.game.executable())" in main_text:
            findings.append(
                _finding(
                    "RECOMP_BYPASSES_CORE_DUMP_RESOLVER",
                    946,
                    main_rel,
                    "main.rs bypasses setup::dump_folder / prepare::locate / uses_own_eboot with game_dir.join(args.game.executable()).",
                )
            )
        if not any(tok in main_text for tok in ("setup::dump_folder", "prepare::locate", "uses_own_eboot")):
            findings.append(
                _finding(
                    "RECOMP_MISSING_CORE_LOCATE",
                    946,
                    main_rel,
                    "main.rs does not call setup::dump_folder, prepare::locate, or uses_own_eboot.",
                )
            )
        if "strip_prefix(\"--\")" not in main_text and "split_once('=')" not in main_text and "split_once(\"=\")" not in main_text:
            findings.append(
                _finding(
                    "RECOMP_CLI_FLAG_VALUE_GUARD_MISSING",
                    946,
                    main_rel,
                    "main.rs CLI parser does not handle --flag=value splitting / missing-value guard.",
                )
            )
        if "load_image(" in main_text and "recomp_inputs(&" in main_text and "recomp_inputs_from_image" not in main_text:
            findings.append(
                _finding(
                    "RECOMP_TRIPLE_PARSE_MAIN",
                    946,
                    main_rel,
                    "main.rs calls load_image(&bytes) and recomp_inputs(&bytes) instead of recomp_inputs_from_image(&image).",
                )
            )
        elif "recomp_inputs_from_image" not in main_text:
            findings.append(
                _finding(
                    "RECOMP_MISSING_SINGLE_PARSE_CALL",
                    946,
                    main_rel,
                    "main.rs does not call recomp_inputs_from_image.",
                )
            )

    if guard_text is None:
        findings.append(_finding("RECOMP_GUARD_MISSING", 946, guard_rel, f"Missing {guard_rel}."))
    elif "fn expand_home" in guard_text:
        findings.append(
            _finding(
                "RECOMP_CUSTOM_EXPAND_HOME",
                946,
                guard_rel,
                "guard.rs defines custom expand_home instead of reusing crates/core path resolution.",
            )
        )

    if link_text is None:
        findings.append(_finding("RECOMP_LINK_RS_MISSING", 946, link_rel, f"Missing {link_rel}."))
    elif "pub fn recomp_inputs_from_image" not in link_text and "fn recomp_inputs_from_image" not in link_text:
        findings.append(
            _finding(
                "RECOMP_LINK_MISSING_FROM_IMAGE",
                946,
                link_rel,
                "crates/core/src/link.rs does not export recomp_inputs_from_image(&Image).",
            )
        )

    return _check_result(946, findings)


def check_944_recomp_apple_cfg_and_api_version(root: Path) -> dict[str, Any]:
    """Audit #944 Apple-gated cc build-dep, cross-OS guard tests, dead UU_RECOMP_LIB_DIR, and single API_VERSION."""
    findings: list[dict[str, Any]] = []

    cargo_rel = "crates/recomp/Cargo.toml"
    build_rel = "crates/recomp/build.rs"
    lib_rel = "crates/recomp/src/lib.rs"
    cargo_text = _read_text(root / cargo_rel)
    build_text = _read_text(root / build_rel)
    lib_text = _read_text(root / lib_rel)

    if cargo_text is None:
        findings.append(_finding("RECOMP_CARGO_MISSING", 944, cargo_rel, f"Missing {cargo_rel}."))
    else:
        for match in _UNCOND_BUILD_DEPS_RE.finditer(cargo_text):
            if re.search(r"(?m)^\s*cc\s*=", match.group(1)):
                findings.append(
                    _finding(
                        "RECOMP_UNCONDITIONAL_CC_BUILD_DEP",
                        944,
                        cargo_rel,
                        "cc is listed under unconditional [build-dependencies] instead of Apple aarch64 target gate.",
                    )
                )
        if not _APPLE_CC_HEADER_RE.search(cargo_text):
            findings.append(
                _finding(
                    "RECOMP_MISSING_APPLE_BUILD_DEP_CFG",
                    944,
                    cargo_rel,
                    "Missing Apple aarch64 target-gated build-dependencies section in crates/recomp/Cargo.toml.",
                )
            )

    if build_text is None:
        findings.append(_finding("RECOMP_BUILD_RS_MISSING", 944, build_rel, f"Missing {build_rel}."))
    elif "cargo:rustc-env=UU_RECOMP_LIB_DIR=" in build_text:
        findings.append(
            _finding(
                "RECOMP_DEAD_LIB_DIR_ENV",
                944,
                build_rel,
                "build.rs emits dead cargo:rustc-env=UU_RECOMP_LIB_DIR=.",
            )
        )

    if lib_text is None:
        findings.append(_finding("RECOMP_LIB_RS_MISSING", 944, lib_rel, f"Missing {lib_rel}."))
    else:
        if re.search(r"(?m)^#!\[cfg\(.*target_vendor\s*=\s*\"apple\"", lib_text):
            findings.append(
                _finding(
                    "RECOMP_CRATE_LEVEL_APPLE_CFG",
                    944,
                    lib_rel,
                    "Crate-level Apple cfg in lib.rs disables cross-OS guard unit tests on Linux/Windows.",
                )
            )
        if "EXPECTED_API_VERSION" in lib_text and "API_VERSION" in lib_text:
            findings.append(
                _finding(
                    "RECOMP_DUPLICATE_API_VERSION",
                    944,
                    lib_rel,
                    "Duplicate API_VERSION vs EXPECTED_API_VERSION constants in crates/recomp/src/lib.rs.",
                )
            )

    return _check_result(944, findings)


def check_860_ios_recomp_sim_and_tests(root: Path) -> dict[str, Any]:
    """Audit #860 iOS iphonesimulator BB_NO_JIT target and TLS/callback/setjmp execution tests."""
    findings: list[dict[str, Any]] = []

    test_blob_parts: list[str] = []
    for rel in ("tests/recomp/fixture.rs", "tests/recomp/host.c", "crates/recomp/tests/e2e.rs"):
        text = _read_text(root / rel)
        if text is None:
            findings.append(_finding("IOS_RECOMP_TEST_FILE_MISSING", 860, rel, f"Missing {rel}."))
        else:
            test_blob_parts.append(text)
    test_blob = "\n".join(test_blob_parts)

    if test_blob:
        if not ("fs:[0]" in test_blob or "gs:[" in test_blob):
            findings.append(
                _finding(
                    "IOS_RECOMP_MISSING_TLS_TEST",
                    860,
                    "tests/recomp/fixture.rs",
                    "Missing authored fs:[0] / gs:[disp] TLS load test case.",
                )
            )
        if "bbcpu_call" not in test_blob:
            findings.append(
                _finding(
                    "IOS_RECOMP_MISSING_CALLBACK_REENTRY",
                    860,
                    "tests/recomp/host.c",
                    "Missing nested guest -> host -> guest callback (bbcpu_call re-entry) test case.",
                )
            )
        has_setjmp_exec = "longjmp" in test_blob and "setjmp" in test_blob
        if not has_setjmp_exec:
            findings.append(
                _finding(
                    "IOS_RECOMP_MISSING_SETJMP_EXEC_TEST",
                    860,
                    "crates/recomp/tests/e2e.rs",
                    "Missing setjmp/longjmp frame-unwinding execution test beyond static setjmp_callers_left == 1.",
                )
            )

    ci_blob = "\n".join(
        _read_text(root / rel) or ""
        for rel in (
            "docs/apple-recomp-ios-static-plan.md",
            ".github/workflows/apple-recomp.yml",
            ".github/workflows/check.yml",
        )
    )
    if not ci_blob.strip():
        findings.append(
            _finding(
                "IOS_RECOMP_PLAN_OR_CI_MISSING",
                860,
                "docs/apple-recomp-ios-static-plan.md",
                "Missing apple-recomp-ios-static-plan.md and CI workflow files.",
            )
        )
    else:
        if "iphonesimulator" not in ci_blob or "BB_NO_JIT" not in ci_blob:
            findings.append(
                _finding(
                    "IOS_RECOMP_MISSING_SIM_NO_JIT",
                    860,
                    "docs/apple-recomp-ios-static-plan.md",
                    "Missing iphonesimulator BB_NO_JIT static test execution coverage.",
                )
            )
        if "aarch64-apple-ios" not in ci_blob or "uncharted_recomp" not in ci_blob:
            findings.append(
                _finding(
                    "IOS_RECOMP_MISSING_IOS_BUILD_CMD",
                    860,
                    "docs/apple-recomp-ios-static-plan.md",
                    "Missing cargo build --target aarch64-apple-ios -p uncharted_recomp --lib coverage.",
                )
            )

    return _check_result(860, findings)


def check_858_ios_dropbox_stager_and_oauth(root: Path) -> dict[str, Any]:
    """Audit #858 streaming .part downloads, save_relay.h download FFI, PKCE OAuth URL scheme, and stager manifest."""
    findings: list[dict[str, Any]] = []

    relay_swift_rel = "apple/ios/App/RelayHost.swift"
    relay_swift = _read_text(root / relay_swift_rel)
    if relay_swift is None:
        findings.append(_finding("IOS_RELAY_HOST_MISSING", 858, relay_swift_rel, f"Missing {relay_swift_rel}."))
    else:
        if "transfer.body = Data()" in relay_swift or "transfer.body.append(" in relay_swift:
            findings.append(
                _finding(
                    "IOS_RELAY_FULL_BODY_BUFFERING",
                    858,
                    relay_swift_rel,
                    "RelayHost.swift buffers full HTTP bodies in memory instead of streaming to .part files on disk.",
                )
            )
        if ".part" not in relay_swift:
            findings.append(
                _finding(
                    "IOS_RELAY_MISSING_PART_STREAMING",
                    858,
                    relay_swift_rel,
                    "RelayHost.swift does not reference .part streaming downloads.",
                )
            )

    save_relay_rel = "android/apk/native/save_relay.h"
    save_relay = _read_text(root / save_relay_rel)
    if save_relay is None:
        findings.append(_finding("IOS_SAVE_RELAY_H_MISSING", 858, save_relay_rel, f"Missing {save_relay_rel}."))
    elif not any(tok in save_relay.lower() for tok in ("download", "resumable", "chunk")):
        findings.append(
            _finding(
                "IOS_SAVE_RELAY_NO_DOWNLOAD_FFI",
                858,
                save_relay_rel,
                "save_relay.h exposes only save-sync symbols without resumable game-download C FFI entry points.",
            )
        )

    plist_rel = "apple/ios/Info.plist.in"
    plist = _read_text(root / plist_rel)
    if plist is None:
        findings.append(_finding("IOS_INFO_PLIST_MISSING", 858, plist_rel, f"Missing {plist_rel}."))
    elif "CFBundleURLTypes" not in plist:
        findings.append(
            _finding(
                "IOS_INFO_PLIST_MISSING_URL_TYPES",
                858,
                plist_rel,
                "Info.plist.in is missing CFBundleURLTypes for PKCE OAuth redirect scheme.",
            )
        )

    scene_rel = "apple/ios/App/SceneDelegate.swift"
    scene = _read_text(root / scene_rel)
    if scene is None:
        findings.append(_finding("IOS_SCENE_DELEGATE_MISSING", 858, scene_rel, f"Missing {scene_rel}."))
    elif "openURLContexts" not in scene:
        findings.append(
            _finding(
                "IOS_SCENE_MISSING_OAUTH_CALLBACK",
                858,
                scene_rel,
                "SceneDelegate.swift is missing scene(_:openURLContexts:) OAuth PKCE callback.",
            )
        )

    export_rel = "apple/export_ipas.sh"
    export_sh = _read_text(root / export_rel)
    if export_sh is None:
        findings.append(_finding("IOS_EXPORT_IPAS_MISSING", 858, export_rel, f"Missing {export_rel}."))
    elif "GameAssetManifest" not in export_sh or '"game"' not in export_sh:
        findings.append(
            _finding(
                "IOS_STAGER_MISSING_GAME_MANIFEST",
                858,
                export_rel,
                'apple/export_ipas.sh does not emit GameAssetManifest JSON containing the required "game" field.',
            )
        )

    return _check_result(858, findings)


def check_848_pipeline_and_architecture_docs(root: Path) -> dict[str, Any]:
    """Audit #848 PIPELINE.md and docs/ARCHITECTURE.md stale claim retirement and Tensor/Mali parity."""
    findings: list[dict[str, Any]] = []

    pipe_rel = "PIPELINE.md"
    pipe_text = _read_text(root / pipe_rel)
    if pipe_text is None:
        findings.append(_finding("DOC_PIPELINE_MISSING", 848, pipe_rel, f"Missing {pipe_rel}."))
    else:
        for phrase in _STALE_PIPELINE_PHRASES:
            if phrase.lower() in pipe_text.lower():
                findings.append(
                    _finding(
                        "DOC_PIPELINE_STALE_CLAIM",
                        848,
                        pipe_rel,
                        f'PIPELINE.md contains stale claim: "{phrase}".',
                    )
                )
        if "ARM64 / Adreno" in pipe_text and "Tensor" not in pipe_text and "Mali" not in pipe_text:
            findings.append(
                _finding(
                    "DOC_PIPELINE_ADRENO_ONLY",
                    848,
                    pipe_rel,
                    "PIPELINE.md restricts Android description to ARM64 / Adreno without mentioning Tensor / Mali.",
                )
            )

    arch_rel = "docs/ARCHITECTURE.md"
    arch_text = _read_text(root / arch_rel)
    if arch_text is None:
        findings.append(_finding("DOC_ARCHITECTURE_MISSING", 848, arch_rel, f"Missing {arch_rel}."))
    else:
        for phrase in _STALE_ARCH_PHRASES:
            if phrase in arch_text:
                findings.append(
                    _finding(
                        "DOC_ARCHITECTURE_STALE_LAUNCHER",
                        848,
                        arch_rel,
                        f'docs/ARCHITECTURE.md contains stale claim: "{phrase}".',
                    )
                )
        if re.search(r"\bsrc/runtime_[a-z0-9_]+\.c\b", arch_text):
            findings.append(
                _finding(
                    "DOC_ARCHITECTURE_ACTIVE_RUNTIME_C",
                    848,
                    arch_rel,
                    "docs/ARCHITECTURE.md references retired src/runtime_*.c subsystem paths.",
                )
            )

    return _check_result(848, findings)


def check_821_stage_001_repo_cleanup(root: Path) -> dict[str, Any]:
    """Audit #821 Stage 0.01 bug report template, README, install.sh, shell.nix, and build_dlss.sh cleanup."""
    findings: list[dict[str, Any]] = []

    bug_rel = ".github/ISSUE_TEMPLATE/bug_report.yml"
    bug_text = _read_text(root / bug_rel)
    if bug_text is None:
        findings.append(_finding("CLEANUP_BUG_REPORT_MISSING", 821, bug_rel, f"Missing {bug_rel}."))
    else:
        for phrase in _STALE_BUG_REPORT_PHRASES:
            if phrase in bug_text:
                findings.append(
                    _finding(
                        "CLEANUP_BUG_REPORT_STALE_TEXT",
                        821,
                        bug_rel,
                        f'bug_report.yml contains stale Python/Linux-port text: "{phrase}".',
                    )
                )

    for rel in ("README.md", "install.sh"):
        text = _read_text(root / rel)
        if text is None:
            findings.append(_finding("CLEANUP_FILE_MISSING", 821, rel, f"Missing {rel}."))
        elif "spacepepperoni/uncharted_Linux" in text:
            findings.append(
                _finding(
                    "CLEANUP_STALE_REPO_URL",
                    821,
                    rel,
                    f"{rel} still links to retired spacepepperoni/uncharted_Linux repository.",
                )
            )

    install_text = _read_text(root / "install.sh")
    if install_text is not None and "--report" in install_text:
        main_rs = _read_text(root / "app/src/main.rs") or ""
        apprun = _read_text(root / "packaging/linux/AppRun") or ""
        if "--report" not in main_rs or "--report" not in apprun:
            findings.append(
                _finding(
                    "CLEANUP_UNHANDLED_REPORT_FLAG",
                    821,
                    "install.sh",
                    "install.sh exposes --report desktop action not handled in both app/src/main.rs and AppRun.",
                )
            )

    nix_rel = "shell.nix"
    nix_text = _read_text(root / nix_rel)
    if nix_text is None:
        findings.append(_finding("CLEANUP_SHELL_NIX_MISSING", 821, nix_rel, f"Missing {nix_rel}."))
    elif "native_probe/shell.nix" in nix_text or "native_probe/run.sh" in nix_text:
        findings.append(
            _finding(
                "CLEANUP_DELETED_NATIVE_PROBE",
                821,
                nix_rel,
                "shell.nix references deleted native_probe/shell.nix or native_probe/run.sh.",
            )
        )

    dlss_rel = "packaging/linux/build_dlss.sh"
    dlss_text = _read_text(root / dlss_rel)
    if dlss_text is None:
        findings.append(_finding("CLEANUP_BUILD_DLSS_MISSING", 821, dlss_rel, f"Missing {dlss_rel}."))
    elif "launcher/uncharted_launcher.py" in dlss_text:
        findings.append(
            _finding(
                "CLEANUP_DELETED_PY_LAUNCHER",
                821,
                dlss_rel,
                "build_dlss.sh references deleted launcher/uncharted_launcher.py.",
            )
        )

    return _check_result(821, findings)


def check_23_governance_guardrails(root: Path) -> dict[str, Any]:
    """Audit #23 GPL-2.0-only license, 20 W Phoenix / 60 FPS ceiling, and zero forbidden game data/title IDs."""
    findings: list[dict[str, Any]] = []

    lic_rel = "LICENSE"
    lic_text = _read_text(root / lic_rel)
    cargo_rel = "Cargo.toml"
    cargo_text = _read_text(root / cargo_rel)
    if lic_text is None:
        findings.append(_finding("GOV_LICENSE_MISSING", 23, lic_rel, "Missing LICENSE."))
    elif _FORBIDDEN_LICENSE in lic_text:
        findings.append(_finding("GOV_FORBIDDEN_LICENSE_TOKEN", 23, lic_rel, "Forbidden license version token found in LICENSE."))

    if cargo_text is None:
        findings.append(_finding("GOV_CARGO_TOML_MISSING", 23, cargo_rel, "Missing root Cargo.toml."))
    else:
        if "GPL-2.0-only" not in cargo_text:
            findings.append(_finding("GOV_MISSING_GPL2_ONLY", 23, cargo_rel, "Root Cargo.toml missing GPL-2.0-only license field."))
        if _FORBIDDEN_LICENSE in cargo_text:
            findings.append(_finding("GOV_FORBIDDEN_LICENSE_TOKEN", 23, cargo_rel, "Forbidden license version token found in Cargo.toml."))

    gov_docs: list[tuple[str, str]] = []
    for rel in ("README.md", "PIPELINE.md", "SPEC.md"):
        text = _read_text(root / rel)
        if text is not None:
            gov_docs.append((rel, text))

    combined_docs = "\n".join(text for _, text in gov_docs)
    if not re.search(r"\b20\s*W\b", combined_docs):
        findings.append(
            _finding(
                "GOV_MISSING_20W_BUDGET",
                23,
                "README.md",
                "Standing docs do not mention the 20 W AMD Phoenix power budget.",
            )
        )
    if not re.search(r"\b60\s*fps\b", combined_docs, re.IGNORECASE):
        findings.append(
            _finding(
                "GOV_MISSING_60FPS_CEILING",
                23,
                "README.md",
                "Standing docs do not mention the 60 FPS ceiling guardrail.",
            )
        )

    for rel, text in gov_docs:
        if _UNLOCK_60_PLUS_RE.search(text):
            findings.append(
                _finding(
                    "GOV_OVER_60FPS_UNLOCK_CLAIM",
                    23,
                    rel,
                    f"{rel} claims >60 FPS unlock violating U3 cloth / 80 FPS hang guardrails.",
                )
            )
        if _FORBIDDEN_LICENSE in text:
            findings.append(
                _finding("GOV_FORBIDDEN_LICENSE_TOKEN", 23, rel, f"Forbidden license version token found in {rel}.")
            )
        if _TITLE_ID_RE.search(text):
            findings.append(
                _finding("GOV_FORBIDDEN_TITLE_ID", 23, rel, f"Forbidden literal 5-digit title ID found in {rel}.")
            )
        if _DVDROOT_TOKEN in text:
            findings.append(
                _finding("GOV_FORBIDDEN_DUMP_DIR", 23, rel, f"Forbidden dump directory literal found in {rel}.")
            )

    for rel in ("Cargo.toml", "README.md", "PIPELINE.md"):
        p = root / rel
        if p.is_file():
            raw = p.read_bytes()
            if _PS4_SELF_MAGIC_BYTES in raw:
                findings.append(
                    _finding("GOV_PS4_SELF_MAGIC_BYTES", 23, rel, f"Raw PS4 SELF magic bytes detected in {rel}.")
                )

    return _check_result(23, findings)


def run_all_checks(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 56 Wave 5 checks against repo_root and return structured JSON report."""
    checks = [
        check_946_uu_recomp_reuse_and_single_parse(repo_root),
        check_944_recomp_apple_cfg_and_api_version(repo_root),
        check_860_ios_recomp_sim_and_tests(repo_root),
        check_858_ios_dropbox_stager_and_oauth(repo_root),
        check_848_pipeline_and_architecture_docs(repo_root),
        check_821_stage_001_repo_cleanup(repo_root),
        check_23_governance_guardrails(repo_root),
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
    parser = argparse.ArgumentParser(description="Wave 56 Wave 5 auditor (#946, #944, #860, #858, #848, #821, #23).")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root to audit.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is present.")
    args = parser.parse_args(argv)

    report = run_all_checks(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
