#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Shared Save Relay lockfile parsing, verified download, atomic staging, from-source builds, and license/manifest staging.
# How it fits: Imported by packaging/{linux,windows,macos}/bundle_relay.py and packaging/ios/fetch_save_relay.py; invoked via CLI by android/scripts/build_apks.sh.
# What to read next: packaging/save-relay/sync_upstream.py and tests/test_save_relay_bundle.py.
"""Shared Save Relay lockfile, download/SHA-256 verification, atomic staging, and support-file helpers."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

MAX_DOWNLOAD_BYTES = 256 * 1024 * 1024  # 256 MiB safety cap for release downloads
_CHUNK_BYTES = 1 << 20
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

GAME_MANIFEST_NUMBERS = {
    "u1": (1,),
    "u2": (2,),
    "u3": (3,),
    "all": (1, 2, 3),
}


def manifest_numbers_for_game(game="all"):
    """Return the tuple of Save Relay manifest numbers for a --game selector."""
    if game not in GAME_MANIFEST_NUMBERS:
        raise ValueError(f"Unsupported --game selector {game!r}; expected one of {tuple(GAME_MANIFEST_NUMBERS)}")
    return GAME_MANIFEST_NUMBERS[game]


def validate_https_url(url):
    """Validate that a download URL is a well-formed https:// URL with a host and no control chars."""
    if not isinstance(url, str) or not url or any(ch.isspace() or ord(ch) < 0x20 for ch in url):
        raise ValueError(f"Invalid download URL: {url!r}")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Refusing non-HTTPS or hostless download URL: {url!r}")
    return url


def _validate_path_segment(value, field_name):
    """Validate that a lockfile path segment (asset or version) cannot traverse directories."""
    if (
        not isinstance(value, str)
        or not value
        or value in (".", "..")
        or "/" in value
        or "\\" in value
        or any(ch.isspace() or ord(ch) < 0x20 for ch in value)
    ):
        raise ValueError(f"Invalid lockfile {field_name}: {value!r}")
    return value


def validate_sha256_hex(expected):
    """Validate that an expected SHA-256 digest is a 64-character lowercase hexadecimal string."""
    if not isinstance(expected, str) or not _SHA256_RE.match(expected):
        raise ValueError(f"Invalid SHA-256 digest in lockfile: {expected!r}")
    return expected


class _HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject any HTTP redirect that downgrades away from https://."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        try:
            validate_https_url(resolved)
        except ValueError as exc:
            raise urllib.error.URLError(str(exc)) from exc
        return super().redirect_request(req, fp, code, msg, headers, resolved)


_HTTPS_OPENER = urllib.request.build_opener(_HttpsOnlyRedirectHandler)


def _open_https_url(url, timeout=90):
    validate_https_url(url)
    return _HTTPS_OPENER.open(url, timeout=timeout)


class _TruncatedDownloadError(OSError):
    """Raised when an HTTP response closes before delivering its declared Content-Length."""


def _expected_content_length(response):
    headers = getattr(response, "headers", None)
    if headers is None or not hasattr(headers, "get"):
        return None
    raw_encoding = headers.get("Content-Encoding")
    if raw_encoding and str(raw_encoding).strip().lower() not in ("", "identity"):
        return None
    raw_len = headers.get("Content-Length")
    if raw_len is None:
        return None
    try:
        parsed = int(str(raw_len).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _download_bounded(response, dest_path, *, max_bytes=MAX_DOWNLOAD_BYTES):
    """Stream response into dest_path in chunks, enforcing max_bytes and returning lowercase SHA-256."""
    expected_len = _expected_content_length(response)
    if max_bytes is not None and expected_len is not None and expected_len > max_bytes:
        raise ValueError(f"Download exceeded maximum allowed size ({max_bytes} bytes)")
    digest = hashlib.sha256()
    total = 0
    with Path(dest_path).open("wb") as out:
        while True:
            chunk = response.read(_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                raise ValueError(f"Download exceeded maximum allowed size ({max_bytes} bytes)")
            out.write(chunk)
            digest.update(chunk)
    if expected_len is not None and total < expected_len:
        raise _TruncatedDownloadError(
            f"Truncated download ({total} of {expected_len} bytes received)"
        )
    return digest.hexdigest()


def sha256_file(path):
    """Return the lowercase hexadecimal SHA-256 digest of a file."""
    path = Path(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_component_lock(lock_path, component_name="save-relay"):
    """Load and return a named component entry from a components.lock.json file."""
    lock_path = Path(lock_path)
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or component_name not in data or not isinstance(data[component_name], dict):
        raise ValueError(f"Lockfile {lock_path} missing '{component_name}' object")
    return data[component_name]


def release_asset_url(component):
    """Build and validate the HTTPS GitHub release download URL for a locked component."""
    source_raw = component.get("source")
    if not isinstance(source_raw, str):
        raise ValueError(f"Invalid lockfile source: {source_raw!r}")
    source = validate_https_url(source_raw.rstrip("/"))
    version = _validate_path_segment(component.get("version"), "version")
    asset = _validate_path_segment(component.get("asset"), "asset")
    return validate_https_url(f"{source}/releases/download/{version}/{asset}")


def fetch_verified_asset(
    component,
    cache,
    *,
    timeout=90,
    log_fn=None,
    error_cls=ValueError,
    opener=None,
    max_bytes=MAX_DOWNLOAD_BYTES,
):
    """Return a cached Save Relay asset matching its lockfile SHA-256, downloading atomically if needed."""
    cache = Path(cache)
    asset_name = _validate_path_segment(component.get("asset"), "asset")
    try:
        expected = validate_sha256_hex(component.get("sha256"))
    except ValueError as exc:
        raise error_cls(str(exc)) from exc
    dest = cache / asset_name
    if dest.exists() and hmac.compare_digest(sha256_file(dest), expected):
        return dest

    url = release_asset_url(component)
    cache.mkdir(parents=True, exist_ok=True)
    if log_fn is not None:
        log_fn(f"downloading {url}")
    open_url = _open_https_url if opener is None else opener
    max_attempts = 3 if opener is None else 1
    with tempfile.TemporaryDirectory(dir=cache) as temp_dir:
        download = Path(temp_dir) / asset_name
        got = ""
        for attempt in range(1, max_attempts + 1):
            try:
                with open_url(url, timeout=timeout) as response:
                    try:
                        got = _download_bounded(response, download, max_bytes=max_bytes)
                    except ValueError as exc:
                        raise error_cls(str(exc)) from exc
                break
            except (urllib.error.URLError, TimeoutError, _TruncatedDownloadError):
                download.unlink(missing_ok=True)
                if attempt >= max_attempts:
                    raise
        if not hmac.compare_digest(got, expected):
            raise error_cls(f"Save Relay SHA256 mismatch for {asset_name}")
        download.replace(dest)
    return dest


def stage_file_atomic(source, dest, *, executable=False):
    """Copy a file into place atomically via a temporary file in the destination directory."""
    source = Path(source)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=dest.parent)
    tmp_path = Path(tmp_name)
    try:
        os.close(fd)
        shutil.copyfile(source, tmp_path)
        if os.name == "posix":
            tmp_path.chmod(0o755 if executable else 0o644)
        elif executable:
            tmp_path.chmod(0o755)
        tmp_path.replace(dest)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return dest


def stage_support_files(dest_dir, lock_path, assets_dir, *, manifest_numbers=(1, 2, 3)):
    """Stage components.lock.json, Save Relay LICENSE, and per-game port manifests into dest_dir."""
    dest_dir = Path(dest_dir)
    lock_path = Path(lock_path)
    assets_dir = Path(assets_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stage_file_atomic(lock_path, dest_dir / lock_path.name)
    licenses_dir = dest_dir / "licenses"
    licenses_dir.mkdir(exist_ok=True)
    stage_file_atomic(assets_dir / "LICENSE", licenses_dir / "save-relay-LICENSE.txt")
    manifests_dir = dest_dir / "save-relay-manifests"
    manifests_dir.mkdir(exist_ok=True)
    for number in manifest_numbers:
        name = f"uncharted-{number}.json"
        stage_file_atomic(assets_dir / name, manifests_dir / name)
    return manifests_dir


def build_desktop_from_source(
    cache,
    upstream_path,
    *,
    binary_names=("save-relay",),
    source_dir=None,
    run_cmd=None,
):
    """Build Save Relay from a local checkout or the pinned upstream_commit in upstream.json."""
    cache = Path(cache)
    upstream_path = Path(upstream_path)
    runner = subprocess.run if run_cmd is None else run_cmd
    upstream = json.loads(upstream_path.read_text(encoding="utf-8"))
    commit = upstream["upstream_commit"]
    repo = upstream["repo"]

    if source_dir:
        checkout = Path(source_dir)
        if not (checkout / "Cargo.toml").is_file():
            raise FileNotFoundError(f"SAVE_RELAY_SOURCE_DIR missing Cargo.toml: {checkout}")
    else:
        cache.mkdir(parents=True, exist_ok=True)
        checkout = cache / f"save-relay-src-{commit[:12]}"
        if not (checkout / ".git").exists():
            runner(
                ["git", "clone", "--filter=blob:none", "--no-checkout", "--", repo, str(checkout)],
                check=True,
            )
        has_commit = runner(
            ["git", "-C", str(checkout), "cat-file", "-e", f"{commit}^{{commit}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if has_commit.returncode != 0:
            runner(
                ["git", "-C", str(checkout), "fetch", "--depth=1", "origin", "--", commit],
                check=True,
            )
        runner(["git", "-C", str(checkout), "checkout", "--force", commit], check=True)

    runner(
        [
            "cargo",
            "build",
            "--release",
            "--bin",
            "save-relay",
            "--manifest-path",
            str(checkout / "Cargo.toml"),
        ],
        check=True,
    )
    target_root = (
        Path(os.environ["CARGO_TARGET_DIR"])
        if os.environ.get("CARGO_TARGET_DIR")
        else (checkout / "target")
    )
    for name in binary_names:
        candidate = target_root / "release" / name
        if candidate.is_file():
            return candidate
    primary = target_root / "release" / binary_names[0]
    raise FileNotFoundError(f"built {binary_names[0]} binary not found at {primary}")


def resolve_desktop_binary(
    lock_path,
    cache,
    upstream_path,
    *,
    binary_names=("save-relay",),
    from_source=None,
    source_dir=None,
    run_cmd=None,
    opener=None,
):
    """Resolve the desktop Save Relay binary either by building from source or fetching the locked release."""
    use_source = (
        (os.environ.get("SAVE_RELAY_FROM_SOURCE") == "1")
        if from_source is None
        else bool(from_source)
    )
    src_dir = source_dir if source_dir is not None else os.environ.get("SAVE_RELAY_SOURCE_DIR")
    if use_source:
        return build_desktop_from_source(
            cache,
            upstream_path,
            binary_names=binary_names,
            source_dir=src_dir,
            run_cmd=run_cmd,
        )
    component = load_component_lock(lock_path)
    return fetch_verified_asset(component, cache, opener=opener)


def add_desktop_source_args(parser):
    """Attach standard --from-source and --source-dir flags to a desktop bundler parser."""
    parser.add_argument(
        "--from-source",
        action="store_true",
        default=None,
        help="Build save-relay from upstream.json upstream_commit (or SAVE_RELAY_SOURCE_DIR) instead of downloading release binary.",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="Local save-relay checkout to build when --from-source or SAVE_RELAY_FROM_SOURCE=1 is set.",
    )


def add_desktop_game_arg(parser):
    """Attach standard --game {u1,u2,u3,all} manifest selector flag to a desktop bundler parser."""
    parser.add_argument(
        "--game",
        choices=("u1", "u2", "u3", "all"),
        default="all",
        help="Bundle only the matching per-game manifest (u1, u2, u3) or all three manifests (default: all).",
    )


def resolve_source_meta(lock_path, upstream_path):
    """Return (repo, commit) for building Save Relay from source using lockfile and optional upstream.json."""
    lock = load_component_lock(lock_path)
    up_path = Path(upstream_path)
    up = json.loads(up_path.read_text(encoding="utf-8")) if up_path.is_file() else {}
    repo = lock.get("source") or up["repo"]
    commit = lock.get("upstream_commit") or up.get("upstream_commit") or lock["source_commit"]
    return repo, commit


def fetch_android_lib(lock_path, dest, *, timeout=90, opener=None, max_bytes=MAX_DOWNLOAD_BYTES):
    """Download, SHA-256 verify, and atomically stage Android libsave_relay.a if prebuilt asset is pinned.

    Returns 0 on verified download, 2 when callers should fall back to a source build, or raises
    ValueError on invalid URL/SHA-256, size-cap violation, or SHA-256 mismatch.
    """
    component = load_component_lock(lock_path)
    asset = component.get("asset")
    expected = component.get("sha256")
    if not asset or not expected or component.get("build_from_source"):
        print("No prebuilt Android save-relay release asset pinned; falling back to source build.")
        return 2
    expected = validate_sha256_hex(expected)
    url = release_asset_url(component)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    open_url = _open_https_url if opener is None else opener
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp_dir:
        download = Path(temp_dir) / dest.name
        try:
            with open_url(url, timeout=timeout) as response:
                got = _download_bounded(response, download, max_bytes=max_bytes)
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"Release asset unavailable ({exc}); falling back to source build.")
            return 2
        if not hmac.compare_digest(got, expected):
            raise ValueError(f"SHA-256 mismatch for {url}: got {got}, expected {expected}")
        download.replace(dest)
        print(f"Verified {dest.name} ({got})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shared Save Relay lockfile and staging helper CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    android_parser = subparsers.add_parser("fetch-android-lib")
    android_parser.add_argument("lock_path", type=Path)
    android_parser.add_argument("dest", type=Path)

    meta_parser = subparsers.add_parser("source-meta")
    meta_parser.add_argument("lock_path", type=Path)
    meta_parser.add_argument("upstream_path", type=Path)

    args = parser.parse_args(argv)
    if args.command == "fetch-android-lib":
        try:
            rc = fetch_android_lib(args.lock_path, args.dest)
        except (OSError, ValueError, KeyError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return rc
    if args.command == "source-meta":
        try:
            repo, commit = resolve_source_meta(args.lock_path, args.upstream_path)
        except (OSError, ValueError, KeyError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(repo)
        print(commit)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
