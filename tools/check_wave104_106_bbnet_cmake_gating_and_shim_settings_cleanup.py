# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 104-106 BB_ONLINE CMake gating, bbport_settings cleanup, and 12-resolution parity.
# How it fits: Complements C++ roundtrip/overlay tests in Train 56 by checking CMake/shim invariants and blueprint rules without external tools.
# What to read next: tests/test_wave104_106_bbnet_cmake_gating_and_shim_settings_cleanup.py and docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_cmake_bb_online_option(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/CMakeLists.txt")
    opt = 'option(BB_ONLINE "Build and link shadNet/bbnet online co-op support" OFF)'
    if opt not in text:
        return False, "gpu/CMakeLists.txt missing option(BB_ONLINE ... OFF)"
    if "if (BB_ONLINE)" not in text:
        return False, "gpu/CMakeLists.txt missing if (BB_ONLINE) guard"
    return True, "gpu/CMakeLists.txt declares option(BB_ONLINE ... OFF) and gates bbnet block"


def _check_cmake_bbnet_deps_inside_guard(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/CMakeLists.txt")
    if "if (BB_ONLINE)" not in text:
        return False, "gpu/CMakeLists.txt missing if (BB_ONLINE)"
    before, after = text.split("if (BB_ONLINE)", 1)
    for token in ("add_library(bbnet", "BBNET_SOURCES", "find_package(OpenSSL", "find_package(Protobuf"):
        if token in before:
            return False, f"gpu/CMakeLists.txt evaluates {token} before if (BB_ONLINE)"
    needed_after = ("add_library(bbnet", "target_link_libraries(bbgpu PUBLIC bbnet)", "BB_ONLINE=1")
    missing = [s for s in needed_after if s not in after]
    if missing:
        return False, f"gpu/CMakeLists.txt BB_ONLINE block missing: {missing}"
    return True, "gpu/CMakeLists.txt keeps bbnet, Protobuf, and OpenSSL inside if (BB_ONLINE)"


def _check_bbgpu_offline_bbnet_stub(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbgpu.cpp")
    if "#if defined(BB_ONLINE) && BB_ONLINE" not in text:
        return False, "gpu/shim/bbgpu.cpp missing #if defined(BB_ONLINE) && BB_ONLINE guard"
    if 'extern "C" void bbnet_configure(' not in text:
        return False, "gpu/shim/bbgpu.cpp missing offline extern \"C\" void bbnet_configure stub"
    return True, "gpu/shim/bbgpu.cpp guards bbnet_register and provides offline bbnet_configure stub"


def _check_settings_header_purges_effects_and_lod(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_settings.h")
    forbidden = (
        "struct Effect",
        "EffectCount",
        "startup_effects",
        "model_lod",
        "startup_model_lod",
        "cheat_no_death",
        "tweak_no_rally",
    )
    found = [s for s in forbidden if s in text]
    if found:
        return False, f"bbport_settings.h still contains dead Bloodborne symbols: {found}"
    return True, "bbport_settings.h removes dead Bloodborne Effect table and model_lod fields"


def _check_settings_header_12_resolutions(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_settings.h")
    needed = (
        "1280, 1920, 2560, 3840, 1600, 1920, 2560, 2560, 2880, 3200, 3440, 5120",
        "720, 1080, 1440, 2160, 900, 1200, 1080, 1600, 1620, 1800, 1440, 2160",
        "inline constexpr int OutputDefault = 1;",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbport_settings.h missing 12-resolution OutputWidths/OutputHeights parity: {missing}"
    return True, "bbport_settings.h defines all 12 launcher output resolutions with OutputDefault = 1"


def _check_settings_cpp_purges_bloodborne_keys(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_settings.cpp")
    forbidden = (
        "cheat_no_death",
        "tweak_no_rally",
        "tweak_ragdoll",
        "EffectCount",
        "startup_effects",
        "model_lod",
        "startup_model_lod",
    )
    found = [s for s in forbidden if s in text]
    if found:
        return False, f"bbport_settings.cpp still contains dead Bloodborne keys: {found}"
    return True, "bbport_settings.cpp purges dead Bloodborne effects and model_lod serialization"


def _check_overlay_cpp_12_resolutions_and_cleanup(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_overlay.cpp")
    needed = (
        '"3440 x 1440", "5120 x 2160"',
        "static_assert(int(sizeof(outputs) / sizeof(outputs[0])) == BbSettings::OutputCount);",
        "std::clamp(int(s.output_res), 0, BbSettings::OutputCount - 1)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbport_overlay.cpp missing 12-resolution combo parity: {missing}"
    for bad in ("EffectCount", "model_lod", "startup_effects"):
        if bad in text:
            return False, f"bbport_overlay.cpp still references removed symbol {bad}"
    return True, "bbport_overlay.cpp syncs 12 output labels and clamps output_res safely"


def _check_roundtrip_test_updated(root: Path) -> tuple[bool, str]:
    text = _read(root, "tests/test_settings_roundtrip.cpp")
    for bad in ("EffectCount", "s.model_lod", "s.effects", "s.startup_effects"):
        if bad in text:
            return False, f"tests/test_settings_roundtrip.cpp still mutates removed field {bad}"
    if "s.output_res = 11" not in text or "5120x2160" not in text:
        return False, "tests/test_settings_roundtrip.cpp does not exercise output_res = 11 (5120x2160)"
    return True, "tests/test_settings_roundtrip.cpp validates output_res = 11 (5120x2160) and removed keys"


def _check_wave102_106_blueprint(root: Path) -> tuple[bool, str]:
    rel = "docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md"
    path = root / rel
    if not path.is_file():
        return False, f"missing {rel}"
    raw = path.read_bytes()
    if len(raw) > 4500:
        return False, f"{rel} exceeds 4500 bytes ({len(raw)})"
    text = raw.decode("utf-8")
    if "<br>" in text or "\n---\n" in text:
        return False, f"{rel} contains forbidden <br> tag or horizontal rule"
    for line in text.splitlines():
        if line.strip().startswith("|") and line.count("|") - 1 > 5:
            return False, f"{rel} contains a table row with >5 columns"
    if "Catch 1" not in text or "BB_ONLINE" not in text:
        return False, f"{rel} missing Carbon Wave 106 catches or BB_ONLINE summary"
    return True, f"{rel} valid ({len(raw)} bytes)"


CHECKS: list[tuple[str, Callable[[Path], tuple[bool, str]]]] = [
    ("cmake_bb_online_option_off", _check_cmake_bb_online_option),
    ("cmake_bbnet_deps_gated", _check_cmake_bbnet_deps_inside_guard),
    ("bbgpu_offline_bbnet_configure_stub", _check_bbgpu_offline_bbnet_stub),
    ("settings_header_purges_effects_and_lod", _check_settings_header_purges_effects_and_lod),
    ("settings_header_12_resolutions", _check_settings_header_12_resolutions),
    ("settings_cpp_purges_bloodborne_keys", _check_settings_cpp_purges_bloodborne_keys),
    ("overlay_cpp_12_resolutions_and_cleanup", _check_overlay_cpp_12_resolutions_and_cleanup),
    ("settings_roundtrip_test_updated", _check_roundtrip_test_updated),
    ("wave102_106_blueprint_valid", _check_wave102_106_blueprint),
]


def run_audit(root: Path) -> dict[str, object]:
    results = []
    passed = 0
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except OSError as exc:
            ok, detail = False, f"missing/unreadable file: {exc}"
        if ok:
            passed += 1
        results.append({"name": name, "passed": ok, "detail": detail})
    return {
        "suite": "wave104-106",
        "passed": passed,
        "total": len(CHECKS),
        "clean": passed == len(CHECKS),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 104-106 BB_ONLINE gating and bbport_settings cleanup.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["clean"] else "FAIL"
        print(f"[wave104-106] {status} ({report['passed']}/{report['total']} checks)")
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  - FAIL {item['name']}: {item['detail']}")

    if args.strict and not report["clean"]:
        return 1
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
