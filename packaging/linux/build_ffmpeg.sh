#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Builds the LGPL-2.1 FFmpeg shared libraries the Linux tarball and AppImage ship in bin/lib/ (#896).
# How it fits: Called before build.sh and packaging/linux/package.sh; coordinates with packaging/licence_check.py.
# What to read next: packaging/linux/package.sh and packaging/licence_check.py.
# Builds the LGPL-2.1 FFmpeg shared libraries for Linux releases (#896, paralleling
# packaging/windows/build_ffmpeg.sh and owner ruling 2026-11-26 / #625). Distribution FFmpeg
# packages (such as Debian's) are typically configured with --enable-gpl and --enable-version3
# and pull in external codec libraries, so they cannot ship with this GPL-2.0-only project (#299).
# This builds the pinned official release tarball (verified SHA256) with no GPL, version 3 or
# nonfree parts and --disable-autodetect (no external libraries).
#   bash packaging/linux/build_ffmpeg.sh       (requires make, nasm or yasm, and cc)
# Result: out/ffmpeg-lgpl/lib/lib*.so*, out/ffmpeg-lgpl/lib/pkgconfig/*.pc,
# out/ffmpeg-lgpl/COPYING.LGPLv2.1 and out/ffmpeg-lgpl/SOURCE.txt; build.sh and
# gpu/CMakeLists.txt link against it and package.sh gates every shipped FFmpeg .so with
# packaging/licence_check.py ffmpeg.
set -euo pipefail
cd -- "$(dirname -- "$0")/../.."
version=9.0.2
sha256=8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e
url=https://ffmpeg.org/releases/ffmpeg-$version.tar.xz
cc=${CC:-$(command -v cc || command -v gcc || command -v clang || true)}
cxx=${CXX:-$(command -v c++ || command -v g++ || command -v clang++ || true)}
python=${PYTHON:-python3}
# Only what the avplayer and videodec code in libbbgpu.so uses (gpu/CMakeLists.txt
# pkg_check_modules FFMPEG). --disable-autodetect keeps every external library (libva, x264,
# x265, ...) and its licence out.
config=(--target-os=linux --arch=x86_64 --cc="$cc" --cxx="$cxx"
    --enable-shared --disable-static --disable-programs --disable-doc --disable-debug
    --disable-avdevice --disable-avfilter --disable-network --disable-autodetect --enable-pthreads
    --extra-ldflags='-Wl,-rpath,$ORIGIN')
if ! command -v nasm >/dev/null && ! command -v yasm >/dev/null; then
    echo 'Note: neither nasm nor yasm found; building FFmpeg with --disable-x86asm.' >&2
    config+=(--disable-x86asm)
fi
prefix=$PWD/out/ffmpeg-lgpl
stamp="$version ${config[*]}"
if [[ -f $prefix/SOURCE.txt && $(sed -n 's/^Build: //p' "$prefix/SOURCE.txt") == "$stamp" ]]; then
    echo "FFmpeg $version (LGPL-2.1) already built: $prefix"; exit 0
fi
[[ -n $cc ]] || { echo 'Need a C compiler (cc, gcc, or clang).' >&2; exit 1; }
command -v make >/dev/null || { echo 'Need make to build LGPL-2.1 FFmpeg.' >&2; exit 1; }
work=out/ffmpeg-lgpl-build
rm -rf -- "$work" "$prefix"
mkdir -p "$work" out/component-cache
tarball=out/component-cache/ffmpeg-$version.tar.xz
if [[ ! -f $tarball ]] || ! echo "$sha256  $tarball" | sha256sum -c --status -; then
    curl -fL --retry 3 -o "$tarball.part" "$url"
    echo "$sha256  $tarball.part" | sha256sum -c -
    mv "$tarball.part" "$tarball"
fi
if command -v xz >/dev/null; then
    tar -xJf "$tarball" -C "$work"
else
    "$python" -I -c "import sys, tarfile; tarfile.open(sys.argv[1], 'r:xz').extractall(sys.argv[2])" "$tarball" "$work"
fi
src=$work/ffmpeg-$version
jobs=${BB_JOBS:-$(nproc 2>/dev/null || echo 4)}
(cd "$src" && ./configure --prefix="$prefix" "${config[@]}" && make -j"$jobs" && make install)
# Fail here, not only in package.sh, when the build is not LGPL-2.1.
built_libs=()
while IFS= read -r lib; do
    [[ -n "$lib" ]] && built_libs+=("$lib")
done <<EOF
$(find "$prefix/lib" -maxdepth 1 -type f -name 'lib*.so*' | sort)
EOF
[[ ${#built_libs[@]} -gt 0 ]] || { echo "No FFmpeg shared libraries produced in $prefix/lib" >&2; exit 1; }
"$python" -I packaging/licence_check.py ffmpeg "${built_libs[@]}"
cp "$src/COPYING.LGPLv2.1" "$prefix/COPYING.LGPLv2.1"
cat > "$prefix/SOURCE.txt" <<EOF
FFmpeg $version, built for Uncharted Universal from the unmodified official release source.
Source: $url
SHA256: $sha256
Build: $stamp
EOF
rm -rf -- "$work"
echo "FFmpeg $version (LGPL-2.1) ready: $prefix/lib"
