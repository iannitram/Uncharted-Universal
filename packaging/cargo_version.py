#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Resolve the Cargo workspace (or package) version from Cargo.toml for packaging and mobile build scripts.
# How it fits: Called by apple/build_ios.sh and packaging/macos/bundle.sh; replaces duplicated sed version parsing.
# What to read next: Cargo.toml, apple/build_ios.sh, and packaging/macos/bundle.sh.
"""Resolve the Cargo workspace (or package) version from Cargo.toml."""
import argparse
from pathlib import Path
import re
import sys

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    tomllib = None

ROOT = Path(__file__).resolve().parent.parent
_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
_VERSION_RE = re.compile(r"""^\s*version\s*=\s*(?:"([^"]+)"|'([^']+)')\s*(?:#.*)?$""")


def _parse_version_fallback(text):
    """Section-aware fallback parser for [workspace.package] or [package] version."""
    section = None
    package_version = None
    for line in text.lstrip("\ufeff").splitlines():
        section_match = _SECTION_RE.match(line)
        if section_match:
            section = ".".join(part.strip() for part in section_match.group(1).split("."))
            continue
        if section in ("workspace.package", "package"):
            version_match = _VERSION_RE.match(line)
            if version_match:
                value = (version_match.group(1) or version_match.group(2) or "").strip()
                if not value:
                    continue
                if section == "workspace.package":
                    return value
                if package_version is None:
                    package_version = value
    return package_version


def resolve_workspace_version(manifest_path=None):
    """Return the workspace (or package) version string from Cargo.toml."""
    path = ROOT / "Cargo.toml" if manifest_path is None else Path(manifest_path)
    text = path.read_text(encoding="utf-8-sig")
    version = None
    if tomllib is not None:
        data = tomllib.loads(text)
        workspace = data.get("workspace")
        workspace_pkg = workspace.get("package") if isinstance(workspace, dict) else None
        if isinstance(workspace_pkg, dict) and isinstance(workspace_pkg.get("version"), str):
            version = workspace_pkg["version"].strip()
        if not version and isinstance(data.get("package"), dict) and isinstance(data["package"].get("version"), str):
            version = data["package"]["version"].strip()
    else:
        version = _parse_version_fallback(text)

    if not version:
        raise ValueError(f"No [workspace.package] or [package] version found in {path}")
    return version


def main(argv=None):
    parser = argparse.ArgumentParser(description="Print the Cargo workspace version from Cargo.toml.")
    parser.add_argument(
        "manifest",
        nargs="?",
        type=Path,
        default=ROOT / "Cargo.toml",
        help="Path to Cargo.toml (default: repository root Cargo.toml).",
    )
    args = parser.parse_args(argv)
    try:
        print(resolve_workspace_version(args.manifest))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
