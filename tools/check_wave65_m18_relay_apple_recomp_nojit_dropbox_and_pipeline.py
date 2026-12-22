# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (249, 946, 944, 860, 859, 858, 848)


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


def _read(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _add(
    findings: list[Finding],
    issue: int,
    rel: str,
    message: str,
    severity: str = "error",
) -> None:
    findings.append(Finding(issue=issue, severity=severity, file=rel, message=message))


def _first_existing(root: Path, candidates: tuple[str, ...]) -> tuple[str | None, str | None]:
    for rel in candidates:
        text = _read(root, rel)
        if text is not None:
            return rel, text
    return None, None


def check_issue_249(root: Path) -> list[Finding]:
    """M18 Save Relay in every build (v1.0.0-rc.3, 3-app topology, #251 retirement)."""
    findings: list[Finding] = []
    required_manifests = (
        "packaging/save-relay/uncharted-1.json",
        "packaging/save-relay/uncharted-2.json",
        "packaging/save-relay/uncharted-3.json",
    )
    for idx, rel in enumerate(required_manifests, start=1):
        text = _read(root, rel)
        if text is None:
            _add(findings, 249, rel, f"Missing per-game save-relay manifest for Uncharted {idx}.")
        elif f"Uncharted {idx}" not in text and f"uncharted-{idx}" not in text.lower():
            _add(findings, 249, rel, f"Manifest must isolate saves for Uncharted {idx}.")

    saves_rs = _read(root, "crates/core/src/saves.rs")
    if saves_rs is None:
        _add(findings, 249, "crates/core/src/saves.rs", "Missing crates/core/src/saves.rs.")

    pinned_shas = (
        "1bb84b888f43c531afe3181b0888098979df71cb",
        "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
    )
    lock_candidates = (
        "android/components.lock.json",
        "apple/ios/components.lock.json",
    )
    checked_lock = False
    for rel in lock_candidates:
        text = _read(root, rel)
        if text is None:
            _add(findings, 249, rel, f"Missing component lock file {rel}.")
            continue
        checked_lock = True
        if "v1.0.0-rc.3" not in text:
            _add(findings, 249, rel, "save-relay lock must pin version v1.0.0-rc.3.")
        if not any(sha in text for sha in pinned_shas):
            _add(findings, 249, rel, "save-relay lock must pin an approved v1.0.0-rc.3 commit SHA.")
    if not checked_lock:
        _add(findings, 249, "android/components.lock.json", "No save-relay lock files found.")

    launch_rs = _read(root, "crates/core/src/launch.rs")
    if launch_rs is None:
        _add(findings, 249, "crates/core/src/launch.rs", "Missing crates/core/src/launch.rs.")
    else:
        if "pull" not in launch_rs.lower() or "push" not in launch_rs.lower():
            _add(
                findings,
                249,
                "crates/core/src/launch.rs",
                "launch.rs must pull saves before Play and push saves after quit.",
            )
        if "conflict" not in launch_rs.lower() or "offline" not in launch_rs.lower():
            _add(
                findings,
                249,
                "crates/core/src/launch.rs",
                "launch.rs must handle save conflict choice and offline local fallback.",
            )
        if "BB_SAVEDATA_DIRS" not in launch_rs:
            _add(
                findings,
                249,
                "crates/core/src/launch.rs",
                "launch.rs must respect BB_SAVEDATA_DIRS / active save slot.",
            )
        if "scripts/save_slots.py" in launch_rs:
            _add(
                findings,
                249,
                "crates/core/src/launch.rs",
                "launch.rs must not reference deleted scripts/save_slots.py.",
            )

    doc_rel, doc_text = _first_existing(root, ("ROADMAP.md", "docs/wave-trains-status.md"))
    if doc_rel is None or doc_text is None:
        _add(findings, 249, "ROADMAP.md", "Missing ROADMAP.md or docs/wave-trains-status.md.")
    else:
        if "reference-only" in doc_text.lower() and "save-relay" in doc_text.lower():
            _add(
                findings,
                249,
                doc_rel,
                "save-relay must not be described as reference-only.",
            )
        if "#251" not in doc_text or ("not_planned" not in doc_text and "retired" not in doc_text.lower()):
            _add(
                findings,
                249,
                doc_rel,
                "Must record #251 closed/not_planned per 2026-12-16 iOS retirement ruling.",
            )
    return findings


def check_issue_946(root: Path) -> list[Finding]:
    """crates/recomp::main dump resolution, CLI parsing, and single-pass recomp_inputs_from_image."""
    findings: list[Finding] = []
    main_rel = "crates/recomp/src/main.rs"
    main_rs = _read(root, main_rel)
    if main_rs is None:
        _add(findings, 946, main_rel, "Missing crates/recomp/src/main.rs.")
    else:
        if "const DEFAULT_GAME_DIR" in main_rs:
            _add(findings, 946, main_rel, "Must not hardcode const DEFAULT_GAME_DIR.")
        if "guard::expand_home" in main_rs:
            _add(findings, 946, main_rel, "Must not call guard::expand_home directly; use uncharted_core.")
        if not any(
            token in main_rs
            for token in ("uses_own_eboot", "executable_in", "dump_folder", "locate")
        ):
            _add(
                findings,
                946,
                main_rel,
                "Must resolve dump folder / eboot.bin via uncharted_core helpers.",
            )
        if "uncharted_core" not in main_rs:
            _add(findings, 946, main_rel, "Must delegate dump resolution to uncharted_core.")
        if "split_once('=')" not in main_rs and 'split_once("=")' not in main_rs:
            _add(findings, 946, main_rel, "CLI parser must support --flag=value syntax.")
        if 'starts_with("--")' not in main_rs and 'starts_with("-")' not in main_rs:
            _add(
                findings,
                946,
                main_rel,
                "CLI parser must reject missing flag values when next arg starts with '--'.",
            )
        if "recomp_inputs_from_image" not in main_rs:
            _add(
                findings,
                946,
                main_rel,
                "main.rs must call recomp_inputs_from_image for single-pass ELF loading.",
            )
        if re.search(r"\brecomp_inputs\s*\(", main_rs):
            _add(
                findings,
                946,
                main_rel,
                "main.rs must not call recomp_inputs(&bytes) after load_image(&bytes).",
            )

    link_rel = "crates/core/src/link.rs"
    link_rs = _read(root, link_rel)
    if link_rs is None:
        _add(findings, 946, link_rel, "Missing crates/core/src/link.rs.")
    elif "pub fn recomp_inputs_from_image" not in link_rs:
        _add(
            findings,
            946,
            link_rel,
            "link.rs must expose pub fn recomp_inputs_from_image reading from &Image.",
        )
    return findings


def check_issue_944(root: Path) -> list[Finding]:
    """crates/recomp::build Apple-gated cc, unconditional guard module, and build.rs cleanup."""
    findings: list[Finding] = []
    cargo_rel = "crates/recomp/Cargo.toml"
    cargo_toml = _read(root, cargo_rel)
    if cargo_toml is None:
        _add(findings, 944, cargo_rel, "Missing crates/recomp/Cargo.toml.")
    else:
        in_uncond_build_deps = False
        has_apple_gate = False
        for line in cargo_toml.splitlines():
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                in_uncond_build_deps = stripped == "[build-dependencies]"
                if "target_vendor" in stripped and "apple" in stripped and "build-dependencies" in stripped:
                    has_apple_gate = True
                continue
            if in_uncond_build_deps and re.match(r"^cc\s*=", stripped):
                _add(
                    findings,
                    944,
                    cargo_rel,
                    "cc build-dependency must not be unconditional under [build-dependencies].",
                )
        if not has_apple_gate:
            _add(
                findings,
                944,
                cargo_rel,
                "cc build-dependency must be gated under target_vendor = \"apple\".",
            )

    lib_rel = "crates/recomp/src/lib.rs"
    lib_rs = _read(root, lib_rel)
    if lib_rs is None:
        _add(findings, 944, lib_rel, "Missing crates/recomp/src/lib.rs.")
    else:
        if re.search(r"#!\[cfg\([^\]]*apple", lib_rs):
            _add(
                findings,
                944,
                lib_rel,
                "lib.rs must not use a crate-wide Apple-only #![cfg(...)].",
            )
        if not re.search(r"^pub mod guard;", lib_rs, re.MULTILINE):
            _add(
                findings,
                944,
                lib_rel,
                "lib.rs must expose pub mod guard; unconditionally for cross-OS tests.",
            )

    build_rel = "crates/recomp/build.rs"
    build_rs = _read(root, build_rel)
    if build_rs is None:
        _add(findings, 944, build_rel, "Missing crates/recomp/build.rs.")
    else:
        if "cargo:rustc-env=UU_RECOMP_LIB_DIR=" in build_rs:
            _add(
                findings,
                944,
                build_rel,
                "build.rs must not emit dead cargo:rustc-env=UU_RECOMP_LIB_DIR=.",
            )
        if lib_rs is not None:
            m_build = re.search(r'EXPECTED_API_VERSION[^=]*=\s*"?(\d+)"?', build_rs)
            m_lib = re.search(r'pub const API_VERSION[^=]*=\s*"?(\d+)"?', lib_rs)
            if m_build and m_lib and m_build.group(1) != m_lib.group(1):
                _add(
                    findings,
                    944,
                    build_rel,
                    f"API version drift: build.rs EXPECTED_API_VERSION={m_build.group(1)} vs lib.rs API_VERSION={m_lib.group(1)}.",
                )
    return findings


def check_issue_860(root: Path) -> list[Finding]:
    """iOS iphonesimulator BB_NO_JIT recompiler test target and execution corpus."""
    findings: list[Finding] = []
    corpus_files = (
        "tests/recomp/fixture.rs",
        "tests/recomp/host.c",
        "crates/recomp/tests/e2e.rs",
    )
    combined = []
    for rel in corpus_files:
        text = _read(root, rel)
        if text is None:
            _add(findings, 860, rel, f"Missing recompiler corpus file {rel}.")
        else:
            combined.append(text)

    if combined:
        all_corpus = "\n".join(combined)
        if "bbcpu_is_tcb_load" not in all_corpus and "tcb" not in all_corpus.lower():
            _add(
                findings,
                860,
                "tests/recomp/fixture.rs",
                "Execution corpus must exercise fs:/gs: TCB/TLS loads (bbcpu_is_tcb_load).",
            )
        if "bbcpu_call" not in all_corpus:
            _add(
                findings,
                860,
                "tests/recomp/host.c",
                "Execution corpus must exercise nested guest->host->guest callbacks (bbcpu_call).",
            )
        if "bbcpu_return_hook" not in all_corpus:
            _add(
                findings,
                860,
                "crates/recomp/tests/e2e.rs",
                "Execution corpus must exercise setjmp/longjmp unwinding (bbcpu_return_hook).",
            )

    wf_rel, wf_text = _first_existing(
        root,
        (".github/workflows/apple-recomp.yml", "docs/ci-workflows-unblock-patch.md"),
    )
    if wf_rel is None or wf_text is None:
        _add(
            findings,
            860,
            ".github/workflows/apple-recomp.yml",
            "Missing apple-recomp workflow or docs/ci-workflows-unblock-patch.md.",
        )
    else:
        if "iphonesimulator" not in wf_text or "BB_NO_JIT" not in wf_text:
            _add(
                findings,
                860,
                wf_rel,
                "Must execute an iphonesimulator BB_NO_JIT recompiler test target.",
            )

    chk_rel, chk_text = _first_existing(
        root,
        (".github/workflows/check.yml", "docs/ci-workflows-unblock-patch.md"),
    )
    if chk_rel is None or chk_text is None:
        _add(
            findings,
            860,
            ".github/workflows/check.yml",
            "Missing check.yml or docs/ci-workflows-unblock-patch.md.",
        )
    elif "aarch64-apple-ios" not in chk_text or "uncharted_recomp" not in chk_text:
        _add(
            findings,
            860,
            chk_rel,
            "ios job must build uncharted_recomp for --target aarch64-apple-ios.",
        )
    return findings


def check_issue_859(root: Path) -> list[Finding]:
    """Apple CI path triggers, vendored bbcpu synthetic test, license checks, & macOS CI gate."""
    findings: list[Finding] = []
    wf_rel, wf_text = _first_existing(
        root,
        (".github/workflows/apple-ios.yml", "docs/ci-workflows-unblock-patch.md"),
    )
    if wf_rel is None or wf_text is None:
        _add(
            findings,
            859,
            ".github/workflows/apple-ios.yml",
            "Missing apple-ios.yml or docs/ci-workflows-unblock-patch.md.",
        )
    else:
        for trigger in ("crates/runtime/src/**", "Cargo.toml", "Cargo.lock"):
            if trigger not in wf_text:
                _add(findings, 859, wf_rel, f"Missing path trigger: {trigger}.")
        for game in ("u1", "u2", "u3"):
            if not re.search(rf"\b{game}\b", wf_text):
                _add(findings, 859, wf_rel, f"Simulator smoke must cover {game}.")
        if "continue-on-error: true" in wf_text:
            _add(
                findings,
                859,
                wf_rel,
                "apple-ios smoke must not mask failures with continue-on-error: true.",
            )

    run_sh = _read(root, "tests/apple_nojit/run.sh")
    if run_sh is None:
        _add(findings, 859, "tests/apple_nojit/run.sh", "Missing tests/apple_nojit/run.sh.")
    else:
        if "github.com/bloodborne-native/bbcpu" in run_sh or "zyantific/zydis" in run_sh:
            _add(
                findings,
                859,
                "tests/apple_nojit/run.sh",
                "run.sh must not clone upstream bbcpu or zydis; use vendored apple/vendor/bbcpu.",
            )
        if "apple/vendor/bbcpu" not in run_sh or "UU_BBCPU_" not in run_sh:
            _add(
                findings,
                859,
                "tests/apple_nojit/run.sh",
                "run.sh must validate vendored apple/vendor/bbcpu with UU_BBCPU_* symbols.",
            )

    host_c = _read(root, "tests/recomp/host.c")
    if host_c is not None and "void *runtime_low_map" in host_c:
        _add(
            findings,
            859,
            "tests/recomp/host.c",
            "host.c must not define an isolated local void *runtime_low_map stub.",
        )

    bundle_sh = _read(root, "packaging/macos/bundle.sh")
    if bundle_sh is None:
        _add(findings, 859, "packaging/macos/bundle.sh", "Missing packaging/macos/bundle.sh.")
    elif "rust_licences.py" not in bundle_sh or "--target aarch64-apple-darwin" not in bundle_sh:
        _add(
            findings,
            859,
            "packaging/macos/bundle.sh",
            "bundle.sh must call rust_licences.py with --target aarch64-apple-darwin.",
        )

    rust_lic = _read(root, "packaging/rust_licences.py")
    if rust_lic is None:
        _add(findings, 859, "packaging/rust_licences.py", "Missing packaging/rust_licences.py.")
    elif "uncharted_recomp" not in rust_lic:
        _add(
            findings,
            859,
            "packaging/rust_licences.py",
            "rust_licences.py must include uncharted_recomp.",
        )

    lic_chk = _read(root, "packaging/licence_check.py")
    if lic_chk is None:
        _add(findings, 859, "packaging/licence_check.py", "Missing packaging/licence_check.py.")
    else:
        for scan_dir in ("crates/recomp", "tests/recomp"):
            if scan_dir not in lic_chk:
                _add(
                    findings,
                    859,
                    "packaging/licence_check.py",
                    f"licence_check.py must scan {scan_dir}.",
                )
        forbidden_token = "GPL-" + "3.0"
        if forbidden_token not in lic_chk and "GPL" not in lic_chk:
            _add(
                findings,
                859,
                "packaging/licence_check.py",
                "licence_check.py must guard against forbidden copyleft license bleed.",
            )

    ci_py = _read(root, "tools/ci_unittest.py")
    if ci_py is None:
        _add(findings, 859, "tools/ci_unittest.py", "Missing tools/ci_unittest.py.")
    elif "macos" not in ci_py.lower():
        _add(findings, 859, "tools/ci_unittest.py", "ci_unittest.py must support macos.")
    return findings


def check_issue_858(root: Path) -> list[Finding]:
    """Mac-hub iOS Dropbox stager, save-relay download C FFI, streaming URLSession, & PKCE scheme."""
    findings: list[Finding] = []
    stager_rel, stager_text = _first_existing(
        root,
        ("apple/stage_dropbox_ios.sh", "crates/core/src/assets.rs"),
    )
    if stager_rel is None or stager_text is None:
        _add(
            findings,
            858,
            "apple/stage_dropbox_ios.sh",
            "Missing Mac-hub iOS payload stager (apple/stage_dropbox_ios.sh or GameAssetManifest emitter).",
        )
    else:
        if "prepare" not in stager_text.lower():
            _add(findings, 858, stager_rel, "Stager must run or require prepare outputs.")
        if "GameAssetManifest" not in stager_text or '"game"' not in stager_text:
            _add(findings, 858, stager_rel, 'Stager must emit "game" in GameAssetManifest.')

    hdr_rel, hdr_text = _first_existing(
        root,
        ("android/apk/native/save_relay.h", "apple/ios/App/save_relay.h"),
    )
    if hdr_rel is None or hdr_text is None:
        _add(findings, 858, "android/apk/native/save_relay.h", "Missing save_relay.h header.")
    elif "save_relay_download" not in hdr_text and "download_game_files" not in hdr_text:
        _add(
            findings,
            858,
            hdr_rel,
            "save_relay.h must declare save_relay_download or download_game_files.",
        )

    relay_swift_rel = "apple/ios/App/RelayHost.swift"
    relay_swift = _read(root, relay_swift_rel)
    if relay_swift is None:
        _add(findings, 858, relay_swift_rel, f"Missing {relay_swift_rel}.")
    else:
        if "transfer.body.append(data)" in relay_swift:
            _add(
                findings,
                858,
                relay_swift_rel,
                "URLSessionNetwork must not buffer full downloads in RAM via transfer.body.append(data).",
            )
        if ".part" not in relay_swift or (
            "URLSessionDownloadTask" not in relay_swift and "FileHandle" not in relay_swift
        ):
            _add(
                findings,
                858,
                relay_swift_rel,
                "URLSessionNetwork must stream downloads to .part files via URLSessionDownloadTask or FileHandle.",
            )
        if "save_relay_download" not in relay_swift and "download_game_files" not in relay_swift:
            _add(
                findings,
                858,
                relay_swift_rel,
                "RelayHost.swift must expose resumable save-relay download entry points.",
            )

    plist_rel = "apple/ios/Info.plist.in"
    plist = _read(root, plist_rel)
    if plist is None:
        _add(findings, 858, plist_rel, f"Missing {plist_rel}.")
    elif "CFBundleURLTypes" not in plist or "CFBundleURLSchemes" not in plist:
        _add(
            findings,
            858,
            plist_rel,
            "Info.plist.in must declare CFBundleURLTypes and CFBundleURLSchemes for PKCE OAuth.",
        )

    scene_rel = "apple/ios/App/SceneDelegate.swift"
    scene = _read(root, scene_rel)
    if scene is None:
        _add(findings, 858, scene_rel, f"Missing {scene_rel}.")
    elif (
        (
            "scene(_:openURLContexts:)" not in scene
            and not re.search(r"func\s+scene\s*\([^)]*openURLContexts\s*:", scene)
        )
        or "save_relay_sign_in_finish" not in scene
    ):
        _add(
            findings,
            858,
            scene_rel,
            "SceneDelegate.swift must route scene(_:openURLContexts:) to save_relay_sign_in_finish.",
        )
    return findings


def check_issue_848(root: Path) -> list[Finding]:
    """PIPELINE.md and docs/ARCHITECTURE.md 2026-11-23+ repository truth sync."""
    findings: list[Finding] = []
    pipe_rel = "PIPELINE.md"
    pipe = _read(root, pipe_rel)
    if pipe is None:
        _add(findings, 848, pipe_rel, "Missing PIPELINE.md.")
    else:
        stale_phrases = (
            "scope/status refreshed 2026-11-06",
            "retain the legacy C/C++/Python path",
            "skeleton CLI (every command still says not built)",
            "Apple and Android engine/app adoption is still planned",
        )
        for phrase in stale_phrases:
            if phrase in pipe:
                _add(findings, 848, pipe_rel, f"Stale claim remains in PIPELINE.md: '{phrase}'.")
        if "(ARM64 / Adreno)" in pipe and "Tensor" not in pipe and "Mali" not in pipe:
            _add(
                findings,
                848,
                pipe_rel,
                "PIPELINE.md Android section must mention Google Tensor / Mali, not only Adreno.",
            )
        if "crates/recomp" not in pipe or "android/apk/" not in pipe:
            _add(
                findings,
                848,
                pipe_rel,
                "PIPELINE.md must reflect crates/recomp and android/apk/ per 2026-11-23 SPEC update.",
            )

    arch_rel = "docs/ARCHITECTURE.md"
    arch = _read(root, arch_rel)
    if arch is None:
        _add(findings, 848, arch_rel, "Missing docs/ARCHITECTURE.md.")
    else:
        if "GTK4 on Linux and Tkinter on Windows" in arch:
            _add(
                findings,
                848,
                arch_rel,
                "ARCHITECTURE.md must not claim launcher is GTK4 on Linux and Tkinter on Windows.",
            )
        for old_c in (
            "runtime_memory.c",
            "runtime_ajm.c",
            "runtime_services.c",
            "runtime_thread.c",
            "runtime_fiber.c",
        ):
            if old_c in arch:
                _add(
                    findings,
                    848,
                    arch_rel,
                    f"ARCHITECTURE.md lists deleted C file {old_c} as active.",
                )
        if "crates/runtime/src/" not in arch or "Slint" not in arch:
            _add(
                findings,
                848,
                arch_rel,
                "ARCHITECTURE.md must reference crates/runtime/src/*.rs and Slint app/ launcher.",
            )
    return findings


_CHECKS = {
    249: check_issue_249,
    946: check_issue_946,
    944: check_issue_944,
    860: check_issue_860,
    859: check_issue_859,
    858: check_issue_858,
    848: check_issue_848,
}


def audit_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for issue in ISSUES:
        findings.extend(_CHECKS[issue](root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    findings = audit_repo(root)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    by_issue = {
        str(issue): [f.to_dict() for f in findings if f.issue == issue]
        for issue in ISSUES
    }
    return {
        "wave": 65,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": [f.to_dict() for f in findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 65 Wave 2 auditor (M18 Save Relay, Apple recomp/no-JIT, Dropbox, pipeline)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any finding (including warnings).")
    args = parser.parse_args(argv)

    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for f in report["findings"]:
            assert isinstance(f, dict)
            print(f"[#{f['issue']}] {f['severity'].upper()} {f['file']}: {f['message']}")
        print(
            f"Wave 65 summary: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )

    if args.strict:
        return 1 if report["total_findings"] > 0 else 0
    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
