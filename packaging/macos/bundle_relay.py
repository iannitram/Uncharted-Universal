# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Bundle the exact macOS (arm64) Save Relay release (or optional --from-source build), licence and port manifests into the app.
# How it fits: Called by packaging/macos/bundle.sh, .github/workflows/check.yml; coordinates with packaging/save_relay_common.py, packaging/macos/components.lock.json, and packaging/save-relay/upstream.json.
# What to read next: packaging/save_relay_common.py, packaging/save-relay/sync_upstream.py, and packaging/licence_check.py.
"""Bundle the exact macOS (arm64) Save Relay release (or optional --from-source build), licence and port manifests into the app.

The helper goes beside the app's executables (Contents/MacOS), where `uncharted-universal play` and the
launcher look for it, and so does `save-relay-manifests`, but as a symlink to the real folder in
Contents/Resources: codesign treats every file inside Contents/MacOS as code and would refuse the JSON
there, and the Resources copy is sealed by the bundle signature. The component lock and the licence go
in Contents/Resources too. Usage: bundle_relay.py [--from-source] [--source-dir <dir>] [--game {u1,u2,u3,all}] <Contents/MacOS> <Contents/Resources> <download cache>.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PACKAGING_DIR = HERE.parent
if str(PACKAGING_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGING_DIR))

import save_relay_common

ASSETS = PACKAGING_DIR / "save-relay"
LOCK = HERE / "components.lock.json"
UPSTREAM = ASSETS / "upstream.json"


def sha256(path):
    return save_relay_common.sha256_file(path)


def build_from_source(cache, source_dir=None):
    return save_relay_common.build_desktop_from_source(
        cache,
        UPSTREAM,
        binary_names=("save-relay",),
        source_dir=source_dir,
        run_cmd=subprocess.run,
    )


def bundle(macos_dir, resources_dir, cache, from_source=None, source_dir=None, game="all"):
    manifest_numbers = save_relay_common.manifest_numbers_for_game(game)
    source = save_relay_common.resolve_desktop_binary(
        LOCK,
        cache,
        UPSTREAM,
        binary_names=("save-relay",),
        from_source=from_source,
        source_dir=source_dir,
        run_cmd=subprocess.run,
    )
    macos_dir = Path(macos_dir)
    resources_dir = Path(resources_dir)
    save_relay_common.stage_file_atomic(source, macos_dir / "save-relay", executable=True)
    manifests = save_relay_common.stage_support_files(
        resources_dir,
        LOCK,
        ASSETS,
        manifest_numbers=manifest_numbers,
    )
    link = macos_dir / "save-relay-manifests"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(os.path.relpath(manifests, macos_dir), target_is_directory=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bundle macOS Save Relay binary, lock, licence, and manifests.")
    parser.add_argument("macos_dir", type=Path)
    parser.add_argument("resources_dir", type=Path)
    parser.add_argument("cache", type=Path)
    save_relay_common.add_desktop_source_args(parser)
    save_relay_common.add_desktop_game_arg(parser)
    args = parser.parse_args(argv)
    bundle(
        args.macos_dir,
        args.resources_dir,
        args.cache,
        from_source=args.from_source,
        source_dir=args.source_dir,
        game=args.game,
    )


if __name__ == "__main__":
    main()
