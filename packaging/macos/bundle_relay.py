# Teaching guide — What it does: Bundle the exact macOS (arm64) Save Relay release (or optional --from-source build), licence and port manifests into the app.
# How it fits: Called by packaging/macos/bundle.sh, .github/workflows/check.yml; coordinates with packaging/macos/components.lock.json and packaging/save-relay/upstream.json.
# What to read next: packaging/save-relay/sync_upstream.py and packaging/licence_check.py.
"""Bundle the exact macOS (arm64) Save Relay release (or optional --from-source build), licence and port manifests into the app.

The helper goes beside the app's executables (Contents/MacOS), where `uncharted-universal play` and the
launcher look for it, and so does `save-relay-manifests`, but as a symlink to the real folder in
Contents/Resources: codesign treats every file inside Contents/MacOS as code and would refuse the JSON
there, and the Resources copy is sealed by the bundle signature. The component lock and the licence go
in Contents/Resources too. Usage: bundle_relay.py [--from-source] [--source-dir <dir>] <Contents/MacOS> <Contents/Resources> <download cache>.
"""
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
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()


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
    built = target_root / "release" / "save-relay"
    if not built.is_file():
        raise FileNotFoundError(f"built save-relay binary not found at {built}")
    return built


def bundle(macos_dir, resources_dir, cache, from_source=None, source_dir=None):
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
    macos_dir.mkdir(parents=True, exist_ok=True)
    target = macos_dir / "save-relay"
    shutil.copyfile(source, target)
    target.chmod(0o755)
    resources_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(LOCK, resources_dir / LOCK.name)
    (resources_dir / "licenses").mkdir(exist_ok=True)
    shutil.copyfile(ASSETS / "LICENSE", resources_dir / "licenses" / "save-relay-LICENSE.txt")
    manifests = resources_dir / "save-relay-manifests"
    manifests.mkdir(exist_ok=True)
    link = macos_dir / "save-relay-manifests"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(os.path.relpath(manifests, macos_dir), target_is_directory=True)
    for number in range(1, 4):
        name = f"uncharted-{number}.json"
        shutil.copyfile(ASSETS / name, manifests / name)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bundle macOS Save Relay binary, lock, licence, and manifests.")
    parser.add_argument("macos_dir", type=Path)
    parser.add_argument("resources_dir", type=Path)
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
    bundle(
        args.macos_dir,
        args.resources_dir,
        args.cache,
        from_source=args.from_source,
        source_dir=args.source_dir,
    )


if __name__ == "__main__":
    main()
