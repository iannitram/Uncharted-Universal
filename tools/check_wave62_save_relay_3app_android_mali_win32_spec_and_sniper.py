# Teaching guide — What it does: Audits Wave 62 Wave 4 contracts for issues #1148, #853, #536, #626, #628, #850, and #430.
# How it fits: Runs pure-stdlib read-only checks over repo files with a Rust-lifetime-safe brace/comment/string scanner.
# What to read next: tests/test_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Callable, Iterable

ISSUES: tuple[int, ...] = (1148, 853, 536, 626, 628, 850, 430)

_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TITLE_ID_TOKEN", re.compile("CU" + "SA" + r"\d{5}")),
    ("LEGACY_DUMP_ROOT", re.compile("dvdroot_" + "ps4")),
    ("FORBIDDEN_LICENSE_V3", re.compile("GPL-" + "3\\.0|" + "GPL" + "v3|" + "AG" + "PL")),
)


@dataclass(frozen=True)
class Finding:
    issue: int
    code: str
    severity: str
    file: str
    message: str


def _read_text(repo_root: Path, rel_path: str) -> str | None:
    path = repo_root / rel_path
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _find_existing(repo_root: Path, candidates: tuple[str, ...]) -> tuple[str | None, str | None]:
    for rel in candidates:
        text = _read_text(repo_root, rel)
        if text is not None:
            return rel, text
    return None, None


def strip_comments_and_strings(text: str, *, rust_mode: bool = False) -> str:
    """Strip comments and string/char literals while preserving Rust lifetimes."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            depth = 1
            while i < n and depth > 0:
                if rust_mode and text[i : i + 2] == "/*":
                    depth += 1
                    i += 2
                elif text[i : i + 2] == "*/":
                    depth -= 1
                    i += 2
                else:
                    if text[i] == "\n":
                        out.append("\n")
                    i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        if ch == "'":
            if rust_mode:
                # Rust lifetime like 'a, 'static, &'a mut T vs char literal 'x' or '\n'.
                if i + 2 < n and text[i + 1] == "\\":
                    end_esc = text.find("'", i + 2)
                    if end_esc != -1 and end_esc - i <= 6:
                        out.append(" ")
                        i = end_esc + 1
                        continue
                if i + 2 < n and text[i + 2] == "'":
                    out.append(" ")
                    i += 3
                    continue
                if nxt.isalpha() or nxt == "_":
                    out.append("'")
                    i += 1
                    continue
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "'":
                    i += 1
                    break
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_brace_body(text: str, open_idx: int, *, rust_mode: bool = False) -> str | None:
    """Return slice inside balanced braces starting at open_idx, safe for Rust lifetimes."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "{":
        return None
    cleaned = strip_comments_and_strings(text[open_idx:], rust_mode=rust_mode)
    depth = 0
    for idx, ch in enumerate(cleaned):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[: idx + 1]
    return None


def scan_forbidden_tokens(rel_path: str, text: str, issue: int) -> list[Finding]:
    findings: list[Finding] = []
    for code, pat in _FORBIDDEN_PATTERNS:
        if pat.search(text):
            findings.append(
                Finding(
                    issue=issue,
                    code=f"HYGIENE_{code}",
                    severity="error",
                    file=rel_path,
                    message=f"Forbidden hygiene token ({code}) found in {rel_path}.",
                )
            )
    return findings


def audit_1148(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    upstream_path = "packaging/save-relay/upstream.json"
    upstream = _read_text(repo_root, upstream_path)
    if upstream is None:
        findings.append(Finding(1148, "UPSTREAM_MISSING", "error", upstream_path, "Missing Save Relay upstream pin."))
    else:
        has_rc3 = "v1.0.0-rc.3" in upstream
        has_sha = (
            "1bb84b888f43c531afe3181b0888098979df71cb" in upstream
            or "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50" in upstream
        )
        if not (has_rc3 and has_sha):
            findings.append(
                Finding(1148, "UPSTREAM_NOT_RC3", "error", upstream_path, "Expected v1.0.0-rc.3 pin with verified SHA.")
            )
        if "v1.0.0-rc.2" in upstream or "961513cb" in upstream:
            findings.append(
                Finding(1148, "UPSTREAM_STALE_RC2", "error", upstream_path, "Stale v1.0.0-rc.2 (961513cb) pin present.")
            )

    licenses_path = "android/LICENSES.md"
    licenses = _read_text(repo_root, licenses_path)
    if licenses is None:
        findings.append(Finding(1148, "LICENSES_MISSING", "error", licenses_path, "Missing android/LICENSES.md."))
    else:
        if "v1.0.0-rc.2" in licenses or "961513cb" in licenses:
            findings.append(
                Finding(
                    1148,
                    "LICENSES_STALE_RC2",
                    "error",
                    licenses_path,
                    "Stale v1.0.0-rc.2 (961513cb) reference in android/LICENSES.md.",
                )
            )
        if "v1.0.0-rc.3" not in licenses:
            findings.append(
                Finding(
                    1148,
                    "LICENSES_MISSING_RC3",
                    "error",
                    licenses_path,
                    "android/LICENSES.md does not record v1.0.0-rc.3.",
                )
            )

    saves_path = "crates/core/src/saves.rs"
    saves = _read_text(repo_root, saves_path)
    if saves is None:
        findings.append(Finding(1148, "SAVES_RS_MISSING", "error", saves_path, "Missing crates/core/src/saves.rs."))
    else:
        for manifest_name in ("uncharted-1.json", "uncharted-2.json", "uncharted-3.json"):
            if manifest_name not in saves:
                findings.append(
                    Finding(
                        1148,
                        "BUNDLE_MANIFEST_MISSING",
                        "error",
                        saves_path,
                        f"Missing per-game bundle manifest {manifest_name}.",
                    )
                )
        if "hub/" not in saves or "<app>" not in saves and "app_id" not in saves and "game_id" not in saves:
            findings.append(
                Finding(
                    1148,
                    "HUB_NAMESPACE_MISSING",
                    "error",
                    saves_path,
                    "Expected hub/<app>/<peer> namespace isolation in saves.rs.",
                )
            )

    manifest_path = "android/apk/AndroidManifest.xml.in"
    manifest = _read_text(repo_root, manifest_path)
    if manifest is None:
        findings.append(Finding(1148, "MANIFEST_MISSING", "error", manifest_path, "Missing AndroidManifest.xml.in."))
    else:
        has_provider = "SharedTokenProvider" in manifest
        has_perm = "READ_SHARED_TOKEN" in manifest
        has_param = bool(re.search(r"(\$\{|[A-Z_]*FLAVOR|@APP_ID@|@PACKAGE@|applicationId)", manifest))
        if not (has_provider and has_perm and has_param):
            findings.append(
                Finding(
                    1148,
                    "MANIFEST_AUTHORITY_COLLISION",
                    "error",
                    manifest_path,
                    "SharedTokenProvider / READ_SHARED_TOKEN must be parameterized per APK flavor for co-install.",
                )
            )

    has_old_bridge = (repo_root / "android/save_relay_bridge.cpp").is_file()
    has_new_bridge = (
        (repo_root / "android/save_relay_jni.c").is_file()
        or (repo_root / "android/apk/native/save_relay_jni.c").is_file()
        or (repo_root / "android/apk/src/save_relay.rs").is_file()
    )
    if has_old_bridge and has_new_bridge:
        findings.append(
            Finding(
                1148,
                "UNCOMPILED_SAVE_RELAY_BRIDGE",
                "error",
                "android/save_relay_bridge.cpp",
                "Uncompiled android/save_relay_bridge.cpp remains alongside save_relay_jni.c / save_relay.rs.",
            )
        )

    cargo_path = "Cargo.toml"
    cargo = _read_text(repo_root, cargo_path)
    if cargo is not None and "universal-libs" in cargo:
        if not re.search(r"universal-libs[^\n]*optional\s*=\s*true", cargo):
            findings.append(
                Finding(
                    1148,
                    "UNIVERSAL_LIBS_REQUIRED",
                    "error",
                    cargo_path,
                    "universal-libs must remain optional in Cargo.toml.",
                )
            )

    return findings


def audit_853(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bridge_path = "android/apk/native/android_bridge.cpp"
    bridge = _read_text(repo_root, bridge_path)
    if bridge is None:
        findings.append(Finding(853, "BRIDGE_MISSING", "error", bridge_path, "Missing android_bridge.cpp."))
    else:
        required_fields = (
            "DisplayAdaptation",
            "safe_area",
            "fov",
            "movie_fit_rect",
            "target_render_size",
            "needs_restart",
            "touch_overlay",
        )
        missing = [tok for tok in required_fields if tok not in bridge]
        if missing:
            findings.append(
                Finding(
                    853,
                    "DISPLAY_ADAPTATION_INCOMPLETE",
                    "error",
                    bridge_path,
                    f"Missing DisplayAdaptation fields in android_bridge.cpp: {', '.join(missing)}.",
                )
            )
        if re.search(r"\b1280\s*[x,]\s*720\b", strip_comments_and_strings(bridge)):
            findings.append(
                Finding(
                    853,
                    "HARDCODED_1280X720",
                    "error",
                    bridge_path,
                    "android_bridge.cpp still hardcodes 1280x720 instead of using DisplayAdaptation.",
                )
            )
        if not re.search(r"sysconf\(\s*_SC_PAGESIZE\s*\)\s*==\s*4096", bridge):
            findings.append(
                Finding(
                    853,
                    "PAGE_SIZE_GUARD_WEAK",
                    "error",
                    bridge_path,
                    "Expected fail-closed sysconf(_SC_PAGESIZE) == 4096 guard (rejecting 16 KB kernels).",
                )
            )

    for rel in ("android/apk/src/entry.rs", "android/apk/src/display.rs"):
        text = _read_text(repo_root, rel)
        if text is None:
            findings.append(Finding(853, "ANDROID_RS_MISSING", "error", rel, f"Missing {rel}."))
        else:
            findings.extend(scan_forbidden_tokens(rel, text, 853))
            if rel.endswith("entry.rs"):
                for hook in ("uncharted_apk_session_connect_gamepad", "uncharted_apk_session_disconnect_gamepad"):
                    if hook not in text:
                        findings.append(
                            Finding(853, "GAMEPAD_HOOK_MISSING", "error", rel, f"Missing hot-plug hook {hook}.")
                        )
            else:
                if "DisplayAdaptation" not in text:
                    findings.append(
                        Finding(853, "DISPLAY_STRUCT_MISSING", "error", rel, "Missing DisplayAdaptation in display.rs.")
                    )

    for rel in (
        "android/apk/java/org/uncharted/universal/Home.java",
        "android/apk/java/org/uncharted/universal/Screen.java",
    ):
        text = _read_text(repo_root, rel)
        if text is None:
            findings.append(Finding(853, "JAVA_UI_MISSING", "error", rel, f"Missing {rel}."))
        else:
            if "WindowMetrics" not in text:
                findings.append(Finding(853, "WINDOW_METRICS_MISSING", "error", rel, f"Missing WindowMetrics in {rel}."))
            if "InputDeviceListener" not in text:
                findings.append(
                    Finding(853, "INPUT_LISTENER_MISSING", "error", rel, f"Missing InputDeviceListener in {rel}.")
                )
            if "focus" not in text.lower():
                findings.append(
                    Finding(853, "CONTROLLER_FOCUS_MISSING", "error", rel, f"Missing controller focus nav in {rel}.")
                )

    return findings


def audit_536(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    loader_path, loader = _find_existing(repo_root, ("android/driver_loader.cpp", "android/driver_loader.h"))
    if loader is None or loader_path is None:
        findings.append(
            Finding(536, "DRIVER_LOADER_MISSING", "error", "android/driver_loader.cpp", "Missing driver_loader.")
        )
    else:
        if "0x5143" not in loader:
            findings.append(Finding(536, "ADRENO_VENDOR_MISSING", "error", loader_path, "Missing Qualcomm 0x5143 check."))
        if "0x13B5" not in loader and "0x13b5" not in loader:
            findings.append(Finding(536, "MALI_VENDOR_MISSING", "error", loader_path, "Missing ARM Mali 0x13B5 check."))
        if "BB_ANDROID_DRIVER_BUNDLED" not in loader and "BB_ANDROID_DRIVER_CUSTOM" not in loader:
            findings.append(
                Finding(
                    536,
                    "TURNIP_MODE_MISSING",
                    "error",
                    loader_path,
                    "Missing Turnip driver mode (BB_ANDROID_DRIVER_BUNDLED / CUSTOM).",
                )
            )
        if "libadrenotools" not in loader:
            findings.append(Finding(536, "ADRENOTOOLS_MISSING", "error", loader_path, "Missing libadrenotools path."))
        if "BB_ANDROID_DRIVER_SYSTEM" not in loader or "libvulkan.so" not in loader:
            findings.append(
                Finding(
                    536,
                    "MALI_SYSTEM_VULKAN_MISSING",
                    "error",
                    loader_path,
                    "Missing BB_ANDROID_DRIVER_SYSTEM libvulkan.so path for Mali.",
                )
            )
        if "silent fallback" in loader.lower() or "fallback to stock" in loader.lower():
            findings.append(
                Finding(
                    536,
                    "SILENT_ADRENO_FALLBACK",
                    "error",
                    loader_path,
                    "Turnip path must fail closed without silent stock Adreno fallback.",
                )
            )

    driver_rs_path = "android/apk/src/driver.rs"
    driver_rs = _read_text(repo_root, driver_rs_path)
    if driver_rs is None:
        findings.append(Finding(536, "DRIVER_RS_MISSING", "error", driver_rs_path, "Missing android/apk/src/driver.rs."))
    else:
        if "1.3" not in driver_rs or "fail" not in driver_rs.lower():
            findings.append(
                Finding(
                    536,
                    "VULKAN_13_VALIDATION_MISSING",
                    "error",
                    driver_rs_path,
                    "Expected explicit Vulkan 1.3 feature/extension validation with fail-closed diagnostic.",
                )
            )

    return findings


def audit_626(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    wf_path, wf = _find_existing(repo_root, (".github/workflows/check.yml", "docs/ci-workflows-unblock-patch.md"))
    if wf is None or wf_path is None:
        findings.append(
            Finding(626, "CI_WORKFLOW_MISSING", "error", ".github/workflows/check.yml", "Missing check workflow.")
        )
        return findings

    if "x86_64-pc-windows-gnullvm" not in wf:
        findings.append(
            Finding(626, "GNULLVM_LANE_MISSING", "error", wf_path, "Missing x86_64-pc-windows-gnullvm test lane.")
        )

    jobs_matches = [int(m.group(1)) for m in re.finditer(r"CARGO_BUILD_JOBS\s*[:=]\s*['\"]?(\d+)", wf)]
    if not jobs_matches:
        if "debuginfo" not in wf:
            findings.append(
                Finding(
                    626,
                    "CARGO_BUILD_JOBS_UNSET",
                    "error",
                    wf_path,
                    "Expected CARGO_BUILD_JOBS <= 4 or reduced debuginfo for gnullvm OOM mitigation.",
                )
            )
    elif max(jobs_matches) > 4:
        findings.append(
            Finding(
                626,
                "CARGO_BUILD_JOBS_TOO_HIGH",
                "error",
                wf_path,
                f"CARGO_BUILD_JOBS={max(jobs_matches)} exceeds <= 4 cap and risks rustc OOM.",
            )
        )
    return findings


def audit_628(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    pkg_path = "packaging/windows/package.sh"
    pkg = _read_text(repo_root, pkg_path)
    if pkg is None:
        findings.append(Finding(628, "PACKAGE_SH_MISSING", "error", pkg_path, "Missing packaging/windows/package.sh."))
        return findings
    if "CARGO_TARGET_DIR" not in pkg:
        findings.append(
            Finding(628, "TARGET_DIR_NOT_ISOLATED", "error", pkg_path, "Missing isolated CARGO_TARGET_DIR guard.")
        )
    if "CARGO_LOG" not in pkg and "--print sysroot" not in pkg:
        findings.append(
            Finding(
                628,
                "DIAGNOSTIC_HOOK_MISSING",
                "error",
                pkg_path,
                "Expected CARGO_LOG or rustc --print sysroot diagnostic hook.",
            )
        )
    return findings


def audit_850(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    trophies_path = "crates/core/src/trophies.rs"
    trophies = _read_text(repo_root, trophies_path)
    if trophies is None:
        findings.append(Finding(850, "TROPHIES_RS_MISSING", "error", trophies_path, "Missing trophies.rs."))
    else:
        low = trophies.lower()
        if "showing trophies in the launcher is after 1.0" in low:
            findings.append(
                Finding(850, "TROPHIES_STALE_COMMENT", "error", trophies_path, "Stale after-1.0 trophy comment found.")
            )
        if "src/runtime_trophy.c" in trophies:
            findings.append(
                Finding(850, "TROPHIES_DELETED_C_REF", "error", trophies_path, "Stale src/runtime_trophy.c reference.")
            )

    pipeline_path = "PIPELINE.md"
    pipeline = _read_text(repo_root, pipeline_path)
    if pipeline is None:
        findings.append(Finding(850, "PIPELINE_MISSING", "error", pipeline_path, "Missing PIPELINE.md."))
    elif "skeleton cli (every command still says not built)" in pipeline.lower():
        findings.append(
            Finding(850, "PIPELINE_STALE_SKELETON", "error", pipeline_path, "Stale skeleton CLI description.")
        )

    spec_path, spec = _find_existing(repo_root, ("SPEC.md", "docs/wave-trains-status.md"))
    if spec is None or spec_path is None:
        findings.append(Finding(850, "SPEC_MISSING", "error", "SPEC.md", "Missing SPEC.md and status fallback."))
    else:
        expected_tokens = (
            "crates/runtime",
            "launcher/uncharted_art.py",
            "Wozzardman/shadp2p",
            "np_tus.cpp",
            "bbport:",
            "5120x2160",
        )
        missing = [tok for tok in expected_tokens if tok not in spec]
        if missing:
            findings.append(
                Finding(
                    850,
                    "SPEC_DRIFT_TOKENS",
                    "error",
                    spec_path,
                    f"Missing truth-synced items in {spec_path}: {', '.join(missing)}.",
                )
            )
        if "packaging/windows/make_uncharted_art.py" in spec:
            findings.append(
                Finding(
                    850,
                    "SPEC_STALE_ART_PATH",
                    "error",
                    spec_path,
                    "Stale packaging/windows/make_uncharted_art.py path present.",
                )
            )

    return findings


def audit_430(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    sniper_path = "crates/runtime/src/pad/u2sniper.rs"
    sniper = _read_text(repo_root, sniper_path)
    if sniper is None:
        findings.append(Finding(430, "U2SNIPER_MISSING", "error", sniper_path, "Missing u2sniper.rs."))
        return findings

    low = sniper.lower()
    if "live" not in low or "gate" not in low:
        findings.append(
            Finding(430, "LIVE_NPC_HOLD_MISSING", "error", sniper_path, "Missing live-NPC tunnel-gate close hold.")
        )
    if "bridge" not in low:
        findings.append(
            Finding(430, "BRIDGE_SIDE_SPAWN_MISSING", "error", sniper_path, "Missing bridge-side sniper spawn guard.")
        )
    missing_commits = [sha for sha in ("e8d4a6b", "fc5be37", "f0458df", "76781d2") if sha not in sniper]
    if missing_commits:
        findings.append(
            Finding(
                430,
                "PEER_PROVENANCE_MISSING",
                "error",
                sniper_path,
                f"Missing Mevlock peer commit provenance: {', '.join(missing_commits)}.",
            )
        )
    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    1148: audit_1148,
    853: audit_853,
    536: audit_536,
    626: audit_626,
    628: audit_628,
    850: audit_850,
    430: audit_430,
}


def run_audit(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    selected = tuple(ISSUES if issues is None else issues)
    results: list[Finding] = []
    for issue in selected:
        auditor = AUDITORS.get(issue)
        if auditor is None:
            raise ValueError(f"Unsupported issue: {issue}")
        results.extend(auditor(repo_root))
    return results


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    parsed: list[int] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        parsed.append(int(item))
    return tuple(parsed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 62 Wave 4 contracts.")
    parser.add_argument("--repo-root", default=".", help="Path to repository root.")
    parser.add_argument("--issues", default=None, help="Comma-separated issue numbers.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when findings are present.")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root)
    selected = _parse_issues(args.issues)
    findings = run_audit(repo_root, selected)

    if args.json:
        print(json.dumps({"issues": list(selected), "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"[#{f.issue}] {f.severity.upper()} {f.code} ({f.file}): {f.message}")
        print(f"Total findings: {len(findings)}")

    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    sys.exit(main())
