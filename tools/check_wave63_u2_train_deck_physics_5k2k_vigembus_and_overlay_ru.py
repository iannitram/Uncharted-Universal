# Teaching guide — What it does: Read-only auditor for Wave 63 Wave 2 issues (#115, #117, #109, #158, #624, #167, #70).
# How it fits: Verifies U2 train perf stats, 30 Hz Deck physics, iSubMesh assert safety, 5K2K support, ViGEmBus pre-check, Game Mode boundary, and RU overlay translations.
# What to read next: tests/test_wave63_u2_train_deck_physics_5k2k_vigembus_and_overlay_ru.py and docs/wave63-u2-train-5k2k-overlay-ru-and-campaign-gpu-plan.md.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Callable, Iterable, Sequence

ISSUES: tuple[int, ...] = (115, 117, 109, 158, 624, 167, 70)

TITLE_ID_RE = re.compile("CU" + "SA" + r"\d{5}")
LEGACY_DUMP_ROOT_RE = re.compile("dvdroot_" + "ps4", re.IGNORECASE)
FORBIDDEN_LICENSE_RE = re.compile(
    r"(?:" + "GPL-" + "3.0" + "|" + "GPL" + "v3" + "|" + "AG" + "PL" + r")",
    re.IGNORECASE,
)
PRINTF_SPEC_RE = re.compile(r"%(?:%|[-+0 #]*\d*(?:\.\d+)?[hlLzjt]*[diuoxXfFeEgGaAcsp])")
T_PAIR_RE = re.compile(r'\bT\s*\(\s*"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\)')
IMGUI_T_CALL_RE = re.compile(
    r'\bImGui::(?:Checkbox|BeginCombo|Begin)\s*\(\s*T\s*\(\s*"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\)'
)
OVERLAY_RU_AUDIT_LITERALS: tuple[str, ...] = (
    "Sharpening (RCAS)",
    "Live resolution changes",
    "Apply and restart the game",
    "FPS counter in the corner",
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


def _strip_comments_keep_strings(text: str) -> str:
    """Strip C/C++ line and block comments while keeping string literals intact."""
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
            out.append('"')
            i += 1
            while i < n:
                out.append(text[i])
                if text[i] == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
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


def audit_115_u2_train_perf(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    soak = repo_root / "tools/soak.sh"
    ab = repo_root / "tools/ab.sh"
    bcache = _first_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
        ),
    )
    raster = repo_root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    thread = _first_existing(
        repo_root,
        ("crates/runtime/src/thread.rs", "crates/runtime/src/thread/mod.rs"),
    )

    scripts_text: list[str] = []
    for p, rel in ((soak, "tools/soak.sh"), (ab, "tools/ab.sh")):
        if not p.is_file():
            findings.append(Finding(115, "error", "U2_PERF_SCRIPT_MISSING", rel, f"Missing required perf script {rel}."))
        else:
            _check_hygiene(115, p, repo_root, findings)
            scripts_text.append(_read_text(p))

    if scripts_text:
        combined_scripts = "\n".join(scripts_text)
        has_stats = "BB_FRAME_STATS" in combined_scripts
        has_low = bool(re.search(r"1\s*%|p99|1_low|one_percent", combined_scripts, re.IGNORECASE))
        if not has_stats or not has_low:
            findings.append(
                Finding(
                    115,
                    "error",
                    "U2_PERF_FRAME_STATS_MISSING",
                    "tools/soak.sh",
                    "soak.sh/ab.sh must report BB_FRAME_STATS with average and 1% low FPS.",
                )
            )

    required_sources = (
        (bcache, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"),
        (raster if raster.is_file() else None, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"),
        (thread, "crates/runtime/src/thread.rs"),
    )
    combined_src = ""
    for p, rel in required_sources:
        if p is None:
            findings.append(Finding(115, "error", "U2_PERF_FILE_MISSING", rel, f"Missing required U2-PERF file {rel}."))
        else:
            _check_hygiene(115, p, repo_root, findings)
            combined_src += "\n" + _read_text(p)

    all_text = "\n".join(scripts_text) + "\n" + combined_src
    if all_text.strip():
        has_gain_gate = bool(re.search(r"(?:20\s*%|1\.20)", all_text))
        has_fps_cap = bool(re.search(r"\b60\b", all_text))
        if not has_gain_gate or not has_fps_cap:
            findings.append(
                Finding(
                    115,
                    "warning",
                    "U2_PERF_GAIN_GATE_MISSING",
                    "tools/ab.sh",
                    "Missing >= 20% (1.20) gain gate or <= 60 FPS cap guard.",
                )
            )
    return findings


def audit_117_deck_physics(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    time_rs = repo_root / "crates/runtime/src/time.rs"
    run_env = repo_root / "crates/core/src/run_env.rs"
    bcache = repo_root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"

    texts: list[str] = []
    for p, rel in (
        (time_rs, "crates/runtime/src/time.rs"),
        (run_env, "crates/core/src/run_env.rs"),
        (bcache, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"),
    ):
        if not p.is_file():
            findings.append(Finding(117, "error", "DECK_PHYS_FILE_MISSING", rel, f"Missing required physics file {rel}."))
        else:
            _check_hygiene(117, p, repo_root, findings)
            texts.append(_read_text(p))

    if texts:
        combined = "\n".join(texts)
        has_30hz = bool(re.search(r"\b30\b", combined))
        has_readback_or_ray = bool(
            re.search(r"BB_READBACKS|fix_defaults|raycaster|readback", combined, re.IGNORECASE)
        )
        if not has_30hz or not has_readback_or_ray:
            findings.append(
                Finding(
                    117,
                    "error",
                    "DECK_PHYS_30HZ_GUARD_MISSING",
                    "crates/core/src/run_env.rs",
                    "Missing 30 Hz timestep / BB_READBACKS or raycaster-copy guard.",
                )
            )
        if not re.search(r"\b20\s*(?:attempts|jumps|climbs|runs|trials)\b", combined, re.IGNORECASE):
            findings.append(
                Finding(
                    117,
                    "warning",
                    "DECK_PHYS_ATTEMPT_SWEEP_MISSING",
                    "crates/runtime/src/time.rs",
                    "Missing 20-attempt jump/climb velocity verification marker.",
                )
            )
    return findings


def audit_109_u2_isubmesh(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    memory = _first_existing(
        repo_root,
        ("crates/runtime/src/memory.rs", "crates/runtime/src/memory/mod.rs"),
    )
    bcache = repo_root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"

    texts: list[str] = []
    for p, rel in (
        (memory, "crates/runtime/src/memory.rs"),
        (bcache if bcache.is_file() else None, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"),
    ):
        if p is None:
            findings.append(Finding(109, "error", "U2_SUBMESH_FILE_MISSING", rel, f"Missing required U2 streaming file {rel}."))
        else:
            _check_hygiene(109, p, repo_root, findings)
            texts.append(_read_text(p))

    if texts:
        combined = "\n".join(texts)
        if re.search(
            r"(?:suppress_isubmesh|disable_isubmesh|ignore_isubmesh|#\s*if\s+0[^\n]*iSubMesh|//[^\n]*skip[^\n]*iSubMesh)",
            combined,
            re.IGNORECASE,
        ):
            findings.append(
                Finding(
                    109,
                    "error",
                    "U2_SUBMESH_SUPPRESSED",
                    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                    "iSubMesh < m_numSubMeshInstances assertion must never be suppressed or disabled.",
                )
            )
        has_eop = bool(re.search(r"\bEOP\b|end_of_pipe|resource_lifetime|lifetime", combined, re.IGNORECASE))
        has_soak = bool(re.search(r"30\s*(?:min|m\b|minute).*soak|soak.*30\s*(?:min|m\b|minute)", combined, re.IGNORECASE))
        if not has_eop or not has_soak:
            findings.append(
                Finding(
                    109,
                    "warning",
                    "U2_SUBMESH_DIAG_MISSING",
                    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                    "Missing EOP timing/lifetime diagnostics or 30-minute cold/warm 60 Hz soak marker.",
                )
            )
    return findings


def audit_158_5k2k_resolution(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    render_size = repo_root / "crates/core/src/render_size.rs"
    settings = repo_root / "app/src/vm/settings.rs"
    overlay = repo_root / "gpu/shim/bbport_overlay.cpp"

    texts: list[str] = []
    for p, rel in (
        (render_size, "crates/core/src/render_size.rs"),
        (settings, "app/src/vm/settings.rs"),
        (overlay, "gpu/shim/bbport_overlay.cpp"),
    ):
        if not p.is_file():
            findings.append(Finding(158, "error", "RES_5K2K_FILE_MISSING", rel, f"Missing required 5K2K file {rel}."))
        else:
            _check_hygiene(158, p, repo_root, findings)
            txt = _read_text(p)
            texts.append(txt)
            if "5120x2160" not in txt:
                findings.append(
                    Finding(
                        158,
                        "error",
                        "RES_5K2K_UNSUPPORTED",
                        rel,
                        f'"{rel}" does not support 5K2K resolution "5120x2160".',
                    )
                )

    if texts:
        combined = "\n".join(texts)
        if "BB_RESOLUTION" not in combined and "BB_GAME_RES" not in combined:
            findings.append(
                Finding(
                    158,
                    "warning",
                    "RES_5K2K_LOG_ENV_MISSING",
                    "gpu/shim/bbport_overlay.cpp",
                    "Missing BB_RESOLUTION / BB_GAME_RES logging marker.",
                )
            )
    return findings


def audit_624_vigembus_hygiene(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    helper = _first_existing(
        repo_root,
        (
            "tests/win_controller_precheck.ps1",
            "packaging/windows/check_vigembus.ps1",
            "tools/check_vigembus.ps1",
            "crates/core/src/playtest.rs",
        ),
    )
    if helper is None:
        findings.append(
            Finding(
                624,
                "error",
                "VIGEMBUS_HELPER_MISSING",
                "tests/win_controller_precheck.ps1",
                "Missing Windows ViGEmBus pre-check helper script or playtest.rs guard.",
            )
        )
        return findings

    _check_hygiene(624, helper, repo_root, findings)
    rel = helper.relative_to(repo_root).as_posix()
    text = _read_text(helper)
    if not re.search(r"sc(?:\.exe)?\s+query\s+ViGEmBus", text, re.IGNORECASE):
        findings.append(
            Finding(
                624,
                "error",
                "VIGEMBUS_SC_QUERY_MISSING",
                rel,
                'Missing "sc query ViGEmBus" pre-check before unattended controller test.',
            )
        )
    has_events = "1040" in text and "1042" in text
    has_procs = bool(re.search(r"consent\.exe|msiexec\.exe", text, re.IGNORECASE))
    if not has_events or not has_procs:
        findings.append(
            Finding(
                624,
                "warning",
                "VIGEMBUS_MSI_AUDIT_MISSING",
                rel,
                "Missing MsiInstaller event ID 1040/1042 or consent.exe/msiexec.exe cleanup verification.",
            )
        )
    return findings


def audit_167_gamemode_boundary(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    spec = repo_root / "SPEC.md"
    overlay = repo_root / "gpu/shim/bbport_overlay.cpp"
    pad = _first_existing(repo_root, ("crates/runtime/src/pad.rs", "crates/runtime/src/pad/mod.rs"))
    saves = repo_root / "crates/core/src/saves.rs"

    for p, rel in (
        (spec if spec.is_file() else None, "SPEC.md"),
        (overlay if overlay.is_file() else None, "gpu/shim/bbport_overlay.cpp"),
        (pad, "crates/runtime/src/pad.rs"),
        (saves if saves.is_file() else None, "crates/core/src/saves.rs"),
    ):
        if p is None:
            findings.append(Finding(167, "error", "GAMEMODE_FILE_MISSING", rel, f"Missing required Game Mode file {rel}."))
        else:
            _check_hygiene(167, p, repo_root, findings)

    if spec.is_file():
        stext = _read_text(spec)
        if not ("#167" in stext and re.search(r"after-1\.0|won't|wont", stext, re.IGNORECASE)):
            findings.append(
                Finding(
                    167,
                    "error",
                    "GAMEMODE_BOUNDARY_MISSING",
                    "SPEC.md",
                    "SPEC.md must record #167 inside the after-1.0 / Won't boundary.",
                )
            )

    if overlay.is_file():
        otext = _read_text(overlay)
        has_nav = bool(re.search(r"Insert|L3\s*\+\s*R3", otext, re.IGNORECASE))
        if not has_nav:
            findings.append(
                Finding(
                    167,
                    "error",
                    "GAMEMODE_NAV_MISSING",
                    "gpu/shim/bbport_overlay.cpp",
                    "Overlay must preserve Insert / L3+R3 ImGui gamepad navigation for 1.0.",
                )
            )
    return findings


def _extract_printf_specs(text: str) -> list[str]:
    return PRINTF_SPEC_RE.findall(text)


def audit_70_overlay_ru(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    overlay = repo_root / "gpu/shim/bbport_overlay.cpp"
    if not overlay.is_file():
        findings.append(
            Finding(70, "error", "OVERLAY_RU_FILE_MISSING", "gpu/shim/bbport_overlay.cpp", "Missing bbport_overlay.cpp.")
        )
        return findings

    _check_hygiene(70, overlay, repo_root, findings)
    raw = _read_text(overlay)
    code = _strip_comments_keep_strings(raw)

    has_helper = bool(re.search(r"const\s+char\s*\*\s*T\s*\(\s*const\s+char\s*\*\s*\w+\s*,\s*const\s+char\s*\*\s*\w+\s*\)", code))
    has_lang_gate = "BB_LANGUAGE" in code and bool(re.search(r'"8"', code))
    if not has_helper or not has_lang_gate:
        findings.append(
            Finding(
                70,
                "error",
                "OVERLAY_RU_FUNC_MISSING",
                "gpu/shim/bbport_overlay.cpp",
                'Missing T(const char* en, const char* ru) helper or BB_LANGUAGE == "8" gate.',
            )
        )

    wrapped_en_literals: set[str] = set()
    for match in T_PAIR_RE.finditer(code):
        en, ru = match.group(1), match.group(2)
        wrapped_en_literals.add(en)
        en_specs = _extract_printf_specs(en)
        ru_specs = _extract_printf_specs(ru)
        if en_specs != ru_specs:
            findings.append(
                Finding(
                    70,
                    "error",
                    "OVERLAY_RU_FORMAT_MISMATCH",
                    "gpu/shim/bbport_overlay.cpp",
                    f'Printf format mismatch in T("{en}", "{ru}"): {en_specs} vs {ru_specs}.',
                )
            )

    for match in IMGUI_T_CALL_RE.finditer(code):
        en = match.group(1)
        if "###" not in en:
            findings.append(
                Finding(
                    70,
                    "error",
                    "OVERLAY_RU_MISSING_STABLE_ID",
                    "gpu/shim/bbport_overlay.cpp",
                    f'Interactive ImGui translated label "{en}" is missing a stable "###" widget ID suffix.',
                )
            )

    for literal in OVERLAY_RU_AUDIT_LITERALS:
        if f'"{literal}"' in code and literal not in wrapped_en_literals:
            findings.append(
                Finding(
                    70,
                    "warning",
                    "OVERLAY_RU_UNWRAPPED_LITERAL",
                    "gpu/shim/bbport_overlay.cpp",
                    f'Hardcoded English UI literal "{literal}" is not wrapped in T(...).',
                )
            )
    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    115: audit_115_u2_train_perf,
    117: audit_117_deck_physics,
    109: audit_109_u2_isubmesh,
    158: audit_158_5k2k_resolution,
    624: audit_624_vigembus_hygiene,
    167: audit_167_gamemode_boundary,
    70: audit_70_overlay_ru,
}


def run_audit(repo_root: Path, issue_filter: set[int] | None = None) -> list[Finding]:
    selected: Iterable[int] = ISSUES if issue_filter is None else [i for i in ISSUES if i in issue_filter]
    findings: list[Finding] = []
    for issue in selected:
        findings.extend(AUDITORS[issue](repo_root))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 63 Wave 2 read-only auditor.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Path to target repository root.")
    parser.add_argument("--issue", type=int, action="append", default=None, help="Audit only specified issue ID (repeatable).")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict-warnings", action="store_true", help="Fail if any warning is reported.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    issue_filter: set[int] | None = None
    if args.issue is not None:
        unknown = [i for i in args.issue if i not in ISSUES]
        if unknown:
            print(f"Unknown issue ID(s): {', '.join(map(str, unknown))}", file=sys.stderr)
            return 2
        issue_filter = set(args.issue)

    findings = run_audit(args.repo_root, issue_filter)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    ok = error_count == 0 and not (args.strict_warnings and warning_count > 0)

    if args.json:
        payload = {
            "issues": list(ISSUES if issue_filter is None else [i for i in ISSUES if i in issue_filter]),
            "ok": ok,
            "finding_count": len(findings),
            "error_count": error_count,
            "warning_count": warning_count,
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity.upper()}] #{f.issue} {f.code} ({f.path}): {f.message}")
        print(f"Summary: {error_count} error(s), {warning_count} warning(s).")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
