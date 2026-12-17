# Teaching guide — What it does: Bundle the exact Windows Save Relay release (or optional --from-source build), license and port manifests.
# How it fits: Called by packaging/windows/package.sh, .github/workflows/check.yml; coordinates with packaging/windows/components.lock.json and packaging/save-relay/upstream.json.
# What to read next: packaging/save-relay/sync_upstream.py and packaging/licence_check.py.
"""Bundle the exact Windows Save Relay release (or optional --from-source build), license and port manifests."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "save-relay"
LOCK = HERE / "components.lock.json"
UPSTREAM = ASSETS / "upstream.json"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_from_source(cache, source_dir=None):
    upstream = json.loads(UPSTREAM.read_text(encoding="utf-8"))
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
            subprocess.run(
                ["git", "clone", "--filter=blob:none", "--no-checkout", "--", repo, str(checkout)],
                check=True,
            )
        has_commit = subprocess.run(
            ["git", "-C", str(checkout), "cat-file", "-e", f"{commit}^{{commit}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if has_commit.returncode != 0:
            subprocess.run(
                ["git", "-C", str(checkout), "fetch", "--depth=1", "origin", "--", commit],
                check=True,
            )
        subprocess.run(["git", "-C", str(checkout), "checkout", "--force", commit], check=True)
    subprocess.run(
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
    target_root = Path(os.environ["CARGO_TARGET_DIR"]) if os.environ.get("CARGO_TARGET_DIR") else (checkout / "target")
    built = target_root / "release" / "save-relay.exe"
    if not built.is_file():
        # Allow POSIX-host synthetic test checkouts or cross-build staging if .exe is absent.
        alt = target_root / "release" / "save-relay"
        if alt.is_file():
            return alt
        raise FileNotFoundError(f"built save-relay.exe binary not found at {built}")
    return built


def bundle(stage, cache, from_source=None, source_dir=None):
    use_source = (os.environ.get("SAVE_RELAY_FROM_SOURCE") == "1") if from_source is None else bool(from_source)
    src_dir = source_dir if source_dir is not None else os.environ.get("SAVE_RELAY_SOURCE_DIR")
    if use_source:
        source = build_from_source(cache, src_dir)
    else:
        component = json.loads(LOCK.read_text())["save-relay"]
        source = cache / component["asset"]
        expected = component["sha256"]
        if not source.exists() or sha256(source) != expected:
            cache.mkdir(parents=True, exist_ok=True)
            url = f'{component["source"]}/releases/download/{component["version"]}/{source.name}'
            with tempfile.TemporaryDirectory(dir=cache) as temp:
                download = Path(temp) / source.name
                with urlopen(url, timeout=90) as response, download.open("wb") as out:
                    shutil.copyfileobj(response, out)
                if sha256(download) != expected:
                    raise ValueError(f"Save Relay SHA256 mismatch for {source.name}")
                download.replace(source)
    stage.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, stage / "save-relay.exe")
    shutil.copyfile(LOCK, stage / LOCK.name)
    (stage / "licenses").mkdir(exist_ok=True)
    shutil.copyfile(ASSETS / "LICENSE", stage / "licenses" / "save-relay-LICENSE.txt")
    manifests = stage / "save-relay-manifests"
    manifests.mkdir(exist_ok=True)
    for number in range(1, 4):
        name = f"uncharted-{number}.json"
        shutil.copyfile(ASSETS / name, manifests / name)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bundle Windows Save Relay binary, lock, license, and manifests.")
    parser.add_argument("stage", type=Path)
    parser.add_argument("cache", type=Path)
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
    args = parser.parse_args(argv)
    bundle(args.stage, args.cache, from_source=args.from_source, source_dir=args.source_dir)


if __name__ == "__main__":
    main()
