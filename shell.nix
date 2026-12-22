# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Declares the Nix development shell for building the C/C++ GPU/network libraries and Rust crates.
# How it fits: Entered automatically by build.sh when Nix is available, or directly via `nix-shell shell.nix --run 'bash build.sh'`.
# What to read next: build.sh and gpu/CMakeLists.txt.
# Build environment: `nix-shell shell.nix --run 'bash build.sh'`
{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = with pkgs; [
    gcc gnumake cmake ninja pkg-config python3 binutils
    cargo rustc
    vulkan-headers vulkan-loader sdl3
    # GPU library (gpu/): shadPS4 video core dependencies
    ffmpeg-headless boost fmt magic-enum robin-map xxhash vulkan-memory-allocator glslang spirv-cross xbyak zydis spirv-headers miniz libx11 libxcb xorgproto wayland
    # Networking library (gpu/bbnet): shadNet / co-op dependencies
    protobuf nlohmann_json openssl zlib miniupnpc
  ];
}
