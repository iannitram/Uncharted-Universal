# Teaching guide — What it does: Audits Apple Stage 8.04 Metal renderer (#408), Stage 8.05 Mac/iOS release (#409), Stage 9.03 Mac Save Relay (#252), and Stage 8.13 iOS resumable first-boot (#523).
# How it fits: Read-only Wave Train 17 Wave 3 checker verifying provenance, packaging pins, zero GPL-3.0 bbnet20, and zero bundled game assets.
# What to read next: tests/test_wave47_apple_metal_and_ios_firstboot.py, packaging/save-relay/upstream.json, and apple/export_ipas.sh.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SAVE_RELAY_UPSTREAM = "packaging/save-relay/upstream.json"
SAVE_RELAY_MANIFESTS: tuple[str, ...] = (
    "packaging/save-relay/uncharted-1.json",
    "packaging/save-relay/uncharted-2.json",
    "packaging/save-relay/uncharted-3.json",
)
MACOS_BUNDLE_SH = "packaging/macos/bundle.sh"
WRITE_CI_MANIFEST_PY = "tools/write_ci_manifest.py"
EXPORT_IPAS_SH = "apple/export_ipas.sh"
EXPECTED_SAVE_RELAY_PIN = "v1.0.0-rc.3"
EXPECTED_EXPORT_DIR = "Dropbox/_transfers/Uncharted-Universal/ios"
FIRSTBOOT_PROMPT = "Would you like to download the rest of the game files?"

FORBIDDEN_LICENSE_TOKENS: tuple[str, ...] = ("bbnet20", "GPL-3.0", "GPL-3")
FORBIDDEN_GAME_SUFFIXES: tuple[str, ...] = (".pkg", ".gp4", ".prx")
FORBIDDEN_GAME_NAMES: tuple[str, ...] = ("eboot.bin",)

TEXT_SUFFIXES: tuple[str, ...] = (
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".m",
    ".mm",
    ".swift",
    ".rs",
    ".sh",
    ".py",
    ".md",
    ".txt",
    ".json",
    ".plist",
    ".in",
)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _iter_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.rglob("*") if p.is_file())


def _check_metal_804(root: Path) -> dict[str, Any]:
    apple_dir = root / "apple"
    forbidden_hits: list[dict[str, str]] = []
    has_metal_reference = False

    for path in _iter_files(apple_dir):
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = _read_text(path)
        rel = path.relative_to(root).as_posix()
        lower = text.lower()
        if "metal" in lower or "renderer_metal" in lower:
            has_metal_reference = True
        for token in FORBIDDEN_LICENSE_TOKENS:
            if token in text:
                forbidden_hits.append({"path": rel, "token": token})

    findings: list[dict[str, Any]] = []
    if forbidden_hits:
        for hit in forbidden_hits:
            findings.append(
                {
                    "issue": 408,
                    "check": "forbidden_gpl3_or_bbnet20",
                    "path": hit["path"],
                    "symbol": hit["token"],
                    "message": f"Forbidden token '{hit['token']}' found under apple/.",
                }
            )
    if not has_metal_reference:
        findings.append(
            {
                "issue": 408,
                "check": "missing_metal_renderer_reference",
                "path": "apple/",
                "symbol": "metal",
                "message": "No Metal renderer/probe reference found under apple/.",
            }
        )

    return {
        "id": "metal_804",
        "issues": [408],
        "has_metal_reference": has_metal_reference,
        "forbidden_hits": forbidden_hits,
        "findings": findings,
    }


def _check_apple_release_805(root: Path) -> dict[str, Any]:
    bundle_sh = _read_text(root / MACOS_BUNDLE_SH)
    manifest_py = _read_text(root / WRITE_CI_MANIFEST_PY)
    export_sh = _read_text(root / EXPORT_IPAS_SH)

    has_bundle_sh = bool(bundle_sh)
    manifest_has_macos = bool(manifest_py) and ("macos" in manifest_py.lower())
    export_has_target = bool(export_sh) and (EXPECTED_EXPORT_DIR in export_sh)

    findings: list[dict[str, Any]] = []
    if not has_bundle_sh:
        findings.append(
            {
                "issue": 409,
                "check": "missing_macos_bundle_script",
                "path": MACOS_BUNDLE_SH,
                "symbol": "bundle.sh",
                "message": f"Missing macOS bundling script {MACOS_BUNDLE_SH}.",
            }
        )
    if not manifest_has_macos:
        findings.append(
            {
                "issue": 409,
                "check": "ci_manifest_missing_macos",
                "path": WRITE_CI_MANIFEST_PY,
                "symbol": "macos",
                "message": f"{WRITE_CI_MANIFEST_PY} missing or lacks 'macos' platform entry.",
            }
        )
    if not export_has_target:
        findings.append(
            {
                "issue": 409,
                "check": "export_ipas_missing_dropbox_target",
                "path": EXPORT_IPAS_SH,
                "symbol": EXPECTED_EXPORT_DIR,
                "message": f"{EXPORT_IPAS_SH} missing or lacks '{EXPECTED_EXPORT_DIR}' target.",
            }
        )

    return {
        "id": "apple_release_805",
        "issues": [409],
        "has_bundle_sh": has_bundle_sh,
        "manifest_has_macos": manifest_has_macos,
        "export_has_target": export_has_target,
        "findings": findings,
    }


def _check_mac_save_relay_903(root: Path) -> dict[str, Any]:
    missing_manifests = [rel for rel in SAVE_RELAY_MANIFESTS if not (root / rel).is_file()]
    upstream_text = _read_text(root / SAVE_RELAY_UPSTREAM)
    has_rc3_pin = EXPECTED_SAVE_RELAY_PIN in upstream_text
    bundle_text = _read_text(root / MACOS_BUNDLE_SH)
    has_licenses_wiring = "Contents/Resources/licenses" in bundle_text or "licenses" in bundle_text.lower()

    findings: list[dict[str, Any]] = []
    if missing_manifests:
        findings.append(
            {
                "issue": 252,
                "check": "missing_save_relay_game_manifests",
                "path": "packaging/save-relay/",
                "symbol": ", ".join(missing_manifests),
                "message": f"Missing per-game Save Relay manifest(s): {', '.join(missing_manifests)}.",
            }
        )
    if not has_rc3_pin:
        findings.append(
            {
                "issue": 252,
                "check": "save_relay_pin_mismatch",
                "path": SAVE_RELAY_UPSTREAM,
                "symbol": EXPECTED_SAVE_RELAY_PIN,
                "message": f"{SAVE_RELAY_UPSTREAM} missing or not pinned to {EXPECTED_SAVE_RELAY_PIN}.",
            }
        )
    if not has_licenses_wiring:
        findings.append(
            {
                "issue": 252,
                "check": "macos_bundle_missing_licenses_wiring",
                "path": MACOS_BUNDLE_SH,
                "symbol": "Contents/Resources/licenses",
                "message": f"{MACOS_BUNDLE_SH} does not wire Contents/Resources/licenses/.",
            }
        )

    return {
        "id": "mac_save_relay_903",
        "issues": [252],
        "missing_manifests": missing_manifests,
        "has_rc3_pin": has_rc3_pin,
        "has_licenses_wiring": has_licenses_wiring,
        "findings": findings,
    }


def _check_ios_firstboot_813(root: Path) -> dict[str, Any]:
    ios_app_dir = root / "apple" / "ios" / "App"
    ios_texts: list[str] = []
    for path in _iter_files(ios_app_dir):
        if path.suffix.lower() in (".swift", ".m", ".mm", ".h", ".plist", ".json"):
            ios_texts.append(_read_text(path))
    combined = "\n".join(ios_texts)

    has_prompt = FIRSTBOOT_PROMPT in combined
    lower_combined = combined.lower()
    has_resume = (".part" in combined or "Range" in combined) and (
        "sha256" in lower_combined or "sha-256" in lower_combined
    )

    game_payloads: list[str] = []
    for path in _iter_files(root / "apple"):
        rel = path.relative_to(root).as_posix()
        name_lower = path.name.lower()
        if name_lower in FORBIDDEN_GAME_NAMES or path.suffix.lower() in FORBIDDEN_GAME_SUFFIXES:
            game_payloads.append(rel)

    findings: list[dict[str, Any]] = []
    if not has_prompt:
        findings.append(
            {
                "issue": 523,
                "check": "ios_missing_firstboot_prompt",
                "path": "apple/ios/App/",
                "symbol": FIRSTBOOT_PROMPT,
                "message": f"iOS app sources missing first-boot prompt '{FIRSTBOOT_PROMPT}'.",
            }
        )
    if not has_resume:
        findings.append(
            {
                "issue": 523,
                "check": "ios_missing_resumable_download",
                "path": "apple/ios/App/",
                "symbol": ".part/Range/SHA-256",
                "message": "iOS app sources missing resumable .part/Range + SHA-256 download wiring.",
            }
        )
    if game_payloads:
        findings.append(
            {
                "issue": 523,
                "check": "apple_contains_game_payload",
                "path": "apple/",
                "symbol": ", ".join(game_payloads),
                "message": f"Forbidden game payload(s) found under apple/: {', '.join(game_payloads)}.",
            }
        )

    return {
        "id": "ios_firstboot_813",
        "issues": [523],
        "has_prompt": has_prompt,
        "has_resume": has_resume,
        "game_payloads": game_payloads,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved = root.resolve()
    checks = [
        _check_metal_804(resolved),
        _check_apple_release_805(resolved),
        _check_mac_save_relay_903(resolved),
        _check_ios_firstboot_813(resolved),
    ]
    all_findings: list[dict[str, Any]] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved),
        "issues": [408, 409, 252, 523],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {c["id"]: c for c in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        "Apple Metal, Mac/iOS Release, Save Relay & First-Boot Audit (#408, #409, #252, #523)",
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
        description="Audit Apple Stage 8.04 Metal, 8.05 Mac/iOS release, 9.03 Save Relay, and 8.13 iOS first-boot."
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
