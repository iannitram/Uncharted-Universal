# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Static auditor for Wave 72 Wave 3 (#913, #1014, #1000, #963, #959, #953, #938).
# How it fits: Offline CI gate (--repo-root, --json, --strict); tested by tests/test_wave72_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py.
# What to read next: docs/wave72-android-doc-truth-runtime-probe-shim-and-errno-plan.md.

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

WAVE = 72
TRACK = "wave3-neon"
ISSUES: tuple[int, ...] = (913, 1014, 1000, 963, 959, 953, 938)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _res(issue: int, errors: list[str], warnings: list[str] | None = None, notes: list[str] | None = None) -> dict[str, object]:
    wl = warnings or []
    return {"issue": issue, "status": "ok" if not errors else "failed", "errors": errors, "warnings": wl,
            "error_count": len(errors), "warning_count": len(wl), "notes": notes or []}


def check_issue_913(root: Path) -> dict[str, object]:
    """Audit ci_unittest.py 3-OS runner, expected-test-skips.json, and check_no_game_data.sh."""
    errs: list[str] = []
    ci = root / "tools/ci_unittest.py"
    if not ci.is_file():
        errs.append("Missing tools/ci_unittest.py")
    else:
        txt = _read(ci)
        for tok in ("CONCRETE_PLATFORMS", "resolve_expected_skips", "linux", "windows", "macos"):
            if tok not in txt:
                errs.append(f"ci_unittest.py missing {tok}")
    skips = root / "tools/expected-test-skips.json"
    if not skips.is_file():
        errs.append("Missing tools/expected-test-skips.json")
    else:
        try:
            data = json.loads(_read(skips))
        except json.JSONDecodeError as exc:
            errs.append(f"expected-test-skips.json invalid JSON: {exc.msg}")
            data = {}
        if isinstance(data, dict):
            for os_name in ("linux", "windows", "macos"):
                if not isinstance(data.get(os_name), list):
                    errs.append(f"expected-test-skips.json missing list key: {os_name}")
    gate = root / "tools/check_no_game_data.sh"
    if not gate.is_file():
        errs.append("Missing tools/check_no_game_data.sh")
    else:
        gt = _read(gate)
        if not (".zip" in gt and (".tar.gz" in gt or ".tgz" in gt)):
            errs.append("check_no_game_data.sh must inspect .zip and .tar.gz/.tgz")
        if "4f153d1d" not in gt or "7f434e54" not in gt:
            errs.append("check_no_game_data.sh missing PS4 SELF/PKG magic")
    return _res(913, errs)


def check_issue_1014(root: Path) -> dict[str, object]:
    """Audit src/probe.c boundary vs Rust loader and uncharted_run_main.c."""
    errs: list[str] = []
    notes: list[str] = []
    lrs = root / "crates/runtime/src/loader.rs"
    if not lrs.is_file():
        errs.append("Missing crates/runtime/src/loader.rs")
    else:
        lt = _read(lrs)
        for m in ("cli", "entry", "fault", "hooks", "image", "patches"):
            if f"pub mod {m};" not in lt:
                errs.append(f"loader.rs missing pub mod {m};")
    rm = root / "crates/runtime/c/uncharted_run_main.c"
    if not rm.is_file():
        errs.append("Missing crates/runtime/c/uncharted_run_main.c")
    elif "UnchartedRunHooks" not in _read(rm):
        errs.append("uncharted_run_main.c missing UnchartedRunHooks")
    ldir = root / "crates/runtime/src/loader"
    for name in ("entry.rs", "image.rs", "patches.rs"):
        if not (ldir / name).is_file():
            errs.append(f"Missing crates/runtime/src/loader/{name}")
    if (ldir / "entry.rs").is_file() and re.search(r"#!\[allow\(unused_variables\)\]", _read(ldir / "entry.rs")):
        errs.append("loader/entry.rs must not set #![allow(unused_variables)]")
    if (root / "src/probe.c").is_file():
        notes.append("src/probe.c retained during bb-probe transition")
    return _res(1014, errs, notes=notes)


def check_issue_1000(root: Path) -> dict[str, object]:
    """Audit bbport_settings.{h,cpp}, bbnet_glue.cpp, and CMakeLists.txt."""
    errs: list[str] = []
    hdr = root / "gpu/shim/bbport_settings.h"
    if not hdr.is_file():
        errs.append("Missing gpu/shim/bbport_settings.h")
    else:
        ht = _read(hdr)
        for tok in ("enum Upscaler", "enum Preset", "enum FrameGen", "enum DeviceProfile", "struct Values"):
            if tok not in ht:
                errs.append(f"bbport_settings.h missing {tok}")
    impl = root / "gpu/shim/bbport_settings.cpp"
    if not impl.is_file():
        errs.append("Missing gpu/shim/bbport_settings.cpp")
    else:
        it = _read(impl)
        if "BB_CONFIG" not in it:
            errs.append("bbport_settings.cpp missing BB_CONFIG")
        if re.search(r"overwrite.*bbport\.ini|truncate.*bbport\.ini", it, re.I):
            errs.append("bbport_settings.cpp must not overwrite/truncate bbport.ini")
    glue = root / "gpu/bbnet/bbnet_glue.cpp"
    if not glue.is_file():
        errs.append("Missing gpu/bbnet/bbnet_glue.cpp")
    else:
        gt = _read(glue)
        for sym in ('extern "C" void bbnet_configure(', 'extern "C" void bbnet_register('):
            if sym not in gt:
                errs.append(f"bbnet_glue.cpp missing {sym}")
    cm = root / "gpu/CMakeLists.txt"
    if not cm.is_file():
        errs.append("Missing gpu/CMakeLists.txt")
    else:
        ct = _read(cm)
        for tok in ("bbnet/bbnet_glue.cpp", "bbport_settings.cpp"):
            if tok not in ct:
                errs.append(f"CMakeLists.txt missing {tok}")
    return _res(1000, errs)


def check_issue_963(root: Path) -> dict[str, object]:
    """Audit services.rs online_symbol/BB_ONLINE and single LibAtrac9 target."""
    errs: list[str] = []
    svc = root / "crates/runtime/src/services.rs"
    if not svc.is_file():
        errs.append("Missing crates/runtime/src/services.rs")
    else:
        st = _read(svc)
        for tok in ("pub fn online_symbol(", "BB_ONLINE", '"sceNet"', '"sceNp"', '"sceNpTrophy"', '"sceNpCommerce"'):
            if tok not in st:
                errs.append(f"services.rs missing {tok}")
    cm = root / "gpu/CMakeLists.txt"
    if not cm.is_file():
        errs.append("Missing gpu/CMakeLists.txt")
    else:
        ct = _read(cm)
        cnt = len(re.findall(r"add_library\(\s*atrac9\s+STATIC\b", ct))
        if cnt != 1:
            errs.append(f"expected 1 static atrac9 target, found {cnt}")
        if "LibAtrac9/C/src/*.c" not in ct:
            errs.append("CMakeLists.txt missing LibAtrac9/C/src/*.c")
    return _res(963, errs)


def check_issue_959(root: Path) -> dict[str, object]:
    """Audit intra-crate Rust calls and AppContent symbols."""
    errs: list[str] = []
    for name in ("services.rs", "savedata.rs", "file.rs"):
        if not (root / "crates/runtime/src" / name).is_file():
            errs.append(f"Missing crates/runtime/src/{name}")
    svc = root / "crates/runtime/src/services.rs"
    if svc.is_file():
        st = _read(svc)
        for tok in ("crate::savedata::runtime_savedata_pick", "crate::file::ffi",
                    "sceAppContentAddcontMount", "sceAppContentAddcontEnqueueDownload",
                    "sceAppContentDownloadDataGetAvailableSpaceKb"):
            if tok not in st:
                errs.append(f"services.rs missing {tok}")
    return _res(959, errs)


def check_issue_953(root: Path) -> dict[str, object]:
    """Audit unified ERRNO TLS slot and isolated NET_ERRNO."""
    errs: list[str] = []
    er = root / "crates/runtime/src/errno.rs"
    k = root / "crates/runtime/src/kernel.rs"
    gf = root / "crates/runtime/src/file/guest.rs"
    if er.is_file():
        et = _read(er)
        if "static GUEST_ERRNO:" not in et or "fn runtime_errno()" not in et:
            errs.append("errno.rs missing unified GUEST_ERRNO / runtime_errno()")
        if not k.is_file() or "crate::errno::" not in _read(k):
            errs.append("kernel.rs missing crate::errno delegation")
        if not gf.is_file() or "crate::errno::" not in _read(gf):
            errs.append("file/guest.rs missing crate::errno delegation")
    else:
        if not k.is_file():
            errs.append("Missing crates/runtime/src/kernel.rs")
        elif "static GUEST_ERRNO:" not in _read(k):
            errs.append("kernel.rs missing GUEST_ERRNO")
        if not gf.is_file():
            errs.append("Missing crates/runtime/src/file/guest.rs")
        else:
            ft = _read(gf)
            if "fn runtime_errno()" not in ft:
                errs.append("file/guest.rs missing runtime_errno()")
            if "static ERRNO:" not in ft:
                errs.append("file/guest.rs missing ERRNO")
    svc = root / "crates/runtime/src/services.rs"
    if not svc.is_file():
        errs.append("Missing crates/runtime/src/services.rs")
    else:
        st = _read(svc)
        if "static NET_ERRNO:" not in st:
            errs.append("services.rs missing NET_ERRNO")
        if "sceNetErrnoLoc" not in st:
            errs.append("services.rs missing sceNetErrnoLoc")
    return _res(953, errs)


def check_issue_938(root: Path) -> dict[str, object]:
    """Audit ELF64/SELF parser deduplication across core and recomp."""
    errs: list[str] = []
    dump = root / "crates/core/src/dump.rs"
    if not dump.is_file():
        errs.append("Missing crates/core/src/dump.rs")
    elif "PS4_SELF_MAGIC" not in _read(dump):
        errs.append("dump.rs missing PS4_SELF_MAGIC")
    prep = root / "crates/core/src/prepare.rs"
    if not prep.is_file():
        errs.append("Missing crates/core/src/prepare.rs")
    else:
        pt = _read(prep)
        for tok in ("pub const BOOT_MAGIC:", "pub struct Image", "pub fn load_image("):
            if tok not in pt:
                errs.append(f"prepare.rs missing {tok}")
    link = root / "crates/core/src/link.rs"
    if not link.is_file():
        errs.append("Missing crates/core/src/link.rs")
    elif "use crate::prepare::{load_image, ProgramHeader, BOOT_MAGIC, MAX_IMAGE_BYTES};" not in _read(link):
        errs.append("link.rs must reuse prepare::{load_image, ProgramHeader, BOOT_MAGIC, MAX_IMAGE_BYTES}")
    for rel in ("crates/core/src/patches.rs", "crates/recomp/src/lib.rs"):
        if not (root / rel).is_file():
            errs.append(f"Missing {rel}")
    pipe = root / "crates/recomp/src/pipeline.rs"
    if not pipe.is_file():
        errs.append("Missing crates/recomp/src/pipeline.rs")
    else:
        rt = _read(pipe)
        if "use uncharted_core::link::RecompInputs;" not in rt:
            errs.append("pipeline.rs must reuse uncharted_core::link::RecompInputs")
        if "0x4f, 0x15, 0x3d, 0x1d" in rt:
            errs.append("pipeline.rs must not duplicate PS4 SELF magic bytes")
    return _res(938, errs)


def run_audit(root: Path) -> dict[str, object]:
    results = [fn(root) for fn in (check_issue_913, check_issue_1014, check_issue_1000,
                                   check_issue_963, check_issue_959, check_issue_953, check_issue_938)]
    ec = sum(int(r["error_count"]) for r in results)
    wc = sum(int(r["warning_count"]) for r in results)
    return {"wave": WAVE, "track": TRACK, "issues": list(ISSUES), "repo_root": str(root),
            "clean": ec == 0 and wc == 0, "error_count": ec, "warning_count": wc, "results": results}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave 72 Wave 3 static auditor.")
    ap.add_argument("--repo-root", type=Path, default=Path("."))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = run_audit(args.repo_root.resolve())
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        for r in rep["results"]:
            print(f"[#{r['issue']}] {'OK' if r['status'] == 'ok' else 'FAIL'} (errors={r['error_count']}, warnings={r['warning_count']})")
            for e in r["errors"]:
                print(f"  ERROR: {e}")
        print(f"Summary: clean={rep['clean']} errors={rep['error_count']} warnings={rep['warning_count']}")
    return 1 if rep["error_count"] > 0 or (args.strict and rep["warning_count"] > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
