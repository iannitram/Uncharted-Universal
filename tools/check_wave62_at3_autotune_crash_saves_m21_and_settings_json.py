# Teaching guide — What it does: Read-only auditor for Wave 62 Wave 2 issues (#173, #166, #165, #1022, #433, #436, #921).
# How it fits: Verifies AT3 benchmark, M5 auto-tune, crash help, per-game save isolation, M21 resolution/resize, and atomic settings.json.
# What to read next: tests/test_wave62_at3_autotune_crash_saves_m21_and_settings_json.py and docs/wave62-at3-autotune-m21-settings-and-apple-metal-sidestore-plan.md.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Callable, Iterable, Sequence

ISSUES: tuple[int, ...] = (173, 166, 165, 1022, 433, 436, 921)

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
            # Rust lifetime guard: 'a, 'static, &'a mut T have no closing quote after 1 char or escape.
            if i + 1 < n and text[i + 1] == "\\":
                # Escaped char literal like '\n', '\x41', '\u{...}'.
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    out.append(" " * (j - i + 1))
                    i = j + 1
                    continue
            elif i + 2 < n and text[i + 2] == "'":
                # Single-character literal like 'x'.
                out.append("   ")
                i += 3
                continue
            # Otherwise treat as Rust lifetime marker and preserve it safely.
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


def audit_173_benchmark(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bench = repo_root / "crates/runtime/src/benchmark.rs"
    pad = _first_existing(repo_root, ("crates/runtime/src/pad.rs", "crates/runtime/src/pad/mod.rs"))
    tune = repo_root / "crates/core/src/tune.rs"

    if not bench.is_file():
        findings.append(Finding(173, "error", "BENCH_FILE_MISSING", "crates/runtime/src/benchmark.rs", "Missing runtime benchmark module."))
    else:
        _check_hygiene(173, bench, repo_root, findings)
        btext = _read_text(bench)
        if "BB_BENCHMARK" not in btext:
            findings.append(Finding(173, "error", "BENCH_ENV_MISSING", "crates/runtime/src/benchmark.rs", "Missing BB_BENCHMARK env parsing."))
        required_keys = (
            "game",
            "seconds",
            "settings",
            "frame_ms",
            "p50",
            "p95",
            "p99",
            "avg_fps",
            "vram_peak_mib",
            "stalls_over_40ms",
            "ended",
        )
        missing_keys = [k for k in required_keys if k not in btext]
        if missing_keys:
            findings.append(
                Finding(
                    173,
                    "error",
                    "BENCH_SCHEMA_INCOMPLETE",
                    "crates/runtime/src/benchmark.rs",
                    f"Missing benchmark.json schema keys: {', '.join(missing_keys)}.",
                )
            )
        if not ('"ok"' in btext and '"crash"' in btext):
            findings.append(
                Finding(
                    173,
                    "error",
                    "BENCH_ENDED_VALUES_MISSING",
                    "crates/runtime/src/benchmark.rs",
                    'benchmark.json ended field must support both "ok" and "crash".',
                )
            )

    if pad is None:
        findings.append(Finding(173, "error", "BENCH_PAD_MISSING", "crates/runtime/src/pad.rs", "Missing pad input module for scripted camera."))
    else:
        _check_hygiene(173, pad, repo_root, findings)
        ptext = _read_text(pad).lower()
        if not any(tok in ptext for tok in ("scripted", "benchmark", "deterministic")):
            findings.append(
                Finding(
                    173,
                    "error",
                    "BENCH_PAD_SCRIPT_MISSING",
                    pad.relative_to(repo_root).as_posix(),
                    "Pad module lacks deterministic scripted camera benchmark path.",
                )
            )

    if not tune.is_file():
        findings.append(Finding(173, "error", "BENCH_TUNE_MISSING", "crates/core/src/tune.rs", "Missing auto-tune consumer for benchmark.json."))
    else:
        _check_hygiene(173, tune, repo_root, findings)
        ttext = _read_text(tune)
        if "benchmark.json" not in ttext and "Benchmark" not in ttext:
            findings.append(Finding(173, "error", "BENCH_TUNE_CONSUMER_MISSING", "crates/core/src/tune.rs", "tune.rs does not consume benchmark.json."))
        if not re.search(r"(?:0\.05|5(?:\.0)?\s*%|\b5\b.*repeat|repeat.*\b5\b)", ttext, re.IGNORECASE):
            findings.append(Finding(173, "warning", "BENCH_REPEATABILITY_GATE_MISSING", "crates/core/src/tune.rs", "Missing <= 5% repeatability gate in tune.rs."))

    return findings


def audit_166_autotune(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    tune = repo_root / "crates/core/src/tune.rs"
    dump = repo_root / "crates/core/src/dump.rs"
    recipe = repo_root / "crates/core/src/recipe.rs"
    settings = repo_root / "app/src/vm/settings.rs"

    for p, rel in (
        (tune, "crates/core/src/tune.rs"),
        (dump, "crates/core/src/dump.rs"),
        (recipe, "crates/core/src/recipe.rs"),
        (settings, "app/src/vm/settings.rs"),
    ):
        if not p.is_file():
            findings.append(Finding(166, "error", "AUTOTUNE_FILE_MISSING", rel, f"Missing required file {rel}."))
        else:
            _check_hygiene(166, p, repo_root, findings)

    if tune.is_file():
        ttext = _read_text(tune)
        cards = ("Handheld 30", "Balanced 60", "Max quality", "Custom")
        missing_cards = [c for c in cards if c.lower() not in ttext.lower()]
        if missing_cards:
            findings.append(
                Finding(166, "error", "AUTOTUNE_CARDS_MISSING", "crates/core/src/tune.rs", f"Missing outcome cards: {', '.join(missing_cards)}.")
            )
        has_vram_gate = ("6144" in ttext or "6 * 1024" in ttext or re.search(r"\b6\s*GB\b", ttext, re.IGNORECASE))
        if not has_vram_gate:
            findings.append(Finding(166, "error", "AUTOTUNE_VRAM_GATE_MISSING", "crates/core/src/tune.rs", "Missing < 6 GB (6144 MiB) VRAM hardware gate."))
        if not re.search(r"integrated|igpu", ttext, re.IGNORECASE) or not re.search(r"discrete|dgpu", ttext, re.IGNORECASE):
            findings.append(Finding(166, "warning", "AUTOTUNE_IGPU_WARNING_MISSING", "crates/core/src/tune.rs", "Missing integrated GPU warning when discrete GPU exists."))

    if settings.is_file():
        stext = _read_text(settings)
        if not any(tok in stext.lower() for tok in ("handheld 30", "balanced 60", "max quality", "--probe", "probe")):
            findings.append(Finding(166, "warning", "AUTOTUNE_SETTINGS_UI_MISSING", "app/src/vm/settings.rs", "Settings VM missing outcome card or --probe wiring."))

    if dump.is_file():
        dtext = _read_text(dump)
        for label, pattern in (
            ("wrong revision (1.02 vs 01.00)", r"1\.02|01\.00|revision"),
            ("Itemzflow SELF/ELF mismatch", r"itemzflow|self.*elf|elf.*self"),
            ("merged DLC", r"merged.*dlc|dlc"),
        ):
            if not re.search(pattern, dtext, re.IGNORECASE):
                findings.append(Finding(166, "error", "DUMP_CHECK_REFUSAL_MISSING", "crates/core/src/dump.rs", f"dump::check missing M11 refusal for {label}."))

    if recipe.is_file():
        rtext = _read_text(recipe)
        if "where.json" not in rtext and "chapter" not in rtext.lower():
            findings.append(Finding(166, "error", "RECIPE_LOCATION_TOGGLES_MISSING", "crates/core/src/recipe.rs", "recipe.rs missing location-scoped toggles driven by where.json."))

    return findings


def audit_165_crash_help(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    savedata = repo_root / "crates/runtime/src/savedata.rs"
    fault = _first_existing(repo_root, ("crates/runtime/src/loader/entry.rs", "crates/runtime/src/fault.rs"))
    logs = repo_root / "crates/core/src/logs.rs"
    known_issues = repo_root / "crates/core/data/known_issues.json"

    if not savedata.is_file():
        findings.append(Finding(165, "error", "CRASH_SAVEDATA_MISSING", "crates/runtime/src/savedata.rs", "Missing savedata.rs for where.json generation."))
    else:
        _check_hygiene(165, savedata, repo_root, findings)
        stext = _read_text(savedata)
        if "where.json" not in stext:
            findings.append(Finding(165, "error", "CRASH_WHERE_JSON_MISSING", "crates/runtime/src/savedata.rs", "savedata.rs does not emit where.json."))
        if not all(k in stext.lower() for k in ("title", "subtitle", "detail")):
            findings.append(Finding(165, "error", "CRASH_WHERE_FIELDS_MISSING", "crates/runtime/src/savedata.rs", "where.json must include title, subtitle, and detail metadata only."))

    if fault is None:
        findings.append(Finding(165, "error", "CRASH_FAULT_MISSING", "crates/runtime/src/fault.rs", "Missing loader/entry.rs or fault.rs crash handler."))
    else:
        _check_hygiene(165, fault, repo_root, findings)
        ftext = _read_text(fault)
        if not re.search(r"signature|crash_sig|one.line", ftext, re.IGNORECASE):
            findings.append(Finding(165, "error", "CRASH_SIGNATURE_MISSING", fault.relative_to(repo_root).as_posix(), "Missing single-line crash signature emission."))

    if not logs.is_file():
        findings.append(Finding(165, "error", "CRASH_LOGS_MISSING", "crates/core/src/logs.rs", "Missing logs.rs with KnownIssue definition."))
    else:
        _check_hygiene(165, logs, repo_root, findings)
        ltext = _read_text(logs)
        if "playthrough.jsonl" not in ltext:
            findings.append(Finding(165, "error", "CRASH_PLAYTHROUGH_JSONL_MISSING", "crates/core/src/logs.rs", "logs.rs missing playthrough.jsonl appender."))
        if "KnownIssue" not in ltext:
            findings.append(Finding(165, "error", "CRASH_KNOWN_ISSUE_STRUCT_MISSING", "crates/core/src/logs.rs", "Missing KnownIssue struct in logs.rs."))
        else:
            for field, alt in (("toggle", None), ("build", "fixed_in"), ("issue_url", "link")):
                if field not in ltext and (alt is None or alt not in ltext):
                    findings.append(
                        Finding(
                            165,
                            "error",
                            "CRASH_KNOWN_ISSUE_FIELD_MISSING",
                            "crates/core/src/logs.rs",
                            f"KnownIssue missing required extended field '{field}'" + (f" (or '{alt}')" if alt else "") + ".",
                        )
                    )

    if not known_issues.is_file():
        findings.append(Finding(165, "error", "CRASH_KNOWN_ISSUES_JSON_MISSING", "crates/core/data/known_issues.json", "Missing known_issues.json."))
    else:
        _check_hygiene(165, known_issues, repo_root, findings)
        try:
            data = json.loads(_read_text(known_issues))
        except json.JSONDecodeError as exc:
            findings.append(Finding(165, "error", "CRASH_KNOWN_ISSUES_INVALID_JSON", "crates/core/data/known_issues.json", f"Invalid JSON: {exc}"))
        else:
            entries = data if isinstance(data, list) else data.get("issues", [])
            if not entries:
                findings.append(Finding(165, "warning", "CRASH_KNOWN_ISSUES_EMPTY", "crates/core/data/known_issues.json", "known_issues.json contains no entries."))
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if "toggle" not in entry or not ("build" in entry or "fixed_in" in entry) or not ("issue_url" in entry or "link" in entry):
                    findings.append(
                        Finding(
                            165,
                            "error",
                            "CRASH_KNOWN_ISSUE_ENTRY_INCOMPLETE",
                            "crates/core/data/known_issues.json",
                            f"Entry '{entry.get('id', '?')}' lacks toggle, build/fixed_in, or issue_url/link.",
                        )
                    )
                    break

    return findings


def audit_1022_save_isolation(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    saves = repo_root / "crates/core/src/saves.rs"
    if not saves.is_file():
        findings.append(Finding(1022, "error", "SAVES_RS_MISSING", "crates/core/src/saves.rs", "Missing crates/core/src/saves.rs."))
    else:
        _check_hygiene(1022, saves, repo_root, findings)
        stext = _read_text(saves)
        has_u_ids = all(tok in stext for tok in ('"u1"', '"u2"', '"u3"'))
        has_sd_ids = all(tok in stext for tok in ("SAVEDATA01", "SAVEDATA02", "SAVEDATA03"))
        if not (has_u_ids or has_sd_ids):
            findings.append(
                Finding(1022, "error", "SAVES_PER_GAME_ISOLATION_MISSING", "crates/core/src/saves.rs", "saves.rs lacks isolated per-game u1/u2/u3 or SAVEDATA01/02/03 prefixes.")
            )
        if re.search(r"shared_save_dir|common_save_dir", stext, re.IGNORECASE):
            findings.append(Finding(1022, "error", "SAVES_SHARED_DIR_FORBIDDEN", "crates/core/src/saves.rs", "saves.rs must not share save directories across games."))

    game_specs = (
        ("packaging/save-relay/uncharted-1.json", ("SAVEDATA01", "u1"), ("SAVEDATA02", "SAVEDATA03")),
        ("packaging/save-relay/uncharted-2.json", ("SAVEDATA02", "u2"), ("SAVEDATA01", "SAVEDATA03")),
        ("packaging/save-relay/uncharted-3.json", ("SAVEDATA03", "u3"), ("SAVEDATA01", "SAVEDATA02")),
    )
    for rel, required_tokens, forbidden_tokens in game_specs:
        p = repo_root / rel
        if not p.is_file():
            findings.append(Finding(1022, "error", "RELAY_JSON_MISSING", rel, f"Missing per-game save-relay config {rel}."))
            continue
        _check_hygiene(1022, p, repo_root, findings)
        raw = _read_text(p)
        if not any(tok in raw for tok in required_tokens):
            findings.append(Finding(1022, "error", "RELAY_PREFIX_MISSING", rel, f"{rel} does not scope patterns to its own game prefix."))
        for bad in forbidden_tokens:
            if bad in raw:
                findings.append(Finding(1022, "error", "RELAY_CROSS_GAME_LEAK", rel, f"{rel} references sibling game prefix {bad}."))

    return findings


def audit_433_safe_area_hud(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    aspect = repo_root / "crates/core/src/aspect.rs"
    gpu_file = _first_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
            "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        ),
    )
    doc = repo_root / "docs/resolution.md"

    if not aspect.is_file():
        findings.append(Finding(433, "error", "ASPECT_RS_MISSING", "crates/core/src/aspect.rs", "Missing aspect.rs."))
    else:
        _check_hygiene(433, aspect, repo_root, findings)
        atext = _read_text(aspect)
        if "safe_area" not in atext:
            findings.append(Finding(433, "error", "ASPECT_SAFE_AREA_MISSING", "crates/core/src/aspect.rs", "aspect.rs missing safe_area calculation."))
        missing_aspects = [a for a in ("6:5", "3:2", "16:9", "16:10") if a not in atext and a.replace(":", " / ") not in atext and a.replace(":", "/") not in atext]
        if missing_aspects:
            findings.append(Finding(433, "error", "ASPECT_RATIOS_INCOMPLETE", "crates/core/src/aspect.rs", f"Missing aspect targets: {', '.join(missing_aspects)}."))

    if gpu_file is None:
        findings.append(
            Finding(433, "error", "GPU_SAFE_AREA_FILE_MISSING", "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h", "Missing GPU presenter/resolution header.")
        )
    else:
        _check_hygiene(433, gpu_file, repo_root, findings)
        gtext = _read_text(gpu_file)
        if "safe_area" not in gtext:
            findings.append(
                Finding(433, "error", "GPU_SAFE_AREA_UNUSED", gpu_file.relative_to(repo_root).as_posix(), "GPU UI/post-pass does not consume safe_area.")
            )

    if not doc.is_file():
        findings.append(Finding(433, "error", "RESOLUTION_DOC_MISSING", "docs/resolution.md", "Missing docs/resolution.md."))
    else:
        _check_hygiene(433, doc, repo_root, findings)
        dtext = _read_text(doc)
        if "M21b" not in dtext or "safe" not in dtext.lower():
            findings.append(Finding(433, "error", "RESOLUTION_DOC_M21B_MISSING", "docs/resolution.md", "docs/resolution.md missing M21b safe-area anchoring documentation."))

    return findings


def audit_436_live_resize(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    display = repo_root / "crates/runtime/src/display.rs"
    presenter = repo_root / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    doc = repo_root / "docs/resolution.md"

    if not display.is_file():
        findings.append(Finding(436, "error", "DISPLAY_RS_MISSING", "crates/runtime/src/display.rs", "Missing crates/runtime/src/display.rs."))
    else:
        _check_hygiene(436, display, repo_root, findings)
        dtext = _read_text(display)
        if "needs_restart" not in dtext and "restart_prompt" not in dtext:
            findings.append(Finding(436, "error", "DISPLAY_RESTART_PROMPT_MISSING", "crates/runtime/src/display.rs", "display.rs missing debounced needs_restart / restart prompt."))
        if not ("2092" in dtext and "2208" in dtext):
            findings.append(Finding(436, "warning", "DISPLAY_FOLD_DIMENSIONS_MISSING", "crates/runtime/src/display.rs", "display.rs does not document or test Pixel Fold 2092x1080 -> 2208x1840 resize."))

    if not presenter.is_file():
        findings.append(Finding(436, "error", "PRESENTER_CPP_MISSING", "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp", "Missing vk_presenter.cpp."))
    else:
        _check_hygiene(436, presenter, repo_root, findings)
        ptext = _read_text(presenter)
        if not re.search(r"presenter.*rescale|rescale|resize", ptext, re.IGNORECASE):
            findings.append(Finding(436, "error", "PRESENTER_RESCALE_MISSING", "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp", "vk_presenter.cpp missing live presenter-only rescale handling."))
        if "needs_restart" not in ptext and "debounce" not in ptext.lower():
            findings.append(Finding(436, "warning", "PRESENTER_DEBOUNCE_MISSING", "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp", "vk_presenter.cpp missing debounced restart signaling."))

    if doc.is_file():
        _check_hygiene(436, doc, repo_root, findings)
        if "M21e" not in _read_text(doc):
            findings.append(Finding(436, "warning", "RESOLUTION_DOC_M21E_MISSING", "docs/resolution.md", "docs/resolution.md missing M21e live resize / Pixel Fold documentation."))

    return findings


def audit_921_settings_atomic(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    launch_settings = repo_root / "crates/core/src/launch_settings.rs"
    language = repo_root / "crates/core/src/language.rs"
    store = repo_root / "app/src/settings_store.rs"
    sfile = repo_root / "app/src/settings_file.rs"
    commands = repo_root / "crates/cli/src/commands.rs"

    if not launch_settings.is_file():
        findings.append(Finding(921, "error", "SETTINGS_CORE_MISSING", "crates/core/src/launch_settings.rs", "Missing crates/core/src/launch_settings.rs."))
    else:
        _check_hygiene(921, launch_settings, repo_root, findings)
        ltext = _read_text(launch_settings)
        if not (".tmp" in ltext and "rename" in ltext):
            findings.append(Finding(921, "error", "SETTINGS_ATOMIC_HELPER_MISSING", "crates/core/src/launch_settings.rs", "launch_settings.rs lacks atomic .tmp + rename writer."))

    if sfile.is_file():
        _check_hygiene(921, sfile, repo_root, findings)
        ftext = _read_text(sfile)
        if re.search(r"fs::write\s*\(", ftext) and "rename" not in ftext:
            findings.append(Finding(921, "error", "SETTINGS_NON_ATOMIC_WRITE", "app/src/settings_file.rs", "Non-atomic direct fs::write() overwrite detected in settings_file.rs."))
    else:
        findings.append(Finding(921, "warning", "SETTINGS_FILE_MISSING", "app/src/settings_file.rs", "Missing app/src/settings_file.rs."))

    for p, rel in ((language, "crates/core/src/language.rs"), (store, "app/src/settings_store.rs")):
        if not p.is_file():
            findings.append(Finding(921, "warning", "SETTINGS_CONSUMER_MISSING", rel, f"Missing {rel}."))
        else:
            _check_hygiene(921, p, repo_root, findings)
            ptext = _read_text(p)
            if re.search(r"fs::write\s*\(", ptext) and "rename" not in ptext and "write_atomic" not in ptext:
                findings.append(Finding(921, "error", "SETTINGS_CONSUMER_NON_ATOMIC", rel, f"{rel} performs direct fs::write() without atomic helper."))

    if not commands.is_file():
        findings.append(Finding(921, "error", "CLI_COMMANDS_MISSING", "crates/cli/src/commands.rs", "Missing crates/cli/src/commands.rs."))
    else:
        _check_hygiene(921, commands, repo_root, findings)
        ctext = _read_text(commands)
        if "Choice::from_id" not in ctext:
            findings.append(Finding(921, "error", "CLI_CHOICE_FROM_ID_MISSING", "crates/cli/src/commands.rs", "crates/cli/src/commands.rs must reuse shared prompts::Choice::from_id."))

    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    173: audit_173_benchmark,
    166: audit_166_autotune,
    165: audit_165_crash_help,
    1022: audit_1022_save_isolation,
    433: audit_433_safe_area_hud,
    436: audit_436_live_resize,
    921: audit_921_settings_atomic,
}


def run_audit(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    selected = tuple(ISSUES) if issues is None else tuple(issues)
    results: list[Finding] = []
    for issue in selected:
        auditor = AUDITORS.get(issue)
        if auditor is None:
            raise ValueError(f"Unsupported Wave 2 issue: {issue}")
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
    parser = argparse.ArgumentParser(description="Audit Wave 62 Wave 2 issues.")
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
            "slice": "wave2",
            "issues": list(issues),
            "finding_count": len(findings),
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity.upper()}] #{f.issue} {f.code} {f.path}: {f.message}")
        if not findings:
            print("Wave 62 Wave 2 audit clean: 0 findings.")

    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
