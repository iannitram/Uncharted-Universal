# Teaching guide — What it does: Audits Wave 55 Wave 4 core, CLI, and app deduplication, pairing/Steam helpers, playtest pad-token parity, and test fixture hygiene.
# How it fits: Pure stdlib read-only checker for issues #943, #941, #942, #937, #933, #938, #931, #925, and #932 in swarm/wave55-roadmap-build-train.
# What to read next: tests/test_wave55_core_cli_app_dedup_and_runner_parity.py and docs/wave55-core-cli-dedup-release-gates-and-docs-plan.md.
"""Wave 55 Wave 4 static checker for core, CLI, and app deduplication and runner parity."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 55
ISSUES = [943, 941, 942, 937, 933, 938, 931, 925, 932]
CHECKER_ISSUES = ISSUES

EXPECTED_PAD_TOKENS = frozenset(
    {
        "up",
        "down",
        "left",
        "right",
        "cross",
        "circle",
        "square",
        "triangle",
        "l1",
        "r1",
        "l2",
        "r2",
        "l3",
        "r3",
        "options",
        "touch",
    }
)
PAD_TOKEN_RE = re.compile(r'"([a-z0-9_]+)"')
PAD_SECTION_RE = re.compile(r"BB_PAD_FILE|PAD_TOKENS|parse_pad_token|pad_token", re.IGNORECASE)
DOS_DEVICE_NAMES = (
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
)
CORE_HASH_FILES = (
    "crates/core/src/cheats.rs",
    "crates/core/src/bundle.rs",
    "crates/core/src/game_download.rs",
    "crates/core/src/prepare.rs",
    "crates/core/src/hub.rs",
    "crates/core/src/hub_android.rs",
)
SCE_ELF_TOKENS = ("PT_DYNAMIC", "PT_SCE_DYNLIBDATA", "DT_SCE_JMPREL", "DT_SCE_RELA")
GAME_ENTRY_RE = re.compile(
    r'"(u[123])"\s*[,:=][^;\n]{0,80}?"([A-Za-z0-9_.-]+\.(?:bin|elf))"',
    re.IGNORECASE,
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(
    code: str,
    issue: int,
    path: str,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def _extract_pad_tokens(text: str) -> set[str]:
    """Extract recognized BB_PAD_FILE tokens from a Rust source file."""
    found: set[str] = set()
    for match in re.finditer(r"\[([^\]]{1,600})\]", text, re.DOTALL):
        body = match.group(1)
        tokens = set(PAD_TOKEN_RE.findall(body))
        if len(tokens & EXPECTED_PAD_TOKENS) >= 8:
            found.update(tokens & EXPECTED_PAD_TOKENS)
    if found:
        return found
    if PAD_SECTION_RE.search(text):
        for tok in PAD_TOKEN_RE.findall(text):
            if tok in EXPECTED_PAD_TOKENS:
                found.add(tok)
    return found


def _extract_game_exes(text: str) -> dict[str, str]:
    """Extract u1/u2/u3 -> executable filename pairs from a Rust file."""
    mapping: dict[str, str] = {}
    for key, exe in GAME_ENTRY_RE.findall(text):
        mapping[key.lower()] = exe
    return mapping


def audit_tune_bench_settings_dedup(repo_root: Path) -> list[dict[str, Any]]:
    """#943: Verify bench_from_reports uses tune::parse_bench and dead tune helpers are retired."""
    findings: list[dict[str, Any]] = []

    settings_rs = repo_root / "app" / "src" / "vm" / "settings.rs"
    if settings_rs.is_file():
        text = _read_text(settings_rs)
        if "bench_from_reports" in text:
            if "tune::parse_bench" not in text and "parse_bench(" not in text:
                findings.append(
                    _finding(
                        "SETTINGS_BENCH_BYPASSES_PARSE_BENCH",
                        943,
                        "app/src/vm/settings.rs",
                        "bench_from_reports must route through tune::parse_bench to enforce game match and finite positive metrics.",
                    )
                )
            if 'r["avg_fps"].as_f64()' in text:
                findings.append(
                    _finding(
                        "SETTINGS_RAW_UNVALIDATED_AVG_FPS",
                        943,
                        "app/src/vm/settings.rs",
                        "Raw unvalidated r[\"avg_fps\"].as_f64() found; route through tune::parse_bench to reject NaN/non-positive values.",
                    )
                )
            if "is_finite()" not in text and "tune::parse_bench" not in text:
                findings.append(
                    _finding(
                        "SETTINGS_BENCH_MISSING_FINITE_CHECK",
                        943,
                        "app/src/vm/settings.rs",
                        "bench_from_reports lacks finite-positive validation for avg_fps/seconds/frame_ms/vram.",
                    )
                )

    tune_rs = repo_root / "crates" / "core" / "src" / "tune.rs"
    offered_upscalers: set[str] = set()
    if tune_rs.is_file():
        text = _read_text(tune_rs)
        for dead_fn in ("fn bench_from(", "fn cards_from(", "fn pick("):
            if dead_fn in text:
                findings.append(
                    _finding(
                        "TUNE_DEAD_LEGACY_HELPER",
                        943,
                        "crates/core/src/tune.rs",
                        f"Legacy helper {dead_fn.rstrip('(')} should be retired or folded into pick_for.",
                    )
                )
        if "fn pick_for(" not in text:
            findings.append(
                _finding(
                    "TUNE_PICK_FOR_MISSING",
                    943,
                    "crates/core/src/tune.rs",
                    "Expected canonical tune::pick_for helper in crates/core/src/tune.rs.",
                )
            )
        if "pub fn parse_bench(" in text or "fn parse_bench(" in text:
            for metric in ("avg_fps", "seconds", "frame_ms", "vram"):
                if metric not in text:
                    findings.append(
                        _finding(
                            "TUNE_PARSE_BENCH_MISSING_METRIC",
                            943,
                            "crates/core/src/tune.rs",
                            f"tune::parse_bench should validate metric '{metric}' as finite positive.",
                        )
                    )
        upscaler_match = re.search(r"fn\s+upscalers\b.*?\}", text, re.DOTALL)
        if upscaler_match:
            for tok in re.findall(r'"([a-z0-9_]+)"', upscaler_match.group(0)):
                offered_upscalers.add(tok.lower())

    for label_rel in ("app/src/vm/settings.rs", "app/src/pages.rs", "crates/core/src/tune.rs"):
        label_path = repo_root / label_rel
        if not label_path.is_file():
            continue
        text = _read_text(label_path)
        label_match = re.search(r"fn\s+upscaler_label\b.*?\n\}", text, re.DOTALL)
        if label_match:
            body = label_match.group(0)
            for unreachable in ("fsr411", "xess"):
                if f'"{unreachable}"' in body and unreachable not in offered_upscalers:
                    findings.append(
                        _finding(
                            "TUNE_UNREACHABLE_UPSCALER_LABEL",
                            943,
                            label_rel,
                            f"upscaler_label contains unreachable arm \"{unreachable}\" not offered by core::tune::upscalers.",
                        )
                    )

    return findings


def audit_saves_synced_walk_and_copy_tree_dedup(repo_root: Path) -> list[dict[str, Any]]:
    """#941: Verify unused SaveLayout/split_saves retirement, shared synced_files, and no duplicate copy_tree."""
    findings: list[dict[str, Any]] = []

    saves_rs = repo_root / "crates" / "core" / "src" / "saves.rs"
    if saves_rs.is_file():
        text = _read_text(saves_rs)
        for retired in (
            "pub fn split_saves",
            "pub enum SaveLayout",
            "pub struct SaveLayout",
            "pub fn windows_save_dir",
            "pub fn relay_saves_dir_for_layout",
            "pub fn mapping_for_layout",
        ):
            if retired in text:
                findings.append(
                    _finding(
                        "SAVES_RETIRED_PUBLIC_API_PRESENT",
                        941,
                        "crates/core/src/saves.rs",
                        f"Unused saves API '{retired}' should be retired from the public surface.",
                    )
                )

    walk_dupes = 0
    for rel in ("crates/core/src/backup.rs", "crates/core/src/update.rs"):
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        uses_shared = "synced_files(" in text
        has_raw_walk = "saves::is_synced" in text and "read_dir(" in text
        if has_raw_walk and not uses_shared:
            walk_dupes += 1
            findings.append(
                _finding(
                    "SAVES_DUPLICATE_SYNCED_WALK",
                    941,
                    rel,
                    "Duplicates recursive read_dir walk + saves::is_synced instead of calling shared synced_files(game, save_root).",
                )
            )
    if walk_dupes == 0:
        backup_rs = repo_root / "crates" / "core" / "src" / "backup.rs"
        update_rs = repo_root / "crates" / "core" / "src" / "update.rs"
        if backup_rs.is_file() and update_rs.is_file():
            b_text = _read_text(backup_rs)
            u_text = _read_text(update_rs)
            if "synced_files(" not in b_text or "synced_files(" not in u_text:
                if "is_synced" in b_text and "is_synced" in u_text:
                    findings.append(
                        _finding(
                            "SAVES_SHARED_SYNCED_FILES_MISSING",
                            941,
                            "crates/core/src/backup.rs",
                            "backup.rs and update.rs must share a single synced_files(game, save_root) helper.",
                        )
                    )

    pages_io = repo_root / "app" / "src" / "pages_io.rs"
    if pages_io.is_file():
        text = _read_text(pages_io)
        if re.search(r"(?<!pub\s)fn\s+copy_tree\s*\(", text):
            findings.append(
                _finding(
                    "APP_PRIVATE_COPY_TREE_DUPLICATE",
                    941,
                    "app/src/pages_io.rs",
                    "Private copy_tree re-implementation in app/src/pages_io.rs; reuse the shared helper.",
                )
            )

    return findings


def audit_pairing_code_hub_and_steam_dedup(repo_root: Path) -> list[dict[str, Any]]:
    """#942: Verify single pairing-code parser, sanitized device_name, unified pull_plan, and shared steam helpers."""
    findings: list[dict[str, Any]] = []

    hub_rs = repo_root / "crates" / "core" / "src" / "hub.rs"
    if hub_rs.is_file():
        text = _read_text(hub_rs)
        if "fn parse_pairing_code(" not in text:
            findings.append(
                _finding(
                    "HUB_PARSE_PAIRING_CODE_MISSING",
                    942,
                    "crates/core/src/hub.rs",
                    "Expected canonical hub::parse_pairing_code helper (strips whitespace/hyphens, requires 6 ASCII digits).",
                )
            )
        if "fn device_name(" in text:
            if "64" not in text or "BB_DEVICE_NAME" not in text or "is_control" not in text:
                findings.append(
                    _finding(
                        "HUB_DEVICE_NAME_UNSANITIZED",
                        942,
                        "crates/core/src/hub.rs",
                        "device_name helper must enforce <= 64 chars, strip control chars, and honor BB_DEVICE_NAME.",
                    )
                )

    setup_rs = repo_root / "crates" / "cli" / "src" / "setup.rs"
    if setup_rs.is_file():
        text = _read_text(setup_rs)
        if re.search(r"fn\s+pairing_code\s*\(", text):
            findings.append(
                _finding(
                    "DUPLICATE_PAIRING_CODE_PARSER",
                    942,
                    "crates/cli/src/setup.rs",
                    "setup::pairing_code duplicates hub::parse_pairing_code.",
                )
            )

    cli_hub_rs = repo_root / "crates" / "cli" / "src" / "commands" / "hub.rs"
    if cli_hub_rs.is_file():
        text = _read_text(cli_hub_rs)
        if "fn pair_plan(" in text and "parse_pairing_code" not in text:
            findings.append(
                _finding(
                    "DUPLICATE_PAIRING_CODE_PARSER",
                    942,
                    "crates/cli/src/commands/hub.rs",
                    "commands/hub.rs::pair_plan must call hub::parse_pairing_code instead of re-implementing parsing.",
                )
            )
        has_cfg_hub = '#[cfg(feature = "hub")]' in text
        has_cfg_not_hub = '#[cfg(not(feature = "hub"))]' in text
        if has_cfg_hub and has_cfg_not_hub:
            if text.count("fn pull_plan(") > 1 or text.count("fn install_staged_games(") > 1:
                findings.append(
                    _finding(
                        "HUB_CFG_SPLIT_DUPLICATE_PULL_PLAN",
                        942,
                        "crates/cli/src/commands/hub.rs",
                        "pull_plan / install_staged_games duplicated across cfg(feature = \"hub\") and cfg(not(feature = \"hub\")).",
                    )
                )

    steam_rs = repo_root / "crates" / "core" / "src" / "steam.rs"
    if steam_rs.is_file():
        text = _read_text(steam_rs)
        for required_fn in ("fn user_dirs(", "fn userdata(", "fn steam_running("):
            if required_fn not in text:
                findings.append(
                    _finding(
                        "STEAM_SHARED_HELPER_MISSING",
                        942,
                        "crates/core/src/steam.rs",
                        f"Missing shared steam helper {required_fn.rstrip('(')} in crates/core/src/steam.rs.",
                    )
                )
        userdata_match = re.search(r"fn\s+userdata\b.*?\n\}", text, re.DOTALL)
        if userdata_match and "Os::current()" in userdata_match.group(0):
            findings.append(
                _finding(
                    "STEAM_USERDATA_IGNORES_CTX_OS",
                    942,
                    "crates/core/src/steam.rs",
                    "steam::userdata must accept (os, vars) and honor ctx.os instead of calling Os::current().",
                )
            )

    return findings


def audit_playtest_runner_and_pad_tokens(repo_root: Path) -> list[dict[str, Any]]:
    """#937: Verify 16-token BB_PAD_FILE parity and flag dead playtest::run_route/PlaytestHost."""
    findings: list[dict[str, Any]] = []

    playtest_rs = repo_root / "crates" / "core" / "src" / "playtest.rs"
    pad_read_rs = repo_root / "crates" / "runtime" / "src" / "pad" / "read.rs"

    if playtest_rs.is_file() and pad_read_rs.is_file():
        pt_text = _read_text(playtest_rs)
        pr_text = _read_text(pad_read_rs)
        pt_tokens = _extract_pad_tokens(pt_text)
        pr_tokens = _extract_pad_tokens(pr_text)

        if pt_tokens != EXPECTED_PAD_TOKENS:
            missing = sorted(EXPECTED_PAD_TOKENS - pt_tokens)
            findings.append(
                _finding(
                    "PLAYTEST_PAD_TOKENS_INCOMPLETE",
                    937,
                    "crates/core/src/playtest.rs",
                    f"Expected 16 BB_PAD_FILE tokens in playtest.rs; missing: {missing}.",
                )
            )
        if pr_tokens != EXPECTED_PAD_TOKENS:
            missing = sorted(EXPECTED_PAD_TOKENS - pr_tokens)
            findings.append(
                _finding(
                    "RUNTIME_PAD_TOKENS_INCOMPLETE",
                    937,
                    "crates/runtime/src/pad/read.rs",
                    f"Expected 16 BB_PAD_FILE tokens in pad/read.rs; missing: {missing}.",
                )
            )
        if pt_tokens != pr_tokens:
            findings.append(
                _finding(
                    "PLAYTEST_PAD_TOKEN_MISMATCH",
                    937,
                    "crates/core/src/playtest.rs",
                    f"BB_PAD_FILE token mismatch between core/playtest.rs ({sorted(pt_tokens)}) and runtime/pad/read.rs ({sorted(pr_tokens)}).",
                )
            )

    if playtest_rs.is_file():
        pt_text = _read_text(playtest_rs)
        has_dead_api = "fn run_route(" in pt_text or "trait PlaytestHost" in pt_text or "struct PlaytestHost" in pt_text
        if has_dead_api:
            cli_dir = repo_root / "crates" / "cli" / "src"
            cli_combined = ""
            if cli_dir.is_dir():
                cli_combined = "\n".join(
                    _read_text(p) for p in sorted(cli_dir.rglob("*.rs")) if p.is_file()
                )
            if "run_route" not in cli_combined and "PlaytestHost" not in cli_combined:
                findings.append(
                    _finding(
                        "PLAYTEST_DEAD_RUN_ROUTE_API",
                        937,
                        "crates/core/src/playtest.rs",
                        "playtest::run_route / PlaytestHost is defined in core but not wired into crates/cli playtest.",
                    )
                )

    return findings


def audit_core_hash_bbpatch2_and_path_safety_dedup(repo_root: Path) -> list[dict[str, Any]]:
    """#933: Verify shared to_bin_with_base, streaming SHA-256, no duplicate hex helpers, and path safety."""
    findings: list[dict[str, Any]] = []

    cheats_rs = repo_root / "crates" / "core" / "src" / "cheats.rs"
    patches_rs = repo_root / "crates" / "core" / "src" / "patches.rs"
    if cheats_rs.is_file() and patches_rs.is_file():
        c_text = _read_text(cheats_rs)
        p_text = _read_text(patches_rs)
        if "to_bin_with_base" not in c_text or "to_bin_with_base" not in p_text:
            findings.append(
                _finding(
                    "BBPATCH2_TO_BIN_WITH_BASE_MISSING",
                    933,
                    "crates/core/src/cheats.rs",
                    "cheats::to_cheats_bin (base=0) and patches::to_patches_bin (base=EBOOT_BASE) must share to_bin_with_base.",
                )
            )

    hub_android_rs = repo_root / "crates" / "core" / "src" / "hub_android.rs"
    if hub_android_rs.is_file():
        text = _read_text(hub_android_rs)
        sha_match = re.search(r"fn\s+sha256_file\b.*?\n\}", text, re.DOTALL)
        if sha_match and "std::fs::read(" in sha_match.group(0):
            findings.append(
                _finding(
                    "SHA256_WHOLE_FILE_READ",
                    933,
                    "crates/core/src/hub_android.rs",
                    "hub_android::sha256_file reads whole file via std::fs::read; use the shared streaming SHA-256 hasher.",
                )
            )

    dup_counts: dict[str, list[str]] = {"is_sha256_hex": [], "decode_hex": [], "hex": []}
    for rel in CORE_HASH_FILES:
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        for fn_name in dup_counts:
            if re.search(rf"\bfn\s+{fn_name}\s*\(", text):
                dup_counts[fn_name].append(rel)

    for fn_name, locs in dup_counts.items():
        if len(locs) > 1:
            findings.append(
                _finding(
                    "CORE_DUPLICATE_HEX_HELPER",
                    933,
                    locs[0],
                    f"Duplicate {fn_name}() definitions across {locs}; consolidate into one shared module.",
                )
            )

    core_src = repo_root / "crates" / "core" / "src"
    if core_src.is_dir():
        combined_core = "\n".join(
            _read_text(p) for p in sorted(core_src.glob("*.rs")) if p.is_file()
        )
        has_parent_reject = "ParentDir" in combined_core or '".."' in combined_core
        has_part_reject = ".part" in combined_core
        has_dos_check = sum(1 for name in DOS_DEVICE_NAMES[:4] if f'"{name}"' in combined_core) >= 4
        if not (has_parent_reject and has_part_reject and has_dos_check):
            findings.append(
                _finding(
                    "CORE_UNIFIED_PATH_SAFETY_MISSING",
                    933,
                    "crates/core/src",
                    "Unified relative-path safety validator must reject '..', absolute roots, control/non-ASCII, DOS device names, and '.part' leaks.",
                )
            )

    return findings


def audit_prepare_game_dir_metadata_and_elf_self_dedup(repo_root: Path) -> list[dict[str, Any]]:
    """#938: Verify BB_GAME_DIR_U1..3 lookup, 3-game parity, shared SCE/SELF parsing, and retired eboot_segments."""
    findings: list[dict[str, Any]] = []

    for rel in (
        "crates/core/src/prepare.rs",
        "crates/cli/src/setup.rs",
        "app/src/load.rs",
    ):
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        if "BB_GAME_DIR" not in text:
            continue
        has_per_game = "BB_GAME_DIR_U1" in text or "BB_GAME_DIR_" in text
        if not has_per_game:
            findings.append(
                _finding(
                    "GAME_DIR_MISSING_PER_GAME_ENV",
                    938,
                    rel,
                    "Must use unified BB_GAME_DIR_U1..3 -> BB_GAME_DIR lookup.",
                )
            )

    core_games = repo_root / "crates" / "core" / "src" / "games.rs"
    android_game = repo_root / "android" / "apk" / "src" / "game.rs"
    if core_games.is_file() and android_game.is_file():
        c_map = _extract_game_exes(_read_text(core_games))
        a_map = _extract_game_exes(_read_text(android_game))
        if c_map and a_map and (set(c_map.keys()) != {"u1", "u2", "u3"} or c_map != a_map):
            findings.append(
                _finding(
                    "GAME_IDENTITY_PARITY_MISMATCH",
                    938,
                    "android/apk/src/game.rs",
                    f"3-game identity mismatch between crates/core/src/games.rs ({c_map}) and android/apk/src/game.rs ({a_map}).",
                )
            )

    sce_parsers: list[str] = []
    for rel in (
        "crates/core/src/prepare.rs",
        "crates/core/src/link.rs",
        "crates/core/src/dump.rs",
    ):
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        if sum(1 for tok in SCE_ELF_TOKENS if tok in text) >= 3:
            sce_parsers.append(rel)
    if len(sce_parsers) > 1:
        findings.append(
            _finding(
                "DUPLICATE_SCE_DYNAMIC_TABLE_PARSING",
                938,
                sce_parsers[0],
                f"SCE dynamic-table parsing duplicated across {sce_parsers}; share one ELF/SELF helper.",
            )
        )

    patches_rs = repo_root / "crates" / "core" / "src" / "patches.rs"
    if patches_rs.is_file():
        text = _read_text(patches_rs)
        if "fn eboot_segments(" in text:
            findings.append(
                _finding(
                    "PATCHES_DEAD_EBOOT_SEGMENTS",
                    938,
                    "crates/core/src/patches.rs",
                    "Dead/vaddr-0-incompatible patches::eboot_segments should be removed.",
                )
            )

    return findings


def audit_cli_child_runner_and_patches_xml_dedup(repo_root: Path) -> list[dict[str, Any]]:
    """#931: Verify ChildRunner used directly and shared case-insensitive patches XML discovery."""
    findings: list[dict[str, Any]] = []

    cli_src = repo_root / "crates" / "cli" / "src"
    if cli_src.is_dir():
        for p in sorted(cli_src.rglob("*.rs")):
            if not p.is_file():
                continue
            text = _read_text(p)
            rel = p.relative_to(repo_root).as_posix()
            if "struct RuntimeRunner" in text:
                findings.append(
                    _finding(
                        "CLI_DUPLICATE_RUNTIME_RUNNER",
                        931,
                        rel,
                        "Use ChildRunner directly instead of wrapping it in a duplicate RuntimeRunner.",
                    )
                )

    patches_rs = repo_root / "crates" / "core" / "src" / "patches.rs"
    if patches_rs.is_file():
        text = _read_text(patches_rs)
        if "fn load_dir(" not in text:
            findings.append(
                _finding(
                    "PATCHES_LOAD_DIR_MISSING",
                    931,
                    "crates/core/src/patches.rs",
                    "Expected shared patches::load_dir helper for case-insensitive .xml discovery.",
                )
            )
        if "eq_ignore_ascii_case(\"xml\")" not in text and "to_ascii_lowercase()" not in text:
            findings.append(
                _finding(
                    "PATCHES_XML_CASE_SENSITIVE",
                    931,
                    "crates/core/src/patches.rs",
                    "patches::load_dir must match .xml extensions case-insensitively.",
                )
            )

    prepare_rs = repo_root / "crates" / "core" / "src" / "prepare.rs"
    if prepare_rs.is_file():
        text = _read_text(prepare_rs)
        if "fn compile_patches(" in text:
            if "load_dir(" not in text or "read_selection(" not in text:
                findings.append(
                    _finding(
                        "PREPARE_COMPILE_PATCHES_NOT_SHARED",
                        931,
                        "crates/core/src/prepare.rs",
                        "prepare::compile_patches must share patches::load_dir and read_selection (BB_PATCHES_CONFIG).",
                    )
                )

    return findings


def audit_setup_ctx_relay_steam_and_app_cleanup(repo_root: Path) -> list[dict[str, Any]]:
    """#925: Verify setup takes &Ctx, main.rs includes relay, shared DesktopRelay/Steam/Nextcloud/Temp, no stale comments."""
    findings: list[dict[str, Any]] = []

    setup_rs = repo_root / "crates" / "cli" / "src" / "setup.rs"
    if setup_rs.is_file():
        text = _read_text(setup_rs)
        if re.search(r"\bstruct\s+Cx\b", text):
            findings.append(
                _finding(
                    "SETUP_STANDALONE_CX_BYPASS",
                    925,
                    "crates/cli/src/setup.rs",
                    "setup.rs defines standalone Cx bypassing ctx.os/ctx.vars; accept &Ctx instead.",
                )
            )

    main_rs = repo_root / "crates" / "cli" / "src" / "main.rs"
    if main_rs.is_file():
        text = _read_text(main_rs)
        cmd_match = re.search(r"const\s+COMMANDS\b.*?;", text, re.DOTALL)
        if cmd_match and '"relay"' not in cmd_match.group(0):
            findings.append(
                _finding(
                    "CLI_COMMANDS_MISSING_RELAY",
                    925,
                    "crates/cli/src/main.rs",
                    "main.rs COMMANDS table must include \"relay\".",
                )
            )

    for rel in (
        "crates/core/src/relay.rs",
        "crates/cli/src/setup.rs",
        "app/src/pages.rs",
        "app/src/pages_io.rs",
        "crates/core/src/nextcloud.rs",
    ):
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        if "waiting for save-relay" in text.lower():
            findings.append(
                _finding(
                    "STALE_SAVE_RELAY_COMMENT",
                    925,
                    rel,
                    "Remove stale 'waiting for save-relay' comment.",
                )
            )
        if "continue texts are english" in text.lower():
            findings.append(
                _finding(
                    "STALE_CONTINUE_TEXTS_COMMENT",
                    925,
                    rel,
                    "Remove stale 'Continue texts are English' comment.",
                )
            )

    steam_rs = repo_root / "crates" / "core" / "src" / "steam.rs"
    if steam_rs.is_file():
        text = _read_text(steam_rs)
        if "close_steam" not in text or "start_steam" not in text:
            findings.append(
                _finding(
                    "STEAM_LIFECYCLE_HELPER_MISSING",
                    925,
                    "crates/core/src/steam.rs",
                    "Expected shared 60s close_steam / start_steam lifecycle helpers.",
                )
            )

    relay_rs = repo_root / "crates" / "core" / "src" / "relay.rs"
    if relay_rs.is_file():
        text = _read_text(relay_rs)
        if "DesktopRelay" in text and "fn beside(" not in text:
            findings.append(
                _finding(
                    "DESKTOP_RELAY_BESIDE_MISSING",
                    925,
                    "crates/core/src/relay.rs",
                    "Expected shared DesktopRelay::beside(&exe) helper.",
                )
            )

    nextcloud_rs = repo_root / "crates" / "core" / "src" / "nextcloud.rs"
    if nextcloud_rs.is_file():
        text = _read_text(nextcloud_rs)
        if "is_control" not in text:
            findings.append(
                _finding(
                    "NEXTCLOUD_VALIDATION_MISSING",
                    925,
                    "crates/core/src/nextcloud.rs",
                    "Shared Nextcloud validator must reject empty and control-character inputs.",
                )
            )

    app_tests_dir = repo_root / "app" / "src"
    if app_tests_dir.is_dir():
        temp_defs: list[str] = []
        for p in sorted(app_tests_dir.rglob("*.rs")):
            if not p.is_file():
                continue
            if re.search(r"\bstruct\s+Temp\b", _read_text(p)):
                temp_defs.append(p.relative_to(repo_root).as_posix())
        if len(temp_defs) > 1:
            findings.append(
                _finding(
                    "APP_DUPLICATE_TEMP_TEST_HELPER",
                    925,
                    temp_defs[0],
                    f"Duplicate struct Temp test helper across {temp_defs}; share one helper.",
                )
            )

    return findings


def audit_cli_test_fixtures_and_not_built_assertions(repo_root: Path) -> list[dict[str, Any]]:
    """#932: Verify shared CLI test fixtures and flag stale NOT_BUILT assertions for prepare/steam-add."""
    findings: list[dict[str, Any]] = []

    test_files = (
        "crates/cli/tests/cli.rs",
        "crates/cli/tests/hub_loopback.rs",
        "crates/cli/src/setup.rs",
    )
    tempdir_defs: list[str] = []
    for rel in test_files:
        p = repo_root / rel
        if not p.is_file():
            continue
        text = _read_text(p)
        if re.search(r"\bstruct\s+TempDir\b", text):
            tempdir_defs.append(rel)
        if "NOT_BUILT" in text:
            for line in text.splitlines():
                low = line.lower()
                if "not_built" in low and ("prepare" in low or "steam-add" in low or "steam_add" in low):
                    findings.append(
                        _finding(
                            "CLI_STALE_NOT_BUILT_ASSERTION",
                            932,
                            rel,
                            f"Stale NOT_BUILT (exit 3) assertion for implemented command: {line.strip()}",
                        )
                    )
                    break

    if len(tempdir_defs) > 1:
        findings.append(
            _finding(
                "CLI_DUPLICATE_TEMPDIR_FIXTURE",
                932,
                tempdir_defs[0],
                f"Duplicate TempDir test fixture across {tempdir_defs}; share one test scaffolding module.",
            )
        )

    return findings


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 55 Wave 4 checks against repo_root and return a structured report."""
    root = Path(repo_root).resolve()
    findings: list[dict[str, Any]] = []
    findings.extend(audit_tune_bench_settings_dedup(root))
    findings.extend(audit_saves_synced_walk_and_copy_tree_dedup(root))
    findings.extend(audit_pairing_code_hub_and_steam_dedup(root))
    findings.extend(audit_playtest_runner_and_pad_tokens(root))
    findings.extend(audit_core_hash_bbpatch2_and_path_safety_dedup(root))
    findings.extend(audit_prepare_game_dir_metadata_and_elf_self_dedup(root))
    findings.extend(audit_cli_child_runner_and_patches_xml_dedup(root))
    findings.extend(audit_setup_ctx_relay_steam_and_app_cleanup(root))
    findings.extend(audit_cli_test_fixtures_and_not_built_assertions(root))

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
        f"wave55-core-cli-app-dedup-and-runner-parity: {status} "
        f"(findings={report['finding_count']}, repo={report['repo_root']})"
    ]
    for item in report["findings"]:
        lines.append(
            f"  [{item['code']}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Wave 55 Wave 4 core, CLI, and app deduplication and runner parity contracts."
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
