# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 76 Wave 2 invariants (issues 819, 820, 824, 830, 839, 840, 844).
# How it fits: Pure stdlib read-only checker exposing audit_repo(root), run_audit, and CLI (--root/--repo-root, --json, --strict).
# What to read next: tests/test_wave76_android_readme_slint_truth_loader_and_vk_comments.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 76
ISSUES = (819, 820, 824, 830, 839, 840, 844)
_SLINT_KEY_RE = re.compile(r"^\s*slint\b")
_FORBIDDEN_RUNTIME_RE = re.compile(r"\b(?:bbport\.py|uncharted_run\.py)\b")
_TOML_HEADER_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")


def _add(findings: list[dict[str, Any]], issue: int, severity: str, path: str, msg: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": path, "message": msg})


def _read(
    root: Path, rel: str, issue: int, findings: list[dict[str, Any]], non_empty: bool = False
) -> str | None:
    try:
        text = (root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"cannot read file: {exc}")
        return None
    if non_empty and not text.strip():
        _add(findings, issue, "error", rel, "file is empty")
        return None
    return text


def _req(findings: list[dict[str, Any]], issue: int, rel: str, text: str, toks: tuple[str, ...]) -> None:
    for tok in toks:
        if tok not in text:
            _add(findings, issue, "error", rel, f"missing token: {tok!r}")


def _check_819(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "android/README.md"
    t = _read(root, rel, 819, f)
    if t is not None:
        _req(f, 819, rel, t, (
            "components.lock.json", "patches/", "LICENSES.md",
            "scripts/build_dependencies.sh", "scripts/setup_ndk_sdk.sh",
            "scripts/verify_fex_smoke.sh", "scripts/test_preflight_and_setup.sh", "synthetic/",
        ))
    rel = "android/components.lock.json"
    t = _read(root, rel, 819, f)
    if t is not None:
        try:
            json.loads(t)
        except json.JSONDecodeError as exc:
            _add(f, 819, "error", rel, f"invalid JSON: {exc}")
        _req(f, 819, rel, t, ("arm64-v8a", "fex", "mesa-turnip", "libadrenotools", "sdl3"))
    rel = "android/apk/AndroidManifest.xml.in"
    t = _read(root, rel, 819, f)
    if t is not None:
        _req(f, 819, rel, t, ("@PACKAGE_NAME@", "android.hardware.vulkan.version", "org.uncharted.universal.Home"))


def _check_820(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "android/apk/README.md"
    t = _read(root, rel, 820, f)
    if t is not None:
        _req(f, 820, rel, t, ("AndroidManifest.xml.in", "src/entry.rs", "arm64-v8a"))
    rel = "android/apk/Cargo.toml"
    t = _read(root, rel, 820, f, non_empty=True)
    if t is not None:
        in_dep = False
        for ln, line in enumerate(t.splitlines(), 1):
            m = _TOML_HEADER_RE.match(line)
            if m:
                in_dep = "dependencies" in m.group(1)
            elif in_dep and _SLINT_KEY_RE.match(line):
                _add(f, 820, "error", rel, f"forbidden slint dependency at line {ln}")
    rel = "android/apk/src/entry.rs"
    t = _read(root, rel, 820, f)
    if t is not None:
        _req(f, 820, rel, t, ("uncharted_apk_compiled_game_key", "uncharted_apk_first_boot_prompt_text"))
    rel = "app/ui/app.slint"
    t = _read(root, rel, 820, f)
    if t is not None:
        _req(f, 820, rel, t, ("export component AppWindow inherits Window",))


def _check_824(root: Path, f: list[dict[str, Any]]) -> None:
    mods = {s: _read(root, f"crates/runtime/src/loader/{s}.rs", 824, f, non_empty=True)
            for s in ("cli", "entry", "fault", "hooks", "image", "patches")}
    if mods["patches"] is not None:
        _req(f, 824, "crates/runtime/src/loader/patches.rs", mods["patches"], ("BBPATCH2",))
    cp = _read(root, "crates/core/src/patches.rs", 824, f)
    if cp is not None:
        _req(f, 824, "crates/core/src/patches.rs", cp, ("BBPATCH2",))
    if mods["cli"] is not None:
        _req(f, 824, "crates/runtime/src/loader/cli.rs", mods["cli"], ("bbgpu_init",))
    if mods["entry"] is not None:
        _req(f, 824, "crates/runtime/src/loader/entry.rs", mods["entry"], ("pub fn bbgpu_init(",))
    _read(root, "crates/core/src/link.rs", 824, f, non_empty=True)


def _check_830(root: Path, f: list[dict[str, Any]]) -> None:
    for s in ("lib", "display", "services", "savedata", "trophy"):
        rel = f"crates/runtime/src/{s}.rs"
        t = _read(root, rel, 830, f, non_empty=True)
        if t is not None and (m := _FORBIDDEN_RUNTIME_RE.search(t)):
            _add(f, 830, "error", rel, f"forbidden script reference: {m.group(0)}")


def _check_839(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "gpu/CMakeLists.txt"
    t = _read(root, rel, 839, f)
    if t is not None:
        _req(f, 839, rel, t, ("add_library(bbnet STATIC", "EXCLUDE REGEX"))
    rel = "crates/runtime/src/trophy.rs"
    t = _read(root, rel, 839, f)
    if t is not None:
        _req(f, 839, rel, t, ("create_context", "create_handle", "register"))


def _check_840(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "gpu/shadps4/common/path_util.cpp"
    t = _read(root, rel, 840, f)
    if t is not None:
        _req(f, 840, rel, t, ("BuildUserPaths", "BB_GPU_USER_DIR", "UserPaths()", "GetUserPath"))


def _check_844(root: Path, f: list[dict[str, Any]]) -> None:
    for rel, toks in (
        ("crates/core/src/run_env.rs", ("MAX_BENCHMARK_SECONDS", "benchmark_seconds", "fix_defaults", "BB_TINY_READBACK")),
        ("gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", ("BB_COPY_MERGE_KB", "BB_SC_LOG")),
        ("gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", ("BB_CONST_CHECK", "BB_DRAW_PIPE", "BB_PENDING_NOTE_FIX")),
        ("gpu/shadps4/video_core/texture_cache/texture_cache.cpp", ("BB_GC_PRESSURE_PERCENT", "BB_TINY_READBACK")),
    ):
        t = _read(root, rel, 844, f)
        if t is not None:
            _req(f, 844, rel, t, toks)


def audit_repo(root: Path) -> dict[str, Any]:
    r, f = Path(root), []
    for fn in (_check_819, _check_820, _check_824, _check_830, _check_839, _check_840, _check_844):
        fn(r, f)
    by_issue = {str(i): 0 for i in ISSUES}
    err_n = warn_n = 0
    for item in f:
        by_issue[str(item["issue"])] += 1
        err_n += item["severity"] == "error"
        warn_n += item["severity"] != "error"
    return {
        "wave": WAVE, "issues": list(ISSUES), "total_findings": len(f),
        "error_count": err_n, "warning_count": warn_n, "ok": err_n == 0,
        "clean": not f, "by_issue": by_issue, "findings": f,
    }


run_audit = audit_repo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit Wave 76 Wave 2 invariants.")
    ap.add_argument("--root", "--repo-root", dest="root", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"wave={rep['wave']} status={'OK' if rep['ok'] else 'FAIL'} errors={rep['error_count']} warnings={rep['warning_count']}")
        for it in rep["findings"]:
            print(f"  [{it['severity']}] #{it['issue']} {it['path']}: {it['message']}")
    return 1 if (rep["error_count"] > 0 or (args.strict and not rep["clean"])) else 0


if __name__ == "__main__":
    sys.exit(main())
