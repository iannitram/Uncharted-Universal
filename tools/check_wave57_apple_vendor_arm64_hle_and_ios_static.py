# Teaching guide — What it does: Static audit checker for Wave 57 Apple vendored dedup, ARM64 HLE/guest ABI, iOS static archives, prepare gates, and Apple CI workflow path filters.
# How it fits: Runs in non-strict JSON report mode by default for ci_unittest.py compatibility and exits non-zero under --strict when any Wave 57 Wave 2 finding is present.
# What to read next: tests/test_wave57_apple_vendor_arm64_hle_and_ios_static.py and docs/wave57-apple-arm64-ios-static-and-win32-clang64-plan.md.
#
# License: GPL-2.0-only

"""Wave 57 Wave 2 static checker for issues #929, #928, #880, #878, #874, #873, #695."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 57
CHECKER_NAME = "check_wave57_apple_vendor_arm64_hle_and_ios_static"
ISSUES = [929, 928, 880, 878, 874, 873, 695]
CHECKER_ISSUES = ISSUES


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


def _check_929_apple_recomp_stub_and_elf_dedup(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    stub_files = [
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
        "tests/recomp/host.c",
        "tests/apple_nojit/backend_bbcpu.c",
    ]
    strong_low_map: List[str] = []
    strong_image_base: List[str] = []
    low_map_re = re.compile(r"\bruntime_low_map\s*\(")
    image_base_re = re.compile(r"\buint64_t\s+bb_image_base\b")
    weak_re = re.compile(r"__attribute__\s*\(\s*\(\s*weak\s*\)\s*\)|\bBB_SHARED_STUB\b")

    for rel in stub_files:
        text = _read_text(root / rel)
        if not text:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
                continue
            if low_map_re.search(line) and "extern " not in line and not stripped.endswith(";"):
                if not weak_re.search(line):
                    strong_low_map.append(rel)
                    break
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
                continue
            if image_base_re.search(line) and "extern " not in line:
                if not weak_re.search(line):
                    strong_image_base.append(rel)
                    break

    if len(set(strong_low_map)) > 1 or len(set(strong_image_base)) > 1:
        findings.append(
            _make_finding(
                "RECOMP_DUP_LOW_MAP_OR_IMAGE_BASE",
                929,
                "Multiple strong definitions of runtime_low_map or uint64_t bb_image_base found across Apple recomp stub files.",
                details={
                    "strong_low_map": sorted(set(strong_low_map)),
                    "strong_image_base": sorted(set(strong_image_base)),
                },
            )
        )

    elf_files = [
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        "tests/recomp/host.c",
    ]
    elf_ehdr_re = re.compile(r"\btypedef\s+struct\b[\s\S]{0,400}?\bElf64_Ehdr\s*;")
    elf_phdr_re = re.compile(r"\btypedef\s+struct\b[\s\S]{0,400}?\bElf64_Phdr\s*;")
    ehdr_hits: List[str] = []
    phdr_hits: List[str] = []
    for rel in elf_files:
        text = _read_text(root / rel)
        if not text:
            continue
        if elf_ehdr_re.search(text):
            ehdr_hits.append(rel)
        if elf_phdr_re.search(text):
            phdr_hits.append(rel)

    if len(ehdr_hits) > 1 or len(phdr_hits) > 1:
        findings.append(
            _make_finding(
                "RECOMP_DUP_ELF64_TYPEDEF",
                929,
                "Duplicated inline Elf64_Ehdr/Elf64_Phdr typedefs found instead of a shared header or prepare::load_image.",
                details={"ehdr_files": ehdr_hits, "phdr_files": phdr_hits},
            )
        )

    return findings


def _check_928_bbcpu_x86_helpers_and_ios_nojit(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    cc_files = [
        "apple/vendor/bbcpu/src/cpu/interp.c",
        "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
        "apple/vendor/bbcpu/src/cpu/record.c",
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    ]
    cc_re = re.compile(r"\bstatic\s+int\s+cc_of\s*\(")
    cc_hits: List[str] = []
    for rel in cc_files:
        text = _read_text(root / rel)
        if text and cc_re.search(text):
            cc_hits.append(rel)
    if len(cc_hits) > 1:
        findings.append(
            _make_finding(
                "BBCPU_DUP_CC_OF_HELPER",
                928,
                "Duplicated local static int cc_of() helpers found; consolidate into shared cpu_internal.h.",
                details={"files": cc_hits},
            )
        )

    build_rs = _read_text(root / "crates/recomp/build.rs")
    if build_rs and "jit_arm64.c" in build_rs:
        has_ios_gate = bool(
            re.search(r'target_os\s*!=\s*"ios"|aarch64-apple-ios|if\s+!is_ios|cfg!\s*\(\s*not\s*\(\s*target_os\s*=\s*"ios"', build_rs)
        )
        if not has_ios_gate:
            findings.append(
                _make_finding(
                    "BBCPU_IOS_UNCONDITIONAL_JIT_TU",
                    928,
                    "crates/recomp/build.rs references jit_arm64.c without gating it off for target_os == ios.",
                    path="crates/recomp/build.rs",
                )
            )

    recomp_c = _read_text(root / "apple/vendor/bbcpu/src/cpu/recomp.c")
    leftover_hits: List[str] = []
    for marker in ("BB_RECOMP_ANNOTATIONS", "Sickroom", "hooked_"):
        if marker in recomp_c:
            leftover_hits.append(marker)
    if leftover_hits:
        findings.append(
            _make_finding(
                "BBCPU_BLOODBORNE_HOOK_LEFTOVERS",
                928,
                "Bloodborne-specific leftovers detected in apple/vendor/bbcpu/src/cpu/recomp.c.",
                path="apple/vendor/bbcpu/src/cpu/recomp.c",
                details={"markers": leftover_hits},
            )
        )

    return findings


def _check_880_non_x86_hle_and_guest_abi(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    abi_rs = _read_text(root / "crates/runtime/src/abi.rs")
    if abi_rs:
        stub_re = re.compile(
            r'#\[\s*cfg\s*\(\s*not\s*\(\s*target_arch\s*=\s*"x86_64"\s*\)\s*\)\s*\][\s\S]{0,240}?fn\s+runtime_resolve\b[\s\S]{0,160}?\bNone\b'
        )
        if stub_re.search(abi_rs):
            findings.append(
                _make_finding(
                    "HLE_RUNTIME_RESOLVE_X86_ONLY",
                    880,
                    "crates/runtime/src/abi.rs stubs runtime_resolve to None on non-x86_64 targets.",
                    path="crates/runtime/src/abi.rs",
                )
            )

    lib_rs = _read_text(root / "crates/runtime/src/lib.rs")
    if lib_rs:
        gate_re = re.compile(
            r'#\[\s*cfg\s*\(\s*target_arch\s*=\s*"x86_64"\s*\)\s*\][\s\S]{0,80}?\bmod\s+(?:content|sync)\s*;'
        )
        if gate_re.search(lib_rs):
            findings.append(
                _make_finding(
                    "HLE_LIB_X86_ONLY_MODULE_GATE",
                    880,
                    "crates/runtime/src/lib.rs gates mod content or mod sync strictly to x86_64.",
                    path="crates/runtime/src/lib.rs",
                )
            )

    pad_files = [
        "crates/runtime/src/pad.rs",
        "crates/runtime/src/pad/hooks.rs",
        "crates/runtime/src/pad/u2sniper.rs",
    ]
    bad_pad_files: List[str] = []
    for rel in pad_files:
        text = _read_text(root / rel)
        if not text:
            continue
        if 'extern "win64"' in text and not any(
            token in text for token in ("guest!", "bbcpu_set_trap_handler", "android_fex")
        ):
            bad_pad_files.append(rel)
    if bad_pad_files:
        findings.append(
            _make_finding(
                "HLE_HOOKS_X86_ONLY_ABI",
                880,
                'Pad hook file(s) use extern "win64" without cross-arch guest! macro or trap registration.',
                details={"files": bad_pad_files},
            )
        )

    header = _read_text(root / "crates/runtime/include/uncharted_runtime.h")
    if header:
        # Only flag if the resolver appears inside an __x86_64__ guard block without an outer cross-arch decl
        for block in re.finditer(r"#if\s+defined\s*\(\s*__x86_64__\s*\)(.*?)#endif", header, re.DOTALL):
            body = block.group(1)
            if "runtime_content_resolve" in body or "runtime_audio_resolve" in body:
                findings.append(
                    _make_finding(
                        "HLE_HEADER_RESOLVERS_X86_GATED",
                        880,
                        "runtime_content_resolve or runtime_audio_resolve is trapped inside #if defined(__x86_64__).",
                        path="crates/runtime/include/uncharted_runtime.h",
                    )
                )
                break

    return findings


def _check_878_apple_arm64_bridge_and_links(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    entry_rs = _read_text(root / "crates/runtime/src/loader/entry.rs")
    if entry_rs:
        has_exit3 = bool(re.search(r"\bexit\s*\(\s*3\s*\)|ExitCode::from\s*\(\s*3\s*\)", entry_rs))
        has_apple_loader = bool(
            re.search(r'target_os\s*=\s*"(?:macos|ios)"', entry_rs) and ("apple" in entry_rs or "bbcpu" in entry_rs)
        )
        if has_exit3 and not has_apple_loader:
            findings.append(
                _make_finding(
                    "APPLE_ENTRY_EXIT3_STUB",
                    878,
                    "crates/runtime/src/loader/entry.rs falls back to exit(3) without an Apple ARM64 loader entry.",
                    path="crates/runtime/src/loader/entry.rs",
                )
            )

    mem_rs = _read_text(root / "crates/runtime/src/memory.rs")
    mem_apple_rs = _read_text(root / "crates/runtime/src/memory/apple.rs")
    combined_mem = mem_rs + "\n" + mem_apple_rs
    if combined_mem.strip():
        missing_mem: List[str] = []
        for sym in ("runtime_low_map", "runtime_disabled_optimizations"):
            if sym not in combined_mem:
                missing_mem.append(sym)
        if not re.search(r'macos', combined_mem) or not re.search(r'ios', combined_mem):
            missing_mem.append("macos/ios cfg coverage")
        if missing_mem:
            findings.append(
                _make_finding(
                    "APPLE_MEMORY_ABI_MISSING",
                    878,
                    "Apple memory C-ABI exports are incomplete across memory.rs and memory/apple.rs.",
                    path="crates/runtime/src/memory.rs",
                    details={"missing": missing_mem},
                )
            )

    build_ios = _read_text(root / "apple/build_ios.sh")
    rust_faces = _read_text(root / "packaging/rust_faces.sh")
    combined_build = build_ios + "\n" + rust_faces
    if combined_build.strip():
        missing_links: List[str] = []
        for req in ("libuu_bbcpu.a", "libuu_zydis.a", "GameController", "SDL3"):
            if req not in combined_build:
                missing_links.append(req)
        if missing_links:
            findings.append(
                _make_finding(
                    "APPLE_BUILD_MISSING_BBCPU_OR_GAMECONTROLLER",
                    878,
                    "Apple build scripts are missing required bbcpu/zydis/GameController/SDL3 link flags.",
                    details={"missing": missing_links},
                )
            )

    jit_c = _read_text(root / "apple/vendor/bbcpu/src/cpu/jit_arm64.c")
    signing_md = _read_text(root / "docs/apple/signing.md")
    if jit_c or signing_md:
        has_map_jit_reconciled = (
            ("MAP_JIT" in jit_c or "BB_NO_JIT" in jit_c)
            and ("MAP_JIT" in signing_md or "BB_NO_JIT" in signing_md or "Hardened Runtime" in signing_md)
        )
        if not has_map_jit_reconciled:
            findings.append(
                _make_finding(
                    "APPLE_MACOS_HARDENED_RUNTIME_MAP_JIT_CONFLICT",
                    878,
                    "Hardened Runtime MAP_JIT / BB_NO_JIT behavior is not reconciled between jit_arm64.c and docs/apple/signing.md.",
                )
            )

    return findings


def _check_874_recomp_ios_static_archive(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    pipeline_rs = _read_text(root / "crates/recomp/src/pipeline.rs")
    if pipeline_rs:
        dylib_only = ("-dynamiclib" in pipeline_rs or ".dylib" in pipeline_rs) and not any(
            tok in pipeline_rs for tok in ("arm64-apple-ios15.0", "libtool", "-static", '".a"')
        )
        if dylib_only:
            findings.append(
                _make_finding(
                    "RECOMP_PIPELINE_DYLIB_ONLY",
                    874,
                    "crates/recomp/src/pipeline.rs only emits dynamic libraries (.dylib) without iOS static archive (.a) support.",
                    path="crates/recomp/src/pipeline.rs",
                )
            )

    recomp_c = _read_text(root / "apple/vendor/bbcpu/src/cpu/recomp.c")
    if recomp_c:
        if "dlopen" in recomp_c and "bb_recomp_init" not in recomp_c:
            findings.append(
                _make_finding(
                    "RECOMP_C_DLOPEN_ONLY",
                    874,
                    "apple/vendor/bbcpu/src/cpu/recomp.c supports dlopen only without static bb_recomp_init registration.",
                    path="apple/vendor/bbcpu/src/cpu/recomp.c",
                )
            )

    launch_rs = _read_text(root / "crates/core/src/launch.rs")
    bundle_sh = _read_text(root / "packaging/macos/bundle.sh")
    if (launch_rs or bundle_sh) and ("BB_RECOMP_LIB" not in launch_rs or "BB_RECOMP_LIB" not in bundle_sh):
        findings.append(
            _make_finding(
                "RECOMP_MACOS_BB_RECOMP_LIB_UNWIRED",
                874,
                "BB_RECOMP_LIB resolution is not wired in both crates/core/src/launch.rs and packaging/macos/bundle.sh.",
                details={
                    "launch_rs_has_var": "BB_RECOMP_LIB" in launch_rs,
                    "bundle_sh_has_var": "BB_RECOMP_LIB" in bundle_sh,
                },
            )
        )

    return findings


def _check_873_prepare_recipe_and_prepatch_gates(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    main_rs = _read_text(root / "crates/recomp/src/main.rs")
    if main_rs:
        missing_gates: List[str] = []
        if not any(tok in main_rs for tok in ("check_revision", "games::check_revision", "dump::check")):
            missing_gates.append("check_revision")
        if "uses_own_eboot" not in main_rs:
            missing_gates.append("uses_own_eboot")
        if "link_modules" not in main_rs and not ("libc.prx" in main_rs or "libSceFios2.prx" in main_rs):
            missing_gates.append("link_modules")
        if "render_size" not in main_rs:
            missing_gates.append("render_size")
        if "patches" not in main_rs:
            missing_gates.append("patches")
        if missing_gates:
            findings.append(
                _make_finding(
                    "UU_RECOMP_BYPASSES_PREPATCH_GATES",
                    873,
                    "crates/recomp/src/main.rs is missing required pre-recompile gate(s).",
                    path="crates/recomp/src/main.rs",
                    details={"missing": missing_gates},
                )
            )

    prepare_rs = _read_text(root / "crates/core/src/prepare.rs")
    if prepare_rs:
        missing_prepare: List[str] = []
        if "recipe_for" not in prepare_rs and "Target" not in prepare_rs:
            missing_prepare.append("recipe_for/Target")
        if "GameAssetManifest" not in prepare_rs:
            missing_prepare.append("GameAssetManifest")
        if missing_prepare:
            findings.append(
                _make_finding(
                    "PREPARE_IGNORES_TARGET_RECIPE",
                    873,
                    "crates/core/src/prepare.rs does not parameterize by recipe_for/Target or emit GameAssetManifest.",
                    path="crates/core/src/prepare.rs",
                    details={"missing": missing_prepare},
                )
            )

    recipe_rs = _read_text(root / "crates/core/src/recipe.rs")
    if recipe_rs and ("INSTALL_BY_CABLE" in recipe_rs or "install by cable" in recipe_rs.lower()):
        findings.append(
            _make_finding(
                "RECIPE_IOS_OBSOLETE_CABLE_STEP",
                873,
                "crates/core/src/recipe.rs retains obsolete INSTALL_BY_CABLE step for Os::Ios.",
                path="crates/core/src/recipe.rs",
            )
        )

    return findings


def _check_695_apple_ci_workflow_path_filters(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    ios_yml = _read_text(root / ".github/workflows/apple-ios.yml")
    if ios_yml:
        missing_ios: List[str] = []
        if "crates/runtime/src/**" not in ios_yml and "crates/runtime/**" not in ios_yml:
            missing_ios.append("crates/runtime/src/**")
        if "crates/core/**" not in ios_yml:
            missing_ios.append("crates/core/**")
        if "Cargo.toml" not in ios_yml:
            missing_ios.append("Cargo.toml")
        if "Cargo.lock" not in ios_yml:
            missing_ios.append("Cargo.lock")
        if missing_ios:
            findings.append(
                _make_finding(
                    "APPLE_IOS_WORKFLOW_MISSING_PATHS",
                    695,
                    ".github/workflows/apple-ios.yml paths: filter is missing required trigger path(s).",
                    path=".github/workflows/apple-ios.yml",
                    details={"missing": missing_ios},
                )
            )

    gpu_yml = _read_text(root / ".github/workflows/apple-gpu.yml")
    if gpu_yml:
        missing_gpu: List[str] = []
        if "apple/**" not in gpu_yml:
            missing_gpu.append("apple/**")
        if "gpu/**" not in gpu_yml:
            missing_gpu.append("gpu/**")
        if missing_gpu:
            findings.append(
                _make_finding(
                    "APPLE_GPU_WORKFLOW_MISSING_PATHS",
                    695,
                    ".github/workflows/apple-gpu.yml paths: filter is missing required trigger path(s).",
                    path=".github/workflows/apple-gpu.yml",
                    details={"missing": missing_gpu},
                )
            )

    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = repo_root.resolve()
    checks = {
        "929_apple_recomp_stub_and_elf_dedup": _check_929_apple_recomp_stub_and_elf_dedup(root),
        "928_bbcpu_x86_helpers_and_ios_nojit": _check_928_bbcpu_x86_helpers_and_ios_nojit(root),
        "880_non_x86_hle_and_guest_abi": _check_880_non_x86_hle_and_guest_abi(root),
        "878_apple_arm64_bridge_and_links": _check_878_apple_arm64_bridge_and_links(root),
        "874_recomp_ios_static_archive": _check_874_recomp_ios_static_archive(root),
        "873_prepare_recipe_and_prepatch_gates": _check_873_prepare_recipe_and_prepatch_gates(root),
        "695_apple_ci_workflow_path_filters": _check_695_apple_ci_workflow_path_filters(root),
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
        description="Wave 57 Wave 2 static checker for Apple vendored dedup, ARM64 HLE, iOS static archives, prepare gates, and Apple CI workflows."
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
