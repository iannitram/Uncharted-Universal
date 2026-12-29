#!/usr/bin/env bash
# Teaching guide — What it does: Stage 7.03 (#524): Build and verify three per-game thin Android APKs (U1, U2, U3) using NDK r30 and Android SDK 35...
# How it fits: Called by .github/workflows/build.yml; coordinates with standard library / OS primitives.
# What to read next: android/scripts/build_dependencies.sh and crates/runtime/src/android_fex.rs.
# Stage 7.03 (#524): Build and verify three per-game thin Android APKs (U1, U2, U3)
# using NDK r30 and Android SDK 35 (aapt2 + zipalign + apksigner) with zero bundled game assets (M9).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

OUT_DIR="${OUT_DIR:-/tmp/uncharted-android-apks}"
WORK="${WORK:-/tmp/uncharted-android-apks-work}"
GAMES_CSV="u1,u2,u3"
PROFILE="release"
TURNIP_SO="${TURNIP_SO:-}"
SELF_TEST=0
NDK="${NDK:-$HOME/Android/android-ndk-r30}"
SDK="${SDK:-$HOME/Android/sdk}"
BUILD_TOOLS="${BUILD_TOOLS:-$SDK/build-tools/35.0.1}"
ANDROID_JAR="${ANDROID_JAR:-$SDK/platforms/android-35/android.jar}"

usage() {
    cat <<'EOF'
Usage: build_apks.sh [options]

Options:
  --out-dir <dir>    Output directory for signed APKs (default: /tmp/uncharted-android-apks)
  --work <dir>       Scratch build directory outside repo (default: /tmp/uncharted-android-apks-work)
  --games <list>     Comma-separated subset of u1,u2,u3 (default: u1,u2,u3)
  --profile <mode>   Cargo profile: release or debug (default: release)
  --turnip-so <path> Path to AArch64 libvulkan_freedreno.so (or set TURNIP_SO)
  --self-test        Verify Turnip staging and fail-closed APK packaging without NDK/SDK
  -h, --help         Show this help
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out-dir) [[ $# -ge 2 ]] || { echo "Missing value for $1" >&2; exit 2; }; OUT_DIR="$2"; shift 2 ;;
        --work) [[ $# -ge 2 ]] || { echo "Missing value for $1" >&2; exit 2; }; WORK="$2"; shift 2 ;;
        --games) [[ $# -ge 2 ]] || { echo "Missing value for $1" >&2; exit 2; }; GAMES_CSV="$2"; shift 2 ;;
        --profile) [[ $# -ge 2 ]] || { echo "Missing value for $1" >&2; exit 2; }; PROFILE="$2"; shift 2 ;;
        --turnip-so) [[ $# -ge 2 ]] || { echo "Missing value for $1" >&2; exit 2; }; TURNIP_SO="$2"; shift 2 ;;
        --self-test) SELF_TEST=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

resolve_turnip_so() {
    if [[ -n "$TURNIP_SO" ]]; then
        if [[ ! -f "$TURNIP_SO" || ! -r "$TURNIP_SO" ]]; then
            echo "Fail-closed: --turnip-so / TURNIP_SO does not exist or is unreadable: $TURNIP_SO" >&2
            return 1
        fi
        printf '%s\n' "$TURNIP_SO"
        return 0
    fi

    local -a search_candidates=()
    if [[ -n "${TURNIP_SEARCH_PATHS:-}" ]]; then
        IFS=':' read -ra search_candidates <<<"$TURNIP_SEARCH_PATHS"
    else
        search_candidates=(
            "/tmp/uncharted-android-work-207/dist/libvulkan_freedreno.so"
            "/tmp/uncharted-android-work/dist/libvulkan_freedreno.so"
            "$WORK/dist/libvulkan_freedreno.so"
            "$WORK/build/mesa/src/freedreno/vulkan/libvulkan_freedreno.so"
        )
    fi

    local candidate
    for candidate in "${search_candidates[@]}"; do
        if [[ -n "$candidate" && -f "$candidate" && -r "$candidate" ]]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done

    echo "Fail-closed: missing Turnip Vulkan driver (libvulkan_freedreno.so)." >&2
    echo "Run android/scripts/build_dependencies.sh first, or pass --turnip-so <path> / TURNIP_SO=<path>." >&2
    return 1
}

verify_turnip_elf_aarch64() {
    local so_path="$1"
    python3 - "$so_path" <<'PY'
import struct, sys

so_path = sys.argv[1]
try:
    with open(so_path, "rb") as f:
        hdr = f.read(20)
except OSError as exc:
    raise SystemExit(f"Fail-closed: unreadable Turnip driver {so_path}: {exc}")

if len(hdr) < 20 or hdr[:4] != b"\x7fELF":
    raise SystemExit(f"Fail-closed: Turnip driver is not an ELF binary: {so_path}")
ei_class, ei_data = hdr[4], hdr[5]
if ei_class != 2 or ei_data != 1:
    raise SystemExit(
        f"Fail-closed: Turnip driver must be 64-bit little-endian ELF (got class={ei_class}, data={ei_data}): {so_path}"
    )
e_type, e_machine = struct.unpack("<HH", hdr[16:20])
if e_type != 3 or e_machine != 183:
    raise SystemExit(
        f"Fail-closed: Turnip driver must be an AArch64 shared library (e_type=3, e_machine=183/0xb7; got e_type={e_type}, e_machine={e_machine}): {so_path}"
    )
PY
}

stage_turnip_so() {
    local src_so="$1"
    local stage_lib_dir="$2"
    if [[ -z "$src_so" || ! -f "$src_so" || ! -r "$src_so" ]]; then
        echo "Fail-closed: cannot stage missing Turnip driver: $src_so" >&2
        return 1
    fi
    verify_turnip_elf_aarch64 "$src_so"
    mkdir -p "$stage_lib_dir"
    cp "$src_so" "$stage_lib_dir/libvulkan_freedreno.so"
    if [[ -n "${LLVM_STRIP:-}" && -x "$LLVM_STRIP" ]]; then
        "$LLVM_STRIP" --strip-unneeded "$stage_lib_dir/libvulkan_freedreno.so"
    fi
}

verify_apk_zip_entries() {
    local apk_path="$1"
    python3 - "$apk_path" <<'PY'
import struct, sys, zipfile

apk_path = sys.argv[1]
forbidden_exts = (
    ".psarc", ".pak", ".bin", ".elf", ".self", ".prx", ".sprx",
    ".dds", ".gnf", ".png", ".jpg", ".jpeg", ".webp", ".bmp",
    ".mp4", ".bik", ".bk2", ".at9", ".wem", ".bnk", ".pkg", ".iso",
)
forbidden_parts = ("game/", "usrdir/", "tnd_", "artwork/", "assets/game", "sce_sys/")

with zipfile.ZipFile(apk_path, "r") as zf:
    names = zf.namelist()
    if "lib/arm64-v8a/libuncharted_android_apk.so" not in names:
        raise SystemExit(f"Missing lib/arm64-v8a/libuncharted_android_apk.so in {apk_path}")
    if "lib/arm64-v8a/libvulkan_freedreno.so" not in names:
        raise SystemExit(f"Fail-closed: missing Turnip driver lib/arm64-v8a/libvulkan_freedreno.so in {apk_path}")
    with zf.open("lib/arm64-v8a/libvulkan_freedreno.so", "r") as tf:
        hdr = tf.read(20)
    if len(hdr) < 20 or hdr[:4] != b"\x7fELF" or hdr[4] != 2 or hdr[5] != 1:
        raise SystemExit(f"Fail-closed: packaged libvulkan_freedreno.so is not a 64-bit LE ELF in {apk_path}")
    e_type, e_machine = struct.unpack("<HH", hdr[16:20])
    if e_type != 3 or e_machine != 183:
        raise SystemExit(
            f"Fail-closed: packaged libvulkan_freedreno.so is not an AArch64 shared library (e_type={e_type}, e_machine={e_machine}) in {apk_path}"
        )
    if "classes.dex" not in names:
        raise SystemExit(f"Missing classes.dex in {apk_path}")
    for name in names:
        low = name.lower()
        if low.endswith(forbidden_exts) or any(part in low for part in forbidden_parts):
            raise SystemExit(f"M9 violation: forbidden game/artwork entry {name} in {apk_path}")
print(f"M9/7.03 + Turnip verified clean ({len(names)} entries): {apk_path}")
PY
}

run_self_test() {
    if ! command -v python3 >/dev/null 2>&1; then
        echo "Missing required host tool for --self-test: python3" >&2
        exit 2
    fi
    local tmp_dir
    tmp_dir="$(mktemp -d /tmp/uncharted-build-apks-selftest.XXXXXX)"
    trap "rm -rf -- $(printf '%q' "$tmp_dir")" RETURN EXIT

    # 1. Missing explicit TURNIP_SO must fail closed.
    if (TURNIP_SO="$tmp_dir/does-not-exist.so" resolve_turnip_so >/dev/null 2>&1); then
        echo "self-test failed: missing explicit TURNIP_SO did not fail closed" >&2
        return 1
    fi

    # 2. Unset TURNIP_SO with no default staged Turnip must fail closed.
    if (TURNIP_SO="" TURNIP_SEARCH_PATHS="$tmp_dir/a.so:$tmp_dir/b.so" resolve_turnip_so >/dev/null 2>&1); then
        echo "self-test failed: missing default TURNIP_SO did not fail closed" >&2
        return 1
    fi

    # 3. Non-ELF and non-AArch64 ELF Turnip binaries must fail closed.
    local fake_turnip="$tmp_dir/dist/libvulkan_freedreno.so"
    local bad_non_elf="$tmp_dir/dist/not_elf.so"
    local bad_x86_elf="$tmp_dir/dist/x86_64.so"
    mkdir -p "$tmp_dir/dist" "$tmp_dir/stage/lib/arm64-v8a"
    python3 - "$fake_turnip" "$bad_non_elf" "$bad_x86_elf" <<'PY'
import struct, sys

def make_elf64_le(e_type: int, e_machine: int) -> bytes:
    e_ident = b"\x7fELF" + bytes([2, 1, 1]) + b"\x00" * 9
    return e_ident + struct.pack("<HHIQQQIHHHHHH", e_type, e_machine, 1, 0, 0, 0, 0, 64, 0, 0, 0, 0, 0)

with open(sys.argv[1], "wb") as f:
    f.write(make_elf64_le(3, 183))  # ET_DYN, EM_AARCH64 (0xb7)
with open(sys.argv[2], "wb") as f:
    f.write(b"NOT_AN_ELF_DRIVER_BINARY")
with open(sys.argv[3], "wb") as f:
    f.write(make_elf64_le(3, 62))   # ET_DYN, EM_X86_64
PY
    if verify_turnip_elf_aarch64 "$bad_non_elf" >/dev/null 2>&1; then
        echo "self-test failed: non-ELF Turnip binary was accepted" >&2
        return 1
    fi
    if verify_turnip_elf_aarch64 "$bad_x86_elf" >/dev/null 2>&1; then
        echo "self-test failed: x86_64 ELF Turnip binary was accepted" >&2
        return 1
    fi

    # 4. Valid AArch64 ELF TURNIP_SO resolves and stages into lib/arm64-v8a/libvulkan_freedreno.so.
    local resolved
    resolved="$(TURNIP_SO="$fake_turnip" resolve_turnip_so)"
    if [[ "$resolved" != "$fake_turnip" ]]; then
        echo "self-test failed: unexpected resolved path '$resolved'" >&2
        return 1
    fi
    LLVM_STRIP="" stage_turnip_so "$resolved" "$tmp_dir/stage/lib/arm64-v8a"
    if [[ ! -f "$tmp_dir/stage/lib/arm64-v8a/libvulkan_freedreno.so" ]]; then
        echo "self-test failed: libvulkan_freedreno.so was not staged" >&2
        return 1
    fi

    # 5. APK missing libvulkan_freedreno.so must fail closed.
    printf 'SYNTHETIC_APK_SO' >"$tmp_dir/stage/lib/arm64-v8a/libuncharted_android_apk.so"
    printf 'SYNTHETIC_DEX' >"$tmp_dir/classes.dex"
    python3 - "$tmp_dir/missing_turnip.apk" "$tmp_dir/stage/lib/arm64-v8a/libuncharted_android_apk.so" "$tmp_dir/classes.dex" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w") as zf:
    zf.write(sys.argv[2], "lib/arm64-v8a/libuncharted_android_apk.so")
    zf.write(sys.argv[3], "classes.dex")
PY
    if verify_apk_zip_entries "$tmp_dir/missing_turnip.apk" >/dev/null 2>&1; then
        echo "self-test failed: APK missing libvulkan_freedreno.so was accepted" >&2
        return 1
    fi

    # 6. APK containing non-AArch64 libvulkan_freedreno.so must fail closed.
    python3 - "$tmp_dir/wrong_arch_turnip.apk" "$tmp_dir/stage/lib/arm64-v8a/libuncharted_android_apk.so" "$bad_x86_elf" "$tmp_dir/classes.dex" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w") as zf:
    zf.write(sys.argv[2], "lib/arm64-v8a/libuncharted_android_apk.so")
    zf.write(sys.argv[3], "lib/arm64-v8a/libvulkan_freedreno.so")
    zf.write(sys.argv[4], "classes.dex")
PY
    if verify_apk_zip_entries "$tmp_dir/wrong_arch_turnip.apk" >/dev/null 2>&1; then
        echo "self-test failed: APK with x86_64 libvulkan_freedreno.so was accepted" >&2
        return 1
    fi

    # 7. APK with AArch64 libvulkan_freedreno.so + libuncharted_android_apk.so + classes.dex passes.
    python3 - "$tmp_dir/valid.apk" "$tmp_dir/stage/lib/arm64-v8a" "$tmp_dir/classes.dex" <<'PY'
import os, sys, zipfile
apk_path, lib_dir, dex_path = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(apk_path, "w") as zf:
    zf.write(dex_path, "classes.dex")
    for fn in sorted(os.listdir(lib_dir)):
        if fn.endswith(".so"):
            zf.write(os.path.join(lib_dir, fn), f"lib/arm64-v8a/{fn}")
PY
    verify_apk_zip_entries "$tmp_dir/valid.apk"

    # 8. APK containing forbidden M9 game asset must fail closed.
    python3 - "$tmp_dir/m9_bad.apk" "$tmp_dir/valid.apk" <<'PY'
import shutil, sys, zipfile
shutil.copyfile(sys.argv[2], sys.argv[1])
with zipfile.ZipFile(sys.argv[1], "a") as zf:
    zf.writestr("assets/game/eboot.bin", b"forbidden")
PY
    if verify_apk_zip_entries "$tmp_dir/m9_bad.apk" >/dev/null 2>&1; then
        echo "self-test failed: M9 forbidden entry was accepted" >&2
        return 1
    fi

    echo "build_apks.sh --self-test PASSED (Turnip resolution, AArch64 ELF check, staging, fail-closed checks)"
}

if [[ "$SELF_TEST" -eq 1 ]]; then
    run_self_test
    exit 0
fi

export PATH="$HOME/.cargo/bin:$PATH"

for req in cargo rustc python3 keytool; do
    if ! command -v "$req" >/dev/null 2>&1; then
        echo "Missing required host tool: $req" >&2
        exit 2
    fi
done

CLANGXX="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android33-clang++"
CLANG="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android33-clang"
LLVM_AR="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-ar"
LLVM_STRIP="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip"
GLUE_DIR="$NDK/sources/android/native_app_glue"
LIBCXX_SHARED="$NDK/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so"
AAPT2="$BUILD_TOOLS/aapt2"
ZIPALIGN="$BUILD_TOOLS/zipalign"
APKSIGNER="$BUILD_TOOLS/apksigner"

for path_req in "$CLANGXX" "$CLANG" "$GLUE_DIR/android_native_app_glue.c" "$ANDROID_JAR" "$AAPT2" "$ZIPALIGN" "$APKSIGNER"; do
    if [[ ! -e "$path_req" ]]; then
        echo "Missing required Android NDK/SDK artifact: $path_req" >&2
        exit 2
    fi
done

export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="${CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER:-$CLANG}"
export CC_aarch64_linux_android="${CC_aarch64_linux_android:-$CLANG}"
export CXX_aarch64_linux_android="${CXX_aarch64_linux_android:-$CLANGXX}"
if [[ -x "$LLVM_AR" ]]; then
    export AR_aarch64_linux_android="${AR_aarch64_linux_android:-$LLVM_AR}"
fi

mkdir -p "$OUT_DIR" "$WORK/obj" "$WORK/stage"

# Fail closed before compiling if packaged Turnip (libvulkan_freedreno.so) is unavailable or not AArch64 ELF.
TURNIP_SO="$(resolve_turnip_so)"
verify_turnip_elf_aarch64 "$TURNIP_SO"
echo "== Packaging Turnip Vulkan driver: $TURNIP_SO"

# Locate or build libadrenotools for android/driver_loader.cpp.
ADRENOTOOLS_INC="${ADRENOTOOLS_INC:-}"
ADRENOTOOLS_LIB="${ADRENOTOOLS_LIB:-}"
LINKERNSBYPASS_LIB="${LINKERNSBYPASS_LIB:-}"

if [[ -z "$ADRENOTOOLS_INC" || -z "$ADRENOTOOLS_LIB" ]]; then
    for candidate_work in /tmp/uncharted-android-work-207 /tmp/uncharted-android-work "$WORK"; do
        if [[ -f "$candidate_work/src/libadrenotools/include/adrenotools/driver.h" && \
              -f "$candidate_work/build/adrenotools/libadrenotools.a" ]]; then
            ADRENOTOOLS_INC="$candidate_work/src/libadrenotools/include"
            ADRENOTOOLS_LIB="$candidate_work/build/adrenotools/libadrenotools.a"
            if [[ -f "$candidate_work/build/adrenotools/lib/linkernsbypass/liblinkernsbypass.a" ]]; then
                LINKERNSBYPASS_LIB="$candidate_work/build/adrenotools/lib/linkernsbypass/liblinkernsbypass.a"
            fi
            break
        fi
    done
fi

if [[ -z "$ADRENOTOOLS_INC" || -z "$ADRENOTOOLS_LIB" ]]; then
    echo "== Building pinned libadrenotools into $WORK"
    readarray -t ADRENO_META < <(python3 - "$REPO_ROOT/android/components.lock.json" <<'PY'
import json, sys
lock = json.load(open(sys.argv[1]))
comp = next(c for c in lock["components"] if c["name"] == "libadrenotools")
print(comp["url"])
print(comp["revision"])
PY
)
    ADRENO_URL="${ADRENO_META[0]}"
    ADRENO_REV="${ADRENO_META[1]}"
    ADRENO_SRC="$WORK/src/libadrenotools"
    ADRENO_BLD="$WORK/build/adrenotools"
    if [[ ! -d "$ADRENO_SRC/.git" ]]; then
        mkdir -p "$WORK/src"
        git clone --filter=blob:none "$ADRENO_URL" "$ADRENO_SRC"
    fi
    git -C "$ADRENO_SRC" checkout --force "$ADRENO_REV"
    git -C "$ADRENO_SRC" submodule update --init --depth 1
    cmake -S "$ADRENO_SRC" -B "$ADRENO_BLD" -G Ninja \
        -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" \
        -DANDROID_ABI=arm64-v8a \
        -DANDROID_PLATFORM=android-33 \
        -DANDROID_STL=c++_shared \
        -DCMAKE_BUILD_TYPE=Release
    cmake --build "$ADRENO_BLD"
    ADRENOTOOLS_INC="$ADRENO_SRC/include"
    ADRENOTOOLS_LIB="$ADRENO_BLD/libadrenotools.a"
    LINKERNSBYPASS_LIB="$ADRENO_BLD/lib/linkernsbypass/liblinkernsbypass.a"
fi

# Shared Hangar release keystore lookup (Universal-Lib 3c544c43):
# UNCHARTED_ANDROID_KEYSTORE -> $XDG_CONFIG_HOME/craft-launcher/keys/android-release.keystore -> APK_KEYSTORE -> persistent config keystore.
HANGAR_KEYSTORE="${XDG_CONFIG_HOME:-$HOME/.config}/craft-launcher/keys/android-release.keystore"
if [[ -n "${UNCHARTED_ANDROID_KEYSTORE:-}" ]]; then
    KEYSTORE="$UNCHARTED_ANDROID_KEYSTORE"
elif [[ -f "$HANGAR_KEYSTORE" ]]; then
    KEYSTORE="$HANGAR_KEYSTORE"
else
    KEYSTORE="${APK_KEYSTORE:-$HOME/.android/uncharted-universal-debug.keystore}"
fi
KEYSTORE_PASS="${UNCHARTED_ANDROID_KEYSTORE_PASS:-${APK_KEYSTORE_PASS:-android}}"
KEY_ALIAS="${UNCHARTED_ANDROID_KEY_ALIAS:-${APK_KEY_ALIAS:-androiddebugkey}}"

if [[ ! -f "$KEYSTORE" ]]; then
    mkdir -p "$(dirname "$KEYSTORE")"
    keytool -genkeypair -v \
        -keystore "$KEYSTORE" \
        -storepass "$KEYSTORE_PASS" \
        -alias "$KEY_ALIAS" \
        -keypass "$KEYSTORE_PASS" \
        -keyalg RSA -keysize 2048 -validity 10000 \
        -dname "CN=Uncharted Universal Debug,O=UnchartedUniversal,C=US" >/dev/null 2>&1
fi

CARGO_PROFILE_FLAGS=()
CARGO_TARGET_SUBDIR="debug"
if [[ "$PROFILE" == "release" ]]; then
    CARGO_PROFILE_FLAGS+=(--release)
    CARGO_TARGET_SUBDIR="release"
fi

echo "== Building uncharted_runtime ($PROFILE, aarch64-linux-android)"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$WORK/cargo-target}"
cargo build --manifest-path "$REPO_ROOT/Cargo.toml" \
    -p uncharted_runtime --lib --target aarch64-linux-android "${CARGO_PROFILE_FLAGS[@]}"
RUNTIME_LIB="$CARGO_TARGET_DIR/aarch64-linux-android/$CARGO_TARGET_SUBDIR/libuncharted_runtime.a"

echo "== Compiling NDK r30 native glue and C++ bridges"
"$CLANG" -c -fPIC -O2 -DANDROID -DANativeActivity_onCreate=glue_ANativeActivity_onCreate -I"$GLUE_DIR" \
    "$GLUE_DIR/android_native_app_glue.c" \
    -o "$WORK/obj/android_native_app_glue.o"

"$CLANG" -c -fPIC -O2 -DANDROID -I"$REPO_ROOT/android/apk/native" \
    "$REPO_ROOT/android/apk/native/save_relay_jni.c" \
    -o "$WORK/obj/save_relay_jni.o"

SAVE_RELAY_LIB="${SAVE_RELAY_LIB:-}"
SAVE_RELAY_SOURCE_DIR="${SAVE_RELAY_SOURCE_DIR:-}"
if [[ -z "$SAVE_RELAY_LIB" ]]; then
    if [[ -n "$SAVE_RELAY_SOURCE_DIR" && -f "$SAVE_RELAY_SOURCE_DIR/target/aarch64-linux-android/release/libsave_relay.a" ]]; then
        SAVE_RELAY_LIB="$SAVE_RELAY_SOURCE_DIR/target/aarch64-linux-android/release/libsave_relay.a"
    else
        SAVE_RELAY_LIB="$WORK/libsave_relay.a"
    fi
fi
if [[ ! -f "$SAVE_RELAY_LIB" ]]; then
    echo "== Resolving libsave_relay.a from components.lock.json or upstream source"
    NEED_SOURCE_BUILD=0
    if [[ "${SAVE_RELAY_FROM_SOURCE:-0}" == "1" ]]; then
        NEED_SOURCE_BUILD=1
    else
        rc=0
        python3 -I "$REPO_ROOT/packaging/save_relay_common.py" fetch-android-lib \
            "$REPO_ROOT/android/components.lock.json" "$SAVE_RELAY_LIB" || rc=$?
        if [[ "$rc" -eq 2 ]]; then
            NEED_SOURCE_BUILD=1
        elif [[ "$rc" -ne 0 ]]; then
            exit "$rc"
        fi
    fi

    if [[ "$NEED_SOURCE_BUILD" == "1" ]]; then
        readarray -t SR_META < <(python3 -I "$REPO_ROOT/packaging/save_relay_common.py" source-meta \
            "$REPO_ROOT/android/components.lock.json" "$REPO_ROOT/packaging/save-relay/upstream.json")
        SR_REPO="${SR_META[0]}"
        SR_COMMIT="${SR_META[1]}"
        SR_SRC="${SAVE_RELAY_SOURCE_DIR:-$WORK/save-relay-src}"
        if [[ -z "$SAVE_RELAY_SOURCE_DIR" ]]; then
            if [[ ! -d "$SR_SRC/.git" ]]; then
                git clone --filter=blob:none --no-checkout -- "$SR_REPO" "$SR_SRC"
            fi
            if ! git -C "$SR_SRC" cat-file -e "${SR_COMMIT}^{commit}" 2>/dev/null; then
                git -C "$SR_SRC" fetch --depth=1 origin -- "$SR_COMMIT"
            fi
            git -C "$SR_SRC" checkout --force "$SR_COMMIT"
        fi
        echo "== Building libsave_relay.a from $SR_SRC ($SR_COMMIT) for aarch64-linux-android"
        cargo build --manifest-path "$SR_SRC/Cargo.toml"             --release --lib --no-default-features --features ffi             --target aarch64-linux-android
        BUILT_SR="${CARGO_TARGET_DIR:-$SR_SRC/target}/aarch64-linux-android/release/libsave_relay.a"
        mkdir -p "$(dirname "$SAVE_RELAY_LIB")"
        cp "$BUILT_SR" "$SAVE_RELAY_LIB"
    fi
fi

echo "== Compiling Android Java UI and Save Relay bindings -> classes.dex"
rm -rf "$WORK/classes" "$WORK/dex"
mkdir -p "$WORK/classes" "$WORK/dex"
JAVA_FILES=()
while IFS= read -r -d '' jf; do
    JAVA_FILES+=("$jf")
done < <(find "$REPO_ROOT/android/apk/java" -name "*.java" -print0)
javac -nowarn -Xlint:-options -source 8 -target 8 \
    -bootclasspath "$ANDROID_JAR" \
    -classpath "$BUILD_TOOLS/core-lambda-stubs.jar" \
    -d "$WORK/classes" \
    "${JAVA_FILES[@]}"
CLASS_FILES=()
while IFS= read -r -d '' cf; do
    CLASS_FILES+=("$cf")
done < <(find "$WORK/classes" -name "*.class" -print0)
"$BUILD_TOOLS/d8" --release --min-api 33 --lib "$ANDROID_JAR" --output "$WORK/dex" "${CLASS_FILES[@]}"

"$CLANGXX" -std=c++20 -c -fPIC -O2 -Wall -Wextra -Werror \
    -I"$REPO_ROOT" \
    "$REPO_ROOT/android/fex_bridge.cpp" \
    -o "$WORK/obj/fex_bridge.o"

"$CLANGXX" -std=c++20 -c -fPIC -O2 -Wall -Wextra -Werror \
    -I"$REPO_ROOT" -I"$ADRENOTOOLS_INC" \
    "$REPO_ROOT/android/driver_loader.cpp" \
    -o "$WORK/obj/driver_loader.o"

"$CLANGXX" -std=c++20 -c -fPIC -O2 -Wall -Wextra -Werror \
    -I"$REPO_ROOT" -I"$GLUE_DIR" \
    "$REPO_ROOT/android/apk/native/android_bridge.cpp" \
    -o "$WORK/obj/android_bridge.o"

verify_apk_m9() {
    local apk_path="$1"
    local game="$2"
    local expected_pkg="org.uncharted.universal.$game"
    local expected_label
    case "$game" in
        u1) expected_label="Uncharted 1" ;;
        u2) expected_label="Uncharted 2" ;;
        u3) expected_label="Uncharted 3" ;;
        *) echo "Unsupported game key: $game" >&2; exit 2 ;;
    esac

    local badging
    badging="$("$AAPT2" dump badging "$apk_path")"
    if ! grep -q "package: name='$expected_pkg'" <<<"$badging"; then
        echo "M9/7.03 check failed: missing package $expected_pkg in $apk_path" >&2
        exit 1
    fi
    if ! grep -q "application: label='$expected_label'" <<<"$badging"; then
        echo "M9/7.03 check failed: missing label '$expected_label' in $apk_path" >&2
        exit 1
    fi
    local xmltree
    xmltree="$("$AAPT2" dump xmltree --file AndroidManifest.xml "$apk_path")"
    if ! grep -q "org.uncharted.game_id" <<<"$xmltree" || ! grep -q "\"$game\"" <<<"$xmltree"; then
        echo "M9/7.03 check failed: missing org.uncharted.game_id=$game in $apk_path" >&2
        exit 1
    fi

    verify_apk_zip_entries "$apk_path"
}

render_manifest() {
    local game="$1"
    local out_manifest="$2"
    local template="$REPO_ROOT/android/apk/AndroidManifest.xml.in"
    if [[ ! -f "$template" ]]; then
        echo "Missing manifest template: $template" >&2
        exit 2
    fi
    local pkg="org.uncharted.universal.$game"
    local label
    case "$game" in
        u1) label="Uncharted 1" ;;
        u2) label="Uncharted 2" ;;
        u3) label="Uncharted 3" ;;
        *) echo "Unsupported game key: $game" >&2; exit 2 ;;
    esac
    mkdir -p "$(dirname "$out_manifest")"
    sed \
        -e "s/@PACKAGE_NAME@/$pkg/g" \
        -e "s/@APP_LABEL@/$label/g" \
        -e "s/@GAME_ID@/$game/g" \
        "$template" > "$out_manifest"
    if grep -qE '@[A-Z_]+@' "$out_manifest"; then
        echo "Unexpanded placeholder remaining in rendered manifest: $out_manifest" >&2
        exit 1
    fi
}

IFS=',' read -ra GAMES <<<"$GAMES_CSV"
for game in "${GAMES[@]}"; do
    game="${game// /}"

    echo "== Building uncharted_android_apk ($game, $PROFILE, aarch64-linux-android)"
    cargo build --manifest-path "$REPO_ROOT/android/apk/Cargo.toml" \
        --lib --target aarch64-linux-android --features "game-$game" "${CARGO_PROFILE_FLAGS[@]}"
    APK_RUST_LIB="$CARGO_TARGET_DIR/aarch64-linux-android/$CARGO_TARGET_SUBDIR/libuncharted_android_apk.a"

    STAGE="$WORK/stage/$game"
    rm -rf "$STAGE"
    mkdir -p "$STAGE/lib/arm64-v8a"
    manifest="$STAGE/AndroidManifest.xml"
    render_manifest "$game" "$manifest"

    SO_OUT="$STAGE/lib/arm64-v8a/libuncharted_android_apk.so"
    "$CLANGXX" -shared -Wl,-soname,libuncharted_android_apk.so \
        -Wl,--gc-sections \
        -Wl,--no-undefined \
        -Wl,-u,ANativeActivity_onCreate \
        -Wl,-u,JNI_OnLoad \
        -Wl,-u,Java_org_saverelay_SaveRelay_nativeInit \
        -o "$SO_OUT" \
        "$WORK/obj/android_native_app_glue.o" \
        "$WORK/obj/save_relay_jni.o" \
        "$WORK/obj/android_bridge.o" \
        "$WORK/obj/fex_bridge.o" \
        "$WORK/obj/driver_loader.o" \
        "$APK_RUST_LIB" \
        "$RUNTIME_LIB" \
        "$SAVE_RELAY_LIB" \
        "$ADRENOTOOLS_LIB" \
        ${LINKERNSBYPASS_LIB:+"$LINKERNSBYPASS_LIB"} \
        -landroid -llog -ldl -lm

    if readelf -d "$SO_OUT" | grep -q "libc++_shared.so"; then
        cp "$LIBCXX_SHARED" "$STAGE/lib/arm64-v8a/libc++_shared.so"
        "$LLVM_STRIP" --strip-unneeded "$STAGE/lib/arm64-v8a/libc++_shared.so"
    fi
    "$LLVM_STRIP" --strip-unneeded "$SO_OUT"
    stage_turnip_so "$TURNIP_SO" "$STAGE/lib/arm64-v8a"

    "$AAPT2" compile \
        --dir "$REPO_ROOT/android/apk/res" \
        -o "$STAGE/res_flat.zip"

    "$AAPT2" link \
        -I "$ANDROID_JAR" \
        --manifest "$manifest" \
        "$STAGE/res_flat.zip" \
        -o "$STAGE/base.apk"

    python3 - "$STAGE/base.apk" "$STAGE/lib/arm64-v8a" "$WORK/dex/classes.dex" <<'PY'
import os, sys, zipfile

apk_path, lib_dir, dex_path = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(apk_path, "a", compression=zipfile.ZIP_DEFLATED) as zf:
    zf.write(dex_path, "classes.dex")
    for fn in sorted(os.listdir(lib_dir)):
        if fn.endswith(".so"):
            zf.write(os.path.join(lib_dir, fn), f"lib/arm64-v8a/{fn}")
PY

    "$ZIPALIGN" -f -p 4 "$STAGE/base.apk" "$STAGE/aligned.apk"
    FINAL_APK="$OUT_DIR/uncharted-$game-thin.apk"
    "$APKSIGNER" sign \
        --ks "$KEYSTORE" \
        --ks-pass "pass:$KEYSTORE_PASS" \
        --ks-key-alias "$KEY_ALIAS" \
        --out "$FINAL_APK" \
        "$STAGE/aligned.apk"
    "$APKSIGNER" verify "$FINAL_APK"
    verify_apk_m9 "$FINAL_APK" "$game"
done

echo "== Built thin APKs in $OUT_DIR:"
ls -lh "$OUT_DIR"/uncharted-*-thin.apk
