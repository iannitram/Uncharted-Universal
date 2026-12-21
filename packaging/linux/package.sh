#!/usr/bin/env bash
# Builds out/stage/uncharted-linux, dist/uncharted-linux.tar.gz, and (with appimagetool)
# the AppImage.
set -euo pipefail
ROOT=$PWD
# shellcheck source=packaging/rust_faces.sh
source packaging/rust_faces.sh
# shellcheck source=packaging/linux/system_libraries.sh
source packaging/linux/system_libraries.sh
python=${PYTHON:-python3}
for f in out/uncharted-run out/bb-probe out/gpu/libbbgpu.so; do
    [[ -f $f ]] || { echo "Missing $f: run bash build.sh first" >&2; exit 1; }
done
dest=out/stage/uncharted-linux
rm -rf -- "$dest"
mkdir -p "$dest/bin/gpu" "$dest/bin/lib" "$dest/licenses" "$dest/share/icons/hicolor/256x256/apps"
for face in "${faces[@]}"; do
    cp "$faces_dir/$face$exe_suffix" "$dest/$face"
done
strip --strip-debug -o "$dest/bin/uncharted-run" out/uncharted-run
strip --strip-debug -o "$dest/bin/bb-probe" out/bb-probe
strip --strip-debug -o "$dest/bin/gpu/libbbgpu.so" out/gpu/libbbgpu.so
for face in "${faces[@]}"; do
    foreign=$(readelf -d "$dest/$face" | foreign_needed)
    [[ -z $foreign ]] || { echo "$face links libraries a player's system may lack: $foreign" >&2; exit 1; }
done
# LGPL-2.1 FFmpeg built from official release source (packaging/linux/build_ffmpeg.sh, #896):
# distro FFmpeg packages are typically built with --enable-gpl/--enable-version3 and cannot ship
# with this GPL-2.0-only project (#299, owner ruling 2026-11-26 / #625).
ffmpeg=out/ffmpeg-lgpl
[[ -f $ffmpeg/SOURCE.txt && -f $ffmpeg/COPYING.LGPLv2.1 ]] ||
    { echo 'Build the LGPL-2.1 FFmpeg libraries first: bash packaging/linux/build_ffmpeg.sh' >&2; exit 1; }
ffmpeg_lib=$ROOT/$ffmpeg/lib
ffmpeg_libs=()
non_ffmpeg_bundled=()
ldd_out=$(LD_LIBRARY_PATH="$ffmpeg_lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ldd out/uncharted-run out/bb-probe out/gpu/libbbgpu.so | awk '/=> \// {print $1, $3}' | sort -u)
while read -r name path; do
    [[ -n "${name:-}" ]] || continue
    # Arch and SteamOS list the loader as /lib64/ld-linux-x86-64.so.2 => ...: match by file name.
    name=$(basename -- "$name")
    # The GPU library is bin/gpu's stripped copy (bb-probe's RUNPATH): an unstripped second
    # copy here, first on LD_LIBRARY_PATH, was the one loaded and added 60 MB to the AppImage.
    [[ $name == libbbgpu.so ]] && continue
    if [[ $name =~ $system ]]; then continue; fi
    cp -L "$path" "$dest/bin/lib/$name"
    if "$python" -I -c "import sys; sys.path.insert(0, 'packaging'); import licence_check; sys.exit(0 if licence_check.is_ffmpeg_library(sys.argv[1]) else 1)" "$name"; then
        [[ $path == "$ffmpeg_lib"/* ]] || {
            echo "FFmpeg library not from the LGPL-2.1 build ($ffmpeg_lib): $path" >&2
            echo 'Rebuild with: bash packaging/linux/build_ffmpeg.sh && bash build.sh' >&2
            exit 1
        }
        ffmpeg_libs+=("$dest/bin/lib/$name")
    else
        non_ffmpeg_bundled+=("$path")
    fi
done <<EOF
$ldd_out
EOF
[[ ${#ffmpeg_libs[@]} -gt 0 ]] || { echo 'bb-probe / libbbgpu.so links no FFmpeg library: check ldd output' >&2; exit 1; }
"$python" -I packaging/licence_check.py ffmpeg "${ffmpeg_libs[@]}" ||
    { echo 'Refusing to package: FFmpeg must be an LGPL-2.1 build (no GPL, version 3 or nonfree parts).' >&2; exit 1; }
uncharted_run_dyn=$(readelf -d "$dest/bin/uncharted-run")
grep -Eq '\(NEEDED\).*\[libbbgpu\.so\]' <<<"$uncharted_run_dyn" ||
    { echo 'bin/uncharted-run does not link libbbgpu.so' >&2; exit 1; }
if command -v patchelf >/dev/null 2>&1; then
    patchelf --set-rpath '$ORIGIN/gpu:$ORIGIN/lib:$ORIGIN' "$dest/bin/uncharted-run" "$dest/bin/bb-probe"
    patchelf --set-rpath '$ORIGIN/../lib:$ORIGIN' "$dest/bin/gpu/libbbgpu.so"
    for lib in "$dest"/bin/lib/*.so*; do
        [[ -f $lib && ! -L $lib ]] || continue
        readelf -h "$lib" >/dev/null 2>&1 || continue
        chmod u+w "$lib"
        patchelf --set-rpath '$ORIGIN' "$lib"
    done
else
    echo 'Note: patchelf not found; keeping link-time $ORIGIN RPATHs on packaged binaries.' >&2
fi
cp LICENSE "$dest/"
cp README.md "$dest/README.md"
cp crates/core/data/icons/uncharted.ico "$dest/uncharted.ico"
cp crates/core/data/icons/uncharted.png "$dest/share/icons/hicolor/256x256/apps/uncharted-linux.png"
if [[ -n ${SAVE_RELAY_BIN:-} && -f ${SAVE_RELAY_BIN} ]]; then
    cp "$SAVE_RELAY_BIN" "$dest/save-relay"
    chmod +x "$dest/save-relay"
else
    "$python" packaging/linux/bundle_relay.py "$dest" out/component-cache
fi
for license in gpu/third_party/httplib/LICENSE:cpp-httplib packaging/save-relay/LICENSE:save-relay; do
    if [[ -f ${license%%:*} ]]; then cp "${license%%:*}" "$dest/licenses/${license##*:}-LICENSE.txt"; fi
done
# FFmpeg (LGPL-2.1): the licence, the notice and where its source is (#896).
mkdir -p "$dest/licenses/ffmpeg"
cp "$ffmpeg/COPYING.LGPLv2.1" "$dest/licenses/ffmpeg/COPYING.LGPLv2.1"
{
    echo 'This package includes FFmpeg (https://ffmpeg.org), licensed under the GNU Lesser General'
    echo 'Public License version 2.1 or later (COPYING.LGPLv2.1 in this folder). FFmpeg is a trademark'
    echo 'of Fabrice Bellard. These shared libraries are built from the unmodified official release'
    echo 'source, without --enable-gpl, --enable-version3 or --enable-nonfree and without external'
    echo 'libraries:'
    printf '  %s\n' "${ffmpeg_libs[@]##*/}"
    echo
    sed 's/^/  /' "$ffmpeg/SOURCE.txt"
    echo
    echo 'Source offer: the complete corresponding source of this FFmpeg build is the tarball above,'
    echo 'also kept with this project'"'"'s build script (packaging/linux/build_ffmpeg.sh, which holds'
    echo 'the exact configure line) at https://github.com/iannitram/Uncharted-Universal. For three years'
    echo 'from the date you received this package you may also ask for a copy of that source through'
    echo 'https://github.com/iannitram/Uncharted-Universal/issues. You may replace these shared'
    echo 'libraries with your own build of the same FFmpeg version (same SONAMEs).'
} > "$dest/licenses/ffmpeg/FFmpeg-NOTICE.txt"
if [[ ${#non_ffmpeg_bundled[@]} -gt 0 ]]; then
    "$python" packaging/licence_check.py linux "$dest/licenses" "${non_ffmpeg_bundled[@]}"
fi
"$python" packaging/rust_licences.py "$dest/licenses/rust-crates.txt"
bash "$ROOT/tools/check_no_game_data.sh" "$dest"
mkdir -p dist
tar -C out/stage -czf dist/uncharted-linux.tar.gz uncharted-linux
bash "$ROOT/tools/check_no_game_data.sh" dist/uncharted-linux.tar.gz
if command -v appimagetool >/dev/null 2>&1; then
    appdir=out/stage/uncharted-linux.AppDir
    rm -rf -- "$appdir"
    cp -a "$dest" "$appdir"
    cp packaging/linux/AppRun "$appdir/AppRun"
    cp packaging/linux/uncharted-linux.desktop "$appdir/uncharted-linux.desktop"
    cp "$dest/share/icons/hicolor/256x256/apps/uncharted-linux.png" "$appdir/uncharted-linux.png"
    bash "$ROOT/tools/check_no_game_data.sh" "$appdir"
    ARCH=x86_64 appimagetool "$appdir" "dist/${APPIMAGE_NAME:-Uncharted-Universal-x86_64.AppImage}"
fi
