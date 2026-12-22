#!/usr/bin/env bash
# Teaching guide — What it does: Linux fork: builds dist/uncharted-linux.tar.gz and the AppImage after `bash build.sh`.
# How it fits: Called by packaging/windows/dll_imports.py, tests/test_linux_system_libraries.py; coordinates with standard library / OS primitives.
# What to read next: packaging/rust_faces.sh and packaging/licence_check.py.
# Linux fork: builds dist/uncharted-linux.tar.gz and the AppImage after `bash build.sh`. The
# AppImage opens uncharted-app, the Rust launcher (roadmap 2.10), with uncharted-universal (the
# command line Steam shortcuts run: `play u1`) and uncharted-run beside it; the three clean
# Steam's LD_PRELOAD out of their own environment (crates/core host_env).
# bin/ holds bb-probe, its GPU library and the libraries a Steam Deck or another distribution may
# lack (bin/lib). Graphics-driver, glibc and libstdc++ libraries come from the system.
# LINUX_BUILD (e.g. 0.3.1-linux.4) is written into the package for the launcher's update check.
set -euo pipefail
cd -- "$(dirname -- "$0")/../.."
ROOT=$PWD
# shellcheck source=packaging/rust_faces.sh
source packaging/rust_faces.sh
[[ -f out/uncharted-run && -f out/bb-probe && -f out/gpu/libbbgpu.so ]] || { echo 'Build first: bash build.sh' >&2; exit 1; }

python=${PYTHON:-python3}

dest=out/stage/uncharted-linux
rm -rf -- out/stage
mkdir -p "$dest/bin/gpu" "$dest/bin/lib" "$dest/licenses" "$dest/share/icons/hicolor/256x256/apps"
for face in "${faces[@]}"; do strip --strip-debug -o "$dest/$face" "$faces_dir/$face"; done
strip --strip-debug -o "$dest/bin/uncharted-run" out/uncharted-run
strip --strip-debug -o "$dest/bin/bb-probe" out/bb-probe
strip --strip-debug -o "$dest/bin/gpu/libbbgpu.so" out/gpu/libbbgpu.so
uncharted_run_dyn=$(readelf -d "$dest/bin/uncharted-run")
grep -Eq '\(NEEDED\).*\[libbbgpu\.so\]' <<<"$uncharted_run_dyn" || {
    echo 'bin/uncharted-run does not link libbbgpu.so: rebuild with bash build.sh' >&2
    exit 1
}
# Linux fork: NVIDIA DLSS (DLAA) when packaging/linux/build_dlss.sh has put the bridge and the
# SDK's DLSS library in out/dlss: next to bb-probe, where vk_dlss.cpp looks for them.
if [[ -f out/dlss/libbbport_dlss.so ]] && compgen -G 'out/dlss/libnvidia-ngx-dlss.so.*' >/dev/null; then
    cp out/dlss/libbbport_dlss.so out/dlss/libnvidia-ngx-dlss*.so.* "$dest/bin/"
    if [[ -f out/dlss/LICENSE-DLSS-SDK.txt ]]; then cp out/dlss/LICENSE-DLSS-SDK.txt "$dest/licenses/"; fi
    echo 'DLSS: bridge and NVIDIA DLSS libraries packaged'
fi
# FSR 4 assets (tools/fetch_fsr4_assets.sh) when present: where vk_fsr4.cpp looks for fsr4_shaders/ by default.
if [[ -d fsr4_shaders ]]; then cp -r fsr4_shaders "$dest/"; echo 'FSR 4: assets packaged'; fi
# shellcheck source=packaging/linux/system_libraries.sh
source packaging/linux/system_libraries.sh
# The Rust faces load only system libraries (Slint opens X11, Wayland, xkbcommon and GL itself;
# fontconfig and udev are linked): foreign_needed checks the libraries each names itself.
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
# Use a heredoc rather than `< <(...)`: build.yml runs inside a minimal chroot without /proc (/dev/fd).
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
# Normalize RPATH/RUNPATH on packaged ELF binaries so neither the tarball nor the AppImage needs
# LD_LIBRARY_PATH (including transitive deps in bin/lib/) and no build-time path leaks (#803).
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
echo "${LINUX_BUILD:-}" > "$dest/LINUX_BUILD"
# A custom build that must never update itself to an official release (NO_UPDATE_CHECK=1).
if [[ ${NO_UPDATE_CHECK:-0} == 1 ]]; then : > "$dest/NO_UPDATE_CHECK"; fi
if [[ -n ${SAVE_RELAY_BIN:-} && -f ${SAVE_RELAY_BIN} ]]; then
    cp "$SAVE_RELAY_BIN" "$dest/save-relay"
    chmod +x "$dest/save-relay"
    cp packaging/linux/components.lock.json "$dest/components.lock.json"
    mkdir -p "$dest/save-relay-manifests"
    cp packaging/save-relay/uncharted-*.json "$dest/save-relay-manifests/"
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
# The other bundled libraries' own copyright files (Debian keeps them per package). FFmpeg is not
# a Debian package here: its texts are in licenses/ffmpeg/ (above). A library whose package has no
# copyright file fails the package step with its name (#302).
if [[ ${#non_ffmpeg_bundled[@]} -gt 0 ]]; then
    "$python" packaging/licence_check.py linux "$dest/licenses" "${non_ffmpeg_bundled[@]}"
fi
# The crates statically linked into the Rust faces.
"$python" packaging/rust_licences.py "$dest/licenses/rust-crates.txt"
bash "$ROOT/tools/check_no_game_data.sh" "$dest"
mkdir -p dist
tar -C out/stage -czf dist/uncharted-linux.tar.gz uncharted-linux
bash "$ROOT/tools/check_no_game_data.sh" dist/uncharted-linux.tar.gz

# The AppImage: the same files in one executable. Saves, settings and generated files go to
# ~/.local/share/uncharted-linux, since the AppImage itself is read-only. AppRun opens
# uncharted-app and hands the command line's commands to uncharted-universal.
appdir=out/stage/Uncharted.AppDir
cp -a "$dest" "$appdir"
cp packaging/linux/AppRun "$appdir/AppRun"
chmod +x "$appdir/AppRun"
cp packaging/linux/uncharted-linux.desktop "$appdir/"
cp crates/core/data/icons/uncharted.png "$appdir/uncharted-linux.png"
cp crates/core/data/icons/uncharted.png "$appdir/.DirIcon"
bash "$ROOT/tools/check_no_game_data.sh" "$appdir"
tool=${APPIMAGETOOL:-out/appimagetool-1.9.1}
if [[ -z ${APPIMAGETOOL:-} && ! -x $tool ]]; then
    curl -fsSL -o "$tool" https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
    chmod +x "$tool"
fi
[[ -x $tool ]] || { echo "AppImage tool is not executable: $tool" >&2; exit 1; }
# Extract-and-run: works without FUSE (containers, CI).
# APPIMAGE_NAME: another file name (a custom build next to the official one).
appimage=dist/${APPIMAGE_NAME:-Uncharted-x86_64.AppImage}
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream "$appdir" "$appimage" >/dev/null
ls -lh dist/uncharted-linux.tar.gz "$appimage"
