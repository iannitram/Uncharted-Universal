# Teaching guide — What it does: Exercise the Windows release's pinned helper and Play's child-process contract.
# How it fits: Called by .github/workflows/build.yml; coordinates with hashlib, json, relay_contract.
# What to read next: tests/relay_contract.py, docs/code-map.md, and build.sh.
"""Exercise the Windows release's pinned helper and Play's child-process contract."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from relay_contract import (  # noqa: E402
    DEFAULT_UNANSWERED_CONFLICT_CASES,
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


def test_package(archive, tmp):
    lock = json.loads((ROOT / "packaging/windows/components.lock.json").read_text())
    stage = tmp / "uncharted-windows"
    with zipfile.ZipFile(archive) as package:
        for name in ("uncharted-universal.exe", "save-relay.exe", "components.lock.json",
                     "licenses/save-relay-LICENSE.txt", *(f"save-relay-manifests/uncharted-{n}.json" for n in range(1, 4))):
            package.extract(f"uncharted-windows/{name}", tmp)
    relay = stage / "save-relay.exe"
    assert json.loads((stage / "components.lock.json").read_text()) == lock
    assert hashlib.sha256(relay.read_bytes()).hexdigest() == lock["save-relay"]["sha256"]
    assert "MIT License" in (stage / "licenses/save-relay-LICENSE.txt").read_text()

    runtime = build_synthetic_runtime(tmp, "synthetic-runtime.exe")
    env, user = make_relay_env(
        tmp,
        runtime,
        extra_env={
            "USERPROFILE": str(tmp),
            "LOCALAPPDATA": str(tmp / "data"),
            "APPDATA": str(tmp / "config"),
        },
    )
    play = [stage / "uncharted-universal.exe", "play", "u2"]
    assert_unconfigured_helper(
        relay,
        stage / "save-relay-manifests",
        play,
        user,
        tmp,
        env,
        timeout=15,
    )

    # The bundled helper is the pinned release, and the launcher's account check speaks its
    # command line (#637: rc.2 answered `status --json` with a usage error).
    version = subprocess.run([relay, "version", "--json"], env=env, capture_output=True,
                             text=True, timeout=15, check=True)
    assert json.loads(version.stdout)["data"]["version"] == lock["save-relay"]["version"].lstrip("v"), version
    status = subprocess.run([stage / "uncharted-universal.exe", "setup", "relay", "status"], env=env,
                            capture_output=True, text=True, timeout=15)
    assert status.returncode == 0 and "configured: no" in status.stdout, status

    # Keep the tested package untouched; replace the helper in this temporary extracted copy.
    shutil.copyfile(runtime, relay)
    events, _, slot = run_stdio_conflict_contract(play, tmp, user, env, timeout=15)
    for event in events:
        assert event["server"]["detail"] == "server chapter" and event["local"]["slot"] == "Revision 11"

    assert_unanswered_conflicts(
        play,
        tmp,
        env,
        cases=(*DEFAULT_UNANSWERED_CONFLICT_CASES, (["--relay-prompt", "stdio"], "local" + " " * 30 + "\n")),
        timeout=15,
    )

    assert_offline_play(play, tmp, env, timeout=15)
    script(tmp, [("pull", "pushed", 2), None, ("push", "noop", 2),
                 ("pull", "pulled", 3), None, ("push", "pushed", 3)])
    (tmp / "1.switch").write_text("/app0/big3-ps4_Shipping.elf\n")
    subprocess.run(play, env=env, capture_output=True, text=True, timeout=15, check=True)
    rows = calls(tmp)
    assert [r[0] for r in rows] == ["pull", "run", "push", "pull", "run", "push"]
    assert rows[2][1] == "uncharted-2" and Path(rows[2][5]) == slot
    assert rows[3][1] == "uncharted-3" and Path(rows[3][5]) == user / "Uncharted 3"
    assert rows[3][rows[3].index("--slot") + 1] == "1"

    # Namespace isolation across two populated slots and an empty third slot.
    # The synthetic server uses the same explicit slot suffix as the released helper.
    for switch in tmp.glob("*.switch"):
        switch.unlink()
    env["RELAY_SLOT_FIXTURE"] = "1"
    slot1 = user / "Uncharted 2"
    slot1.mkdir(parents=True, exist_ok=True)
    (slot1 / "progress").write_text("chapter one")

    def select_and_play(number):
        (user / "save_slots.json").write_text(json.dumps({"Uncharted 2": {"selected": number}}))
        subprocess.run(play, env=env, capture_output=True, text=True, timeout=15, check=True)

    select_and_play(1)
    select_and_play(3)
    assert not (slot / "progress").exists(), "slot 1 must not seed an empty slot 3"
    slot.mkdir(parents=True, exist_ok=True)
    (slot / "progress").write_text("chapter three")
    select_and_play(3)
    select_and_play(1)
    select_and_play(5)
    assert (slot1 / "progress").read_text() == "chapter one"
    assert (slot / "progress").read_text() == "chapter three"
    assert not (user / "Save slots/Uncharted 2/Slot 5/progress").exists()
    assert (tmp / "server/uncharted-2-slot-1").read_text() == "chapter one"
    assert (tmp / "server/uncharted-2-slot-3").read_text() == "chapter three"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test_package(Path(sys.argv[1]), Path(folder))
    print("Windows release Save Relay contract passed.")
