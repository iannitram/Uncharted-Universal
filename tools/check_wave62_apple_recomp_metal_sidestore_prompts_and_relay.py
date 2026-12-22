# Teaching guide — What it does: Read-only auditor for Wave 62 Wave 3 Apple issues (#396, #408, #409, #410, #441, #523, #252).
# How it fits: Verifies arm64 AOT recompiler hygiene, Metal M20 ABI, macOS/SideStore packaging, GameController, prompts, first-boot download, and save-relay.
# What to read next: tests/test_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py and docs/wave62-at3-autotune-m21-settings-and-apple-metal-sidestore-plan.md.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Callable, Iterable, Sequence

ISSUES: tuple[int, ...] = (396, 408, 409, 410, 441, 523, 252)

TITLE_ID_RE = re.compile("CU" + "SA" + r"\d{5}")
LEGACY_DUMP_ROOT_RE = re.compile("dvdroot_" + "ps4", re.IGNORECASE)
FORBIDDEN_LICENSE_RE = re.compile(
    r"(?:" + "GPL-" + "3.0" + "|" + "GPL" + "v3" + "|" + "AG" + "PL" + r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    code: str
    path: str
    message: str


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _strip_rust_or_cpp_comments_and_strings(text: str) -> str:
    """Return text with comments and string/char literals blanked, keeping Rust lifetimes intact."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                out.append("\n" if text[i] == "\n" else " ")
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            if i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    out.append(" " * (j - i + 1))
                    i = j + 1
                    continue
            elif i + 2 < n and text[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            out.append("'")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_brace_body(text: str, start_brace_idx: int) -> str | None:
    """Extract content inside balanced { ... } using a Rust-lifetime-safe scanner."""
    cleaned = _strip_rust_or_cpp_comments_and_strings(text)
    if start_brace_idx < 0 or start_brace_idx >= len(cleaned) or cleaned[start_brace_idx] != "{":
        return None
    depth = 0
    for idx in range(start_brace_idx, len(cleaned)):
        if cleaned[idx] == "{":
            depth += 1
        elif cleaned[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace_idx : idx + 1]
    return None


def _first_existing(repo_root: Path, rel_paths: Sequence[str]) -> Path | None:
    for rel in rel_paths:
        candidate = repo_root / rel
        if candidate.is_file():
            return candidate
    return None


def _check_hygiene(issue: int, path: Path, repo_root: Path, findings: list[Finding]) -> None:
    text = _read_text(path)
    rel = path.relative_to(repo_root).as_posix()
    if TITLE_ID_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_TITLE_ID", rel, "Contains raw retail PS4 title ID."))
    if LEGACY_DUMP_ROOT_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_LEGACY_DUMP_ROOT", rel, "Contains legacy dump root directory name."))
    if FORBIDDEN_LICENSE_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_FORBIDDEN_LICENSE", rel, "Contains forbidden copyleft v3 reference."))


def audit_396_recomp_arm64(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    recomp = _first_existing(repo_root, ("crates/recomp/src/lib.rs", "crates/recomp/src/pipeline.rs"))
    doc = repo_root / "docs/apple/feasibility-211.md"

    if recomp is None:
        findings.append(Finding(396, "error", "RECOMP_FILE_MISSING", "crates/recomp/src/lib.rs", "Missing crates/recomp module."))
    else:
        _check_hygiene(396, recomp, repo_root, findings)
        rel = recomp.relative_to(repo_root).as_posix()
        rtext = _read_text(recomp)
        if "0x7020000000" in rtext and not re.search(r"guest_base|base_addr|configurable", rtext, re.IGNORECASE):
            findings.append(Finding(396, "error", "RECOMP_HARDCODED_GUEST_BASE", rel, "Hardcoded 0x7020000000 guest base without configuration parameter."))
        if not re.search(r"recomp-out|external.*dir|out_dir", rtext, re.IGNORECASE):
            findings.append(Finding(396, "error", "RECOMP_OUT_DIR_MISSING", rel, "Recompiler must emit generated C/libs outside the repo clone (recomp-out / external dir)."))
        if "bbnet20" in rtext.lower():
            findings.append(Finding(396, "error", "RECOMP_BBNET20_FORBIDDEN", rel, "Forbidden bbnet20 reference detected in crates/recomp."))

    if not doc.is_file():
        findings.append(Finding(396, "error", "APPLE_DOC_MISSING", "docs/apple/feasibility-211.md", "Missing docs/apple/feasibility-211.md."))
    else:
        _check_hygiene(396, doc, repo_root, findings)
        dtext = _read_text(doc)
        if not re.search(r"arm64|synthetic", dtext, re.IGNORECASE):
            findings.append(Finding(396, "warning", "RECOMP_DOC_COVERAGE_MISSING", "docs/apple/feasibility-211.md", "feasibility-211.md lacks synthetic macOS arm64 CI documentation."))

    return findings


def audit_408_metal_renderer(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    metal = _first_existing(repo_root, ("apple/metal_probe.mm", "apple/renderer_metal.mm", "apple/CMakeLists.txt"))
    doc = repo_root / "docs/apple/feasibility-211.md"

    if metal is None:
        findings.append(Finding(408, "error", "METAL_FILE_MISSING", "apple/metal_probe.mm", "Missing apple/ Metal renderer or probe."))
    else:
        _check_hygiene(408, metal, repo_root, findings)
        rel = metal.relative_to(repo_root).as_posix()
        mtext = _read_text(metal)
        if "M20" not in mtext and "m20" not in mtext:
            findings.append(Finding(408, "error", "METAL_M20_ABI_MISSING", rel, "Metal renderer must sit behind the narrow M20 C ABI."))
        if not re.search(r"checksum|triangle|offscreen", mtext, re.IGNORECASE):
            findings.append(Finding(408, "error", "METAL_PROBE_MISSING", rel, "Missing synthetic offscreen triangle + texture checksum probe."))
        if "gpu/bbnet20" in mtext.lower() or "bbnet20" in mtext.lower():
            findings.append(Finding(408, "error", "METAL_BBNET20_FORBIDDEN", rel, "Forbidden bbnet20 adoption detected in apple/."))

    if not doc.is_file():
        findings.append(Finding(408, "error", "APPLE_DOC_MISSING", "docs/apple/feasibility-211.md", "Missing docs/apple/feasibility-211.md."))
    else:
        _check_hygiene(408, doc, repo_root, findings)
        dtext = _read_text(doc)
        if "SPDX" not in dtext and "allowlist" not in dtext.lower():
            findings.append(Finding(408, "warning", "METAL_LEDGER_MISSING", "docs/apple/feasibility-211.md", "feasibility-211.md missing allowlist SPDX + revision ledger."))

    return findings


def audit_409_macos_ios_packaging(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    manifest = repo_root / "tools/write_ci_manifest.py"
    bundle = repo_root / "packaging/macos/bundle.sh"
    export_ipa = _first_existing(repo_root, ("apple/export_ipas.sh", "apple/build_ios.sh"))

    if not manifest.is_file():
        findings.append(Finding(409, "error", "CI_MANIFEST_MISSING", "tools/write_ci_manifest.py", "Missing tools/write_ci_manifest.py."))
    else:
        _check_hygiene(409, manifest, repo_root, findings)
        mtext = _read_text(manifest)
        if "the Mac app is 1.x" in mtext:
            findings.append(Finding(409, "error", "CI_MANIFEST_STALE_MAC_NOTE", "tools/write_ci_manifest.py", 'Stale "the Mac app is 1.x" wording detected.'))
        if "macos" not in mtext.lower() or "uncharted-macos.zip" not in mtext:
            findings.append(Finding(409, "error", "CI_MANIFEST_MACOS_MISSING", "tools/write_ci_manifest.py", "write_ci_manifest.py must emit macos (uncharted-macos.zip) alongside linux,windows."))

    if not bundle.is_file():
        findings.append(Finding(409, "warning", "MACOS_BUNDLE_SH_MISSING", "packaging/macos/bundle.sh", "Missing packaging/macos/bundle.sh."))
    else:
        _check_hygiene(409, bundle, repo_root, findings)

    if export_ipa is None:
        findings.append(Finding(409, "error", "IOS_EXPORT_SCRIPT_MISSING", "apple/export_ipas.sh", "Missing apple/export_ipas.sh or apple/build_ios.sh."))
    else:
        _check_hygiene(409, export_ipa, repo_root, findings)
        rel = export_ipa.relative_to(repo_root).as_posix()
        etext = _read_text(export_ipa)
        if not all(tok in etext for tok in ("u1", "u2", "u3")):
            findings.append(Finding(409, "error", "IOS_IPA_GAMES_INCOMPLETE", rel, "iOS export script must emit 3 per-game thin unsigned .ipas (u1, u2, u3)."))
        if "Dropbox/_transfers/Uncharted-Universal/ios/" not in etext:
            findings.append(Finding(409, "error", "IOS_DROPBOX_PATH_MISSING", rel, "Missing Dropbox/_transfers/Uncharted-Universal/ios/ destination."))
        if "increased-memory-limit" in etext or "extended-virtual-addressing" in etext:
            findings.append(Finding(409, "error", "IOS_PAID_ENTITLEMENT_FORBIDDEN", rel, "Free-Apple-ID SideStore build must not require paid memory/VA entitlements."))

    return findings


def audit_410_gamecontroller(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    controller = _first_existing(repo_root, ("apple/controller.mm", "crates/runtime/src/pad.rs"))
    overlay = _first_existing(repo_root, ("apple/touch_overlay.mm", "apple/ios_shell.mm"))

    if controller is None:
        findings.append(Finding(410, "error", "GC_FILE_MISSING", "apple/controller.mm", "Missing apple/controller.mm or crates/runtime/src/pad.rs."))
    else:
        _check_hygiene(410, controller, repo_root, findings)
        rel = controller.relative_to(repo_root).as_posix()
        ctext = _read_text(controller).lower()
        required_families = ("xbox", "playstation", "switch", "joy-con", "mfi", "extended")
        missing = [fam for fam in required_families if fam not in ctext and fam.replace("-", "") not in ctext]
        if missing:
            findings.append(Finding(410, "error", "GC_FAMILIES_INCOMPLETE", rel, f"Missing GameController layouts: {', '.join(missing)}."))
        if not re.search(r"hot.?plug|connect.*disconnect|didconnect", ctext):
            findings.append(Finding(410, "error", "GC_HOTPLUG_MISSING", rel, "Missing mid-game hot-plug connect/disconnect support."))

    if overlay is None:
        findings.append(Finding(410, "error", "IOS_OVERLAY_MISSING", "apple/touch_overlay.mm", "Missing apple/touch_overlay.mm or apple/ios_shell.mm."))
    else:
        _check_hygiene(410, overlay, repo_root, findings)
        rel = overlay.relative_to(repo_root).as_posix()
        otext = _read_text(overlay).lower()
        if not re.search(r"hide|hidden|auto.?hide", otext):
            findings.append(Finding(410, "error", "IOS_TOUCH_AUTOHIDE_MISSING", rel, "iOS touch overlay must auto-hide while a controller is connected."))
        if not re.search(r"restore|show|disconnect", otext):
            findings.append(Finding(410, "error", "IOS_TOUCH_RESTORE_MISSING", rel, "iOS touch overlay must restore on controller disconnect."))

    return findings


def audit_441_dynamic_prompts(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    prompts = _first_existing(repo_root, ("apple/prompts.mm", "crates/core/src/prompts.rs"))
    prepare = repo_root / "crates/core/src/prepare.rs"

    if prompts is None:
        findings.append(Finding(441, "error", "PROMPTS_FILE_MISSING", "apple/prompts.mm", "Missing apple/prompts.mm or crates/core/src/prompts.rs."))
    else:
        _check_hygiene(441, prompts, repo_root, findings)
        rel = prompts.relative_to(repo_root).as_posix()
        ptext = _read_text(prompts)
        required_classes = ("GCXboxGamepad", "GCDualShockGamepad", "GCDualSenseGamepad")
        missing = [c for c in required_classes if c not in ptext]
        if missing:
            findings.append(Finding(441, "error", "PROMPTS_GC_CLASS_MISSING", rel, f"Missing prompt mapping for: {', '.join(missing)}."))
        if not re.search(r"switch|joy.?con|nintendo", ptext, re.IGNORECASE):
            findings.append(Finding(441, "error", "PROMPTS_NINTENDO_MISSING", rel, "Missing Nintendo / Switch Pro / Joy-Con prompt mapping."))
        if not re.search(r"override|manual", ptext, re.IGNORECASE):
            findings.append(Finding(441, "error", "PROMPTS_OVERRIDE_MISSING", rel, "Missing manual prompt family override setting."))

    if not prepare.is_file():
        findings.append(Finding(441, "warning", "PROMPTS_PREPARE_MISSING", "crates/core/src/prepare.rs", "Missing crates/core/src/prepare.rs for setup-time sheet generation."))
    else:
        _check_hygiene(441, prepare, repo_root, findings)
        prtext = _read_text(prepare).lower()
        if "bundled_art" in prtext or "bundled_prompt_art" in prtext:
            findings.append(Finding(441, "error", "PROMPTS_BUNDLED_ART_FORBIDDEN", "crates/core/src/prepare.rs", "Must generate prompt sheets from user data without bundled game art."))

    return findings


def audit_523_ios_first_boot_download(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    dl = _first_existing(repo_root, ("apple/first_boot_download.swift", "apple/SaveRelay.swift", "apple/ios_download.mm"))

    if dl is None:
        findings.append(Finding(523, "error", "IOS_DOWNLOAD_FILE_MISSING", "apple/first_boot_download.swift", "Missing iOS first-boot download module."))
        return findings

    _check_hygiene(523, dl, repo_root, findings)
    rel = dl.relative_to(repo_root).as_posix()
    text = _read_text(dl)

    if "Would you like to download the rest of the game files?" not in text:
        findings.append(Finding(523, "error", "IOS_DOWNLOAD_PROMPT_MISSING", rel, "Missing exact first-boot prompt string."))
    if not re.search(r"keychain", text, re.IGNORECASE) or not re.search(r"pkce|oauth", text, re.IGNORECASE):
        findings.append(Finding(523, "error", "IOS_DOWNLOAD_KEYCHAIN_TOKEN_MISSING", rel, "Must reuse single save-relay Dropbox OAuth/PKCE Keychain token."))
    if not re.search(r"sha.?256", text, re.IGNORECASE) or "Range" not in text or ".part" not in text:
        findings.append(Finding(523, "error", "IOS_DOWNLOAD_RESUME_MISSING", rel, "Must support SHA-256 manifest checkpointing and HTTP Range .part byte-offset resume."))

    return findings


def audit_252_mac_save_relay(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bundle = repo_root / "packaging/macos/bundle.sh"
    rust_faces = repo_root / "packaging/rust_faces.sh"
    launch = _first_existing(repo_root, ("crates/core/src/launch.rs", "crates/core/src/relay.rs"))

    pinned_tag = "v1.0.0-rc.3"
    pinned_sha = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"

    if not bundle.is_file():
        findings.append(Finding(252, "error", "MAC_BUNDLE_MISSING", "packaging/macos/bundle.sh", "Missing packaging/macos/bundle.sh."))
    else:
        _check_hygiene(252, bundle, repo_root, findings)
        btext = _read_text(bundle)
        for cfg in ("uncharted-1.json", "uncharted-2.json", "uncharted-3.json"):
            if cfg not in btext:
                findings.append(Finding(252, "error", "MAC_BUNDLE_CONFIG_MISSING", "packaging/macos/bundle.sh", f"Missing per-game config {cfg} in bundle.sh."))
        if "Contents/Resources/licenses/" not in btext:
            findings.append(Finding(252, "error", "MAC_BUNDLE_LICENSES_MISSING", "packaging/macos/bundle.sh", "Missing Contents/Resources/licenses/ copy step."))
        if pinned_tag not in btext and pinned_sha not in btext:
            findings.append(Finding(252, "error", "MAC_BUNDLE_RELAY_PIN_MISSING", "packaging/macos/bundle.sh", f"Missing save-relay pin {pinned_tag} ({pinned_sha})."))

    if rust_faces.is_file():
        _check_hygiene(252, rust_faces, repo_root, findings)
    else:
        findings.append(Finding(252, "warning", "RUST_FACES_MISSING", "packaging/rust_faces.sh", "Missing packaging/rust_faces.sh."))

    if launch is None:
        findings.append(Finding(252, "error", "MAC_LAUNCH_MISSING", "crates/core/src/launch.rs", "Missing crates/core/src/launch.rs or relay.rs."))
    else:
        _check_hygiene(252, launch, repo_root, findings)
        rel = launch.relative_to(repo_root).as_posix()
        ltext = _read_text(launch)
        if "save-relay is not in this build yet" in ltext:
            findings.append(Finding(252, "error", "MAC_LOCAL_RELAY_STUB_PRESENT", rel, 'Stale "save-relay is not in this build yet" stub remains.'))
        if not re.search(r"keychain", ltext, re.IGNORECASE):
            findings.append(Finding(252, "error", "MAC_KEYCHAIN_AUTH_MISSING", rel, "Missing macOS Keychain secret storage."))
        if not re.search(r"pull", ltext, re.IGNORECASE) or not re.search(r"push", ltext, re.IGNORECASE):
            findings.append(Finding(252, "error", "MAC_SYNC_HOOKS_MISSING", rel, "Missing pre-launch pull and post-quit push hooks."))
        if not re.search(r"offline|fallback", ltext, re.IGNORECASE):
            findings.append(Finding(252, "warning", "MAC_OFFLINE_FALLBACK_MISSING", rel, "Missing offline local-save fallback."))

    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    396: audit_396_recomp_arm64,
    408: audit_408_metal_renderer,
    409: audit_409_macos_ios_packaging,
    410: audit_410_gamecontroller,
    441: audit_441_dynamic_prompts,
    523: audit_523_ios_first_boot_download,
    252: audit_252_mac_save_relay,
}


def run_audit(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    selected = tuple(ISSUES) if issues is None else tuple(issues)
    results: list[Finding] = []
    for issue in selected:
        auditor = AUDITORS.get(issue)
        if auditor is None:
            raise ValueError(f"Unsupported Wave 3 issue: {issue}")
        results.extend(auditor(repo_root))
    return results


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    out: list[int] = []
    for part in raw.split(","):
        token = part.strip().lstrip("#")
        if token:
            out.append(int(token))
    return tuple(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 62 Wave 3 Apple issues.")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--issues", type=str, default=None, help="Comma-separated issue numbers.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is present.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    issues = _parse_issues(args.issues)
    findings = run_audit(args.repo_root, issues)

    if args.json:
        payload = {
            "wave": 62,
            "slice": "wave3",
            "issues": list(issues),
            "finding_count": len(findings),
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity.upper()}] #{f.issue} {f.code} {f.path}: {f.message}")
        if not findings:
            print("Wave 62 Wave 3 audit clean: 0 findings.")

    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
