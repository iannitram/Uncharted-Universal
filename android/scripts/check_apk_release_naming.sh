#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Validate canonical Android release APK filenames and optional SHA-256 sidecars (#854).
# Strictly bash 3.2 compatible (no mapfile/readarray).
set -euo pipefail

APK_NAME_REGEX='^uncharted-(u1|u2|u3)-[0-9A-Za-z._-]+\.apk$'
SHA256_PREFIX_REGEX='^[0-9a-fA-F]{64}([[:space:]]|$)'

REQUIRE_SHA256=0

usage() {
    cat <<'EOF'
Usage: check_apk_release_naming.sh [--require-sha256] <apk-or-dir> [<apk-or-dir> ...]

Validates that every APK matches:
  ^uncharted-(u1|u2|u3)-[0-9A-Za-z._-]+\.apk$

Options:
  --require-sha256  Require a companion <apk>.sha256 file with a 64-hex-char SHA-256 prefix
  -h, --help        Show this help message

Exit codes:
  0  All discovered APK files passed validation
  1  Naming or SHA-256 checksum validation failure
  2  Usage error or no APK inputs found
EOF
}

INPUTS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --require-sha256)
            REQUIRE_SHA256=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            while [[ $# -gt 0 ]]; do
                INPUTS+=("$1")
                shift
            done
            ;;
        -*)
            echo "error: unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            INPUTS+=("$1")
            shift
            ;;
    esac
done

if [[ ${#INPUTS[@]} -eq 0 ]]; then
    echo "error: at least one APK path or directory is required" >&2
    usage >&2
    exit 2
fi

APKS=()
for target in "${INPUTS[@]}"; do
    if [[ -d "$target" ]]; then
        found_in_dir=0
        for entry in "$target"/*.apk; do
            if [[ -f "$entry" ]]; then
                APKS+=("$entry")
                found_in_dir=1
            fi
        done
        if [[ $found_in_dir -eq 0 ]]; then
            echo "error: no .apk files found in directory: $target" >&2
            exit 2
        fi
    elif [[ -f "$target" ]]; then
        APKS+=("$target")
    else
        echo "error: path does not exist or is not a file/directory: $target" >&2
        exit 2
    fi
done

if [[ ${#APKS[@]} -eq 0 ]]; then
    echo "error: no APK inputs to validate" >&2
    exit 2
fi

FAILURES=0
for apk in "${APKS[@]}"; do
    base="$(basename "$apk")"
    if [[ ! "$base" =~ $APK_NAME_REGEX ]]; then
        echo "FAIL naming: $base (expected ^uncharted-(u1|u2|u3)-[0-9A-Za-z._-]+\\.apk\$)" >&2
        FAILURES=$((FAILURES + 1))
        continue
    fi

    if [[ $REQUIRE_SHA256 -eq 1 ]]; then
        sha_file="${apk}.sha256"
        if [[ ! -f "$sha_file" ]]; then
            echo "FAIL sha256: missing companion checksum file: $sha_file" >&2
            FAILURES=$((FAILURES + 1))
            continue
        fi
        first_line=""
        IFS= read -r first_line < "$sha_file" || true
        first_line="${first_line%$'\r'}"
        if [[ ! "$first_line" =~ $SHA256_PREFIX_REGEX ]]; then
            echo "FAIL sha256: invalid 64-hex-char SHA-256 prefix in: $sha_file" >&2
            FAILURES=$((FAILURES + 1))
            continue
        fi
    fi

    echo "OK: $base"
done

if [[ $FAILURES -ne 0 ]]; then
    echo "error: ${FAILURES} APK validation failure(s)" >&2
    exit 1
fi

exit 0
