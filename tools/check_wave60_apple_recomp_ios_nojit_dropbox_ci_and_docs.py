# Teaching guide — What it does: Audits Wave 60 Wave 5 invariants (#946, #944, #860, #859, #858, #848, #834).
# How it fits: Pure-stdlib CLI drift checker invoked in Wave Train 30 CI and by its unittest suite.
# What to read next: tests/test_wave60_apple_recomp_ios_nojit_dropbox_ci_and_docs.py and docs/wave60-m21-android-l10n-updater-and-apple-recomp-ios-plan.md
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (946, 944, 860, 859, 858, 848, 834)


@dataclass(frozen=True)
class Finding:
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


def _missing(issue: int, rel: str) -> Finding:
    return Finding(
        issue=issue,
        severity="DRIFT",
        file=rel,
        message=f"missing required file: {rel}",
    )


def _read_text(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_braced_body(text: str, signature_regex: str) -> str | None:
    match = re.search(signature_regex, text, re.DOTALL)
    if match is None:
        return None
    if match.group(0).endswith("{"):
        brace_start = match.end() - 1
    else:
        brace_start = text.find("{", match.end())
        if brace_start == -1:
            return None
        between = text[match.end() : brace_start]
        if ";" in between:
            return None
    depth = 0
    i = brace_start
    n = len(text)
    in_line_comment = False
    in_block_comment = False
    in_string = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[brace_start + 1 : i]
        i += 1
    return None


def _find_first_existing(root: Path, candidates: tuple[str, ...]) -> tuple[str, str] | None:
    for rel in candidates:
        text = _read_text(root, rel)
        if text is not None:
            return rel, text
    return None


def check_issue_946(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    main_rel = "crates/recomp/src/main.rs"
    guard_rel = "crates/recomp/src/guard.rs"
    link_rel = "crates/core/src/link.rs"

    main_rs = _read_text(root, main_rel)
    if main_rs is None:
        findings.append(_missing(946, main_rel))
    else:
        if "DEFAULT_GAME_DIR" in main_rs or ("shadps4 games/" + "CUSA" + "02320") in main_rs:
            findings.append(
                Finding(
                    946,
                    "DRIFT",
                    main_rel,
                    f"hardcoded DEFAULT_GAME_DIR ~/Games/shadps4 games/{'CUSA' + '02320'} found",
                )
            )
        if "fn expand_home" in main_rs:
            findings.append(
                Finding(
                    946,
                    "DRIFT",
                    main_rel,
                    "custom expand_home duplicates crates/core dump folder resolution",
                )
            )
        if "game_dir.join(args.game.executable())" in main_rs:
            findings.append(
                Finding(
                    946,
                    "DRIFT",
                    main_rel,
                    "direct game_dir.join(args.game.executable()) bypasses prepare::uses_own_eboot / executable_in",
                )
            )
        if "load_image(" in main_rs and "recomp_inputs(" in main_rs:
            findings.append(
                Finding(
                    946,
                    "DRIFT",
                    main_rel,
                    "double ELF parse calling both load_image and recomp_inputs instead of recomp_inputs_from_image",
                )
            )
        elif "recomp_inputs_from_image(" not in main_rs:
            findings.append(
                Finding(
                    946,
                    "DRIFT",
                    main_rel,
                    "main.rs must call recomp_inputs_from_image(&image)",
                )
            )
        if "split_once('=')" not in main_rs and "starts_with(\"--\")" not in main_rs:
            findings.append(
                Finding(
                    946,
                    "DRIFT",
                    main_rel,
                    "CLI parser missing --flag=value and missing-value validation",
                )
            )

    guard_rs = _read_text(root, guard_rel)
    if guard_rs is None:
        findings.append(_missing(946, guard_rel))
    elif "DEFAULT_GAME_DIR" in guard_rs or "fn expand_home" in guard_rs:
        findings.append(
            Finding(
                946,
                "DRIFT",
                guard_rel,
                "guard.rs contains hardcoded DEFAULT_GAME_DIR or custom expand_home",
            )
        )

    link_rs = _read_text(root, link_rel)
    if link_rs is None:
        findings.append(_missing(946, link_rel))
    elif "pub fn recomp_inputs_from_image" not in link_rs:
        findings.append(
            Finding(
                946,
                "DRIFT",
                link_rel,
                "crates/core/src/link.rs missing pub fn recomp_inputs_from_image",
            )
        )
    return findings


def check_issue_944(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    cargo_rel = "crates/recomp/Cargo.toml"
    lib_rel = "crates/recomp/src/lib.rs"
    build_rel = "crates/recomp/build.rs"

    cargo = _read_text(root, cargo_rel)
    if cargo is None:
        findings.append(_missing(944, cargo_rel))
    else:
        uncond = re.search(r"(?m)^\[build-dependencies\]\s*\n(.*?)(?=^\[|\Z)", cargo, re.DOTALL)
        if uncond and re.search(r"(?m)^\s*cc\s*=", uncond.group(1)):
            findings.append(
                Finding(
                    944,
                    "DRIFT",
                    cargo_rel,
                    "unconditional [build-dependencies] cc breaks non-Apple builds",
                )
            )
        if 'target_vendor = "apple"' not in cargo or 'target_arch = "aarch64"' not in cargo:
            findings.append(
                Finding(
                    944,
                    "DRIFT",
                    cargo_rel,
                    "cc build-dependency must be gated on cfg(all(target_vendor = \"apple\", target_arch = \"aarch64\"))",
                )
            )

    lib_rs = _read_text(root, lib_rel)
    if lib_rs is None:
        findings.append(_missing(944, lib_rel))
    else:
        if re.search(r"#\[cfg\([^]]*target_vendor\s*=\s*\"apple\"[^]]*\)\]\s*pub\s+mod\s+guard\s*;", lib_rs):
            findings.append(
                Finding(
                    944,
                    "DRIFT",
                    lib_rel,
                    "pub mod guard is blanket-gated to Apple; pure guard tests must run on every OS",
                )
            )
        elif "pub mod guard;" not in lib_rs:
            findings.append(
                Finding(944, "DRIFT", lib_rel, "missing pub mod guard; export")
            )

    build_rs = _read_text(root, build_rel)
    if build_rs is None:
        findings.append(_missing(944, build_rel))
    else:
        if "cargo:rustc-env=UU_RECOMP_LIB_DIR=" in build_rs:
            findings.append(
                Finding(
                    944,
                    "DRIFT",
                    build_rel,
                    "dead cargo:rustc-env=UU_RECOMP_LIB_DIR= found in build.rs",
                )
            )
        if (
            lib_rs is not None
            and "EXPECTED_API_VERSION" in lib_rs
            and "API_VERSION" in lib_rs
            and "assert_eq!(API_VERSION, EXPECTED_API_VERSION)" not in lib_rs
            and "assert_eq!(EXPECTED_API_VERSION, API_VERSION)" not in lib_rs
        ):
            findings.append(
                Finding(
                    944,
                    "DRIFT",
                    lib_rel,
                    "duplicate API_VERSION and EXPECTED_API_VERSION without equality check",
                )
            )
    return findings


def check_issue_860(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    fix_rel = "tests/recomp/fixture.rs"
    host_rel = "tests/recomp/host.c"
    e2e_rel = "crates/recomp/tests/e2e.rs"
    wf_rel = ".github/workflows/apple-recomp.yml"

    fixture = _read_text(root, fix_rel)
    if fixture is None:
        findings.append(_missing(860, fix_rel))

    host_c = _read_text(root, host_rel)
    if host_c is None:
        findings.append(_missing(860, host_rel))
    else:
        host_low = host_c.lower()
        if "tls" not in host_low and "tcb" not in host_low and "fs:" not in host_low:
            findings.append(
                Finding(860, "DRIFT", host_rel, "recomp host lacks TLS/TCB execution check")
            )
        if "bbcpu_call" not in host_c:
            findings.append(
                Finding(
                    860,
                    "DRIFT",
                    host_rel,
                    "recomp host lacks nested guest->host->guest callback (bbcpu_call)",
                )
            )
        if "longjmp" not in host_c and "setjmp" not in host_c:
            findings.append(
                Finding(
                    860,
                    "DRIFT",
                    host_rel,
                    "recomp host lacks setjmp/longjmp frame unwinding test",
                )
            )

    e2e = _read_text(root, e2e_rel)
    if e2e is None:
        findings.append(_missing(860, e2e_rel))
    else:
        if "setjmp_callers_left == 1" in e2e and "longjmp" not in e2e:
            findings.append(
                Finding(
                    860,
                    "DRIFT",
                    e2e_rel,
                    "e2e.rs only asserts static setjmp_callers_left == 1 without executing longjmp",
                )
            )
        if "bbcpu_call" not in e2e and "callback" not in e2e.lower():
            findings.append(
                Finding(
                    860,
                    "DRIFT",
                    e2e_rel,
                    "e2e.rs missing callback re-entry execution coverage",
                )
            )

    wf = _read_text(root, wf_rel)
    if wf is None:
        findings.append(_missing(860, wf_rel))
    else:
        if "iphonesimulator" not in wf and "BB_NO_JIT" not in wf:
            findings.append(
                Finding(
                    860,
                    "DRIFT",
                    wf_rel,
                    "apple-recomp.yml lacks iphonesimulator / BB_NO_JIT execution step",
                )
            )
    return findings


def check_issue_859(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    wf_rel = ".github/workflows/apple-ios.yml"
    run_rel = "tests/apple_nojit/run.sh"
    host_rel = "tests/recomp/host.c"
    bundle_rel = "packaging/macos/bundle.sh"
    rust_lic_rel = "packaging/rust_licences.py"
    lic_rel = "packaging/licence_check.py"
    ci_unit_rel = "tools/ci_unittest.py"

    wf = _read_text(root, wf_rel)
    if wf is None:
        findings.append(_missing(859, wf_rel))
    else:
        for req_path in ("crates/runtime/src/**", "Cargo.toml", "Cargo.lock"):
            if req_path not in wf:
                findings.append(
                    Finding(
                        859,
                        "DRIFT",
                        wf_rel,
                        f"apple-ios.yml missing path trigger: {req_path}",
                    )
                )
        if "continue-on-error: true" in wf:
            findings.append(
                Finding(
                    859,
                    "DRIFT",
                    wf_rel,
                    "apple-ios.yml must not mask failures with continue-on-error: true",
                )
            )
        for game in ("u1", "u2", "u3"):
            if game not in wf:
                findings.append(
                    Finding(
                        859,
                        "DRIFT",
                        wf_rel,
                        f"apple-ios.yml simulator smoke missing title: {game}",
                    )
                )

    run_sh = _read_text(root, run_rel)
    if run_sh is None:
        findings.append(_missing(859, run_rel))
    else:
        if "git clone" in run_sh and (
            "bloodborne-native/bbcpu" in run_sh or "zyantific/zydis" in run_sh
        ):
            findings.append(
                Finding(
                    859,
                    "DRIFT",
                    run_rel,
                    "run.sh clones upstream bbcpu/zydis instead of using vendored apple/vendor/bbcpu",
                )
            )
        if "apple/vendor/bbcpu" not in run_sh:
            findings.append(
                Finding(
                    859,
                    "DRIFT",
                    run_rel,
                    "run.sh must reference vendored apple/vendor/bbcpu",
                )
            )

    host_c = _read_text(root, host_rel)
    if host_c is None:
        findings.append(_missing(859, host_rel))
    elif _extract_braced_body(host_c, r"\bvoid\s*\*?\s*runtime_low_map\b[^{;]*\{") is not None:
        findings.append(
            Finding(
                859,
                "DRIFT",
                host_rel,
                "host.c defines local stub runtime_low_map instead of linking libuncharted_runtime.a",
            )
        )

    bundle = _read_text(root, bundle_rel)
    if bundle is None:
        findings.append(_missing(859, bundle_rel))
    elif "aarch64-apple-darwin" not in bundle:
        findings.append(
            Finding(
                859,
                "DRIFT",
                bundle_rel,
                "bundle.sh must specify --target aarch64-apple-darwin",
            )
        )

    rust_lic = _read_text(root, rust_lic_rel)
    if rust_lic is None:
        findings.append(_missing(859, rust_lic_rel))
    elif "uncharted_recomp" not in rust_lic:
        findings.append(
            Finding(
                859,
                "DRIFT",
                rust_lic_rel,
                "rust_licences.py missing uncharted_recomp coverage",
            )
        )

    lic_chk = _read_text(root, lic_rel)
    if lic_chk is None:
        findings.append(_missing(859, lic_rel))
    else:
        for req_dir in ("crates/recomp", "tests/recomp"):
            if req_dir not in lic_chk:
                findings.append(
                    Finding(
                        859,
                        "DRIFT",
                        lic_rel,
                        f"licence_check.py missing scan target: {req_dir}",
                    )
                )

    ci_unit = _read_text(root, ci_unit_rel)
    if ci_unit is None:
        findings.append(_missing(859, ci_unit_rel))
    elif '"macos"' not in ci_unit and "'macos'" not in ci_unit:
        findings.append(
            Finding(
                859,
                "DRIFT",
                ci_unit_rel,
                "ci_unittest.py --platform missing macos support",
            )
        )
    return findings


def check_issue_858(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    stager = _find_first_existing(
        root,
        (
            "apple/scripts/stage_ios_game.sh",
            "crates/cli/src/commands/stage_ios.rs",
        ),
    )
    if stager is None:
        findings.append(_missing(858, "apple/scripts/stage_ios_game.sh"))
    else:
        s_rel, s_text = stager
        if '"game"' not in s_text and "GameAssetManifest" not in s_text:
            findings.append(
                Finding(
                    858,
                    "DRIFT",
                    s_rel,
                    'iOS Dropbox stager missing "game" field required by GameAssetManifest',
                )
            )

    hdr_entry = _find_first_existing(
        root, ("android/apk/native/save_relay.h", "apple/ios/save_relay.h")
    )
    if hdr_entry is None:
        findings.append(_missing(858, "android/apk/native/save_relay.h"))
    else:
        h_rel, h_text = hdr_entry
        if "resume" not in h_text.lower() and "download_to_file" not in h_text.lower():
            findings.append(
                Finding(
                    858,
                    "DRIFT",
                    h_rel,
                    "save_relay header missing resumable download FFI declaration",
                )
            )

    relay_rel = "apple/ios/App/RelayHost.swift"
    relay = _read_text(root, relay_rel)
    if relay is None:
        findings.append(_missing(858, relay_rel))
    else:
        if "transfer.body = Data()" in relay and "transfer.body.append(data)" in relay:
            findings.append(
                Finding(
                    858,
                    "DRIFT",
                    relay_rel,
                    "URLSessionNetwork buffers full HTTP download in memory instead of streaming to disk",
                )
            )
        if (
            "URLSessionDownloadTask" not in relay
            and "FileHandle" not in relay
            and ".part" not in relay
        ):
            findings.append(
                Finding(
                    858,
                    "DRIFT",
                    relay_rel,
                    "RelayHost.swift must stream downloads via URLSessionDownloadTask, FileHandle, or .part files",
                )
            )

    plist_rel = "apple/ios/Info.plist.in"
    plist = _read_text(root, plist_rel)
    if plist is None:
        findings.append(_missing(858, plist_rel))
    elif "CFBundleURLTypes" not in plist or "CFBundleURLSchemes" not in plist:
        findings.append(
            Finding(
                858,
                "DRIFT",
                plist_rel,
                "Info.plist.in missing CFBundleURLTypes/CFBundleURLSchemes for PKCE OAuth redirect",
            )
        )

    scene_rel = "apple/ios/App/SceneDelegate.swift"
    scene = _read_text(root, scene_rel)
    if scene is None:
        findings.append(_missing(858, scene_rel))
    else:
        if "openURLContexts" not in scene and "ASWebAuthenticationSession" not in scene:
            findings.append(
                Finding(
                    858,
                    "DRIFT",
                    scene_rel,
                    "SceneDelegate.swift missing scene(_:openURLContexts:) or ASWebAuthenticationSession handler",
                )
            )
        if "save_relay_sign_in_finish" not in scene:
            findings.append(
                Finding(
                    858,
                    "DRIFT",
                    scene_rel,
                    "SceneDelegate.swift does not invoke save_relay_sign_in_finish for PKCE OAuth",
                )
            )
    return findings


def check_issue_848(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    pipe_rel = "PIPELINE.md"
    arch_rel = "docs/ARCHITECTURE.md"

    pipe = _read_text(root, pipe_rel)
    if pipe is None:
        findings.append(_missing(848, pipe_rel))
    else:
        stale_phrases = (
            "scope/status refreshed 2026-11-06",
            "retain the legacy C/C++/Python path",
            "skeleton CLI (every command still says not built)",
            "Apple and Android engine/app adoption is still planned",
        )
        for phrase in stale_phrases:
            if phrase.lower() in pipe.lower():
                findings.append(
                    Finding(
                        848,
                        "DRIFT",
                        pipe_rel,
                        f"stale 2026-11-06 claim remains: {phrase}",
                    )
                )
        if "ARM64 / Adreno" in pipe and ("Tensor" not in pipe or "Mali" not in pipe):
            findings.append(
                Finding(
                    848,
                    "DRIFT",
                    pipe_rel,
                    "Android section mentions ARM64 / Adreno without Tensor/Mali support",
                )
            )

    arch = _read_text(root, arch_rel)
    if arch is None:
        findings.append(_missing(848, arch_rel))
    else:
        legacy_c = (
            "runtime_memory.c",
            "runtime_ajm.c",
            "runtime_services.c",
            "runtime_thread.c",
            "runtime_fiber.c",
        )
        active_c = [name for name in legacy_c if f"src/{name}" in arch]
        if active_c:
            findings.append(
                Finding(
                    848,
                    "DRIFT",
                    arch_rel,
                    f"docs/ARCHITECTURE.md still cites legacy C runtime files as active: {', '.join(active_c)}",
                )
            )
        if "The launcher is GTK4 on Linux and Tkinter on Windows" in arch:
            findings.append(
                Finding(
                    848,
                    "DRIFT",
                    arch_rel,
                    "stale GTK4/Tkinter launcher claim remains in docs/ARCHITECTURE.md",
                )
            )
    return findings


def check_issue_834(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    feas_rel = "docs/apple/feasibility-211.md"
    peers_rel = "docs/apple/peer-findings-2026-11.md"
    metal_rel = "docs/apple/metal-peers.md"

    feas = _read_text(root, feas_rel)
    if feas is None:
        findings.append(_missing(834, feas_rel))
    else:
        feas_low = feas.lower()
        superseded_checks = (
            (
                "install is by the owner's own provisioning (xcode signing over a cable)",
                "sidestore",
                "Xcode cable provisioning claim not marked superseded by SideStore",
            ),
            (
                "the synthetic metal probe was not executed in this run; it remains to be authored and run",
                "tests/apple_metal/",
                "unexecuted Metal probe claim not marked superseded by tests/apple_metal/",
            ),
            (
                "the metal renderer is vendored shadps4 code",
                "lumen-emu",
                "vendored shadPS4 Metal claim not marked superseded by ADR 0006 Route A lumen-emu",
            ),
        )
        for stale, replacement, msg in superseded_checks:
            if stale in feas_low and (
                "supersed" not in feas_low and "historical" not in feas_low or replacement not in feas_low
            ):
                findings.append(Finding(834, "DRIFT", feas_rel, msg))

    peers = _read_text(root, peers_rel)
    if peers is None:
        findings.append(_missing(834, peers_rel))
    else:
        if (
            "truwa/nathan-drake-collection-macos" in peers
            and "macgametest/nathan-drake-collection-macos" not in peers
        ):
            findings.append(
                Finding(
                    834,
                    "DRIFT",
                    peers_rel,
                    "old repo truwa/nathan-drake-collection-macos missing rename note to macgametest/nathan-drake-collection-macos",
                )
            )

    metal = _read_text(root, metal_rel)
    if metal is None:
        findings.append(_missing(834, metal_rel))
    else:
        metal_low = metal.lower()
        if "bloodborne-runtime's renderer_metal remains the base" in metal_low:
            if "route b" not in metal_low and "fallback" not in metal_low:
                findings.append(
                    Finding(
                        834,
                        "DRIFT",
                        metal_rel,
                        "renderer_metal base recommendation contradicts ADR 0006 Route A without Route B fallback note",
                    )
                )
    return findings


def audit_root(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_issue_946(root))
    findings.extend(check_issue_944(root))
    findings.extend(check_issue_860(root))
    findings.extend(check_issue_859(root))
    findings.extend(check_issue_858(root))
    findings.extend(check_issue_848(root))
    findings.extend(check_issue_834(root))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 60 (Wave 5) invariants (#946, #944, #860, #859, #858, #848, #834)."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory to audit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit findings as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on DRIFT findings as well as ERROR findings.",
    )
    args = parser.parse_args(argv)

    findings = audit_root(args.root)
    if args.json:
        payload = {
            "issues": list(ISSUES),
            "finding_count": len(findings),
            "findings": [f.to_dict() for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity}] #{f.issue} {f.file}: {f.message}")

    has_error = any(f.severity == "ERROR" for f in findings)
    has_drift = any(f.severity == "DRIFT" for f in findings)
    if args.strict:
        return 1 if (has_error or has_drift) else 0
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
