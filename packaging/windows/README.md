# Uncharted Universal on Windows

Uncharted Universal builds and runs natively on 64-bit Windows 10 (1903+) / 11 with the same
sources as on Linux. Players: see `README-Uncharted.txt` (it ships in the package as `README.txt`).

## Build

Install [MSYS2](https://www.msys2.org) (`winget install MSYS2.MSYS2`), open the
**MSYS2 CLANG64** shell and install the toolchain and libraries (the counterpart of
`shell.nix`):

```bash
pacman -S --needed git patch make \
  mingw-w64-clang-x86_64-{toolchain,cmake,ninja,pkgconf,python,nasm} \
  mingw-w64-clang-x86_64-{vulkan-headers,vulkan-loader,vulkan-memory-allocator,glslang} \
  mingw-w64-clang-x86_64-{sdl3,fmt,spdlog,boost,robin-map,xxhash,ffmpeg,zydis} \
  mingw-w64-clang-x86_64-{spirv-tools,spirv-headers,spirv-cross} \
  mingw-w64-clang-x86_64-{protobuf,openssl,zlib,miniupnpc,nlohmann-json}
```

magic_enum, miniz and xbyak (not packaged by MSYS2) are submodules under `gpu/third_party/`.
The loader also links `crates/runtime` (Rust), so the build needs
[rustup](https://rustup.rs) with `rustup target add x86_64-pc-windows-gnullvm`.
Then, in the repository:

```bash
git submodule update --init --recursive
bash build.sh                      # out/bb-probe.exe, out/uncharted-run.exe
bash packaging/windows/build_ffmpeg.sh  # out/ffmpeg-lgpl/: the LGPL-2.1 FFmpeg DLLs the zip ships
bash packaging/windows/package.sh  # dist/uncharted-windows/ and .zip: uncharted-app.exe + DLLs
```

Run `build.sh` and `package.sh` from Git Bash or the CLANG64 shell, not after sourcing
`msys2-env.sh` in Git Bash: `bash` is then MSYS2's, and cargo's `link.exe` loses its temp folder
(`LNK1104 ... C:\WINDOWS\lnk{...}.tmp`).

FFmpeg (#625, owner ruling 2026-11-26): `uncharted-run.exe` and `bb-probe.exe` import avcodec,
avformat, avutil, swresample and swscale at load time. MSYS2's FFmpeg (the one they compile
against) is configured with `--enable-gpl --enable-version3` and cannot ship with this
GPL-2.0-only project (#299), so `build_ffmpeg.sh` builds the same release from the official tarball
(pinned SHA256) as LGPL-2.1, with no external libraries. `package.sh` copies exactly the DLLs
`uncharted-run.exe` and `bb-probe.exe` import and the DLLs those import (`dll_imports.py closure`,
read with `llvm-objdump -p`), FFmpeg from `out/ffmpeg-lgpl/bin` and the rest from CLANG64; refuses
any FFmpeg DLL whose embedded configure line has `--enable-gpl`, `--enable-version3` or
`--enable-nonfree` (`licence_check.py ffmpeg`); and writes `licenses/ffmpeg/` (COPYING.LGPLv2.1,
FFmpeg-NOTICE.txt with the version, the source URL and SHA256, and the source offer). Before
zipping, `dll_imports.py check` fails if any shipped `.exe` or `.dll` imports a non-system DLL its
folder lacks; `save-relay.exe`'s `VCRUNTIME140.dll` is copied from Visual Studio's
`VC/Redist/MSVC/<version>/x64/Microsoft.VC143.CRT` folder (or `BB_VC_CRT`) with a notice in
`licenses/`.

The package carries the Rust launcher: `uncharted-app.exe`, with
`uncharted-universal.exe` (the command line; `uncharted-universal.exe play u1` starts a game and
waits for it, which replaced `Play Uncharted.exe`, `packaging/windows/play.c`) and
`uncharted-run.exe` beside it. `packaging/rust_faces.sh` builds them with the host's (MSVC)
toolchain, the C runtime linked in, and `packaging/rust_licences.py` writes the licences of
the crates they link to `licenses/rust-crates.txt`.
From a source tree it adds `C:\msys64\clang64\bin` (or `$MSYS2_ROOT`) to `PATH` for the DLLs.
`bash tools/fetch_fsr4_assets.sh` works in the CLANG64 shell as on Linux.

DLSS (optional): `DLSS_SDK_ROOT=<checkout of github.com/NVIDIA/DLSS> bash
packaging/windows/build_dlss.sh` builds `bbport_dlss.dll` (`gpu/dlss_bridge`, the only code that
uses the NVIDIA SDK, compiled with MSVC 2022) and copies it with `nvngx_dlss.dll` next to
`out/uncharted-run.exe`; `package.sh` ships both when present. The renderer loads the bridge at run
time (`vk_dlss.cpp`), adds the Vulkan extensions NGX asks for, and DLSS gets the same inputs as
FSR 3 (scene color, depth, render-pixel motion vectors, jitter). `BB_DLSS=0` turns it off.

XeSS (optional, any GPU): `bash packaging/windows/fetch_xess.sh` downloads Intel's `libxess.dll` and its
license into `out/` (next to `out/uncharted-run.exe`); `package.sh` ships them when present. The renderer
loads the DLL at run time (`vk_xess.cpp`, no MSVC needed) with the same inputs as DLSS. The PC needs the
Visual C++ 2022 x64 Redistributable. `BB_XESS=0` turns it off, `BB_XESS_DLL=<file>` picks another copy.

The icon (`crates/core/data/icons/uncharted.ico`/`.png`) and manifest (`uncharted-run.manifest`)
are built into `uncharted-run.exe` and `bb-probe.exe`.

## What is different from Linux

| Linux | Windows |
|---|---|
| `mov rax, fs:[0]` rewritten to `gs:[0]`, GS base set with `arch_prctl` | GS is the TEB and cannot move. The loader rewrites the displacement to `gs:[0x1480 + 8*slot]` (the TEB's `TlsSlots[slot]`, same 9-byte instruction) and each guest thread keeps its TCB in that TLS slot. The slot is claimed first thing in `main` (Vulkan drivers take many). |
| One memfd for direct + flexible memory, `mmap(MAP_FIXED)` views | A pagefile-backed section; the PS4 range 64 GiB–1 TiB is reserved as one placeholder and views replace placeholders (`VirtualAlloc2`/`MapViewOfFile3`, as in shadPS4). Partial unmaps split views and restore page protections (GPU tracking). |
| `-no-pie`, heap below 1 TiB | `--disable-high-entropy-va`: heaps and thread stacks stay low and out of the PS4 range. |
| SIGSEGV handler, `sigsetjmp` recovery | Vectored exception handler; `bb_setjmp`/`bb_longjmp` (`crates/runtime/src/os.rs`, was `src/compat_win.c`) restore all Win64 callee-saved registers without SEH unwinding (guest frames have no unwind data; clang's `__builtin_longjmp` restores a wrong frame pointer on Win64). |
| Guest thread stacks from `runtime_low_map` | Windows allocates them, fully committed (`pthread_attr_setstacksize`): guest code has no stack probes and would skip the guard page. The main thread stack is 16 MiB committed. |
| glibc `nanosleep`, monotonic condition variables | High-resolution waitable timers (`compat_sleep_ns`; winpthreads' sleep rounds to 15.6 ms); semaphore deadlines use `CLOCK_REALTIME` (winpthreads rejects monotonic condition variables). |
| `libbbgpu.so` | `libbbgpu.a`, linked into `uncharted-run.exe` and `bb-probe.exe` by CMake (`gpu/CMakeLists.txt`), with `uncharted-run.manifest` for UTF-8 paths and long paths. |
| In-game restart | Restart command in `BB_RESTART_COMMAND`; the new launch waits for the old process (`--after PID`). |
| Mod overlay with symlinks | Symlinks when allowed (Developer Mode), else junctions for folders and hard links for files. |

Diagnostics added on the way: `BB_FRAME_DUMP_TRIGGER=<file>` writes the guest display buffer
and the presented image of the next frame to `BB_DUMP_DIR` (raw 32-bit pixels), which also
works for menus and movies.

Not ported: the watchdog/`--timeout` thread dumps (Linux signals), userfaultfd tracking
(`BB_UFFD`), MangoHud, PGO (GCC flags), and
the `tests/` programs (several use Linux-only APIs).
