#!/usr/bin/env python3
# Teaching guide — What it does: Unit tests for tests/relay_contract.py and the macOS/Windows relay wrappers.
# How it fits: Called by unittest test runners; coordinates with json, relay_contract, macos_relay, windows_relay.
# What to read next: tests/relay_contract.py, tests/macos_relay.py, and tests/windows_relay.py.
"""Unit tests for tests/relay_contract.py and its macOS/Windows wrappers."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import macos_relay  # noqa: E402
import relay_contract  # noqa: E402
import windows_relay  # noqa: E402


FAKE_LAUNCHER = textwrap.dedent(
    """\
    import json
    import os
    from pathlib import Path
    import sys

    fixture = Path(os.environ["RELAY_FIXTURE"])
    user = Path(os.environ["BB_USER_DIR"])
    manifests = Path(os.environ["TEST_MANIFESTS_DIR"])
    slot = user / "Save slots/Uncharted 2/Slot 3"
    stdio = "--relay-prompt" in sys.argv and "stdio" in sys.argv
    calls_path = fixture / "calls"

    def record(parts):
        with calls_path.open("a", encoding="utf-8") as handle:
            handle.write("\\t".join(str(p) for p in parts) + "\\n")

    def step_index():
        return len(calls_path.read_text(encoding="utf-8").splitlines()) if calls_path.exists() else 0

    def run_relay(phase, resolve=None):
        idx = step_index()
        args = [
            phase,
            "uncharted-2",
            "--manifest",
            manifests / "uncharted-2.json",
            "--saves-dir",
            slot,
            "--slot",
            "3",
        ]
        if resolve:
            args.extend(["--resolve", resolve])
        record(args)
        payload = json.loads((fixture / f"{idx}.json").read_text(encoding="utf-8"))
        code = int((fixture / f"{idx}.code").read_text(encoding="utf-8"))
        return code, payload

    def handle_phase(phase):
        code, payload = run_relay(phase)
        action = payload["data"]["action"]
        if code == 3 and action == "conflict":
            if not stdio:
                print("conflict pending", file=sys.stderr)
                sys.exit(2)
            event = {
                "event": "save-conflict",
                "version": 1,
                "game": "u2",
                "phase": phase,
                "server": {"detail": payload["data"]["server_card"]["place"]},
                "local": {"slot": f"Revision {payload['data']['local']['revision']}"},
            }
            print(json.dumps(event), flush=True)
            answer = sys.stdin.readline()
            choice = answer.rstrip("\\r\\n")
            if choice == "server":
                run_relay(phase, "keep-server")
            elif choice == "local":
                run_relay(phase, "keep-local")
            else:
                print("conflict pending", file=sys.stderr)
                sys.exit(2)
        elif action == "offline":
            print("running offline")

    handle_phase("pull")
    record(["run", "u2"])
    print("synthetic runtime stdout", file=sys.stderr)
    handle_phase("push")
    """
)


class RelayContractTests(unittest.TestCase):
    def test_wrappers_share_relay_contract_helpers(self) -> None:
        self.assertIs(macos_relay.response, relay_contract.response)
        self.assertIs(macos_relay.script, relay_contract.script)
        self.assertIs(macos_relay.calls, relay_contract.calls)
        self.assertIs(windows_relay.response, relay_contract.response)
        self.assertIs(windows_relay.script, relay_contract.script)
        self.assertIs(windows_relay.calls, relay_contract.calls)
        self.assertTrue(callable(macos_relay.test_package))
        self.assertTrue(callable(windows_relay.test_package))

    def test_response_normal_and_conflict_payloads(self) -> None:
        pulled = relay_contract.response("pull", "pulled", 2)
        self.assertEqual(pulled, {"ok": True, "command": "pull", "data": {"game": "uncharted-2-slot-3", "action": "pulled"}})

        u3 = relay_contract.response("push", "pushed", 3)
        self.assertEqual(u3["data"]["game"], "uncharted-3-slot-1")

        conflict = relay_contract.response("pull", "conflict", 2)
        self.assertEqual(conflict["data"]["server"]["revision"], 12)
        self.assertEqual(conflict["data"]["local"]["revision"], 11)
        self.assertEqual(conflict["data"]["server_card"]["place"], "server chapter")
        self.assertEqual(conflict["data"]["local_card"]["place"], "local chapter")

    def test_script_and_calls_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            relay_contract.script(folder, [("pull", "conflict", 2), None, ("push", "pushed", 2)])
            self.assertEqual(relay_contract.calls(folder), [])
            self.assertEqual((folder / "0.code").read_text(encoding="utf-8"), "3")
            self.assertFalse((folder / "1.code").exists())
            self.assertEqual((folder / "2.code").read_text(encoding="utf-8"), "0")
            self.assertEqual(json.loads((folder / "2.json").read_text(encoding="utf-8"))["command"], "push")

            (folder / "calls").write_text("pull\tuncharted-2\nrun\t/app0/eboot.bin\n", encoding="utf-8")
            self.assertEqual(
                relay_contract.calls(folder),
                [["pull", "uncharted-2"], ["run", "/app0/eboot.bin"]],
            )

    def test_make_relay_env_sanitizes_and_writes_slot_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "synthetic-runtime"
            env, user = relay_contract.make_relay_env(
                root,
                runtime,
                extra_env={"HOME": str(root / "home")},
                base_env={
                    "PATH": "/usr/bin",
                    "BB_OLD": "drop",
                    "SAVE_RELAY_TOKEN": "drop",
                },
            )
            self.assertEqual(env["PATH"], "/usr/bin")
            self.assertNotIn("BB_OLD", env)
            self.assertNotIn("SAVE_RELAY_TOKEN", env)
            self.assertEqual(env["BB_USER_DIR"], str(user))
            self.assertEqual(env["BB_RUNTIME"], str(runtime))
            self.assertEqual(env["RELAY_FIXTURE"], str(root))
            self.assertEqual(env["HOME"], str(root / "home"))
            self.assertEqual(
                json.loads((user / "save_slots.json").read_text(encoding="utf-8")),
                {"Uncharted 2": {"selected": 3}},
            )

    def test_assert_unconfigured_helper_checks_three_games_and_play(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifests = root / "save-relay-manifests"
            user = root / "user"
            user.mkdir()
            relay = root / "save-relay"
            play = [root / "uncharted-universal", "play", "u2"]
            seen_cmds = []

            def fake_run(cmd, **_kwargs):
                seen_cmds.append(cmd)
                if cmd[0] == relay:
                    return subprocess.CompletedProcess(
                        cmd, 4, stdout=json.dumps({"error": {"code": "not_set_up"}}), stderr=""
                    )
                (root / "calls").write_text("run\tu2\n", encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, stdout="Save Relay needs setup\n", stderr="")

            with mock.patch.object(relay_contract.subprocess, "run", side_effect=fake_run):
                result = relay_contract.assert_unconfigured_helper(
                    relay, manifests, play, user, root, {}, timeout=15
                )

            self.assertIn("needs setup", result.stdout)
            self.assertEqual(len(seen_cmds), 4)
            self.assertEqual([cmd[2] for cmd in seen_cmds[:3]], ["uncharted-1", "uncharted-2", "uncharted-3"])
            self.assertEqual(seen_cmds[3], play)

    def test_contract_helpers_against_fake_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            launcher = root / "fake_launcher.py"
            launcher.write_text(FAKE_LAUNCHER, encoding="utf-8")
            manifests_dir = root / "save-relay-manifests"
            manifests_dir.mkdir()
            env, user = relay_contract.make_relay_env(
                root,
                root / "synthetic-runtime",
                extra_env={"TEST_MANIFESTS_DIR": str(manifests_dir)},
            )
            play = [sys.executable, str(launcher)]

            events, rows, slot = relay_contract.run_stdio_conflict_contract(
                play,
                root,
                user,
                env,
                timeout=15,
                expected_manifests_dir=manifests_dir,
            )
            self.assertEqual(len(events), 2)
            self.assertEqual(events[0]["server"]["detail"], "server chapter")
            self.assertEqual(events[0]["local"]["slot"], "Revision 11")
            self.assertEqual(len(rows), 5)
            self.assertEqual(slot, user / "Save slots/Uncharted 2/Slot 3")

            relay_contract.assert_unanswered_conflicts(
                play,
                root,
                env,
                cases=(
                    *relay_contract.DEFAULT_UNANSWERED_CONFLICT_CASES,
                    (["--relay-prompt", "stdio"], "local" + " " * 30 + "\n"),
                ),
                timeout=15,
            )
            relay_contract.assert_offline_play(play, root, env, timeout=15)


if __name__ == "__main__":
    unittest.main()
