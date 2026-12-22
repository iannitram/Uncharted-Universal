# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 73 Wave 4 invariants for Win32 packaging, sirit, video_core, logging, flip handback, and movie scaling.
# How it fits: Verifies repo contracts for #641, #845, #843, #842, #841, #592, and #675 with structured JSON and --strict support.
# What to read next: tests/test_wave73_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py and docs/wave73-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys

WAVE = 73
ISSUES = ("#641", "#845", "#843", "#842", "#841", "#592", "#675")
SHIPPED_FACES = ("uncharted-app", "uncharted-universal", "uncharted-run")
VIDEO_CORE_FILES = (
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
    "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
    "gpu/shadps4/video_core/texture_cache/sampler.h",
)
SPDX_RE = re.compile(r"SPDX-License-Identifier:\s*\S+")


@dataclass(frozen=True)
class Finding:
    issue: str
    severity: str
    path: str
    message: str


def _add(out: list[Finding], issue: str, sev: str, path: str, msg: str) -> None:
    out.append(Finding(issue=issue, severity=sev, path=path, message=msg))


def _req(out: list[Finding], root: Path, issue: str, rel: str) -> str | None:
    p = root / rel
    if not p.is_file():
        _add(out, issue, "error", rel, f"Missing required file: {rel}")
        return None
    return p.read_text(encoding="utf-8", errors="replace")


def _has_spdx(text: str) -> bool:
    return bool(SPDX_RE.search("\n".join(text.splitlines()[:12])))


def _strip_cmake(text: str) -> str:
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def _strip_cpp(text: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.DOTALL)


def _bbgpu_sources(cmake: str) -> str:
    c = _strip_cmake(cmake)
    s = "\n".join(re.findall(r"(?:add_library|target_sources)\s*\(\s*bbgpu\b(.*?)\)", c, re.DOTALL))
    for v in ("COMMON", "SHIM_SOURCES"):
        if f"${{{v}}}" in s:
            s += "\n" + "\n".join(re.findall(rf"\bset\s*\(\s*{v}\b(.*?)\)", c, re.DOTALL))
    return s


def check_641(root: Path, out: list[Finding]) -> None:
    i = "#641"
    pkg_r, faces_r, lic_r = "packaging/windows/package.sh", "packaging/rust_faces.sh", "packaging/rust_licences.py"
    pkg, faces, lic = _req(out, root, i, pkg_r), _req(out, root, i, faces_r), _req(out, root, i, lic_r)
    if faces is not None:
        for f in SHIPPED_FACES:
            if f not in faces:
                _add(out, i, "error", faces_r, f"Missing shipped face '{f}'")
    if pkg is not None:
        if not re.search(r"(?:^|\n)\s*(?:source|\.)\s+.*rust_faces\.sh", pkg):
            _add(out, i, "error", pkg_r, "Does not source packaging/rust_faces.sh")
        if "rust_licences.py" not in pkg:
            _add(out, i, "error", pkg_r, "Does not invoke packaging/rust_licences.py")
    if lic is not None:
        low = lic.lower()
        if not (any(k in low for k in ("gpl", "agpl", "copyleft")) and any(k in low for k in ("reject", "deny", "forbid", "disallowed", "sys.exit"))):
            _add(out, i, "error", lic_r, "Must dynamically enforce copyleft v3 crate rejection")


def check_845(root: Path, out: list[Finding]) -> None:
    i = "#845"
    hdr_r, ext_r, cm_r = "gpu/third_party/sirit/include/sirit/sirit.h", "gpu/third_party/sirit/src/instructions/extension.cpp", "gpu/CMakeLists.txt"
    hdr, ext = _req(out, root, i, hdr_r), _req(out, root, i, ext_r)
    _req(out, root, i, "tests/test_op_nclamp.cpp")
    cm = _req(out, root, i, cm_r)
    if hdr is not None and "OpNClamp" not in hdr:
        _add(out, i, "error", hdr_r, "Missing OpNClamp declaration")
    if ext is not None:
        for tok in ("OpNClamp", "GLSLstd450NClamp"):
            if tok not in ext:
                _add(out, i, "error", ext_r, f"Missing {tok}")
    if cm is not None and "op-nclamp-test" not in _strip_cmake(cm):
        _add(out, i, "error", cm_r, "Missing op-nclamp-test registration")


def check_843(root: Path, out: list[Finding]) -> None:
    i = "#843"
    for rel in VIDEO_CORE_FILES:
        txt = _req(out, root, i, rel)
        if txt is None:
            continue
        if not _has_spdx(txt):
            _add(out, i, "error", rel, "Missing SPDX-License-Identifier header")
        if "bbport:" not in txt:
            _add(out, i, "info", rel, "No inline bbport: marker (tracked vendor-marker delta)")


def check_842(root: Path, out: list[Finding]) -> None:
    i = "#842"
    sh_r, cm_r = "gpu/shim/common/logging/log.h", "gpu/CMakeLists.txt"
    sh = _req(out, root, i, sh_r)
    _req(out, root, i, "gpu/shadps4/common/logging/log.h")
    cm = _req(out, root, i, cm_r)
    if sh is not None:
        if re.search(r'#\s*include\s*[<"]spdlog\b', _strip_cpp(sh), re.I):
            _add(out, i, "error", sh_r, "Shim logger must not depend on spdlog")
        if "fmt" not in sh:
            _add(out, i, "error", sh_r, "Shim logger must use fmt-based formatting")
    if cm is not None:
        inc = "\n".join(re.findall(r"target_include_directories\s*\((.*?)\)", _strip_cmake(cm), re.DOTALL))
        sp, cp = inc.find("shim"), inc.find("${BB_SHADPS4_CORE_DIR}")
        if sp == -1 or cp == -1 or sp > cp:
            _add(out, i, "error", cm_r, "target_include_directories must list shim before ${BB_SHADPS4_CORE_DIR}")
        srcs = _bbgpu_sources(cm)
        if "shim/common/logging/log.cpp" not in srcs:
            _add(out, i, "error", cm_r, "bbgpu must compile shim/common/logging/log.cpp")
        if "shadps4/common/logging/log.cpp" in srcs:
            _add(out, i, "error", cm_r, "bbgpu must not compile shadps4/common/logging/log.cpp")


def check_841(root: Path, out: list[Finding]) -> None:
    i = "#841"
    s_r, v_r, l_r = "gpu/shadps4/common/serdes.h", "gpu/shadps4/common/slot_vector.h", "gpu/shadps4/common/lru_cache.h"
    inv_r, cm_r = "docs/apple/metal-renderer-inventory.md", "gpu/CMakeLists.txt"
    s, v, l = _req(out, root, i, s_r), _req(out, root, i, v_r), _req(out, root, i, l_r)
    inv, cm = _req(out, root, i, inv_r), _req(out, root, i, cm_r)
    for rel, txt in ((s_r, s), (v_r, v), (l_r, l)):
        if txt is not None and not _has_spdx(txt):
            _add(out, i, "error", rel, "Missing SPDX-License-Identifier header")
    if s is not None and "TryRead" not in s:
        _add(out, i, "error", s_r, "Missing TryRead bounds check")
    if v is not None and "SlotVectorReservePages" not in v:
        _add(out, i, "error", v_r, "Must delegate page reservation to SlotVectorReservePages")
    if cm is not None and "lru-cache-test" not in _strip_cmake(cm):
        _add(out, i, "error", cm_r, "Missing lru-cache-test registration")
    if inv is not None and not inv.strip():
        _add(out, i, "error", inv_r, "Metal renderer inventory doc is empty")


def check_592(root: Path, out: list[Finding]) -> None:
    i = "#592"
    cm_r, b_r = "gpu/CMakeLists.txt", "build.sh"
    _req(out, root, i, "tests/test_flip_handback.cpp")
    cm, b = _req(out, root, i, cm_r), _req(out, root, i, b_r)
    if cm is not None and "flip-handback-test" not in _strip_cmake(cm):
        _add(out, i, "error", cm_r, "Missing flip-handback-test target")
    if b is not None and ("--test" not in b or "flip-handback-test" not in b):
        _add(out, i, "error", b_r, "build.sh must run flip-handback-test under --test")


def check_675(root: Path, out: list[Finding]) -> None:
    i = "#675"
    cm_r, b_r = "gpu/CMakeLists.txt", "build.sh"
    _req(out, root, i, "gpu/shim/bbport_movie.h")
    _req(out, root, i, "tests/test_movie_scaling.cpp")
    cm, b = _req(out, root, i, cm_r), _req(out, root, i, b_r)
    if cm is not None and "movie-scaling-test" not in _strip_cmake(cm):
        _add(out, i, "error", cm_r, "Missing movie-scaling-test target")
    if b is not None and "movie-scaling-test" not in b:
        _add(out, i, "error", b_r, "build.sh must run movie-scaling-test")


def audit_repo(root: Path) -> list[Finding]:
    r = Path(root).resolve()
    out: list[Finding] = []
    for fn in (check_641, check_845, check_843, check_842, check_841, check_592, check_675):
        fn(r, out)
    return out


def build_report(root: Path, *, strict: bool = False) -> dict[str, object]:
    r = Path(root).resolve()
    dicts = [asdict(item) for item in audit_repo(r)]
    errs = [d for d in dicts if d["severity"] == "error"]
    warns = [d for d in dicts if d["severity"] == "warning"]
    infos = [d for d in dicts if d["severity"] == "info"]
    checks = [
        {
            "issue": iss,
            "status": "error" if (ec := sum(1 for d in errs if d["issue"] == iss)) else ("warning" if (wc := sum(1 for d in warns if d["issue"] == iss)) else ("info" if (ic := sum(1 for d in infos if d["issue"] == iss)) else "ok")),
            "error_count": sum(1 for d in errs if d["issue"] == iss),
            "warning_count": sum(1 for d in warns if d["issue"] == iss),
            "info_count": sum(1 for d in infos if d["issue"] == iss),
        }
        for iss in ISSUES
    ]
    return {
        "wave": WAVE,
        "group": "wave4",
        "repo_root": str(r),
        "issues": list(ISSUES),
        "clean": not errs and not warns,
        "ok": not errs and (not strict or not warns),
        "error_count": len(errs),
        "warning_count": len(warns),
        "info_count": len(infos),
        "checks": checks,
        "errors": errs,
        "warnings": warns,
        "infos": infos,
        "findings": dicts,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Audit Wave 73 Wave 4 invariants on Uncharted-Universal.")
    p.add_argument("--repo-root", "--root", dest="repo_root", type=Path, default=Path("."), help="Repository root.")
    p.add_argument("--strict", action="store_true", help="Fail on warnings as well as errors.")
    p.add_argument("--json", action="store_true", help="Emit JSON report.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    rep = build_report(args.repo_root, strict=args.strict)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"Wave {WAVE} Wave 4 audit: {'CLEAN' if rep['clean'] else 'FAIL'} (errors={rep['error_count']}, warnings={rep['warning_count']}, infos={rep['info_count']})")
        for d in rep["findings"]:
            print(f"[{d['severity']}] {d['issue']} {d['path']}: {d['message']}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
