# Teaching guide — What it does: Audits Apple Stage 8.06 GameController mapping, iOS touch auto-hide, and Stage 8.12 button-prompt family support (Refs #410, #441).
# How it fits: Read-only Wave Train 16 Wave 3 checker inspecting apple/, packaging/macos/bundle.sh, crates/runtime/src/pad*, and crates/core/src/.
# What to read next: tests/test_wave46_apple_gamecontroller_and_prompts.py, crates/runtime/src/pad/apple.rs, and apple/build_ios.sh.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

BUILD_IOS_SH = "apple/build_ios.sh"
MACOS_BUNDLE_SH = "packaging/macos/bundle.sh"
PAD_RS = "crates/runtime/src/pad.rs"
PAD_APPLE_RS = "crates/runtime/src/pad/apple.rs"

REQUIRED_GC_FAMILIES: tuple[str, ...] = (
    "GCXboxGamepad",
    "GCDualShockGamepad",
    "GCDualSenseGamepad",
)
SWITCH_TOKENS_RE = re.compile(r"Switch\s*Pro|Joy-?Con|Nintendo", re.IGNORECASE)
GAMECONTROLLER_LINK_RE = re.compile(r"-framework\s+GameController|\bimport\s+GameController\b")
GC_CONNECT_RE = re.compile(
    r"GCControllerDidConnect|GCControllerDidDisconnect|GCController\.controllers\s*\("
)
MANUAL_OVERRIDE_RE = re.compile(r"prompt[_-]?family|PromptFamily|button[_-]?prompts|PromptStyle", re.IGNORECASE)
APPLE_CFG_RE = re.compile(r'target_os\s*=\s*"(?:macos|ios)"')
X86_GATE_RE = re.compile(r'#\[cfg\([^]]*target_arch\s*=\s*"x86_64"[^]]*\)\]')
FORBIDDEN_ART_EXTS = (".dds", ".gnf", ".bntx")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _iter_apple_sources(root: Path) -> list[Path]:
    apple_dir = root / "apple"
    if not apple_dir.is_dir():
        return []
    out: list[Path] = []
    for p in sorted(apple_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix in {".swift", ".m", ".mm", ".c", ".cpp", ".h", ".hpp"}:
            if "vendor" in p.relative_to(root).parts:
                continue
            out.append(p)
    return out


def _check_gamecontroller_linkage(root: Path) -> dict[str, Any]:
    build_ios = root / BUILD_IOS_SH
    bundle_sh = root / MACOS_BUNDLE_SH
    apple_sources = _iter_apple_sources(root)

    build_ios_links = build_ios.is_file() and bool(GAMECONTROLLER_LINK_RE.search(_read_text(build_ios)))
    bundle_links = bundle_sh.is_file() and bool(GAMECONTROLLER_LINK_RE.search(_read_text(bundle_sh)))
    source_imports = [
        p.relative_to(root).as_posix()
        for p in apple_sources
        if GAMECONTROLLER_LINK_RE.search(_read_text(p))
    ]

    findings: list[dict[str, Any]] = []
    if build_ios.is_file() and not build_ios_links:
        findings.append(
            {
                "issue": 410,
                "check": "build_ios_missing_gamecontroller_link",
                "path": BUILD_IOS_SH,
                "symbol": "-framework GameController",
                "message": f"{BUILD_IOS_SH} does not link -framework GameController.",
            }
        )
    if bundle_sh.is_file() and not bundle_links:
        findings.append(
            {
                "issue": 410,
                "check": "macos_bundle_missing_gamecontroller_link",
                "path": MACOS_BUNDLE_SH,
                "symbol": "GameController",
                "message": f"{MACOS_BUNDLE_SH} does not reference/link GameController framework.",
            }
        )
    if apple_sources and not source_imports:
        findings.append(
            {
                "issue": 410,
                "check": "apple_sources_missing_gamecontroller_import",
                "path": "apple/",
                "symbol": "import GameController",
                "message": "No non-vendor Swift/ObjC/C source under apple/ imports GameController.",
            }
        )

    return {
        "id": "gamecontroller_linkage",
        "issues": [410],
        "build_ios_links": build_ios_links,
        "bundle_links": bundle_links,
        "source_imports": source_imports,
        "findings": findings,
    }


def _check_pad_apple_backend(root: Path) -> dict[str, Any]:
    pad_rs = root / PAD_RS
    pad_apple_rs = root / PAD_APPLE_RS

    pad_exists = pad_rs.is_file()
    pad_apple_exists = pad_apple_rs.is_file()
    pad_has_apple_cfg = False
    pad_has_x86_gate = False
    pad_uses_sdl3 = False

    if pad_rs.is_file():
        text = _read_text(pad_rs)
        pad_has_apple_cfg = bool(APPLE_CFG_RE.search(text)) or "mod apple" in text
        pad_has_x86_gate = bool(X86_GATE_RE.search(text))
        pad_uses_sdl3 = "sdl3" in text.lower() or "SDL" in text

    apple_rs_mentions_gc = False
    if pad_apple_rs.is_file():
        a_text = _read_text(pad_apple_rs)
        apple_rs_mentions_gc = "GameController" in a_text or "GCController" in a_text

    findings: list[dict[str, Any]] = []
    if pad_exists and pad_has_x86_gate and not pad_has_apple_cfg:
        findings.append(
            {
                "issue": 410,
                "check": "pad_x86_gated_without_apple_target",
                "path": PAD_RS,
                "symbol": "pad::apple",
                "message": f"{PAD_RS} is x86_64-gated without macos/ios controller backend wiring.",
            }
        )
    if not pad_apple_exists or not apple_rs_mentions_gc:
        findings.append(
            {
                "issue": 410,
                "check": "pad_apple_model_missing",
                "path": PAD_APPLE_RS,
                "symbol": "GCController",
                "message": f"{PAD_APPLE_RS} is missing or does not model GameController classes.",
            }
        )

    return {
        "id": "pad_apple_backend",
        "issues": [410],
        "pad_exists": pad_exists,
        "pad_apple_exists": pad_apple_exists,
        "pad_has_apple_cfg": pad_has_apple_cfg,
        "pad_has_x86_gate": pad_has_x86_gate,
        "pad_uses_sdl3": pad_uses_sdl3,
        "apple_rs_mentions_gc": apple_rs_mentions_gc,
        "findings": findings,
    }


def _check_ios_touch_and_nav(root: Path) -> dict[str, Any]:
    ios_app_dir = root / "apple/ios/App"
    swift_files = sorted(ios_app_dir.glob("*.swift")) if ios_app_dir.is_dir() else []

    connect_handlers: list[str] = []
    touch_overlay_refs: list[str] = []
    for p in swift_files:
        text = _read_text(p)
        rel = p.relative_to(root).as_posix()
        if GC_CONNECT_RE.search(text):
            connect_handlers.append(rel)
        if re.search(r"touch\s*overlay|virtual\s*pad|touchControls", text, re.IGNORECASE):
            touch_overlay_refs.append(rel)

    findings: list[dict[str, Any]] = []
    if swift_files and not connect_handlers:
        findings.append(
            {
                "issue": 410,
                "check": "ios_missing_gc_hotplug_listener",
                "path": "apple/ios/App/",
                "symbol": "GCControllerDidConnect / GCControllerDidDisconnect",
                "message": (
                    "apple/ios/App/*.swift has no GCControllerDidConnect / "
                    "GCControllerDidDisconnect / GCController.controllers() listener for touch auto-hide or controller-only nav."
                ),
            }
        )

    return {
        "id": "ios_touch_and_nav",
        "issues": [410],
        "swift_file_count": len(swift_files),
        "connect_handlers": connect_handlers,
        "touch_overlay_refs": touch_overlay_refs,
        "findings": findings,
    }


def _check_prompt_families_and_m9(root: Path) -> dict[str, Any]:
    pad_apple_rs = root / PAD_APPLE_RS
    core_src = root / "crates/core/src"

    apple_text = _read_text(pad_apple_rs) if pad_apple_rs.is_file() else ""
    missing_classes = [cls for cls in REQUIRED_GC_FAMILIES if cls not in apple_text]
    has_switch_family = bool(SWITCH_TOKENS_RE.search(apple_text))
    has_xbox_fallback = bool(re.search(r"Xbox|xbox", apple_text))

    manual_override_files: list[str] = []
    if core_src.is_dir():
        for p in sorted(core_src.rglob("*.rs")):
            if MANUAL_OVERRIDE_RE.search(_read_text(p)):
                manual_override_files.append(p.relative_to(root).as_posix())
    if pad_apple_rs.is_file() and MANUAL_OVERRIDE_RE.search(apple_text):
        manual_override_files.append(PAD_APPLE_RS)

    # M9: ensure no game icon sheets (.dds/.gnf/.bntx) are committed under apple/.
    forbidden_art: list[str] = []
    apple_dir = root / "apple"
    if apple_dir.is_dir():
        for p in sorted(apple_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in FORBIDDEN_ART_EXTS:
                forbidden_art.append(p.relative_to(root).as_posix())

    findings: list[dict[str, Any]] = []
    if missing_classes:
        findings.append(
            {
                "issue": 441,
                "check": "missing_gc_prompt_classes",
                "path": PAD_APPLE_RS,
                "symbol": ", ".join(missing_classes),
                "message": f"{PAD_APPLE_RS} is missing GameController family mapping(s): {', '.join(missing_classes)}.",
            }
        )
    if pad_apple_rs.is_file() and not has_switch_family:
        findings.append(
            {
                "issue": 441,
                "check": "missing_switch_prompt_family",
                "path": PAD_APPLE_RS,
                "symbol": "Switch Pro / Joy-Con",
                "message": f"{PAD_APPLE_RS} does not map Switch Pro / Joy-Con product categories.",
            }
        )
    if not manual_override_files:
        findings.append(
            {
                "issue": 441,
                "check": "missing_manual_prompt_override",
                "path": "crates/core/src/",
                "symbol": "PromptFamily / button_prompts",
                "message": "No manual prompt-family override symbol found in crates/core/src or pad/apple.rs.",
            }
        )
    if forbidden_art:
        findings.append(
            {
                "issue": 441,
                "check": "m9_game_art_in_apple_tree",
                "path": "apple/",
                "symbol": ", ".join(forbidden_art),
                "message": f"M9 violation: forbidden game-art asset(s) under apple/: {', '.join(forbidden_art)}.",
            }
        )

    return {
        "id": "prompt_families_and_m9",
        "issues": [441],
        "missing_classes": missing_classes,
        "has_switch_family": has_switch_family,
        "has_xbox_fallback": has_xbox_fallback,
        "manual_override_files": sorted(set(manual_override_files)),
        "forbidden_art_files": forbidden_art,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved = root.resolve()
    checks = [
        _check_gamecontroller_linkage(resolved),
        _check_pad_apple_backend(resolved),
        _check_ios_touch_and_nav(resolved),
        _check_prompt_families_and_m9(resolved),
    ]
    all_findings: list[dict[str, Any]] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved),
        "issues": [410, 441],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {c["id"]: c for c in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        "Apple GameController & Button-Prompt Audit (#410, #441)",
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
        description="Audit Apple Stage 8.06 GameController mapping, touch auto-hide, and Stage 8.12 prompt families."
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
