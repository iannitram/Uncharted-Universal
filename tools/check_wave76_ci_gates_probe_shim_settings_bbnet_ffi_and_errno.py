# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 76 Wave 3 invariants (issues 913, 1014, 1000, 963, 959, 953, 938).
# How it fits: Pure stdlib read-only checker exposing audit_repo(root), run_audit, and CLI (--root/--repo-root, --json, --strict).
# What to read next: tests/test_wave76_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 76
ISSUES = (913, 1014, 1000, 963, 959, 953, 938)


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


def _forbid(findings: list[dict[str, Any]], issue: int, rel: str, text: str, toks: tuple[str, ...]) -> None:
    for tok in toks:
        if tok in text:
            _add(findings, issue, "error", rel, f"forbidden token: {tok!r}")


def _check_913(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "tools/ci_unittest.py"
    t = _read(root, rel, 913, f)
    if t is not None:
        _req(f, 913, rel, t, ("CONCRETE_PLATFORMS", "resolve_expected_skips", "linux", "windows", "macos"))
    rel = "tools/expected-test-skips.json"
    t = _read(root, rel, 913, f)
    if t is not None:
        try:
            data = json.loads(t)
        except json.JSONDecodeError as exc:
            _add(f, 913, "error", rel, f"invalid JSON: {exc}")
        else:
            if not isinstance(data, dict):
                _add(f, 913, "error", rel, "expected top-level dict")
            else:
                for plat in ("linux", "windows", "macos"):
                    if plat not in data or not isinstance(data[plat], list):
                        _add(f, 913, "error", rel, f"key {plat!r} must map to a list")
    rel = "tools/check_no_game_data.sh"
    t = _read(root, rel, 913, f)
    if t is not None:
        _req(f, 913, rel, t, (".zip", ".tar.gz", "4f153d1d", "7f434e54"))


def _check_1014(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "crates/runtime/src/loader.rs"
    t = _read(root, rel, 1014, f)
    if t is not None:
        _req(f, 1014, rel, t, ("pub mod cli;", "pub mod entry;", "pub mod fault;", "pub mod hooks;", "pub mod image;", "pub mod patches;"))
    rel = "crates/runtime/c/uncharted_run_main.c"
    t = _read(root, rel, 1014, f)
    if t is not None:
        _req(f, 1014, rel, t, ("UnchartedRunHooks",))
    rel = "crates/runtime/src/loader/entry.rs"
    t = _read(root, rel, 1014, f, non_empty=True)
    if t is not None:
        _forbid(f, 1014, rel, t, ("#![allow(unused_variables)]",))
    _read(root, "src/probe.c", 1014, f, non_empty=True)


def _check_1000(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "gpu/shim/bbport_settings.h"
    t = _read(root, rel, 1000, f)
    if t is not None:
        _req(f, 1000, rel, t, ("Upscaler", "Preset", "FrameGen", "DeviceProfile", "struct Values"))
    rel = "gpu/shim/bbport_settings.cpp"
    t = _read(root, rel, 1000, f)
    if t is not None:
        _req(f, 1000, rel, t, ("BB_CONFIG",))
        _forbid(f, 1000, rel, t, ("std::ios::trunc",))
    rel = "gpu/bbnet/bbnet_glue.cpp"
    t = _read(root, rel, 1000, f)
    if t is not None:
        _req(f, 1000, rel, t, ("bbnet_configure", "bbnet_register"))
    rel = "gpu/CMakeLists.txt"
    t = _read(root, rel, 1000, f)
    if t is not None:
        _req(f, 1000, rel, t, ("bbnet/bbnet_glue.cpp", "bbport_settings.cpp"))


def _check_963(root: Path, f: list[dict[str, Any]]) -> None:
    rel = "crates/runtime/src/services.rs"
    t = _read(root, rel, 963, f)
    if t is not None:
        _req(f, 963, rel, t, ("online_symbol", "BB_ONLINE"))
    rel = "gpu/CMakeLists.txt"
    t = _read(root, rel, 963, f)
    if t is not None:
        cnt = t.count("add_library(atrac9 STATIC")
        if cnt != 1:
            _add(f, 963, "error", rel, f"expected 1 'add_library(atrac9 STATIC', found {cnt}")
        _req(f, 963, rel, t, ("LibAtrac9/C/src/*.c",))


def _check_959(root: Path, f: list[dict[str, Any]]) -> None:
    svc = _read(root, "crates/runtime/src/services.rs", 959, f, non_empty=True)
    _read(root, "crates/runtime/src/savedata.rs", 959, f, non_empty=True)
    _read(root, "crates/runtime/src/file.rs", 959, f, non_empty=True)
    if svc is not None:
        _req(f, 959, "crates/runtime/src/services.rs", svc, (
            "crate::savedata::runtime_savedata_pick", "crate::file::ffi",
            "sceAppContentAddcontMount", "sceAppContentAddcontEnqueueDownload",
            "sceAppContentDownloadDataGetAvailableSpaceKb",
        ))


def _check_953(root: Path, f: list[dict[str, Any]]) -> None:
    for rel, toks in (
        ("crates/runtime/src/kernel.rs", ("GUEST_ERRNO",)),
        ("crates/runtime/src/file/guest.rs", ("runtime_errno()", "ERRNO")),
        ("crates/runtime/src/services.rs", ("NET_ERRNO", "sceNetErrnoLoc")),
    ):
        t = _read(root, rel, 953, f)
        if t is not None:
            _req(f, 953, rel, t, toks)


def _check_938(root: Path, f: list[dict[str, Any]]) -> None:
    for rel, toks in (
        ("crates/core/src/dump.rs", ("PS4_SELF_MAGIC",)),
        ("crates/core/src/prepare.rs", ("BOOT_MAGIC", "Image", "load_image")),
        ("crates/core/src/link.rs", ("crate::prepare",)),
    ):
        t = _read(root, rel, 938, f)
        if t is not None:
            _req(f, 938, rel, t, toks)
    rel = "crates/recomp/src/pipeline.rs"
    t = _read(root, rel, 938, f)
    if t is not None:
        _req(f, 938, rel, t, ("uncharted_core::link::RecompInputs",))
        _forbid(f, 938, rel, t, ("0x1d3d154f", "4f153d1d"))


def audit_repo(root: Path) -> dict[str, Any]:
    r, f = Path(root), []
    for fn in (_check_913, _check_1014, _check_1000, _check_963, _check_959, _check_953, _check_938):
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
    ap = argparse.ArgumentParser(description="Audit Wave 76 Wave 3 invariants.")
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
