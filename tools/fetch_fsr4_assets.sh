#!/usr/bin/env bash
# Teaching guide — What it does: Downloads the FSR 4 v07 INT8/DOT4 asset set (SPIR-V passes, model initializers, pre-pass weights) used by the...
# How it fits: Called by .github/workflows/build.yml; coordinates with standard library / OS primitives.
# What to read next: tools/check_no_game_data.sh and build.sh.
# Downloads the FSR 4 v07 INT8/DOT4 asset set (SPIR-V passes, model initializers, pre-pass
# weights) used by the FSR-Vulkan provider into fsr4_shaders/. The assets were built by
# Q2RTX from AMD's MIT-licensed FidelityFX SDK FSR 4 source (see LICENSE-FSR4-v07.txt);
# they are not part of this repository. Output 1920x1080 needs the 1080 tier, 1440p and 2160p
# outputs (menu: output resolution) the 2160 tier; BB_FSR4_TIERS selects them.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
commit=ae8d628fae208813172446d1e49ed94150b04658
base="https://raw.githubusercontent.com/FireBurn/Q2RTX/$commit/baseq2/fsr4_shaders"
dest=${BB_FSR4_DIR:-fsr4_shaders}
tiers=${BB_FSR4_TIERS:-1080 2160}
if [[ ${1:-} == --verify ]]; then
    exec python3 tools/verify_fsr4_assets.py "$dest" --tiers "$tiers"
fi
mkdir -p "$dest"
file_list=$(python3 tools/verify_fsr4_assets.py --list --tiers "$tiers")
files=()
while IFS= read -r file; do
    file=${file%$'\r'}
    if [[ -n $file ]]; then
        files+=("$file")
    fi
done <<< "$file_list"
if [[ ${#files[@]} -eq 0 ]]; then
    echo "FSR 4 asset error: no files listed" >&2
    exit 1
fi
fetched=0
for file in "${files[@]}"; do
    if [[ -s $dest/$file ]]; then continue; fi
    ok=0
    for attempt in 1 2 3 4 5 6; do
        rm -f "$dest/$file.part"
        if curl -fsSL --connect-timeout 15 --max-time 120 --retry 3 -o "$dest/$file.part" "$base/$file" && [[ -s $dest/$file.part ]]; then
            ok=1
            break
        fi
        sleep $((attempt * 2))
    done
    if [[ $ok -ne 1 ]]; then
        echo "FSR 4 asset error: failed to download $file after 6 attempts" >&2
        rm -f "$dest/$file.part"
        exit 1
    fi
    mv "$dest/$file.part" "$dest/$file"
    fetched=$((fetched + 1))
done
echo "FSR 4 assets: ${#files[@]} files in $PWD/$dest ($fetched downloaded)"
if command -v python3 >/dev/null; then
    python3 tools/verify_fsr4_assets.py "$dest" --tiers "$tiers"
fi
# Faster, bit-exact post passes (fsr4_shaders/opt), when spirv-cross and glslang are available.
if command -v spirv-cross >/dev/null && command -v glslangValidator >/dev/null; then
    bash tools/fsr4_optimize.sh
fi
