#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Fetch the pinned Save Relay iOS library (apple/ios/components.lock.json) and print its folder.
# How it fits: Called by apple/build_ios.sh, apple/tests/relay_host_test.sh; coordinates with hashlib, json.
# What to read next: packaging/rust_faces.sh and packaging/licence_check.py.
"""Fetch the pinned Save Relay iOS library (apple/ios/components.lock.json) and print its folder.

  packaging/ios/fetch_save_relay.py <cache dir>         the release zip, checked against the lock's SHA256
  packaging/ios/fetch_save_relay.py <cache dir> --sim   a Simulator build of the pinned tag (local and CI tests)

The folder printed on stdout (the only thing written there) has lib/libsave_relay.a, include/save_relay.h
and bindings/ios/{SaveRelay.swift,module.modulemap}, the layout of the release zip. The library is
always linked by full path: `-L dir -lsave_relay` can pick up a cdylib that crashes on a device.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "apple" / "ios" / "components.lock.json"


def log(message):
    print(message, file=sys.stderr)


def sha256(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()


def fetch_release(component, cache):
    asset = cache / component["asset"]
    if not asset.exists() or sha256(asset) != component["sha256"]:
        cache.mkdir(parents=True, exist_ok=True)
        url = f'{component["source"]}/releases/download/{component["version"]}/{component["asset"]}'
        log(f"downloading {url}")
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            download = Path(temp) / component["asset"]
            with urlopen(url, timeout=120) as response, download.open("wb") as out:
                shutil.copyfileobj(response, out)
            if sha256(download) != component["sha256"]:
                raise SystemExit(f'Save Relay SHA256 mismatch for {component["asset"]}')
            download.replace(asset)
    folder = cache / "save-relay-ios"
    shutil.rmtree(folder, ignore_errors=True)
    with zipfile.ZipFile(asset) as archive:
        for name in archive.namelist():
            if name.startswith("/") or ".." in Path(name).parts:
                raise SystemExit(f"unsafe path in {asset.name}: {name}")
        archive.extractall(folder)
    library = folder / component["library"]
    if sha256(library) != component["library_sha256"]:
        raise SystemExit("libsave_relay.a does not match the lock")
    return folder


def _repo_url(source_url):
    return source_url if source_url.endswith(".git") else source_url + ".git"


def _git_env(source):
    env = dict(os.environ)
    env["GIT_CEILING_DIRECTORIES"] = str(Path(source).resolve().parent)
    return env


def _git_head(source):
    source = Path(source)
    if not (source / ".git").exists():
        return None
    result = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        env=_git_env(source),
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _remove_path(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _clone_source(component, source):
    source.parent.mkdir(parents=True, exist_ok=True)
    log(f'cloning {component["source"]} at {component["version"]}')
    subprocess.run(
        [
            "git", "clone", "-q", "--depth", "1", "--branch", component["version"],
            _repo_url(component["source"]), str(source),
        ],
        check=True,
        stdout=sys.stderr,
    )


def ensure_source_checkout(component, source):
    source = Path(source)
    if not source.exists():
        _clone_source(component, source)
    elif not (source / ".git").exists():
        log(f'stale non-git directory at {source}; re-cloning {component["source"]} at {component["version"]}')
        _remove_path(source)
        _clone_source(component, source)
    else:
        head = _git_head(source)
        if head != component["source_commit"]:
            log(f'refreshing {source} to {component["version"]}')
            git_env = _git_env(source)
            fetch = subprocess.run(
                [
                    "git", "-C", str(source), "fetch", "-q", "--depth", "1", "--force",
                    "origin", "tag", component["version"],
                ],
                stdout=sys.stderr,
                env=git_env,
            )
            checkout = (
                subprocess.run(
                    ["git", "-C", str(source), "checkout", "-q", "--force", "FETCH_HEAD"],
                    stdout=sys.stderr,
                    env=git_env,
                )
                if fetch.returncode == 0
                else None
            )
            if fetch.returncode != 0 or checkout.returncode != 0:
                log(f'refresh failed; re-cloning {component["source"]} at {component["version"]}')
                _remove_path(source)
                _clone_source(component, source)
    head = _git_head(source)
    if head != component["source_commit"]:
        raise SystemExit(f"the tag now points at {head}, not the pinned {component['source_commit']}")
    return head


def build_simulator(component, cache):
    source = cache / "save-relay-src"
    ensure_source_checkout(component, source)
    env = dict(os.environ, CARGO_TARGET_DIR=str(cache / "save-relay-sim-target"))
    env.setdefault("CARGO_BUILD_JOBS", "3")
    subprocess.run(["cargo", "build", "--release", "--lib", "--no-default-features", "--features", "ffi",
                    "--target", "aarch64-apple-ios-sim", "--manifest-path", str(source / "Cargo.toml")],
                   check=True, env=env, stdout=sys.stderr)
    folder = cache / "save-relay-ios-sim"
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "lib").mkdir(parents=True)
    shutil.copyfile(cache / "save-relay-sim-target/aarch64-apple-ios-sim/release/libsave_relay.a",
                    folder / "lib/libsave_relay.a")
    shutil.copytree(source / "include", folder / "include")
    shutil.copytree(source / "bindings/ios", folder / "bindings/ios")
    return folder


def main(argv):
    simulator = "--sim" in argv
    args = [a for a in argv if a != "--sim"]
    if len(args) != 1:
        raise SystemExit(__doc__)
    component = json.loads(LOCK.read_text())["save-relay"]
    cache = Path(args[0]).resolve()
    folder = build_simulator(component, cache) if simulator else fetch_release(component, cache)
    print(folder)


if __name__ == "__main__":
    main(sys.argv[1:])
