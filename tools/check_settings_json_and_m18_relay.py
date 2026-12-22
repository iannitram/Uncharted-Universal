# Teaching guide — What it does: Audits four-way settings.json atomic consolidation (#921), M18 Save Relay v1.0.0-rc.3 3-app pins (#249, #1148), SharedTokenProvider uniqueness, and BB_SAVEDATA_DIRS slot sync (#250).
# How it fits: Read-only Wave Train 18 Wave 2 checker complementing docs/settings-json-and-m18-save-relay-plan.md.
# What to read next: tests/test_wave48_settings_json_and_m18_relay.py, docs/settings-json-and-m18-save-relay-plan.md, and packaging/save-relay/upstream.json.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SETTINGS_WRITER_FILES: tuple[str, ...] = (
    "crates/core/src/language.rs",
    "crates/core/src/launch_settings.rs",
    "app/src/settings_store.rs",
    "app/src/settings_file.rs",
)
SETTINGS_FILE_RS = "app/src/settings_file.rs"
CLI_COMMANDS_RS = "crates/cli/src/commands.rs"

SAVE_RELAY_MANIFESTS: tuple[str, ...] = (
    "packaging/save-relay/uncharted-1.json",
    "packaging/save-relay/uncharted-2.json",
    "packaging/save-relay/uncharted-3.json",
)
UPSTREAM_JSON = "packaging/save-relay/upstream.json"
COMPONENTS_LOCK_JSON = "android/components.lock.json"
ANDROID_LICENSES_MD = "android/LICENSES.md"

ANDROID_MANIFEST_IN = "android/apk/AndroidManifest.xml.in"
SAVE_RELAY_JNI_C = "android/apk/native/save_relay_jni.c"
LEGACY_BRIDGE_CPP = "android/save_relay_bridge.cpp"
SAVES_RS = "crates/core/src/saves.rs"
LAUNCH_RS = "crates/core/src/launch.rs"

EXPECTED_TAG = "v1.0.0-rc.3"
EXPECTED_UPSTREAM_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _read_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    try:
        return json.loads(_read_text(path))
    except json.JSONDecodeError:
        return None


def _check_settings_json_921(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    sf_path = root / SETTINGS_FILE_RS
    sf_text = _read_text(sf_path)
    has_direct_fs_write = bool(re.search(r"\bfs::write\s*\(", sf_text))
    has_atomic_write = (".tmp" in sf_text or "with_extension" in sf_text) and "rename" in sf_text

    if not sf_path.is_file():
        findings.append(
            {
                "issue": 921,
                "check": "settings_file_missing",
                "path": SETTINGS_FILE_RS,
                "message": "Expected app/src/settings_file.rs to exist.",
            }
        )
    elif has_direct_fs_write or not has_atomic_write:
        findings.append(
            {
                "issue": 921,
                "check": "settings_file_non_atomic_write",
                "path": SETTINGS_FILE_RS,
                "message": "settings_file.rs uses direct fs::write or lacks atomic .tmp + rename persistence.",
            }
        )

    writer_modules: list[str] = []
    for rel in SETTINGS_WRITER_FILES:
        text = _read_text(root / rel)
        if not text:
            continue
        if re.search(r"\b(fs::write|write_setting|set_extra|set_button_prompts|fs::rename)\b", text):
            writer_modules.append(rel)

    if len(writer_modules) > 1:
        findings.append(
            {
                "issue": 921,
                "check": "settings_json_multiple_writers",
                "path": ", ".join(writer_modules),
                "message": (
                    f"{len(writer_modules)} separate modules mutate settings.json "
                    f"({', '.join(writer_modules)}); consolidate into crates/core."
                ),
            }
        )

    cli_text = _read_text(root / CLI_COMMANDS_RS)
    uses_shared_choice = "Choice::from_id" in cli_text
    if cli_text and not uses_shared_choice:
        findings.append(
            {
                "issue": 921,
                "check": "cli_missing_shared_choice_from_id",
                "path": CLI_COMMANDS_RS,
                "message": "crates/cli/src/commands.rs does not reuse shared prompts::Choice::from_id.",
            }
        )

    return {
        "id": "settings_json_atomic_and_dedup_921",
        "issues": [921],
        "has_direct_fs_write": has_direct_fs_write,
        "has_atomic_write": has_atomic_write,
        "writer_module_count": len(writer_modules),
        "writer_modules": writer_modules,
        "cli_uses_shared_choice_from_id": uses_shared_choice,
        "findings": findings,
    }


def _extract_relay_pin(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {"tag": None, "commit": None, "build_from_source": None}
    # Support flat upstream.json or nested android/components.lock.json shapes.
    target = data
    if "save_relay" in data and isinstance(data["save_relay"], dict):
        target = data["save_relay"]
    elif "save-relay" in data and isinstance(data["save-relay"], dict):
        target = data["save-relay"]
    elif "components" in data and isinstance(data["components"], dict):
        comps = data["components"]
        if isinstance(comps.get("save_relay"), dict):
            target = comps["save_relay"]
        elif isinstance(comps.get("save-relay"), dict):
            target = comps["save-relay"]
    elif "components" in data and isinstance(data["components"], list):
        for item in data["components"]:
            if isinstance(item, dict) and item.get("name") in {"save-relay", "save_relay"}:
                target = item
                break

    tag = target.get("tag") or target.get("version") or target.get("ref")
    commit = (
        target.get("upstream_commit")
        or target.get("commit")
        or target.get("source_commit")
        or target.get("rev")
    )
    bfs = target.get("build_from_source")
    return {"tag": tag, "commit": commit, "build_from_source": bfs}


def _check_m18_save_relay_249(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    present_manifests: list[str] = []
    for rel in SAVE_RELAY_MANIFESTS:
        path = root / rel
        data = _read_json(path)
        if isinstance(data, dict):
            present_manifests.append(rel)
        else:
            findings.append(
                {
                    "issue": 249,
                    "check": "save_relay_manifest_missing_or_invalid",
                    "path": rel,
                    "message": f"Expected valid JSON object manifest at {rel} for 3-app topology (#1148).",
                }
            )

    upstream_text = _read_text(root / UPSTREAM_JSON)
    upstream_data = _read_json(root / UPSTREAM_JSON)
    upstream_pin = _extract_relay_pin(upstream_data)
    upstream_ok = (
        isinstance(upstream_data, dict)
        and (
            upstream_pin["tag"] == EXPECTED_TAG
            or EXPECTED_TAG in upstream_text
        )
        and (
            upstream_pin["commit"] == EXPECTED_UPSTREAM_COMMIT
            or EXPECTED_UPSTREAM_COMMIT in upstream_text
        )
    )
    if not upstream_ok:
        findings.append(
            {
                "issue": 1148,
                "check": "save_relay_upstream_pin_drift",
                "path": UPSTREAM_JSON,
                "message": (
                    f"{UPSTREAM_JSON} is missing or does not pin {EXPECTED_TAG} "
                    f"({EXPECTED_UPSTREAM_COMMIT})."
                ),
            }
        )

    lock_text = _read_text(root / COMPONENTS_LOCK_JSON)
    lock_data = _read_json(root / COMPONENTS_LOCK_JSON)
    lock_pin = _extract_relay_pin(lock_data)
    lock_has_bfs = (
        lock_pin["build_from_source"] is True
        or '"build_from_source": true' in lock_text
        or '"build_from_source":true' in lock_text
    )
    lock_ok = (
        isinstance(lock_data, dict)
        and (
            lock_pin["tag"] == EXPECTED_TAG
            or EXPECTED_TAG in lock_text
        )
        and (
            lock_pin["commit"] == EXPECTED_UPSTREAM_COMMIT
            or EXPECTED_UPSTREAM_COMMIT in lock_text
        )
        and lock_has_bfs
    )
    if not lock_ok:
        findings.append(
            {
                "issue": 1148,
                "check": "android_components_lock_drift",
                "path": COMPONENTS_LOCK_JSON,
                "message": (
                    f"{COMPONENTS_LOCK_JSON} is missing or does not pin {EXPECTED_TAG} "
                    f"({EXPECTED_UPSTREAM_COMMIT}) with build_from_source: true."
                ),
            }
        )

    licenses_text = _read_text(root / ANDROID_LICENSES_MD)
    stale_rc2 = "v1.0.0-rc.2" in licenses_text
    if stale_rc2:
        findings.append(
            {
                "issue": 1148,
                "check": "android_licenses_stale_rc2",
                "path": ANDROID_LICENSES_MD,
                "message": "android/LICENSES.md still references stale v1.0.0-rc.2 instead of v1.0.0-rc.3.",
            }
        )

    return {
        "id": "m18_save_relay_pins_and_manifests_249",
        "issues": [249, 1148],
        "present_manifests": present_manifests,
        "upstream_pin": upstream_pin,
        "upstream_ok": upstream_ok,
        "components_lock_pin": lock_pin,
        "components_lock_ok": lock_ok,
        "stale_rc2_in_licenses": stale_rc2,
        "findings": findings,
    }


def _check_android_token_provider_and_slots_250(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    manifest_path = root / ANDROID_MANIFEST_IN
    manifest_text = _read_text(manifest_path)
    authority_match = re.search(
        r'SharedTokenProvider[\s\S]{0,400}?android:authorities="([^"]+)"',
        manifest_text,
    )
    if not authority_match:
        authority_match = re.search(
            r'android:authorities="([^"]+)"[\s\S]{0,400}?SharedTokenProvider',
            manifest_text,
        )

    authority_value = authority_match.group(1) if authority_match else None
    authority_parameterized = bool(
        authority_value
        and any(marker in authority_value for marker in ("${", "@", "{"))
    )

    if not manifest_path.is_file() or not authority_parameterized:
        findings.append(
            {
                "issue": 250,
                "check": "android_token_provider_authority_not_parameterized",
                "path": ANDROID_MANIFEST_IN,
                "message": (
                    "SharedTokenProvider android:authorities is missing or static across U1/U2/U3 "
                    "(risks INSTALL_FAILED_CONFLICTING_PROVIDER on co-install)."
                ),
            }
        )

    jni_present = (root / SAVE_RELAY_JNI_C).is_file()
    if not jni_present:
        findings.append(
            {
                "issue": 250,
                "check": "android_save_relay_jni_missing",
                "path": SAVE_RELAY_JNI_C,
                "message": "Expected active JNI bridge at android/apk/native/save_relay_jni.c.",
            }
        )

    legacy_bridge_present = (root / LEGACY_BRIDGE_CPP).is_file()
    if legacy_bridge_present:
        findings.append(
            {
                "issue": 250,
                "check": "android_legacy_save_relay_bridge_present",
                "path": LEGACY_BRIDGE_CPP,
                "message": "Uncompiled legacy android/save_relay_bridge.cpp is still present (pending retirement per #917/#1148).",
            }
        )

    saves_text = _read_text(root / SAVES_RS)
    launch_text = _read_text(root / LAUNCH_RS)
    has_savedata_dirs = ("BB_SAVEDATA_DIRS" in saves_text) or ("BB_SAVEDATA_DIRS" in launch_text)
    if not has_savedata_dirs:
        findings.append(
            {
                "issue": 249,
                "check": "missing_bb_savedata_dirs_slot_sync",
                "path": f"{SAVES_RS}, {LAUNCH_RS}",
                "message": "BB_SAVEDATA_DIRS slot-aware relay directory resolution not found in saves.rs or launch.rs.",
            }
        )

    return {
        "id": "android_705_token_provider_and_slots_250",
        "issues": [250, 249],
        "shared_token_authority": authority_value,
        "authority_parameterized": authority_parameterized,
        "save_relay_jni_present": jni_present,
        "legacy_bridge_present": legacy_bridge_present,
        "has_bb_savedata_dirs": has_savedata_dirs,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved = root.resolve()
    checks = [
        _check_settings_json_921(resolved),
        _check_m18_save_relay_249(resolved),
        _check_android_token_provider_and_slots_250(resolved),
    ]
    all_findings: list[dict[str, Any]] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved),
        "issues": [921, 249, 250, 1148],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {c["id"]: c for c in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        "settings.json Atomic Consolidation & M18 Save Relay Audit (#921, #249, #250, #1148)",
        f"Root: {report['root']}",
        f"Status: {report['status']} ({report['finding_count']} finding(s))",
        "",
    ]
    for check_id, check in report["checks"].items():
        state = "OK" if not check["findings"] else f"FINDINGS ({len(check['findings'])})"
        lines.append(f"[{state}] {check_id}")
        for item in check["findings"]:
            lines.append(f"  - [#{item['issue']}] {item['check']} @ {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit settings.json consolidation (#921) and M18 Save Relay 3-app parity (#249, #250, #1148)."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to inspect.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when open findings remain.",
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
