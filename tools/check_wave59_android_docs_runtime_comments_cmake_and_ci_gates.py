# Teaching guide — What it does: Audits Wave 59 Wave 5 Android docs, runtime comments, CMake, codemap, and CI gates (#819, #820, #824, #830, #839, #840, #913).
# How it fits: Executed by ci_unittest.py and Wave 59 release/hygiene verification against repo_root.
# What to read next: tests/test_wave59_android_docs_runtime_comments_cmake_and_ci_gates.py and docs/wave59-core-cli-dedup-android-docs-and-codemap-hygiene-plan.md
#
# License: GPL-2.0-only
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 59
CHECKER_NAME = "check_wave59_android_docs_runtime_comments_cmake_and_ci_gates"
ISSUES = [819, 820, 824, 830, 839, 840, 913]
CHECKER_ISSUES = ISSUES

_RUNTIME_DOC_FILES = [
    "crates/runtime/src/trophy.rs",
    "crates/runtime/src/services.rs",
    "crates/runtime/src/display.rs",
    "crates/runtime/src/file.rs",
    "crates/runtime/src/file/guest.rs",
    "crates/runtime/src/kernel.rs",
    "crates/runtime/src/time.rs",
]

_DELETED_PY_REFS = ("run.py", "scripts/trophies.py", "scripts/mods.py")
_DELETED_C_OR_ERRNO_REFS = (
    "runtime_thread.c",
    "compat_win.c",
    "until the thread module is Rust",
    "the guest errno path is not implemented yet",
)


def _read_text(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _finding(
    code: str,
    issue: int,
    message: str,
    path: str,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "code": code,
        "issue": issue,
        "message": message,
        "path": path,
    }
    if details is not None:
        item["details"] = details
    return item


def _audit_819_android_readme(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    rel = "android/README.md"
    text = _read_text(repo_root / rel)
    if text is None:
        findings.append(
            _finding(
                "ANDROID_README_MISSING_LOCK_OR_SCRIPTS",
                819,
                "Missing android/README.md.",
                rel,
            )
        )
        findings.append(
            _finding(
                "ANDROID_README_MISSING_BRIDGES_OR_TESTS",
                819,
                "Missing android/README.md.",
                rel,
            )
        )
        return findings

    required_lock_scripts = (
        "save-relay",
        "components.lock.json",
        "android/apk/",
        "build_apks.sh",
        "stage_dropbox_game.sh",
    )
    missing_lock_scripts = [tok for tok in required_lock_scripts if tok not in text]
    if missing_lock_scripts:
        findings.append(
            _finding(
                "ANDROID_README_MISSING_LOCK_OR_SCRIPTS",
                819,
                "android/README.md omits required lock/script/APK inventory entries.",
                rel,
                {"missing": missing_lock_scripts},
            )
        )

    missing_bridges: List[str] = []
    for tok in ("driver_loader", "fex_bridge", "test_save_relay"):
        if tok not in text:
            missing_bridges.append(tok)
    if "save_relay_jni" not in text and "save_relay" not in text:
        missing_bridges.append("save_relay_jni")
    if missing_bridges:
        findings.append(
            _finding(
                "ANDROID_README_MISSING_BRIDGES_OR_TESTS",
                819,
                "android/README.md omits required bridge or C++ test target entries.",
                rel,
                {"missing": missing_bridges},
            )
        )

    return findings


def _audit_820_android_apk_ui_truth(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    apk_readme_rel = "android/apk/README.md"
    roadmap_rel = "ROADMAP.md"
    cargo_rel = "android/apk/Cargo.toml"

    apk_readme = _read_text(repo_root / apk_readme_rel)
    roadmap = _read_text(repo_root / roadmap_rel)
    cargo = _read_text(repo_root / cargo_rel)

    has_slint_dep = bool(cargo and re.search(r"(?m)^\s*slint\s*=", cargo))
    slint_claim_re = re.compile(r"slint::android::init|Slint UI[^\n]{0,40}on Android", re.IGNORECASE)
    stages_re = re.compile(r"arrives in Stages 7\.04[–-]7\.06|Stages 7\.04[–-]7\.06", re.IGNORECASE)

    if apk_readme is None:
        findings.append(
            _finding(
                "ANDROID_APK_README_OMITS_SHIPPED_LAYERS",
                820,
                "Missing android/apk/README.md.",
                apk_readme_rel,
            )
        )
    else:
        if (not has_slint_dep and slint_claim_re.search(apk_readme)) or stages_re.search(apk_readme):
            findings.append(
                _finding(
                    "ANDROID_APK_FALSE_SLINT_CLAIM",
                    820,
                    "android/apk/README.md makes a false Slint-on-Android claim or retains stale Stages 7.04-7.06 prose.",
                    apk_readme_rel,
                )
            )
        missing_layers: List[str] = []
        if "Home.java" not in apk_readme and "java/org/uncharted" not in apk_readme:
            missing_layers.append("Home.java")
        for tok in ("android_bridge.cpp", "save_relay_jni.c", "src/display.rs", "src/save_relay.rs", "res/"):
            if tok not in apk_readme:
                missing_layers.append(tok)
        if missing_layers:
            findings.append(
                _finding(
                    "ANDROID_APK_README_OMITS_SHIPPED_LAYERS",
                    820,
                    "android/apk/README.md omits shipped native Java/JNI/Rust/res APK layers.",
                    apk_readme_rel,
                    {"missing": missing_layers},
                )
            )

    if roadmap is None:
        findings.append(
            _finding(
                "ANDROID_APK_FALSE_SLINT_CLAIM",
                820,
                "Missing ROADMAP.md; cannot verify Android UI truth.",
                roadmap_rel,
            )
        )
    elif (not has_slint_dep and slint_claim_re.search(roadmap)) or stages_re.search(roadmap):
        findings.append(
            _finding(
                "ANDROID_APK_FALSE_SLINT_CLAIM",
                820,
                "ROADMAP.md makes a false Slint-on-Android claim or retains stale Stages 7.04-7.06 prose.",
                roadmap_rel,
            )
        )

    return findings


def _audit_824_patches_and_link_comments(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for rel in ("crates/core/src/patches.rs", "crates/core/src/link.rs"):
        text = _read_text(repo_root / rel)
        if text is None:
            findings.append(
                _finding(
                    "PATCHES_OR_LINK_PROBE_ONLY_COMMENT",
                    824,
                    f"Missing {rel}; cannot verify runtime::loader attribution.",
                    rel,
                )
            )
            continue
        has_runtime_loader = any(
            tok in text
            for tok in ("crates/runtime", "runtime::loader", "loader/patches.rs", "MAX_PATCH_BYTES")
        )
        cites_probe_only = ("src/probe.c" in text) and not has_runtime_loader
        missing_loader_attr = not ("runtime::loader" in text or "crates/runtime/src/loader" in text)
        if cites_probe_only or missing_loader_attr:
            findings.append(
                _finding(
                    "PATCHES_OR_LINK_PROBE_ONLY_COMMENT",
                    824,
                    f"{rel} lacks crates/runtime/src/loader (runtime::loader) attribution for BBPATCH2/BBPROBE5.",
                    rel,
                )
            )
    return findings


def _audit_830_runtime_docstrings(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for rel in _RUNTIME_DOC_FILES:
        text = _read_text(repo_root / rel)
        if text is None:
            findings.append(
                _finding(
                    "RUNTIME_STALE_DELETED_PY_REF",
                    830,
                    f"Missing {rel}; cannot verify runtime docstring hygiene.",
                    rel,
                )
            )
            continue
        py_hits = [tok for tok in _DELETED_PY_REFS if tok in text]
        if py_hits:
            findings.append(
                _finding(
                    "RUNTIME_STALE_DELETED_PY_REF",
                    830,
                    f"{rel} references deleted Python script(s).",
                    rel,
                    {"hits": py_hits},
                )
            )
        c_hits = [tok for tok in _DELETED_C_OR_ERRNO_REFS if tok in text]
        if c_hits:
            findings.append(
                _finding(
                    "RUNTIME_STALE_DELETED_C_OR_ERRNO_CLAIM",
                    830,
                    f"{rel} references deleted C module or stale unported claim.",
                    rel,
                    {"hits": c_hits},
                )
            )
    return findings


def _audit_839_cmake_and_codemap_trophy(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    cmake_rel = "gpu/CMakeLists.txt"
    codemap_rel = "docs/code-map.md"

    cmake_text = _read_text(repo_root / cmake_rel)
    if cmake_text is None:
        findings.append(
            _finding(
                "CMAKE_STALE_C_RUNTIME_TROPHY_COMMENT",
                839,
                "Missing gpu/CMakeLists.txt.",
                cmake_rel,
            )
        )
    else:
        stale_phrase = "Trophies and the system dialogs stay in the C runtime"
        if stale_phrase in cmake_text or "crates/runtime" not in cmake_text:
            findings.append(
                _finding(
                    "CMAKE_STALE_C_RUNTIME_TROPHY_COMMENT",
                    839,
                    "gpu/CMakeLists.txt retains stale C-runtime trophy comment or omits crates/runtime attribution.",
                    cmake_rel,
                )
            )

    codemap_text = _read_text(repo_root / codemap_rel)
    if codemap_text is None:
        findings.append(
            _finding(
                "CODEMAP_MISSING_NP_TROPHY_EXCLUSION",
                839,
                "Missing docs/code-map.md.",
                codemap_rel,
            )
        )
    elif "np_trophy" not in codemap_text or "trophy_ui" not in codemap_text:
        findings.append(
            _finding(
                "CODEMAP_MISSING_NP_TROPHY_EXCLUSION",
                839,
                "docs/code-map.md omits explicit np_trophy and trophy_ui exclusion documentation.",
                codemap_rel,
            )
        )
    return findings


def _audit_840_path_util_and_codemap(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    path_util_rel = "gpu/shadps4/common/path_util.cpp"
    codemap_rel = "docs/code-map.md"

    path_util_text = _read_text(repo_root / path_util_rel)
    if path_util_text is None:
        findings.append(
            _finding(
                "PATH_UTIL_STALE_PRE_MAIN_RUN_PY_COMMENT",
                840,
                "Missing gpu/shadps4/common/path_util.cpp.",
                path_util_rel,
            )
        )
    else:
        has_stale = ("this runs before main" in path_util_text) or ("run.py" in path_util_text)
        has_first_use = (
            ("BuildUserPaths" in path_util_text or "bbgpu_init" in path_util_text)
            and "BB_GPU_USER_DIR" in path_util_text
        )
        if has_stale or not has_first_use:
            findings.append(
                _finding(
                    "PATH_UTIL_STALE_PRE_MAIN_RUN_PY_COMMENT",
                    840,
                    "path_util.cpp retains stale pre-main/run.py comment or omits BuildUserPaths/bbgpu_init BB_GPU_USER_DIR attribution.",
                    path_util_rel,
                )
            )

    codemap_text = _read_text(repo_root / codemap_rel)
    if codemap_text is None:
        findings.append(
            _finding(
                "CODEMAP_MISSING_646_PATH_UTIL_NOTE",
                840,
                "Missing docs/code-map.md.",
                codemap_rel,
            )
        )
    else:
        has_note = (
            ("path_util.cpp" in codemap_text or "#646" in codemap_text)
            and "BB_GPU_USER_DIR" in codemap_text
        )
        if not has_note:
            findings.append(
                _finding(
                    "CODEMAP_MISSING_646_PATH_UTIL_NOTE",
                    840,
                    "docs/code-map.md omits path_util.cpp / #646 first-use BB_GPU_USER_DIR note.",
                    codemap_rel,
                )
            )
    return findings


def _audit_913_multiplatform_ci_and_release_gate(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    ci_rel = "tools/ci_unittest.py"
    skips_rel = "tools/expected-test-skips.json"
    gate_rel = "tools/check_no_game_data.sh"
    wf_rel = ".github/workflows/build.yml"

    ci_text = _read_text(repo_root / ci_rel)
    skips_text = _read_text(repo_root / skips_rel)
    if ci_text is None or skips_text is None:
        missing_rel = ci_rel if ci_text is None else skips_rel
        findings.append(
            _finding(
                "CI_UNITTEST_LINUX_LOCKED",
                913,
                f"Missing {missing_rel}; cannot verify multi-platform CI unittest support.",
                missing_rel,
            )
        )
    else:
        linux_locked = bool(re.search(r"choices\s*=\s*\(\s*['\"]linux['\"]\s*,\s*\)", ci_text))
        missing_ci_platforms = [p for p in ("linux", "windows", "macos") if p not in ci_text]
        missing_skip_keys: List[str] = []
        try:
            skips_data = json.loads(skips_text)
            if isinstance(skips_data, dict):
                missing_skip_keys = [p for p in ("linux", "windows", "macos") if p not in skips_data]
            else:
                missing_skip_keys = ["linux", "windows", "macos"]
        except json.JSONDecodeError:
            missing_skip_keys = ["invalid_json"]
        if linux_locked or missing_ci_platforms or missing_skip_keys:
            findings.append(
                _finding(
                    "CI_UNITTEST_LINUX_LOCKED",
                    913,
                    "ci_unittest.py or expected-test-skips.json is locked to Linux or omits windows/macos.",
                    ci_rel if (linux_locked or missing_ci_platforms) else skips_rel,
                    {
                        "linux_locked": linux_locked,
                        "missing_ci_platforms": missing_ci_platforms,
                        "missing_skip_keys": missing_skip_keys,
                    },
                )
            )

    gate_text = _read_text(repo_root / gate_rel)
    wf_text = _read_text(repo_root / wf_rel)
    if gate_text is None or wf_text is None:
        missing_rel = gate_rel if gate_text is None else wf_rel
        findings.append(
            _finding(
                "RELEASE_NO_GAME_DATA_GATE_INCOMPLETE",
                913,
                f"Missing {missing_rel}; cannot verify release no-game-data gate.",
                missing_rel,
            )
        )
    else:
        supports_tar_gz = ".tar.gz" in gate_text
        has_gate_call = "check_no_game_data.sh" in wf_text
        missing_artifacts = [
            tok
            for tok in ("uncharted-windows.zip", "uncharted-linux", "uncharted-macos.zip")
            if tok not in wf_text
        ]
        if not supports_tar_gz:
            findings.append(
                _finding(
                    "RELEASE_NO_GAME_DATA_GATE_INCOMPLETE",
                    913,
                    "tools/check_no_game_data.sh does not support .tar.gz archives.",
                    gate_rel,
                    {"supports_tar_gz": supports_tar_gz},
                )
            )
        if not has_gate_call or missing_artifacts:
            findings.append(
                _finding(
                    "RELEASE_NO_GAME_DATA_GATE_INCOMPLETE",
                    913,
                    ".github/workflows/build.yml release gate is incomplete across win/linux/macos artifacts.",
                    wf_rel,
                    {
                        "has_gate_call": has_gate_call,
                        "missing_artifacts": missing_artifacts,
                    },
                )
            )
    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root)
    findings: List[Dict[str, Any]] = []
    findings.extend(_audit_819_android_readme(root))
    findings.extend(_audit_820_android_apk_ui_truth(root))
    findings.extend(_audit_824_patches_and_link_comments(root))
    findings.extend(_audit_830_runtime_docstrings(root))
    findings.extend(_audit_839_cmake_and_codemap_trophy(root))
    findings.extend(_audit_840_path_util_and_codemap(root))
    findings.extend(_audit_913_multiplatform_ci_and_release_gate(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": list(ISSUES),
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 59 Wave 5 static audit checker for Android docs, runtime comments, CMake, and CI gates."
    )
    parser.add_argument("--repo-root", default=".", help="Path to repository root.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON output (default format).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 when any findings are reported.",
    )
    args = parser.parse_args(argv)
    report = run_audit(Path(args.repo_root))
    print(json.dumps(report, indent=2))
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
