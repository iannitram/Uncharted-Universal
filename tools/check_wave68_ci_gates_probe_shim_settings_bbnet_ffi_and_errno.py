# SPDX-License-Identifier: GPL-2.0-only
"""Wave 68 (Wave 3) auditor: CI gates, probe boundary, shim settings, bbnet, FFI, and errno.

Covers issues #913, #1014, #1000, #963, #959, #953, and #938.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (913, 1014, 1000, 963, 959, 953, 938)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _issue_result(issue: int, errors: list[str], notes: list[str] | None = None) -> dict[str, object]:
    return {
        "issue": issue,
        "status": "ok" if not errors else "failed",
        "errors": errors,
        "error_count": len(errors),
        "notes": notes or [],
    }


def check_issue_913(root: Path) -> dict[str, object]:
    """Audit tools/ci_unittest.py 3-OS runner and CI test-gate parity."""
    errors: list[str] = []
    notes: list[str] = []
    ci_py = root / "tools" / "ci_unittest.py"
    if not ci_py.is_file():
        errors.append("Missing tools/ci_unittest.py")
    else:
        text = _read_text(ci_py)
        for token in ("--platform", "linux", "windows", "macos"):
            if token not in text:
                errors.append(f"tools/ci_unittest.py missing {token} support")

    skips_path = root / "tools" / "expected-test-skips.json"
    if not skips_path.is_file():
        errors.append("Missing tools/expected-test-skips.json")
    else:
        try:
            data = json.loads(_read_text(skips_path))
        except json.JSONDecodeError:
            errors.append("tools/expected-test-skips.json is invalid JSON")
            data = {}
        if isinstance(data, dict):
            for os_name in ("linux", "windows", "macos"):
                if os_name not in data:
                    errors.append(f"tools/expected-test-skips.json missing key: {os_name}")

    gate_path = root / "tools" / "check_no_game_data.sh"
    if not gate_path.is_file():
        errors.append("Missing tools/check_no_game_data.sh")
    else:
        gate_text = _read_text(gate_path)
        if not (".zip" in gate_text and (".tar.gz" in gate_text or ".tgz" in gate_text)):
            errors.append("tools/check_no_game_data.sh must inspect both .zip and .tar.gz/.tgz archives")

    return _issue_result(913, errors, notes)


def check_issue_1014(root: Path) -> dict[str, object]:
    """Audit src/probe.c boundary vs Rust loader and uncharted_run_main.c."""
    errors: list[str] = []
    notes: list[str] = []
    loader_rs = root / "crates" / "runtime" / "src" / "loader.rs"
    if not loader_rs.is_file():
        errors.append("Missing crates/runtime/src/loader.rs")

    run_main = root / "crates" / "runtime" / "c" / "uncharted_run_main.c"
    if not run_main.is_file():
        errors.append("Missing crates/runtime/c/uncharted_run_main.c")

    loader_dir = root / "crates" / "runtime" / "src" / "loader"
    if not loader_dir.is_dir():
        errors.append("Missing crates/runtime/src/loader directory")
    else:
        for required in ("entry.rs", "image.rs", "patches.rs"):
            if not (loader_dir / required).is_file():
                errors.append(f"Missing crates/runtime/src/loader/{required}")

    probe_c = root / "src" / "probe.c"
    if probe_c.is_file():
        notes.append("src/probe.c still present during transition; Rust loader owns entry/image/patches parity")

    entry_rs = root / "crates" / "runtime" / "src" / "loader" / "entry.rs"
    if entry_rs.is_file():
        if re.search(r"#!\[allow\(unused_variables\)\]", _read_text(entry_rs)):
            errors.append("crates/runtime/src/loader/entry.rs must not set file-wide #![allow(unused_variables)]")

    lib_rs = root / "crates" / "runtime" / "src" / "lib.rs"
    if lib_rs.is_file() and re.search(r"#!\[allow\(unused_variables\)\]", _read_text(lib_rs)):
        notes.append("Follow-up: crates/runtime/src/lib.rs still carries #![allow(unused_variables)]")

    return _issue_result(1014, errors, notes)


def check_issue_1000(root: Path) -> dict[str, object]:
    """Audit gpu/shim/bbport_settings.h & gpu/bbnet/ single-source-of-truth contract."""
    errors: list[str] = []
    notes: list[str] = []
    hdr = root / "gpu" / "shim" / "bbport_settings.h"
    impl = root / "gpu" / "shim" / "bbport_settings.cpp"
    if not hdr.is_file():
        errors.append("Missing gpu/shim/bbport_settings.h")
    if not impl.is_file():
        errors.append("Missing gpu/shim/bbport_settings.cpp")
    if hdr.is_file() and impl.is_file():
        combined = _read_text(hdr) + "\n" + _read_text(impl)
        if re.search(r"overwrite.*bbport\.ini|truncate.*bbport\.ini", combined, re.IGNORECASE):
            errors.append("gpu/shim/bbport_settings must not destructively overwrite/truncate bbport.ini")
        if "5120" not in combined:
            notes.append("Follow-up: OutputWidths[] does not yet include 5120 (5K2K 5120x2160 parity)")
        if "DetectDeviceProfile" in combined:
            notes.append("Follow-up: DetectDeviceProfile remains in bbport_settings pending Rust convergence")
        if "StereoAnaglyph" in combined:
            notes.append("Follow-up: StereoAnaglyph remains in bbport_settings pending cleanup")

    glue = root / "gpu" / "bbnet" / "bbnet_glue.cpp"
    if not glue.is_file():
        errors.append("Missing gpu/bbnet/bbnet_glue.cpp")

    cmake = root / "gpu" / "CMakeLists.txt"
    if not cmake.is_file():
        errors.append("Missing gpu/CMakeLists.txt")
    else:
        cm_text = _read_text(cmake)
        if "bbnet/bbnet_glue.cpp" not in cm_text:
            errors.append("gpu/CMakeLists.txt missing bbnet/bbnet_glue.cpp source entry")

    return _issue_result(1000, errors, notes)


def check_issue_963(root: Path) -> dict[str, object]:
    """Audit BB_ONLINE symbol boundary and offline PSN/NetCtl/Http contracts."""
    errors: list[str] = []
    notes: list[str] = []
    services = root / "crates" / "runtime" / "src" / "services.rs"
    if not services.is_file():
        errors.append("Missing crates/runtime/src/services.rs")
    else:
        s_text = _read_text(services)
        if "pub fn online_symbol(" not in s_text:
            errors.append("crates/runtime/src/services.rs missing pub fn online_symbol(")
        if "BB_ONLINE" not in s_text:
            errors.append("crates/runtime/src/services.rs missing BB_ONLINE gate reference")
        for sym_prefix in ("sceNet", "sceHttp"):
            if sym_prefix not in s_text:
                errors.append(f"crates/runtime/src/services.rs missing offline {sym_prefix} boundary")

    cmake = root / "gpu" / "CMakeLists.txt"
    if not cmake.is_file():
        errors.append("Missing gpu/CMakeLists.txt")
    else:
        cm_text = _read_text(cmake)
        if re.search(r"add_executable\(\s*bb-probe\b", cm_text):
            notes.append("Follow-up: transitional bb-probe target remains in gpu/CMakeLists.txt until #443 retirement")
        atrac_defs = re.findall(r"add_library\(\s*LibAtrac9\b", cm_text)
        if len(atrac_defs) > 1:
            errors.append(f"gpu/CMakeLists.txt has duplicate LibAtrac9 definitions: {len(atrac_defs)}")
        if "BB_ONLINE" not in cm_text:
            notes.append("Follow-up: gpu/CMakeLists.txt does not yet gate bbnet behind option(BB_ONLINE ... OFF)")

    return _issue_result(963, errors, notes)


def check_issue_959(root: Path) -> dict[str, object]:
    """Audit crates/runtime/src/ intra-crate FFI and AppContent contracts."""
    errors: list[str] = []
    notes: list[str] = []
    rt_src = root / "crates" / "runtime" / "src"
    if not rt_src.is_dir():
        errors.append("Missing crates/runtime/src directory")
        return _issue_result(959, errors, notes)

    roundtrip_syms = (
        "runtime_savedata_pick",
        "runtime_trophy_bind",
        "uncharted_benchmark_pad",
        "playgo_chunk_count",
    )
    for rs_file in sorted(rt_src.rglob("*.rs")):
        rel = rs_file.relative_to(root).as_posix()
        text = _read_text(rs_file)
        for block in re.findall(r'extern\s+"C"\s*\{[^}]*\}', text, re.DOTALL):
            for sym in roundtrip_syms:
                if re.search(rf"\b{sym}\b", block):
                    errors.append(f"{rel} has intra-crate extern \"C\" declaration for {sym}")

    services = rt_src / "services.rs"
    if not services.is_file():
        errors.append("Missing crates/runtime/src/services.rs")
    else:
        s_text = _read_text(services)
        for sym in ("sceAppContentAddcontMount", "sceAppContentDownloadDataGetAvailableSpaceKb"):
            if sym not in s_text:
                errors.append(f"crates/runtime/src/services.rs missing AppContent symbol: {sym}")

    savedata = rt_src / "savedata.rs"
    if not savedata.is_file():
        errors.append("Missing crates/runtime/src/savedata.rs")

    file_rs = rt_src / "file.rs"
    if not file_rs.is_file():
        errors.append("Missing crates/runtime/src/file.rs")

    return _issue_result(959, errors, notes)


def check_issue_953(root: Path) -> dict[str, object]:
    """Audit split ERRNO vs NET_ERRNO TLS/atomic isolation contract."""
    errors: list[str] = []
    notes: list[str] = []
    errno_tls_files: list[str] = []
    for rel in ("crates/runtime/src/errno.rs", "crates/runtime/src/kernel.rs", "crates/runtime/src/file/guest.rs"):
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        if re.search(r"thread_local!\s*\{[^}]*\b(?:GUEST_)?ERRNO\b", text, re.DOTALL):
            errno_tls_files.append(rel)

    if len(errno_tls_files) != 1:
        errors.append(
            f"Expected exactly 1 thread_local! ERRNO slot across kernel.rs/file/guest.rs, found {len(errno_tls_files)}: {errno_tls_files}"
        )

    services = root / "crates" / "runtime" / "src" / "services.rs"
    if not services.is_file():
        errors.append("Missing crates/runtime/src/services.rs")
    else:
        s_text = _read_text(services)
        if "static NET_ERRNO:" not in s_text:
            errors.append("crates/runtime/src/services.rs missing isolated static NET_ERRNO slot")
        if "sceNetErrnoLoc" not in s_text:
            errors.append("crates/runtime/src/services.rs missing sceNetErrnoLoc handler")

    return _issue_result(953, errors, notes)


def check_issue_938(root: Path) -> dict[str, object]:
    """Audit ELF64 / PS4 SELF reader structure across core and recomp crates."""
    errors: list[str] = []
    notes: list[str] = []
    required_files = (
        ("crates/core/src/dump.rs", True, True),
        ("crates/core/src/prepare.rs", True, True),
        ("crates/recomp/src/pipeline.rs", True, True),
    )
    for rel, need_elf, need_self in required_files:
        path = root / rel
        if not path.is_file():
            errors.append(f"Missing {rel}")
            continue
        text = _read_text(path)
        if need_elf and not re.search(r"\bELF\b|ELF64|parse_elf", text, re.IGNORECASE):
            errors.append(f"{rel} missing ELF/ELF64 reader reference")
        if need_self and not re.search(r"\bSELF\b|parse_self|0x4F153D1D|0x1D3D154F", text, re.IGNORECASE):
            errors.append(f"{rel} missing PS4 SELF reader reference")

    recomp_lib = root / "crates" / "recomp" / "src" / "lib.rs"
    if not recomp_lib.is_file():
        errors.append("Missing crates/recomp/src/lib.rs")

    seen_helpers: dict[str, list[str]] = {}
    for rel in (
        "crates/core/src/prepare.rs",
        "crates/core/src/link.rs",
        "crates/core/src/patches.rs",
        "crates/core/src/dump.rs",
    ):
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        for fn_name in set(re.findall(r"\bfn\s+(parse_self|parse_elf64|eboot_segments|self_is_plain)\b", text)):
            seen_helpers.setdefault(fn_name, []).append(rel)
    for fn_name, owners in sorted(seen_helpers.items()):
        if len(owners) > 1:
            errors.append(f"Duplicated SCE ELF64/SELF helper '{fn_name}' across: {', '.join(owners)}")

    return _issue_result(938, errors, notes)


_CHECK_FUNCS = {
    "913": check_issue_913,
    "1014": check_issue_1014,
    "1000": check_issue_1000,
    "963": check_issue_963,
    "959": check_issue_959,
    "953": check_issue_953,
    "938": check_issue_938,
}


def run_all_checks(root: Path) -> dict[str, object]:
    """Run all Wave 68 Wave 3 checks and return a JSON-serializable report."""
    root = Path(root)
    issues_report: dict[str, dict[str, object]] = {}
    error_count = 0
    for key, func in _CHECK_FUNCS.items():
        res = func(root)
        issues_report[key] = res
        err_val = res.get("error_count", 0)
        if isinstance(err_val, int):
            error_count += err_val
    return {
        "wave": "68-neon-wave3",
        "status": "ok" if error_count == 0 else "failed",
        "issues": issues_report,
        "error_count": error_count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 68 Wave 3 auditor for CI gates, probe boundary, shim settings, bbnet, FFI, and errno."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    args = parser.parse_args(argv)
    report = run_all_checks(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Wave 68 Wave 3 audit: {report['status']} ({report['error_count']} errors)")
        issues = report["issues"]
        if isinstance(issues, dict):
            for key, res in issues.items():
                if isinstance(res, dict):
                    for err in res.get("errors", []):
                        print(f"  [#{key}] error: {err}")
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
