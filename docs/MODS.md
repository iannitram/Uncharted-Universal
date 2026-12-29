# File mods

_Translated from Russian; original: [ru/MODS.md](ru/MODS.md)._

## Uncharted layouts (`crates/core/src/mods.rs`)

Uncharted's game files live in `u1data/`, `u2data/`, `u3data/`, and `shareddata/` beside the
game executables (`eboot.bin`, `big2-ps4_Shipping.elf`, `big3-ps4_Shipping.elf`). The Rust `mods`
module (`crates/core/src/mods.rs`) used by `uncharted-app` and `uncharted-universal` accepts
these layouts:

```text
mods/
  Mod name/
    u1data/...        (and/or u2data/, u3data/, shareddata/)
```

- `Mod name/app0/u1data/...`, or `Mod name/<collection-dir>/u1data/...`;
- one extra wrapper folder around any of these, as after extracting an archive into a folder
  named after it: `Mod name/Mod name v1.2/u1data/...` (`.txt`, `.md`, `.jpg`, `.png`, and
  `.ini` files may sit beside the wrapper).

Name case does not matter, and dotfiles are ignored. Files outside the four game folders
(a readme, screenshots) are not mounted. A mod that replaces `eboot.bin`,
`big2-ps4_Shipping.elf`, `big3-ps4_Shipping.elf`, `sce_discmap.plt`, `sce_module`, or
`sce_sys`, or that holds a symbolic link or junction, is refused. A shadPS4-style sibling folder
`<dump-dir>-mods/u1data/...` beside the game folder is detected automatically before mods from
the list. Nothing in the dump or the mods is changed: the module writes a list of replaced and
added files, and `crates/runtime/src/file.rs` serves them in place of the game's files.

The default mods folder sits in the application data directory (`<data>/uncharted-universal/mods/`):
- **Linux / SteamOS**: `${XDG_DATA_HOME:-~/.local/share}/uncharted-universal/mods/`
- **Windows**: `%LOCALAPPDATA%\uncharted-universal\mods\`
- **macOS**: `~/Library/Application Support/uncharted-universal/mods/`

Archives (`.zip`, `.7z`) must be extracted first. Ready-made replacements of game assets
(textures, models, params, UI, sound, and fonts) are supported. The manager does not merge two
identical archive files: the last enabled replacement wins entirely.

The launch log reports how many game files a mod replaced and added:
`Mods: 12 game files replaced, 0 added`. If a mod is expected to replace files but logs
`0 game files replaced`, check the folder paths inside the mod.

## Command-line usage

Use `uncharted-universal` to prepare and launch with mods:

```sh
uncharted-universal prepare u1
uncharted-universal play u1
```

Pass `BB_MODS_DIR=/path/to/mods` to override the mods folder, or `BB_MODS_ENABLED=0` to disable
mods for a run. Order and disabled mods are saved in `mods.json` inside the data directory:

```json
{"order": ["First", "Second"], "disabled": ["First"]}
```

New folders are enabled automatically and appended at the end in alphabetical order.
`BB_MODS_CONFIG` changes the profile path. `BB_MOD_TRACE=1` with `BB_MODS_DIR` logs the first
reads of attached mod files for diagnostics.

## Third-party patches (shadPS4 XML)

Place user-supplied shadPS4/GoldHEN XML patch files in `<data>/uncharted-universal/patches/`
(or select a custom folder in the launcher). Only metadata matching the supported `01.00`
collection executable revision is accepted; patches targeting other title IDs or versions are
skipped. Default enabled state comes from each patch's `isEnabled` attribute, and launcher
choices are saved to `patches.json` in the data directory:

```json
{"enabled": ["file.xml/Patch name"], "disabled": ["file.xml/Another patch"]}
```

Supported line types: `bytes`, `bytes16/32/64`, `float32/64`, `utf8`, `utf16`.
A patch with `mask` lines (pattern search) or an address outside the executable is skipped with
a log message. No built-in patch database ships in this repository; only matching user-supplied
XML patches are compiled and applied.

Patches that replace pointers in tables (such as frame-rate patches) are relocated by the
loader to the real image address.

## TAA sharpening

The `sharpen` and `sharpness` settings work for TAA in the launcher and in-game menu.
The range is **0..1**; at `0` or with the toggle off there is no extra pass. RCAS is applied
to the finished scene before the HUD. TAA history stores the color before sharpening so that
sharpening does not compound across frames. Flat areas keep their original color, including
HDR; no extra buffer is needed.
