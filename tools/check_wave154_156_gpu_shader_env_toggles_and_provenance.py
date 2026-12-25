# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 154-156 GPU shader env toggle parity, preload cache flags, and vendor provenance.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    shader_env = _read_text(root / "gpu/shim/bbport_shader_env.h")
    _check(checks, "shader_env_exists", shader_env is not None, "gpu/shim/bbport_shader_env.h")
    if shader_env is not None:
        _check(
            checks,
            "shader_env_log_lds_const",
            'inline constexpr const char* LogLds = "BB_LOG_LDS";' in shader_env,
            "BbShaderEnv::LogLds constant",
        )
        _check(
            checks,
            "shader_env_bool_toggles",
            "inline constexpr bool ParseBoolToggle(std::string_view raw, bool default_val)" in shader_env
            and "inline bool ParseEnvBoolToggle(const char* env_name, bool default_val)" in shader_env,
            "ParseBoolToggle and ParseEnvBoolToggle",
        )
        _check(
            checks,
            "shader_env_exact_one_toggles",
            "inline constexpr bool ParseExactOneToggle(std::string_view raw)" in shader_env
            and "inline bool ParseEnvExactOneToggle(const char* env_name)" in shader_env
            and 'detail::TrimAsciiWhitespace(raw) == "1"' in shader_env,
            "ParseExactOneToggle and ParseEnvExactOneToggle",
        )

    preload = _read_text(root / "gpu/shim/bbport_shader_preload.h")
    _check(checks, "preload_exists", preload is not None, "gpu/shim/bbport_shader_preload.h")
    if preload is not None:
        _check(
            checks,
            "preload_trimmed_flags",
            "const std::string_view trimmed = trim_ws(env);" in preload
            and 'return trimmed.empty() ? default_val : (trimmed != "0");' in preload
            and 'return trim_ws(env) == "1";' in preload,
            "CurrentFeatureFlags trims ASCII whitespace and matches ParseBoolToggle / ParseExactOneToggle",
        )

    effect_clamp = _read_text(root / "gpu/shadps4/shader_recompiler/ir/passes/effect_loop_clamp_pass.cpp")
    _check(
        checks,
        "effect_loop_clamp_uses_shader_env",
        effect_clamp is not None
        and '#include "bbport_shader_env.h"' in effect_clamp
        and "BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::EffectLoopClamp, true)" in effect_clamp,
        "effect_loop_clamp_pass.cpp delegates to BbShaderEnv::ParseEnvBoolToggle",
    )

    bounds_pass = _read_text(root / "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_bounds_pass.cpp")
    _check(
        checks,
        "shared_memory_bounds_uses_shader_env",
        bounds_pass is not None
        and '#include "bbport_shader_env.h"' in bounds_pass
        and "!BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::LdsBounds, true)" in bounds_pass,
        "shared_memory_bounds_pass.cpp delegates to BbShaderEnv::ParseEnvBoolToggle",
    )

    barrier_pass = _read_text(root / "gpu/shadps4/shader_recompiler/ir/passes/shared_memory_barrier_pass.cpp")
    _check(
        checks,
        "shared_memory_barrier_uses_exact_one",
        barrier_pass is not None
        and '#include "bbport_shader_env.h"' in barrier_pass
        and "BbShaderEnv::ParseEnvExactOneToggle(BbShaderEnv::WaveBufferBarriers)" in barrier_pass
        and "BbShaderEnv::ParseEnvExactOneToggle(BbShaderEnv::LogLds)" in barrier_pass,
        "shared_memory_barrier_pass.cpp routes WaveBufferBarriers and LogLds through ParseEnvExactOneToggle",
    )

    cfg_cpp = _read_text(root / "gpu/shadps4/shader_recompiler/frontend/control_flow_graph.cpp")
    _check(
        checks,
        "control_flow_graph_uses_shader_env",
        cfg_cpp is not None
        and '#include "bbport_shader_env.h"' in cfg_cpp
        and "BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::ScopeSplitBarrier, true)" in cfg_cpp,
        "control_flow_graph.cpp routes ScopeSplitBarrier through BbShaderEnv::ParseEnvBoolToggle",
    )

    test_preload = _read_text(root / "tests/test_shader_preload.cpp")
    _check(
        checks,
        "test_shader_preload_wave154",
        test_preload is not None
        and "TestShaderEnvToggleAndPreloadFlagParity()" in test_preload
        and "BbShaderEnv::ParseBoolToggle(" in test_preload
        and "BbShaderEnv::ParseExactOneToggle(" in test_preload,
        "tests/test_shader_preload.cpp verifies BbShaderEnv and CurrentFeatureFlags parity",
    )

    gpu_vendor = _read_text(root / "gpu/VENDOR.txt")
    _check(
        checks,
        "gpu_vendor_wave154",
        gpu_vendor is not None and "Wave 154 (#978, #905, #895)" in gpu_vendor,
        "gpu/VENDOR.txt records Wave 154 (#978, #905, #895)",
    )

    triage_md = _read_text(root / "docs/shadps4-triage.md")
    _check(
        checks,
        "shadps4_triage_wave154",
        triage_md is not None and "Wave 154 (`#978`, `#905`, `#895`)" in triage_md,
        "docs/shadps4-triage.md records Wave 154 shader env toggle parity",
    )

    boundary_h = _read_text(root / "gpu/shim/bbport_core_boundary.h")
    _check(
        checks,
        "core_boundary_allows_shader_env",
        boundary_h is not None and '"bbport_shader_env.h"' in boundary_h,
        "gpu/shim/bbport_core_boundary.h allowlists bbport_shader_env.h",
    )

    wave_doc = _read_text(root / "docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md")
    _check(
        checks,
        "wave152_156_doc_exists",
        wave_doc is not None
        and "Waves 152–156 (Train 66)" in wave_doc
        and "BbShaderEnv" in wave_doc,
        "docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md",
    )

    failed = [c for c in checks if not c["ok"]]
    return {
        "ok": len(failed) == 0,
        "strict": strict,
        "total": len(checks),
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 154-156 GPU shader env toggles and provenance.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    result = audit(args.root, strict=args.strict)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in result["checks"]:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"[{status}] {item['id']}: {item['detail']}")
        print(f"Summary: {result['passed']}/{result['total']} checks passed")
    return 0 if (result["ok"] or not args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
