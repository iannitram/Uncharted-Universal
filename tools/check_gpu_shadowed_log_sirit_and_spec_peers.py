# Teaching guide — What it does: Read-only audit checker for shadowed shadps4 logging/spdlog (#842), sirit OpNClamp provenance (#845), common/video_core bbport markers and triage coverage (#841, #843), and PEERS.md/SPEC.md/trophies.rs drift (#847, #850).
# How it fits: Runs in report mode (exit 0) or strict CI mode (--strict, exit 1 on findings) using only the Python 3 standard library under Wave Train 21 (Wave 51), GPL-2.0-only.
# What to read next: docs/gpu-shadowed-log-sirit-and-spec-peers-plan.md and tests/test_wave51_gpu_shadowed_log_sirit_and_spec_peers.py.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 51
CHECKER_NAME = "check_gpu_shadowed_log_sirit_and_spec_peers"
CHECKER_ISSUES = [842, 845, 841, 843, 847, 850]

COMMON_HEADERS_841 = (
    "gpu/shadps4/common/serdes.h",
    "gpu/shadps4/common/slot_vector.h",
    "gpu/shadps4/common/lru_cache.h",
)

VIDEO_CORE_FILES_843 = (
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
    "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
    "gpu/shadps4/video_core/texture_cache/sampler.h",
)

SPEC_STALE_PHRASES_850 = (
    "host runtime (`src/`)",
    "make_uncharted_art.py",
    "bbnet stays as upstream has it",
    "trophies to the launcher (#12)",
)

HISTORICAL_QUALIFIERS = (
    "deleted",
    "removed",
    "retired",
    "historical",
    "former",
    "legacy",
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _make_finding(code: str, message: str, paths: list[str] | None = None) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "paths": paths or [],
    }


def _check_shadowed_log_and_spdlog_842(root: Path) -> dict[str, Any]:
    check_id = "shadowed_shadps4_log_and_spdlog_842"
    issues = [842]
    rel_paths = [
        "gpu/shadps4/common/logging/log.h",
        "gpu/shim/common/logging/log.h",
        "gpu/CMakeLists.txt",
    ]
    missing = [rel for rel in rel_paths if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_gpu_log_targets_842",
                f"Missing required target file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    shadps4_log = _read_text(root / "gpu/shadps4/common/logging/log.h")
    cmake_txt = _read_text(root / "gpu/CMakeLists.txt")

    has_local_drift = ("Common::Log::basename" in shadps4_log) or ("class_arg" in shadps4_log)
    if has_local_drift and "bbport:" not in shadps4_log:
        findings.append(
            _make_finding(
                "shadowed_log_h_unmarked_local_drift_842",
                "gpu/shadps4/common/logging/log.h contains local drift without a bbport: marker.",
                ["gpu/shadps4/common/logging/log.h"],
            )
        )

    includes_spdlog = "<spdlog/" in shadps4_log
    has_find_spdlog = "find_package(spdlog" in cmake_txt
    has_shim_override = "shim/common/logging/log.cpp" in cmake_txt
    if includes_spdlog and not has_find_spdlog and not has_shim_override:
        findings.append(
            _make_finding(
                "unconfigured_spdlog_without_shim_precedence_842",
                "log.h includes <spdlog/> while gpu/CMakeLists.txt lacks find_package(spdlog and shim override.",
                ["gpu/shadps4/common/logging/log.h", "gpu/CMakeLists.txt"],
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def _check_sirit_opnclamp_and_vendor_845(root: Path) -> dict[str, Any]:
    check_id = "sirit_opnclamp_and_vendor_provenance_845"
    issues = [845]
    sirit_h_rel = "gpu/third_party/sirit/include/sirit/sirit.h"
    ext_cpp_rel = "gpu/third_party/sirit/src/instructions/extension.cpp"
    vendor_rel = "gpu/VENDOR.txt"
    rel_paths = [sirit_h_rel, ext_cpp_rel, vendor_rel]
    missing = [rel for rel in rel_paths if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_sirit_targets_845",
                f"Missing required sirit/vendor file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    sirit_h = _read_text(root / sirit_h_rel)
    ext_cpp = _read_text(root / ext_cpp_rel)
    vendor_txt = _read_text(root / vendor_rel)

    has_opnclamp_patch = ("OpNClamp" in sirit_h) or ("GLSLstd450NClamp" in ext_cpp)
    if has_opnclamp_patch and (("bbport:" not in sirit_h) or ("bbport:" not in ext_cpp)):
        findings.append(
            _make_finding(
                "sirit_opnclamp_missing_bbport_marker_845",
                "sirit OpNClamp/GLSLstd450NClamp patch is missing bbport: marker in one or both sirit files.",
                [sirit_h_rel, ext_cpp_rel],
            )
        )

    missing_vendor_tokens = [tok for tok in ("OpNClamp", "#5257", "5bdb6e6c") if tok not in vendor_txt]
    if missing_vendor_tokens:
        findings.append(
            _make_finding(
                "vendor_txt_omits_sirit_opnclamp_patch_845",
                f"gpu/VENDOR.txt is missing sirit provenance token(s): {', '.join(missing_vendor_tokens)}.",
                [vendor_rel],
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def _check_common_and_video_core_bbport_841_843(root: Path) -> dict[str, Any]:
    check_id = "common_and_video_core_bbport_coverage_841_843"
    issues = [841, 843]
    triage_rel = "docs/shadps4-triage.md"
    all_targets = list(COMMON_HEADERS_841) + list(VIDEO_CORE_FILES_843) + [triage_rel]
    missing = [rel for rel in all_targets if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_gpu_bbport_targets_841_843",
                f"Missing required common/video_core/triage file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    triage_txt = _read_text(root / triage_rel)

    unmarked_common = [rel for rel in COMMON_HEADERS_841 if "bbport:" not in _read_text(root / rel)]
    if unmarked_common or ("serdes.h" not in triage_txt):
        affected = list(unmarked_common)
        if "serdes.h" not in triage_txt:
            affected.append(triage_rel)
        findings.append(
            _make_finding(
                "common_headers_missing_bbport_or_triage_841",
                "One or more common headers lack bbport: markers or docs/shadps4-triage.md omits serdes.h.",
                affected,
            )
        )

    unmarked_video = [rel for rel in VIDEO_CORE_FILES_843 if "bbport:" not in _read_text(root / rel)]
    if unmarked_video or ("taa_sharpen.comp" not in triage_txt):
        affected = list(unmarked_video)
        if "taa_sharpen.comp" not in triage_txt:
            affected.append(triage_rel)
        findings.append(
            _make_finding(
                "video_core_files_missing_bbport_or_triage_843",
                "One or more video_core files lack bbport: markers or docs/shadps4-triage.md omits taa_sharpen.comp.",
                affected,
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def _check_peers_spec_and_trophies_847_850(root: Path) -> dict[str, Any]:
    check_id = "peers_spec_and_trophies_docstring_drift_847_850"
    issues = [847, 850]
    peers_rel = "PEERS.md"
    spec_rel = "SPEC.md"
    trophies_rel = "crates/core/src/trophies.rs"
    rel_paths = [peers_rel, spec_rel, trophies_rel]
    missing = [rel for rel in rel_paths if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_peers_spec_targets_847_850",
                f"Missing required companion/trophies file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    peers_txt = _read_text(root / peers_rel)
    spec_txt = _read_text(root / spec_rel)
    trophies_txt = _read_text(root / trophies_rel)

    if (
        "(#427, partial)" in peers_txt
        or "Wozzardman/shadp2p" not in peers_txt
        or "IFreemz" not in peers_txt
    ):
        findings.append(
            _make_finding(
                "peers_partial_427_or_missing_forks_847",
                "PEERS.md retains (#427, partial) or omits Wozzardman/shadp2p or IFreemz.",
                [peers_rel],
            )
        )

    stale_spec_hits = [phrase for phrase in SPEC_STALE_PHRASES_850 if phrase in spec_txt]
    if stale_spec_hits:
        findings.append(
            _make_finding(
                "spec_stale_runtime_art_build_or_wonts_850",
                f"SPEC.md contains stale phrase(s): {', '.join(stale_spec_hits)}.",
                [spec_rel],
            )
        )

    if "runtime_trophy.c" in trophies_txt:
        lower_trophies = trophies_txt.lower()
        if not any(q in lower_trophies for q in HISTORICAL_QUALIFIERS):
            findings.append(
                _make_finding(
                    "trophies_rs_stale_runtime_trophy_c_850",
                    "crates/core/src/trophies.rs mentions runtime_trophy.c without a historical qualifier.",
                    [trophies_rel],
                )
            )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def run_checks(root: Path) -> dict[str, Any]:
    resolved_root = Path(root)
    checks = [
        _check_shadowed_log_and_spdlog_842(resolved_root),
        _check_sirit_opnclamp_and_vendor_845(resolved_root),
        _check_common_and_video_core_bbport_841_843(resolved_root),
        _check_peers_spec_and_trophies_847_850(resolved_root),
    ]
    finding_count = sum(len(c["findings"]) for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": list(CHECKER_ISSUES),
        "root": str(resolved_root),
        "finding_count": finding_count,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit shadowed shadps4 logging/spdlog, sirit OpNClamp, bbport markers, and PEERS/SPEC parity."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when finding_count > 0.")
    args = parser.parse_args(argv)

    report = run_checks(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(f"{CHECKER_NAME} (wave {WAVE}) — findings: {report['finding_count']}")
        for check in report["checks"]:
            print(f"  [{check['status'].upper()}] {check['id']} (issues: {check['issues']})")
            for finding in check["findings"]:
                print(f"    - {finding['code']}: {finding['message']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
