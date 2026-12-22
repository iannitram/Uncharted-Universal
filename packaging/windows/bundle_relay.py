# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Bundle the exact Windows Save Relay release (or optional --from-source build), license and port manifests.
# How it fits: Called by packaging/windows/package.sh, .github/workflows/check.yml; coordinates with packaging/save_relay_common.py, packaging/windows/components.lock.json, and packaging/save-relay/upstream.json.
# What to read next: packaging/save_relay_common.py, packaging/save-relay/sync_upstream.py, and packaging/licence_check.py.
"""Bundle the exact Windows Save Relay release (or optional --from-source build), license and port manifests."""
import argparse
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
    # Allow POSIX-host synthetic test checkouts or cross-build staging if .exe is absent.
    return save_relay_common.build_desktop_from_source(
        cache,
        UPSTREAM,
        binary_names=("save-relay.exe", "save-relay"),
        source_dir=source_dir,
        run_cmd=subprocess.run,
    )


def bundle(stage, cache, from_source=None, source_dir=None, game="all"):
    manifest_numbers = save_relay_common.manifest_numbers_for_game(game)
    source = save_relay_common.resolve_desktop_binary(
        LOCK,
        cache,
        UPSTREAM,
        binary_names=("save-relay.exe", "save-relay"),
        from_source=from_source,
        source_dir=source_dir,
        run_cmd=subprocess.run,
    )
    stage = Path(stage)
    save_relay_common.stage_file_atomic(source, stage / "save-relay.exe", executable=False)
    save_relay_common.stage_support_files(
        stage,
        LOCK,
        ASSETS,
        manifest_numbers=manifest_numbers,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bundle Windows Save Relay binary, lock, license, and manifests.")
    parser.add_argument("stage", type=Path)
    parser.add_argument("cache", type=Path)
    save_relay_common.add_desktop_source_args(parser)
    save_relay_common.add_desktop_game_arg(parser)
    args = parser.parse_args(argv)
    bundle(
        args.stage,
        args.cache,
        from_source=args.from_source,
        source_dir=args.source_dir,
        game=args.game,
    )


if __name__ == "__main__":
    main()
