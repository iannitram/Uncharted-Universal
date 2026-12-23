# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 69 Wave 4 invariants for Win32 packaging, sirit, video_core, logging, flip handback, and movie scaling.
# Teaching guide — How it fits: Verifies repo contracts for issues #641, #845, #843, #842, #841, #592, and #675 without modifying repo state or invoking shells.
# Teaching guide — What to read next: tests/test_wave69_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py and docs/wave69-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys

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


def _add(out: list[Finding], issue: str, severity: str, path: str, message: str) -> None:
    out.append(Finding(issue=issue, severity=severity, path=path, message=message))


def _read_text(root: Path, rel: str) -> str | None:
    target = root / rel
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _require_file(out: list[Finding], root: Path, issue: str, rel: str) -> str | None:
    text = _read_text(root, rel)
    if text is None:
        _add(out, issue, "error", rel, f"Missing required file: {rel}")
    return text


def _has_spdx(text: str) -> bool:
    head = "\n".join(text.splitlines()[:12])
    return bool(SPDX_RE.search(head))


def _strip_cmake_comments(text: str) -> str:
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def _extract_include_block(cmake_text: str) -> str:
    cleaned = _strip_cmake_comments(cmake_text)
    matches = re.findall(
        r"target_include_directories\s*\((.*?)\)",
        cleaned,
        flags=re.DOTALL,
    )
    return "\n".join(matches)


def _strip_cpp_comments(text: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.DOTALL)


def _extract_bbgpu_sources(cmake_text: str) -> str:
    cleaned = _strip_cmake_comments(cmake_text)
    blocks = re.findall(
        r"(?:add_library|target_sources)\s*\(\s*bbgpu\b(.*?)\)",
        cleaned,
        flags=re.DOTALL,
    )
    joined = "\n".join(blocks)
    for var in ("COMMON", "SHIM_SOURCES"):
        if f"${{{var}}}" in joined:
            set_blocks = re.findall(
                rf"\bset\s*\(\s*{var}\b(.*?)\)",
                cleaned,
                flags=re.DOTALL,
            )
            if set_blocks:
                joined += "\n" + "\n".join(set_blocks)
    return joined


def check_641_win32_packaging(root: Path, out: list[Finding]) -> None:
    issue = "#641"
    pkg_rel = "packaging/windows/package.sh"
    faces_rel = "packaging/rust_faces.sh"
    lic_rel = "packaging/rust_licences.py"

    pkg_text = _require_file(out, root, issue, pkg_rel)
    faces_text = _require_file(out, root, issue, faces_rel)
    lic_text = _require_file(out, root, issue, lic_rel)

    if faces_text is not None:
        for face in SHIPPED_FACES:
            if face not in faces_text:
                _add(out, issue, "error", faces_rel, f"Missing shipped face '{face}'")

    if pkg_text is not None:
        has_source = bool(
            re.search(r"(?:^|\n)\s*(?:source|\.)\s+.*rust_faces\.sh", pkg_text)
        )
        if not has_source:
            _add(out, issue, "error", pkg_rel, "Does not source packaging/rust_faces.sh")
        if "rust_licences.py" not in pkg_text:
            _add(out, issue, "error", pkg_rel, "Does not invoke packaging/rust_licences.py")

    if lic_text is not None:
        low = lic_text.lower()
        has_policy = any(k in low for k in ("gpl", "agpl", "copyleft"))
        has_gate = any(k in low for k in ("reject", "deny", "forbid", "disallowed", "sys.exit"))
        if not (has_policy and has_gate):
            _add(
                out,
                issue,
                "error",
                lic_rel,
                "Must dynamically enforce copyleft v3 crate rejection",
            )


def check_845_sirit_op_nclamp(root: Path, out: list[Finding]) -> None:
    issue = "#845"
    hdr_rel = "gpu/third_party/sirit/include/sirit/sirit.h"
    ext_rel = "gpu/third_party/sirit/src/instructions/extension.cpp"
    test_rel = "tests/test_op_nclamp.cpp"
    cmake_rel = "gpu/CMakeLists.txt"

    hdr = _require_file(out, root, issue, hdr_rel)
    ext = _require_file(out, root, issue, ext_rel)
    _require_file(out, root, issue, test_rel)
    cmake = _require_file(out, root, issue, cmake_rel)

    if hdr is not None and "OpNClamp" not in hdr:
        _add(out, issue, "error", hdr_rel, "Missing OpNClamp declaration")
    if ext is not None:
        if "OpNClamp" not in ext:
            _add(out, issue, "error", ext_rel, "Missing OpNClamp implementation")
        if "GLSLstd450NClamp" not in ext:
            _add(out, issue, "error", ext_rel, "Missing GLSLstd450NClamp reference")
    if cmake is not None and "op-nclamp-test" not in _strip_cmake_comments(cmake):
        _add(out, issue, "error", cmake_rel, "Missing op-nclamp-test registration")


def check_843_video_core_delta(root: Path, out: list[Finding]) -> None:
    issue = "#843"
    for rel in VIDEO_CORE_FILES:
        text = _require_file(out, root, issue, rel)
        if text is None:
            continue
        if not _has_spdx(text):
            _add(out, issue, "error", rel, "Missing SPDX-License-Identifier header")
        if "bbport:" not in text:
            _add(
                out,
                issue,
                "info",
                rel,
                "No inline bbport: marker (tracked vendor-marker delta)",
            )


def check_842_logging_shim_shadow(root: Path, out: list[Finding]) -> None:
    issue = "#842"
    shim_rel = "gpu/shim/common/logging/log.h"
    core_rel = "gpu/shadps4/common/logging/log.h"
    cmake_rel = "gpu/CMakeLists.txt"

    shim = _require_file(out, root, issue, shim_rel)
    _require_file(out, root, issue, core_rel)
    cmake = _require_file(out, root, issue, cmake_rel)

    if shim is not None:
        if re.search(r'#\s*include\s*[<"]spdlog\b', _strip_cpp_comments(shim), re.IGNORECASE):
            _add(out, issue, "error", shim_rel, "Shim logger must not depend on spdlog")
        if "fmt" not in shim:
            _add(out, issue, "error", shim_rel, "Shim logger must use fmt-based formatting")

    if cmake is not None:
        inc_block = _extract_include_block(cmake)
        shim_pos = inc_block.find("shim")
        core_pos = inc_block.find("${BB_SHADPS4_CORE_DIR}")
        if shim_pos == -1 or core_pos == -1 or shim_pos > core_pos:
            _add(
                out,
                issue,
                "error",
                cmake_rel,
                "target_include_directories must list shim before ${BB_SHADPS4_CORE_DIR}",
            )
        bbgpu_srcs = _extract_bbgpu_sources(cmake)
        if "shim/common/logging/log.cpp" not in bbgpu_srcs:
            _add(
                out,
                issue,
                "error",
                cmake_rel,
                "bbgpu must compile shim/common/logging/log.cpp",
            )
        if "shadps4/common/logging/log.cpp" in bbgpu_srcs:
            _add(
                out,
                issue,
                "error",
                cmake_rel,
                "bbgpu must not compile shadps4/common/logging/log.cpp",
            )


def check_841_common_headers_and_metal_inventory(root: Path, out: list[Finding]) -> None:
    issue = "#841"
    serdes_rel = "gpu/shadps4/common/serdes.h"
    slot_rel = "gpu/shadps4/common/slot_vector.h"
    lru_rel = "gpu/shadps4/common/lru_cache.h"
    inv_rel = "docs/apple/metal-renderer-inventory.md"
    cmake_rel = "gpu/CMakeLists.txt"

    serdes = _require_file(out, root, issue, serdes_rel)
    slot = _require_file(out, root, issue, slot_rel)
    lru = _require_file(out, root, issue, lru_rel)
    inv = _require_file(out, root, issue, inv_rel)
    cmake = _require_file(out, root, issue, cmake_rel)

    for rel, text in ((serdes_rel, serdes), (slot_rel, slot), (lru_rel, lru)):
        if text is not None and not _has_spdx(text):
            _add(out, issue, "error", rel, "Missing SPDX-License-Identifier header")

    if serdes is not None and "TryRead" not in serdes:
        _add(out, issue, "error", serdes_rel, "Missing TryRead bounds check")
    if slot is not None and "SlotVectorReservePages" not in slot:
        _add(
            out,
            issue,
            "error",
            slot_rel,
            "Must delegate page reservation to SlotVectorReservePages",
        )
    if cmake is not None and "lru-cache-test" not in _strip_cmake_comments(cmake):
        _add(out, issue, "error", cmake_rel, "Missing lru-cache-test registration")
    if inv is not None and not inv.strip():
        _add(out, issue, "error", inv_rel, "Metal renderer inventory doc is empty")


def check_592_deferred_flip_handback(root: Path, out: list[Finding]) -> None:
    issue = "#592"
    test_rel = "tests/test_flip_handback.cpp"
    cmake_rel = "gpu/CMakeLists.txt"
    build_rel = "build.sh"

    _require_file(out, root, issue, test_rel)
    cmake = _require_file(out, root, issue, cmake_rel)
    build = _require_file(out, root, issue, build_rel)

    if cmake is not None and "flip-handback-test" not in _strip_cmake_comments(cmake):
        _add(out, issue, "error", cmake_rel, "Missing flip-handback-test target")
    if build is not None:
        if "--test" not in build or "flip-handback-test" not in build:
            _add(
                out,
                issue,
                "error",
                build_rel,
                "build.sh must run flip-handback-test under --test",
            )


def check_675_movie_scaling(root: Path, out: list[Finding]) -> None:
    issue = "#675"
    hdr_rel = "gpu/shim/bbport_movie.h"
    test_rel = "tests/test_movie_scaling.cpp"
    cmake_rel = "gpu/CMakeLists.txt"
    build_rel = "build.sh"

    _require_file(out, root, issue, hdr_rel)
    _require_file(out, root, issue, test_rel)
    cmake = _require_file(out, root, issue, cmake_rel)
    build = _require_file(out, root, issue, build_rel)

    if cmake is not None and "movie-scaling-test" not in _strip_cmake_comments(cmake):
        _add(out, issue, "error", cmake_rel, "Missing movie-scaling-test target")
    if build is not None and "movie-scaling-test" not in build:
        _add(out, issue, "error", build_rel, "build.sh must run movie-scaling-test")


def audit_repo(root: Path) -> list[Finding]:
    resolved = Path(root).resolve()
    findings: list[Finding] = []
    check_641_win32_packaging(resolved, findings)
    check_845_sirit_op_nclamp(resolved, findings)
    check_843_video_core_delta(resolved, findings)
    check_842_logging_shim_shadow(resolved, findings)
    check_841_common_headers_and_metal_inventory(resolved, findings)
    check_592_deferred_flip_handback(resolved, findings)
    check_675_movie_scaling(resolved, findings)
    return findings


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Wave 69 Wave 4 invariants on Uncharted-Universal."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON findings.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    findings = audit_repo(args.root)
    if args.json:
        print(json.dumps([asdict(item) for item in findings], indent=2))
    else:
        for item in findings:
            print(f"[{item.severity}] {item.issue} {item.path}: {item.message}")
    return 1 if any(item.severity == "error" for item in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
