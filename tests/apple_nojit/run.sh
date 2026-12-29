#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Build vendored bbcpu + Zydis (apple/vendor/) and the synthetic interpreter harness, then run it (#1016).
# How it fits: Called by tests/apple_metal/run.sh, tools/restart.sh; coordinates with standard library / OS primitives.
# What to read next: docs/code-map.md and build.sh.
#   run.sh host [report.json] [--require-supported]   host interpreter forced (BB_JIT=0 / BB_CPU=interp)
#   run.sh sim  [report.json] [--require-supported]   iOS Simulator arm64, no-JIT build, via simctl spawn
# Sources come from vendored apple/vendor/bbcpu and apple/vendor/zydis by default (overridable via
# BBCPU_DIR and ZYDIS_DIR); no network access is used.
set -eu
REV=3f9b6c1a11d5a443ee2e556a0d1f3aec4a73f0ca
mode=${1:-host}; shift 2>/dev/null || true
if [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then
  out=$1; shift
else
  out=${TMPDIR:-/tmp}/nojit-report.json
fi
d=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$d/../.." && pwd)
mkdir -p "$(dirname "$out")"
out=$(cd "$(dirname "$out")" && pwd)/$(basename "$out")

bb=${UU_BBCPU_DIR:-${BBCPU_DIR:-$repo/apple/vendor/bbcpu}}
zy=${UU_ZYDIS_DIR:-${ZYDIS_DIR:-$repo/apple/vendor/zydis}}
[ -f "$bb/src/cpu/bbcpu.h" ] || { echo "run.sh: missing vendored bbcpu at $bb" >&2; exit 1; }
[ -f "$zy/include/Zydis/Zydis.h" ] || { echo "run.sh: missing vendored zydis at $zy" >&2; exit 1; }

w=$(mktemp -d "${TMPDIR:-/tmp}/nojit-build-$mode.XXXXXX")
trap 'rm -rf "$w"' EXIT

host_os=$(uname -s)
host_arch=$(uname -m)
inc="-I$zy/include -I$zy/dependencies/zycore/include -I$zy/src"
zdef="-DZYDIS_STATIC_BUILD -DZYCORE_STATIC_BUILD"
c_std="-std=c11"
extra_cflags=""
extra_libs=""
run_interp_env=""

if [ "$host_os" = "Darwin" ]; then
  case $mode in
    host)
      sdk=macosx
      if [ "$host_arch" = "x86_64" ]; then
        tgt=x86_64-apple-macos14.0
        tname=x86_64-apple-darwin
        extra_cflags="-DBB_HAVE_BBCPU=1"
        run_interp_env="interp"
      else
        tgt=arm64-apple-macos14.0
        tname=arm64-apple-darwin
      fi
      ;;
    sim)
      sdk=iphonesimulator
      tgt=arm64-apple-ios17.0-simulator
      tname=$tgt
      ;;
    *) echo "usage: run.sh host|sim [report] [--require-supported]" >&2; exit 2 ;;
  esac
  sysroot=$(xcrun --sdk "$sdk" --show-sdk-path)
  CC_CMD="xcrun --sdk $sdk clang -target $tgt -isysroot $sysroot"
else
  case $mode in
    host)
      tname="${host_arch}-$(printf '%s' "$host_os" | tr '[:upper:]' '[:lower:]')"
      CC_CMD=${CC:-cc}
      c_std="-std=gnu11"
      zdef="$zdef -D_GNU_SOURCE"
      extra_cflags="-DBB_HAVE_BBCPU=1"
      extra_libs="-Wl,-z,noexecstack -Wl,--as-needed -latomic -lm -ldl -lpthread"
      run_interp_env="interp"
      ;;
    sim)
      echo "run.sh: sim mode requires macOS with Xcode Simulator" >&2
      exit 2
      ;;
    *) echo "usage: run.sh host|sim [report] [--require-supported]" >&2; exit 2 ;;
  esac
fi

# Compile jobs one at a time (8 GB machine).
n=0
for s in $(find "$zy/src" "$zy/dependencies/zycore/src" -name '*.c' | sort); do
  n=$((n + 1))
  $CC_CMD $c_std -O2 $inc $zdef -c "$s" -o "$w/z${n}_$(basename "$s").o"
done
for s in "$bb"/src/cpu/*.c "$bb"/src/cpu/hostcall.S; do
  $CC_CMD -std=gnu11 -O2 $extra_cflags -Wno-unused-parameter $inc $zdef -c "$s" -o "$w/b_$(basename "$s").o"
done
$CC_CMD $c_std -O2 -Wall -Wextra -Werror -Wno-missing-field-initializers \
  $extra_cflags $zdef -I"$bb/src" -DBBCPU_REVISION="\"$REV\"" -DNOJIT_TARGET="\"$tname\"" \
  "$d/test_nojit.c" "$d/backend_bbcpu.c" "$w"/*.o $extra_libs -o "$w/nojit_test"

case $mode in
  host)
    if [ -n "$run_interp_env" ]; then
      BB_CPU="$run_interp_env" BB_JIT=0 "$w/nojit_test" "$out" "$@"
    else
      BB_JIT=0 "$w/nojit_test" "$out" "$@"
    fi
    ;;
  sim)
    dev=$(xcrun simctl list devices booted | sed -n 's/.*(\([0-9A-F-]\{36\}\)) (Booted).*/\1/p' | head -1)
    booted_here=
    if [ -z "$dev" ]; then
      dev=$(xcrun simctl list devices available | grep 'iPhone' | sed -n 's/.*(\([0-9A-F-]\{36\}\)).*/\1/p' | head -1)
      xcrun simctl boot "$dev"; booted_here=1
    fi
    rc=0
    # The simulator process writes the report inside its own data area; print it to stdout instead.
    xcrun simctl spawn "$dev" "$w/nojit_test" "$@" > "$out" || rc=$?
    [ -z "$booted_here" ] || xcrun simctl shutdown "$dev"
    exit $rc ;;
esac
