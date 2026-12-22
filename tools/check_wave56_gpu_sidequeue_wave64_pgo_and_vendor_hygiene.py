# Teaching guide — What it does: Audits Wave 56 GPU SideQueue DeviceLost propagation, Wave64 16-lane ballot lowering, PGO/GPU test coverage, shadowed log.h, sirit OpNClamp, bbport markers, and AllowedShimHeaders delta parity.
# How it fits: Pure stdlib Wave 56 (Train 26, Neon Wave 3) static repository auditor covering issues #967, #895, #909, #842, #845, #843, and #837 under GPL-2.0-only.
# What to read next: tests/test_wave56_gpu_sidequeue_wave64_pgo_and_vendor_hygiene.py and docs/wave56-runtime-convergence-and-gpu-wave64-pgo-plan.md.
"""Wave 56 Wave 3 static auditor for #967, #895, #909, #842, #845, #843, and #837."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 56
ISSUES = [967, 895, 909, 842, 845, 843, 837]
CHECKER_ISSUES = ISSUES

WAVE64_CANONICAL_PATH = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"
WAVE64_FALLBACK_PATHS = (
    "gpu/shadps4/shader_recompiler/frontend/pass/lower_wave64_pass.cpp",
    "gpu/shadps4/shader_recompiler/lower_wave64_pass.cpp",
)

ANDROID_CPP_TESTS = (
    "test_android_vulkan_loader.cpp",
    "test_save_relay_bridge.cpp",
    "test_save_relay_real.cpp",
)

MODIFIED_SHADPS4_FILES = (
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
    "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
    "gpu/shadps4/video_core/texture_cache/sampler.h",
    "gpu/shadps4/video_core/texture_cache/sampler.cpp",
)

CORE_BOUNDARY_REQUIRED_HEADERS = (
    "bbport_stereo.h",
    "bbport_dlss_policy.h",
    "bbport_core_boundary.h",
)

_REQUIRED_SHADPS4_TEST_TARGETS = (
    "shader-preload-test",
    "shim-boundary-test",
)

_SLICE_13_RE = re.compile(r"\$\{tests\[@\]\s*:\s*0\s*:\s*13\}")
_EXCLUDE_FROM_ALL_RE = re.compile(r"add_executable\s*\(\s*(shader-preload-test|shim-boundary-test)\b[^)]*EXCLUDE_FROM_ALL", re.DOTALL)
_DEAD_COPY_PARAM_RE = re.compile(r"\b(?:guest_part|gated)\s*=\s*false\b")
_DEFERRED_UPLOADS_CHECK_RE = re.compile(r"!\s*BbToggle::Disabled\s*\(\s*BbToggle::DeferredUploads\s*\)")
_HARDCODED_WAVE32_RE = re.compile(r"\bnum_threads\s*<=\s*32\b|>>\s*5\b|&\s*31\b")
_ALLOWED_SHIM_BLOCK_RE = re.compile(r"AllowedShimHeaders\b[^{]*\{([^}]*)\}", re.DOTALL)
_HEADER_LITERAL_RE = re.compile(r'"([A-Za-z0-9_./-]+\.h)"')


def _finding(code: str, issue: int, path: str, message: str, severity: str = "error") -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def _result(issue: int, findings: list[dict[str, Any]], details: dict[str, Any]) -> dict[str, Any]:
    return {
        "issue": issue,
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details,
    }


def _read_text(root: Path, rel: str) -> str | None:
    target = root / rel
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _extract_fn_body(text: str, fn_name: str) -> str:
    match = re.search(rf"\b{re.escape(fn_name)}\s*\([^)]*\)[^{{]*\{{", text)
    if not match:
        return ""
    start = match.end()
    depth = 1
    pos = start
    while pos < len(text) and depth > 0:
        ch = text[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        pos += 1
    return text[start : pos - 1] if depth == 0 else text[start:]


def audit_buffer_cache_sidequeue(repo_root: Path) -> dict[str, Any]:
    """Audit #967: SideQueue submit/wait helper, eErrorDeviceLost propagation, DeferGuestCopy, and UploadCopies."""
    findings: list[dict[str, Any]] = []
    rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    txt = _read_text(repo_root, rel)
    if txt is None:
        findings.append(_finding("SIDEQUEUE_MISSING_FILE", 967, rel, f"Expected file missing: {rel}."))
        return _result(967, findings, {"present": False})

    side_fns = ("DownloadOnSideQueue", "ReadBackOnFaultThread", "ExecuteLanding")
    inline_submit_count = 0
    for fn_name in side_fns:
        body = _extract_fn_body(txt, fn_name)
        if body and "waitForFences" in body and "submit(" in body:
            inline_submit_count += 1

    if inline_submit_count >= 2:
        findings.append(
            _finding(
                "SIDEQUEUE_DUPLICATED_SUBMIT_WAIT",
                967,
                rel,
                f"SideQueue fence submit/wait block duplicated inline across {inline_submit_count} functions.",
            )
        )

    download_body = _extract_fn_body(txt, "DownloadOnSideQueue")
    if download_body:
        has_dev_lost = "eErrorDeviceLost" in download_body and "DeviceLost(" in download_body
        delegates_helper = "SubmitAndWaitSideQueue(" in download_body
        if not has_dev_lost and not delegates_helper:
            findings.append(
                _finding(
                    "SIDEQUEUE_MISSING_DEVICELOST",
                    967,
                    rel,
                    "DownloadOnSideQueue omits vk::Result::eErrorDeviceLost -> Vulkan::DeviceLost(side.device) handling.",
                )
            )

    defer_body = _extract_fn_body(txt, "DeferGuestCopy")
    if defer_body:
        if "DeferGuestCopyBatch(" not in defer_body:
            findings.append(
                _finding(
                    "SIDEQUEUE_DEFER_NOT_DELEGATED",
                    967,
                    rel,
                    "DeferGuestCopy does not delegate to DeferGuestCopyBatch.",
                )
            )
        if _DEAD_COPY_PARAM_RE.search(txt):
            findings.append(
                _finding(
                    "SIDEQUEUE_DEAD_BOOL_PARAM",
                    967,
                    rel,
                    "Dead guest_part=false or gated=false parameter found in buffer_cache.cpp.",
                )
            )

    upload_body = _extract_fn_body(txt, "UploadCopies")
    if upload_body:
        hits = len(_DEFERRED_UPLOADS_CHECK_RE.findall(upload_body))
        if hits >= 2:
            findings.append(
                _finding(
                    "SIDEQUEUE_REDUNDANT_TOGGLE_CHECK",
                    967,
                    rel,
                    f"UploadCopies contains {hits} redundant DeferredUploads toggle checks.",
                )
            )

    return _result(967, findings, {"inline_submit_count": inline_submit_count})


def audit_wave64_ballot_pass(repo_root: Path) -> dict[str, Any]:
    """Audit #895: dynamic profile.subgroup_size lowering for 16-lane subgroups in LowerWave64BallotPass."""
    findings: list[dict[str, Any]] = []
    chosen_rel = ""
    txt: str | None = None
    for candidate in (WAVE64_CANONICAL_PATH, *WAVE64_FALLBACK_PATHS):
        data = _read_text(repo_root, candidate)
        if data is not None:
            chosen_rel = candidate
            txt = data
            break

    if txt is None:
        findings.append(
            _finding(
                "WAVE64_MISSING_FILE",
                895,
                WAVE64_CANONICAL_PATH,
                f"LowerWave64BallotPass source not found at {WAVE64_CANONICAL_PATH} (or fallback paths).",
            )
        )
        return _result(895, findings, {"resolved_path": None})

    has_dynamic_size = "profile.subgroup_size" in txt or "countr_zero(profile.subgroup_size)" in txt
    hardcoded = _HARDCODED_WAVE32_RE.findall(txt)
    if hardcoded and not has_dynamic_size:
        findings.append(
            _finding(
                "WAVE64_HARDCODED_32_LANES",
                895,
                chosen_rel,
                f"Hardcoded 32-lane ballot assumptions found without profile.subgroup_size: {', '.join(sorted(set(hardcoded)))}.",
            )
        )
    if not has_dynamic_size:
        findings.append(
            _finding(
                "WAVE64_MISSING_DYNAMIC_SUBGROUP_SIZE",
                895,
                chosen_rel,
                "LowerWave64BallotPass does not reference profile.subgroup_size for 16-lane subgroup support.",
            )
        )

    return _result(895, findings, {"resolved_path": chosen_rel, "has_dynamic_size": has_dynamic_size})


def audit_pgo_and_gpu_tests(repo_root: Path) -> dict[str, Any]:
    """Audit #909: BB_PGO_MAX_UNMATCHED budget, pgo/merged.profdata freshness, and full GPU C++ test execution."""
    findings: list[dict[str, Any]] = []
    build_sh_rel = "build.sh"
    cmake_rel = "gpu/CMakeLists.txt"
    ci_doc_rel = "docs/ci-workflows-unblock-patch.md"

    build_sh = _read_text(repo_root, build_sh_rel)
    cmake = _read_text(repo_root, cmake_rel)
    ci_doc = _read_text(repo_root, ci_doc_rel)
    wf_build = _read_text(repo_root, ".github/workflows/build.yml") or ""
    wf_check = _read_text(repo_root, ".github/workflows/check.yml") or ""

    for rel, txt in ((build_sh_rel, build_sh), (cmake_rel, cmake), (ci_doc_rel, ci_doc)):
        if txt is None:
            findings.append(_finding("PGO_MISSING_FILE", 909, rel, f"Expected file missing: {rel}."))

    if build_sh is not None:
        if _SLICE_13_RE.search(build_sh):
            findings.append(
                _finding(
                    "PGO_BUILD_SH_SLICED_TESTS",
                    909,
                    build_sh_rel,
                    "build.sh slices ${tests[@]:0:13}, skipping compiled Linux GPU tests.",
                )
            )
        if "BB_PGO_MAX_UNMATCHED" not in build_sh and "BB_PGO_MAX_UNMATCHED" not in (wf_build + wf_check + (ci_doc or "")):
            findings.append(
                _finding(
                    "PGO_MISSING_MAX_UNMATCHED_BUDGET",
                    909,
                    build_sh_rel,
                    "BB_PGO_MAX_UNMATCHED CI budget not enforced in build.sh or workflow config.",
                )
            )

    if cmake is not None:
        for match in _EXCLUDE_FROM_ALL_RE.finditer(cmake):
            target = match.group(1)
            findings.append(
                _finding(
                    "PGO_TEST_EXCLUDE_FROM_ALL",
                    909,
                    cmake_rel,
                    f"GPU test target {target} is marked EXCLUDE_FROM_ALL.",
                )
            )

    combined_ci = "\n".join((build_sh or "", ci_doc or "", wf_build, wf_check))
    if combined_ci.strip():
        if "pgo/merged.profdata" not in combined_ci:
            findings.append(
                _finding(
                    "PGO_MISSING_PROFDATA_FRESHNESS",
                    909,
                    ci_doc_rel,
                    "No pgo/merged.profdata freshness marker referenced in build/CI config.",
                )
            )
        missing_android = [name for name in ANDROID_CPP_TESTS if name not in combined_ci]
        if missing_android:
            findings.append(
                _finding(
                    "PGO_MISSING_ANDROID_CPP_TESTS",
                    909,
                    build_sh_rel,
                    f"Missing Android C++ test execution references: {', '.join(missing_android)}.",
                )
            )

    return _result(909, findings, {"required_targets": list(_REQUIRED_SHADPS4_TEST_TARGETS)})


def audit_shadowed_log_h(repo_root: Path) -> dict[str, Any]:
    """Audit #842: shadowed gpu/shadps4/common/logging/log.h vs gpu/shim/common/logging/log.h."""
    findings: list[dict[str, Any]] = []
    shad_rel = "gpu/shadps4/common/logging/log.h"
    shim_rel = "gpu/shim/common/logging/log.h"
    cmake_rel = "gpu/CMakeLists.txt"
    triage_rel = "docs/shadps4-triage.md"
    vendor_rel = "gpu/VENDOR.txt"

    shad_txt = _read_text(repo_root, shad_rel)
    shim_txt = _read_text(repo_root, shim_rel)
    cmake_txt = _read_text(repo_root, cmake_rel)
    triage_txt = _read_text(repo_root, triage_rel)
    vendor_txt = _read_text(repo_root, vendor_rel)

    for rel, txt in (
        (shad_rel, shad_txt),
        (shim_rel, shim_txt),
        (cmake_rel, cmake_txt),
        (triage_rel, triage_txt),
        (vendor_rel, vendor_txt),
    ):
        if txt is None:
            findings.append(_finding("LOG_MISSING_FILE", 842, rel, f"Expected file missing: {rel}."))

    if shad_txt is not None and cmake_txt is not None:
        if "<spdlog/" in shad_txt and "find_package(spdlog" not in cmake_txt:
            findings.append(
                _finding(
                    "LOG_UNGUARDED_SPDLOG_REWRITE",
                    842,
                    shad_rel,
                    "Shadowed log.h includes <spdlog/...> without find_package(spdlog) in gpu/CMakeLists.txt.",
                )
            )

    if shim_txt is not None and "bbport:" not in shim_txt:
        findings.append(
            _finding(
                "LOG_SHIM_MISSING_BBPORT_MARKER",
                842,
                shim_rel,
                "gpu/shim/common/logging/log.h is missing a bbport: provenance marker.",
            )
        )

    if triage_txt is not None and "common/logging/log.h" not in triage_txt:
        findings.append(
            _finding(
                "LOG_MISSING_TRIAGE_ENTRY",
                842,
                triage_rel,
                "docs/shadps4-triage.md does not document shadowed common/logging/log.h.",
            )
        )

    if vendor_txt is not None and "common/logging/log.h" not in vendor_txt:
        findings.append(
            _finding(
                "LOG_MISSING_VENDOR_ENTRY",
                842,
                vendor_rel,
                "gpu/VENDOR.txt does not document shadowed common/logging/log.h.",
            )
        )

    return _result(842, findings, {"shadow_checked": shad_txt is not None and shim_txt is not None})


def audit_sirit_opnclamp(repo_root: Path) -> dict[str, Any]:
    """Audit #845: sirit OpNClamp / GLSLstd450NClamp bbport: markers and provenance entries."""
    findings: list[dict[str, Any]] = []
    hdr_rel = "gpu/third_party/sirit/include/sirit/sirit.h"
    src_rel = "gpu/third_party/sirit/src/instructions/extension.cpp"
    vendor_rel = "gpu/VENDOR.txt"
    triage_rel = "docs/shadps4-triage.md"

    hdr_txt = _read_text(repo_root, hdr_rel)
    src_txt = _read_text(repo_root, src_rel)
    vendor_txt = _read_text(repo_root, vendor_rel)
    triage_txt = _read_text(repo_root, triage_rel)

    for rel, txt in (
        (hdr_rel, hdr_txt),
        (src_rel, src_txt),
        (vendor_rel, vendor_txt),
        (triage_rel, triage_txt),
    ):
        if txt is None:
            findings.append(_finding("SIRIT_MISSING_FILE", 845, rel, f"Expected file missing: {rel}."))

    if hdr_txt is not None and "OpNClamp" in hdr_txt and "bbport:" not in hdr_txt:
        findings.append(
            _finding(
                "SIRIT_HDR_MISSING_BBPORT_MARKER",
                845,
                hdr_rel,
                "sirit.h declares OpNClamp without a bbport: marker.",
            )
        )

    if src_txt is not None and "GLSLstd450NClamp" in src_txt and "bbport:" not in src_txt:
        findings.append(
            _finding(
                "SIRIT_SRC_MISSING_BBPORT_MARKER",
                845,
                src_rel,
                "extension.cpp defines GLSLstd450NClamp without a bbport: marker.",
            )
        )

    if vendor_txt is not None and "OpNClamp" not in vendor_txt and "5bdb6e6c" not in vendor_txt:
        findings.append(
            _finding(
                "SIRIT_MISSING_VENDOR_ENTRY",
                845,
                vendor_rel,
                "gpu/VENDOR.txt lacks OpNClamp / 5bdb6e6c provenance entry for sirit.",
            )
        )

    if triage_txt is not None and "OpNClamp" not in triage_txt and "5bdb6e6c" not in triage_txt:
        findings.append(
            _finding(
                "SIRIT_MISSING_TRIAGE_ENTRY",
                845,
                triage_rel,
                "docs/shadps4-triage.md lacks OpNClamp / 5bdb6e6c provenance entry for sirit.",
            )
        )

    return _result(845, findings, {"files_checked": 4})


def audit_modified_shadps4_markers(repo_root: Path) -> dict[str, Any]:
    """Audit #843: bbport: markers and triage/VENDOR entries for 5 modified gpu/shadps4/ areas (6 files)."""
    findings: list[dict[str, Any]] = []
    triage_rel = "docs/shadps4-triage.md"
    vendor_rel = "gpu/VENDOR.txt"
    triage_txt = _read_text(repo_root, triage_rel)
    vendor_txt = _read_text(repo_root, vendor_rel)

    if triage_txt is None:
        findings.append(_finding("MARKERS_MISSING_TRIAGE_DOC", 843, triage_rel, f"Expected doc missing: {triage_rel}."))
    if vendor_txt is None:
        findings.append(_finding("MARKERS_MISSING_VENDOR_DOC", 843, vendor_rel, f"Expected manifest missing: {vendor_rel}."))

    for rel in MODIFIED_SHADPS4_FILES:
        txt = _read_text(repo_root, rel)
        if txt is None:
            findings.append(_finding("MARKERS_MISSING_SOURCE", 843, rel, f"Expected file missing: {rel}."))
            continue
        if "bbport:" not in txt:
            findings.append(
                _finding(
                    "MARKERS_MISSING_BBPORT",
                    843,
                    rel,
                    f"Locally modified file {rel} is missing a bbport: marker.",
                )
            )
        if triage_txt is not None and rel not in triage_txt:
            findings.append(
                _finding(
                    "MARKERS_MISSING_IN_TRIAGE",
                    843,
                    triage_rel,
                    f"{rel} is not cataloged in docs/shadps4-triage.md.",
                )
            )
        if vendor_txt is not None and rel not in vendor_txt:
            findings.append(
                _finding(
                    "MARKERS_MISSING_IN_VENDOR",
                    843,
                    vendor_rel,
                    f"{rel} is not cataloged in gpu/VENDOR.txt.",
                )
            )

    return _result(843, findings, {"tracked_files": list(MODIFIED_SHADPS4_FILES)})


def audit_core_delta_boundary_headers(repo_root: Path) -> dict[str, Any]:
    """Audit #837: parity between AllowedShimHeaders in bbport_core_boundary.h and docs/shadps4-core-delta.md."""
    findings: list[dict[str, Any]] = []
    hdr_rel = "gpu/shim/bbport_core_boundary.h"
    doc_rel = "docs/shadps4-core-delta.md"

    hdr_txt = _read_text(repo_root, hdr_rel)
    doc_txt = _read_text(repo_root, doc_rel)

    if hdr_txt is None:
        findings.append(_finding("BOUNDARY_MISSING_HEADER", 837, hdr_rel, f"Expected file missing: {hdr_rel}."))
    if doc_txt is None:
        findings.append(_finding("BOUNDARY_MISSING_DELTA_DOC", 837, doc_rel, f"Expected file missing: {doc_rel}."))

    extracted: list[str] = []
    if hdr_txt is not None:
        block_match = _ALLOWED_SHIM_BLOCK_RE.search(hdr_txt)
        if not block_match:
            findings.append(
                _finding(
                    "BOUNDARY_MISSING_ALLOWED_LIST",
                    837,
                    hdr_rel,
                    "AllowedShimHeaders list not found in gpu/shim/bbport_core_boundary.h.",
                )
            )
        else:
            extracted = sorted(set(_HEADER_LITERAL_RE.findall(block_match.group(1))))

    if doc_txt is not None:
        check_headers = sorted(set(extracted) | set(CORE_BOUNDARY_REQUIRED_HEADERS))
        for header in check_headers:
            basename = Path(header).name
            if header not in doc_txt and basename not in doc_txt:
                findings.append(
                    _finding(
                        "BOUNDARY_HEADER_MISSING_FROM_DOC",
                        837,
                        doc_rel,
                        f"Header {header} is missing from docs/shadps4-core-delta.md.",
                    )
                )

    return _result(837, findings, {"allowed_shim_headers": extracted})


def run_audit(repo_root: Path) -> dict[str, Any]:
    """Execute all Wave 56 Wave 3 checks and return a schema_version=1 report."""
    checks = {
        "967_buffer_cache_sidequeue": audit_buffer_cache_sidequeue(repo_root),
        "895_wave64_ballot_pass": audit_wave64_ballot_pass(repo_root),
        "909_pgo_and_gpu_tests": audit_pgo_and_gpu_tests(repo_root),
        "842_shadowed_log_h": audit_shadowed_log_h(repo_root),
        "845_sirit_opnclamp": audit_sirit_opnclamp(repo_root),
        "843_modified_shadps4_markers": audit_modified_shadps4_markers(repo_root),
        "837_core_delta_boundary_headers": audit_core_delta_boundary_headers(repo_root),
    }
    total_findings = sum(item["finding_count"] for item in checks.values())
    passed = all(item["ok"] for item in checks.values())
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "passed": passed,
        "total_findings": total_findings,
        "checks": checks,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Wave 56 Wave 3 GPU SideQueue/Wave64/PGO/vendor static auditor.")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Path to repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any check fails (default non-strict report mode always exits 0).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = run_audit(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(f"wave={report['wave']} status={status} total_findings={report['total_findings']}")
        for key, item in report["checks"].items():
            print(f"  - {key}: ok={item['ok']} findings={item['finding_count']}")
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
