# Teaching guide — What it does: Audits Wave 59 Wave 4 core/CLI dedup contracts (#943, #941, #942, #937, #933, #931, #925).
# How it fits: Executed by ci_unittest.py and Wave 59 release/hygiene verification against repo_root.
# What to read next: tests/test_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup.py and docs/wave59-core-cli-dedup-android-docs-and-codemap-hygiene-plan.md
#
# License: GPL-2.0-only
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 59
CHECKER_NAME = "check_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup"
ISSUES = [943, 941, 942, 937, 933, 931, 925]
CHECKER_ISSUES = ISSUES


def _read_text(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _extract_rust_fn_body(text: str, fn_name: str) -> Optional[str]:
    """Return the brace-balanced body of a single-line or multi-line Rust fn."""
    match = re.search(rf"\bfn\s+{re.escape(fn_name)}\b", text)
    if not match:
        return None
    n = len(text)
    i = match.end()
    in_string = False
    escape = False
    while i < n:
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch == ";":
            return None
        if ch == "{":
            break
        i += 1
    if i >= n or text[i] != "{":
        return None
    body_start = i
    depth = 0
    in_string = False
    escape = False
    while i < n:
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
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
                return text[body_start : i + 1]
        i += 1
    return None


def _finding(
    code: str,
    issue: int,
    message: str,
    path: str,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "code": code,
        "issue": issue,
        "message": message,
        "path": path,
    }
    if details is not None:
        item["details"] = details
    return item


def _audit_943_tune(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    tune_rel = "crates/core/src/tune.rs"
    settings_rel = "app/src/vm/settings.rs"
    tune_text = _read_text(repo_root / tune_rel)
    settings_text = _read_text(repo_root / settings_rel)

    if tune_text is None:
        findings.append(
            _finding(
                "TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE",
                943,
                "Missing crates/core/src/tune.rs; cannot verify shared bench validation.",
                tune_rel,
            )
        )
    if settings_text is None:
        findings.append(
            _finding(
                "TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE",
                943,
                "Missing app/src/vm/settings.rs; cannot verify bench_from_reports delegates to tune.",
                settings_rel,
            )
        )
    if tune_text is None or settings_text is None:
        return findings

    has_raw_avg_fps = bool(re.search(r'\["avg_fps"\]\s*\.as_f64\s*\(\)', settings_text))
    uses_tune_parse = ("tune::parse_bench" in settings_text) or ("BenchSummary" in settings_text)
    if "fn bench_from_reports" in settings_text and has_raw_avg_fps and not uses_tune_parse:
        findings.append(
            _finding(
                "TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE",
                943,
                "bench_from_reports parses raw r[\"avg_fps\"].as_f64() without tune::parse_bench / BenchSummary.",
                settings_rel,
            )
        )
    elif has_raw_avg_fps and not uses_tune_parse:
        findings.append(
            _finding(
                "TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE",
                943,
                "settings.rs parses raw r[\"avg_fps\"].as_f64() without tune::parse_bench / BenchSummary.",
                settings_rel,
            )
        )

    has_dead_pick = bool(re.search(r"\bpub\s+fn\s+pick\s*\(", tune_text))
    has_pick_for = bool(re.search(r"\bfn\s+pick_for\s*\(", tune_text))
    if has_dead_pick and has_pick_for:
        findings.append(
            _finding(
                "TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE",
                943,
                "tune.rs retains dead pub fn pick( alongside pick_for.",
                tune_rel,
            )
        )

    label_body = _extract_rust_fn_body(settings_text, "upscaler_label")
    if label_body is not None:
        upscalers_body = _extract_rust_fn_body(tune_text, "upscalers") or ""
        unreachable: List[str] = []
        for token in ("fsr411", "xess"):
            if f'"{token}"' in label_body and f'"{token}"' not in upscalers_body:
                unreachable.append(token)
        if unreachable:
            findings.append(
                _finding(
                    "TUNE_UNREACHABLE_UPSCALER_LABELS",
                    943,
                    "upscaler_label contains unreachable upscaler arms not offered by tune.rs upscalers.",
                    settings_rel,
                    {"unreachable": unreachable},
                )
            )
    return findings


def _audit_941_saves(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    saves_rel = "crates/core/src/saves.rs"
    backup_rel = "crates/core/src/backup.rs"
    update_rel = "crates/core/src/update.rs"
    pages_io_rel = "app/src/pages_io.rs"

    saves_text = _read_text(repo_root / saves_rel)
    backup_text = _read_text(repo_root / backup_rel)
    update_text = _read_text(repo_root / update_rel)
    pages_io_text = _read_text(repo_root / pages_io_rel)

    if saves_text is None:
        findings.append(
            _finding(
                "SAVES_DEAD_SPLIT_SAVES_OR_LAYOUT_API",
                941,
                "Missing crates/core/src/saves.rs; cannot verify shared save APIs.",
                saves_rel,
            )
        )
    else:
        has_migrate = "migrate_windows_slots" in saves_text
        has_dead_split = bool(re.search(r"\bpub\s+fn\s+split_saves\b", saves_text))
        has_dead_layout = bool(re.search(r"\bpub\s+enum\s+SaveLayout\b", saves_text))
        if has_migrate and (has_dead_split or has_dead_layout):
            findings.append(
                _finding(
                    "SAVES_DEAD_SPLIT_SAVES_OR_LAYOUT_API",
                    941,
                    "saves.rs exports unused split_saves/SaveLayout superseded by migrate_windows_slots.",
                    saves_rel,
                )
            )
        if not re.search(r"\bpub\s+fn\s+synced_files\b", saves_text):
            findings.append(
                _finding(
                    "SAVES_DEAD_SPLIT_SAVES_OR_LAYOUT_API",
                    941,
                    "saves.rs is missing shared pub fn synced_files traversal helper.",
                    saves_rel,
                )
            )

    if pages_io_text is None:
        findings.append(
            _finding(
                "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK",
                941,
                "Missing app/src/pages_io.rs; cannot verify saves::copy_tree reuse.",
                pages_io_rel,
            )
        )
    elif re.search(r"\bfn\s+copy_tree\s*\(", pages_io_text):
        findings.append(
            _finding(
                "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK",
                941,
                "app/src/pages_io.rs defines a private fn copy_tree instead of reusing saves::copy_tree.",
                pages_io_rel,
            )
        )

    if backup_text is None:
        findings.append(
            _finding(
                "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK",
                941,
                "Missing crates/core/src/backup.rs; cannot verify saves::synced_files reuse.",
                backup_rel,
            )
        )
    elif "fn copy_synced" in backup_text and "synced_files" not in backup_text:
        findings.append(
            _finding(
                "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK",
                941,
                "backup.rs copy_synced duplicates synced-file walk instead of calling saves::synced_files.",
                backup_rel,
            )
        )

    if update_text is None:
        findings.append(
            _finding(
                "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK",
                941,
                "Missing crates/core/src/update.rs; cannot verify saves::synced_files reuse.",
                update_rel,
            )
        )
    elif "fn count_synced" in update_text and "synced_files" not in update_text:
        findings.append(
            _finding(
                "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK",
                941,
                "update.rs count_synced duplicates synced-file walk instead of calling saves::synced_files.",
                update_rel,
            )
        )

    return findings


def _audit_942_hub_and_steam(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    hub_rel = "crates/core/src/hub.rs"
    setup_rel = "crates/core/src/setup.rs"
    steam_rel = "crates/core/src/steam.rs"
    cli_hub_rel = "crates/cli/src/commands/hub.rs"
    cli_cmd_rel = "crates/cli/src/commands.rs"

    hub_text = _read_text(repo_root / hub_rel)
    setup_text = _read_text(repo_root / setup_rel)
    steam_text = _read_text(repo_root / steam_rel)
    cli_hub_text = _read_text(repo_root / cli_hub_rel)
    cli_cmd_text = _read_text(repo_root / cli_cmd_rel)

    if hub_text is None or setup_text is None or cli_hub_text is None:
        missing = [
            rel
            for rel, txt in (
                (hub_rel, hub_text),
                (setup_rel, setup_text),
                (cli_hub_rel, cli_hub_text),
            )
            if txt is None
        ]
        findings.append(
            _finding(
                "HUB_DUPLICATED_PAIRING_OR_DEVICE_NAME",
                942,
                "Missing hub/setup/cli-hub source file(s): " + ", ".join(missing),
                missing[0],
            )
        )
    else:
        has_shared_pairing = bool(
            re.search(r"\bpub\s+fn\s+(?:parse_pairing_code|pairing_code)\b", hub_text)
        )
        has_shared_device_name = bool(re.search(r"\bpub\s+fn\s+device_name\b", setup_text))
        dup_cli_device_name = bool(re.search(r"\bfn\s+device_name\s*\(", cli_hub_text))
        inline_six_digit_parser = bool(
            re.search(r"len\(\)\s*==\s*6[\s\S]{0,80}is_ascii_digit", cli_hub_text)
        )
        if not has_shared_pairing or not has_shared_device_name or dup_cli_device_name or inline_six_digit_parser:
            details: Dict[str, Any] = {
                "has_shared_pairing": has_shared_pairing,
                "has_shared_device_name": has_shared_device_name,
                "dup_cli_device_name": dup_cli_device_name,
                "inline_six_digit_parser": inline_six_digit_parser,
            }
            findings.append(
                _finding(
                    "HUB_DUPLICATED_PAIRING_OR_DEVICE_NAME",
                    942,
                    "Pairing-code parser or device_name helper is missing or duplicated in crates/cli/src/commands/hub.rs.",
                    cli_hub_rel,
                    details,
                )
            )

    if steam_text is None or cli_cmd_text is None:
        missing_rel = steam_rel if steam_text is None else cli_cmd_rel
        findings.append(
            _finding(
                "STEAM_DUPLICATED_USER_DIRS_OR_RUNNING",
                942,
                f"Missing {missing_rel}; cannot verify Steam helper delegation.",
                missing_rel,
            )
        )
    else:
        dup_user_dirs = bool(re.search(r"\bpub\s+fn\s+user_dirs\s*\(", cli_cmd_text))
        dup_steam_running = bool(re.search(r"\bpub\s+fn\s+steam_running\s*\(", cli_cmd_text))
        if dup_user_dirs or dup_steam_running:
            findings.append(
                _finding(
                    "STEAM_DUPLICATED_USER_DIRS_OR_RUNNING",
                    942,
                    "crates/cli/src/commands.rs duplicates pub fn user_dirs or pub fn steam_running instead of delegating to core.",
                    cli_cmd_rel,
                    {
                        "dup_user_dirs": dup_user_dirs,
                        "dup_steam_running": dup_steam_running,
                    },
                )
            )

    return findings


def _audit_937_playtest(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    playtest_rel = "crates/core/src/playtest.rs"
    pad_read_rel = "crates/runtime/src/pad/read.rs"
    cli_cmd_rel = "crates/cli/src/commands.rs"

    playtest_text = _read_text(repo_root / playtest_rel)
    pad_read_text = _read_text(repo_root / pad_read_rel)
    cli_cmd_text = _read_text(repo_root / cli_cmd_rel)

    if playtest_text is None or cli_cmd_text is None:
        missing_rel = playtest_rel if playtest_text is None else cli_cmd_rel
        findings.append(
            _finding(
                "PLAYTEST_ORPHANED_RUN_ROUTE",
                937,
                f"Missing {missing_rel}; cannot verify playtest::run_route wiring.",
                missing_rel,
            )
        )
    else:
        defines_run_route = bool(re.search(r"\bpub\s+fn\s+run_route\b", playtest_text))
        wires_run_route = "playtest::run_route" in cli_cmd_text
        if defines_run_route and not wires_run_route:
            findings.append(
                _finding(
                    "PLAYTEST_ORPHANED_RUN_ROUTE",
                    937,
                    "playtest::run_route is defined in crates/core/src/playtest.rs but not wired in crates/cli/src/commands.rs.",
                    cli_cmd_rel,
                )
            )

    if playtest_text is None or pad_read_text is None:
        missing_rel = playtest_rel if playtest_text is None else pad_read_rel
        findings.append(
            _finding(
                "PLAYTEST_DUPLICATED_PAD_TOKEN_TABLE",
                937,
                f"Missing {missing_rel}; cannot verify canonical BB_PAD_FILE token table.",
                missing_rel,
            )
        )
    else:
        has_pad_button_tokens = bool(re.search(r"\bconst\s+PAD_BUTTON_TOKENS\b", playtest_text))
        has_hardcoded_names = bool(re.search(r"\bconst\s+NAMES\s*:", pad_read_text))
        uses_shared_tokens = (
            "PAD_TOKENS" in pad_read_text
            or "playtest::" in pad_read_text
            or "PAD_TOKENS" in playtest_text
        )
        if (has_pad_button_tokens and has_hardcoded_names) or (has_hardcoded_names and not uses_shared_tokens):
            findings.append(
                _finding(
                    "PLAYTEST_DUPLICATED_PAD_TOKEN_TABLE",
                    937,
                    "Divergent BB_PAD_FILE token tables in playtest.rs and pad/read.rs without shared canonical table.",
                    pad_read_rel,
                )
            )

    return findings


def _audit_933_hash_and_bbpatch(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    patches_rel = "crates/core/src/patches.rs"
    cheats_rel = "crates/core/src/cheats.rs"
    bundle_rel = "crates/core/src/bundle.rs"
    game_dl_rel = "crates/core/src/game_download.rs"
    hub_android_rel = "crates/core/src/hub_android.rs"

    patches_text = _read_text(repo_root / patches_rel)
    cheats_text = _read_text(repo_root / cheats_rel)
    bundle_text = _read_text(repo_root / bundle_rel)
    game_dl_text = _read_text(repo_root / game_dl_rel)
    hub_android_text = _read_text(repo_root / hub_android_rel)

    sha_files = {
        cheats_rel: cheats_text,
        bundle_rel: bundle_text,
        game_dl_rel: game_dl_text,
        hub_android_rel: hub_android_text,
    }
    missing_sha = [rel for rel, txt in sha_files.items() if txt is None]
    if missing_sha:
        findings.append(
            _finding(
                "CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ",
                933,
                "Missing core hash/download source file(s): " + ", ".join(missing_sha),
                missing_sha[0],
            )
        )
    else:
        assert hub_android_text is not None
        sha_fn_body = _extract_rust_fn_body(hub_android_text, "sha256_file")
        if sha_fn_body is not None and "std::fs::read(" in sha_fn_body:
            findings.append(
                _finding(
                    "CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ",
                    933,
                    "hub_android.rs sha256_file performs non-streaming std::fs::read(path).",
                    hub_android_rel,
                )
            )
        is_sha_defs = [
            rel
            for rel, txt in sha_files.items()
            if txt is not None and re.search(r"\bfn\s+is_sha256_hex\s*\(", txt)
        ]
        if len(is_sha_defs) > 1:
            findings.append(
                _finding(
                    "CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ",
                    933,
                    "Multiple competing fn is_sha256_hex definitions found across core modules.",
                    is_sha_defs[0],
                    {"files": is_sha_defs},
                )
            )

    if patches_text is None or cheats_text is None:
        missing_rel = patches_rel if patches_text is None else cheats_rel
        findings.append(
            _finding(
                "CORE_DUPLICATED_BBPATCH2_OR_PATH_SAFETY",
                933,
                f"Missing {missing_rel}; cannot verify shared BBPATCH2 and decode_hex helpers.",
                missing_rel,
            )
        )
    else:
        cheats_bin_body = _extract_rust_fn_body(cheats_text, "to_cheats_bin")
        if cheats_bin_body is not None and "to_bin_with_base" not in cheats_bin_body:
            findings.append(
                _finding(
                    "CORE_DUPLICATED_BBPATCH2_OR_PATH_SAFETY",
                    933,
                    "cheats.rs to_cheats_bin does not delegate BBPATCH2 serialization to patches::to_bin_with_base.",
                    cheats_rel,
                )
            )
        decode_hex_defs = [
            rel
            for rel, txt in ((cheats_rel, cheats_text), (patches_rel, patches_text))
            if re.search(r"\bfn\s+decode_hex\s*\(", txt)
        ]
        if len(decode_hex_defs) > 1:
            findings.append(
                _finding(
                    "CORE_DUPLICATED_BBPATCH2_OR_PATH_SAFETY",
                    933,
                    "Independent fn decode_hex definitions exist in both cheats.rs and patches.rs.",
                    cheats_rel,
                    {"files": decode_hex_defs},
                )
            )

    return findings


def _audit_931_cli_runner_and_xml(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    cli_cmd_rel = "crates/cli/src/commands.rs"
    launch_rel = "crates/core/src/launch.rs"
    patches_rel = "crates/core/src/patches.rs"
    prepare_rel = "crates/core/src/prepare.rs"

    cli_cmd_text = _read_text(repo_root / cli_cmd_rel)
    launch_text = _read_text(repo_root / launch_rel)
    patches_text = _read_text(repo_root / patches_rel)
    prepare_text = _read_text(repo_root / prepare_rel)

    if cli_cmd_text is None or launch_text is None:
        missing_rel = cli_cmd_rel if cli_cmd_text is None else launch_rel
        findings.append(
            _finding(
                "CLI_DUPLICATE_RUNTIME_RUNNER_WRAPPER",
                931,
                f"Missing {missing_rel}; cannot verify ChildRunner reuse.",
                missing_rel,
            )
        )
    elif re.search(r"\bpub\s+struct\s+RuntimeRunner\b", cli_cmd_text):
        findings.append(
            _finding(
                "CLI_DUPLICATE_RUNTIME_RUNNER_WRAPPER",
                931,
                "crates/cli/src/commands.rs defines duplicate pub struct RuntimeRunner instead of using launch::ChildRunner.",
                cli_cmd_rel,
            )
        )

    if patches_text is None or prepare_text is None or cli_cmd_text is None:
        missing_rel = (
            patches_rel
            if patches_text is None
            else (prepare_rel if prepare_text is None else cli_cmd_rel)
        )
        findings.append(
            _finding(
                "CLI_DIVERGENT_PATCHES_XML_SCANNER",
                931,
                f"Missing {missing_rel}; cannot verify shared patches::load_dir XML scanner.",
                missing_rel,
            )
        )
    else:
        has_shared_loader = bool(
            re.search(r"\bpub\s+fn\s+(?:load_dir|read_selection)\b", patches_text)
        )
        case_sensitive_xml = 'ends_with(".xml")' in prepare_text
        local_read_selection = bool(re.search(r"\bfn\s+read_selection\s*\(", cli_cmd_text))
        prepare_uses_shared = ("patches::load_dir" in prepare_text) or ("patches::read_selection" in prepare_text)
        cli_uses_shared = ("patches::load_dir" in cli_cmd_text) or ("patches::read_selection" in cli_cmd_text)
        if not has_shared_loader or case_sensitive_xml or local_read_selection or not prepare_uses_shared or not cli_uses_shared:
            findings.append(
                _finding(
                    "CLI_DIVERGENT_PATCHES_XML_SCANNER",
                    931,
                    "XML patch scanning is divergent or not shared via patches::load_dir / read_selection.",
                    prepare_rel if (case_sensitive_xml or not prepare_uses_shared) else cli_cmd_rel,
                    {
                        "has_shared_loader": has_shared_loader,
                        "case_sensitive_xml": case_sensitive_xml,
                        "local_read_selection": local_read_selection,
                        "prepare_uses_shared": prepare_uses_shared,
                        "cli_uses_shared": cli_uses_shared,
                    },
                )
            )

    return findings


def _audit_925_setup_and_relay(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    setup_rel = "crates/cli/src/setup.rs"
    main_rel = "crates/cli/src/main.rs"
    work_rel = "app/src/work.rs"
    firstrun_rel = "app/src/firstrun.rs"
    relay_rel = "crates/core/src/relay.rs"

    setup_text = _read_text(repo_root / setup_rel)
    main_text = _read_text(repo_root / main_rel)
    work_text = _read_text(repo_root / work_rel)
    firstrun_text = _read_text(repo_root / firstrun_rel)
    relay_text = _read_text(repo_root / relay_rel)

    if setup_text is None or main_text is None:
        missing_rel = setup_rel if setup_text is None else main_rel
        findings.append(
            _finding(
                "SETUP_BYPASSES_CTX_WITH_LOCAL_CX",
                925,
                f"Missing {missing_rel}; cannot verify Ctx usage and CLI COMMANDS table.",
                missing_rel,
            )
        )
    else:
        has_local_cx = bool(re.search(r"\bpub\s+struct\s+Cx\b", setup_text))
        commands_match = re.search(r"\bCOMMANDS\b[\s\S]*?;", main_text)
        commands_block = commands_match.group(0) if commands_match else main_text
        missing_cmds = [cmd for cmd in ("relay", "setup") if f'"{cmd}"' not in commands_block]
        if has_local_cx or missing_cmds:
            findings.append(
                _finding(
                    "SETUP_BYPASSES_CTX_WITH_LOCAL_CX",
                    925,
                    "crates/cli/src/setup.rs uses local Cx or main.rs COMMANDS omits relay/setup.",
                    setup_rel if has_local_cx else main_rel,
                    {"has_local_cx": has_local_cx, "missing_commands": missing_cmds},
                )
            )

    if work_text is None or setup_text is None or relay_text is None:
        missing_rel = (
            work_rel
            if work_text is None
            else (setup_rel if setup_text is None else relay_rel)
        )
        findings.append(
            _finding(
                "APP_CLI_DUPLICATED_CLOSE_STEAM_OR_RELAY_BESIDE",
                925,
                f"Missing {missing_rel}; cannot verify close_steam dedup and DesktopRelay::beside.",
                missing_rel,
            )
        )
    else:
        dup_work_close = bool(re.search(r"\bfn\s+close_steam\s*\(", work_text))
        dup_setup_close = bool(re.search(r"\bfn\s+close_steam\s*\(", setup_text))
        has_relay_beside = "fn beside" in relay_text and "DesktopRelay" in relay_text
        stale_relay_comment = False
        stale_path = ""
        for rel, txt in ((work_rel, work_text), (firstrun_rel, firstrun_text)):
            if txt is not None and "save-relay is not in this build yet" in txt:
                stale_relay_comment = True
                stale_path = rel
                break
        if (dup_work_close and dup_setup_close) or not has_relay_beside or stale_relay_comment:
            findings.append(
                _finding(
                    "APP_CLI_DUPLICATED_CLOSE_STEAM_OR_RELAY_BESIDE",
                    925,
                    "Duplicate close_steam, missing DesktopRelay::beside, or stale save-relay comment detected.",
                    stale_path or (relay_rel if not has_relay_beside else work_rel),
                    {
                        "dup_work_close": dup_work_close,
                        "dup_setup_close": dup_setup_close,
                        "has_relay_beside": has_relay_beside,
                        "stale_relay_comment": stale_relay_comment,
                    },
                )
            )

    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root)
    findings: List[Dict[str, Any]] = []
    findings.extend(_audit_943_tune(root))
    findings.extend(_audit_941_saves(root))
    findings.extend(_audit_942_hub_and_steam(root))
    findings.extend(_audit_937_playtest(root))
    findings.extend(_audit_933_hash_and_bbpatch(root))
    findings.extend(_audit_931_cli_runner_and_xml(root))
    findings.extend(_audit_925_setup_and_relay(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": list(ISSUES),
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 59 Wave 4 static audit checker for core/CLI dedup contracts."
    )
    parser.add_argument("--repo-root", default=".", help="Path to repository root.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON output (default format).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 when any findings are reported.",
    )
    args = parser.parse_args(argv)
    report = run_audit(Path(args.repo_root))
    print(json.dumps(report, indent=2))
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
