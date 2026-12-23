# Teaching guide — What it does: Pin and sync upstream iannitram/save-relay boundary artifacts (LICENSE, save_relay.h) and lock files.
# How it fits: Called by maintainers and tests/test_save_relay_bundle.py; coordinates with packaging/save-relay/upstream.json and all 4 components.lock.json files.
# What to read next: docs/code-map.md (Save Relay Integration & Upstream Update Workflow) and packaging/linux/bundle_relay.py.
"""Upstream-trackable sync and consistency checker for iannitram/save-relay.

Never rewrites save-relay logic inside Uncharted-Universal: this tool strictly
verifies and updates boundary pins (upstream.json, the 4 platform
components.lock.json files) and upstream boundary files (LICENSE and
android/apk/native/save_relay.h).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import URLError
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

LOCK_RELPATHS = (
    "packaging/linux/components.lock.json",
    "packaging/macos/components.lock.json",
    "packaging/windows/components.lock.json",
    "android/components.lock.json",
)

DESKTOP_ASSET_PATTERNS = {
    "packaging/linux/components.lock.json": "x86_64-unknown-linux-musl",
    "packaging/macos/components.lock.json": "aarch64-apple-darwin",
    "packaging/windows/components.lock.json": "x86_64-pc-windows-msvc.exe",
}

MANIFEST_GAMES = (
    (1, "Uncharted: Drake's Fortune"),
    (2, "Uncharted 2: Among Thieves"),
    (3, "Uncharted 3: Drake's Deception"),
)

STALE_ANDROID_LICENSE_REFS = ("v1.0.0-rc.2", "961513cb")

DEFAULT_HEADER_GUIDE = (
    "// Teaching guide — What it does: save-relay C interface for Android and iOS apps (cargo feature `ffi`, src/ffi.rs).",
    "// How it fits: Called by android/apk/native/save_relay_jni.c, android/test_save_relay_real.cpp; coordinates with stddef.h, stdint.h.",
    "// What to read next: android/scripts/build_apks.sh and android/driver_loader.h.",
)

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_text(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _write_json(path: Path, data: dict) -> None:
    _atomic_write_text(path, json.dumps(data, indent=2) + "\n")


def _extract_teaching_guide(header_path: Path) -> list[str]:
    if not header_path.is_file():
        return list(DEFAULT_HEADER_GUIDE)
    lines = header_path.read_text(encoding="utf-8").splitlines()
    guide: list[str] = []
    for line in lines:
        if line.startswith("// Teaching guide") or line.startswith("// How it fits:") or line.startswith("// What to read next:"):
            guide.append(line)
        else:
            break
    return guide if len(guide) == 3 else list(DEFAULT_HEADER_GUIDE)


def _sync_header_bytes(upstream_bytes: bytes, dest_header: Path) -> None:
    guide = _extract_teaching_guide(dest_header)
    upstream_text = upstream_bytes.decode("utf-8")
    # Strip any duplicate teaching guide lines if upstream ever included them.
    body_lines = upstream_text.splitlines()
    while body_lines and (
        body_lines[0].startswith("// Teaching guide")
        or body_lines[0].startswith("// How it fits:")
        or body_lines[0].startswith("// What to read next:")
    ):
        body_lines.pop(0)
    merged = "\n".join(guide) + "\n" + "\n".join(body_lines)
    if upstream_text.endswith("\n"):
        merged += "\n"
    _atomic_write_text(dest_header, merged)


def check_consistency(root: Path = ROOT) -> list[str]:
    """Run an offline consistency check across upstream.json, locks, LICENSE, header, and manifests."""
    errors: list[str] = []
    upstream_path = root / "packaging/save-relay/upstream.json"
    if not upstream_path.is_file():
        return [f"missing {upstream_path}"]

    try:
        upstream = json.loads(upstream_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"invalid JSON in {upstream_path}: {exc}"]

    required_upstream = (
        "repo",
        "upstream_commit",
        "upstream_date",
        "release_tag",
        "release_commit",
        "license",
        "synced_files",
    )
    for key in required_upstream:
        if key not in upstream:
            errors.append(f"upstream.json missing required key: {key}")
    if errors:
        return errors

    if not isinstance(upstream["repo"], str) or not upstream["repo"].startswith("https://"):
        errors.append("upstream.json 'repo' must be an https:// URL")
    if not isinstance(upstream["upstream_commit"], str) or not HEX40_RE.match(upstream["upstream_commit"]):
        errors.append("upstream.json 'upstream_commit' must be a 40-char lowercase hex SHA")
    if not isinstance(upstream["release_commit"], str) or not HEX40_RE.match(upstream["release_commit"]):
        errors.append("upstream.json 'release_commit' must be a 40-char lowercase hex SHA")
    if not isinstance(upstream["upstream_date"], str) or not DATE_RE.match(upstream["upstream_date"]):
        errors.append("upstream.json 'upstream_date' must be YYYY-MM-DD")
    if not isinstance(upstream["release_tag"], str) or not upstream["release_tag"].startswith("v"):
        errors.append("upstream.json 'release_tag' must start with 'v'")
    if not isinstance(upstream["synced_files"], list) or not upstream["synced_files"]:
        errors.append("upstream.json 'synced_files' must be a non-empty list")

    for rel in upstream.get("synced_files", []):
        path = root / rel
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"synced file missing or empty: {rel}")

    license_path = root / "packaging/save-relay/LICENSE"
    if license_path.is_file():
        lic_text = license_path.read_text(encoding="utf-8")
        if "MIT License" not in lic_text:
            errors.append("packaging/save-relay/LICENSE does not contain expected MIT License text")
    else:
        errors.append("missing packaging/save-relay/LICENSE")

    header_path = root / "android/apk/native/save_relay.h"
    if header_path.is_file():
        hdr_text = header_path.read_text(encoding="utf-8")
        if not hdr_text.startswith("// Teaching guide —"):
            errors.append("android/apk/native/save_relay.h missing Teaching guide header")
        if "save_relay_interface_version" not in hdr_text:
            errors.append("android/apk/native/save_relay.h is out of sync (missing save_relay_interface_version)")
    else:
        errors.append("missing android/apk/native/save_relay.h")

    seen_ids: set[str] = set()
    seen_includes: set[str] = set()
    for number, title in MANIFEST_GAMES:
        mpath = root / "packaging/save-relay" / f"uncharted-{number}.json"
        if not mpath.is_file():
            errors.append(f"missing manifest {mpath.relative_to(root)}")
            continue
        raw = mpath.read_text(encoding="utf-8").rstrip("\n")
        if "\n" in raw:
            errors.append(f"{mpath.relative_to(root)} must be single-line JSON")
            continue
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"invalid JSON in {mpath.relative_to(root)}: {exc}")
            continue
        expected_id = f"uncharted-{number}"
        if doc.get("format") != 1 or doc.get("id") != expected_id or doc.get("name") != title:
            errors.append(f"{mpath.relative_to(root)} failed identity contract")
        if doc.get("saves") != {} or doc.get("saves_from") != "launcher":
            errors.append(f"{mpath.relative_to(root)} failed launcher saves_from contract")
        manifest_id = doc.get("id")
        if isinstance(manifest_id, str):
            if manifest_id in seen_ids:
                errors.append(f"duplicate manifest id {manifest_id!r} in {mpath.relative_to(root)}")
            seen_ids.add(manifest_id)
        expected_include = [f"SAVEDATA0{number}*/**"]
        include_patterns = doc.get("include")
        if include_patterns != expected_include:
            errors.append(
                f"{mpath.relative_to(root)} include ({include_patterns!r}) != expected {expected_include!r}"
            )
        if isinstance(include_patterns, list):
            for pattern in include_patterns:
                if not isinstance(pattern, str) or not pattern:
                    errors.append(f"{mpath.relative_to(root)} has invalid include pattern: {pattern!r}")
                elif pattern in seen_includes:
                    errors.append(
                        f"overlapping include pattern {pattern!r} in {mpath.relative_to(root)}"
                    )
                else:
                    seen_includes.add(pattern)

    for rel in LOCK_RELPATHS:
        lock_path = root / rel
        if not lock_path.is_file():
            errors.append(f"missing lock file {rel}")
            continue
        try:
            lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"invalid JSON in {rel}: {exc}")
            continue
        entry = lock_data.get("save-relay")
        if not isinstance(entry, dict):
            errors.append(f"{rel} missing 'save-relay' object")
            continue
        if entry.get("source") != upstream["repo"]:
            errors.append(f"{rel} source ({entry.get('source')}) != upstream.json repo ({upstream['repo']})")
        if entry.get("version") != upstream["release_tag"]:
            errors.append(f"{rel} version ({entry.get('version')}) != upstream.json release_tag ({upstream['release_tag']})")
        if entry.get("upstream_commit") != upstream["upstream_commit"]:
            errors.append(
                f"{rel} upstream_commit ({entry.get('upstream_commit')}) != upstream.json upstream_commit ({upstream['upstream_commit']})"
            )
        if entry.get("license") != upstream["license"]:
            errors.append(f"{rel} license ({entry.get('license')}) != upstream.json license ({upstream['license']})")

        if rel == "android/components.lock.json":
            if entry.get("version") == "v1.0.0-rc.2":
                errors.append("android/components.lock.json still pins stale v1.0.0-rc.2 (#682)")
            has_prebuilt = isinstance(entry.get("asset"), str) and isinstance(entry.get("sha256"), str) and bool(HEX64_RE.match(entry["sha256"]))
            has_source_build = entry.get("build_from_source") is True and isinstance(entry.get("build_command"), str) and "cargo build" in entry["build_command"]
            if not (has_prebuilt or has_source_build):
                errors.append("android/components.lock.json save-relay entry must have either a valid prebuilt asset+sha256 or build_from_source+build_command")
        else:
            if entry.get("source_commit") != upstream["release_commit"]:
                errors.append(
                    f"{rel} source_commit ({entry.get('source_commit')}) != upstream.json release_commit ({upstream['release_commit']})"
                )
            if not isinstance(entry.get("asset"), str) or not entry["asset"]:
                errors.append(f"{rel} missing desktop release asset")
            if not isinstance(entry.get("sha256"), str) or not HEX64_RE.match(entry["sha256"]):
                errors.append(f"{rel} sha256 must be a 64-char lowercase hex string")

    android_licenses_path = root / "android/LICENSES.md"
    if android_licenses_path.is_file():
        for lineno, line in enumerate(android_licenses_path.read_text(encoding="utf-8").splitlines(), start=1):
            if "save-relay" in line.lower():
                for stale_ref in STALE_ANDROID_LICENSE_REFS:
                    if stale_ref in line:
                        errors.append(
                            f"android/LICENSES.md:{lineno} still references stale save-relay pin {stale_ref!r} (#1148)"
                        )

    return errors


def _git(repo_dir: Path, *args: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return proc.stdout


def sync_from_git(source: str, rev: str | None = None, root: Path = ROOT) -> dict:
    """Pull latest (or specified --rev) commit from a local checkout or git URL, sync boundary files, and update locks."""
    upstream_path = root / "packaging/save-relay/upstream.json"
    upstream = json.loads(upstream_path.read_text(encoding="utf-8"))
    source_path = Path(source)

    with tempfile.TemporaryDirectory() as tmp:
        if source_path.is_dir():
            repo_dir = source_path
            target_ref = rev or "HEAD"
        else:
            repo_dir = Path(tmp) / "save-relay"
            subprocess.run(
                ["git", "clone", "--no-checkout", "--filter=blob:none", "--", source, str(repo_dir)],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if rev:
                subprocess.run(
                    ["git", "-C", str(repo_dir), "fetch", "--depth=1", "origin", "--", rev],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                target_ref = "FETCH_HEAD"
            else:
                target_ref = "HEAD"

        commit = _git(repo_dir, "rev-parse", "--", f"{target_ref}^{{commit}}").decode("utf-8").strip()
        commit_date = _git(repo_dir, "show", "-s", "--format=%cs", commit).decode("utf-8").strip()
        license_bytes = _git(repo_dir, "show", f"{commit}:LICENSE")
        header_bytes = _git(repo_dir, "show", f"{commit}:include/save_relay.h")

    license_dest = root / "packaging/save-relay/LICENSE"
    _atomic_write_bytes(license_dest, license_bytes)

    header_dest = root / "android/apk/native/save_relay.h"
    _sync_header_bytes(header_bytes, header_dest)

    upstream["upstream_commit"] = commit
    upstream["upstream_date"] = commit_date
    _write_json(upstream_path, upstream)

    for rel in LOCK_RELPATHS:
        lock_path = root / rel
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        entry = lock_data["save-relay"]
        entry["upstream_commit"] = commit
        if rel == "android/components.lock.json" and entry.get("build_from_source"):
            entry["license_source"] = f"{upstream['repo']}/blob/{commit}/LICENSE"
        _write_json(lock_path, lock_data)

    return upstream


def _parse_checksums(text: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2 and HEX64_RE.match(parts[0].lower()):
            asset_name = parts[-1].lstrip("*")
            mapping[asset_name] = parts[0].lower()
    return mapping


def _resolve_tag_commit(repo_url: str, tag: str) -> str | None:
    for ref in (f"refs/tags/{tag}^{{}}", f"refs/tags/{tag}"):
        proc = subprocess.run(
            ["git", "ls-remote", "--", repo_url, ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            sha = proc.stdout.strip().split()[0]
            if HEX40_RE.match(sha):
                return sha
    return None


def sync_from_release(
    tag: str,
    release_commit: str | None = None,
    checksums: str | None = None,
    root: Path = ROOT,
) -> dict:
    """Update release pins across upstream.json and the 4 components.lock.json files for a GitHub release tag."""
    upstream_path = root / "packaging/save-relay/upstream.json"
    upstream = json.loads(upstream_path.read_text(encoding="utf-8"))
    repo_url = upstream["repo"].rstrip("/")

    resolved_commit = release_commit or _resolve_tag_commit(repo_url, tag)
    if not resolved_commit or not HEX40_RE.match(resolved_commit):
        raise ValueError(f"could not resolve 40-char commit for tag {tag}; pass --release-commit <sha>")

    if checksums:
        cpath = Path(checksums)
        if cpath.is_file():
            checksum_text = cpath.read_text(encoding="utf-8")
        else:
            with urlopen(checksums, timeout=60) as resp:
                checksum_text = resp.read().decode("utf-8")
    else:
        sums_url = f"{repo_url}/releases/download/{tag}/SHA256SUMS"
        with urlopen(sums_url, timeout=60) as resp:
            checksum_text = resp.read().decode("utf-8")

    sums = _parse_checksums(checksum_text)
    if not sums:
        raise ValueError(f"no SHA-256 entries found for release {tag}")

    # Validate all desktop asset matches BEFORE writing upstream.json or any lock file.
    resolved_desktop: dict[str, tuple[str, str]] = {}
    for rel, suffix in DESKTOP_ASSET_PATTERNS.items():
        matched = [(name, digest) for name, digest in sums.items() if name.endswith(suffix)]
        if len(matched) != 1:
            raise ValueError(f"expected 1 asset ending with {suffix} in checksums for {tag}, found {len(matched)}")
        resolved_desktop[rel] = matched[0]

    upstream["release_tag"] = tag
    upstream["release_commit"] = resolved_commit
    _write_json(upstream_path, upstream)

    for rel, (asset_name, digest) in resolved_desktop.items():
        lock_path = root / rel
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        entry = lock_data["save-relay"]
        entry["version"] = tag
        entry["source_commit"] = resolved_commit
        entry["asset"] = asset_name
        entry["sha256"] = digest
        entry["license_source"] = f"{repo_url}/blob/{resolved_commit}/LICENSE"
        _write_json(lock_path, lock_data)

    android_lock_path = root / "android/components.lock.json"
    android_lock = json.loads(android_lock_path.read_text(encoding="utf-8"))
    android_entry = android_lock["save-relay"]
    android_entry["version"] = tag
    android_entry["source_commit"] = resolved_commit
    android_matches = [(name, digest) for name, digest in sums.items() if "aarch64-linux-android" in name and name.endswith(".a")]
    if len(android_matches) == 1:
        android_entry["asset"], android_entry["sha256"] = android_matches[0]
        android_entry["build_from_source"] = False
        android_entry["license_source"] = f"{repo_url}/blob/{resolved_commit}/LICENSE"
    else:
        android_entry["asset"] = None
        android_entry["sha256"] = None
        android_entry["build_from_source"] = True
        android_entry["build_command"] = "cargo build --release --lib --no-default-features --features ffi --target aarch64-linux-android"
    _write_json(android_lock_path, android_lock)

    return upstream


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify or sync upstream iannitram/save-relay pins and boundary files."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help="Offline consistency check across upstream.json, all 4 components.lock.json files, LICENSE, save_relay.h, and manifests.",
    )
    mode.add_argument(
        "--from-git",
        metavar="LOCAL_OR_URL",
        help="Sync boundary files and upstream_commit from a local save-relay checkout or git URL.",
    )
    mode.add_argument(
        "--from-release",
        metavar="TAG",
        help="Update release pins (version, asset, sha256, source_commit) for a published GitHub release tag.",
    )
    parser.add_argument("--rev", help="Commit/ref to sync when using --from-git (defaults to HEAD).")
    parser.add_argument("--release-commit", help="40-char commit SHA for --from-release (auto-resolved via git ls-remote if omitted).")
    parser.add_argument("--checksums", help="Local path or URL to SHA256SUMS for --from-release.")

    args = parser.parse_args(argv)
    try:
        if args.check:
            errors = check_consistency(ROOT)
            if errors:
                for err in errors:
                    print(f"ERROR: {err}", file=sys.stderr)
                return 1
            upstream = json.loads((ROOT / "packaging/save-relay/upstream.json").read_text(encoding="utf-8"))
            print(
                f"OK: save-relay upstream pin consistent "
                f"(upstream_commit={upstream['upstream_commit'][:12]}, "
                f"release_tag={upstream['release_tag']}, "
                f"4 locks + LICENSE + save_relay.h + 3 manifests verified)"
            )
            return 0

        if args.from_git:
            updated = sync_from_git(args.from_git, rev=args.rev, root=ROOT)
            print(
                f"Synced save-relay from git: upstream_commit={updated['upstream_commit']} "
                f"(date={updated['upstream_date']})"
            )
            return 0

        if args.from_release:
            updated = sync_from_release(
                args.from_release,
                release_commit=args.release_commit,
                checksums=args.checksums,
                root=ROOT,
            )
            print(
                f"Synced save-relay release pins: release_tag={updated['release_tag']} "
                f"(release_commit={updated['release_commit']})"
            )
            return 0
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr.decode("utf-8", errors="replace").strip() if isinstance(exc.stderr, bytes) else (exc.stderr or "").strip()) or str(exc)
        print(f"ERROR: command failed: {detail}", file=sys.stderr)
        return exc.returncode or 1
    except (ValueError, URLError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
