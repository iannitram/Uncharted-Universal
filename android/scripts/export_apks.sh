#!/usr/bin/env bash
# Teaching guide — What it does: LOCAL ONLY. Copy finished Android APKs to the owner's Dropbox transfer folder.
# How it fits: Called manually by the owner (never CI); mirrors apple/export_ipas.sh.
# What to read next: android/scripts/build_apks.sh and android/scripts/stage_dropbox_game.sh.
# LOCAL ONLY. Copy the finished Android .apk files to the owner's Dropbox transfer folder so devices
# can fetch them. Never run in CI (it refuses when CI or GITHUB_ACTIONS is set) and it is not run
# by the build: the owner runs it.
#
#   android/scripts/export_apks.sh <folder holding the uncharted-u[123]-*.apk files>
#
# The destination folder is created here, only when this script runs.
set -euo pipefail
fail() { echo "error: $*" >&2; exit 1; }
[ -z "${CI:-}" ] && [ -z "${GITHUB_ACTIONS:-}" ] || fail "export_apks.sh is local only and must not run in CI"
[ "$#" -eq 1 ] && [ -d "$1" ] || { echo "usage: android/scripts/export_apks.sh <apk folder>" >&2; exit 2; }
dest=${UU_ANDROID_EXPORT:-$HOME/Dropbox/_transfers/Uncharted-Universal/android}
shopt -s nullglob
all_apks=("$1"/*.apk)
files=("$1"/uncharted-u[123]-*.apk)
[ "${#files[@]}" -gt 0 ] || fail "no uncharted-u1/u2/u3-<version>.apk files in $1"
for candidate in "${all_apks[@]}"; do
    base=$(basename "$candidate")
    case "$base" in
        uncharted-u[123]-*.apk) ;;
        *) fail "unexpected APK filename (expected uncharted-u[123]-*.apk): $base" ;;
    esac
done
mkdir -p "$dest"
for file in "${files[@]}"; do
    base=$(basename "$file")
    cp -f "$file" "$dest/.$base.partial"
    mv -f "$dest/.$base.partial" "$dest/$base"
    echo "copied $base to $dest"
done
