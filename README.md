# Uncharted-Universal

**Uncharted 1, 2, and 3 from *Uncharted: The Nathan Drake Collection* running natively across desktop, handheld, and mobile platforms.**

Uncharted-Universal is a Rust-based native port, controller-first launcher (`uncharted-app`), CLI (`uncharted-universal`), and host runtime (`uncharted-run` / `crates/runtime`) paired with the vendored [shadPS4](https://github.com/shadps4-emu/shadPS4) Vulkan renderer (`gpu/`). The inherited Linux fork README is preserved at [`docs/original-readme/README-linux-fork.md`](docs/original-readme/README-linux-fork.md).

> **No game files are included.** You need your own decrypted `v1.00` (`01.00`) base dump of *Uncharted: The Nathan Drake Collection* (any supported regional collection edition: the folder containing `eboot.bin`, `big2-ps4_Shipping.elf`, `big3-ps4_Shipping.elf`, `sce_sys`, `u1data`, `u2data`, and `u3data`).
> This project is not affiliated with Sony Interactive Entertainment or Naughty Dog.

## Platforms

Per the 2026-12-16 project scope:

| Platform | Target | Execution & Renderer | Distribution |
|---|---|---|---|
| **Windows** | 1.0 (x86-64 desktop) | Native x86-64 + shadPS4 on Vulkan | Slint launcher (`uncharted-app.exe`) + CLI (`uncharted-universal.exe`) |
| **Linux / SteamOS** | 1.0 (AMD handhelds such as Steam Deck / ROG Ally Z1 Extreme, Strix Halo tablet, x86-64 desktop) | Native x86-64 + shadPS4 on Vulkan | AppImage / tarball with Slint launcher (`uncharted-app`), CLI (`uncharted-universal`), and Steam Game Mode integration |
| **macOS** | 1.0 (Apple silicon) | Recompiled ARM64 library (`uu-recomp` + `bbcpu`) + Metal-backed Vulkan renderer | Slint app with Apple GameController support and Save Relay |
| **Android** | 1.x (arm64: Snapdragon Adreno/Turnip and Google Tensor ARM Mali) | FEXCore + shadPS4 on Vulkan | Three per-game thin APKs (U1, U2, U3) with resumable Dropbox / Google Drive game-file downloads via Save Relay |

## Launcher (`uncharted-app`)

`uncharted-app` is a controller-first Slint launcher (keyboard and mouse also work):

- **Continue screen**: opens on the latest save of the game you last played, with one-press sync and play, plus quick switching between Uncharted 1, 2, and 3.
- **First run**: guided setup to prepare from a local dump or pair with a home build hub, add to Steam, and sign in to Save Relay.
- **Saves**: inspect save slots and resolve Save Relay sync conflicts side by side.
- **Settings**: device profiles, resolution and frame-rate cap, upscaling/anti-aliasing, controller prompt family, and Save Relay sign-in (credentials are kept in the OS credential store).
- **Fleet**: view paired home devices, their build/patch level, last sync, and free space, with drift warnings before play.
- **Trophies**: view each game's trophy list and earned progress (with in-game unlock notices).
- **About**: version, build, and licence information.
- **After-crash screen**: opens automatically if a game exits abnormally, with one-button redacted log/report copy for filing issues.

## Command-line interface (`uncharted-universal`)

`uncharted-universal` runs every launcher workflow without a window (used by Steam shortcuts, AppImage CLI dispatch, and automation):

```text
uncharted-universal check        [<dump folder>]
uncharted-universal prepare      <u1|u2|u3> [--dump <folder>]
uncharted-universal update       <u1|u2|u3> [--dump <folder>]
uncharted-universal play         <u1|u2|u3> [--keep server|local | --relay-prompt stdio] [-- <args>]
uncharted-universal steam-add    [<u1|u2|u3>] [--userdata <folder>] [--dump <folder>]
uncharted-universal patches      [<dump folder>] [--patches-dir <folder>]
uncharted-universal hub          serve|pair <code>|pull|pull-game [options]
uncharted-universal fleet        [<records file>] [--device <name>]
uncharted-universal generate-art [<output folder>]
uncharted-universal setup        [status|hub|client|steam|relay]
uncharted-universal playtest     validate <route.json> | report <report.json> [--format md|json]
uncharted-universal report       [<output folder>]
```

On Linux AppImages, `<AppImage> <command> ...` dispatches CLI commands directly to `uncharted-universal` (and `<AppImage> --report` runs `uncharted-universal report`), while running the AppImage with no arguments opens `uncharted-app`.

## Features

- **All three games in one launcher**: *Uncharted: Drake's Fortune* (`u1`), *Uncharted 2: Among Thieves* (`u2`), and *Uncharted 3: Drake's Deception* (`u3`).
- **Resolution & aspect-ratio adaptation**: render resolution scaling up to **4K** (`3840x2160`) and aspect-ratio adaptation (6:5, 3:2, 16:10, 16:9, 21:9, and 17.4:9 cover screens) with Hor+/Vert+ 3D rendering and centered 16:9 HUD/menu safe areas. Pre-rendered cutscenes and unsupported aspect ratios letterbox/pillarbox cleanly without stretching.
- **Frame rate**: **30 FPS** and **60 FPS** in 1.0 device profiles (with handheld profiles tuning power advice, 720p/1280x800 defaults, and FIFO pacing for SteamOS Game Mode).
- **Upscaling, anti-aliasing & frame generation**: TAA, AMD FSR 3.1, AMD FSR 4, NVIDIA DLSS (DLAA), Intel XeSS, and AMD FSR 3 / NVIDIA DLSS frame generation on supported GPUs.
- **Controllers & detected button prompts**: Xbox, PlayStation (DualShock 4 / DualSense), Nintendo (**Switch Pro** and **Joy-Con**), generic gamepads, and keyboard/mouse, all remappable (`input.ini`). On-screen prompts switch automatically to match the active controller family (Xbox, PlayStation, Nintendo, or keyboard/mouse), or can be selected manually in Settings.
- **Shared saves via Save Relay**: built-in integration with [iannitram/save-relay](https://github.com/iannitram/save-relay) pulls your selected slot before play, pushes after exit, plays offline when disconnected, and prompts side by side on conflicts.
- **Audio & trophies**: stereo, 5.1, and 7.1 output; ATRAC9 via vendored LibAtrac9 and MP3 via `symphonia-bundle-mp3`; per-game trophy lists and unlock notices.
- **Home build hubs & Steam integration**: prepare once on a hub machine and pull to paired devices over the home network; `steam-add` adds the launcher/games to Steam with artwork generated from your own dump.

## Supported Dump & Save Locations

- **Supported dump**: decrypted **`v1.00` (`01.00`)** base dump of *Uncharted: The Nathan Drake Collection* (supported regional collection editions recognized by `crates/core/src/games.rs`). The revision gate requires `01.00` and refuses `01.02` merged updates.
- **Save locations (`user_dir`)**: on desktop OSes, saves live in the platform application data directory (`<data>/uncharted-universal/user`):
  - **Linux / SteamOS**: `${XDG_DATA_HOME:-~/.local/share}/uncharted-universal/user`
  - **Windows**: `%LOCALAPPDATA%\uncharted-universal\user`
  - **macOS**: `~/Library/Application Support/uncharted-universal/user`
  - If a legacy `<install>/user` directory already exists next to an install, it is used in place so existing saves stay accessible.
- **Config & installs**: settings and paired-device records live in `<config>/uncharted-universal` (`${XDG_CONFIG_HOME:-~/.config}`, `%APPDATA%`, or `~/Library/Application Support`), and prepared installs live in `<data>/uncharted-universal/installs/<u1|u2|u3>`.

## Downloads & Reporting Bugs

- **Releases**: [GitHub Releases](https://github.com/iannitram/Uncharted-Universal/releases)
- **Bug reports**: open the launcher's **After-crash** screen to copy a redacted log, or run `uncharted-universal report` to generate a redacted bug-report bundle, then open an issue at [github.com/iannitram/Uncharted-Universal/issues](https://github.com/iannitram/Uncharted-Universal/issues). Include which game (`u1`, `u2`, or `u3`), platform/device, and chapter where the issue occurred.

## System Requirements (Desktop / Handheld)

- **Linux / SteamOS**: 64-bit x86-64 with glibc 2.38 or newer (SteamOS 3.7+, Debian 13, Ubuntu 24.04+, Linux Mint 22+, Fedora 39+, Arch).
- **Windows**: 64-bit Windows 10 (1903+) or Windows 11.
- **macOS**: Apple silicon Mac running macOS.
- **GPU & memory**: Vulkan 1.3 capable GPU (6 GB+ VRAM recommended; on 4 GB GPUs keep anti-aliasing and frame generation off) and about 8 GB of free RAM.

## Credits

Built on [Supermedo/uncharted_pc](https://github.com/Supermedo/uncharted_pc), the spacepepperoni Linux fork, [bbport](https://github.com/deadinside28/bloodborne_pc) by deadinside28, and the [shadPS4](https://github.com/shadps4-emu/shadPS4) renderer. Video decoding (Videodec2) and the DLSS bridge come from [IFreemz/shadPS4-Bloodborne-DLSS-FSR](https://github.com/IFreemz/shadPS4-Bloodborne-DLSS-FSR). Additional fixes and contributions come from Mindro, BilalReloaded ([Uncharted PC port](https://github.com/bc160201983/Uncharted-The-Nathan-Drake-Collection-PC-port), GPL-2.0-or-later), [che2281337](https://github.com/che2281337), [drakolordx7](https://github.com/drakolordx7/uncharted_pc), [Mevlock](https://github.com/Mevlock/uncharted_pc-dev), Umar-Qayyum-dev, Jhojan Jiménez, FerManjarres, dbcalo, mato215, Lalit Shankar Chowdhury, and DarkBl4zer.

Also used: [Slint](https://slint.dev), [iannitram/save-relay](https://github.com/iannitram/save-relay), [Symphonia](https://github.com/pdeljanov/Symphonia) (`symphonia-bundle-mp3`), [FSR-Vulkan](https://github.com/FireBurn/FSR-Vulkan) and the AMD FidelityFX SDK (FSR), FSR 4 assets from [FireBurn/Q2RTX](https://github.com/FireBurn/Q2RTX), the [NVIDIA DLSS SDK](https://github.com/NVIDIA/DLSS) (`nvngx_dlss.dll` under NVIDIA's license), [Intel XeSS SDK](https://github.com/intel/xess) (`libxess.dll` under Intel's license), [LibAtrac9](https://github.com/Thealexbarney/LibAtrac9), [SDL3](https://github.com/libsdl-org/SDL), [FFmpeg](https://ffmpeg.org) (LGPL-2.1+ for video), [Dear ImGui](https://github.com/ocornut/imgui), [sirit](https://github.com/shadps4-emu/sirit), [magic_enum](https://github.com/Neargye/magic_enum), [xbyak](https://github.com/herumi/xbyak), [Vulkan Memory Allocator](https://github.com/GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator), [MSYS2](https://www.msys2.org) / [LLVM](https://llvm.org), and the Cinzel font (SIL Open Font License).

NVIDIA, GeForce RTX, and DLSS are trademarks of NVIDIA Corporation.

## License

GNU GPL v2 only ([`LICENSE`](LICENSE)), SPDX `GPL-2.0-only`. Several upstream sources this port builds on ship plain GPL-2.0 with no "or later" grant, so this project cannot offer later versions; incompatible later copyleft code is not accepted. Third-party components keep their own licenses (see `licenses/`).
