# Teaching guide — What it does: Audits Wave 60 Wave 4 invariants (#940, #915, #882, #872, #855, #854, #249).
# How it fits: Pure-stdlib CLI drift checker invoked in Wave Train 30 CI and by its unittest suite.
# What to read next: tests/test_wave60_m21_apk_drift_l10n_m19_updater_and_android_relay.py and docs/wave60-m21-android-l10n-updater-and-apple-recomp-ios-plan.md
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (940, 915, 882, 872, 855, 854, 249)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    file: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "issue": self.issue,
            "severity": self.severity,
            "file": self.file,
            "message": self.message,
        }


def _missing(issue: int, rel: str) -> Finding:
    return Finding(
        issue=issue,
        severity="DRIFT",
        file=rel,
        message=f"missing required file: {rel}",
    )


def _read_text(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_braced_body(text: str, signature_regex: str) -> str | None:
    match = re.search(signature_regex, text, re.DOTALL)
    if match is None:
        return None
    if match.group(0).endswith("{"):
        brace_start = match.end() - 1
    else:
        brace_start = text.find("{", match.end())
        if brace_start == -1:
            return None
        between = text[match.end() : brace_start]
        if ";" in between:
            return None
    depth = 0
    i = brace_start
    n = len(text)
    in_line_comment = False
    in_block_comment = False
    in_string = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[brace_start + 1 : i]
        i += 1
    return None


def _strip_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    in_line_comment = False
    in_block_comment = False
    in_string = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                out.append(ch)
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            if ch == "\n":
                out.append(ch)
            i += 1
            continue
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _find_first_existing(root: Path, candidates: tuple[str, ...]) -> tuple[str, str] | None:
    for rel in candidates:
        text = _read_text(root, rel)
        if text is not None:
            return rel, text
    return None


def check_issue_940(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    disp_rel = "crates/runtime/src/display.rs"
    shim_rel = "gpu/shim/bbgpu.cpp"
    rsize_rel = "crates/core/src/render_size.rs"

    disp = _read_text(root, disp_rel)
    if disp is None:
        findings.append(_missing(940, disp_rel))
    else:
        body = _extract_braced_body(disp, r"\bfn\s+resize_needs_restart\b[^{;]*\{")
        if body is None:
            findings.append(
                Finding(940, "DRIFT", disp_rel, "resize_needs_restart function missing")
            )
        elif "aspect::resize_needs_restart" not in body:
            findings.append(
                Finding(
                    940,
                    "DRIFT",
                    disp_rel,
                    "resize_needs_restart does not delegate to aspect::resize_needs_restart",
                )
            )

    shim = _read_text(root, shim_rel)
    if shim is None:
        findings.append(_missing(940, shim_rel))
    elif disp is not None:
        exports = (
            "uncharted_runtime_display_fov",
            "uncharted_runtime_movie_fit_rect",
            "uncharted_runtime_resize_needs_restart",
            "uncharted_runtime_safe_area",
        )
        uncalled = [sym for sym in exports if sym in disp and sym not in shim]
        if uncalled:
            findings.append(
                Finding(
                    940,
                    "DRIFT",
                    shim_rel,
                    f"dead/uncalled runtime C-ABI exports: {', '.join(uncalled)}",
                )
            )
        if "BbResizeTracker" in shim and not any(sym in shim for sym in exports):
            findings.append(
                Finding(
                    940,
                    "DRIFT",
                    shim_rel,
                    "BbResizeTracker reimplements display resize without calling uncharted_runtime_*",
                )
            )

    rsize = _read_text(root, rsize_rel)
    if rsize is None:
        findings.append(_missing(940, rsize_rel))
    else:
        gre_body = _extract_braced_body(rsize, r"\bfn\s+game_res_env\b[^{;]*\{")
        if gre_body is not None and "parse_size" not in gre_body:
            if re.search(r"split\s*\(\s*'x'\s*\)|split_once\s*\(\s*'x'\s*\)", gre_body):
                findings.append(
                    Finding(
                        940,
                        "DRIFT",
                        rsize_rel,
                        "duplicate WxH parser inside game_res_env; must call parse_size",
                    )
                )
        if disp is not None:
            patch_syms = ("patch_block", "grow_budget", "movie_slots")
            duplicated = [
                sym
                for sym in patch_syms
                if re.search(rf"\bfn\s+{sym}\b", rsize) and re.search(rf"\bfn\s+{sym}\b", disp)
            ]
            if duplicated:
                findings.append(
                    Finding(
                        940,
                        "DRIFT",
                        rsize_rel,
                        f"divergent binary patching duplicated with display.rs: {', '.join(duplicated)}",
                    )
                )
    return findings


def check_issue_915(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    cargo_rel = "android/apk/Cargo.toml"
    disp_rel = "android/apk/src/display.rs"
    pad_rel = "android/apk/src/gamepad.rs"
    drv_rel = "android/apk/src/driver.rs"
    hdr_rel = "android/driver_loader.h"

    cargo = _read_text(root, cargo_rel)
    if cargo is None:
        findings.append(_missing(915, cargo_rel))
    else:
        if re.search(r"(?m)^\[workspace\]\s*$", cargo):
            findings.append(
                Finding(
                    915,
                    "DRIFT",
                    cargo_rel,
                    "standalone [workspace] isolates android/apk from repo workspace",
                )
            )
        if "uncharted_core" not in cargo:
            findings.append(
                Finding(915, "DRIFT", cargo_rel, "missing uncharted_core dependency")
            )

    disp = _read_text(root, disp_rel)
    if disp is None:
        findings.append(_missing(915, disp_rel))
    else:
        dup_exports = (
            "uncharted_android_display_fov",
            "uncharted_android_safe_area",
            "uncharted_android_movie_fit_rect",
            "uncharted_android_resize_needs_restart",
        )
        found_dup = [sym for sym in dup_exports if sym in disp]
        if found_dup:
            findings.append(
                Finding(
                    915,
                    "DRIFT",
                    disp_rel,
                    f"duplicate Android C-ABI aspect exports: {', '.join(found_dup)}",
                )
            )
        if "uncharted_core::aspect" not in disp and "aspect::" not in disp:
            findings.append(
                Finding(
                    915,
                    "DRIFT",
                    disp_rel,
                    "android display.rs must delegate aspect math to uncharted_core::aspect",
                )
            )

    pad = _read_text(root, pad_rel)
    if pad is None:
        findings.append(_missing(915, pad_rel))
    else:
        pad_low = pad.lower()
        required_aliases = (
            "xbox",
            "xinput",
            "sixaxis",
            "ps3 controller",
            "pro controller",
        )
        missing_aliases = [alias for alias in required_aliases if alias not in pad_low]
        if missing_aliases:
            findings.append(
                Finding(
                    915,
                    "DRIFT",
                    pad_rel,
                    f"PromptStyle::from_android_device missing aliases: {', '.join(missing_aliases)}",
                )
            )
        if re.search(r"stick_x_held\s*:\s*bool", pad):
            findings.append(
                Finding(
                    915,
                    "DRIFT",
                    pad_rel,
                    "stick_x_held: bool must be replaced with Option<Nav> directional tracking",
                )
            )

    drv = _read_text(root, drv_rel)
    hdr = _read_text(root, hdr_rel)
    if drv is None:
        findings.append(_missing(915, drv_rel))
    if hdr is None:
        findings.append(_missing(915, hdr_rel))
    if drv is not None and hdr is not None:
        for sym in ("VENDOR_ID_SAMSUNG", "android_vulkan_tuning"):
            if sym in drv and sym not in hdr:
                findings.append(
                    Finding(
                        915,
                        "DRIFT",
                        hdr_rel,
                        f"{sym} defined in driver.rs but missing from driver_loader.h",
                    )
                )
    return findings


def check_issue_882(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    slint_rel = "app/ui/app.slint"
    main_rel = "app/src/main.rs"
    lang_rel = "app/src/lang.rs"

    slint = _read_text(root, slint_rel)
    if slint is None:
        findings.append(_missing(882, slint_rel))
    else:
        clean_slint = _strip_comments(slint)
        bare_literals: list[str] = []
        for match in re.finditer(r"\b(?:text|label)\s*:\s*([^;]+);", clean_slint):
            expr = match.group(1)
            stripped = re.sub(r'@tr\s*\(\s*"(?:\\.|[^"\\])*"', "", expr)
            for lit in re.findall(r'"((?:\\.|[^"\\])*)"', stripped):
                if lit.strip() and any(ch.isalpha() for ch in lit):
                    bare_literals.append(lit)
        if bare_literals:
            sample = ", ".join(repr(x) for x in bare_literals[:4])
            findings.append(
                Finding(
                    882,
                    "DRIFT",
                    slint_rel,
                    f"unlocalized bare Slint UI literals in text/label bindings: {sample}",
                )
            )

    main_rs = _read_text(root, main_rel)
    if main_rs is None:
        findings.append(_missing(882, main_rel))
    else:
        apply_body = _extract_braced_body(main_rs, r"\bfn\s+apply_settings\b[^{;]*\{")
        if apply_body is not None:
            if re.search(r"_\s*=>\s*choice\.label\.clone\(\)", apply_body):
                findings.append(
                    Finding(
                        882,
                        "DRIFT",
                        main_rel,
                        "apply_settings uses wildcard choice.label.clone() fallback instead of translating all 11 Choice variants",
                    )
                )
        for fn_name in ("show_fleet", "apply_first", "apply_saves", "apply_trophies"):
            sig_match = re.search(rf"\bfn\s+{fn_name}\s*\(([^)]*)\)", main_rs, re.DOTALL)
            if sig_match is None:
                findings.append(
                    Finding(882, "DRIFT", main_rel, f"missing view-model function: {fn_name}")
                )
            elif "&Texts" not in sig_match.group(1):
                findings.append(
                    Finding(
                        882,
                        "DRIFT",
                        main_rel,
                        f"{fn_name} does not accept &Texts for localization",
                    )
                )

    lang_rs = _read_text(root, lang_rel)
    if lang_rs is None:
        findings.append(_missing(882, lang_rel))
    else:
        if 'text: "' in lang_rs and 'label: "' in lang_rs:
            if "ternary" not in lang_rs.lower() and "?" not in lang_rs and "expr" not in lang_rs.lower():
                findings.append(
                    Finding(
                        882,
                        "DRIFT",
                        lang_rel,
                        "lang.rs only checks literal text:/label: prefixes instead of full Slint expressions",
                    )
                )
    return findings


def check_issue_872(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    pkg_rel = "packaging/linux/package.sh"
    install_rel = "install.sh"

    cli_hub = _find_first_existing(
        root, ("crates/cli/src/commands/hub.rs", "crates/cli/src/commands.rs")
    )
    if cli_hub is None:
        findings.append(_missing(872, "crates/cli/src/commands/hub.rs"))
    else:
        rel, text = cli_hub
        if "update::update" not in text:
            findings.append(
                Finding(
                    872,
                    "DRIFT",
                    rel,
                    "crates/cli does not call uncharted_core::update::update",
                )
            )

    work_rel = "app/src/work.rs"
    work_rs = _read_text(root, work_rel)
    if work_rs is None:
        findings.append(_missing(872, work_rel))
    elif "update::update" not in work_rs:
        findings.append(
            Finding(
                872,
                "DRIFT",
                work_rel,
                "app/src/work.rs does not call uncharted_core::update::update",
            )
        )

    pkg = _read_text(root, pkg_rel)
    if pkg is None:
        findings.append(_missing(872, pkg_rel))
    else:
        win_readme = _read_text(root, "packaging/windows/README-Uncharted.txt") or ""
        app_code = work_rs or ""
        cli_code = cli_hub[1] if cli_hub is not None else ""
        combined_consumers = app_code + "\n" + cli_code
        for flag in ("LINUX_BUILD", "NO_UPDATE_CHECK"):
            if (flag in pkg or flag in win_readme) and flag not in combined_consumers:
                findings.append(
                    Finding(
                        872,
                        "DRIFT",
                        pkg_rel,
                        f"{flag} is emitted by packaging/docs but never read in app/ or crates/",
                    )
                )

    install = _read_text(root, install_rel)
    if install is None:
        findings.append(_missing(872, install_rel))
    else:
        if "spacepepperoni/uncharted_Linux" in install:
            findings.append(
                Finding(
                    872,
                    "DRIFT",
                    install_rel,
                    "stale repo slug spacepepperoni/uncharted_Linux found in install.sh",
                )
            )
        if "iannitram/Uncharted-Universal" not in install:
            findings.append(
                Finding(
                    872,
                    "DRIFT",
                    install_rel,
                    "install.sh must reference iannitram/Uncharted-Universal",
                )
            )
    return findings


def check_issue_855(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    build_rel = "build.sh"
    host_rel = "android/scripts/run_host_cpp_tests.sh"
    ci_entry = _find_first_existing(
        root, (".github/workflows/check.yml", "docs/ci-workflows-unblock-patch.md")
    )

    build_sh = _read_text(root, build_rel)
    if build_sh is None:
        findings.append(_missing(855, build_rel))
    else:
        for test_src in (
            "tests/test_android_vulkan_loader.cpp",
            "android/test_save_relay_bridge.cpp",
        ):
            if test_src not in build_sh:
                findings.append(
                    Finding(
                        855,
                        "DRIFT",
                        build_rel,
                        f"build.sh --test does not wire {test_src}",
                    )
                )

    host_sh = _read_text(root, host_rel)
    if host_sh is None:
        findings.append(_missing(855, host_rel))
    else:
        if "test_android_vulkan_loader.cpp" not in host_sh:
            findings.append(
                Finding(
                    855,
                    "DRIFT",
                    host_rel,
                    "run_host_cpp_tests.sh missing test_android_vulkan_loader.cpp",
                )
            )
        if "test_save_relay_bridge.cpp" not in host_sh:
            findings.append(
                Finding(
                    855,
                    "DRIFT",
                    host_rel,
                    "run_host_cpp_tests.sh missing test_save_relay_bridge.cpp",
                )
            )
        if "test_save_relay_real.cpp" not in host_sh or "libsave_relay.a" not in host_sh:
            findings.append(
                Finding(
                    855,
                    "DRIFT",
                    host_rel,
                    "run_host_cpp_tests.sh must wire test_save_relay_real.cpp when libsave_relay.a is present",
                )
            )

    if ci_entry is None:
        findings.append(_missing(855, ".github/workflows/check.yml"))
    else:
        ci_rel, ci_text = ci_entry
        if (
            "run_host_cpp_tests.sh" not in ci_text
            and "test_save_relay_bridge.cpp" not in ci_text
        ):
            findings.append(
                Finding(
                    855,
                    "DRIFT",
                    ci_rel,
                    "Android CI does not invoke run_host_cpp_tests.sh or test_save_relay_bridge.cpp",
                )
            )
    return findings


def check_issue_854(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    build_rel = "android/scripts/build_apks.sh"
    stage_rel = "android/scripts/stage_dropbox_game.sh"
    cli_hub_rel = "crates/cli/src/commands/hub.rs"

    build_sh = _read_text(root, build_rel)
    if build_sh is None:
        findings.append(_missing(854, build_rel))
    else:
        if "uncharted-$game-thin.apk" in build_sh or "uncharted-${game}-thin.apk" in build_sh:
            findings.append(
                Finding(
                    854,
                    "DRIFT",
                    build_rel,
                    "hardcoded unversioned uncharted-$game-thin.apk output; use versioned naming",
                )
            )
        if re.search(r"keytool\s+-genkey.*debug\.keystore", build_sh, re.IGNORECASE):
            findings.append(
                Finding(
                    854,
                    "DRIFT",
                    build_rel,
                    "ephemeral debug keystore generation breaks SharedTokenProvider across u1/u2/u3",
                )
            )

    manifest_entry = _find_first_existing(
        root,
        (
            "android/apk/manifests/u1/AndroidManifest.xml.in",
            "android/apk/manifests/u1/AndroidManifest.xml",
        ),
    )
    if manifest_entry is None:
        findings.append(_missing(854, "android/apk/manifests/u1/AndroidManifest.xml"))
    else:
        m_rel, m_text = manifest_entry
        if 'versionCode="1"' in m_text and 'versionName="0.3.15"' in m_text:
            findings.append(
                Finding(
                    854,
                    "DRIFT",
                    m_rel,
                    "static versionCode=\"1\" and versionName=\"0.3.15\" must be parameterized",
                )
            )

    scan_entry = _find_first_existing(
        root, ("tools/check_no_game_data.sh", "tools/check_apk_no_game_data.py")
    )
    if scan_entry is None:
        findings.append(_missing(854, "tools/check_no_game_data.sh"))
    else:
        s_rel, s_text = scan_entry
        if ".apk" not in s_text.lower() and "apk" not in s_text.lower():
            findings.append(
                Finding(
                    854,
                    "DRIFT",
                    s_rel,
                    "no-game-data scan does not cover .apk archives",
                )
            )

    stage_sh = _read_text(root, stage_rel)
    if stage_sh is None:
        findings.append(_missing(854, stage_rel))
    else:
        req_artifacts = ("boot-linked.bin", "content.bin", "patches.bin", "install.json")
        missing_art = [art for art in req_artifacts if art not in stage_sh]
        if missing_art:
            findings.append(
                Finding(
                    854,
                    "DRIFT",
                    stage_rel,
                    f"stage_dropbox_game.sh missing prepared artifact checks: {', '.join(missing_art)}",
                )
            )

    core_hub = _find_first_existing(
        root, ("crates/core/src/hub.rs", "crates/core/src/hub/service.rs")
    )
    if core_hub is None:
        findings.append(_missing(854, "crates/core/src/hub.rs"))
    else:
        ch_rel, ch_text = core_hub
        if "AndroidHubManifest" not in ch_text and "hub_android" not in ch_text:
            findings.append(
                Finding(
                    854,
                    "DRIFT",
                    ch_rel,
                    "AndroidHubManifest / hub_android missing from core hub service",
                )
            )

    cli_hub = _read_text(root, cli_hub_rel)
    if cli_hub is None:
        findings.append(_missing(854, cli_hub_rel))
    elif "AndroidHubManifest" not in cli_hub and "hub_android" not in cli_hub:
        findings.append(
            Finding(
                854,
                "DRIFT",
                cli_hub_rel,
                "AndroidHubManifest / hub_android not wired in crates/cli/src/commands/hub.rs",
            )
        )
    return findings


def check_issue_249(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    manifest_rels = (
        "packaging/save-relay/uncharted-1.json",
        "packaging/save-relay/uncharted-2.json",
        "packaging/save-relay/uncharted-3.json",
    )
    seen_ids: dict[str, str] = {}
    for rel in manifest_rels:
        raw = _read_text(root, rel)
        if raw is None:
            findings.append(_missing(249, rel))
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            findings.append(Finding(249, "ERROR", rel, f"invalid JSON: {exc}"))
            continue
        game_id = str(data.get("game_id") or data.get("id") or "").strip()
        if not game_id:
            findings.append(Finding(249, "DRIFT", rel, "missing per-title game_id"))
        elif game_id in seen_ids:
            findings.append(
                Finding(
                    249,
                    "DRIFT",
                    rel,
                    f"duplicate game_id '{game_id}' also used in {seen_ids[game_id]}",
                )
            )
        else:
            seen_ids[game_id] = rel
        raw_low = raw.lower()
        if "slot" not in raw_low and "save" not in raw_low:
            findings.append(
                Finding(249, "DRIFT", rel, "manifest missing slot-aware save path configuration")
            )

    lock_rels = (
        "android/components.lock.json",
        "packaging/save-relay/components.lock.json",
    )
    expected_ref = "v1.0.0-rc.3"
    expected_sha = "1bb84b888f43c531afe3181b0888098979df71cb"
    for rel in lock_rels:
        raw = _read_text(root, rel)
        if raw is None:
            findings.append(_missing(249, rel))
            continue
        if expected_ref not in raw or expected_sha not in raw:
            findings.append(
                Finding(
                    249,
                    "DRIFT",
                    rel,
                    f"save-relay lockfile must pin {expected_ref} ({expected_sha})",
                )
            )
        if "sha256" not in raw.lower() or "license" not in raw.lower():
            findings.append(
                Finding(
                    249,
                    "DRIFT",
                    rel,
                    "save-relay lockfile missing sha256 or license tracking fields",
                )
            )

    launch_rel = "crates/core/src/launch.rs"
    launch = _read_text(root, launch_rel)
    if launch is None:
        findings.append(_missing(249, launch_rel))
    else:
        launch_low = launch.lower()
        if "pull" not in launch_low or "push" not in launch_low:
            findings.append(
                Finding(
                    249,
                    "DRIFT",
                    launch_rel,
                    "launch.rs missing pre-launch pull and post-quit push Save Relay hooks",
                )
            )
    return findings


def audit_root(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_issue_940(root))
    findings.extend(check_issue_915(root))
    findings.extend(check_issue_882(root))
    findings.extend(check_issue_872(root))
    findings.extend(check_issue_855(root))
    findings.extend(check_issue_854(root))
    findings.extend(check_issue_249(root))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 60 (Wave 4) invariants (#940, #915, #882, #872, #855, #854, #249)."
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
        help="Emit findings as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on DRIFT findings as well as ERROR findings.",
    )
    args = parser.parse_args(argv)

    findings = audit_root(args.root)
    if args.json:
        payload = {
            "issues": list(ISSUES),
            "finding_count": len(findings),
            "findings": [f.to_dict() for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity}] #{f.issue} {f.file}: {f.message}")

    has_error = any(f.severity == "ERROR" for f in findings)
    has_drift = any(f.severity == "DRIFT" for f in findings)
    if args.strict:
        return 1 if (has_error or has_drift) else 0
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
