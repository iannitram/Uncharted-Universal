# Architecture

How the port works, for people reading or changing the code. For players, see
[README.md](../README.md). For build steps, see
[packaging/windows/README.md](../packaging/windows/README.md).

## The short version

This is **not an emulator** on x86-64 hosts. The decrypted PS4 game binary is loaded as an
ordinary x86-64 image and executed directly on the CPU (on macOS Apple silicon it runs as a
recompiled ARM64 library; on Android 1.x it runs under FEXCore). What is replaced is:

1. **The system calls.** The PS4's Orbis libc and its system libraries are
   reimplemented in Rust (`crates/runtime/src/*.rs`) and the guest's imports are bound to
   them.
2. **The graphics API.** The PS4's GNM graphics commands are translated to
   Vulkan by a vendored copy of the shadPS4 renderer (`gpu/shadps4/`), which is
   driven by the port's own shim (`gpu/shim/`).

The only thing that must match the PS4 exactly is the ABI those two layers
present to the guest.

## Layers

```
  uncharted-app (Slint launcher, app/) / uncharted-universal (CLI, crates/cli/)
      |
      | prepares via crates/core (prepare, link, content_profile, patches)
      v
  launch::play -> uncharted-run (Rust loader, crates/runtime/src/loader/)
               |  [legacy: bb-probe (src/probe.c) during transition]
               v
  crates/runtime (Rust HLE system libraries, OS shims, benchmark)
               +
  gpu/bbgpu      (C++ shim over the shadPS4 renderer)
               |
               v
  gpu/shadps4/   (vendored, see gpu/VENDOR.txt and docs/shadps4-triage.md)
```

### The loader (`uncharted-run` in `crates/runtime/src/loader/`, legacy `src/probe.c`)

Reads `boot-linked.bin`, parses the ELF program headers, maps the image near its base
address, applies compiled patches, then enters the guest. `uncharted-run` is the Rust
loader (no file from `src/` since 3.17e); `src/probe.c` (`bb-probe`) remains in tree until
final retirement. Key responsibilities:

- **Import resolution.** Each import is a scoped NID, `"NID#lib#mod"`.
  `runtime_resolve()` dispatches on that string. An import that cannot be
  resolved **stops the process** rather than stubbing to a fake success — a
  silent stub turns a missing feature into a crash much later.
- **Guest hooks.** `RuntimeGuestCallback` grafts a host function onto a guest
  function prologue: check the signature, relocate the leading PIC
  instructions to a thunk, then jump. `patch_eop_tick_wait` (the
  `GetRenderFrameParams` GPU-crash fix) is one of these.
- **Fault handling.** Vectored/unhandled exception handlers on Windows, signals
  on Linux, plus a speculative-read `setjmp` recovery path. `crates/runtime/src/os.rs`
  hand-writes `bb_setjmp`/`bb_longjmp` in assembly because clang's builtins
  restore a wrong frame pointer on Win64 and guest frames have no unwind data.
- **A MOVBE emulator**, for AMD FX, which lacks the instruction.

### The HLE runtime (`crates/runtime/src/`)

Every `src/runtime_*.c` file has been replaced by Rust modules in `crates/runtime/src/`
(3.17e / #619 deleted the last C runtime files). Each module implements a PS4 library and
exports its resolve/report/configure entry points through `crates/runtime/src/abi/`. The
largest modules:

| Module | What it provides |
|---|---|
| `crates/runtime/src/memory.rs` and `memory/` | PS4 virtual memory: direct/physical pools, flexible memory, reservations, protection changes, and GPU region-table queries. On Windows, pagefile-backed sections via `VirtualAlloc2`/`MapViewOfFile3`. Guest addresses stay below 1 TiB so GPU descriptors remain 40-bit. |
| `crates/runtime/src/pad.rs` and `pad/` | `libScePad`: SDL3 gamepads (selection, hot-plug, second pad takeover), touchpad, gyro and accelerometer, rumble, keyboard and mouse remappable via `input.ini`, mirrored-key filter, mouse camera/aim hooks, and the scripted `BB_BENCHMARK` path. Maps inputs by position for Xbox, DualShock 4, DualSense, Switch Pro, paired and single Joy-Con, and generic pads, and routes the active controller family (PlayStation, Xbox, Nintendo) to button prompts. |
| `crates/runtime/src/ajm.rs` and `ajm/` | `libSceAjm` audio decode: ATRAC9 through vendored LibAtrac9 (`third_party/LibAtrac9`), and MP3 through `symphonia-bundle-mp3` (pure Rust, MPL-2.0; replaces FFmpeg for AJM audio). |
| `crates/runtime/src/services.rs` & `crates/runtime/src/kernel.rs` | Offline single-user console services (user 1 logged in, NetCtl disconnected, common dialogs auto-complete) and `libkernel` / `libScePosix` process services (FreeBSD errno mapping, clocks, sleep, `sysctl`, TLS/keys). |
| `crates/runtime/src/file.rs` and `file/` | Guest VFS: `/app0` and `/hostapp` to the game root, `/temp0` and `/data` to the user directory. |
| `crates/runtime/src/thread.rs` | Guest threads on host threads, FreeBSD variant-II TCB. The loader rewrites guest `fs:[0]` accesses to `gs:[0]` on Linux or a claimed TEB TLS slot on Windows. |
| `crates/runtime/src/fiber.rs` | `libSceFiber`: user-mode fibers saving SysV callee-saved registers plus MXCSR and the x87 control word. Fibers may migrate across threads. |

### `gpu/` — the renderer

`gpu/shadps4/` is shadPS4 pinned to a single commit (`gpu/VENDOR.txt`).
**Local edits are marked with `bbport:` comments** — 512 markers across 119 files
(see [`docs/shadps4-triage.md`](shadps4-triage.md) for the per-game triage and hook plan).
Keep that convention: it is what makes re-vendoring possible.

`gpu/shim/` is this port's own code on top of it (~3.3k lines): the C ABI in
`gpu/bbgpu.h`, the in-game ImGui settings menu, async host copy threads, and
the window. The port's own compute and fragment passes live in
`gpu/shadps4/video_core/host_shaders/` (`taa.comp`, `camera_motion.comp`,
`frame_gen_inputs.comp`, the FSR passes, and so on) — see
[docs/upscaler.md](upscaler.md).

`gpu/dlss_bridge/` and `gpu/bbnet/` are optional: the DLSS/NGX bridge is
built separately with MSVC (`packaging/windows/build_dlss.sh`), and `bbnet` is
the network/PSN glue for private co-op servers.

## Runtime configuration

Everything is switched through `BB_*` environment variables or `bbport.ini`, so
that a running game can be A/B tested without a rebuild:

- `BB_TOGGLE_FILE` — a bitmask toggled at runtime, used by `tools/ab.sh` to
  compare two builds of the same scene.
- `BB_FRAME_STATS=1` — frame timing.
- `BB_BENCHMARK=<seconds>` — benchmark mode (#173/#242): the game starts from the newest save
  (else the first chapter), a scripted pad path runs the camera, and after the time `benchmark.json`
  (frame times, video memory, the game and settings) is written to the `--user` folder
  (`BB_USER_DIR`, default `user/`) and the process exits. `BB_EXE` names the game. The logic is
  `crates/runtime/src/benchmark_run.rs`, off when unset.
- `BB_CAPTURE_TRIGGER=<file>` — dump one frame's passes, targets, shaders and
  constants. This is the main tool for understanding what the game is doing.
- `BB_WATCH`, `BB_POKE` — loader debugging.

Additional flags are documented in `crates/runtime/src/loader/`, `src/probe.c`, and
[docs/upscaler.md](upscaler.md).

## Dump versions and game patches

**Supported dump version (`01.00`):** `crates/core/src/games.rs` (`SUPPORTED`) gates all
three games on the **`01.00`** base dump (`CUSA02320`, `CUSA02343`, `CUSA02344`,
`CUSA02826`). Merged `01.02` updates are refused by `check_revision()`.

`patches/Bloodborne.xml` is an inherited shadPS4/GoldHEN community patch database in the
guest's address space. It is **not** applied at runtime directly:
`crates/core::patches` compiles selected patches into `patches.bin` (literal
writes only — pattern/mask patches are rejected), and the loader applies the result via
`--patches`.

**That database is Bloodborne's.** All 60 of its metadata blocks are
`Title="Bloodborne"`, its eight `<TitleID>` values are Bloodborne (`CUSA03173` and DLC
variants), and its `AppVer` is `01.09`. There is no Uncharted patch set in that file, so
for Uncharted dumps the compiler declines it and the games run unpatched.

For reference, the collection's Title IDs and the retail updates Sony shipped on PSN
([orbispatches.com](https://orbispatches.com/), checked 2026-10-18) are:

| Title ID | Region | Base / PSN Versions |
|---|---|---|
| CUSA01399 | AS | 01.00 (base), 01.02 |
| CUSA02320 | US | 01.00 (base), 01.01, 01.02 |
| CUSA02343 | EU | 01.00 (base), 01.02 |
| CUSA02344 | EU | 01.00 (base), 01.02 |
| CUSA02826 | EU | 01.00 (base), 01.01, 01.02 |

Two guards stop a patch set from being written into the wrong executable, because
a patch is a raw byte write at a fixed address and two games can share a version
string while having entirely different code there:

- **App version.** A game whose `APP_VER` is not the one the database was written
  for is declined, and the run continues unpatched.
- **Title ID.** `check_patch_target()` in `crates/core::patches` additionally refuses when
  the game's `TITLE_ID` is not one the database declares. Without it, a matching version
  string could allow writes inside Uncharted's `eboot.bin` and corrupt it.

`BB_FORCE_PATCHES=1` overrides the version check only; `crates/core::patches`'s bounds
check then rejects writes outside the image before any file is written.

## Multi-platform codebase

The Rust workspace (`crates/core`, `crates/runtime`, `crates/cli`, `app`) and C++ renderer
(`gpu/`) share one codebase across Linux/SteamOS, Windows (MSYS2/CLANG64 +
`x86_64-pc-windows-gnullvm`), macOS (Apple silicon, 1.0), and Android (1.x). OS-specific
shims live in `crates/runtime/src/os.rs` (`cfg(windows)` / `cfg(unix)`), and `src/compat_win.h`
keeps CRT macros for the legacy `src/probe.c` until `bb-probe` retires. Windows/Linux
differences are documented in [packaging/windows/README.md](../packaging/windows/README.md).
Notable ones:

- `libbbgpu.so` on Linux, but a **static** library on Windows, so the loader can
  resolve the `runtime_*` symbols the renderer calls.
- VEH instead of `SIGSEGV` for guest faults on Windows.
- The launcher (`app/`, `uncharted-app`) is **Rust + Slint** on Linux, Windows, and macOS
  (replacing the legacy GTK4 and Tkinter Python launchers).

## Tests

The Rust workspace, C runtime contract test, and C++ GPU/renderer unit tests all run in CI
(`.github/workflows/check.yml` and `.github/workflows/build.yml`):

- **Rust workspace** (`cargo test --workspace`) — preparation, linking, patches, mods,
  runtime modules, CLI, and launcher view models.
- **C++ GPU/renderer & C runtime tests** (`bash build.sh --test`) — builds and runs the
  C++ shader/renderer/shim test targets (`motion-history-test`, `taa-shader-test`,
  `scene-resolution-test`, `vulkan-smoke-test`, `button-prompts-test`, etc.) and
  `tests/test_runtime.c` on Linux and Windows (MSYS2 CLANG64).
- **Python packaging/entry tests** (`python3 -m unittest tests/test_apprun.py`) — verifies
  `packaging/linux/AppRun` environment scrubbing and CLI dispatch.

## Where to look for things

| Question | Start at |
|---|---|
| A PS4 system call misbehaves | `crates/runtime/src/<subsystem>.rs` and `crates/runtime/src/abi/` |
| The game crashes on load | `crates/runtime/src/loader/` (or legacy `src/probe.c` fault handlers); `<data>/logs/last_run.log` |
| Launcher UI or Continue screen | `app/src/` and `app/ui/` (Slint) |
| A shader renders wrong | `gpu/shadps4/video_core/renderer_vulkan/`, `BB_CAPTURE_TRIGGER` |
| Upscaling or frame generation | `gpu/shim/`, `host_shaders/`, [docs/upscaler.md](upscaler.md) |
| FPS, resolution or cheat patches | `crates/core/src/render_size.rs`, `crates/core/src/patches.rs`, `patches/Bloodborne.xml` |
| Performance regressions | [docs/parallel_gpu.md](parallel_gpu.md), `BB_FRAME_STATS`, `tools/ab.sh` |
| What ships to players | `packaging/windows/package.sh`, `packaging/linux/package.sh`, `licenses/MANIFEST.txt` |
