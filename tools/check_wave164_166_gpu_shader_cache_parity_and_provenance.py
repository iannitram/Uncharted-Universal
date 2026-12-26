# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 164-166 GPU shader cache key/toggle parity and Train 68 vendor provenance.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave162-166-imported-bbcpu-range-bbrecomp-alloc-and-shader-cache-parity.md.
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
            "shader_env_new_constants",
            'inline constexpr const char* FocusFix = "BB_FOCUS_FIX";' in shader_env
            and 'inline constexpr const char* PrepCompile = "BB_PREP_COMPILE";' in shader_env,
            "BbShaderEnv::FocusFix and PrepCompile constants",
        )
        _check(
            checks,
            "shader_env_nan_guard_mode",
            "inline constexpr int ParseNanGuardMode(const char* raw) noexcept" in shader_env
            and "inline int ParseEnvNanGuardMode() noexcept" in shader_env
            and "detail::TrimAsciiWhitespace(raw)" in shader_env,
            "ParseNanGuardMode and ParseEnvNanGuardMode trim whitespace",
        )

    nan_guard = _read_text(root / "gpu/shim/bbport_nan_guard.h")
    _check(
        checks,
        "nan_guard_delegates_to_shader_env",
        nan_guard is not None
        and '#include "bbport_shader_env.h"' in nan_guard
        and "BbShaderEnv::ParseNanGuardMode(raw)" in nan_guard
        and "BbShaderEnv::ParseEnvNanGuardMode()" in nan_guard
        and "std::getenv(\"BB_NAN_GUARD\")" not in nan_guard,
        "bbport_nan_guard.h delegates to BbShaderEnv::ParseNanGuardMode",
    )

    focus_fix = _read_text(root / "gpu/shim/bbport_focus_fix.h")
    _check(
        checks,
        "focus_fix_delegates_to_shader_env",
        focus_fix is not None
        and '#include "bbport_shader_env.h"' in focus_fix
        and "inline bool FocusFixEnabled() noexcept" in focus_fix
        and "BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::FocusFix, true)" in focus_fix
        and "std::getenv(\"BB_FOCUS_FIX\")" not in focus_fix,
        "bbport_focus_fix.h delegates to BbShaderEnv::ParseEnvBoolToggle",
    )

    preload = _read_text(root / "gpu/shim/bbport_shader_preload.h")
    _check(
        checks,
        "preload_wave164_feature_flags",
        preload is not None
        and "inline constexpr u64 NanGuardClampInf = 1ull << 9;" in preload
        and "inline constexpr u64 FocusFix = 1ull << 10;" in preload
        and "BbShaderEnv::ParseEnvNanGuardMode()" in preload
        and "flags |= FeatureFlag::NanGuardClampInf;" in preload
        and "flag_on(BbShaderEnv::FocusFix, true)" in preload
        and "flags |= FeatureFlag::FocusFix;" in preload,
        "bbport_shader_preload.h tracks NanGuardClampInf and FocusFix flags",
    )

    pipeline_cache = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp")
    _check(
        checks,
        "pipeline_cache_uses_shader_env",
        pipeline_cache is not None
        and '#include "bbport_shader_env.h"' in pipeline_cache
        and "std::getenv(BbShaderEnv::InterpIntFix)" in pipeline_cache
        and "BbShaderEnv::detail::TrimAsciiWhitespace(env)" in pipeline_cache
        and "BbShaderEnv::ParseBoolToggle(env, false)" in pipeline_cache
        and "std::getenv(BbShaderEnv::PrepCompile)" in pipeline_cache
        and "BbShaderEnv::ParseBoolToggle(env, worker_compile)" in pipeline_cache
        and 'std::getenv("BB_INTERP_INT_FIX")' not in pipeline_cache
        and 'std::getenv("BB_PREP_COMPILE")' not in pipeline_cache,
        "vk_pipeline_cache.cpp routes BB_INTERP_INT_FIX and BB_PREP_COMPILE through BbShaderEnv",
    )

    boundary_h = _read_text(root / "gpu/shim/bbport_core_boundary.h")
    _check(
        checks,
        "core_boundary_allows_shader_env",
        boundary_h is not None and '"bbport_shader_env.h"' in boundary_h,
        "gpu/shim/bbport_core_boundary.h allowlists bbport_shader_env.h",
    )

    test_nan = _read_text(root / "tests/test_nan_guard.cpp")
    _check(
        checks,
        "test_nan_guard_wave164",
        test_nan is not None and "BbNanGuard::ParseNanGuardMode(" in test_nan,
        "tests/test_nan_guard.cpp covers ParseNanGuardMode",
    )

    test_preload = _read_text(root / "tests/test_shader_preload.cpp")
    _check(
        checks,
        "test_shader_preload_wave164",
        test_preload is not None
        and "TestNanGuardAndFocusFixFlagParity()" in test_preload
        and "FeatureFlag::NanGuardClampInf" in test_preload
        and "FeatureFlag::FocusFix" in test_preload,
        "tests/test_shader_preload.cpp covers Wave 164 parity",
    )

    bbcpu_vendor = _read_text(root / "apple/vendor/bbcpu/VENDOR.txt")
    _check(
        checks,
        "bbcpu_vendor_wave162",
        bbcpu_vendor is not None and "Wave 162 (#928)" in bbcpu_vendor,
        "apple/vendor/bbcpu/VENDOR.txt records Wave 162 (#928)",
    )

    bbrecomp_vendor = _read_text(root / "apple/vendor/bloodborne-recomp/VENDOR.txt")
    _check(
        checks,
        "bbrecomp_vendor_wave163",
        bbrecomp_vendor is not None and "Wave 163 (#929)" in bbrecomp_vendor,
        "apple/vendor/bloodborne-recomp/VENDOR.txt records Wave 163 (#929)",
    )

    gpu_vendor = _read_text(root / "gpu/VENDOR.txt")
    _check(
        checks,
        "gpu_vendor_wave164_165",
        gpu_vendor is not None and "Wave 164-165 (#978, #905, #895)" in gpu_vendor,
        "gpu/VENDOR.txt records Wave 164-165 (#978, #905, #895)",
    )

    triage_md = _read_text(root / "docs/shadps4-triage.md")
    _check(
        checks,
        "shadps4_triage_wave164_165",
        triage_md is not None and "Wave 164–165 (`#978`, `#905`, `#895`)" in triage_md,
        "docs/shadps4-triage.md records Wave 164-165 parity",
    )

    wave_doc = _read_text(root / "docs/wave162-166-imported-bbcpu-range-bbrecomp-alloc-and-shader-cache-parity.md")
    _check(
        checks,
        "wave162_166_doc_exists",
        wave_doc is not None and "Waves 162–166 (Train 68)" in wave_doc,
        "docs/wave162-166-imported-bbcpu-range-bbrecomp-alloc-and-shader-cache-parity.md",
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
    parser = argparse.ArgumentParser(description="Audit Waves 164-166 GPU shader cache parity and provenance.")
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
