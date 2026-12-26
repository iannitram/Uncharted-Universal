# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Train 72 (Waves 182-186) imported gpu/shadps4 base-10 env-parsing hardening.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; pure Python stdlib only.
# What to read next: docs/wave182-186-imported-gpu-env-hardening.md.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

RAW_STRTO_RE = re.compile(r"\bstd::strto(?:l|ul|ull|ll)\s*\(")
BOUNDED_HELPER_RE = re.compile(r"\bBbThreads::ParseEnv(?:Int|U64)Bounded\s*\(")

TARGET_SITES: tuple[dict[str, Any], ...] = (
    {
        "id": "gnmdriver_bb_max_frames_ahead",
        "path": "gpu/shadps4/core/libraries/gnmdriver/gnmdriver.cpp",
        "env_var": "BB_MAX_FRAMES_AHEAD",
        "window_before": 4,
        "window_after": 10,
    },
    {
        "id": "p2p_sockets_shadps4_p2p_port",
        "path": "gpu/shadps4/core/libraries/network/p2p_sockets.cpp",
        "env_var": "SHADPS4_P2P_PORT",
        "window_before": 2,
        "window_after": 14,
    },
    {
        "id": "vk_runtime_bb_tracker_cap",
        "path": "gpu/shadps4/video_core/renderer_vulkan/vk_runtime.h",
        "env_var": "BB_TRACKER_CAP",
        "window_before": 2,
        "window_after": 10,
    },
    {
        "id": "srt_bb_readconst_window_dwords",
        "path": "gpu/shadps4/shader_recompiler/ir/passes/srt.h",
        "env_var": "BB_READCONST_WINDOW_DWORDS",
        "window_before": 2,
        "window_after": 10,
    },
    {
        "id": "liverpool_bb_submit_delay_us",
        "path": "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "env_var": "BB_SUBMIT_DELAY_US",
        "window_before": 4,
        "window_after": 8,
    },
)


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
    """Return the line window around the std::getenv(<env_var>) call, or the env var itself."""
    lines = text.splitlines()
    getenv_token = f'std::getenv("{env_var}")'
    idx = None
    for i, line in enumerate(lines):
        if getenv_token in line:
            idx = i
            break
    if idx is None:
        return None
    start = max(0, idx - before)
    end = min(len(lines), idx + after + 1)
    return "\n".join(lines[start:end])


def check_site_text(
    text: str,
    env_var: str,
    window_before: int = 4,
    window_after: int = 12,
) -> tuple[bool, str]:
    """Check one env-parsing site snippet for absence of raw strto* and presence of ParseEnv*Bounded."""
    window = _extract_env_window(text, env_var, window_before, window_after)
    if window is None:
        return False, f'missing std::getenv("{env_var}")'
    raw_match = RAW_STRTO_RE.search(window)
    if raw_match is not None:
        return False, f"found raw {raw_match.group(0).strip()} near {env_var}"
    if BOUNDED_HELPER_RE.search(window) is None:
        return False, f"missing BbThreads::ParseEnv*Bounded near {env_var}"
    return True, f"{env_var} uses BbThreads::ParseEnv*Bounded with no raw strto*"


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    for site in TARGET_SITES:
        rel_path = site["path"]
        text = _read_text(root / rel_path)
        if text is None:
            _check(checks, site["id"], False, f"missing file {rel_path}")
            continue
        ok, detail = check_site_text(
            text,
            site["env_var"],
            window_before=site["window_before"],
            window_after=site["window_after"],
        )
        _check(checks, site["id"], ok, f"{rel_path}: {detail}")

    triage_md = _read_text(root / "docs/shadps4-triage.md")
    _check(
        checks,
        "shadps4_triage_train72",
        triage_md is not None
        and "Train 72 / Waves 182–186" in triage_md
        and "BB_SUBMIT_DELAY_US" in triage_md,
        "docs/shadps4-triage.md records Train 72 / Waves 182–186",
    )

    vendor_txt = _read_text(root / "gpu/VENDOR.txt")
    _check(
        checks,
        "gpu_vendor_train72",
        vendor_txt is not None
        and "Train 72 / Waves 182-186" in vendor_txt
        and "BB_SUBMIT_DELAY_US" in vendor_txt,
        "gpu/VENDOR.txt records Train 72 / Waves 182-186",
    )

    doc_path = root / "docs/wave182-186-imported-gpu-env-hardening.md"
    wave_doc = _read_text(doc_path)
    _check(
        checks,
        "wave182_186_doc_exists",
        wave_doc is not None
        and all(site["env_var"] in wave_doc for site in TARGET_SITES)
        and "\n---\n" not in wave_doc
        and len(wave_doc.encode("utf-8")) <= 4000,
        "docs/wave182-186-imported-gpu-env-hardening.md covers all 5 env vars, <= 4000 bytes, no hr",
    )

    failed = [c for c in checks if not c["ok"]]
    ok = len(failed) == 0 if strict or True else True
    return {
        "ok": ok,
        "total": len(checks),
        "failed": len(failed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Train 72 (Waves 182-186) imported GPU env-parsing hardening."
    )
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path("."))
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any failure.")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    result = audit(args.root.resolve(), strict=args.strict)
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        for check in result["checks"]:
            status = "PASS" if check["ok"] else "FAIL"
            print(f"[{status}] {check['id']}: {check['detail']}")
        print(f"Summary: {result['total'] - result['failed']}/{result['total']} checks passed.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
