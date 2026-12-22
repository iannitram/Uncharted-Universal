# Teaching guide — What it does: Static audit checker for Wave 58 Apple Stage 8.03 recomp, 8.04 Metal renderer, 8.05 Mac release/iOS SideStore, 8.06 GameController, 8.12 button prompts, 8.13 iOS resumable first-boot, and 9.03 Mac Save Relay 3-app bundles.
# How it fits: Runs in non-strict JSON report mode by default for ci_unittest.py compatibility and exits non-zero under --strict when any Wave 58 Wave 3 finding is present.
# What to read next: tests/test_wave58_apple_metal_sidestore_prompts_and_relay.py and docs/wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md.
#
# License: GPL-2.0-only

"""Wave 58 Wave 3 static checker for issues #396, #408, #409, #410, #441, #523, #252."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 58
CHECKER_NAME = "check_wave58_apple_metal_sidestore_prompts_and_relay"
ISSUES = [396, 408, 409, 410, 441, 523, 252]
CHECKER_ISSUES = ISSUES

_FORBIDDEN_GPL_V3 = "GPL-" + "3.0"
_HARDCODED_BB_BASE = "0x702" + "0000000"


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _read_tree_text(root: Path, rel_dir: str, suffixes: tuple[str, ...] = (".rs", ".c", ".h", ".m", ".mm", ".swift", ".sh", ".md", ".plist", ".json")) -> str:
    base = root / rel_dir
    if not base.is_dir():
        return ""
    chunks: List[str] = []
    for p in sorted(base.rglob("*")):
        if p.is_file() and p.suffix in suffixes:
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(chunks)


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


def _check_396_apple_803_recomp_per_game_lib(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    recomp_tree = _read_tree_text(root, "crates/recomp", (".rs", ".c", ".h", ".md", ".toml"))
    runtime_tree = _read_tree_text(root, "crates/runtime", (".rs", ".c", ".h"))
    apple_tree = _read_tree_text(root, "apple", (".rs", ".c", ".h", ".sh", ".md"))
    combined = "\n".join([recomp_tree, apple_tree])

    if _HARDCODED_BB_BASE in combined or _HARDCODED_BB_BASE in runtime_tree:
        findings.append(
            _make_finding(
                "RECOMP803_HARDCODED_GUEST_BASE",
                396,
                "Hardcoded Bloodborne guest base address detected; guest base must be parameterized.",
                path="crates/recomp",
            )
        )

    if "bbnet20" in combined.lower() or _FORBIDDEN_GPL_V3 in combined:
        findings.append(
            _make_finding(
                "RECOMP803_FORBIDDEN_GPLV3_OR_BBNET20",
                396,
                "Forbidden bbnet20 or incompatible license adoption detected in Apple recomp surface.",
                path="crates/recomp",
            )
        )

    has_out_of_tree = bool(re.search(r"outside.*repo|out_of_tree|out-of-tree|BB_RECOMP_LIB", combined, re.IGNORECASE))
    has_c_abi = 'extern "C"' in combined
    has_synthetic = bool(re.search(r"synthetic", combined, re.IGNORECASE))
    if not (has_out_of_tree and has_c_abi and has_synthetic):
        findings.append(
            _make_finding(
                "RECOMP803_MISSING_OUT_OF_TREE_OR_C_ABI",
                396,
                "Apple 8.03 recomp must build per-game arm64 lib outside repo clone with C ABI and synthetic CI tests.",
                path="crates/recomp",
                details={
                    "has_out_of_tree": has_out_of_tree,
                    "has_c_abi": has_c_abi,
                    "has_synthetic": has_synthetic,
                },
            )
        )

    return findings


def _check_408_apple_804_metal_renderer(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    apple_tree = _read_tree_text(root, "apple", (".swift", ".m", ".mm", ".c", ".h", ".md", ".txt", ".json"))
    docs_apple = _read_tree_text(root, "docs/apple", (".md", ".txt", ".json"))
    combined = apple_tree + "\n" + docs_apple

    has_c_abi = ("M20" in combined) and ('extern "C"' in combined or "c_abi" in combined.lower() or "C ABI" in combined)
    has_probe = ("triangle" in combined.lower()) and ("checksum" in combined.lower())
    if not (has_c_abi and has_probe):
        findings.append(
            _make_finding(
                "METAL804_MISSING_PROBE_OR_C_ABI",
                408,
                "Apple 8.04 Metal renderer missing M20 C ABI boundary or synthetic offscreen triangle + texture checksum probe.",
                path="apple",
                details={"has_c_abi": has_c_abi, "has_probe": has_probe},
            )
        )

    if "gpu/bbnet20" in combined or "bbnet20" in apple_tree.lower():
        findings.append(
            _make_finding(
                "METAL804_BBNET20_LINKAGE",
                408,
                "Metal renderer must have zero gpu/bbnet20 linkage.",
                path="apple",
            )
        )

    has_spdx = ("GPL-2.0" in combined) and ("allowlist" in combined.lower())
    if not has_spdx:
        findings.append(
            _make_finding(
                "METAL804_MISSING_SPDX_NOTICE",
                408,
                "Apple 8.04 Metal renderer missing allowlist revision and SPDX GPL-2.0 notice record.",
                path="docs/apple",
            )
        )

    return findings


def _check_409_apple_805_mac_release_and_ios_sidestore(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    manifest_py = _read_text(root / "tools/write_ci_manifest.py")
    bundle_sh = _read_text(root / "packaging/macos/bundle.sh")
    info_plist = _read_text(root / "packaging/macos/Info.plist")
    apple_tree = _read_tree_text(root, "apple", (".plist", ".entitlements", ".json", ".sh", ".md"))

    if not all(plat in manifest_py for plat in ("linux", "windows", "macos")):
        findings.append(
            _make_finding(
                "APPLE805_MANIFEST_MISSING_MACOS",
                409,
                "tools/write_ci_manifest.py must publish macos alongside linux and windows.",
                path="tools/write_ci_manifest.py",
            )
        )

    combined_mac = bundle_sh + "\n" + info_plist + "\n" + apple_tree
    if re.search(r"Mac app is 1\.x", combined_mac, re.IGNORECASE):
        findings.append(
            _make_finding(
                "APPLE805_STALE_MAC_PROBE_TEXT",
                409,
                'Stale "Mac app is 1.x" probe-only text found in macOS/Apple packaging.',
                path="packaging/macos/bundle.sh",
            )
        )

    for ent in ("increased-memory-limit", "extended-virtual-addressing"):
        if ent in apple_tree:
            findings.append(
                _make_finding(
                    "APPLE805_PAID_IOS_ENTITLEMENT",
                    409,
                    f"Paid iOS entitlement {ent} must not be required for free-Apple-ID SideStore sideloading.",
                    path="apple",
                    details={"entitlement": ent},
                )
            )
            break

    has_three_ipas = all(g in apple_tree for g in ("u1", "u2", "u3")) and ("sidestore" in apple_tree.lower())
    if not has_three_ipas:
        findings.append(
            _make_finding(
                "APPLE805_MISSING_THREE_THIN_IPAS",
                409,
                "iOS SideStore metadata must cover all 3 thin per-game unsigned .ipa bundles (u1, u2, u3).",
                path="apple",
            )
        )

    return findings


def _check_410_apple_806_gamecontroller_mapping(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    pad_rs = _read_text(root / "crates/runtime/src/pad.rs")
    pad_apple_rs = _read_text(root / "crates/runtime/src/pad/apple.rs")
    apple_tree = _read_tree_text(root, "apple", (".swift", ".m", ".mm", ".rs", ".md"))
    combined = "\n".join([pad_rs, pad_apple_rs, apple_tree])

    profiles = ("Xbox", "PlayStation", "Switch Pro", "Joy-Con", "MFi", "extendedGamepad")
    missing_profiles = [p for p in profiles if p.lower() not in combined.lower()]
    if missing_profiles:
        findings.append(
            _make_finding(
                "APPLE806_MISSING_CONTROLLER_PROFILES",
                410,
                "Apple GameController mapping missing one or more required controller profiles.",
                path="crates/runtime/src/pad/apple.rs",
                details={"missing_profiles": missing_profiles},
            )
        )

    has_hotplug = bool(re.search(r"hot[_-]?plug|GCControllerDidConnect", combined, re.IGNORECASE))
    has_autohide = bool(re.search(r"auto[_-]?hide|hideTouch|isHidden", combined, re.IGNORECASE))
    if not (has_hotplug and has_autohide):
        findings.append(
            _make_finding(
                "APPLE806_MISSING_HOTPLUG_OR_AUTOHIDE",
                410,
                "Missing mid-game hot-plug handling or touch-overlay auto-hide when a controller is connected.",
                path="apple",
                details={"has_hotplug": has_hotplug, "has_autohide": has_autohide},
            )
        )

    return findings


def _check_441_apple_812_button_prompts(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    apple_tree = _read_tree_text(root, "apple", (".swift", ".m", ".mm", ".rs", ".md"))
    pad_apple_rs = _read_text(root / "crates/runtime/src/pad/apple.rs")
    combined = apple_tree + "\n" + pad_apple_rs

    families = ("GCXboxGamepad", "GCDualShockGamepad", "GCDualSenseGamepad", "Switch Pro", "Joy-Con")
    missing_families = [f for f in families if f.lower() not in combined.lower()]
    if missing_families:
        findings.append(
            _make_finding(
                "APPLE812_MISSING_PROMPT_FAMILIES",
                441,
                "Button prompt auto-switcher missing one or more GameController families.",
                path="apple",
                details={"missing_families": missing_families},
            )
        )

    has_override = "button_prompts" in combined
    has_cache_hook = bool(re.search(r"texture[_-]?cache|redraw", combined, re.IGNORECASE))
    if not (has_override and has_cache_hook):
        findings.append(
            _make_finding(
                "APPLE812_MISSING_OVERRIDE_OR_CACHE_HOOK",
                441,
                "Missing manual button_prompts override or Metal prompt texture-cache redraw hook.",
                path="apple",
                details={"has_override": has_override, "has_cache_hook": has_cache_hook},
            )
        )

    return findings


def _check_523_apple_813_ios_firstboot_relay_download(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    apple_tree = _read_tree_text(root, "apple", (".swift", ".m", ".mm", ".c", ".h", ".rs", ".md"))

    prompt = "Would you like to download the rest of the game files?"
    if prompt not in apple_tree:
        findings.append(
            _make_finding(
                "IOS813_MISSING_FIRSTBOOT_PROMPT",
                523,
                "iOS first-boot missing-files prompt text not found under apple/.",
                path="apple",
            )
        )

    has_pkce = ("PKCE" in apple_tree) and ("Keychain" in apple_tree) and ("Dropbox" in apple_tree)
    if not has_pkce:
        findings.append(
            _make_finding(
                "IOS813_MISSING_PKCE_KEYCHAIN_REUSE",
                523,
                "iOS first-boot downloader must reuse shared save-relay Dropbox PKCE/Keychain token.",
                path="apple",
            )
        )

    has_resumable = ("Range" in apple_tree) and (".part" in apple_tree) and (
        "sha256" in apple_tree.lower() or "SHA-256" in apple_tree
    )
    if not has_resumable:
        findings.append(
            _make_finding(
                "IOS813_MISSING_RESUMABLE_SHA256",
                523,
                "iOS first-boot downloader missing HTTP Range .part resume or SHA-256 manifest verification.",
                path="apple",
            )
        )

    return findings


def _check_252_mac_903_save_relay_3app_bundles(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    bundle_sh = _read_text(root / "packaging/macos/bundle.sh")
    rust_faces_sh = _read_text(root / "packaging/rust_faces.sh")
    relay_dir = root / "packaging/save-relay"
    relay_jsons = [_read_text(relay_dir / f"uncharted-{i}.json") for i in (1, 2, 3)]
    combined_pkg = "\n".join([bundle_sh, rust_faces_sh, *relay_jsons])

    has_lock = ("iannitram/save-relay" in combined_pkg) and ("v1.0.0-rc.3" in combined_pkg) and (
        "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50" in combined_pkg
    )
    if not has_lock:
        findings.append(
            _make_finding(
                "MAC903_MISSING_RELAY_LOCK",
                252,
                "Missing iannitram/save-relay v1.0.0-rc.3 (a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50) lock pin.",
                path="packaging/save-relay",
            )
        )

    has_license_keychain = ("Contents/Resources/licenses/" in combined_pkg) and ("Keychain" in combined_pkg)
    if not has_license_keychain:
        findings.append(
            _make_finding(
                "MAC903_MISSING_LICENSE_OR_KEYCHAIN",
                252,
                "Mac Save Relay bundle missing Contents/Resources/licenses/ notice or Keychain credential storage.",
                path="packaging/macos/bundle.sh",
            )
        )

    if "save-relay is not in this build yet" in combined_pkg:
        findings.append(
            _make_finding(
                "MAC903_STUB_LOCAL_RELAY",
                252,
                'Release bundle must not contain LocalRelay "save-relay is not in this build yet" stub.',
                path="packaging/macos/bundle.sh",
            )
        )

    missing_jsons = [f"uncharted-{i}.json" for i, txt in enumerate(relay_jsons, start=1) if not txt.strip()]
    if missing_jsons:
        findings.append(
            _make_finding(
                "MAC903_MISSING_THREE_APP_BUNDLES",
                252,
                "Mac Save Relay must ship 3 separate per-game .app bundle configs per #1148 amendment.",
                path="packaging/save-relay",
                details={"missing_configs": missing_jsons},
            )
        )

    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root)
    findings: List[Dict[str, Any]] = []
    findings.extend(_check_396_apple_803_recomp_per_game_lib(root))
    findings.extend(_check_408_apple_804_metal_renderer(root))
    findings.extend(_check_409_apple_805_mac_release_and_ios_sidestore(root))
    findings.extend(_check_410_apple_806_gamecontroller_mapping(root))
    findings.extend(_check_441_apple_812_button_prompts(root))
    findings.extend(_check_523_apple_813_ios_firstboot_relay_download(root))
    findings.extend(_check_252_mac_903_save_relay_3app_bundles(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": ISSUES,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the repository root to audit (default: current directory).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any audit finding is reported.",
    )
    args = parser.parse_args(argv)
    report = run_audit(Path(args.repo_root))
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.strict and report["findings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
