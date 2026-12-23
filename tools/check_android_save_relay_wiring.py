# Teaching guide — What it does: Audits Android Save Relay native bridge wiring, manifest duplication, lockfile pins, and APK build-script hygiene (Refs #917).
# How it fits: Runs standalone or under pytest/unittest as a read-only Wave 4 check against a repo root (--root), reporting drift without mutating files.
# What to read next: tests/test_wave45_android_save_relay_wiring.py, android/apk/src/save_relay.rs, android/components.lock.json, and packaging/save-relay/.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SAVE_RELAY_KEYS = ("save_relay", "save-relay", "saveRelay")
EXTERN_SYMBOL_RE = re.compile(r"\b(bb_android_save_relay_[a-zA-Z0-9_]+)\b")
MANIFEST_FILE_GLOB = "uncharted-*.json"
DECK_LOCAL_PATH = "/home/deck/dev/save-relay"
LOCK_COMPARISON_PATHS = (
    "packaging/linux/components.lock.json",
    "packaging/macos/components.lock.json",
    "packaging/windows/components.lock.json",
    "apple/ios/components.lock.json",
)
GAME_METADATA_FILES = (
    "android/apk/java/org/uncharted/universal/GameInfo.java",
    "android/save_relay_bridge.cpp",
    "android/apk/src/save_relay.rs",
    "android/apk/src/game.rs",
)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _parse_version_tuple(version: str) -> tuple[Any, ...] | None:
    """Parse semver-like strings such as v1.0.0-rc.3 into comparable tuples."""
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([a-zA-Z]+)\.?(\d+))?$", version.strip())
    if not match:
        return None
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    pre_label = match.group(4)
    pre_num = int(match.group(5)) if match.group(5) is not None else 0
    # Final releases sort after pre-releases (rc, beta, alpha).
    is_final = 1 if pre_label is None else 0
    return (major, minor, patch, is_final, pre_label or "", pre_num)


def _extract_save_relay_entry(lock_data: dict[str, Any]) -> dict[str, Any] | None:
    containers: list[dict[str, Any]] = [lock_data]
    for nested_key in ("components", "dependencies", "pins"):
        nested = lock_data.get(nested_key)
        if isinstance(nested, dict):
            containers.append(nested)
    for container in containers:
        for key in SAVE_RELAY_KEYS:
            value = container.get(key)
            if isinstance(value, dict):
                return value
            if isinstance(value, str):
                return {"version": value}
    return None


def _check_bridge_compilation(root: Path) -> dict[str, Any]:
    bridge_path = root / "android/save_relay_bridge.cpp"
    save_relay_rs = root / "android/apk/src/save_relay.rs"
    build_candidates = [
        root / "android/apk/build.rs",
        root / "android/scripts/build_apks.sh",
    ]
    android_dir = root / "android"
    if android_dir.is_dir():
        build_candidates.extend(sorted(android_dir.rglob("CMakeLists.txt")))

    bridge_exists = bridge_path.is_file()
    declared_symbols: list[str] = []
    if save_relay_rs.is_file():
        rs_text = _read_text(save_relay_rs)
        if 'extern "C"' in rs_text:
            declared_symbols = sorted(set(EXTERN_SYMBOL_RE.findall(rs_text)))

    build_scripts_present: list[str] = []
    compiled_by: list[str] = []
    for candidate in build_candidates:
        if not candidate.is_file():
            continue
        rel = candidate.relative_to(root).as_posix()
        build_scripts_present.append(rel)
        text = _read_text(candidate)
        if "save_relay_bridge.cpp" in text or "save_relay_bridge.o" in text:
            compiled_by.append(rel)

    findings: list[str] = []
    if bridge_exists and not compiled_by:
        findings.append(
            "android/save_relay_bridge.cpp exists but is not compiled/linked by "
            "android/apk/build.rs, android/scripts/build_apks.sh, or any android/**/CMakeLists.txt."
        )
    if declared_symbols and not compiled_by:
        findings.append(
            "extern \"C\" bb_android_save_relay_* symbols declared in "
            f"android/apk/src/save_relay.rs ({len(declared_symbols)} found) have no "
            "matching save_relay_bridge.cpp build rule."
        )

    return {
        "id": "bridge_compilation",
        "issue": "#917",
        "bridge_exists": bridge_exists,
        "build_rs_exists": (root / "android/apk/build.rs").is_file(),
        "declared_extern_symbols": declared_symbols,
        "build_scripts_checked": build_scripts_present,
        "compiled_by": compiled_by,
        "findings": findings,
    }


def _collect_manifest_tokens(manifest_dir: Path) -> tuple[dict[str, dict[str, Any]], set[str]]:
    manifests: dict[str, dict[str, Any]] = {}
    tokens: set[str] = set()
    if not manifest_dir.is_dir():
        return manifests, tokens

    for path in sorted(manifest_dir.glob(MANIFEST_FILE_GLOB)):
        raw = _read_text(path)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            manifests[path.name] = {"error": "invalid_json"}
            continue
        if isinstance(data, dict):
            manifests[path.name] = data
            for value in data.values():
                if isinstance(value, str):
                    stripped = value.strip()
                    if len(stripped) >= 4 and stripped not in {"true", "false"}:
                        tokens.add(stripped)
    return manifests, tokens


def _check_manifest_duplication(root: Path) -> dict[str, Any]:
    manifest_dir = root / "packaging/save-relay"
    manifests, tokens = _collect_manifest_tokens(manifest_dir)

    duplicated_in: dict[str, list[str]] = {}
    checked_files: list[str] = []
    for rel in GAME_METADATA_FILES:
        path = root / rel
        if not path.is_file():
            continue
        checked_files.append(rel)
        text = _read_text(path)
        hits = sorted(tok for tok in tokens if tok in text)
        if hits:
            duplicated_in[rel] = hits

    # Also detect potential title-id divergence (e.g., CUSAxxxxx codes) between manifests and code.
    title_id_re = re.compile(r"\b(CUSA\d{5})\b")
    manifest_title_ids: set[str] = set()
    for data in manifests.values():
        if isinstance(data, dict):
            manifest_title_ids.update(title_id_re.findall(json.dumps(data)))

    divergent_title_ids: dict[str, list[str]] = {}
    if manifest_title_ids:
        for rel in checked_files:
            text = _read_text(root / rel)
            code_ids = set(title_id_re.findall(text))
            extra = sorted(code_ids - manifest_title_ids)
            if extra:
                divergent_title_ids[rel] = extra

    findings: list[str] = []
    if duplicated_in:
        summary = ", ".join(f"{path} ({len(hits)} tokens)" for path, hits in sorted(duplicated_in.items()))
        findings.append(
            "Per-game Save Relay manifest constants from packaging/save-relay/uncharted-*.json "
            f"are duplicated across hardcoded source files: {summary}."
        )
    if divergent_title_ids:
        summary = ", ".join(f"{path}: {ids}" for path, ids in sorted(divergent_title_ids.items()))
        findings.append(
            f"Source files contain CUSA title IDs absent from packaging/save-relay manifests: {summary}."
        )

    return {
        "id": "manifest_duplication",
        "issue": "#917",
        "manifests_found": sorted(manifests.keys()),
        "manifest_tokens_checked": sorted(tokens),
        "checked_files": checked_files,
        "duplicated_in": duplicated_in,
        "divergent_title_ids": divergent_title_ids,
        "findings": findings,
    }


def _check_lock_version_drift(root: Path) -> dict[str, Any]:
    android_lock_path = root / "android/components.lock.json"
    android_version: str | None = None
    reference_versions: dict[str, str] = {}

    if android_lock_path.is_file():
        try:
            data = json.loads(_read_text(android_lock_path))
            if isinstance(data, dict):
                entry = _extract_save_relay_entry(data)
                if entry and isinstance(entry.get("version"), str):
                    android_version = entry["version"]
        except json.JSONDecodeError:
            android_version = None

    for rel in LOCK_COMPARISON_PATHS:
        path = root / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(_read_text(path))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            entry = _extract_save_relay_entry(data)
            if entry and isinstance(entry.get("version"), str):
                reference_versions[rel] = entry["version"]

    findings: list[str] = []
    lagging_against: list[str] = []
    if android_lock_path.is_file() and android_version is None:
        findings.append("android/components.lock.json exists but has no parseable save_relay version.")
    elif android_version is not None and reference_versions:
        android_parsed = _parse_version_tuple(android_version)
        for rel, ref_version in sorted(reference_versions.items()):
            ref_parsed = _parse_version_tuple(ref_version)
            if android_parsed is not None and ref_parsed is not None:
                if android_parsed < ref_parsed:
                    lagging_against.append(f"{rel} ({ref_version})")
            elif android_version != ref_version:
                lagging_against.append(f"{rel} ({ref_version})")
        if lagging_against:
            findings.append(
                f"android/components.lock.json save_relay version {android_version} lags "
                + ", ".join(lagging_against)
                + "."
            )

    return {
        "id": "lock_version_drift",
        "issue": "#917",
        "android_lock_exists": android_lock_path.is_file(),
        "android_version": android_version,
        "reference_versions": reference_versions,
        "lagging_against": lagging_against,
        "findings": findings,
    }


def _check_build_script_hygiene(root: Path) -> dict[str, Any]:
    build_apks = root / "android/scripts/build_apks.sh"
    build_deps = root / "android/scripts/build_dependencies.sh"

    has_deck_local_path = False
    duplicated_adrenotools = False
    duplicated_sha256_check = False
    findings: list[str] = []

    apks_text = _read_text(build_apks) if build_apks.is_file() else ""
    deps_text = _read_text(build_deps) if build_deps.is_file() else ""

    if apks_text:
        has_deck_local_path = DECK_LOCAL_PATH in apks_text
        if has_deck_local_path:
            findings.append(
                f"android/scripts/build_apks.sh contains developer-local fallback path {DECK_LOCAL_PATH}."
            )

        if deps_text:
            apks_has_adreno = "libadrenotools" in apks_text
            deps_has_adreno = "libadrenotools" in deps_text
            apks_has_download = any(tok in apks_text for tok in ("curl ", "wget ", "git clone "))
            apks_has_sha = any(tok in apks_text for tok in ("sha256sum", "shasum -a 256"))
            deps_has_sha = any(tok in deps_text for tok in ("sha256sum", "shasum -a 256"))

            if apks_has_adreno and deps_has_adreno and apks_has_download:
                duplicated_adrenotools = True
                findings.append(
                    "android/scripts/build_apks.sh duplicates libadrenotools download logic "
                    "already managed by android/scripts/build_dependencies.sh."
                )
            if apks_has_adreno and apks_has_sha and deps_has_sha:
                duplicated_sha256_check = True
                findings.append(
                    "android/scripts/build_apks.sh duplicates SHA-256 verification logic "
                    "alongside android/scripts/build_dependencies.sh."
                )

    return {
        "id": "build_script_hygiene",
        "issue": "#917",
        "build_apks_exists": build_apks.is_file(),
        "build_dependencies_exists": build_deps.is_file(),
        "has_deck_local_path": has_deck_local_path,
        "duplicated_adrenotools": duplicated_adrenotools,
        "duplicated_sha256_check": duplicated_sha256_check,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved_root = root.resolve()
    checks = [
        _check_bridge_compilation(resolved_root),
        _check_manifest_duplication(resolved_root),
        _check_lock_version_drift(resolved_root),
        _check_build_script_hygiene(resolved_root),
    ]
    all_findings: list[str] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved_root),
        "issue": "#917",
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {check["id"]: check for check in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Android Save Relay Wiring Audit ({report['issue']})",
        f"Root: {report['root']}",
        f"Status: {report['status']} ({report['finding_count']} finding(s))",
        "",
    ]
    for check_id, check in report["checks"].items():
        state = "OK" if not check["findings"] else f"FINDINGS ({len(check['findings'])})"
        lines.append(f"[{state}] {check_id}")
        for item in check["findings"]:
            lines.append(f"  - {item}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Android Save Relay native bridge wiring, manifest duplication, and lock pins (#917)."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory to audit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any open #917 findings are reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text(report))

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
