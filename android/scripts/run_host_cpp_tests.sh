#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Compiles and executes the host-side Android C++ unit tests (#855):
#   - tests/test_android_vulkan_loader.cpp (+ android/driver_loader.cpp)
#   - android/test_save_relay_bridge.cpp (+ android/save_relay_bridge.cpp)
#   - Optional: android/test_save_relay_real.cpp when --real-relay <libsave_relay.a> is supplied
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

CXX="${CXX:-c++}"
DRY_RUN=0
REAL_RELAY_LIB=""
REQUIRE_REAL_RELAY=0

usage() {
    cat <<'EOF'
Usage: run_host_cpp_tests.sh [options]

Options:
  --cxx <compiler>        C++17 compiler to use (default: ${CXX:-c++})
  --real-relay <path>     Path to libsave_relay.a to also build and run android/test_save_relay_real.cpp
  --require-real-relay    Fail instead of skipping if --real-relay is omitted or missing
  --dry-run               Print commands that would be executed without compiling or running
  -h, --help              Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --cxx)
            if [[ $# -lt 2 || -z "${2}" ]]; then
                echo "error: --cxx requires a compiler argument" >&2
                exit 2
            fi
            CXX="$2"
            shift 2
            ;;
        --real-relay)
            if [[ $# -lt 2 || -z "${2}" ]]; then
                echo "error: --real-relay requires a path to libsave_relay.a" >&2
                exit 2
            fi
            REAL_RELAY_LIB="$2"
            shift 2
            ;;
        --require-real-relay)
            REQUIRE_REAL_RELAY=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "error: unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

VULKAN_TEST="${REPO_ROOT}/tests/test_android_vulkan_loader.cpp"
DRIVER_LOADER="${REPO_ROOT}/android/driver_loader.cpp"
RELAY_BRIDGE_TEST="${REPO_ROOT}/android/test_save_relay_bridge.cpp"
RELAY_BRIDGE_SRC="${REPO_ROOT}/android/save_relay_bridge.cpp"
RELAY_REAL_TEST="${REPO_ROOT}/android/test_save_relay_real.cpp"

PLATFORM_LIBS=()
if [[ "$(uname -s)" == "Linux" ]]; then
    PLATFORM_LIBS+=("-ldl")
fi

BUILD_DIR=""
cleanup() {
    if [[ -n "${BUILD_DIR}" && -d "${BUILD_DIR}" ]]; then
        rm -rf "${BUILD_DIR}"
    fi
}
trap cleanup EXIT

run_cmd() {
    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run]'
        for arg in "$@"; do
            printf ' %q' "${arg}"
        done
        printf '\n'
    else
        "$@"
    fi
}

if [[ "${DRY_RUN}" -eq 0 ]]; then
    if ! command -v "${CXX}" >/dev/null 2>&1; then
        echo "error: C++ compiler not found: ${CXX}" >&2
        exit 127
    fi
    BUILD_DIR="$(mktemp -d)"
else
    BUILD_DIR="/tmp/uu-host-cpp-tests-dry-run"
fi

# 1. Android Vulkan driver loader tests
run_cmd "${CXX}" -std=c++17 -O2 -Wall -Wextra \
    -I"${REPO_ROOT}" \
    "${VULKAN_TEST}" "${DRIVER_LOADER}" \
    "${PLATFORM_LIBS[@]+"${PLATFORM_LIBS[@]}"}" \
    -o "${BUILD_DIR}/test_android_vulkan_loader"
run_cmd "${BUILD_DIR}/test_android_vulkan_loader"

# 2. Android Save Relay C bridge unit tests (mocked C ABI)
run_cmd "${CXX}" -std=c++17 -O2 -Wall -Wextra \
    -I"${REPO_ROOT}/android" \
    "${RELAY_BRIDGE_TEST}" "${RELAY_BRIDGE_SRC}" \
    -o "${BUILD_DIR}/test_save_relay_bridge"
run_cmd "${BUILD_DIR}/test_save_relay_bridge"

# 3. Optional real libsave_relay.a integration test
if [[ -n "${REAL_RELAY_LIB}" && -f "${REAL_RELAY_LIB}" ]]; then
    REAL_RELAY_DIR="$(cd "$(dirname "${REAL_RELAY_LIB}")" && pwd)"
    REAL_RELAY_INC="${REAL_RELAY_DIR}"
    if [[ -d "${REAL_RELAY_DIR}/../include" ]]; then
        REAL_RELAY_INC="$(cd "${REAL_RELAY_DIR}/../include" && pwd)"
    fi
    run_cmd "${CXX}" -std=c++17 -O2 -Wall -Wextra -DBB_HAVE_SAVE_RELAY \
        -I"${REPO_ROOT}/android" -I"${REAL_RELAY_INC}" \
        "${RELAY_REAL_TEST}" "${RELAY_BRIDGE_SRC}" "${REAL_RELAY_LIB}" \
        "${PLATFORM_LIBS[@]+"${PLATFORM_LIBS[@]}"}" \
        -o "${BUILD_DIR}/test_save_relay_real"
    run_cmd "${BUILD_DIR}/test_save_relay_real"
elif [[ "${REQUIRE_REAL_RELAY}" -eq 1 ]]; then
    if [[ -z "${REAL_RELAY_LIB}" ]]; then
        echo "error: --require-real-relay set, but --real-relay <libsave_relay.a> was not provided" >&2
    else
        echo "error: --real-relay library not found: ${REAL_RELAY_LIB}" >&2
    fi
    exit 1
else
    if [[ -z "${REAL_RELAY_LIB}" ]]; then
        echo "skip: android/test_save_relay_real.cpp (--real-relay not provided)"
    else
        echo "skip: android/test_save_relay_real.cpp (not found: ${REAL_RELAY_LIB})"
    fi
fi
