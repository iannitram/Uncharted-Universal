#!/usr/bin/env python3
"""Verify apple/ios/games.json matches crates/core/src/games.rs and relay.rs (#926).

Checks game identity metadata (id, number, name, relay_manifest, bundle_suffix)
against the canonical Rust definitions so the iOS packager cannot drift from core.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

MATCH_ARM_RE = re.compile(r'Game::(U[0-9]+)\s*=>\s*"([^"]+)"')


def _extract_fn_body(source: str, signature: str) -> str:
    start = source.find(signature)
    if start < 0:
        raise ValueError(f"could not find function signature: {signature}")
    brace = source.find("{", start)
    if brace < 0:
        raise ValueError(f"could not find opening brace for: {signature}")
    depth = 0
    for idx in range(brace, len(source)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace : idx + 1]
    raise ValueError(f"unterminated function body for: {signature}")


def _parse_variant_map(source: str, signature: str) -> dict[str, str]:
    body = _extract_fn_body(source, signature)
    return {variant: value for variant, value in MATCH_ARM_RE.findall(body)}


def check_games_json(
    games_json: Path,
    games_rs: Path,
    relay_rs: Path,
) -> list[str]:
    """Return a list of validation error strings (empty when everything matches)."""
    errors: list[str] = []
    data = json.loads(games_json.read_text(encoding="utf-8"))
    games_rs_text = games_rs.read_text(encoding="utf-8")
    relay_rs_text = relay_rs.read_text(encoding="utf-8")

    try:
        key_map = _parse_variant_map(games_rs_text, "pub fn key(self)")
        name_map = _parse_variant_map(games_rs_text, "pub fn name(self)")
        relay_id_map = _parse_variant_map(relay_rs_text, "fn game_id(game: Game)")
    except ValueError as exc:
        return [str(exc)]

    if data.get("format") != 1:
        errors.append(f"format must be 1, got {data.get('format')!r}")
    prefix = data.get("bundle_prefix")
    if not isinstance(prefix, str) or not prefix:
        errors.append(f"bundle_prefix must be a non-empty string, got {prefix!r}")

    games = data.get("games")
    if not isinstance(games, dict):
        return errors + ["games must be a JSON object"]

    expected_variants = sorted(key_map.keys())
    expected_ids = {key_map[v] for v in expected_variants}
    actual_ids = set(games.keys())
    if actual_ids != expected_ids:
        missing = sorted(expected_ids - actual_ids)
        extra = sorted(actual_ids - expected_ids)
        if missing:
            errors.append(f"missing game id(s) in games.json: {', '.join(missing)}")
        if extra:
            errors.append(f"unexpected game id(s) in games.json: {', '.join(extra)}")

    for variant in expected_variants:
        game_id = key_map[variant]
        if game_id not in games:
            continue
        entry = games[game_id]
        if not isinstance(entry, dict):
            errors.append(f"{game_id}: entry must be a JSON object")
            continue

        expected_number = int(variant[1:])
        if entry.get("number") != expected_number:
            errors.append(
                f"{game_id}: number is {entry.get('number')!r}, expected {expected_number}"
            )

        expected_name = name_map.get(variant)
        if expected_name is None:
            errors.append(f"{game_id}: missing name mapping for Game::{variant} in games.rs")
        elif entry.get("name") != expected_name:
            errors.append(
                f"{game_id}: name is {entry.get('name')!r}, expected {expected_name!r}"
            )

        expected_relay = relay_id_map.get(variant)
        if expected_relay is None:
            errors.append(f"{game_id}: missing game_id mapping for Game::{variant} in relay.rs")
        else:
            expected_manifest = f"{expected_relay}.json"
            if entry.get("relay_manifest") != expected_manifest:
                errors.append(
                    f"{game_id}: relay_manifest is {entry.get('relay_manifest')!r}, "
                    f"expected {expected_manifest!r}"
                )

        if entry.get("bundle_suffix") != game_id:
            errors.append(
                f"{game_id}: bundle_suffix is {entry.get('bundle_suffix')!r}, "
                f"expected {game_id!r}"
            )

        app = entry.get("app")
        if not isinstance(app, str) or not app:
            errors.append(f"{game_id}: app must be a non-empty string, got {app!r}")

    return errors


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parent.parent
    if len(argv) == 1:
        games_json = root / "apple/ios/games.json"
        games_rs = root / "crates/core/src/games.rs"
        relay_rs = root / "crates/core/src/relay.rs"
    elif len(argv) == 4:
        games_json, games_rs, relay_rs = (Path(arg) for arg in argv[1:4])
    else:
        print(
            "usage: apple/check_games_json.py [<games.json> <games.rs> <relay.rs>]",
            file=sys.stderr,
        )
        return 2

    errors = check_games_json(games_json, games_rs, relay_rs)
    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"ok: {games_json.name} matches games.rs and relay.rs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
