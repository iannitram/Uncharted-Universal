# Windows `x86_64-pc-windows-gnullvm` Build & Testing (`#626`)

Uncharted-Universal builds on Windows using the MSYS2 **CLANG64** toolchain paired with the Rust target `x86_64-pc-windows-gnullvm` so Rust and C++ (`gpu/` shadPS4) share the same LLVM ABI.

## OOM Prevention (`CARGO_BUILD_JOBS<=4`)

Linking Slint, `gpu/` C++ objects, and large Rust crates simultaneously can exhaust memory on CI runners and 16 GB developer machines. Always cap parallel build jobs:

```bash
export CARGO_BUILD_JOBS=4
```

## Isolated `CARGO_TARGET_DIR`

Keep `gnullvm` artifacts isolated from MSVC or Linux target directories to prevent linker cache collisions:

```bash
export CARGO_TARGET_DIR="$PWD/target-gnullvm"
cargo test --target x86_64-pc-windows-gnullvm --workspace
```

## CLANG64 Runtime Testing

1. Launch an MSYS2 **CLANG64** shell (or source `msys2-env.sh`).
2. Ensure `clang`, `lld`, `cmake`, `ninja`, `pkg-config`, SDL3, FFmpeg, Vulkan headers/loader, and LLVM runtime DLLs are on `PATH`.
3. Run the GPU/runtime tests from the isolated target directory:
   ```bash
   CARGO_BUILD_JOBS=4 CARGO_TARGET_DIR="$PWD/target-gnullvm" \
     cargo build --release --target x86_64-pc-windows-gnullvm -p uncharted_cli -p uncharted-app
   ```
4. Verify no stray MSVC DLLs (`vcruntime*.dll`) are mixed into the CLANG64 package output.
