# Teaching guide — What it does: Static audit checker for Wave 57 Windows CLANG64/gnullvm packaging, OOM/rayon isolation, Stage 3.17e C deletion, Win32 cbindgen guards, and src/probe.c retirement parity.
# How it fits: Runs in non-strict JSON report mode by default for ci_unittest.py compatibility and exits non-zero under --strict when any Wave 57 Wave 3 finding is present.
# What to read next: tests/test_wave57_windows_clang64_stage317e_and_cbindgen.py and docs/wave57-apple-arm64-ios-static-and-win32-clang64-plan.md.
#
# License: GPL-2.0-only

"""Wave 57 Wave 3 static checker for issues #639, #641, #626, #628, #619, #877, #911."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 57
CHECKER_NAME = "check_wave57_windows_clang64_stage317e_and_cbindgen"
ISSUES = [639, 641, 626, 628, 619, 877, 911]
CHECKER_ISSUES = ISSUES

LEGACY_SRC_C_FILES = (
    "src/runtime_memory.c",
    "src/runtime_fiber.c",
    "src/runtime_thread.c",
    "src/cpu_patch.c",
    "src/red_zone.c",
    "src/runtime_benchmark.c",
    "src/compat_win.c",
)

PROBE_C_SEVEN_PATCHES = (
    "patch_collection_skip",
    "patch_eop_tick_wait",
    "patch_job_sleep",
    "patch_null_binding_handler",
    "patch_job_lock_wait",
    "patch_u1_sticky",
    "patch_job_descriptor_guard",
)


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _make_finding(
    code: str,
    issue: int,
    message: str,
    path: str = "",
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "code": code,
        "issue": issue,
        "message": message,
    }
    if path:
        item["path"] = path
    if details:
        item["details"] = details
    return item


def _check_639_windows_zip_clang64_runtime(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    pkg_sh = _read_text(root / "packaging/windows/package.sh")
    if pkg_sh:
        uses_cargo_stub = bool(
            re.search(r"target/(?:[^/\s]+/)?release/uncharted-run\.exe", pkg_sh)
        )
        copies_out_runtime = "out/uncharted-run.exe" in pkg_sh and "bin/uncharted-run.exe" in pkg_sh
        scans_bin_runtime = bool(
            re.search(r"ldd[^\n]*bin/uncharted-run\.exe|bin/uncharted-run\.exe[^\n]*ldd", pkg_sh)
        )
        if uses_cargo_stub or not copies_out_runtime or not scans_bin_runtime:
            findings.append(
                _make_finding(
                    "WIN_ZIP_CARGO_FACE_INSTEAD_OF_CLANG64",
                    639,
                    "packaging/windows/package.sh must ship out/uncharted-run.exe to bin/uncharted-run.exe and scan it with ldd.",
                    path="packaging/windows/package.sh",
                    details={
                        "uses_cargo_stub": uses_cargo_stub,
                        "copies_out_runtime": copies_out_runtime,
                        "scans_bin_runtime": scans_bin_runtime,
                    },
                )
            )

    commands_rs = _read_text(root / "crates/cli/src/commands.rs")
    if commands_rs and "resolve_runtime" in commands_rs:
        probe_pos = commands_rs.find("bin/bb-probe.exe")
        run_pos = commands_rs.find("bin/uncharted-run.exe")
        if probe_pos != -1 and (run_pos == -1 or probe_pos < run_pos):
            findings.append(
                _make_finding(
                    "CLI_RESOLVE_RUNTIME_PREFERS_BB_PROBE",
                    639,
                    "resolve_runtime in crates/cli/src/commands.rs prefers bin/bb-probe.exe ahead of bin/uncharted-run.exe.",
                    path="crates/cli/src/commands.rs",
                )
            )

    return findings


def _check_641_windows_rust_faces_gnullvm_target(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    pkg_sh = _read_text(root / "packaging/windows/package.sh")
    faces_sh = _read_text(root / "packaging/rust_faces.sh")
    spec_md = _read_text(root / "SPEC.md")
    msvc_ruling = bool(re.search(r"owner\s+MSVC\s+ruling|MSVC_TARGET_APPROVED", spec_md, re.IGNORECASE))

    combined = pkg_sh + "\n" + faces_sh
    if combined.strip() and not msvc_ruling:
        has_msvc_flags = "CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS" in combined
        has_host_msvc_fallback = bool(
            re.search(r"rustc\s+-vV[^\n]*msvc|windows-msvc", combined)
        )
        has_gnullvm = "x86_64-pc-windows-gnullvm" in combined
        licences_aligned = "rust_licences.py" not in combined or "--target" in combined
        if has_msvc_flags or has_host_msvc_fallback or not has_gnullvm or not licences_aligned:
            findings.append(
                _make_finding(
                    "WIN_FACES_MSVC_TARGET_DRIFT",
                    641,
                    "Windows packaging/rust_faces must target x86_64-pc-windows-gnullvm consistently without MSVC fallback drift.",
                    details={
                        "has_msvc_flags": has_msvc_flags,
                        "has_host_msvc_fallback": has_host_msvc_fallback,
                        "has_gnullvm": has_gnullvm,
                        "licences_aligned": licences_aligned,
                    },
                )
            )

    return findings


def _check_626_gnullvm_test_oom_jobs_cap(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    check_yml = _read_text(root / ".github/workflows/check.yml")
    readme_md = _read_text(root / "packaging/windows/README.md")
    cargo_toml = _read_text(root / "Cargo.toml")

    job_values = [int(m.group(1)) for m in re.finditer(r"CARGO_BUILD_JOBS\s*[:=]\s*['\"]?(\d+)", check_yml + "\n" + readme_md)]
    has_too_many_jobs = any(val > 4 for val in job_values)
    has_gnullvm_test_cmd = "cargo test --workspace --target x86_64-pc-windows-gnullvm" in check_yml
    has_capped_jobs = any(val <= 4 for val in job_values)
    has_dev_pkg_debug_cap = bool(re.search(r'\[profile\.dev\.package\."\*"]\s*[\s\S]{0,120}?debug\s*=', cargo_toml))

    if has_too_many_jobs or (has_gnullvm_test_cmd and not has_capped_jobs and not has_dev_pkg_debug_cap):
        findings.append(
            _make_finding(
                "GNULLVM_TEST_OOM_UNBOUNDED_JOBS",
                626,
                "x86_64-pc-windows-gnullvm workspace tests must cap CARGO_BUILD_JOBS <= 4 or cap [profile.dev.package.\"*\"] debuginfo.",
                details={
                    "job_values": job_values,
                    "has_gnullvm_test_cmd": has_gnullvm_test_cmd,
                    "has_dev_pkg_debug_cap": has_dev_pkg_debug_cap,
                },
            )
        )

    return findings


def _check_628_windows_package_rayon_target_isolation(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    pkg_sh = _read_text(root / "packaging/windows/package.sh")
    if pkg_sh:
        has_isolation = any(
            token in pkg_sh for token in ("CARGO_TARGET_DIR", "flock", "target-pkg", "mktemp -d")
        )
        if not has_isolation:
            findings.append(
                _make_finding(
                    "WIN_PACKAGE_SHARED_TARGET_DIR_RACE",
                    628,
                    "packaging/windows/package.sh lacks isolated CARGO_TARGET_DIR or locking guard against rayon dylib std stub races.",
                    path="packaging/windows/package.sh",
                )
            )

    return findings


def _check_619_stage317e_delete_dead_src_c(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    existing = [rel for rel in LEGACY_SRC_C_FILES if (root / rel).is_file()]
    cmake_txt = _read_text(root / "gpu/CMakeLists.txt")
    build_sh = _read_text(root / "build.sh")
    combined_build = cmake_txt + "\n" + build_sh
    linked = [rel for rel in LEGACY_SRC_C_FILES if Path(rel).name in combined_build]

    if existing or linked:
        findings.append(
            _make_finding(
                "STAGE317E_LEGACY_SRC_C_PRESENT_OR_LINKED",
                619,
                "Legacy Stage 3.17e src/*.c file(s) still exist or are referenced in gpu/CMakeLists.txt / build.sh.",
                details={"existing": existing, "linked": linked},
            )
        )

    runtime_src = root / "crates/runtime/src"
    if runtime_src.is_dir():
        rust_blob = "\n".join(
            _read_text(p) for p in sorted(runtime_src.rglob("*.rs"))
        )
        has_bench = "benchmark" in rust_blob or "bb_bench" in rust_blob
        has_setjmp = "bb_setjmp" in rust_blob and "bb_longjmp" in rust_blob
        if not has_bench or not has_setjmp:
            findings.append(
                _make_finding(
                    "STAGE317E_RUST_SETJMP_OR_BENCH_MISSING",
                    619,
                    "crates/runtime/src must own Rust benchmark glue and bb_setjmp/bb_longjmp before C retirement.",
                    path="crates/runtime/src",
                    details={"has_bench": has_bench, "has_setjmp": has_setjmp},
                )
            )

    return findings


def _check_877_win32_cbindgen_and_c_main(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    c_main_path = root / "crates/runtime/c/uncharted_run_main.c"
    cmake_txt = _read_text(root / "gpu/CMakeLists.txt")
    spec_md = _read_text(root / "SPEC.md")
    m20_ruling = bool(re.search(r"M20\s+(?:ADR|boundary)\s+ruling|uncharted_run_main\.c.*approved", spec_md, re.IGNORECASE))
    if (c_main_path.is_file() or "uncharted_run_main.c" in cmake_txt) and not m20_ruling:
        findings.append(
            _make_finding(
                "WIN_UNCHARTED_RUN_C_MAIN_SHIPPED",
                877,
                "crates/runtime/c/uncharted_run_main.c is present or compiled in gpu/CMakeLists.txt without an explicit M20 boundary ruling.",
                path="crates/runtime/c/uncharted_run_main.c",
            )
        )

    cbindgen_toml = _read_text(root / "crates/runtime/cbindgen.toml")
    header_h = _read_text(root / "crates/runtime/include/uncharted_runtime.h")
    header_rs = _read_text(root / "crates/runtime/tests/header.rs")

    missing_win32: List[str] = []
    if cbindgen_toml and not re.search(r'"target_os\s*=\s*windows"\s*=\s*"_WIN32"', cbindgen_toml):
        missing_win32.append("cbindgen.toml _WIN32 define")
    if header_h and "runtime_thread_tcb_offset" in header_h:
        has_win32_guard = "defined(__linux__) || defined(_WIN32)" in header_h
        if not has_win32_guard:
            missing_win32.append("uncharted_runtime.h defined(__linux__) || defined(_WIN32) guard")
    if header_rs and "_WIN32" not in header_rs:
        missing_win32.append("crates/runtime/tests/header.rs _WIN32 verification")

    if missing_win32:
        findings.append(
            _make_finding(
                "CBINDGEN_MISSING_WIN32_DEFINE_OR_GUARDS",
                877,
                "Win32 cbindgen define, header guards, or header test coverage is incomplete.",
                details={"missing": missing_win32},
            )
        )

    return findings


def _check_911_probe_c_retirement_and_7_patches(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    probe_artifacts = ("src/probe.c", "tools/gpu_capabilities.c", "src/" + "import_names.inc")
    existing_artifacts = [rel for rel in probe_artifacts if (root / rel).is_file()]
    script_paths = (
        "build.sh",
        "gpu/CMakeLists.txt",
        "packaging/linux/package.sh",
        "packaging/windows/package.sh",
    )
    script_refs: List[str] = []
    for sp in script_paths:
        text = _read_text(root / sp)
        if any(Path(a).name in text for a in probe_artifacts):
            script_refs.append(sp)

    linux_pkg = _read_text(root / "packaging/linux/package.sh")
    rust_faces = _read_text(root / "packaging/rust_faces.sh")
    missing_gpu_flag = bool(
        (linux_pkg or rust_faces) and "UNCHARTED_GPU_BUILD" not in (linux_pkg + "\n" + rust_faces)
    )

    if existing_artifacts or script_refs or missing_gpu_flag:
        findings.append(
            _make_finding(
                "PROBE_C_DUAL_LOADER_OR_LINUX_NO_GPU",
                911,
                "src/probe.c artifacts remain unretired/referenced or UNCHARTED_GPU_BUILD is missing from Linux/face packaging.",
                details={
                    "existing_artifacts": existing_artifacts,
                    "script_refs": script_refs,
                    "missing_gpu_flag": missing_gpu_flag,
                },
            )
        )

    build_rs = _read_text(root / "crates/runtime/build.rs")
    loader_dir = root / "crates/runtime/src/loader"
    loader_blob = ""
    if loader_dir.is_dir():
        loader_blob = "\n".join(_read_text(p) for p in sorted(loader_dir.rglob("*.rs")))

    if build_rs or loader_blob:
        missing_parity: List[str] = []
        if "-no-pie" not in build_rs:
            missing_parity.append("Linux -no-pie")
        if "mallopt" not in loader_blob or "M_ARENA_MAX" not in loader_blob or "M_MMAP_THRESHOLD" not in loader_blob:
            missing_parity.append("Linux mallopt (M_ARENA_MAX/M_MMAP_THRESHOLD)")
        for win_sym in ("vectored_fault", "GetModuleHandleEx", "BB_STRICT_HANDLES", "MiniDumpWriteDump"):
            if win_sym not in loader_blob:
                missing_parity.append(win_sym)
        if "crash.dmp" not in loader_blob:
            missing_parity.append("crash.dmp")
        for patch_name in PROBE_C_SEVEN_PATCHES:
            if patch_name not in loader_blob:
                missing_parity.append(patch_name)

        if missing_parity:
            findings.append(
                _make_finding(
                    "PROBE_C_MISSING_HOST_PARITY_OR_7_PATCHES",
                    911,
                    "Rust loader parity or one or more of the 7 src/probe.c gameplay-critical patches are missing.",
                    path="crates/runtime/src/loader",
                    details={"missing": missing_parity},
                )
            )

    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = repo_root.resolve()
    checks = {
        "639_windows_zip_clang64_runtime": _check_639_windows_zip_clang64_runtime(root),
        "641_windows_rust_faces_gnullvm_target": _check_641_windows_rust_faces_gnullvm_target(root),
        "626_gnullvm_test_oom_jobs_cap": _check_626_gnullvm_test_oom_jobs_cap(root),
        "628_windows_package_rayon_target_isolation": _check_628_windows_package_rayon_target_isolation(root),
        "619_stage317e_delete_dead_src_c": _check_619_stage317e_delete_dead_src_c(root),
        "877_win32_cbindgen_and_c_main": _check_877_win32_cbindgen_and_c_main(root),
        "911_probe_c_retirement_and_7_patches": _check_911_probe_c_retirement_and_7_patches(root),
    }
    findings: List[Dict[str, Any]] = []
    for bucket in checks.values():
        findings.extend(bucket)

    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": list(ISSUES),
        "repo_root": str(root),
        "checks": {k: {"passed": len(v) == 0, "finding_count": len(v)} for k, v in checks.items()},
        "findings": findings,
        "finding_count": len(findings),
        "passed": len(findings) == 0,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 57 Wave 3 static checker for Windows CLANG64/gnullvm, Stage 3.17e C deletion, Win32 cbindgen, and src/probe.c parity."
    )
    parser.add_argument(
        "--repo-root",
        default=str(Path(__file__).resolve().parent.parent),
        help="Path to the repository root to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout (always emitted for structured inspection).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if any finding is reported.",
    )
    args = parser.parse_args(argv)
    report = run_audit(Path(args.repo_root))
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
