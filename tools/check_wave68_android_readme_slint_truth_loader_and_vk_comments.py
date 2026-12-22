# SPDX-License-Identifier: GPL-2.0-only
"""Wave 68 (Wave 2) auditor: Android doc truth, loader attribution, and Vulkan comments.

Covers issues #819, #820, #824, #830, #839, #840, and #844.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (819, 820, 824, 830, 839, 840, 844)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _issue_result(issue: int, errors: list[str], notes: list[str] | None = None) -> dict[str, object]:
    return {
        "issue": issue,
        "status": "ok" if not errors else "failed",
        "errors": errors,
        "error_count": len(errors),
        "notes": notes or [],
    }


def check_issue_819(root: Path) -> dict[str, object]:
    """Audit android/README.md accuracy vs live android/ tree and Save Relay split."""
    errors: list[str] = []
    notes: list[str] = []
    readme = root / "android" / "README.md"
    if not readme.is_file():
        errors.append("Missing android/README.md")
        return _issue_result(819, errors, notes)

    text = _read_text(readme)
    required_patterns: tuple[tuple[str, str], ...] = (
        (r"save-relay", "save-relay pin reference"),
        (r"components\.lock\.json", "android/components.lock.json reference"),
        (r"AndroidManifest\.xml\.in", "AndroidManifest.xml.in template reference"),
        (r"android/apk/", "android/apk/ workspace reference"),
        (r"\bu1\b", "u1 app variant"),
        (r"\bu2\b", "u2 app variant"),
        (r"\bu3\b", "u3 app variant"),
        (r"build_apks\.sh", "build_apks.sh script"),
        (r"driver_loader", "driver_loader native bridge"),
        (r"fex_bridge", "fex_bridge native bridge"),
        (r"save_relay_jni", "save_relay_jni native bridge"),
    )
    for pattern, label in required_patterns:
        if not re.search(pattern, text):
            errors.append(f"android/README.md missing {label}")

    lock_path = root / "android" / "components.lock.json"
    if not lock_path.is_file():
        errors.append("Missing android/components.lock.json")
    else:
        lock_text = _read_text(lock_path)
        if '"save-relay"' not in lock_text:
            errors.append('android/components.lock.json missing "save-relay" entry')

    manifest = root / "android" / "apk" / "AndroidManifest.xml.in"
    if not manifest.is_file():
        errors.append("Missing android/apk/AndroidManifest.xml.in")
    else:
        manifest_text = _read_text(manifest)
        if "@PACKAGE_NAME@" not in manifest_text:
            errors.append("android/apk/AndroidManifest.xml.in missing @PACKAGE_NAME@ placeholder")
        if "android:minSdkVersion" not in manifest_text:
            errors.append("android/apk/AndroidManifest.xml.in missing android:minSdkVersion")

    if not re.search(r"org\.uncharted\.universal", text):
        notes.append("android/README.md uses @PACKAGE_NAME@ / variant labels without literal org.uncharted.universal prefix")

    return _issue_result(819, errors, notes)


def check_issue_820(root: Path) -> dict[str, object]:
    """Audit android/apk/ native Java/JNI UI vs desktop Slint launcher truth."""
    errors: list[str] = []
    notes: list[str] = []
    apk_readme = root / "android" / "apk" / "README.md"
    if not apk_readme.is_file():
        errors.append("Missing android/apk/README.md")
    else:
        text = _read_text(apk_readme)
        if re.search(r"slint::android::init", text, re.IGNORECASE):
            errors.append("android/apk/README.md must not claim slint::android::init")
        for token in (
            "Home.java",
            "Screen.java",
            "Relay.java",
            "android_bridge.cpp",
            "save_relay_jni.c",
            "src/entry.rs",
            "src/display.rs",
            "src/save_relay.rs",
        ):
            if token not in text:
                errors.append(f"android/apk/README.md missing shipped surface reference: {token}")

    entry_rs = root / "android" / "apk" / "src" / "entry.rs"
    if not entry_rs.is_file():
        errors.append("Missing android/apk/src/entry.rs")

    relay_java = root / "android" / "apk" / "java" / "org" / "uncharted" / "universal" / "Relay.java"
    if not relay_java.is_file():
        errors.append("Missing android/apk/java/org/uncharted/universal/Relay.java")
    else:
        relay_text = _read_text(relay_java)
        if "SaveRelay" not in relay_text:
            errors.append("Relay.java missing SaveRelay reference")

    game_activity = root / "android" / "apk" / "java" / "org" / "uncharted" / "universal" / "GameActivity.java"
    if not game_activity.is_file():
        errors.append("Missing android/apk/java/org/uncharted/universal/GameActivity.java")

    cargo_toml = root / "android" / "apk" / "Cargo.toml"
    if not cargo_toml.is_file():
        errors.append("Missing android/apk/Cargo.toml")
    else:
        cargo_text = _read_text(cargo_toml)
        if re.search(r"^\s*slint[\s=_-]", cargo_text, re.MULTILINE | re.IGNORECASE):
            errors.append("android/apk/Cargo.toml must not depend on slint")

    desktop_slint = root / "app" / "ui" / "app.slint"
    if not desktop_slint.is_file():
        errors.append("Missing desktop launcher Slint UI app/ui/app.slint")

    return _issue_result(820, errors, notes)


def check_issue_824(root: Path) -> dict[str, object]:
    """Audit crates/runtime/src/loader/ module attribution and teaching-guide headers."""
    errors: list[str] = []
    notes: list[str] = []
    loader_dir = root / "crates" / "runtime" / "src" / "loader"
    if not loader_dir.is_dir():
        errors.append("Missing crates/runtime/src/loader directory")
        return _issue_result(824, errors, notes)

    required_modules = ("cli.rs", "entry.rs", "fault.rs", "hooks.rs", "image.rs", "patches.rs")
    for mod_name in required_modules:
        mod_path = loader_dir / mod_name
        if not mod_path.is_file():
            errors.append(f"Missing crates/runtime/src/loader/{mod_name}")
            continue
        head = "\n".join(_read_text(mod_path).splitlines()[:8])
        if "Teaching guide" not in head:
            errors.append(f"crates/runtime/src/loader/{mod_name} missing Teaching guide header")

    patches_path = loader_dir / "patches.rs"
    if patches_path.is_file():
        patches_text = _read_text(patches_path)
        if "BBPATCH2" not in patches_text:
            errors.append("crates/runtime/src/loader/patches.rs missing BBPATCH2 attribution")

    entry_path = loader_dir / "entry.rs"
    if entry_path.is_file():
        entry_text = _read_text(entry_path)
        if "bbgpu_init" not in entry_text:
            errors.append("crates/runtime/src/loader/entry.rs missing bbgpu_init invariant")

    return _issue_result(824, errors, notes)


def check_issue_830(root: Path) -> dict[str, object]:
    """Audit crates/runtime/src/ module header docstring hygiene for retired C/Python refs."""
    errors: list[str] = []
    notes: list[str] = []
    targets = ("lib.rs", "display.rs", "services.rs", "savedata.rs", "trophy.rs")
    stale_patterns: tuple[tuple[str, str], ...] = (
        (r"\brun\.py\b", "deleted run.py"),
        (r"scripts/trophies\.py", "deleted scripts/trophies.py"),
        (r"scripts/mods\.py", "deleted scripts/mods.py"),
        (r"\bruntime_thread\.c\b", "deleted runtime_thread.c"),
        (r"\bcompat_win\.c\b", "deleted compat_win.c"),
        (r"(thread|errno)\s+(is|are)?\s*not\s+yet\s+in\s+Rust", "stale not-yet-in-Rust claim"),
    )
    for rel_name in targets:
        path = root / "crates" / "runtime" / "src" / rel_name
        if not path.is_file():
            errors.append(f"Missing crates/runtime/src/{rel_name}")
            continue
        text = _read_text(path)
        head = "\n".join(text.splitlines()[:6])
        if "Teaching guide" not in head:
            errors.append(f"crates/runtime/src/{rel_name} missing Teaching guide header")
        for line in text.splitlines():
            if re.search(r"(thread|errno)\s+(is|are)?\s*not\s+yet\s+in\s+Rust", line, re.IGNORECASE):
                errors.append(f"crates/runtime/src/{rel_name} contains stale reference: stale not-yet-in-Rust claim")
            elif re.search(r"\bruntime_thread\.c\b|\bcompat_win\.c\b", line, re.IGNORECASE):
                if "deleted" not in line.lower():
                    errors.append(f"crates/runtime/src/{rel_name} contains stale reference: unannotated deleted C file")
            elif re.search(r"\brun\.py\b|scripts/trophies\.py|scripts/mods\.py", line, re.IGNORECASE):
                notes.append(f"Follow-up ({rel_name}): historical script mention on line: {line.strip()[:80]}")

    return _issue_result(830, errors, notes)


def check_issue_839(root: Path) -> dict[str, object]:
    """Audit gpu/CMakeLists.txt trophy exclusion from bbnet and Rust trophy ownership."""
    errors: list[str] = []
    notes: list[str] = []
    cmake = root / "gpu" / "CMakeLists.txt"
    if not cmake.is_file():
        errors.append("Missing gpu/CMakeLists.txt")
        return _issue_result(839, errors, notes)

    text = _read_text(cmake)
    if not re.search(r"add_library\(\s*bbnet\b", text):
        errors.append("gpu/CMakeLists.txt missing add_library(bbnet ...) target")

    bbnet_blocks = re.findall(
        r"(?:add_library|target_sources)\(\s*bbnet\b[^)]*\)",
        text,
        flags=re.DOTALL,
    )
    bbnet_text = "\n".join(bbnet_blocks)
    for excluded in ("np_trophy.cpp", "trophy_ui.cpp"):
        if excluded in bbnet_text:
            errors.append(f"gpu/CMakeLists.txt must not compile {excluded} into bbnet")

    if re.search(r"troph(y|ies)\s+(stay|remain)s?\s+in\s+(the\s+)?C\s+runtime", text, re.IGNORECASE):
        errors.append("gpu/CMakeLists.txt contains stale claim that trophies stay in C runtime")

    trophy_rs = root / "crates" / "runtime" / "src" / "trophy.rs"
    if not trophy_rs.is_file():
        errors.append("Missing crates/runtime/src/trophy.rs")

    if "crates/runtime/src/trophy.rs" not in text:
        notes.append("Follow-up: gpu/CMakeLists.txt does not yet carry an explicit crates/runtime/src/trophy.rs ownership comment")

    return _issue_result(839, errors, notes)


def check_issue_840(root: Path) -> dict[str, object]:
    """Audit gpu/shadps4/common/path_util.cpp #646 first-use BuildUserPaths() contract."""
    errors: list[str] = []
    notes: list[str] = []
    path_util = root / "gpu" / "shadps4" / "common" / "path_util.cpp"
    if not path_util.is_file():
        errors.append("Missing gpu/shadps4/common/path_util.cpp")
        return _issue_result(840, errors, notes)

    text = _read_text(path_util)
    for token in ("BuildUserPaths()", "bbgpu_init", "#646", "BB_GPU_USER_DIR"):
        if token not in text:
            errors.append(f"gpu/shadps4/common/path_util.cpp missing required token: {token}")
    if re.search(r"\brun\.py\b", text):
        errors.append("gpu/shadps4/common/path_util.cpp contains stale run.py reference")

    return _issue_result(840, errors, notes)


def check_issue_844(root: Path) -> dict[str, object]:
    """Audit crates/core/src/run_env.rs Vulkan toggle & environment comment accuracy."""
    errors: list[str] = []
    notes: list[str] = []
    run_env = root / "crates" / "core" / "src" / "run_env.rs"
    if not run_env.is_file():
        errors.append("Missing crates/core/src/run_env.rs")
        return _issue_result(844, errors, notes)

    text = _read_text(run_env)
    for env_var in ("BB_JITTER_PS", "BB_COPY64_EOP_READBACK", "BB_TINY_READBACK"):
        if env_var not in text:
            errors.append(f"crates/core/src/run_env.rs missing documented env default: {env_var}")
    if re.search(r"\brun\.py\b", text):
        notes.append("Follow-up: crates/core/src/run_env.rs retains historical run.py provenance comments")

    return _issue_result(844, errors, notes)


_CHECK_FUNCS = {
    "819": check_issue_819,
    "820": check_issue_820,
    "824": check_issue_824,
    "830": check_issue_830,
    "839": check_issue_839,
    "840": check_issue_840,
    "844": check_issue_844,
}


def run_all_checks(root: Path) -> dict[str, object]:
    """Run all Wave 68 Wave 2 checks and return a JSON-serializable report."""
    root = Path(root)
    issues_report: dict[str, dict[str, object]] = {}
    error_count = 0
    for key, func in _CHECK_FUNCS.items():
        res = func(root)
        issues_report[key] = res
        err_val = res.get("error_count", 0)
        if isinstance(err_val, int):
            error_count += err_val
    return {
        "wave": "68-neon-wave2",
        "status": "ok" if error_count == 0 else "failed",
        "issues": issues_report,
        "error_count": error_count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 68 Wave 2 auditor for Android doc truth, loader attribution, and Vulkan comments."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    args = parser.parse_args(argv)
    report = run_all_checks(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Wave 68 Wave 2 audit: {report['status']} ({report['error_count']} errors)")
        issues = report["issues"]
        if isinstance(issues, dict):
            for key, res in issues.items():
                if isinstance(res, dict):
                    for err in res.get("errors", []):
                        print(f"  [#{key}] error: {err}")
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
