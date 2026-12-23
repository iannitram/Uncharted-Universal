# Teaching guide — What it does: Audits Wave 54 Wave 4 Apple Metal, SideStore iOS IPAs, GameController/button prompts, resumable first-boot download, and 3-app Mac save-relay contracts.
# How it fits: Pure stdlib read-only checker for issues #396, #408, #409, #410, #441, #523, and #252 in swarm/wave54-roadmap-build-train.
# What to read next: tests/test_wave54_apple_metal_sidestore_and_prompts.py and docs/wave54-apple-metal-release-and-campaign-soak-plan.md.
"""Wave 54 Wave 4 static checker for Apple Metal, SideStore, prompts, and save-relay."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 54
ISSUES = [396, 408, 409, 410, 441, 523, 252]
CHECKER_ISSUES = ISSUES

VALID_PROMPT_FAMILIES = frozenset({"xbox", "playstation", "nintendo", "keyboard"})
FIRSTBOOT_PROMPT = "Would you like to download the rest of the game files?"
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
XML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
PROHIBITION_WORD_RE = re.compile(
    r"\b(never|no|not|forbid|forbidden|ban|banned|disallow|reject|without|avoid|exclude)\b",
    re.IGNORECASE,
)
HARDCODED_BB_MAPPING_RE = re.compile(r"0x7020000000", re.IGNORECASE)
PARAM_KEYWORDS = (
    "guest_base",
    "guestaddressconfig",
    "mapping_config",
    "config",
    "param",
    "env",
)
SOURCE_SUFFIXES = frozenset({".rs", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".mm", ".swift"})
FORBIDDEN_ENTITLEMENTS = (
    "com.apple.developer.kernel.increased-memory-limit",
    "com.apple.developer.kernel.extended-virtual-addressing",
)
SAVE_RELAY_STALE_STUB = "save-relay is not in this build yet"
MACOS_MANIFEST_NAMES = ("uncharted-1.json", "uncharted-2.json", "uncharted-3.json")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def resolve_apple_button_prompt_family(
    controller_class: str,
    product_category: str = "",
    manual_override: str | None = None,
    last_input_was_keyboard_on_mac: bool = False,
) -> str:
    """Resolve the active button prompt family for Apple GameController / Mac keyboard input."""
    if manual_override is not None:
        normalized_override = manual_override.strip().lower()
        if normalized_override != "auto":
            if normalized_override not in VALID_PROMPT_FAMILIES:
                allowed = ", ".join(sorted(VALID_PROMPT_FAMILIES))
                raise ValueError(
                    f"Invalid manual_override {manual_override!r}; expected 'auto' or one of: {allowed}"
                )
            return normalized_override

    if last_input_was_keyboard_on_mac:
        return "keyboard"

    combined = f"{controller_class} {product_category}".lower()
    if any(
        token in combined
        for token in (
            "gcdualsensegamepad",
            "gcdualshockgamepad",
            "dualsense",
            "dualshock",
            "playstation",
        )
    ):
        return "playstation"

    if any(
        token in combined
        for token in ("switch pro", "joy-con", "joycon", "nintendo")
    ):
        return "nintendo"

    return "xbox"


def compute_resumable_download_plan(
    manifest_files: list[dict[str, Any]],
    disk_state: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute skip, reset, HTTP Range resume, and fresh download actions for iOS first boot."""
    complete_files: list[str] = []
    corrupt_reset_files: list[str] = []
    resume_range_requests: list[dict[str, Any]] = []
    fresh_files: list[str] = []
    total_bytes = 0
    remaining_bytes = 0

    for entry in manifest_files:
        path = entry.get("path")
        size = entry.get("size")
        sha256 = entry.get("sha256")

        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"Manifest entry has invalid path: {path!r}")
        if not _is_strict_int(size) or size < 0:
            raise ValueError(f"Manifest entry {path!r} has invalid size: {size!r}")
        if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
            raise ValueError(f"Manifest entry {path!r} has invalid sha256: {sha256!r}")

        total_bytes += size
        state = disk_state.get(path, {})
        verified_size = state.get("verified_size")
        verified_sha256 = state.get("verified_sha256")
        part_bytes = state.get("part_bytes", 0)

        if not _is_strict_int(part_bytes) or part_bytes < 0:
            raise ValueError(f"Disk state for {path!r} has invalid part_bytes: {part_bytes!r}")

        expected_sha = sha256.lower()
        actual_sha = verified_sha256.lower() if isinstance(verified_sha256, str) else None

        if verified_size == size and actual_sha == expected_sha:
            complete_files.append(path)
        elif verified_size is not None or verified_sha256 is not None or part_bytes > size:
            corrupt_reset_files.append(path)
            remaining_bytes += size
        elif 0 < part_bytes < size:
            rem = size - part_bytes
            resume_range_requests.append(
                {
                    "path": path,
                    "offset": part_bytes,
                    "range_header": f"bytes={part_bytes}-",
                    "remaining": rem,
                }
            )
            remaining_bytes += rem
        else:
            fresh_files.append(path)
            remaining_bytes += size

    return {
        "complete_files": complete_files,
        "corrupt_reset_files": corrupt_reset_files,
        "resume_range_requests": resume_range_requests,
        "fresh_files": fresh_files,
        "total_bytes": total_bytes,
        "remaining_bytes": remaining_bytes,
    }


def _finding(code: str, issue: int, path: str, message: str, severity: str = "error") -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def _iter_source_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES
    )


def check_stage_803_804_recomp_param_and_metal_probe(repo_root: Path) -> list[dict[str, Any]]:
    """Check Stage 8.03 guest-mapping parameterization, bbnet20 exclusion, and Metal probe."""
    findings: list[dict[str, Any]] = []
    recomp_dir = repo_root / "crates" / "recomp"
    apple_dir = repo_root / "apple"

    for src in _iter_source_files(recomp_dir):
        text = _read_text(src)
        rel = src.relative_to(repo_root).as_posix()
        if HARDCODED_BB_MAPPING_RE.search(text):
            low = text.lower()
            if not any(kw in low for kw in PARAM_KEYWORDS):
                findings.append(
                    _finding(
                        "HARDCODED_BLOODBORNE_0X7020000000_MAPPING",
                        396,
                        rel,
                        "Hardcoded Bloodborne 0x7020000000 mapping found without config parameterization.",
                    )
                )

    for base_dir in (recomp_dir, apple_dir):
        for src in _iter_source_files(base_dir):
            text = _read_text(src)
            rel = src.relative_to(repo_root).as_posix()
            for lineno, line in enumerate(text.splitlines(), start=1):
                if "bbnet20" in line.lower() and not PROHIBITION_WORD_RE.search(line):
                    findings.append(
                        _finding(
                            "FORBIDDEN_BBNET20_ADOPTION",
                            396,
                            f"{rel}:{lineno}",
                            "Forbidden non-GPL-2.0 bbnet20 reference detected without explicit prohibition context.",
                        )
                    )
                    break

    metal_probe_file = apple_dir / "metal_probe.mm"
    metal_dir = apple_dir / "metal"
    metal_sources: list[Path] = []
    if metal_probe_file.is_file():
        metal_sources.append(metal_probe_file)
    if metal_dir.is_dir():
        metal_sources.extend(_iter_source_files(metal_dir))

    if metal_sources:
        combined = "\n".join(_read_text(p) for p in metal_sources).lower()
        has_checksum = any(tok in combined for tok in ("checksum", "sha256", "crc32", "hash"))
        has_offscreen = any(tok in combined for tok in ("offscreen", "triangle", "mtltexture"))
        if not (has_checksum and has_offscreen):
            findings.append(
                _finding(
                    "APPLE_METAL_SYNTHETIC_PROBE_MISSING",
                    408,
                    "apple/metal_probe.mm",
                    "Metal probe sources lack synthetic offscreen triangle/texture + checksum verification.",
                )
            )

    return findings


def check_stage_805_macos_release_and_three_thin_sidestore_ipas(repo_root: Path) -> list[dict[str, Any]]:
    """Check macOS CI manifest support, stale 1.x bundle comments, and iOS free-ID entitlements."""
    findings: list[dict[str, Any]] = []

    manifest_script = repo_root / "tools" / "write_ci_manifest.py"
    if manifest_script.is_file():
        low = _read_text(manifest_script).lower()
        if not ("macos" in low and "linux" in low and "windows" in low):
            findings.append(
                _finding(
                    "MACOS_RELEASE_MANIFEST_OR_BUNDLE_STALE_1X",
                    409,
                    "tools/write_ci_manifest.py",
                    "CI manifest writer does not include macos alongside linux and windows.",
                )
            )

    bundle_sh = repo_root / "packaging" / "macos" / "bundle.sh"
    if bundle_sh.is_file():
        low = _read_text(bundle_sh).lower()
        if "mac app is 1.x" in low or "probe on macos until 3.16" in low:
            findings.append(
                _finding(
                    "MACOS_RELEASE_MANIFEST_OR_BUNDLE_STALE_1X",
                    409,
                    "packaging/macos/bundle.sh",
                    "bundle.sh still contains stale 1.x / 3.16 probe comments.",
                )
            )

    entitlements = repo_root / "apple" / "ios" / "Entitlements.plist"
    if entitlements.is_file():
        stripped = XML_COMMENT_RE.sub("", _read_text(entitlements))
        for ent in FORBIDDEN_ENTITLEMENTS:
            if ent in stripped:
                findings.append(
                    _finding(
                        "IOS_FREE_APPLE_ID_FORBIDDEN_ENTITLEMENT",
                        409,
                        "apple/ios/Entitlements.plist",
                        f"Entitlement {ent} is incompatible with free Apple ID SideStore signing.",
                    )
                )
                break

    return findings


def check_stage_806_812_gamecontroller_touch_hide_and_prompts(repo_root: Path) -> list[dict[str, Any]]:
    """Check iOS GameController mapping and touch-overlay auto-hide presence."""
    findings: list[dict[str, Any]] = []
    candidates = [
        repo_root / "apple" / "ios" / "ControllerBridge.swift",
        repo_root / "apple" / "ios" / "TouchOverlay.swift",
    ]
    existing = [p for p in candidates if p.is_file()]
    if not existing:
        return findings

    combined = "\n".join(_read_text(p) for p in existing)
    has_controller = "GCController" in combined or "GameController" in combined
    has_touch_hide = "isHidden" in combined or "touch_hidden" in combined
    if not (has_controller and has_touch_hide):
        findings.append(
            _finding(
                "APPLE_GAMECONTROLLER_OR_TOUCH_HIDE_MISSING",
                410,
                "apple/ios/ControllerBridge.swift",
                "Apple controller/touch files must reference GameController/GCController and touch auto-hide.",
            )
        )
    return findings


def check_stage_813_903_ios_firstboot_and_mac_3app_save_relay(repo_root: Path) -> list[dict[str, Any]]:
    """Check iOS resumable first-boot prompt/Range resume and Mac 3-app save-relay wiring."""
    findings: list[dict[str, Any]] = []

    firstboot = repo_root / "apple" / "ios" / "FirstBootDownload.swift"
    if firstboot.is_file():
        text = _read_text(firstboot)
        has_prompt = FIRSTBOOT_PROMPT in text
        has_range = "Range" in text or "bytes=" in text
        has_part = ".part" in text or "part_bytes" in text
        has_sha = "sha256" in text.lower()
        if not (has_prompt and has_range and has_part and has_sha):
            findings.append(
                _finding(
                    "IOS_FIRSTBOOT_PROMPT_OR_RANGE_RESUME_MISSING",
                    523,
                    "apple/ios/FirstBootDownload.swift",
                    "FirstBootDownload.swift must include exact prompt, HTTP Range, .part resume, and SHA-256 verification.",
                )
            )

    relay_rs = repo_root / "crates" / "core" / "src" / "relay.rs"
    if relay_rs.is_file():
        if SAVE_RELAY_STALE_STUB in _read_text(relay_rs).lower():
            findings.append(
                _finding(
                    "MACOS_SAVE_RELAY_LOCAL_STUB_OR_3APP_MISSING",
                    252,
                    "crates/core/src/relay.rs",
                    "LocalRelay still contains retired 'save-relay is not in this build yet' stub.",
                )
            )

    bundle_sh = repo_root / "packaging" / "macos" / "bundle.sh"
    if bundle_sh.is_file():
        text = _read_text(bundle_sh)
        has_3_manifests = all(name in text for name in MACOS_MANIFEST_NAMES)
        has_licenses = "Contents/Resources/licenses" in text
        if not (has_3_manifests and has_licenses):
            findings.append(
                _finding(
                    "MACOS_SAVE_RELAY_LOCAL_STUB_OR_3APP_MISSING",
                    252,
                    "packaging/macos/bundle.sh",
                    "bundle.sh must package uncharted-1..3.json manifests and Contents/Resources/licenses notice.",
                )
            )

    return findings


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 54 Wave 4 checks against repo_root and return a structured report."""
    root = Path(repo_root).resolve()
    findings: list[dict[str, Any]] = []
    findings.extend(check_stage_803_804_recomp_param_and_metal_probe(root))
    findings.extend(check_stage_805_macos_release_and_three_thin_sidestore_ipas(root))
    findings.extend(check_stage_806_812_gamecontroller_touch_hide_and_prompts(root))
    findings.extend(check_stage_813_903_ios_firstboot_and_mac_3app_save_relay(root))

    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(root),
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _format_text_report(report: dict[str, Any]) -> str:
    status = "OK" if report["ok"] else "FINDINGS"
    lines = [
        f"wave54-apple-metal-sidestore-and-prompts: {status} "
        f"(findings={report['finding_count']}, repo={report['repo_root']})"
    ]
    for item in report["findings"]:
        lines.append(
            f"  [{item['code']}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Wave 54 Wave 4 Apple Metal, SideStore, prompt, and save-relay contracts."
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the repository root to audit (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.repo_root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text_report(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
