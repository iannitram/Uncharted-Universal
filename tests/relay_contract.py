# Teaching guide — What it does: Shared fake-relay harness and Save Relay child-process contract checks for macOS and Windows package tests.
# How it fits: Imported by tests/macos_relay.py and tests/windows_relay.py; coordinates with json, subprocess.
# What to read next: tests/macos_relay.py, tests/windows_relay.py, and tests/fixtures/relay_process.rs.
"""Shared fake-relay harness and Save Relay child-process contract checks."""

import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
RELAY_FIXTURE_SOURCE = ROOT / "tests/fixtures/relay_process.rs"

DEFAULT_UNANSWERED_CONFLICT_CASES = (
    ([], ""),
    (["--relay-prompt", "stdio"], ""),
    (["--relay-prompt", "stdio"], "cancel\n"),
)


def response(phase, action, number=2):
    data = {"game": f"uncharted-{number}-slot-{3 if number == 2 else 1}", "action": action}
    if action == "conflict":
        for side, day in (("server", 12), ("local", 11)):
            data[side] = {"device": side, "time": f"2026-11-{day}T00:00:00Z", "revision": day}
            data[f"{side}_card"] = {"place": f"{side} chapter", "playtime_secs": day}
    return {"ok": True, "command": phase, "data": data}


def script(folder, steps):
    (folder / "calls").write_text("")
    for index, step in enumerate(steps):
        if step is None:
            continue
        phase, action, number = step
        (folder / f"{index}.json").write_text(json.dumps(response(phase, action, number)))
        (folder / f"{index}.code").write_text("3" if action == "conflict" else "0")


def calls(folder):
    return [line.split("\t") for line in (folder / "calls").read_text().splitlines()]


def build_synthetic_runtime(tmp, name="synthetic-runtime"):
    runtime = tmp / name
    rustc = shutil.which("rustc") or "rustc"
    lld_flags = (
        ["-C", "linker-features=-lld"]
        if (sys.platform.startswith("linux") and not Path("/proc/self/exe").exists())
        else []
    )
    subprocess.run([rustc, *lld_flags, str(RELAY_FIXTURE_SOURCE), "-o", str(runtime)], check=True)
    return runtime


def make_relay_env(tmp, runtime, extra_env=None, base_env=None, selected_slot=3):
    source = os.environ if base_env is None else base_env
    env = {k: v for k, v in source.items() if not k.startswith(("BB_", "SAVE_RELAY_"))}
    user = tmp / "user"
    user.mkdir(exist_ok=True)
    env.update(
        BB_USER_DIR=str(user),
        BB_RUNTIME=str(runtime),
        RELAY_FIXTURE=str(tmp),
    )
    if extra_env:
        env.update(extra_env)
    (user / "save_slots.json").write_text(json.dumps({"Uncharted 2": {"selected": selected_slot}}))
    return env, user


def assert_unconfigured_helper(relay, manifests_dir, play, user, tmp, env, *, timeout=30):
    for n in range(1, 4):
        manifest = manifests_dir / f"uncharted-{n}.json"
        result = subprocess.run(
            [
                relay,
                "pull",
                f"uncharted-{n}",
                "--manifest",
                manifest,
                "--saves-dir",
                user / str(n),
                "--slot",
                "1",
                "--json",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        assert result.returncode == 4 and json.loads(result.stdout)["error"]["code"] == "not_set_up", result
    run = subprocess.run(play, env=env, capture_output=True, text=True, timeout=timeout, check=True)
    assert "needs setup" in run.stdout and len(calls(tmp)) == 1, run
    return run


def run_stdio_conflict_contract(play, tmp, user, env, *, timeout=30, expected_manifests_dir=None):
    pull = ("pull", "conflict", 2)
    push = ("push", "conflict", 2)
    script(tmp, [pull, ("pull", "pulled", 2), None, push, ("push", "pushed", 2)])
    captured_events = []
    with subprocess.Popen(
        [*play, "--relay-prompt", "stdio"],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            events = queue.Queue()

            def read_events():
                for line in child.stdout:
                    events.put(line)

            threading.Thread(target=read_events, daemon=True).start()
            for phase, choice in (("pull", "server"), ("push", "local")):
                event = json.loads(events.get(timeout=timeout))
                assert (event["event"], event["version"], event["game"], event["phase"]) == (
                    "save-conflict",
                    1,
                    "u2",
                    phase,
                )
                captured_events.append(event)
                child.stdin.write(choice + "\n")
                child.stdin.flush()
            assert child.wait(timeout=timeout) == 0
            assert "synthetic runtime stdout" in child.stderr.read()
        finally:
            child.kill()

    rows = calls(tmp)
    # Pull before the game, push after; each conflict answered with --resolve.
    assert [row[0] for row in rows] == ["pull", "pull", "run", "push", "push"]
    assert rows[1][-2:] == ["--resolve", "keep-server"] and rows[4][-2:] == ["--resolve", "keep-local"]
    slot = user / "Save slots/Uncharted 2/Slot 3"
    for row in [rows[0], rows[1], rows[3], rows[4]]:
        assert Path(row[row.index("--saves-dir") + 1]) == slot
        assert row[row.index("--slot") + 1] == "3"
        if expected_manifests_dir is not None:
            assert Path(row[row.index("--manifest") + 1]).parent == expected_manifests_dir
    return captured_events, rows, slot


def assert_unanswered_conflicts(play, tmp, env, *, cases=DEFAULT_UNANSWERED_CONFLICT_CASES, timeout=30):
    pull = ("pull", "conflict", 2)
    for options, answer in cases:
        script(tmp, [pull])
        run = subprocess.run(
            [*play, *options],
            env=env,
            input=answer,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        assert run.returncode != 0 and len(calls(tmp)) == 1 and "pending" in run.stderr


def assert_offline_play(play, tmp, env, *, timeout=30):
    script(tmp, [("pull", "offline", 2), None, ("push", "deferred", 2)])
    run = subprocess.run(play, env=env, capture_output=True, text=True, timeout=timeout, check=True)
    assert "offline" in run.stdout and [r[0] for r in calls(tmp)] == ["pull", "run", "push"]
    return run
