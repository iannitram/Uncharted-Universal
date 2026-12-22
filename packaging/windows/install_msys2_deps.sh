#!/usr/bin/env bash
# Install MSYS2 CLANG64 build dependencies from the shared manifest (Refs #930).
#
# Usage:
#   packaging/windows/install_msys2_deps.sh [--print] [--manifest <path>]
#
# Options:
#   --print            Print resolved package names (one per line) without calling pacman.
#   --manifest <path>  Override the manifest path (default: msys2-deps.txt beside this script).
#   -h, --help         Show this help text.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
MANIFEST="$SCRIPT_DIR/msys2-deps.txt"
PRINT_ONLY=0

usage() {
    cat <<'EOF'
Usage: install_msys2_deps.sh [--print] [--manifest <path>]

Reads the shared MSYS2 CLANG64 package manifest (ignoring blank lines and `#`
comments) and installs the resolved packages with:
  pacman -S --needed --noconfirm <packages...>

Options:
  --print            Print resolved packages one per line without calling pacman.
  --manifest <path>  Read packages from <path> instead of msys2-deps.txt.
  -h, --help         Show this help message.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --print)
            PRINT_ONLY=1
            shift
            ;;
        --manifest)
            if [[ $# -lt 2 || -z "$2" ]]; then
                echo "Error: --manifest requires a non-empty file path." >&2
                exit 2
            fi
            MANIFEST="$2"
            shift 2
            ;;
        --manifest=*)
            MANIFEST="${1#*=}"
            if [[ -z "$MANIFEST" ]]; then
                echo "Error: --manifest requires a non-empty file path." >&2
                exit 2
            fi
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Error: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ ! -f "$MANIFEST" ]]; then
    echo "Error: MSYS2 package manifest not found: $MANIFEST" >&2
    exit 1
fi

PKGS=()
while IFS= read -r line || [[ -n "$line" ]]; do
    # Strip trailing CR for CRLF checkouts on Windows.
    line="${line%$'\r'}"
    # Strip inline or full-line comments.
    line="${line%%#*}"
    # Trim leading and trailing whitespace.
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -z "$line" ]] && continue
    PKGS+=("$line")
done < "$MANIFEST"

if [[ ${#PKGS[@]} -eq 0 ]]; then
    echo "Error: MSYS2 package manifest contains no packages: $MANIFEST" >&2
    exit 1
fi

if [[ "$PRINT_ONLY" -eq 1 ]]; then
    printf '%s\n' "${PKGS[@]}"
    exit 0
fi

exec pacman -S --needed --noconfirm "${PKGS[@]}"
