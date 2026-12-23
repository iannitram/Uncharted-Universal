# SPDX-License-Identifier: GPL-2.0-only
"""Static and synthetic-fixture auditor for Wave 67 Wave 5 (7 issues).

Covers:
  - #160: Sully VBO / buffer-cache guest copy deferral and address-range merging
  - #77:  M-U2 Uncharted 2 1.0 campaign acceptance anchors
  - #78:  M-U3 Uncharted 3 1.0 campaign acceptance anchors
  - #250: Android Stage 7.05 save-relay wiring and AndroidManifest.xml.in template
  - #851: Android docs/license/build-script truth and retired static manifest absence
  - #930: MSYS2 CLANG64 environment, workflow/README package lists, and LGPL-2.1 FFmpeg
  - #823: Code-map hub test listing, launch/cli module anchors, and retired overview removal
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent

RETIRED_ANDROID_MANIFESTS = (
    "android/apk/AndroidManifest.xml",
    "android/apk/manifests/u2/AndroidManifest.xml",
    "android/apk/manifests/u3/AndroidManifest.xml",
)


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _require_tokens(root: Path, rel_path: str, tokens: Sequence[str], label: str) -> list[str]:
    text = _read_text(root / rel_path)
    if text is None:
        return [f"[{label}] missing file: {rel_path}"]
    errors: list[str] = []
    if not text.strip():
        errors.append(f"[{label}] empty file: {rel_path}")
    for token in tokens:
        if token not in text:
            errors.append(f"[{label}] missing token {token!r} in {rel_path}")
    return errors


def _require_nonempty(root: Path, rel_path: str, label: str) -> list[str]:
    return _require_tokens(root, rel_path, (), label)


def _require_absent(root: Path, rel_path: str, label: str) -> list[str]:
    if (root / rel_path).exists():
        return [f"[{label}] retired path must remain absent: {rel_path}"]
    return []


def check_issue_160(root: Path) -> list[str]:
    """Verify #160: buffer-cache guest copy deferral and address-range helper."""
    errors = _require_tokens(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
        "#160",
    )
    errors.extend(
        _require_tokens(
            root,
            "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
            ("MergeAddressRanges", "FindAddressRangeIndex"),
            "#160",
        )
    )
    return errors


def check_issue_77(root: Path) -> list[str]:
    """Verify #77: M-U2 Uncharted 2 1.0 acceptance anchors."""
    errors: list[str] = []
    for rel_path in (
        "ROADMAP.md",
        "crates/core/src/games.rs",
        "crates/runtime/src/benchmark.rs",
    ):
        errors.extend(_require_nonempty(root, rel_path, "#77"))
    return errors


def check_issue_78(root: Path) -> list[str]:
    """Verify #78: M-U3 Uncharted 3 1.0 acceptance anchors."""
    errors: list[str] = []
    errors.extend(_require_nonempty(root, "ROADMAP.md", "#78"))
    errors.extend(_require_nonempty(root, "crates/core/src/saves.rs", "#78"))
    errors.extend(
        _require_tokens(
            root,
            "crates/core/src/run_env.rs",
            ("BB_TINY_READBACK", "BB_TOGGLE2"),
            "#78",
        )
    )
    return errors


def check_issue_250(root: Path) -> list[str]:
    """Verify #250: Android Stage 7.05 save-relay and manifest template wiring."""
    errors: list[str] = []
    for rel_path in (
        "android/apk/src/save_relay.rs",
        "android/apk/java/org/uncharted/universal/Relay.java",
        "android/components.lock.json",
    ):
        errors.extend(_require_nonempty(root, rel_path, "#250"))
    errors.extend(
        _require_tokens(
            root,
            "android/apk/AndroidManifest.xml.in",
            (
                "@PACKAGE_NAME@",
                "@APP_LABEL@",
                "@GAME_ID@",
                "uncharted-@GAME_ID@",
                "@PACKAGE_NAME@.saverelay.token",
            ),
            "#250",
        )
    )
    return errors


def check_issue_851(root: Path) -> list[str]:
    """Verify #851: Android docs/licenses/build script and retired manifest absence."""
    errors: list[str] = []
    for rel_path in (
        "android/README.md",
        "android/LICENSES.md",
        "android/apk/README.md",
        "android/scripts/build_apks.sh",
    ):
        errors.extend(_require_nonempty(root, rel_path, "#851"))
    for retired in RETIRED_ANDROID_MANIFESTS:
        errors.extend(_require_absent(root, retired, "#851"))
    return errors


def check_issue_930(root: Path) -> list[str]:
    """Verify #930: MSYS2 CLANG64 env, workflow/README package lists, and LGPL-2.1 FFmpeg."""
    errors = _require_nonempty(root, "msys2-env.sh", "#930")
    for rel_path in (
        ".github/workflows/build.yml",
        ".github/workflows/check.yml",
        "packaging/windows/README.md",
    ):
        errors.extend(_require_tokens(root, rel_path, ("mingw-w64-clang-x86_64-",), "#930"))
    errors.extend(
        _require_tokens(root, "packaging/windows/build_ffmpeg.sh", ("LGPL-2.1",), "#930")
    )
    return errors


def check_issue_823(root: Path) -> list[str]:
    """Verify #823: code-map hub tests, launch/cli anchors, and retired overview removal."""
    errors = _require_tokens(
        root,
        "docs/code-map.md",
        ("hub_bundle.rs", "hub_discover.rs", "hub_service.rs"),
        "#823",
    )
    errors.extend(_require_nonempty(root, "crates/core/src/launch.rs", "#823"))
    errors.extend(_require_nonempty(root, "crates/cli/src/main.rs", "#823"))
    errors.extend(_require_absent(root, "docs/maps/overview.md", "#823"))
    return errors


def run_all_checks(root: Path) -> dict[str, list[str]]:
    """Run all Wave 5 issue checks against `root`."""
    return {
        "#160": check_issue_160(root),
        "#77": check_issue_77(root),
        "#78": check_issue_78(root),
        "#250": check_issue_250(root),
        "#851": check_issue_851(root),
        "#930": check_issue_930(root),
        "#823": check_issue_823(root),
    }


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Wave 67 Wave 5 repository invariants (#160, #77, #78, #250, #851, #930, #823)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory to audit (defaults to live repo).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report mapping issue IDs to lists of errors.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    results = run_all_checks(args.repo_root)
    error_count = sum(len(items) for items in results.values())
    if args.json:
        print(json.dumps({"ok": error_count == 0, "issues": results}, indent=2, sort_keys=True))
    else:
        for issue_id, items in results.items():
            status = "PASS" if not items else f"FAIL ({len(items)})"
            print(f"{issue_id}: {status}")
            for item in items:
                print(f"  - {item}")
    return 0 if error_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
