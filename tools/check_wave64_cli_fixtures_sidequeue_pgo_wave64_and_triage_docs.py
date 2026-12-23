# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (932, 967, 909, 895, 838, 837, 833)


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


def check_issue_932(root: Path) -> list[Finding]:
    """Check crates/cli test fixture dedup and non-NOT_BUILT exit assertions."""
    findings: list[Finding] = []
    common_rel = "crates/cli/tests/common/mod.rs"
    common = _read_text(root, common_rel)
    if common is None:
        findings.append(
            Finding(932, "error", common_rel, "Missing shared CLI test fixture module.")
        )
    else:
        for token, label in (
            ("TempDir", "TempDir helper"),
            ("fn sfo", "sfo fixture helper"),
            ("make_dump", "dump fixture helper"),
        ):
            if token not in common:
                findings.append(
                    Finding(
                        932,
                        "error",
                        common_rel,
                        f"Shared fixture module missing {label} ({token}).",
                    )
                )

    targets = (
        "crates/cli/tests/cli.rs",
        "crates/cli/tests/hub_loopback.rs",
        "crates/cli/src/setup.rs",
    )
    dup_patterns = (
        (re.compile(r"\bstruct\s+TempDir\b"), "duplicate local struct TempDir"),
        (re.compile(r"\bfn\s+sfo\s*\("), "duplicate local fn sfo"),
        (re.compile(r"\bfn\s+make_dump\s*\("), "duplicate local fn make_dump"),
    )
    stub_exit_patterns = (
        re.compile(r"matches!\s*\([^)]*\b3\b"),
        re.compile(r"\bcode\s*==\s*3\b"),
        re.compile(r"0\s*\|\s*3"),
    )

    for rel in targets:
        text = _read_text(root, rel)
        if text is None:
            continue
        for pat, desc in dup_patterns:
            if pat.search(text):
                findings.append(
                    Finding(932, "error", rel, f"Found {desc}; use common/mod.rs.")
                )
        for line in text.splitlines():
            lower = line.lower()
            if "prepare" in lower or "steam-add" in lower or "steam_add" in lower or "not_built" in lower or "code" in lower:
                for pat in stub_exit_patterns:
                    if pat.search(line):
                        findings.append(
                            Finding(
                                932,
                                "error",
                                rel,
                                "Stub-era assertion still accepts exit code 3 (NOT_BUILT).",
                            )
                        )
                        break
    return findings


def _extract_cpp_function_body(text: str, name: str) -> str:
    match = re.search(rf"\b{re.escape(name)}\s*\(", text)
    if not match:
        return ""
    brace_start = text.find("{", match.end())
    if brace_start == -1:
        return ""
    depth = 0
    for idx in range(brace_start, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[brace_start : idx + 1]
    return text[brace_start:]


def check_issue_967(root: Path) -> list[Finding]:
    """Check buffer_cache.cpp unified SideQueue eErrorDeviceLost and UploadCopies dedup."""
    findings: list[Finding] = []
    rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    text = _read_text(root, rel)
    if text is None:
        return [Finding(967, "error", rel, "Missing buffer_cache.cpp.")]

    if "vk::Result::eErrorDeviceLost" not in text:
        findings.append(
            Finding(
                967,
                "error",
                rel,
                "SideQueue handling missing vk::Result::eErrorDeviceLost check.",
            )
        )

    download_body = _extract_cpp_function_body(text, "DownloadOnSideQueue")
    helper_match = re.search(
        r"\b(SubmitAndWaitSideQueue|WaitSideQueue|RunOnSideQueue)\s*\(",
        text,
    )
    if not helper_match:
        findings.append(
            Finding(
                967,
                "error",
                rel,
                "Missing unified SideQueue submit/wait helper function.",
            )
        )
    elif download_body and helper_match.group(1) not in download_body:
        findings.append(
            Finding(
                967,
                "error",
                rel,
                "DownloadOnSideQueue must route through the unified SideQueue helper.",
            )
        )

    for dead_flag in ("guest_part = false", "gated = false"):
        if dead_flag in text:
            findings.append(
                Finding(
                    967,
                    "warning",
                    rel,
                    f"Unused/dead branch flag detected: '{dead_flag}'.",
                )
            )

    batch_body = _extract_cpp_function_body(text, "DeferGuestCopyBatch")
    if batch_body and "DeferGuestCopy(" not in batch_body and "DeferGuestCopyImpl(" not in batch_body:
        findings.append(
            Finding(
                967,
                "warning",
                rel,
                "DeferGuestCopyBatch duplicates setup instead of delegating to DeferGuestCopy.",
            )
        )

    upload_body = _extract_cpp_function_body(text, "UploadCopies")
    if upload_body:
        toggle_hits = re.findall(r"BbToggle::DeferredUploads", upload_body)
        if len(toggle_hits) >= 2:
            findings.append(
                Finding(
                    967,
                    "warning",
                    rel,
                    "Redundant consecutive BbToggle::DeferredUploads checks in UploadCopies.",
                )
            )
    return findings


def check_issue_909(root: Path) -> list[Finding]:
    """Check BB_PGO_MAX_UNMATCHED CI budget and full Linux GPU unit-test execution."""
    findings: list[Finding] = []
    build_yml = _read_text(root, ".github/workflows/build.yml")
    patch_doc = _read_text(root, "docs/ci-workflows-unblock-patch.md")
    if build_yml is None and patch_doc is None:
        findings.append(
            Finding(
                909,
                "error",
                ".github/workflows/build.yml",
                "Missing CI workflow and unblock patch doc for BB_PGO_MAX_UNMATCHED.",
            )
        )
    else:
        pgo_re = re.compile(r"BB_PGO_MAX_UNMATCHED\s*[:=]\s*['\"]?\d+")
        has_budget = (build_yml is not None and bool(pgo_re.search(build_yml))) or (
            patch_doc is not None and bool(pgo_re.search(patch_doc))
        )
        if not has_budget:
            findings.append(
                Finding(
                    909,
                    "error",
                    ".github/workflows/build.yml",
                    "Missing explicit BB_PGO_MAX_UNMATCHED numeric threshold.",
                )
            )

    build_sh_rel = "packaging/linux/build.sh"
    build_sh = _read_text(root, build_sh_rel)
    if build_sh is None:
        findings.append(Finding(909, "error", build_sh_rel, "Missing Linux build.sh."))
    else:
        if re.search(r"\$\{tests\[@\]:0:\d+\}", build_sh):
            findings.append(
                Finding(
                    909,
                    "error",
                    build_sh_rel,
                    "Truncated ${tests[@]:0:N} slice skips compiled Linux GPU tests.",
                )
            )
        if "${tests[@]}" not in build_sh:
            findings.append(
                Finding(
                    909,
                    "error",
                    build_sh_rel,
                    "build.sh --test must execute all compiled binaries via ${tests[@]}.",
                )
            )
        for required_bin in ("shader-preload-test", "shim-boundary-test"):
            if required_bin not in build_sh:
                findings.append(
                    Finding(
                        909,
                        "error",
                        build_sh_rel,
                        f"build.sh --test missing required binary '{required_bin}'.",
                    )
                )
    return findings


def check_issue_895(root: Path) -> list[Finding]:
    """Check LowerWave64BallotPass 16-lane Tensor G2 / Mali-G710 subgroup lowering."""
    findings: list[Finding] = []
    rel = "gpu/shadps4/shader_recompiler/ir_passes/lower_wave64_pass.cpp"
    text = _read_text(root, rel)
    if text is None:
        return [Finding(895, "error", rel, "Missing lower_wave64_pass.cpp.")]

    if "profile.subgroup_size" not in text:
        findings.append(
            Finding(
                895,
                "error",
                rel,
                "LowerWave64BallotPass must consult profile.subgroup_size.",
            )
        )

    has_16_lane = bool(re.search(r"subgroup_size\s*==\s*16", text)) or (
        "16" in text and "15" in text and re.search(r"Imm32\(\s*4\s*\)", text) is not None
    )
    if not has_16_lane:
        findings.append(
            Finding(
                895,
                "error",
                rel,
                "Missing 16-lane subgroup lowering path (shift 4 / mask 15) for Mali-G710.",
            )
        )

    if re.search(r"num_threads\s*<=\s*32", text):
        findings.append(
            Finding(
                895,
                "error",
                rel,
                "Hardcoded 32-lane assumption 'num_threads <= 32' found.",
            )
        )
    if re.search(r"Imm32\(\s*5\s*\)", text) and "subgroup_size" not in text:
        findings.append(
            Finding(
                895,
                "error",
                rel,
                "Hardcoded Imm32(5) shift without profile.subgroup_size guard.",
            )
        )
    if re.search(r"&\s*31\b", text) and not re.search(r"subgroup_size\s*-\s*1|&\s*15\b", text):
        findings.append(
            Finding(
                895,
                "error",
                rel,
                "Hardcoded '& 31' lane mask without dynamic/16-lane mask handling.",
            )
        )
    return findings


def check_issue_838(root: Path) -> list[Finding]:
    """Check docs/shadps4-triage.md truth sync."""
    findings: list[Finding] = []
    rel = "docs/shadps4-triage.md"
    text = _read_text(root, rel)
    if text is None:
        return [Finding(838, "error", rel, "Missing docs/shadps4-triage.md.")]

    if re.search(r"no\s+(?:overlay|screenshot)|lacks?\s+(?:overlay|screenshot)|without\s+(?:overlay|screenshot)", text, re.IGNORECASE):
        findings.append(
            Finding(
                838,
                "error",
                rel,
                "Stale claim that vk_presenter lacks overlay or screenshot support.",
            )
        )

    for token in ("BbOverlay", "DumpRaw", "vk_instance.cpp"):
        if token not in text:
            findings.append(
                Finding(838, "error", rel, f"Missing required reference to '{token}'.")
            )

    for line in text.splitlines():
        if "#4818" in line and re.search(r"\bpending\b", line, re.IGNORECASE):
            findings.append(
                Finding(
                    838,
                    "error",
                    rel,
                    "#4818 is incorrectly marked pending; it has landed.",
                )
            )
            break

    if "runtime_file.c" in text:
        findings.append(
            Finding(
                838,
                "error",
                rel,
                "Stale reference to deleted runtime_file.c.",
            )
        )
    return findings


def check_issue_837(root: Path) -> list[Finding]:
    """Check docs/shadps4-core-delta.md AllowedShimHeaders parity."""
    findings: list[Finding] = []
    required_headers = (
        "bbport_stereo.h",
        "bbport_dlss_policy.h",
        "bbport_core_boundary.h",
    )
    delta_rel = "docs/shadps4-core-delta.md"
    delta_text = _read_text(root, delta_rel)
    if delta_text is None:
        return [Finding(837, "error", delta_rel, "Missing docs/shadps4-core-delta.md.")]

    if "AllowedShimHeaders" not in delta_text:
        findings.append(
            Finding(
                837,
                "error",
                delta_rel,
                "Missing AllowedShimHeaders section.",
            )
        )
    for header in required_headers:
        if header not in delta_text:
            findings.append(
                Finding(
                    837,
                    "error",
                    delta_rel,
                    f"AllowedShimHeaders omits '{header}'.",
                )
            )

    test_rel = "tests/test_shim_boundary.cpp"
    test_text = _read_text(root, test_rel)
    if test_text is not None:
        for header in required_headers:
            if header not in test_text:
                findings.append(
                    Finding(
                        837,
                        "error",
                        test_rel,
                        f"test_shim_boundary.cpp omits '{header}' from allowlist.",
                    )
                )
    return findings


def check_issue_833(root: Path) -> list[Finding]:
    """Check active docs for pending SPEC.md and retired binary/script references."""
    findings: list[Finding] = []

    readme = _read_text(root, "docs/README.md")
    if readme is None:
        findings.append(Finding(833, "error", "docs/README.md", "Missing docs/README.md."))
    else:
        for line in readme.splitlines():
            if "SPEC.md" in line:
                if re.search(r"\bapproved\b", line, re.IGNORECASE) and not re.search(
                    r"pending\s+re-approval|not\s+approved", line, re.IGNORECASE
                ):
                    findings.append(
                        Finding(
                            833,
                            "error",
                            "docs/README.md",
                            "SPEC.md must be described as pending re-approval, not approved.",
                        )
                    )
        if not re.search(r"SPEC\.md.*pending\s+re-approval", readme, re.IGNORECASE):
            findings.append(
                Finding(
                    833,
                    "error",
                    "docs/README.md",
                    "docs/README.md must describe SPEC.md as pending re-approval.",
                )
            )

    for rel in ("docs/BUILDING_LINUX.md", "docs/LINUX_BUILD.md"):
        text = _read_text(root, rel)
        if text is None:
            continue
        for retired in ("uncharted_pc", "bb-probe", "run.sh"):
            if retired in text:
                findings.append(
                    Finding(
                        833,
                        "error",
                        rel,
                        f"Retired binary/script reference '{retired}' found.",
                    )
                )

    pkg_doc = _read_text(root, "docs/PKG.md")
    if pkg_doc is not None and "test_pkg.py" in pkg_doc:
        findings.append(
            Finding(833, "error", "docs/PKG.md", "Stale reference to deleted test_pkg.py.")
        )

    overview = _read_text(root, "docs/maps/overview.md")
    if overview is not None and re.search(r"src/runtime\w*\.c", overview):
        findings.append(
            Finding(
                833,
                "error",
                "docs/maps/overview.md",
                "Stale reference to deleted src/runtime*.c.",
            )
        )

    resolution = _read_text(root, "docs/resolution.md")
    if resolution is not None:
        if re.search(r"windows[- ]only", resolution, re.IGNORECASE):
            findings.append(
                Finding(
                    833,
                    "error",
                    "docs/resolution.md",
                    "Stale claim that M21a is Windows-only.",
                )
            )
        if "01.02" in resolution:
            findings.append(
                Finding(
                    833,
                    "error",
                    "docs/resolution.md",
                    "Stale patch version '01.02' reference.",
                )
            )
    return findings


def audit_repo(root: Path) -> list[Finding]:
    """Run all Wave 4 checks in ISSUES order."""
    checks = (
        check_issue_932,
        check_issue_967,
        check_issue_909,
        check_issue_895,
        check_issue_838,
        check_issue_837,
        check_issue_833,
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
        description="Audit Wave 64 Wave 4 invariants (#932, #967, #909, #895, #838, #837, #833)."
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
            f"Wave 64 Wave 4 audit: {report['total_findings']} findings "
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
