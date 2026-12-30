# Windows `x86_64-pc-windows-gnullvm` Build, Testing & Local Handoff (`#626`, `#639`, `#641`)

Uncharted-Universal builds natively on 64-bit Windows 10 (1903+) and Windows 11 using the **MSYS2 CLANG64** C/C++ toolchain paired with Rust's `x86_64-pc-windows-gnullvm` target for the guest runtime (`crates/runtime` / `uncharted-run.exe`) so Rust and `gpu/` (`shadPS4` Vulkan) share the exact LLVM/Clang ABI, while the desktop launcher faces (`uncharted-app.exe` and `uncharted-universal.exe`) build statically against the host toolchain via `packaging/rust_faces.sh`.

## 1. Prerequisites & MSYS2 CLANG64 Setup

1. Install **MSYS2** (`winget install MSYS2.MSYS2`) and **Rust** (`rustup.rs`).
2. Add the CLANG64-matching Rust target:
   ```bash
   rustup target add x86_64-pc-windows-gnullvm
   ```
3. Open an **MSYS2 CLANG64** shell (`C:\msys64\clang64.exe`), clone the repository with submodules, and install all canonical packages from `packaging/windows/msys2-deps.txt`:
   ```bash
   git config --global core.longpaths true
   git clone --recurse-submodules https://github.com/iannitram/Uncharted-Universal.git
   cd Uncharted-Universal
   bash packaging/windows/install_msys2_deps.sh
   ```
   > **Shell note (`#630`):** Run `build.sh` and `packaging/windows/package.sh` directly inside the **MSYS2 CLANG64** shell (or Git Bash without manually sourcing `msys2-env.sh` first) so `TMP` and `TEMP` stay writable and `link.exe` never fails with `LNK1104` under `C:\WINDOWS`.

## 2. OOM Prevention (`CARGO_BUILD_JOBS=4`, `0xc0000409`) & Isolated `CARGO_TARGET_DIR`

Linking Slint, `gpu/` C++ objects, and large Rust workspace crates simultaneously at high parallelism can exhaust commit charge on 16 GB Windows machines and shared runners, terminating `rustc`/LLVM with fast-fail exit code `0xc0000409`. Always cap parallel Cargo jobs (`CARGO_BUILD_JOBS=4`, or `2` on 16 GB hosts) and isolate `gnullvm` artifacts in their own `CARGO_TARGET_DIR` (`#626`, `#628`):

```bash
export CARGO_BUILD_JOBS=4
export CARGO_TARGET_DIR="$PWD/target-gnullvm"
```

## 3. Building `gpu/`, `uncharted-run.exe`, and Running Native + Rust Tests

1. **Build the Vulkan GPU library, loader (`out/uncharted-run.exe`), and run all 33 C++ GPU unit harnesses:**
   ```bash
   BB_JOBS=4 bash build.sh --test
   ```
2. **Run the full Rust workspace test suite on `x86_64-pc-windows-gnullvm`:**
   ```bash
   source ./msys2-env.sh
   CARGO_BUILD_JOBS=4 CARGO_TARGET_DIR="$PWD/target-gnullvm" \
     cargo test --workspace --target x86_64-pc-windows-gnullvm
   ```
3. **Probe your local Vulkan 1.3 GPU adapter:**
   ```bash
   ./out/uncharted-run.exe --probe
   ```

## 4. Packaging a Self-Contained Playable Windows Folder (`dist/uncharted-windows/`)

MSYS2's default FFmpeg package enables GPLv3 flags and cannot be redistributed with this `GPL-2.0-only` repository (`#625`). Build the clean LGPL-2.1 FFmpeg DLLs once, optionally stage XeSS/DLSS/FSR 4, and assemble the playable folder and `.zip`:

```bash
# 1. Build clean LGPL-2.1 FFmpeg DLLs into out/ffmpeg-lgpl/bin/ (cached across rebuilds)
BB_JOBS=4 bash packaging/windows/build_ffmpeg.sh

# 2. Optional upscalers:
bash tools/fetch_fsr4_assets.sh                 # AMD FSR 4 INT8 shaders
bash packaging/windows/fetch_xess.sh            # Intel XeSS (libxess.dll, any GPU)
# DLSS_SDK_ROOT=C:/sdk/DLSS bash packaging/windows/build_dlss.sh  # NVIDIA RTX (requires VS 2022)

# 3. Assemble dist/uncharted-windows/ and dist/uncharted-windows.zip
#    (bundles uncharted-app.exe, uncharted-universal.exe, bin/uncharted-run.exe, save-relay.exe,
#     closed DLL imports via dll_imports.py, licences, and runs check_no_game_data.sh)
bash packaging/windows/package.sh
```

> **`VCRUNTIME140.dll` note:** `save-relay.exe` uses app-local `VCRUNTIME140.dll` discovered automatically from Visual Studio's `VC/Redist/MSVC` directory (or pass `BB_VC_CRT="C:/Path/To/Microsoft.VC143.CRT"`). Verify with `packaging/windows/dll_imports.py` that every non-OS DLL import resolves cleanly inside `dist/uncharted-windows/`.

## 5. First-Run Setup, CLI Smoke Checks & Launching with Your Own `v1.00` Dump

From PowerShell, Command Prompt, or Explorer inside `dist\uncharted-windows\`:

- **GUI Launcher (Slint, controller-first):**
  ```powershell
  .\uncharted-app.exe
  ```
  Walk through First-Run setup to point at your own decrypted `v1.00` (`01.00`) collection dump folder, prepare `u1`/`u2`/`u3`, optionally sign in to Save Relay (stored in Windows Credential Manager), and click **Continue / Play**.
- **CLI Preparation, Save Relay & Direct Launch:**
  ```powershell
  .\uncharted-universal.exe --help
  .\uncharted-universal.exe prepare u1 --dump "D:\Games\UnchartedCollection"
  .\uncharted-universal.exe setup relay
  .\uncharted-universal.exe play u1
  .\uncharted-universal.exe report
  ```
- **Data, Save & Log Locations on Windows:**
  - Saves (`user_dir`): `%LOCALAPPDATA%\uncharted-universal\user\`
  - Prepared installs, backups & `last_run.log`: `%LOCALAPPDATA%\uncharted-universal\`
  - Launcher settings & paired-device config: `%APPDATA%\uncharted-universal\`
