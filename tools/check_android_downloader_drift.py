#!/usr/bin/env python3
"""Read-only auditor for Android triple-stack downloader drift and dead JobService (#916, #852)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_DROPBOX_FILES_DOWNLOAD = "content.dropboxapi.com/2/files/download"
_DROPBOX_OAUTH_TOKEN = "api.dropboxapi.com/oauth2/token"
_APP_KEY_RE = re.compile(r'\bAPP_KEY\s*=\s*"[^"]+"')
_EXTRACT_TAR_RE = re.compile(r"\bextractTar\s*\(")
_VERSION_RE = re.compile(r"\bv?(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?\b", re.IGNORECASE)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _strip_c_like_comments(text: str, allow_cpp_raw_strings: bool = True) -> str:
    """Strip C/C++/Java `//` and `/* ... */` comments while preserving strings and newlines."""
    out: list[str] = []
    i = 0
    n = len(text)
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
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    i += 2
                    break
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            continue

        # C++ raw string literal: R"delim(...)delim"
        if allow_cpp_raw_strings and ch == "R" and nxt == '"':
            prev = text[i - 1] if i > 0 else ""
            if not (prev.isalnum() or prev == "_"):
                paren = text.find("(", i + 2)
                if paren != -1 and "\n" not in text[i + 2 : paren]:
                    delim = text[i + 2 : paren]
                    end_delim = ")" + delim + '"'
                    close = text.find(end_delim, paren + 1)
                    if close == -1:
                        out.append(text[i:])
                        break
                    end_pos = close + len(end_delim)
                    out.append(text[i:end_pos])
                    i = end_pos
                    continue

        if ch == "'" and i > 0 and text[i - 1].isalnum():
            out.append(ch)
            i += 1
            continue

        if ch in ('"', "'"):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if c == quote:
                    i += 1
                    break
                i += 1
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _strip_rust_comments(text: str) -> str:
    """Strip Rust `//` and nested `/* ... */` comments while preserving strings, raw strings, char literals, and lifetimes."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue

        if ch == "/" and nxt == "*":
            depth = 1
            i += 2
            while i < n and depth > 0:
                if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
                    depth += 1
                    i += 2
                elif text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    if text[i] == "\n":
                        out.append("\n")
                    i += 1
            continue

        if ch == "r" or (ch == "b" and nxt == "r"):
            prev = text[i - 1] if i > 0 else ""
            if not (prev.isalnum() or prev == "_"):
                start = i
                j = i + (2 if ch == "b" else 1)
                hashes = 0
                while j < n and text[j] == "#":
                    hashes += 1
                    j += 1
                if j < n and text[j] == '"':
                    end_delim = '"' + ("#" * hashes)
                    close = text.find(end_delim, j + 1)
                    if close == -1:
                        out.append(text[start:])
                        break
                    end_pos = close + len(end_delim)
                    out.append(text[start:end_pos])
                    i = end_pos
                    continue

        if ch == '"' or (ch == "b" and nxt == '"'):
            if ch == "b":
                prev = text[i - 1] if i > 0 else ""
                if prev.isalnum() or prev == "_":
                    out.append(ch)
                    i += 1
                    continue
                out.append(ch)
                i += 1
            out.append('"')
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                i += 1
            continue

        if ch == "'":
            if i + 2 < n and text[i + 1] != "\\" and text[i + 2] == "'":
                out.append(text[i : i + 3])
                i += 3
                continue
            if i + 3 < n and text[i + 1] == "\\" and text[i + 2] != "x" and text[i + 2] != "u" and text[i + 3] == "'":
                out.append(text[i : i + 4])
                i += 4
                continue
            if i + 1 < n and text[i + 1] == "\\":
                end_q = text.find("'", i + 2)
                if end_q != -1 and end_q - i <= 12 and "\n" not in text[i : end_q + 1]:
                    out.append(text[i : end_q + 1])
                    i = end_q + 1
                    continue
            out.append(ch)
            i += 1
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _strip_comments_for_path(rel_path: str, text: str) -> str:
    if rel_path.endswith(".rs"):
        return _strip_rust_comments(text)
    allow_cpp_raw = rel_path.endswith((".cpp", ".cc", ".cxx", ".hpp", ".h"))
    return _strip_c_like_comments(text, allow_cpp_raw_strings=allow_cpp_raw)


def _offset_to_line(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _add_finding(
    findings: list[dict[str, Any]],
    rule: str,
    file_rel: str,
    message: str,
    issue: str,
    line: int | None = None,
) -> None:
    item: dict[str, Any] = {
        "rule": rule,
        "issue": issue,
        "file": file_rel,
        "message": message,
    }
    if line is not None:
        item["line"] = line
    findings.append(item)


def _is_outdated_save_relay_version(version_str: str) -> bool:
    match = _VERSION_RE.search(version_str)
    if not match:
        return False
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3))
    rc_str = match.group(4)
    if major < 1:
        return True
    if major == 1 and minor == 0 and patch == 0 and rc_str is not None and int(rc_str) < 3:
        return True
    return False


def _collect_save_relay_versions(node: Any, in_save_relay_ctx: bool = False) -> list[str]:
    """Recursively extract version/tag strings tied to `save-relay` / `save_relay`."""
    found: list[str] = []
    if isinstance(node, dict):
        name_vals = [
            str(node.get(k, "")).lower()
            for k in ("name", "id", "repo", "component", "package", "crate", "url")
            if isinstance(node.get(k), str)
        ]
        ctx_here = in_save_relay_ctx or any("save-relay" in v or "save_relay" in v for v in name_vals)
        for key, value in node.items():
            key_lower = str(key).lower()
            key_is_sr = "save-relay" in key_lower or "save_relay" in key_lower
            if isinstance(value, str):
                val_lower = value.lower()
                if (ctx_here or key_is_sr or "save-relay" in val_lower or "save_relay" in val_lower) and _VERSION_RE.search(value):
                    # Extract exact version token to avoid noisy full URLs
                    for m in _VERSION_RE.finditer(value):
                        found.append(m.group(0))
            else:
                found.extend(_collect_save_relay_versions(value, ctx_here or key_is_sr))
    elif isinstance(node, list):
        for item in node:
            found.extend(_collect_save_relay_versions(item, in_save_relay_ctx))
    elif isinstance(node, str) and in_save_relay_ctx:
        for m in _VERSION_RE.finditer(node):
            found.append(m.group(0))
    return found


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []
    cache: dict[str, str] = {}

    def load_clean(rel_path: str) -> str | None:
        if rel_path in cache:
            return cache[rel_path]
        target = repo_root / rel_path
        if not target.is_file():
            if rel_path not in missing_files:
                missing_files.append(rel_path)
            return None
        cleaned = _strip_comments_for_path(rel_path, _read_text(target))
        cache[rel_path] = cleaned
        return cleaned

    # Rule 1: java_direct_dropbox_downloader (#916 Finding 1, #852)
    for rel_path in (
        "android/apk/java/org/uncharted/universal/GameDownload.java",
        "android/apk/java/org/uncharted/universal/DropboxAuth.java",
    ):
        text = load_clean(rel_path)
        if text is None:
            continue
        pos = text.find(_DROPBOX_FILES_DOWNLOAD)
        if pos != -1:
            _add_finding(
                findings,
                "java_direct_dropbox_downloader",
                rel_path,
                f"Direct Dropbox files download endpoint ({_DROPBOX_FILES_DOWNLOAD}) found in Java.",
                "#916/#852",
                line=_offset_to_line(text, pos),
            )
        pos = text.find(_DROPBOX_OAUTH_TOKEN)
        if pos != -1:
            _add_finding(
                findings,
                "java_direct_dropbox_downloader",
                rel_path,
                f"Direct Dropbox OAuth token endpoint ({_DROPBOX_OAUTH_TOKEN}) found in Java.",
                "#916/#852",
                line=_offset_to_line(text, pos),
            )
        app_key_match = _APP_KEY_RE.search(text)
        if app_key_match is not None:
            # Never emit the matched APP_KEY literal value.
            _add_finding(
                findings,
                "java_direct_dropbox_downloader",
                rel_path,
                "Hardcoded APP_KEY string literal detected (value redacted).",
                "#916/#852",
                line=_offset_to_line(text, app_key_match.start()),
            )
        extract_match = _EXTRACT_TAR_RE.search(text)
        if extract_match is not None:
            _add_finding(
                findings,
                "java_direct_dropbox_downloader",
                rel_path,
                "Custom extractTar() implementation found in Java.",
                "#916/#852",
                line=_offset_to_line(text, extract_match.start()),
            )

    # Rule 2: save_relay_game_files_ffi_gap (#916 Finding 1, #852)
    ffi_layers = (
        "android/apk/native/save_relay.h",
        "android/apk/native/save_relay_jni.c",
        "android/apk/java/org/uncharted/universal/SaveRelay.java",
        "android/apk/src/save_relay.rs",
        "android/save_relay_bridge.cpp",
    )
    present_layers: list[str] = []
    layers_with_symbol: list[str] = []
    layers_missing_symbol: list[str] = []

    for rel_path in ffi_layers:
        text = load_clean(rel_path)
        if text is None:
            continue
        present_layers.append(rel_path)
        has_symbol = "save_relay_download_game_files" in text
        if rel_path.endswith(".java"):
            has_symbol = has_symbol or ("downloadGameFiles" in text)
        if has_symbol:
            layers_with_symbol.append(rel_path)
        else:
            layers_missing_symbol.append(rel_path)

    if len(present_layers) >= 2 and layers_with_symbol and layers_missing_symbol:
        _add_finding(
            findings,
            "save_relay_game_files_ffi_gap",
            layers_missing_symbol[0],
            (
                "save_relay_download_game_files / downloadGameFiles FFI gap across layers. "
                f"Present in: {', '.join(layers_with_symbol)}; "
                f"Missing in: {', '.join(layers_missing_symbol)}."
            ),
            "#916/#852",
        )

    # Rule 3: disk_layout_marker_divergence (#916 Finding 1, #852)
    marker_files = (
        "android/apk/java/org/uncharted/universal/GameInfo.java",
        "android/apk/java/org/uncharted/universal/GameDownload.java",
        "android/apk/native/android_bridge.cpp",
        "android/apk/src/game.rs",
    )
    installed_marker_files: list[str] = []
    game_files_json_files: list[str] = []
    for rel_path in marker_files:
        text = load_clean(rel_path)
        if text is None:
            continue
        if '".installed"' in text:
            installed_marker_files.append(rel_path)
        if '"game-files.json"' in text:
            game_files_json_files.append(rel_path)

    if installed_marker_files and game_files_json_files:
        _add_finding(
            findings,
            "disk_layout_marker_divergence",
            installed_marker_files[0],
            (
                'On-disk install marker diverges between ".installed" '
                f"({', '.join(installed_marker_files)}) and \"game-files.json\" "
                f"({', '.join(game_files_json_files)})."
            ),
            "#916/#852",
        )

    # Rule 4: dead_job_service_and_open_coded_vulkan (#916 Finding 2)
    job_rel = "android/apk/java/org/uncharted/universal/GameDownloadJob.java"
    home_rel = "android/apk/java/org/uncharted/universal/Home.java"
    job_text = load_clean(job_rel)
    home_text = load_clean(home_rel)
    if job_text is not None and home_text is not None and "GameDownloadJob" not in home_text:
        _add_finding(
            findings,
            "dead_job_service_and_open_coded_vulkan",
            job_rel,
            "GameDownloadJob.java exists but Home.java does not reference GameDownloadJob.",
            "#916",
        )

    bridge_rel = "android/apk/native/android_bridge.cpp"
    bridge_text = load_clean(bridge_rel)
    if bridge_text is not None:
        has_open_coded_vk = ('dlopen("libvulkan.so"' in bridge_text) or ("vkCreateInstance(" in bridge_text)
        has_driver_loader = "bb_android_open_vulkan_driver" in bridge_text
        if has_open_coded_vk and not has_driver_loader:
            pos = bridge_text.find('dlopen("libvulkan.so"')
            if pos == -1:
                pos = bridge_text.find("vkCreateInstance(")
            _add_finding(
                findings,
                "dead_job_service_and_open_coded_vulkan",
                bridge_rel,
                "Open-coded libvulkan.so dlopen / vkCreateInstance bypasses bb_android_open_vulkan_driver.",
                "#916",
                line=_offset_to_line(bridge_text, pos),
            )

    # Rule 5: save_relay_lock_version_drift (#852)
    lock_rel = "android/components.lock.json"
    lock_path = repo_root / lock_rel
    if not lock_path.is_file():
        if lock_rel not in missing_files:
            missing_files.append(lock_rel)
    else:
        raw_lock = _read_text(lock_path)
        try:
            lock_data = json.loads(raw_lock)
        except json.JSONDecodeError as exc:
            _add_finding(
                findings,
                "save_relay_lock_version_drift",
                lock_rel,
                f"Malformed JSON in {lock_rel}: {exc.msg}.",
                "#852",
                line=exc.lineno,
            )
        else:
            seen_versions: set[str] = set()
            for ver in _collect_save_relay_versions(lock_data):
                if ver in seen_versions:
                    continue
                seen_versions.add(ver)
                if _is_outdated_save_relay_version(ver):
                    _add_finding(
                        findings,
                        "save_relay_lock_version_drift",
                        lock_rel,
                        f"Pinned save-relay version '{ver}' is older than v1.0.0-rc.3.",
                        "#852",
                    )

    by_rule: dict[str, int] = {}
    for finding in findings:
        rule_id = str(finding["rule"])
        by_rule[rule_id] = by_rule.get(rule_id, 0) + 1

    return {
        "findings": findings,
        "missing_files": missing_files,
        "summary": {
            "total": len(findings),
            "by_rule": by_rule,
        },
        "total_findings": len(findings),
    }


def _format_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    findings = report["findings"]
    if not findings:
        lines.append("OK: 0 Android downloader drift findings.")
    else:
        lines.append(f"Found {report['total_findings']} Android downloader drift finding(s):")
        for item in findings:
            loc = item["file"]
            if "line" in item:
                loc = f"{loc}:{item['line']}"
            lines.append(f"  - [{item['rule']}] ({item['issue']}) {loc}: {item['message']}")
    if report["missing_files"]:
        lines.append(f"Missing optional files ({len(report['missing_files'])}): {', '.join(report['missing_files'])}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only auditor for Android downloader drift and dead JobService (#916, #852)."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        default=".",
        help="Path to repository root (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if total_findings > 0.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root).resolve()
    if not repo_root.exists() or not repo_root.is_dir():
        print(f"error: invalid --repo-root: {args.repo_root}", file=sys.stderr)
        return 2

    report = audit_repo(repo_root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text(report))

    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
