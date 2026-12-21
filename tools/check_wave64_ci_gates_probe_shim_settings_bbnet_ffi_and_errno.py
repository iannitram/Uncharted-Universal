# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (913, 1014, 1000, 963, 959, 953, 938)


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


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def check_issue_913(root: Path) -> list[Finding]:
    """Check multi-platform ci_unittest.py, expected-test-skips.json, and archive gates."""
    findings: list[Finding] = []
    ci_py = root / "tools" / "ci_unittest.py"
    if not ci_py.is_file():
        findings.append(Finding(913, "error", "tools/ci_unittest.py", "Missing tools/ci_unittest.py."))
    else:
        text = _read_text(ci_py)
        if "--platform" not in text:
            findings.append(
                Finding(913, "error", "tools/ci_unittest.py", "ci_unittest.py must accept --platform.")
            )
        for os_name in ("linux", "windows", "macos"):
            if os_name not in text:
                findings.append(
                    Finding(
                        913,
                        "error",
                        "tools/ci_unittest.py",
                        f"ci_unittest.py missing platform value: {os_name}.",
                    )
                )

    skips = root / "tools" / "expected-test-skips.json"
    if not skips.is_file():
        findings.append(
            Finding(913, "error", "tools/expected-test-skips.json", "Missing tools/expected-test-skips.json.")
        )
    else:
        try:
            data = json.loads(_read_text(skips))
        except json.JSONDecodeError:
            data = {}
            findings.append(
                Finding(913, "error", "tools/expected-test-skips.json", "Invalid JSON in expected-test-skips.json.")
            )
        if isinstance(data, dict):
            for os_name in ("linux", "windows", "macos"):
                if os_name not in data:
                    findings.append(
                        Finding(
                            913,
                            "error",
                            "tools/expected-test-skips.json",
                            f"Missing per-OS key: {os_name}.",
                        )
                    )

    gate = root / "tools" / "check_no_game_data.sh"
    if not gate.is_file():
        findings.append(
            Finding(913, "error", "tools/check_no_game_data.sh", "Missing tools/check_no_game_data.sh.")
        )
    else:
        gate_text = _read_text(gate)
        if not (".zip" in gate_text and (".tar.gz" in gate_text or ".tgz" in gate_text)):
            findings.append(
                Finding(
                    913,
                    "error",
                    "tools/check_no_game_data.sh",
                    "check_no_game_data.sh must inspect both .zip and .tar.gz / .tgz archives.",
                )
            )

    workflow = root / ".github" / "workflows" / "build.yml"
    if workflow.is_file():
        wf_text = _read_text(workflow)
        for artifact in ("check_no_game_data.sh", "uncharted-windows.zip", "uncharted-linux", "uncharted-macos.zip"):
            if artifact not in wf_text:
                findings.append(
                    Finding(
                        913,
                        "error",
                        ".github/workflows/build.yml",
                        f"Release workflow missing {artifact} gate reference.",
                    )
                )
    return findings


def check_issue_1014(root: Path) -> list[Finding]:
    """Check src/probe.c retirement, RestartPlan::RunSh removal, and runtime entry hygiene."""
    findings: list[Finding] = []
    if (root / "src" / "probe.c").is_file():
        findings.append(
            Finding(
                1014,
                "error",
                "src/probe.c",
                "Legacy src/probe.c must be retired.",
            )
        )

    for folder in ("crates", "app"):
        base = root / folder
        if not base.is_dir():
            continue
        for rs_file in sorted(base.rglob("*.rs")):
            rel = rs_file.relative_to(root).as_posix()
            text = _read_text(rs_file)
            if "RestartPlan::RunSh" in text or "bash run.sh" in text:
                findings.append(
                    Finding(
                        1014,
                        "error",
                        rel,
                        "Stale RestartPlan::RunSh or bash run.sh reference remains.",
                    )
                )

    rt_src = root / "crates" / "runtime" / "src"
    if rt_src.is_dir():
        for rs_file in sorted(rt_src.rglob("*.rs")):
            rel = rs_file.relative_to(root).as_posix()
            text = _read_text(rs_file)
            if "Bloodborne" in text:
                findings.append(
                    Finding(
                        1014,
                        "error",
                        rel,
                        'Legacy "Bloodborne" fallback title remains in crates/runtime.',
                    )
                )

    for rel in ("crates/runtime/src/loader/entry.rs", "crates/runtime/src/lib.rs"):
        path = root / rel
        if path.is_file():
            text = _read_text(path)
            if re.search(r"#!\[allow\(unused_variables\)\]", text):
                findings.append(
                    Finding(
                        1014,
                        "error",
                        rel,
                        "Crate/file-wide #![allow(unused_variables)] must be removed.",
                    )
                )
    return findings


def check_issue_1000(root: Path) -> list[Finding]:
    """Check gpu/shim/bbport_settings.{h,cpp} convergence with Rust profiles and 8-item RESOLUTIONS."""
    findings: list[Finding] = []
    header = root / "gpu" / "shim" / "bbport_settings.h"
    impl = root / "gpu" / "shim" / "bbport_settings.cpp"
    if not header.is_file() or not impl.is_file():
        for rel in ("gpu/shim/bbport_settings.h", "gpu/shim/bbport_settings.cpp"):
            if not (root / rel).is_file():
                findings.append(Finding(1000, "error", rel, f"Missing {rel}."))
        return findings

    combined = _read_text(header) + "\n" + _read_text(impl)
    checks: tuple[tuple[str, str], ...] = (
        (r"\bDetectDeviceProfile\b", "Duplicate DetectDeviceProfile in bbport_settings."),
        (r"vblank_hz\s*==\s*45", "Unsupported vblank_hz == 45 check remains."),
        (r"\bStereoAnaglyph\b", "Unsupported StereoAnaglyph option remains."),
        (r"\bcheat_no_death\b", "Dead legacy effect cheat_no_death remains."),
        (r"\btweak_no_rally\b", "Dead legacy effect tweak_no_rally remains."),
        (r"\bmodel_lod\b", "Dead legacy model_lod setting remains."),
        (r"overwrite.*bbport\.ini|truncate.*bbport\.ini", "Destructive bbport.ini overwrite pattern remains."),
    )
    for pattern, msg in checks:
        if re.search(pattern, combined, re.IGNORECASE):
            findings.append(Finding(1000, "error", "gpu/shim/bbport_settings.cpp", msg))

    if "5120" not in combined:
        findings.append(
            Finding(
                1000,
                "error",
                "gpu/shim/bbport_settings.cpp",
                "OutputWidths[] must include 5120 (5120x2160 8-item RESOLUTIONS parity).",
            )
        )
    return findings


def check_issue_963(root: Path) -> list[Finding]:
    """Check gpu/CMakeLists.txt BB_ONLINE=OFF gating and bb-probe / LibAtrac9 dedup."""
    findings: list[Finding] = []
    rel = "gpu/CMakeLists.txt"
    cmake = root / rel
    if not cmake.is_file():
        findings.append(Finding(963, "error", rel, f"Missing {rel}."))
        return findings

    text = _read_text(cmake)
    if not re.search(r"option\(\s*BB_ONLINE\b[^)]*\bOFF\s*\)", text):
        findings.append(
            Finding(
                963,
                "error",
                rel,
                "bbnet must be gated behind option(BB_ONLINE ... OFF) defaulting to OFF.",
            )
        )
    if not re.search(r"if\s*\(\s*BB_ONLINE\s*\)", text):
        findings.append(
            Finding(
                963,
                "error",
                rel,
                "Missing if(BB_ONLINE) guard around bbnet / OpenSSL / protobuf / miniupnpc.",
            )
        )
    if re.search(r"add_executable\(\s*bb-probe\b", text):
        findings.append(
            Finding(
                963,
                "error",
                rel,
                "Duplicate Windows bb-probe target must be removed in favor of uncharted-run.",
            )
        )
    atrac_defs = re.findall(r"add_library\(\s*LibAtrac9\b", text)
    if len(atrac_defs) != 1:
        findings.append(
            Finding(
                963,
                "error",
                rel,
                f"Expected exactly 1 LibAtrac9 target definition, found {len(atrac_defs)}.",
            )
        )
    return findings


def check_issue_959(root: Path) -> list[Finding]:
    """Check intra-crate extern C roundtrips, AppContent consolidation, invitation_term, and abi/host.rs."""
    findings: list[Finding] = []
    rt_src = root / "crates" / "runtime" / "src"
    if not rt_src.is_dir():
        findings.append(Finding(959, "error", "crates/runtime/src", "Missing crates/runtime/src directory."))
        return findings

    roundtrip_syms = (
        "runtime_savedata_pick",
        "runtime_trophy_bind",
        "runtime_ndgi_set",
        "uncharted_benchmark_pad",
        "playgo_chunk_count",
    )
    app_content_files: list[str] = []
    for rs_file in sorted(rt_src.rglob("*.rs")):
        rel = rs_file.relative_to(root).as_posix()
        text = _read_text(rs_file)
        if re.search(r'extern\s+"C"\s*\{[^}]*\}', text, re.DOTALL):
            for sym in roundtrip_syms:
                if re.search(rf'extern\s+"C"\s*\{{[^}}]*\b{sym}\b', text, re.DOTALL):
                    findings.append(
                        Finding(
                            959,
                            "error",
                            rel,
                            f"Intra-crate extern \"C\" declaration for {sym}; use direct crate::* call.",
                        )
                    )
        if re.search(r"\bfn\s+sceAppContent\w+", text):
            app_content_files.append(rel)

    if len(app_content_files) > 1:
        findings.append(
            Finding(
                959,
                "error",
                "crates/runtime/src/services.rs",
                f"sceAppContent* symbols split across multiple files: {', '.join(app_content_files)}.",
            )
        )

    services = rt_src / "services.rs"
    if services.is_file():
        s_text = _read_text(services)
        m = re.search(r"fn\s+invitation_term\b[^{]*\{([^}]*)\}", s_text, re.DOTALL)
        if m and "dialog_term" not in m.group(1):
            findings.append(
                Finding(
                    959,
                    "error",
                    "crates/runtime/src/services.rs",
                    "invitation_term must delegate to dialog_term.",
                )
            )

    host = rt_src / "abi" / "host.rs"
    if host.is_file():
        h_text = _read_text(host)
        for dup_fn in ("resolve_chain", "report_modules"):
            if len(re.findall(rf"\bfn\s+{dup_fn}\b", h_text)) > 1:
                findings.append(
                    Finding(
                        959,
                        "error",
                        "crates/runtime/src/abi/host.rs",
                        f"Duplicate {dup_fn} definition in abi/host.rs.",
                    )
                )
    return findings


def check_issue_953(root: Path) -> list[Finding]:
    """Check single ERRNO TLS slot and shared FreeBSD errno / 0x8002_0000 helpers."""
    findings: list[Finding] = []
    errno_tls_files: list[str] = []
    for rel in ("crates/runtime/src/kernel.rs", "crates/runtime/src/file/guest.rs"):
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        if re.search(r"thread_local!\s*\{[^}]*\bERRNO\b", text, re.DOTALL):
            errno_tls_files.append(rel)
    if len(errno_tls_files) > 1:
        findings.append(
            Finding(
                953,
                "error",
                "crates/runtime/src/file/guest.rs",
                f"Split thread_local! ERRNO slots across: {', '.join(errno_tls_files)}.",
            )
        )

    base_table_files: list[str] = []
    for rel in (
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/sync.rs",
    ):
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        if re.search(r"const\s+ORBIS_KERNEL_ERROR_BASE\b|0x8002_0000\s*\+", text):
            base_table_files.append(rel)
    if len(base_table_files) > 1:
        findings.append(
            Finding(
                953,
                "error",
                "crates/runtime/src/kernel.rs",
                f"Duplicated FreeBSD errno / 0x8002_0000 mapping across: {', '.join(base_table_files)}.",
            )
        )
    return findings


def check_issue_938(root: Path) -> list[Finding]:
    """Check BB_GAME_DIR centralization, android/apk game metadata, and ELF64/SELF parser dedup."""
    findings: list[Finding] = []
    setup = root / "crates" / "cli" / "src" / "setup.rs"
    if setup.is_file():
        text = _read_text(setup)
        if re.search(r"BB_GAME_DIR_U[123]", text):
            findings.append(
                Finding(
                    938,
                    "error",
                    "crates/cli/src/setup.rs",
                    "BB_GAME_DIR_U1..3 resolution must live in crates/core, not crates/cli/src/setup.rs.",
                )
            )

    core_games = root / "crates" / "core" / "src" / "games.rs"
    android_game = root / "android" / "apk" / "src" / "game.rs"
    if android_game.is_file() and core_games.is_file():
        ag_text = _read_text(android_game)
        if "crates/core/src/games.rs" not in ag_text and "uncharted_core::games" not in ag_text:
            findings.append(
                Finding(
                    938,
                    "error",
                    "android/apk/src/game.rs",
                    "android/apk/src/game.rs must align with or re-export crates/core/src/games.rs.",
                )
            )

    elf_parser_copies: list[str] = []
    for rel in (
        "crates/core/src/prepare.rs",
        "crates/core/src/link.rs",
        "crates/core/src/patches.rs",
        "crates/core/src/dump.rs",
    ):
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        if re.search(r"\bfn\s+(parse_self|parse_elf64|eboot_segments|self_is_plain)\b", text):
            elf_parser_copies.append(rel)
    if len(elf_parser_copies) > 1:
        findings.append(
            Finding(
                938,
                "error",
                "crates/core/src",
                f"Duplicated SCE ELF64/SELF parsing across: {', '.join(elf_parser_copies)}.",
            )
        )
    return findings


_CHECKS = {
    913: check_issue_913,
    1014: check_issue_1014,
    1000: check_issue_1000,
    963: check_issue_963,
    959: check_issue_959,
    953: check_issue_953,
    938: check_issue_938,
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
    by_issue = {str(issue): sum(1 for f in findings if f.issue == issue) for issue in ISSUES}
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
        description="Wave 64 Wave 3 auditor for CI gates, probe retirement, shim settings, bbnet gating, FFI, and errno."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any findings (including warnings) exist.",
    )
    args = parser.parse_args(argv)
    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"Wave 64 (Wave 3) audit: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            assert isinstance(item, dict)
            print(f"  [#{item['issue']}] {item['severity']}: {item['file']} - {item['message']}")
    if args.strict:
        return 1 if report["total_findings"] else 0
    return 1 if report["error_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
