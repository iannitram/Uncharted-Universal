# Teaching guide — What it does: Audits Wave 62 Wave 5 GPU contracts for issues #191, #140, #112, #111, #157, #130, and #154.
# How it fits: Pure-stdlib read-only checks over run_env, recipe, time, rasterizer, buffer/texture cache, and flip lock paths.
# What to read next: tests/test_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Callable, Iterable

ISSUES: tuple[int, ...] = (191, 140, 112, 111, 157, 130, 154)

_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TITLE_ID_TOKEN", re.compile("CU" + "SA" + r"\d{5}")),
    ("LEGACY_DUMP_ROOT", re.compile("dvdroot_" + "ps4")),
    ("FORBIDDEN_LICENSE_V3", re.compile("GPL-" + "3\\.0|" + "GPL" + "v3|" + "AG" + "PL")),
)


@dataclass(frozen=True)
class Finding:
    issue: int
    code: str
    severity: str
    file: str
    message: str


def _read_text(repo_root: Path, rel_path: str) -> str | None:
    path = repo_root / rel_path
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _find_existing(repo_root: Path, candidates: tuple[str, ...]) -> tuple[str | None, str | None]:
    for rel in candidates:
        text = _read_text(repo_root, rel)
        if text is not None:
            return rel, text
    return None, None


def strip_comments_and_strings(text: str, *, rust_mode: bool = False) -> str:
    """Strip comments and string/char literals while preserving Rust lifetimes."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            depth = 1
            while i < n and depth > 0:
                if rust_mode and text[i : i + 2] == "/*":
                    depth += 1
                    i += 2
                elif text[i : i + 2] == "*/":
                    depth -= 1
                    i += 2
                else:
                    if text[i] == "\n":
                        out.append("\n")
                    i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        if ch == "'":
            if rust_mode:
                if i + 2 < n and text[i + 1] == "\\":
                    end_esc = text.find("'", i + 2)
                    if end_esc != -1 and end_esc - i <= 6:
                        out.append(" ")
                        i = end_esc + 1
                        continue
                if i + 2 < n and text[i + 2] == "'":
                    out.append(" ")
                    i += 3
                    continue
                if nxt.isalpha() or nxt == "_":
                    out.append("'")
                    i += 1
                    continue
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "'":
                    i += 1
                    break
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_brace_body(text: str, open_idx: int, *, rust_mode: bool = False) -> str | None:
    """Return slice inside balanced braces starting at open_idx, safe for Rust lifetimes."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "{":
        return None
    cleaned = strip_comments_and_strings(text[open_idx:], rust_mode=rust_mode)
    depth = 0
    for idx, ch in enumerate(cleaned):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[: idx + 1]
    return None


def scan_forbidden_tokens(rel_path: str, text: str, issue: int) -> list[Finding]:
    findings: list[Finding] = []
    for code, pat in _FORBIDDEN_PATTERNS:
        if pat.search(text):
            findings.append(
                Finding(
                    issue=issue,
                    code=f"HYGIENE_{code}",
                    severity="error",
                    file=rel_path,
                    message=f"Forbidden hygiene token ({code}) found in {rel_path}.",
                )
            )
    return findings


def audit_191(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    run_env_path = "crates/core/src/run_env.rs"
    run_env = _read_text(repo_root, run_env_path)
    rast_path = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    rast = _read_text(repo_root, rast_path)

    if run_env is None:
        findings.append(Finding(191, "RUN_ENV_MISSING", "error", run_env_path, "Missing crates/core/src/run_env.rs."))
    else:
        if "BB_TINY_READBACK" not in run_env or not re.search(r'BB_TINY_READBACK[^\n]*"0"', run_env):
            findings.append(
                Finding(
                    191,
                    "TINY_READBACK_DEFAULT_MISSING",
                    "error",
                    run_env_path,
                    'Expected explicit BB_TINY_READBACK="0" default for U3.',
                )
            )

    explicit_small_off = bool(
        run_env is not None and re.search(r'BB_READBACK_SMALL_BUFFERS[^\n]*"0"', run_env)
    )
    if rast is None:
        findings.append(Finding(191, "RASTERIZER_MISSING", "error", rast_path, "Missing vk_rasterizer.cpp."))
    else:
        unset_is_on = bool(
            "NoteSmallWrittenBuffers" in rast
            and re.search(r"BB_READBACK_SMALL_BUFFERS[^\n]*!=\s*'0'", rast)
        )
        if unset_is_on and not explicit_small_off:
            findings.append(
                Finding(
                    191,
                    "READBACK_SMALL_UNSET_IS_ON_TRAP",
                    "error",
                    rast_path,
                    "NoteSmallWrittenBuffers treats unset BB_READBACK_SMALL_BUFFERS as enabled while run_env leaves it unset.",
                )
            )

    return findings


def audit_140(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    vram_path, vram = _find_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
            "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
        ),
    )
    if vram is None or vram_path is None:
        findings.append(Finding(140, "VRAM_FILE_MISSING", "error", "vk_vram.h", "Missing vk_vram.h / vk_instance.cpp."))
    else:
        low = vram.lower()
        if "budget" not in low or ("evict" not in low and "pressure" not in low):
            findings.append(
                Finding(
                    140,
                    "VRAM_BUDGET_MISSING",
                    "error",
                    vram_path,
                    "Expected VRAM budget tracking and pressure eviction for small cards.",
                )
            )

    bcache_path = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    bcache = _read_text(repo_root, bcache_path)
    if bcache is None:
        findings.append(Finding(140, "BUFFER_CACHE_MISSING", "error", bcache_path, "Missing buffer_cache.cpp."))
    else:
        low = bcache.lower()
        if "immediate_unmap" in low or "unmap_before_gpu_complete" in low:
            findings.append(
                Finding(
                    140,
                    "IMMEDIATE_UNMAP_BEFORE_GPU_COMPLETE",
                    "error",
                    bcache_path,
                    "Buffer arena must wait for GPU fence/submission completion before unmapping.",
                )
            )
        if "probation" not in low or ("fence" not in low and "completion" not in low):
            findings.append(
                Finding(
                    140,
                    "BUFFER_PROBATION_MISSING",
                    "error",
                    bcache_path,
                    "Expected GPU-completion probation guard in buffer_cache.cpp.",
                )
            )

    tcache_path = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
    tcache = _read_text(repo_root, tcache_path)
    if tcache is None:
        findings.append(Finding(140, "TEXTURE_CACHE_MISSING", "error", tcache_path, "Missing texture_cache.cpp."))
    elif "budget" not in tcache.lower() and "evict" not in tcache.lower():
        findings.append(
            Finding(140, "TEXTURE_EVICTION_MISSING", "error", tcache_path, "Expected VRAM pressure eviction hook.")
        )

    return findings


def audit_112(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bcache_path = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    bcache = _read_text(repo_root, bcache_path)
    if bcache is None:
        findings.append(Finding(112, "BUFFER_CACHE_MISSING", "error", bcache_path, "Missing buffer_cache.cpp."))
    else:
        if "gpu_modified_ranges" not in bcache or "IsRegionGpuModified" not in bcache:
            findings.append(
                Finding(
                    112,
                    "GPU_MODIFIED_RANGES_MISSING",
                    "error",
                    bcache_path,
                    "Expected gpu_modified_ranges / IsRegionGpuModified lock-order site.",
                )
            )

    liv_path = "gpu/shadps4/video_core/amdgpu/liverpool.cpp"
    liv = _read_text(repo_root, liv_path)
    if liv is None:
        findings.append(Finding(112, "LIVERPOOL_MISSING", "error", liv_path, "Missing liverpool.cpp."))
    else:
        low = liv.lower()
        if "circular_flip_wait" in low or "deadlock_flip" in low:
            findings.append(
                Finding(
                    112,
                    "CIRCULAR_FLIP_WAIT",
                    "error",
                    liv_path,
                    "Detected circular wait on flip label signaling thread.",
                )
            )
        if "lock" not in low or "flip" not in low:
            findings.append(
                Finding(
                    112,
                    "FLIP_LOCK_ORDER_MISSING",
                    "error",
                    liv_path,
                    "Expected explicit flip lock-order signaling discipline in liverpool.cpp.",
                )
            )

    gate_path, gate = _find_existing(
        repo_root,
        ("gpu/shim/landing_gate.h", "gpu/shadps4/video_core/amdgpu/landing_gate.h"),
    )
    if gate is None or gate_path is None:
        findings.append(Finding(112, "LANDING_GATE_MISSING", "error", "landing_gate.h", "Missing landing_gate.h."))
    elif "deadlock" in gate.lower() and "no deadlock" not in gate.lower() and "non-deadlock" not in gate.lower():
        findings.append(
            Finding(112, "LANDING_GATE_WAIT_RISK", "error", gate_path, "Potential deadlocking wait in landing_gate.h.")
        )

    return findings


def audit_111(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    run_env_path = "crates/core/src/run_env.rs"
    run_env = _read_text(repo_root, run_env_path)
    if run_env is None:
        findings.append(Finding(111, "RUN_ENV_MISSING", "error", run_env_path, "Missing crates/core/src/run_env.rs."))
    else:
        for gate in ("BB_READBACK_SMALL_GATE", "BB_COPY64_EOP_READBACK"):
            if gate not in run_env:
                findings.append(
                    Finding(111, "U3_READBACK_GATE_MISSING", "error", run_env_path, f"Missing U3 gate {gate}.")
                )
        if "BB_FRAME_STATS" not in run_env:
            findings.append(
                Finding(111, "FRAME_STATS_MISSING", "error", run_env_path, "Missing BB_FRAME_STATS pacing hook.")
            )

    time_path = "crates/runtime/src/time.rs"
    time_rs = _read_text(repo_root, time_path)
    if time_rs is None:
        findings.append(Finding(111, "TIME_RS_MISSING", "error", time_path, "Missing crates/runtime/src/time.rs."))
    else:
        low = time_rs.lower()
        if "mailbox" not in low or "fifo" not in low or "30" not in low or "60" not in low:
            findings.append(
                Finding(
                    111,
                    "PACING_MODES_MISSING",
                    "error",
                    time_path,
                    "Expected 30/60 Hz Mailbox and FIFO pacing coverage in time.rs.",
                )
            )
        if "u1" not in low and "vine" not in low:
            findings.append(
                Finding(
                    111,
                    "U1_CH3_VINE_COVERAGE_MISSING",
                    "error",
                    time_path,
                    "Expected U1 chapter 3 vine-swing timestep/readback coverage.",
                )
            )

    return findings


def audit_157(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    recipe_path = "crates/core/src/recipe.rs"
    recipe = _read_text(repo_root, recipe_path)
    if recipe is None:
        findings.append(Finding(157, "RECIPE_RS_MISSING", "error", recipe_path, "Missing crates/core/src/recipe.rs."))
    else:
        low = recipe.lower()
        if "chapter" not in low and "a/b" not in low and "ab_toggle" not in low:
            findings.append(
                Finding(
                    157,
                    "UNCONDITIONAL_GLITCH_FIX",
                    "error",
                    recipe_path,
                    "Expected chapter-scoped or A/B toggle for U2 #123 glitch-fix defaults.",
                )
            )

    rast_path = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    rast = _read_text(repo_root, rast_path)
    if rast is None:
        findings.append(Finding(157, "RASTERIZER_MISSING", "error", rast_path, "Missing vk_rasterizer.cpp."))
    elif "BB_FRAME_STATS" not in rast:
        findings.append(
            Finding(
                157,
                "RASTERIZER_FRAME_STATS_MISSING",
                "error",
                rast_path,
                "Expected BB_FRAME_STATS=1 cost isolation hook in vk_rasterizer.cpp.",
            )
        )

    return findings


def audit_130(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    pipe_path, pipe = _find_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
            "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ),
    )
    if pipe is None or pipe_path is None:
        findings.append(
            Finding(130, "PIPELINE_COMMON_MISSING", "error", "vk_pipeline_common.cpp", "Missing pipeline/rasterizer file.")
        )
    else:
        low = pipe.lower()
        if "nan" not in low or "blend" not in low:
            findings.append(
                Finding(
                    130,
                    "PARTICLE_NAN_GUARD_MISSING",
                    "error",
                    pipe_path,
                    "Expected particle blend / NaN guard for U-BLACKPIX kills and treasures.",
                )
            )

    tcache_path = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
    tcache = _read_text(repo_root, tcache_path)
    if tcache is None:
        findings.append(Finding(130, "TEXTURE_CACHE_MISSING", "error", tcache_path, "Missing texture_cache.cpp."))
    else:
        low = tcache.lower()
        if "clear" not in low and "init" not in low:
            findings.append(
                Finding(
                    130,
                    "POST_PROCESS_INIT_GUARD_MISSING",
                    "error",
                    tcache_path,
                    "Expected post-process render target initialization/clear guard.",
                )
            )

    return findings


def audit_154(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    light_path, light = _find_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
            "gpu/shadps4/video_core/shader/translate.cpp",
            "gpu/shadps4/video_core/shader/sampler.cpp",
        ),
    )
    if light is None or light_path is None:
        findings.append(
            Finding(154, "LIGHTING_FILE_MISSING", "error", "vk_rasterizer.cpp", "Missing lighting/rasterizer file.")
        )
        return findings

    low = light.lower()
    if "drop_projected_light" in low or "zero_light_binding" in low:
        findings.append(
            Finding(
                154,
                "DROPPED_PROJECTED_LIGHT_BINDING",
                "error",
                light_path,
                "Projected light binding is dropped or zeroed.",
            )
        )
    if "clamp_light_cookie" in low:
        findings.append(
            Finding(
                154,
                "CLAMPED_LIGHT_COOKIE_SAMPLER",
                "error",
                light_path,
                "Light-cookie sampler is overly clamped, breaking flashlight/torch projection.",
            )
        )
    if "projected" not in low and "cubemap" not in low and "depth_proj" not in low:
        findings.append(
            Finding(
                154,
                "PROJECTED_LIGHT_PASS_MISSING",
                "error",
                light_path,
                "Expected projected light-pass texture/cubemap/depth-proj sampling preservation.",
            )
        )
    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    191: audit_191,
    140: audit_140,
    112: audit_112,
    111: audit_111,
    157: audit_157,
    130: audit_130,
    154: audit_154,
}


def run_audit(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    selected = tuple(ISSUES if issues is None else issues)
    results: list[Finding] = []
    for issue in selected:
        auditor = AUDITORS.get(issue)
        if auditor is None:
            raise ValueError(f"Unsupported issue: {issue}")
        results.extend(auditor(repo_root))
    return results


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    parsed: list[int] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        parsed.append(int(item))
    return tuple(parsed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 62 Wave 5 GPU contracts.")
    parser.add_argument("--repo-root", default=".", help="Path to repository root.")
    parser.add_argument("--issues", default=None, help="Comma-separated issue numbers.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when findings are present.")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root)
    selected = _parse_issues(args.issues)
    findings = run_audit(repo_root, selected)

    if args.json:
        print(json.dumps({"issues": list(selected), "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"[#{f.issue}] {f.severity.upper()} {f.code} ({f.file}): {f.message}")
        print(f"Total findings: {len(findings)}")

    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    sys.exit(main())
