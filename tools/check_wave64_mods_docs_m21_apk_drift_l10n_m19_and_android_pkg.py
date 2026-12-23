# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (832, 940, 915, 882, 872, 855, 854)

_DUMP_ROOT_TOKEN = "dvdroot_" + "ps4"
_TITLE_ID_RE = re.compile(r"\b" + "CU" + "SA" + r"\d{5}\b")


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


def _read_text(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def check_issue_832(root: Path) -> list[Finding]:
    """Check MODS, continue-screen, and keyboard-prompts docs truth sync."""
    findings: list[Finding] = []
    for rel in ("docs/MODS.md", "docs/ru/MODS.md"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(Finding(832, "error", rel, f"Missing {rel}."))
            continue
        for bad_token, reason in (
            ("--dump", "invalid legacy --dump CLI invocation"),
            ("bash run.sh", "retired 'bash run.sh' CLI invocation"),
            ('AppVer="01.09"', "legacy AppVer 01.09 leftover"),
            ("Bloodborne.xml", "legacy Bloodborne.xml leftover"),
            (_DUMP_ROOT_TOKEN, "raw PS4 dump-root folder token leftover"),
        ):
            if bad_token in text:
                findings.append(Finding(832, "error", rel, f"Found {reason}."))
        if _TITLE_ID_RE.search(text):
            findings.append(
                Finding(832, "error", rel, "Found raw 5-digit PS4 title ID leftover.")
            )
        if re.search(r"mods?\s+(?:ui\s+)?tab\s+is\s+wired|wired\s+launcher\s+mods?", text, re.IGNORECASE):
            findings.append(
                Finding(
                    832,
                    "error",
                    rel,
                    "Incorrect claim of wired launcher Mods UI tab; mods are CLI/folder-driven.",
                )
            )

    cont_rel = "docs/continue-screen.md"
    cont = _read_text(root, cont_rel)
    if cont is None:
        findings.append(Finding(832, "error", cont_rel, "Missing continue-screen.md."))
    else:
        if "Slint" not in cont:
            findings.append(
                Finding(
                    832,
                    "error",
                    cont_rel,
                    "continue-screen.md must document the Stage 2.04-2.06 Slint launcher.",
                )
            )
        if re.search(r"draft\s+python\s+launcher", cont, re.IGNORECASE):
            findings.append(
                Finding(
                    832,
                    "error",
                    cont_rel,
                    "Stale draft Python launcher description in continue-screen.md.",
                )
            )

    kbd_rel = "docs/keyboard-prompts.md"
    kbd = _read_text(root, kbd_rel)
    if kbd is None:
        findings.append(Finding(832, "error", kbd_rel, "Missing keyboard-prompts.md."))
    else:
        if "crates/runtime/src/pad" not in kbd or "Slint" not in kbd:
            findings.append(
                Finding(
                    832,
                    "error",
                    kbd_rel,
                    "keyboard-prompts.md must reflect crates/runtime/src/pad and Slint key handling.",
                )
            )
        if "runtime_pad.c" in kbd or re.search(r"tk\s+keysym|tkinter", kbd, re.IGNORECASE):
            findings.append(
                Finding(
                    832,
                    "error",
                    kbd_rel,
                    "Stale reference to deleted runtime_pad.c or Tk keysyms.",
                )
            )
    return findings


def check_issue_940(root: Path) -> list[Finding]:
    """Check 4-way M21 display / aspect / ResizeMonitor / BbResizeTracker convergence."""
    findings: list[Finding] = []
    for rel in ("crates/core/src/render_size.rs", "crates/core/src/aspect.rs"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(Finding(940, "error", rel, f"Missing canonical math file {rel}."))

    rt_rel = "crates/runtime/src/display.rs"
    rt_text = _read_text(root, rt_rel)
    if rt_text is None:
        findings.append(Finding(940, "error", rt_rel, "Missing runtime display.rs."))
    elif re.search(r'extern\s+"C"\s+fn\s+uncharted_runtime_\w*resize\w*', rt_text):
        findings.append(
            Finding(
                940,
                "error",
                rt_rel,
                "Duplicate/uncalled uncharted_runtime_* resize FFI export detected.",
            )
        )

    bbgpu = _read_text(root, "gpu/shim/bbgpu.cpp")
    resize_h = _read_text(root, "gpu/shim/bbport_resize.h")
    android_disp = _read_text(root, "android/apk/src/display.rs")
    if resize_h is None:
        findings.append(
            Finding(940, "error", "gpu/shim/bbport_resize.h", "Missing bbport_resize.h.")
        )
    if bbgpu is None:
        findings.append(Finding(940, "error", "gpu/shim/bbgpu.cpp", "Missing bbgpu.cpp."))
    if android_disp is None:
        findings.append(
            Finding(940, "error", "android/apk/src/display.rs", "Missing android display.rs.")
        )

    if rt_text is not None and resize_h is not None:
        rt_ms = re.search(r"RESIZE_DEBOUNCE_MS\s*[:=]\s*\w+\s*=\s*(\d+)", rt_text)
        sh_ms = re.search(r"RESIZE_DEBOUNCE_MS\s*=\s*(\d+)", resize_h)
        if rt_ms and sh_ms and rt_ms.group(1) != sh_ms.group(1):
            findings.append(
                Finding(
                    940,
                    "error",
                    "gpu/shim/bbport_resize.h",
                    f"ResizeMonitor debounce ({rt_ms.group(1)}ms) diverges from BbResizeTracker ({sh_ms.group(1)}ms).",
                )
            )
    return findings


def check_issue_915(root: Path) -> list[Finding]:
    """Check android/apk aspect.rs, gamepad.rs, and driver.rs parity."""
    findings: list[Finding] = []
    aspect_rel = "android/apk/src/aspect.rs"
    aspect = _read_text(root, aspect_rel)
    if aspect is None:
        findings.append(Finding(915, "error", aspect_rel, "Missing android aspect.rs."))
    else:
        if re.search(r'extern\s+"C"\s+fn\s+uncharted_android_', aspect):
            findings.append(
                Finding(
                    915,
                    "error",
                    aspect_rel,
                    "Dead uncharted_android_* C-ABI export in aspect.rs.",
                )
            )
        if "uncharted_core::aspect" not in aspect and "crates/core" not in aspect:
            if re.search(r"\bfn\s+(?:aspect_fit|letterbox_rect)\s*\(", aspect):
                findings.append(
                    Finding(
                        915,
                        "error",
                        aspect_rel,
                        "Duplicated local aspect math instead of reusing uncharted_core::aspect.",
                    )
                )

    gp_rel = "android/apk/src/gamepad.rs"
    gp = _read_text(root, gp_rel)
    if gp is None:
        findings.append(Finding(915, "error", gp_rel, "Missing android gamepad.rs."))
    else:
        gp_lower = gp.lower()
        for family in ("xbox", "xinput", "sixaxis", "pro controller"):
            if family not in gp_lower:
                findings.append(
                    Finding(
                        915,
                        "error",
                        gp_rel,
                        f"Missing controller-family detection for '{family}'.",
                    )
                )
        if "Option<Nav>" not in gp:
            findings.append(
                Finding(
                    915,
                    "error",
                    gp_rel,
                    "Missing Option<Nav> analog-stick edge tracking in gamepad.rs.",
                )
            )

    drv_rs_rel = "android/apk/src/driver.rs"
    drv_h_rel = "android/driver_loader.h"
    drv_rs = _read_text(root, drv_rs_rel)
    drv_h = _read_text(root, drv_h_rel)
    if drv_rs is None:
        findings.append(Finding(915, "error", drv_rs_rel, "Missing android driver.rs."))
    if drv_h is None:
        findings.append(Finding(915, "error", drv_h_rel, "Missing android/driver_loader.h."))
    if drv_rs is not None and drv_h is not None:
        rs_ver = re.search(r"DRIVER_ABI_VERSION\s*:\s*\w+\s*=\s*(\d+)", drv_rs)
        h_ver = re.search(r"DRIVER_ABI_VERSION\s+(\d+)", drv_h)
        if rs_ver and h_ver and rs_ver.group(1) != h_ver.group(1):
            findings.append(
                Finding(
                    915,
                    "error",
                    drv_rs_rel,
                    f"DRIVER_ABI_VERSION mismatch: driver.rs={rs_ver.group(1)} vs driver_loader.h={h_ver.group(1)}.",
                )
            )
    return findings


def check_issue_882(root: Path) -> list[Finding]:
    """Check M10 Slint @tr coverage, 11 Choice labels, and Rust launcher Texts usage."""
    findings: list[Finding] = []
    slint_rel = "app/ui/app.slint"
    slint = _read_text(root, slint_rel)
    if slint is None:
        findings.append(Finding(882, "error", slint_rel, "Missing app/ui/app.slint."))
    else:
        required_tr = ("Saves", "Settings", "Tuning...", "Tune this device", "Please wait")
        for label in required_tr:
            escaped = re.escape(label)
            if re.search(rf'(?<!@tr\()"{escaped}"', slint):
                findings.append(
                    Finding(
                        882,
                        "error",
                        slint_rel,
                        f'Unwrapped English literal "{label}" found outside @tr(...).',
                    )
                )

    main_rel = "app/src/main.rs"
    main_rs = _read_text(root, main_rel)
    if main_rs is None:
        findings.append(Finding(882, "error", main_rel, "Missing app/src/main.rs."))
    else:
        choices = re.findall(r"Choice\s*\{([^}]+)\}", main_rs)
        if len(choices) < 11:
            findings.append(
                Finding(
                    882,
                    "error",
                    main_rel,
                    f"Expected 11 Choice definitions routed through Texts, found {len(choices)}.",
                )
            )
        else:
            unlocalized = [c for c in choices if "texts." not in c and "Texts" not in c]
            if unlocalized:
                findings.append(
                    Finding(
                        882,
                        "error",
                        main_rel,
                        f"{len(unlocalized)} of {len(choices)} Choice labels are not routed through Texts.",
                    )
                )

    rust_ui_files = (
        "app/src/firstrun.rs",
        "app/src/card.rs",
        "app/src/vm/saves.rs",
        "app/src/vm/fleet.rs",
        "app/src/vm/settings.rs",
        "app/src/vm/trophies.rs",
    )
    unwrapped_call_re = re.compile(
        r'(?:set_status|set_title|set_label|SharedString::from)\(\s*"[A-Za-z][^"]*"\s*\)'
    )
    for rel in rust_ui_files:
        text = _read_text(root, rel)
        if text is None:
            continue
        if unwrapped_call_re.search(text):
            findings.append(
                Finding(
                    882,
                    "warning",
                    rel,
                    "Unwrapped user-visible English string literal in Rust UI view.",
                )
            )
    return findings


def check_issue_872(root: Path) -> list[Finding]:
    """Check M19 updater wiring and install.sh repo slug."""
    findings: list[Finding] = []
    caller_hits = 0
    marker_hits: set[str] = set()
    for base in ("app", "crates/cli"):
        base_path = root / base
        if not base_path.is_dir():
            continue
        for rs_file in base_path.rglob("*.rs"):
            rel_parts = rs_file.relative_to(root).parts
            if "tests" in rel_parts:
                continue
            text = rs_file.read_text(encoding="utf-8", errors="replace")
            code_only = text.split("#[cfg(test)]", 1)[0]
            if re.search(r"update::update\s*\(", code_only):
                caller_hits += 1
            for marker in ("LINUX_BUILD", "NO_UPDATE_CHECK"):
                if marker in code_only:
                    marker_hits.add(marker)

    if caller_hits == 0:
        findings.append(
            Finding(
                872,
                "error",
                "crates/core/src/update.rs",
                "crates/core::update::update has no non-test callers in app/ or crates/cli/.",
            )
        )
    for marker in ("LINUX_BUILD", "NO_UPDATE_CHECK"):
        if marker not in marker_hits:
            findings.append(
                Finding(
                    872,
                    "error",
                    "crates/core/src/update.rs",
                    f"Channel-suppression marker '{marker}' is not wired in app/ or crates/cli/.",
                )
            )

    install_rel = "install.sh"
    install = _read_text(root, install_rel)
    if install is None:
        findings.append(Finding(872, "error", install_rel, "Missing install.sh."))
    else:
        if "spacepepperoni/uncharted_Linux" in install:
            findings.append(
                Finding(
                    872,
                    "error",
                    install_rel,
                    "install.sh still references legacy slug 'spacepepperoni/uncharted_Linux'.",
                )
            )
        if "iannitram/Uncharted-Universal" not in install:
            findings.append(
                Finding(
                    872,
                    "error",
                    install_rel,
                    "install.sh must reference 'iannitram/Uncharted-Universal'.",
                )
            )
    return findings


def check_issue_855(root: Path) -> list[Finding]:
    """Check Android host C++ test runner execution in build.sh and CI."""
    findings: list[Finding] = []
    runner_rel = "android/scripts/run_host_cpp_tests.sh"
    runner = _read_text(root, runner_rel)
    if runner is None:
        findings.append(Finding(855, "error", runner_rel, "Missing run_host_cpp_tests.sh."))
    else:
        for test_cpp in (
            "tests/test_android_vulkan_loader.cpp",
            "android/test_save_relay_bridge.cpp",
            "android/test_save_relay_real.cpp",
        ):
            if test_cpp not in runner:
                findings.append(
                    Finding(
                        855,
                        "error",
                        runner_rel,
                        f"run_host_cpp_tests.sh does not compile/run {test_cpp}.",
                    )
                )

    build_sh_rel = "packaging/linux/build.sh"
    build_sh = _read_text(root, build_sh_rel)
    if build_sh is None or "run_host_cpp_tests.sh" not in build_sh:
        findings.append(
            Finding(
                855,
                "error",
                build_sh_rel,
                "packaging/linux/build.sh --test must invoke run_host_cpp_tests.sh.",
            )
        )

    check_yml = _read_text(root, ".github/workflows/check.yml")
    patch_doc = _read_text(root, "docs/ci-workflows-unblock-patch.md")
    in_ci = (check_yml is not None and "run_host_cpp_tests.sh" in check_yml) or (
        patch_doc is not None and "run_host_cpp_tests.sh" in patch_doc
    )
    if not in_ci:
        findings.append(
            Finding(
                855,
                "error",
                ".github/workflows/check.yml",
                "CI android job (or ci-workflows-unblock-patch.md) must invoke run_host_cpp_tests.sh.",
            )
        )
    return findings


def check_issue_854(root: Path) -> list[Finding]:
    """Check Android shared release signing, APK naming/scan, export, staging, and hub_android."""
    findings: list[Finding] = []
    build_apks_rel = "android/scripts/build_apks.sh"
    build_apks = _read_text(root, build_apks_rel)
    if build_apks is None:
        findings.append(Finding(854, "error", build_apks_rel, "Missing build_apks.sh."))
    else:
        if "debug.keystore" in build_apks:
            findings.append(
                Finding(
                    854,
                    "error",
                    build_apks_rel,
                    "build_apks.sh must not use ephemeral debug.keystore for u1/u2/u3.",
                )
            )
        if not re.search(r"RELEASE_KEYSTORE|SHARED_KEYSTORE|release\.keystore", build_apks):
            findings.append(
                Finding(
                    854,
                    "error",
                    build_apks_rel,
                    "build_apks.sh must enforce a shared release keystore across u1/u2/u3.",
                )
            )
        if not re.search(r"uncharted-[^\s\"']+-.*\.apk", build_apks):
            findings.append(
                Finding(
                    854,
                    "error",
                    build_apks_rel,
                    "build_apks.sh must emit versioned uncharted-<game>-<version>.apk names.",
                )
            )

    naming_rel = "android/scripts/check_apk_release_naming.sh"
    if _read_text(root, naming_rel) is None:
        findings.append(
            Finding(854, "error", naming_rel, "Missing check_apk_release_naming.sh.")
        )

    scan_rel = "tools/check_apk_no_game_data.py"
    scan_py = _read_text(root, scan_rel)
    if scan_py is None or "zipfile" not in scan_py:
        findings.append(
            Finding(
                854,
                "error",
                scan_rel,
                "tools/check_apk_no_game_data.py must exist and scan .apk archives via zipfile.",
            )
        )

    export_rel = "android/scripts/export_apks.sh"
    export_sh = _read_text(root, export_rel)
    if export_sh is None or ".partial" not in export_sh or "mv " not in export_sh:
        findings.append(
            Finding(
                854,
                "error",
                export_rel,
                "export_apks.sh must perform atomic .partial local export with mv.",
            )
        )

    stage_rel = "android/scripts/stage_dropbox_game.sh"
    stage_sh = _read_text(root, stage_rel)
    if stage_sh is None or "--prepared-dir" not in stage_sh:
        findings.append(
            Finding(
                854,
                "error",
                stage_rel,
                "stage_dropbox_game.sh must enforce --prepared-dir.",
            )
        )

    hub_android_rel = "crates/core/src/hub_android.rs"
    hub_android = _read_text(root, hub_android_rel)
    if hub_android is None or "AndroidHubManifest" not in hub_android:
        findings.append(
            Finding(
                854,
                "error",
                hub_android_rel,
                "crates/core/src/hub_android.rs must define AndroidHubManifest.",
            )
        )

    for rel in ("crates/core/src/hub.rs", "crates/cli/src/commands/hub.rs"):
        text = _read_text(root, rel)
        if text is None or ("hub_android" not in text and "AndroidHubManifest" not in text):
            findings.append(
                Finding(
                    854,
                    "error",
                    rel,
                    f"{rel} must wire hub_android / AndroidHubManifest.",
                )
            )
    return findings


def audit_repo(root: Path) -> list[Finding]:
    """Run all Wave 5 checks in ISSUES order."""
    checks = (
        check_issue_832,
        check_issue_940,
        check_issue_915,
        check_issue_882,
        check_issue_872,
        check_issue_855,
        check_issue_854,
    )
    findings: list[Finding] = []
    for fn in checks:
        findings.extend(fn(root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    """Build structured JSON-serializable audit report."""
    findings = audit_repo(root)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    by_issue = {str(i): sum(1 for f in findings if f.issue == i) for i in ISSUES}
    return {
        "wave": 64,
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
        description="Audit Wave 64 Wave 5 invariants (#832, #940, #915, #882, #872, #855, #854)."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on any finding (including warnings).",
    )
    args = parser.parse_args(argv)
    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave 64 Wave 5 audit: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(
                f"  [#{item['issue']}] {item['severity'].upper()} {item['file']}: {item['message']}"
            )
    if args.strict:
        return 1 if report["total_findings"] > 0 else 0
    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
