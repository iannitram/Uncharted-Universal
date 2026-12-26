# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Train 74 (Waves 192-196) imported GPU env-parsing hardening.
# How it fits: Run locally or in CI with --repo-root/--root, --strict, and --json; pure Python stdlib only.
# What to read next: docs/wave192-196-imported-gpu-env-parsing.md.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ATOI_RE = re.compile(r"\bstd::atoi\s*\(")
RAW_STRTOUL_RE = re.compile(r"\bstd::strtoul\s*\(")
PARSE_U64_RE = re.compile(r"\bBbThreads::ParseEnvU64Bounded\s*\(")
PARSE_INT_RE = re.compile(r"\bBbThreads::ParseEnvIntBounded\s*\(")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def _extract_env_window(text: str, env_var: str, before: int, after: int) -> str | None:
    lines = text.splitlines()
    token = f'std::getenv("{env_var}")'
    idx = None
    for i, line in enumerate(lines):
        if token in line:
            idx = i
            break
    if idx is None:
        return None
    start = max(0, idx - before)
    end = min(len(lines), idx + after + 1)
    return "\n".join(lines[start:end])


def check_vk_dlss(text: str) -> tuple[bool, str]:
    window = _extract_env_window(text, "BB_DLSS_PRESET", 3, 18)
    if window is None:
        return False, 'missing std::getenv("BB_DLSS_PRESET")'
    if ATOI_RE.search(window):
        return False, "found raw std::atoi near BB_DLSS_PRESET"
    if "env[1] == '\\0'" not in window:
        return False, "missing single-char env[1] == '\\0' guard near BB_DLSS_PRESET"
    if PARSE_U64_RE.search(window) is None:
        return False, "missing BbThreads::ParseEnvU64Bounded near BB_DLSS_PRESET"
    return True, "BB_DLSS_PRESET checks env[1] == '\\0' and uses BbThreads::ParseEnvU64Bounded"


def check_vk_shader_util(text: str) -> tuple[bool, str]:
    window = _extract_env_window(text, "BB_TEST_SPV_SALT", 4, 30)
    if window is None:
        return False, 'missing std::getenv("BB_TEST_SPV_SALT")'
    if RAW_STRTOUL_RE.search(text):
        return False, "found raw std::strtoul in vk_shader_util.cpp"
    for required, label in (
        ("std::optional<u32>", "std::optional<u32>"),
        ("std::strtoull", "std::strtoull"),
        ("errno", "errno check"),
        ("0xFFFFFFFFull", "0xFFFFFFFFull bound"),
    ):
        if required not in window:
            return False, f"missing {label} near BB_TEST_SPV_SALT"
    return True, "BB_TEST_SPV_SALT parses via strtoull + errno + <= 0xFFFFFFFFull into std::optional<u32>"


def check_bbport_write_log(text: str) -> tuple[bool, str]:
    window = _extract_env_window(text, "BB_WRITE_LOG", 4, 8)
    if window is None:
        return False, 'missing std::getenv("BB_WRITE_LOG")'
    if ATOI_RE.search(window):
        return False, "found raw std::atoi near BB_WRITE_LOG"
    if PARSE_INT_RE.search(window) is None or "INT_MAX" not in window:
        return False, "missing BbThreads::ParseEnvIntBounded(..., 0, INT_MAX, 0) near BB_WRITE_LOG"
    return True, "BB_WRITE_LOG uses BbThreads::ParseEnvIntBounded(..., 0, INT_MAX, 0)"


def check_emit_spirv_image(text: str) -> tuple[bool, str]:
    window = _extract_env_window(text, "BB_FORCE_IMAGE", 4, 48)
    if window is None:
        return False, 'missing std::getenv("BB_FORCE_IMAGE")'
    if RAW_STRTOUL_RE.search(window):
        return False, "found raw std::strtoul near BB_FORCE_IMAGE"
    for required, label in (
        ("errno", "errno check"),
        ("':'", "colon delimiter check"),
        ("std::isfinite", "std::isfinite check"),
        ("0xFFFFFFFFull", "0xFFFFFFFFull bound"),
    ):
        if required not in window:
            return False, f"missing {label} near BB_FORCE_IMAGE"
    return True, "BB_FORCE_IMAGE validates errno, ':' delimiters, 32-bit bounds, and std::isfinite"


def check_vk_camera_motion(text: str) -> tuple[bool, str]:
    window = _extract_env_window(text, "BB_VELOCITY_PS", 2, 28)
    if window is None:
        return False, 'missing std::getenv("BB_VELOCITY_PS")'
    if re.search(r"\bbreak\s*;", window):
        return False, "BB_VELOCITY_PS loop still breaks on invalid token instead of skipping to next comma"
    for required, label in (
        ("std::strchr", "comma scan (std::strchr)"),
        ("errno", "errno check"),
        ("0xFFFFFFFFull", "0xFFFFFFFFull bound"),
    ):
        if required not in window:
            return False, f"missing {label} near BB_VELOCITY_PS"
    return True, "BB_VELOCITY_PS validates tokens with errno/32-bit bound and skips to next comma"


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    site_checks = (
        ("vk_dlss_bb_dlss_preset", "gpu/shadps4/video_core/renderer_vulkan/vk_dlss.cpp", check_vk_dlss),
        ("vk_shader_util_bb_test_spv_salt", "gpu/shadps4/video_core/renderer_vulkan/vk_shader_util.cpp", check_vk_shader_util),
        ("bbport_write_log_bb_write_log", "gpu/shim/bbport_write_log.cpp", check_bbport_write_log),
        ("emit_spirv_image_bb_force_image", "gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv_image.cpp", check_emit_spirv_image),
        ("vk_camera_motion_bb_velocity_ps", "gpu/shadps4/video_core/renderer_vulkan/vk_camera_motion.cpp", check_vk_camera_motion),
    )
    for check_id, rel_path, fn in site_checks:
        text = _read_text(root / rel_path)
        if text is None:
            _check(checks, check_id, False, f"missing file {rel_path}")
            continue
        ok, detail = fn(text)
        _check(checks, check_id, ok, f"{rel_path}: {detail}")

    doc_rel = "docs/wave192-196-imported-gpu-env-parsing.md"
    doc_path = root / doc_rel
    doc_text = _read_text(doc_path)
    env_vars = (
        "BB_DLSS_PRESET",
        "BB_TEST_SPV_SALT",
        "BB_WRITE_LOG",
        "BB_FORCE_IMAGE",
        "BB_VELOCITY_PS",
    )
    doc_ok = (
        doc_text is not None
        and len(doc_text.encode("utf-8")) <= 4000
        and not re.search(r"^\s*---\s*$", doc_text, re.M)
        and all(var in doc_text for var in env_vars)
    )
    _check(
        checks,
        "wave192_196_doc_exists",
        doc_ok,
        f"{doc_rel} covers all 5 env vars, <= 4000 bytes, no horizontal rule",
    )

    passed = sum(1 for c in checks if c["ok"])
    failed = len(checks) - passed
    return {
        "strict": strict,
        "passed": passed,
        "total": len(checks),
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Train 74 (Waves 192-196) imported GPU env parsing.")
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any check fails.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary.")
    args = parser.parse_args(argv)

    result = audit(args.repo_root.resolve(), strict=args.strict)
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        for c in result["checks"]:
            tag = "PASS" if c["ok"] else "FAIL"
            print(f"[{tag}] {c['id']}: {c['detail']}")
        print(f"Summary: {result['passed']}/{result['total']} checks passed.")

    if args.strict and not result["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
