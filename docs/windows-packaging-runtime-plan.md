# Windows Packaging Runtime & Target-Triple Alignment Plan

Tracks open issues `#639` and `#641` for the `uncharted-windows.zip` release artifact.

## 1. Windows Runtime Binary Packaging Gap (#639)

### Problem Statement
`packaging/windows/package.sh` currently stages the cargo-built Rust face `target/release/uncharted-run.exe` (~2 MB, MSVC host target, importing only Windows system DLLs such as `KERNEL32`, `bcrypt`, `ntdll`, and `user32`) at the top level of the zip archive. That binary contains no linked GPU runtime library (`libuncharted_runtime.a` / `libbbgpu.a`).

The real Windows runtime built by `build.sh` under MSYS2 CLANG64 is `out/uncharted-run.exe` (~213 MB). `package.sh` neither copies `out/uncharted-run.exe` into the staged `bin/` directory nor includes it in the `ldd` transitive DLL scan.

### DLL Bundling & FFmpeg Licensing Gate
Both `out/uncharted-run.exe` and `bin/bb-probe.exe` import the same CLANG64 shared-library set:
- Graphics & platform: `SDL3`, `vulkan-1`, `libc++`, `libunwind`, `libwinpthread-1`
- Runtime dependencies: `libprotobuf`, `libZydis`, `libxxhash`, `libssl`/`libcrypto`, `zlib1`
- Media/FFmpeg DLLs: `avcodec-63`, `avformat-63`, `avutil-61`, `swresample-7`, `swscale-10`

Adding `out/uncharted-run.exe` to the `ldd` scan ensures every non-system transitive DLL is collected next to `bin/uncharted-run.exe` (a top-level copy would fail to resolve adjacent DLLs). However, shipping the FFmpeg DLLs is gated on the same licensing decision tracked in `#625` and `#299`.

### `resolve_runtime` Ordering (`crates/cli/src/commands.rs`)
`uncharted-universal play` calls `resolve_runtime` in `crates/cli/src/commands.rs`, which currently prefers `bin/bb-probe.exe` and falls back to top-level `uncharted-run.exe`. Because `bin/bb-probe.exe` fails to load with exit code `127` when FFmpeg DLLs are absent (`#625`), and the fallback is the 2 MB cargo face, no packaged path can launch a game.

Fixing `#639` therefore requires pairing the packaging change with a `resolve_runtime` update that prefers `bin/uncharted-run.exe` over `bin/bb-probe.exe` (after hardware boot verification closes `#587`).

### CI Verification Gap
Current CI face checks only execute `uncharted-run.exe --help | grep -q 'usage: uncharted-run'`, which the 2 MB cargo face passes. Once cut over, packaging CI must verify:
1. The shipped runtime binary imports `vulkan-1.dll`, and every non-system PE import is present in the staged zip.
2. The shipped runtime executes `--probe` (or a headless synthetic boot), not merely `--help`.

## 2. Target-Triple Alignment: MSVC Host vs x86_64-pc-windows-gnullvm (#641)

`SPEC.md:95` leaves the Windows release Rust target open between `x86_64-pc-windows-gnullvm` and the host MSVC triple. Today, `packaging/windows/package.sh` builds Rust faces (`uncharted-app.exe`, `uncharted-universal.exe`, `uncharted-run.exe`) with the host MSVC toolchain (`CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS` with `-C target-feature=+crt-static`), queries `rust_host=$(rustc -vV | sed -n 's/^host: //p')`, and passes `--target "$rust_host"` to `packaging/rust_licences.py`, while `packaging/rust_faces.sh` passes no `--target` on Windows.

| Dimension | Option A: Switch to `x86_64-pc-windows-gnullvm` | Option B: Retain MSVC Host Faces |
| --- | --- | --- |
| **Toolchain & target flags** | Pass `--target x86_64-pc-windows-gnullvm` in `packaging/rust_faces.sh` on Windows; remove `CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS` in `packaging/windows/package.sh` and stage from `target/x86_64-pc-windows-gnullvm/release`. | Keep host MSVC build in `packaging/rust_faces.sh` and keep `+crt-static` flags in `packaging/windows/package.sh`. |
| **Runtime DLLs & linking** | Must account for `libc++` and `libunwind` runtime DLLs (bundle from CLANG64 or link statically) and validate PE imports alongside `out/uncharted-run.exe`. | Uses MSVC static CRT (`+crt-static`); faces remain independent of CLANG64 `libc++`/`libunwind` DLLs. |
| **`PATH` ordering** | Coordinate `msys2-env.sh` / CLANG64 `PATH` ordering so Cargo invokes the intended LLVM linker and import libraries deterministically. | Must continue building Rust faces *before* CLANG64 enters `PATH` to avoid linker collisions. |
| **License inventory** | Update `rust_licences.py --target x86_64-pc-windows-gnullvm` and re-audit bundled DLL licenses. | Keep `--target x86_64-pc-windows-msvc` and document the dual-toolchain release inventory. |
| **Spec & brief alignment** | Matches the Windows 1.0 brief and existing CLANG64 `build.sh` / CI setup without spec edits. | Requires owner ruling to update `SPEC.md:95` and the Windows 1.0 brief to authorize MSVC faces. |
| **Re-verification cost** | Requires rerunning live launcher/smoke cases (`m21_launcher.ps1`) on the newly built `gnullvm` zip. | Existing MSVC live-m21 results remain valid as-is. |

## 3. Phased Cutover Sequence

1. **Owner rulings & gates:**
   - Resolve the FFmpeg DLL distribution/licensing gate (`#625`, `#299`).
   - Confirm target-triple decision (`#641`: Option A `x86_64-pc-windows-gnullvm` vs Option B MSVC host + `SPEC.md:95` update).
   - Confirm hardware guest-boot readiness for CLANG64 `out/uncharted-run.exe` (`#587`).
2. **Stage the CLANG64 runtime (`#639`):**
   - Strip and copy `out/uncharted-run.exe` into `bin/uncharted-run.exe` in `packaging/windows/package.sh`.
   - Include `bin/uncharted-run.exe` in the `ldd` transitive DLL scan so all required DLLs are staged alongside it.
   - Update `resolve_runtime` in `crates/cli/src/commands.rs` to prefer `bin/uncharted-run.exe` over `bin/bb-probe.exe`.
3. **Apply the target-triple choice (`#641`):**
   - If Option A: update `packaging/rust_faces.sh`, `packaging/windows/package.sh`, and `rust_licences.py --target` to `x86_64-pc-windows-gnullvm`; verify `libc++`/`libunwind` linkage and `PATH` ordering.
   - If Option B: update `SPEC.md:95` and the release brief, and document the deliberate MSVC host target in the auditor configuration.
4. **Tighten CI & re-verify:**
   - Add automated PE import verification (`vulkan-1.dll` + all non-system DLLs present in zip) and run `--probe` on the packaged runtime.
   - Re-run Windows launcher smoke checks against the final zip.

## 4. Automated Verification

Run the read-only auditor from the repository root:

```bash
# Non-strict JSON audit (always exits 0 for valid repo root)
python3 tools/check_windows_packaging.py --json

# Strict CI gate (exits 1 if any finding remains, 0 when clean)
python3 tools/check_windows_packaging.py --strict

# Run against an explicit checkout path
python3 tools/check_windows_packaging.py --repo-root /path/to/repo --json --strict
```

Run the Wave 4 unit tests:

```bash
python3 -m unittest tests/test_wave44_windows_packaging.py
```
