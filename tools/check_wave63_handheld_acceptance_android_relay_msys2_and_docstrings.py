# Teaching guide — What it does: Read-only auditor for Wave 63 Wave 4 issues (#77, #78, #250, #851, #930, #823, #828).
# How it fits: Verifies handheld U2/U3 acceptance schemas, Android save-relay packaging, orphaned manifest removal, MSYS2 dep dedup, and stale docstrings.
# What to read next: tests/test_wave63_handheld_acceptance_android_relay_msys2_and_docstrings.py and docs/wave63-handheld-acceptance-android-msys2-and-core-cli-dedup-plan.md.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Callable, Iterable, Sequence

ISSUES: tuple[int, ...] = (77, 78, 250, 851, 930, 823, 828)

TITLE_ID_RE = re.compile("CU" + "SA" + r"\d{5}")
LEGACY_DUMP_ROOT_RE = re.compile("dvdroot_" + "ps4", re.IGNORECASE)
FORBIDDEN_LICENSE_RE = re.compile(
    r"(?:" + "GPL-" + "3.0" + "|" + "GPL" + "v3" + "|" + "AG" + "PL" + r")",
    re.IGNORECASE,
)

SAVE_RELAY_TAG = "v1.0.0-rc.3"
SAVE_RELAY_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    code: str
    path: str
    message: str


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _strip_rust_or_cpp_comments_and_strings(text: str) -> str:
    """Return text with comments and string/char literals blanked, keeping Rust lifetimes intact."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                out.append("\n" if text[i] == "\n" else " ")
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            # Rust lifetime guard: 'a, 'static, &'a mut T have no closing quote after 1 char or escape.
            if i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    out.append(" " * (j - i + 1))
                    i = j + 1
                    continue
            elif i + 2 < n and text[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            out.append("'")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_brace_body(text: str, start_brace_idx: int) -> str | None:
    """Extract content inside balanced { ... } using a Rust-lifetime-safe scanner."""
    cleaned = _strip_rust_or_cpp_comments_and_strings(text)
    if start_brace_idx < 0 or start_brace_idx >= len(cleaned) or cleaned[start_brace_idx] != "{":
        return None
    depth = 0
    for idx in range(start_brace_idx, len(cleaned)):
        if cleaned[idx] == "{":
            depth += 1
        elif cleaned[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace_idx : idx + 1]
    return None


def _first_existing(repo_root: Path, rel_paths: Sequence[str]) -> Path | None:
    for rel in rel_paths:
        candidate = repo_root / rel
        if candidate.is_file():
            return candidate
    return None


def _check_hygiene(issue: int, path: Path, repo_root: Path, findings: list[Finding]) -> None:
    text = _read_text(path)
    rel = path.relative_to(repo_root).as_posix()
    if TITLE_ID_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_TITLE_ID", rel, "Contains raw retail PS4 title ID."))
    if LEGACY_DUMP_ROOT_RE.search(text):
        findings.append(
            Finding(issue, "error", "HYGIENE_LEGACY_DUMP_ROOT", rel, "Contains legacy dump root directory name.")
        )
    if FORBIDDEN_LICENSE_RE.search(text):
        findings.append(
            Finding(issue, "error", "HYGIENE_FORBIDDEN_LICENSE", rel, "Contains forbidden copyleft v3 reference.")
        )


def _audit_handheld_game(
    repo_root: Path,
    *,
    issue: int,
    prefix: str,
    doc_candidates: Sequence[str],
    blocker_ids: Sequence[str],
) -> list[Finding]:
    findings: list[Finding] = []
    logs = repo_root / "crates/core/src/logs.rs"
    spec = repo_root / "SPEC.md"
    acc_doc = _first_existing(repo_root, doc_candidates)

    if not logs.is_file():
        findings.append(
            Finding(issue, "error", f"{prefix}_LOGS_FILE_MISSING", "crates/core/src/logs.rs", "Missing logs module.")
        )
    else:
        _check_hygiene(issue, logs, repo_root, findings)
        ltext = _read_text(logs)
        if "playthrough.jsonl" not in ltext:
            findings.append(
                Finding(
                    issue,
                    "error",
                    f"{prefix}_PLAYTHROUGH_WRITER_MISSING",
                    "crates/core/src/logs.rs",
                    "logs.rs does not define playthrough.jsonl writer (#170).",
                )
            )

    if not spec.is_file():
        findings.append(Finding(issue, "error", f"{prefix}_SPEC_MISSING", "SPEC.md", "Missing SPEC.md."))
    else:
        _check_hygiene(issue, spec, repo_root, findings)
        stext = _read_text(spec)
        if not re.search(r"\b20\s*W\b", stext):
            findings.append(
                Finding(
                    issue,
                    "error",
                    f"{prefix}_POWER_CEILING_MISSING",
                    "SPEC.md",
                    "SPEC.md missing 20 W handheld power ceiling.",
                )
            )
        if not (re.search(r"\b30\s*Hz\b", stext, re.IGNORECASE) or re.search(r"\b60\s*Hz\b", stext, re.IGNORECASE)):
            findings.append(
                Finding(
                    issue,
                    "warning",
                    f"{prefix}_HZ_PRESET_MISSING",
                    "SPEC.md",
                    "SPEC.md should specify 30 Hz or 60 Hz handheld preset target.",
                )
            )

    if acc_doc is None:
        findings.append(
            Finding(
                issue,
                "warning",
                f"{prefix}_ACCEPTANCE_DOC_MISSING",
                doc_candidates[0],
                f"Missing {prefix} handheld acceptance record document.",
            )
        )
    else:
        _check_hygiene(issue, acc_doc, repo_root, findings)
        drel = acc_doc.relative_to(repo_root).as_posix()
        dtext = _read_text(acc_doc)
        required_tokens = ("commit", "preset", "avg_fps", "BB_FRAME_STATS=1", "reload", "credits")
        missing = [tok for tok in required_tokens if tok.lower() not in dtext.lower()]
        if missing:
            findings.append(
                Finding(
                    issue,
                    "error",
                    f"{prefix}_SCHEMA_FIELDS_MISSING",
                    drel,
                    f"Missing acceptance schema tokens: {', '.join(missing)}.",
                )
            )
        missing_blockers = [bid for bid in blocker_ids if bid not in dtext]
        if missing_blockers:
            findings.append(
                Finding(
                    issue,
                    "warning",
                    f"{prefix}_BLOCKERS_UNTRACKED",
                    drel,
                    f"Missing explicit blocker tracking for: {', '.join(missing_blockers)}.",
                )
            )

    return findings


def audit_77_u2_handheld_acceptance(repo_root: Path) -> list[Finding]:
    return _audit_handheld_game(
        repo_root,
        issue=77,
        prefix="U2",
        doc_candidates=(
            "docs/acceptance/u2-handheld.md",
            "docs/u2-handheld-acceptance.md",
            "docs/handheld-acceptance.md",
        ),
        blocker_ids=("#109", "#62"),
    )


def audit_78_u3_handheld_acceptance(repo_root: Path) -> list[Finding]:
    return _audit_handheld_game(
        repo_root,
        issue=78,
        prefix="U3",
        doc_candidates=(
            "docs/acceptance/u3-handheld.md",
            "docs/u3-handheld-acceptance.md",
            "docs/handheld-acceptance.md",
        ),
        blocker_ids=("#63", "#64"),
    )


def audit_250_android_save_relay(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    lock_path = repo_root / "android/components.lock.json"
    licenses_path = repo_root / "android/LICENSES.md"
    manifest_in = repo_root / "android/apk/AndroidManifest.xml.in"
    jni_c = repo_root / "android/apk/native/save_relay_jni.c"

    if not lock_path.is_file():
        findings.append(
            Finding(250, "error", "ANDROID_LOCK_MISSING", "android/components.lock.json", "Missing components lockfile.")
        )
    else:
        _check_hygiene(250, lock_path, repo_root, findings)
        raw = _read_text(lock_path)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            findings.append(
                Finding(250, "error", "ANDROID_LOCK_INVALID_JSON", "android/components.lock.json", f"Invalid JSON: {exc}.")
            )
            data = None
        if data is not None:
            blob = json.dumps(data)
            checks = (
                "save-relay" in blob,
                SAVE_RELAY_TAG in blob,
                SAVE_RELAY_COMMIT in blob,
                '"build_from_source": true' in blob,
                "aarch64-linux-android" in blob,
                "ffi" in blob,
            )
            if not all(checks):
                findings.append(
                    Finding(
                        250,
                        "error",
                        "ANDROID_LOCK_PIN_MISMATCH",
                        "android/components.lock.json",
                        f"save-relay lock must pin {SAVE_RELAY_TAG} ({SAVE_RELAY_COMMIT[:12]}), "
                        "build_from_source=true, aarch64-linux-android, and --features ffi.",
                    )
                )

    if not licenses_path.is_file():
        findings.append(
            Finding(250, "error", "ANDROID_LICENSES_MISSING", "android/LICENSES.md", "Missing android/LICENSES.md.")
        )
    else:
        _check_hygiene(250, licenses_path, repo_root, findings)
        if "save-relay" not in _read_text(licenses_path).lower():
            findings.append(
                Finding(
                    250,
                    "error",
                    "ANDROID_LICENSES_NOTICE_MISSING",
                    "android/LICENSES.md",
                    "android/LICENSES.md missing save-relay license notice.",
                )
            )

    for idx in (1, 2, 3):
        rel = f"packaging/save-relay/uncharted-{idx}.json"
        cfg = repo_root / rel
        if not cfg.is_file():
            findings.append(
                Finding(250, "error", "ANDROID_GAME_CONFIG_MISSING", rel, f"Missing per-game save-relay config {rel}.")
            )
        else:
            _check_hygiene(250, cfg, repo_root, findings)

    if not manifest_in.is_file():
        findings.append(
            Finding(
                250,
                "error",
                "ANDROID_MANIFEST_TEMPLATE_MISSING",
                "android/apk/AndroidManifest.xml.in",
                "Missing thin per-game APK manifest template.",
            )
        )
    else:
        _check_hygiene(250, manifest_in, repo_root, findings)

    if not jni_c.is_file():
        findings.append(
            Finding(
                250,
                "error",
                "ANDROID_RELAY_JNI_MISSING",
                "android/apk/native/save_relay_jni.c",
                "Missing active save_relay_jni.c JNI bridge.",
            )
        )
    else:
        _check_hygiene(250, jni_c, repo_root, findings)
        jtext = _read_text(jni_c).lower()
        missing_flow = [tok for tok in ("pull", "push", "conflict", "offline") if tok not in jtext]
        if missing_flow:
            findings.append(
                Finding(
                    250,
                    "error",
                    "ANDROID_RELAY_FLOW_INCOMPLETE",
                    "android/apk/native/save_relay_jni.c",
                    f"Missing save-relay lifecycle markers: {', '.join(missing_flow)}.",
                )
            )

    for build_rel in ("android/CMakeLists.txt", "android/apk/CMakeLists.txt", "android/build_apks.sh", "android/apk/build_apks.sh"):
        bpath = repo_root / build_rel
        if bpath.is_file():
            _check_hygiene(250, bpath, repo_root, findings)
            if "save_relay_bridge.cpp" in _read_text(bpath):
                findings.append(
                    Finding(
                        250,
                        "error",
                        "ANDROID_RETIRED_BRIDGE_COMPILED",
                        build_rel,
                        "Retired android/save_relay_bridge.cpp is still referenced in build configuration.",
                    )
                )

    shared_token_found = False
    for candidate in (
        repo_root / "android/apk/AndroidManifest.xml.in",
        repo_root / "android/apk/native/save_relay_jni.c",
        repo_root / "android/README.md",
    ):
        if candidate.is_file() and "SharedTokenProvider" in _read_text(candidate):
            shared_token_found = True
            break
    if not shared_token_found:
        findings.append(
            Finding(
                250,
                "warning",
                "ANDROID_SHARED_TOKEN_MISSING",
                "android/apk/AndroidManifest.xml.in",
                "Missing SharedTokenProvider co-install marker across Android manifest/JNI/README.",
            )
        )

    return findings


def audit_851_android_orphaned_manifest(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    orphan = repo_root / "android/apk/AndroidManifest.xml"
    manifest_in = repo_root / "android/apk/AndroidManifest.xml.in"
    driver = repo_root / "android/apk/src/driver.rs"
    apk_readme = repo_root / "android/apk/README.md"
    android_readme = repo_root / "android/README.md"

    has_per_game = manifest_in.is_file() or any(
        (repo_root / f"android/apk/manifests/{g}/AndroidManifest.xml").is_file() for g in ("u1", "u2", "u3")
    )
    if orphan.is_file() and has_per_game:
        findings.append(
            Finding(
                851,
                "error",
                "ANDROID_ORPHANED_SINGLE_MANIFEST",
                "android/apk/AndroidManifest.xml",
                "Orphaned single-APK AndroidManifest.xml coexists with per-game manifest template.",
            )
        )

    if driver.is_file():
        _check_hygiene(851, driver, repo_root, findings)
        if "org.uncharted.universal" in _read_text(driver):
            findings.append(
                Finding(
                    851,
                    "error",
                    "ANDROID_SINGLE_APK_TEST_PATH",
                    "android/apk/src/driver.rs",
                    "Contains leftover single-APK org.uncharted.universal test path.",
                )
            )

    if apk_readme.is_file():
        _check_hygiene(851, apk_readme, repo_root, findings)
        rtext = _read_text(apk_readme)
        if re.search(r"Full NDK/SDK APK packaging.*arrives in Stages 7\.04[-–]7\.06", rtext, re.IGNORECASE):
            findings.append(
                Finding(
                    851,
                    "warning",
                    "ANDROID_STALE_PACKAGING_DOC",
                    "android/apk/README.md",
                    "Contains stale pre-split packaging notice referencing Stages 7.04-7.06.",
                )
            )

    if android_readme.is_file():
        _check_hygiene(851, android_readme, repo_root, findings)
        atext = _read_text(android_readme)
        if "save-relay" not in atext or "build_apks.sh" not in atext:
            findings.append(
                Finding(
                    851,
                    "warning",
                    "ANDROID_README_MISSING_RELAY_DOCS",
                    "android/README.md",
                    "android/README.md should document save-relay and build_apks.sh.",
                )
            )

    return findings


def audit_930_msys2_deps_dedup(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    deps_file = repo_root / "packaging/windows/msys2-deps.txt"
    install_sh = repo_root / "packaging/windows/install_msys2_deps.sh"

    if not deps_file.is_file():
        findings.append(
            Finding(
                930,
                "error",
                "MSYS2_DEPS_FILE_MISSING",
                "packaging/windows/msys2-deps.txt",
                "Missing canonical MSYS2 CLANG64 dependency list.",
            )
        )
    else:
        _check_hygiene(930, deps_file, repo_root, findings)
        dtext = _read_text(deps_file)
        tokens = {line.strip() for line in dtext.splitlines() if line.strip() and not line.strip().startswith("#")}
        missing_tools = [t for t in ("make", "nasm") if t not in tokens]
        has_clang_pkg = any(t.startswith("mingw-w64-clang-x86_64-") for t in tokens)
        if missing_tools or not has_clang_pkg:
            detail = []
            if missing_tools:
                detail.append(f"missing {', '.join(missing_tools)}")
            if not has_clang_pkg:
                detail.append("no mingw-w64-clang-x86_64-* packages")
            findings.append(
                Finding(
                    930,
                    "error",
                    "MSYS2_CORE_TOOL_MISSING",
                    "packaging/windows/msys2-deps.txt",
                    f"Incomplete MSYS2 dependency list: {'; '.join(detail)}.",
                )
            )

    if not install_sh.is_file():
        findings.append(
            Finding(
                930,
                "error",
                "MSYS2_INSTALL_SCRIPT_MISSING",
                "packaging/windows/install_msys2_deps.sh",
                "Missing shared MSYS2 dependency installer script.",
            )
        )
    else:
        _check_hygiene(930, install_sh, repo_root, findings)

    for rel in (".github/workflows/build.yml", ".github/workflows/check.yml", "packaging/windows/README.md"):
        path = repo_root / rel
        if not path.is_file():
            continue
        _check_hygiene(930, path, repo_root, findings)
        text = _read_text(path)
        uses_shared = ("install_msys2_deps.sh" in text) or ("msys2-deps.txt" in text)
        inline_pkgs = re.findall(r"mingw-w64-clang-x86_64-[A-Za-z0-9_+-]+", text)
        if "pacman -S" in text and len(inline_pkgs) >= 5 and not uses_shared:
            findings.append(
                Finding(
                    930,
                    "error",
                    "MSYS2_INLINE_DUPLICATE_PACMAN",
                    rel,
                    f"Inline duplicated pacman -S list ({len(inline_pkgs)} clang packages) without shared script/file.",
                )
            )
        elif rel.endswith(".yml") and not uses_shared and "msys2" in text.lower():
            findings.append(
                Finding(
                    930,
                    "warning",
                    "MSYS2_WORKFLOW_BYPASSES_SCRIPT",
                    rel,
                    "MSYS2 workflow does not reference install_msys2_deps.sh or msys2-deps.txt.",
                )
            )

    return findings


def audit_823_launch_cli_codemap_docstrings(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    launch = repo_root / "crates/core/src/launch.rs"
    cli_main = repo_root / "crates/cli/src/main.rs"
    codemap = repo_root / "docs/code-map.md"

    if not launch.is_file():
        findings.append(
            Finding(823, "error", "LAUNCH_DOCSTRING_MISSING", "crates/core/src/launch.rs", "Missing launch.rs.")
        )
    else:
        _check_hygiene(823, launch, repo_root, findings)
        ltext = _read_text(launch)
        header = "\n".join(ltext.splitlines()[:40])
        if "Relay and Runner traits" not in header:
            findings.append(
                Finding(
                    823,
                    "warning",
                    "LAUNCH_TRAIT_NOTE_MISSING",
                    "crates/core/src/launch.rs",
                    "Header docstring should name 'Relay and Runner traits'.",
                )
            )
        stale_hits = []
        if "run.py" in header:
            stale_hits.append("run.py")
        if "runtime_services.c" in header:
            stale_hits.append("runtime_services.c")
        if "BB_RESTART_COMMAND" in header and re.search(r"unbuilt|not yet built|planned", header, re.IGNORECASE):
            stale_hits.append("BB_RESTART_COMMAND marked unbuilt")
        if stale_hits:
            findings.append(
                Finding(
                    823,
                    "error",
                    "LAUNCH_DOCSTRING_STALE",
                    "crates/core/src/launch.rs",
                    f"Stale launch.rs header references: {', '.join(stale_hits)}.",
                )
            )

    if not cli_main.is_file():
        findings.append(Finding(823, "error", "CLI_MAIN_MISSING", "crates/cli/src/main.rs", "Missing cli main.rs."))
    else:
        _check_hygiene(823, cli_main, repo_root, findings)
        ctext = _read_text(cli_main)
        if "playtest" not in ctext:
            findings.append(
                Finding(
                    823,
                    "warning",
                    "CLI_USAGE_MISSING_PLAYTEST",
                    "crates/cli/src/main.rs",
                    "CLI usage docstring does not list the playtest subcommand.",
                )
            )

    if not codemap.is_file():
        findings.append(Finding(823, "error", "CODEMAP_MISSING", "docs/code-map.md", "Missing docs/code-map.md."))
    else:
        _check_hygiene(823, codemap, repo_root, findings)
        mtext = _read_text(codemap)
        if "hub_discover.rs" not in mtext:
            findings.append(
                Finding(
                    823,
                    "error",
                    "CODEMAP_MISSING_HUB_DISCOVER",
                    "docs/code-map.md",
                    "docs/code-map.md omits hub_discover.rs alongside hub_bundle.rs and hub_service.rs.",
                )
            )

    return findings


def audit_828_crate_root_docstrings(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    core_lib = repo_root / "crates/core/src/lib.rs"
    rt_lib = repo_root / "crates/runtime/src/lib.rs"
    rt_cargo = repo_root / "crates/runtime/Cargo.toml"
    mem_rs = repo_root / "crates/runtime/src/memory.rs"
    mem_linux = repo_root / "crates/runtime/src/memory/linux.rs"
    codemap = repo_root / "docs/code-map.md"

    if not core_lib.is_file():
        findings.append(Finding(828, "error", "CORE_LIB_MISSING", "crates/core/src/lib.rs", "Missing core lib.rs."))
    else:
        _check_hygiene(828, core_lib, repo_root, findings)
        text = _read_text(core_lib)
        stale = [tok for tok in ("Skeleton (2026-11-01)", "no dependencies") if tok in text]
        if re.search(r"//![^\n]*\bplanned\b", text, re.IGNORECASE):
            stale.append("planned")
        if stale:
            findings.append(
                Finding(
                    828,
                    "error",
                    "CORE_LIB_DOCSTRING_STALE",
                    "crates/core/src/lib.rs",
                    f"Stale core lib.rs docstring markers: {', '.join(stale)}.",
                )
            )

    if not rt_lib.is_file():
        findings.append(
            Finding(828, "error", "RUNTIME_LIB_MISSING", "crates/runtime/src/lib.rs", "Missing runtime lib.rs.")
        )
    else:
        _check_hygiene(828, rt_lib, repo_root, findings)
        text = _read_text(rt_lib)
        stale_rt = [
            tok
            for tok in (
                "guest savedata ABI and loader are still pending",
                "no game loader yet",
                "Remaining planned modules",
                "Only --probe is built",
            )
            if tok.lower() in text.lower()
        ]
        if stale_rt:
            findings.append(
                Finding(
                    828,
                    "error",
                    "RUNTIME_LIB_DOCSTRING_STALE",
                    "crates/runtime/src/lib.rs",
                    f"Stale runtime lib.rs docstring markers: {', '.join(stale_rt)}.",
                )
            )

    if rt_cargo.is_file():
        _check_hygiene(828, rt_cargo, repo_root, findings)
        text = _read_text(rt_cargo)
        if any(
            tok.lower() in text.lower()
            for tok in ("no game loader yet", "only --probe is built", "remaining planned modules")
        ):
            findings.append(
                Finding(
                    828,
                    "error",
                    "RUNTIME_CARGO_STALE",
                    "crates/runtime/Cargo.toml",
                    "crates/runtime/Cargo.toml contains stale pre-loader description.",
                )
            )

    if mem_rs.is_file():
        _check_hygiene(828, mem_rs, repo_root, findings)
        if "build the table only" in _read_text(mem_rs).lower():
            findings.append(
                Finding(
                    828,
                    "error",
                    "MEMORY_DOCSTRING_STALE",
                    "crates/runtime/src/memory.rs",
                    "memory.rs still claims 'build the table only' after AppleHost implementation.",
                )
            )

    if mem_linux.is_file():
        _check_hygiene(828, mem_linux, repo_root, findings)
        if "src/runtime_fault.c" in _read_text(mem_linux):
            findings.append(
                Finding(
                    828,
                    "error",
                    "MEMORY_LINUX_STALE",
                    "crates/runtime/src/memory/linux.rs",
                    "memory/linux.rs cites removed src/runtime_fault.c.",
                )
            )

    if codemap.is_file():
        _check_hygiene(828, codemap, repo_root, findings)
        mtext = _read_text(codemap)
        missing_vm = [mod for mod in ("vm/about.rs", "vm/fleet.rs", "vm/mod.rs") if mod not in mtext]
        if missing_vm:
            findings.append(
                Finding(
                    828,
                    "error",
                    "CODEMAP_MISSING_VM_MODULES",
                    "docs/code-map.md",
                    f"docs/code-map.md omits app VM modules: {', '.join(missing_vm)}.",
                )
            )

    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    77: audit_77_u2_handheld_acceptance,
    78: audit_78_u3_handheld_acceptance,
    250: audit_250_android_save_relay,
    851: audit_851_android_orphaned_manifest,
    930: audit_930_msys2_deps_dedup,
    823: audit_823_launch_cli_codemap_docstrings,
    828: audit_828_crate_root_docstrings,
}


def run_audit(repo_root: Path, issue_filter: set[int] | None = None) -> list[Finding]:
    selected: Iterable[int] = [i for i in ISSUES if issue_filter is None or i in issue_filter]
    findings: list[Finding] = []
    for issue in selected:
        findings.extend(AUDITORS[issue](repo_root))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 63 Wave 4 read-only auditor.")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--issue", type=int, action="append", dest="issues")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict-warnings", action="store_true")
    args = parser.parse_args(argv)

    issue_filter: set[int] | None = None
    if args.issues:
        unknown = [i for i in args.issues if i not in ISSUES]
        if unknown:
            print(f"Unknown issue ID(s): {unknown}. Valid issues: {list(ISSUES)}")
            return 2
        issue_filter = set(args.issues)

    findings = run_audit(args.repo_root, issue_filter=issue_filter)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    ok = error_count == 0 and not (args.strict_warnings and warning_count > 0)

    if args.json:
        payload = {
            "issues": sorted(issue_filter) if issue_filter is not None else list(ISSUES),
            "ok": ok,
            "finding_count": len(findings),
            "error_count": error_count,
            "warning_count": warning_count,
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity.upper()}] #{f.issue} {f.code} ({f.path}): {f.message}")
        print(f"Summary: {len(findings)} findings ({error_count} errors, {warning_count} warnings)")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
