# Teaching guide — What it does: Exercise the macOS app's pinned helper and Play's child-process contract against a fake relay.
# How it fits: Called by .github/workflows/build.yml; coordinates with hashlib, json, relay_contract.
# What to read next: tests/relay_contract.py, docs/code-map.md, and build.sh.
"""Exercise the macOS app's pinned helper and Play's child-process contract against a fake relay.

Usage: python3 tests/macos_relay.py dist/uncharted-macos.zip

The fake relay is the synthetic child tests/fixtures/relay_process.rs. The contract: Play pulls
before the game runs and pushes after it; a conflict asks the player, and the answer is passed
back as --resolve; credentials are the helper's own (Keychain), never a file the app writes.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from relay_contract import (  # noqa: E402
    ROOT,
    assert_offline_play,
    assert_unanswered_conflicts,
    assert_unconfigured_helper,
    build_synthetic_runtime,
    calls,
    make_relay_env,
    response,
    run_stdio_conflict_contract,
    script,
)

APP = "Uncharted Universal.app"


def test_package(archive, tmp):
    lock = json.loads((ROOT / "packaging/macos/components.lock.json").read_text())
    # ditto keeps the modes and the bundle exactly as a download would unpack it.
    subprocess.run(["ditto", "-x", "-k", str(archive), str(tmp)], check=True)
    app = tmp / APP
    macos, resources = app / "Contents/MacOS", app / "Contents/Resources"
    relay = macos / "save-relay"
    assert os.access(relay, os.X_OK)
    assert json.loads((resources / "components.lock.json").read_text()) == lock
    assert hashlib.sha256(relay.read_bytes()).hexdigest() == lock["save-relay"]["sha256"]
    assert "MIT License" in (resources / "licenses/save-relay-LICENSE.txt").read_text()
    for n in range(1, 4):
        assert (macos / f"save-relay-manifests/uncharted-{n}.json").is_file()
        assert (resources / f"save-relay-manifests/uncharted-{n}.json").is_file()
    assert subprocess.run(["lipo", "-archs", str(relay)], capture_output=True, text=True,
                          check=True).stdout.strip() == "arm64"
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)

    # The real helper, with no account: a pull reports "not set up" (exit 4), and Play says it needs
    # setup instead of "no Save Relay in this build". Only where no account can exist (CI, or when
    # asked for): the helper reads the Keychain, and this test must never sync a real account.
    runtime = build_synthetic_runtime(tmp)
    home = tmp / "home"
    home.mkdir()
    env, user = make_relay_env(tmp, runtime, extra_env={"HOME": str(home)})
    play = [macos / "uncharted-universal", "play", "u2"]
    if os.environ.get("GITHUB_ACTIONS") or os.environ.get("MACOS_RELAY_REAL_HELPER") == "1":
        run = assert_unconfigured_helper(
            relay,
            macos / "save-relay-manifests",
            play,
            user,
            tmp,
            env,
            timeout=30,
        )
        assert "no Save Relay" not in run.stdout + run.stderr and "not in this build" not in run.stdout + run.stderr
    else:
        print("skipped the real helper: set MACOS_RELAY_REAL_HELPER=1 where no account is signed in")

    # Keep the tested package untouched: swap the helper for the fake in this temporary copy only.
    # (Contents/MacOS is sealed by the ad-hoc signature, so the copy is no longer verifiable.)
    shutil.copyfile(runtime, relay)
    run_stdio_conflict_contract(
        play,
        tmp,
        user,
        env,
        timeout=30,
        expected_manifests_dir=macos / "save-relay-manifests",
    )

    # An unanswered conflict never starts the game.
    assert_unanswered_conflicts(play, tmp, env, timeout=30)

    # Offline: the game still runs on local saves and the push is deferred.
    assert_offline_play(play, tmp, env, timeout=30)

    # No credential file is written by the app side of Play.
    for found in tmp.rglob("*"):
        assert not re.search(r"token|credential|password|secret", found.name, re.I), found


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test_package(Path(sys.argv[1]), Path(folder))
    print("macOS app Save Relay contract passed.")
