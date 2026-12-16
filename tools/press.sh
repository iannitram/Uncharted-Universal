#!/usr/bin/env bash
# Teaching guide — What it does: press.sh <tokens> [hold_seconds]
# How it fits: Called by tools/restart.sh, tools/soak.sh; coordinates with standard library / OS primitives.
# What to read next: tools/check_no_game_data.sh and build.sh.
# press.sh <tokens> [hold_seconds]
f=$(dirname -- "$(realpath -- "$0")")/../out/pad
echo "$1" > $f; sleep ${2:-0.3}; : > $f
