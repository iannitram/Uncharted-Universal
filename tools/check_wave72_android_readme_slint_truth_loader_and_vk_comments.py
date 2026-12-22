# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Static auditor for Wave 72 Wave 2 (#819, #820, #824, #830, #839, #840, #844).
# How it fits: Offline CI gate (--repo-root, --json, --strict); tested by tests/test_wave72_android_readme_slint_truth_loader_and_vk_comments.py.
# What to read next: docs/wave72-android-doc-truth-runtime-probe-shim-and-errno-plan.md.

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

WAVE = 72
TRACK = "wave2-neon"
ISSUES: tuple[int, ...] = (819, 820, 824, 830, 839, 840, 844)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _res(issue: int, errors: list[str], warnings: list[str] | None = None, notes: list[str] | None = None) -> dict[str, object]:
    wl = warnings or []
    return {"issue": issue, "status": "ok" if not errors else "failed", "errors": errors, "warnings": wl,
            "error_count": len(errors), "warning_count": len(wl), "notes": notes or []}


def _dep_tables(toml_text: str) -> str:
    out: list[str] = []
    active = False
    for line in toml_text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            h = s[1:-1].strip().lower()
            active = h == "dependencies" or h.endswith(".dependencies")
            continue
        if active:
            out.append(line)
    return "\n".join(out)


def check_issue_819(root: Path) -> dict[str, object]:
    """Audit android/README.md live inventory, components.lock.json, and AndroidManifest.xml.in."""
    errs: list[str] = []
    notes: list[str] = []
    readme = root / "android/README.md"
    if not readme.is_file():
        errs.append("Missing android/README.md")
    else:
        txt = _read(readme)
        for tok in ("components.lock.json", "patches/", "LICENSES.md", "scripts/build_dependencies.sh",
                    "scripts/setup_ndk_sdk.sh", "scripts/verify_fex_smoke.sh",
                    "scripts/test_preflight_and_setup.sh", "synthetic/"):
            if tok not in txt:
                errs.append(f"android/README.md missing {tok}")
        if "org.uncharted.universal." in txt:
            notes.append("android/README.md contains per-game package prefix")

    lock = root / "android/components.lock.json"
    if not lock.is_file():
        errs.append("Missing android/components.lock.json")
    else:
        try:
            data = json.loads(_read(lock))
        except json.JSONDecodeError as exc:
            errs.append(f"android/components.lock.json invalid JSON: {exc.msg}")
            data = {}
        if isinstance(data, dict):
            if not isinstance(data.get("host"), dict) or data["host"].get("abi") != "arm64-v8a":
                errs.append("components.lock.json host.abi must be arm64-v8a")
            comps = data.get("components")
            if not isinstance(comps, list):
                errs.append("components.lock.json missing components list")
            else:
                names = {c.get("name") for c in comps if isinstance(c, dict)}
                for req in ("fex", "mesa-turnip", "libadrenotools", "sdl3"):
                    if req not in names:
                        errs.append(f"components.lock.json missing {req}")

    manifest = root / "android/apk/AndroidManifest.xml.in"
    if not manifest.is_file():
        errs.append("Missing android/apk/AndroidManifest.xml.in")
    else:
        mtxt = _read(manifest)
        for tok in ("@PACKAGE_NAME@", "android.hardware.vulkan.version", "org.uncharted.universal.Home"):
            if tok not in mtxt:
                errs.append(f"AndroidManifest.xml.in missing {tok}")
    return _res(819, errs, notes=notes)


def check_issue_820(root: Path) -> dict[str, object]:
    """Audit android/apk/ native Android entry vs desktop app/ui/app.slint."""
    errs: list[str] = []
    apk_readme = root / "android/apk/README.md"
    if not apk_readme.is_file():
        errs.append("Missing android/apk/README.md")
    else:
        rtxt = _read(apk_readme)
        for tok in ("AndroidManifest.xml.in", "src/entry.rs", "arm64-v8a"):
            if tok not in rtxt:
                errs.append(f"android/apk/README.md missing {tok}")

    cargo = root / "android/apk/Cargo.toml"
    if not cargo.is_file():
        errs.append("Missing android/apk/Cargo.toml")
    elif re.search(r"(?m)^\s*slint(?:\s*=|\.[A-Za-z0-9_-]+\s*=)", _dep_tables(_read(cargo))):
        errs.append("android/apk/Cargo.toml must not declare a slint dependency")

    entry = root / "android/apk/src/entry.rs"
    if not entry.is_file():
        errs.append("Missing android/apk/src/entry.rs")
    else:
        etxt = _read(entry)
        for sym in ('pub extern "C" fn uncharted_apk_compiled_game_key',
                    'pub extern "C" fn uncharted_apk_first_boot_prompt_text'):
            if sym not in etxt:
                errs.append(f"entry.rs missing {sym}")

    slint = root / "app/ui/app.slint"
    if not slint.is_file():
        errs.append("Missing app/ui/app.slint")
    elif "export component AppWindow inherits Window" not in _read(slint):
        errs.append("app/ui/app.slint missing AppWindow")
    return _res(820, errs)


def check_issue_824(root: Path) -> dict[str, object]:
    """Audit BBPATCH2 and bbgpu_init attribution across loader and core."""
    errs: list[str] = []
    notes: list[str] = []
    ldir = root / "crates/runtime/src/loader"
    for name in ("cli.rs", "entry.rs", "fault.rs", "hooks.rs", "image.rs", "patches.rs"):
        if not (ldir / name).is_file():
            errs.append(f"Missing crates/runtime/src/loader/{name}")
    if (ldir / "patches.rs").is_file() and 'b"BBPATCH2"' not in _read(ldir / "patches.rs"):
        errs.append("loader/patches.rs missing BBPATCH2")
    cp = root / "crates/core/src/patches.rs"
    if not cp.is_file():
        errs.append("Missing crates/core/src/patches.rs")
    elif 'b"BBPATCH2"' not in _read(cp):
        errs.append("core/src/patches.rs missing BBPATCH2")
    if (ldir / "cli.rs").is_file() and "bbgpu_init" not in _read(ldir / "cli.rs"):
        errs.append("loader/cli.rs missing bbgpu_init")
    if (ldir / "entry.rs").is_file() and "pub fn bbgpu_init(" not in _read(ldir / "entry.rs"):
        errs.append("loader/entry.rs missing pub fn bbgpu_init")
    link = root / "crates/core/src/link.rs"
    if not link.is_file():
        errs.append("Missing crates/core/src/link.rs")
    elif "loader/image.rs" not in _read(link):
        notes.append("link.rs lacks loader/image.rs ref")
    return _res(824, errs, notes=notes)


def check_issue_830(root: Path) -> dict[str, object]:
    """Audit runtime modules for retired launcher script citations."""
    errs: list[str] = []
    notes: list[str] = []
    rdir = root / "crates/runtime/src"
    for name in ("lib.rs", "display.rs", "services.rs", "savedata.rs", "trophy.rs"):
        p = rdir / name
        if not p.is_file():
            errs.append(f"Missing crates/runtime/src/{name}")
            continue
        txt = _read(p)
        for pat, lbl in ((r"\bbbport\.py\b", "bbport.py"), (r"\buncharted_run\.py\b", "uncharted_run.py")):
            if re.search(pat, txt):
                errs.append(f"{name} cites retired {lbl}")
        if re.search(r"\brun\.py\b|\bscripts/trophies\.py\b", txt):
            notes.append(f"{name} retains historical Python helper ref")
    return _res(830, errs, notes=notes)


def check_issue_839(root: Path) -> dict[str, object]:
    """Audit gpu/CMakeLists.txt bbnet exclusions and trophy.rs ownership."""
    errs: list[str] = []
    notes: list[str] = []
    cm = root / "gpu/CMakeLists.txt"
    if not cm.is_file():
        errs.append("Missing gpu/CMakeLists.txt")
    else:
        txt = _read(cm)
        if not re.search(r"add_library\(\s*bbnet\s+STATIC\b", txt):
            errs.append("CMakeLists.txt missing static bbnet")
        if not re.search(r"list\(\s*FILTER\s+BBNET_SOURCES\s+EXCLUDE\s+REGEX\b", txt):
            errs.append("CMakeLists.txt missing BBNET_SOURCES EXCLUDE REGEX")
        for line in txt.splitlines():
            if "add_library(bbnet" in line or "target_sources(bbnet" in line:
                for bad in ("np_trophy.cpp", "trophy_ui.cpp"):
                    if bad in line:
                        errs.append(f"CMakeLists.txt adds {bad} to bbnet")
    tr = root / "crates/runtime/src/trophy.rs"
    if not tr.is_file():
        errs.append("Missing crates/runtime/src/trophy.rs")
    else:
        tt = _read(tr)
        for sym in ("pub fn create_context(", "pub fn create_handle(", "pub fn register("):
            if sym not in tt:
                errs.append(f"trophy.rs missing {sym}")
    if not (root / "gpu/shadps4/core/libraries/np").is_dir():
        notes.append("gpu/shadps4/core/libraries/np absent")
    return _res(839, errs, notes=notes)


def check_issue_840(root: Path) -> dict[str, object]:
    """Audit path_util.cpp first-use BuildUserPaths() initialization."""
    errs: list[str] = []
    pu = root / "gpu/shadps4/common/path_util.cpp"
    if not pu.is_file():
        return _res(840, ["Missing gpu/shadps4/common/path_util.cpp"])
    txt = _read(pu)
    if "BuildUserPaths()" not in txt:
        errs.append("path_util.cpp missing BuildUserPaths()")
    if 'std::getenv("BB_GPU_USER_DIR")' not in txt:
        errs.append("path_util.cpp missing BB_GPU_USER_DIR")
    if not re.search(r"UserPaths\s*\(\s*\)\s*\{\s*static\s+std::unordered_map<PathType,\s*fs::path>\s+paths\s*=\s*BuildUserPaths\(\);", txt, re.S):
        errs.append("path_util.cpp must init paths in UserPaths() on first use")
    if not re.search(r"GetUserPath\s*\([^)]*\)\s*\{\s*return\s+UserPaths\(\)\.at\(", txt, re.S):
        errs.append("path_util.cpp GetUserPath() must call UserPaths()")
    return _res(840, errs)


def check_issue_844(root: Path) -> dict[str, object]:
    """Audit BB_* env defaults across run_env.rs, Vulkan, and texture cache."""
    errs: list[str] = []
    re_rs = root / "crates/core/src/run_env.rs"
    if not re_rs.is_file():
        errs.append("Missing crates/core/src/run_env.rs")
    else:
        rt = _read(re_rs)
        for tok in ("MAX_BENCHMARK_SECONDS", "pub fn benchmark_seconds(", "pub fn fix_defaults(", "BB_TINY_READBACK"):
            if tok not in rt:
                errs.append(f"run_env.rs missing {tok}")
    for rel, toks in (
        ("gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", ("BB_COPY_MERGE_KB", "BB_SC_LOG")),
        ("gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", ("BB_CONST_CHECK", "BB_DRAW_PIPE", "BB_PENDING_NOTE_FIX")),
        ("gpu/shadps4/video_core/texture_cache/texture_cache.cpp", ("BB_GC_PRESSURE_PERCENT", "BB_TINY_READBACK")),
    ):
        p = root / rel
        if not p.is_file():
            errs.append(f"Missing {rel}")
            continue
        t = _read(p)
        for tok in toks:
            if f'std::getenv("{tok}")' not in t:
                errs.append(f"{rel} missing getenv {tok}")
    return _res(844, errs)


def run_audit(root: Path) -> dict[str, object]:
    results = [fn(root) for fn in (check_issue_819, check_issue_820, check_issue_824,
                                   check_issue_830, check_issue_839, check_issue_840, check_issue_844)]
    ec = sum(int(r["error_count"]) for r in results)
    wc = sum(int(r["warning_count"]) for r in results)
    return {"wave": WAVE, "track": TRACK, "issues": list(ISSUES), "repo_root": str(root),
            "clean": ec == 0 and wc == 0, "error_count": ec, "warning_count": wc, "results": results}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave 72 Wave 2 static auditor.")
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
