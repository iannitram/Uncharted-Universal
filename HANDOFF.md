# Uncharted-Universal Handoff (2026-12-16)

## Hard Rules (Must Follow)
1. **No game data:** Never commit game data, dumps, extracted assets, keys, firmware, or offsets (`tools/check_no_game_data.sh` must pass).
2. **Privacy:** Never write the owner's personal first or last name anywhere; always write `"the owner"`.
3. **Branch safety:** Never push to `main`, merge, force-push someone else's branch, or delete branches.
4. **Protected files:** Do not edit `SPEC.md` or `.github/workflows/`; never add secrets.
5. **Licensing:** Preserve `GPL-2.0-only` (and upstream `SPDX-License-Identifier`) licence headers.

---

## Where We Are

**Repository:** `https://github.com/iannitram/Uncharted-Universal` (`main` @ `963ad6d6b4fc1b8b9658302cc1e691619a7ec9c4`)

All **20 Pull Requests (`#1033`–`#1052`)** from the 2026-12-15/16 audit, Wave 1, and Wave 2 builds are **open against `main`**, labeled, and **Carbon-reviewed (`VERDICT: PASS`)**.

### 1. Audit, Maps, Teaching Comments & Problem Register (`#1033`)
- **PR `#1033`** (`gemini/audit-2026-12-15`): 2026-12-15 audit (`docs/audits/2026-12-15-gemini-audit.md`), `docs/code-map.md`, `docs/maps/overview.md`, `ROADMAP.md`, `471` source/test headers + `25/25` `Why:` comments + `9/9` vendored entry headers, problem register (`docs/audits/2026-12-15-problems.md`), and this `HANDOFF.md`.

### 2. Wave 1 Build PRs (`#1034`–`#1043` — All Carbon `VERDICT: PASS`)

| PR | Branch | Head SHA | Issues | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `#1034` | `gemini/1024-hermetic-apprun-tests` | `94a0c10798549c8b93b83ed4549c51893ca4afe4` | Closes `#1024` | Hermetic `getconf` + glibc 2.36 refusal test |
| `#1035` | `gemini/1025-cpu-patch-before-red-zone` | `0d0b8a2dd9541459b5552738505217cdd9ba70a9` | Closes `#1025` | `cpu_patch_image` before `red_zone_patch` |
| `#1036` | `gemini/1026-benchmark-quit-codes` | `f4aa52379e6d2746006de38b25c7e974074d6c87` | Closes `#1026` | Skip benchmark crash hook on clean `0` and LoadExec `101` quit |
| `#1037` | `gemini/1027-about-screen-patches` | `bea82c952c7d5d710e9527d69c187e92bdae3189` | Closes `#1027` | Load prepared game patches for About screen |
| `#1038` | `gemini/1028-live-frame-timing-and-dref-asserts` | `d290bf3202055a79d91086d50fdd0116666edf3f` | Closes `#1028`, `#634` | Live `SetFrameTiming` updates + `-UNDEBUG` on `image-sample-dref-grad-test` |
| `#1039` | `gemini/1029-dirent64-offset-19` | `3ce3103ce90f01e48ca223a4d0938c41eaaaa35f` | Closes `#1029` | Read `getdents64` `d_name` at kernel offset 19 |
| `#1040` | `gemini/696-cli-setup-hub-and-apprun` | `4f75a427e47334afa97a521d2f726acfd7835bce` | Closes `#696`–`#699`, `#861`, `#907`, `#1030` | CLI arg handling, setup `Ctx`/`UUHUB1`, default hub feature, port 47210, AppRun forwarding |
| `#1041` | `gemini/700-core-easy-fixes` | `e8c6710ee99c6fd5f5ef6da006b656e3f0ff4437` | Closes `#700`–`#706`, `#710` | Dump/hub/language/settings/link/patches/playtest/trophies fixes |
| `#1042` | `gemini/707-prepare-fixes` | `e63bd550b313dc95c81161ac6ca54f8787e4aacf` | Closes `#707`, `#869` | ELF header bounds, stale outputs, Uncharted resource scan |
| `#1043` | `gemini/716-runtime-easy-fixes` | `8770a9b58d6d650c085d5018b1a2e974f78ed178` | Closes `#716`, `#717`, `#719`, `#724`, `#727` | Display movie slots, fiber claim order, sleep timer, PlayGo, `utc_offset` |

### 3. Wave 2 Build PRs (`#1044`–`#1052` — All Carbon `VERDICT: PASS`)

| PR | Branch | Head SHA | Issues | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `#1044` | `gemini/1016-apple-nojit-vendored` | `2d4a7de5e0c205e866259f88b2a1f446ef0ed455` | Closes `#1016` | Use vendored `apple/vendor/{bbcpu,zydis}` in `tests/apple_nojit/run.sh` (no live `git clone`) |
| `#1045` | `gemini/910-relocate-import-names` | `e10b3f60829ca55c18f974d66e797312d7649fdd` | Closes `#910`; Refs `#619` | Move `src/import_names.inc` to `crates/runtime/data/import_names.inc` + update tools/build |
| `#1046` | `gemini/864-902-assets-and-window-icon` | `c4b21605255e5780ebddb039cdf32281a6eea6f0` | Closes `#864`, `#902` | Remove unused Cinzel fonts/icons + fix `SetWindowIcon()` and Linux package icon path |
| `#1047` | `gemini/865-868-games-region-and-pkg-dump` | `e465563ce7084974d6f7f5c653f25fd39351b1cd` | Closes `#865`, `#868` | Add `CUSA02826` + `.pkg`/single-game dump detection; retire `not_built!` |
| `#1048` | `gemini/889-stage0-gpu-unit-tests` | `d096f4a6b6cef0c11325cbd00f852383e17d0cfc` | Closes `#889`, `#890`, `#892`, `#898`; Refs `#913` | Enable Linux GPU CMake test suite, `taa.comp` fixes, `ci_unittest.py`, `check_no_game_data.sh` |
| `#1049` | `gemini/784-1031-presenter-stereo-and-dlss-paths` | `e668f687a83646ef7c4af7dee208b08bc4bf9f9e` | Closes `#784`, `#780`, `#1031`; Refs `#675` | `SetExpectedGameSize` rounding, `EnsureStereoPrev` resize sync, `StereoAnaglyph`, DLSS lookup |
| `#1050` | `gemini/642-launcher-ui-and-state-fixes` | `41a3462b32780fbc21058957fec1de99e16a2ddd` | Closes `#642`, `#664`, `#669`, `#670`, `#672`, `#674`, `#685`, `#686`, `#688`–`#690`; Refs `#857` | Auto/21:9 res, Trophies focus ring, launch-failure banner, `BB_USER_DIR`, `$APPIMAGE`, wizard counter |
| `#1051` | `gemini/866-launch-patches-mods-update-restart` | `0a356a30ae6666fbb7f9c5a6bbad42a64ff99a52` | Closes `#871`, `#879`; Refs `#866`, `#870`, `#872` | `launch::play` patches/mods/cheats/`BB_RESTART_COMMAND`, GUI/hub trophy prep, CLI `update` |
| `#1052` | `gemini/715-runtime-bounds-and-safety` | `6c838e8aec1ea53f42ec926c2f2eca59100a344f` | Closes `#715`, `#718`, `#721`–`#723`, `#725`, `#726`, `#728`, `#881` | Runtime bounds/TOCTOU/TEB/trophy slice fixes + live `BB_TOGGLE_FILE` push on save unmount |

---

## Next Dev Round — Action Plan

### 1. Owner Merge Gate (PRs `#1033`–`#1052`)
1. Merge `#1033` (audit, roadmap, codemaps, teaching comments, `HANDOFF.md`) and Wave 1 (`#1034`–`#1043`).
2. Merge Wave 2 (`#1044`–`#1052`). Note `#1045` moves `src/import_names.inc` to `crates/runtime/data/import_names.inc` and `#1046` deletes unused `Cinzel-*.ttf` / icons.

### 2. Remaining Unblocked Track 1 Work (After Merging `#1033`–`#1052`)
- **`R1.28` (Hubs & Shader Preload):** `#856` (GUI Build Hub serving & pairing code), `#857` (remaining `bundle.txt`/`fleet.txt`/Continue drift wiring), `#905` (M12 end-to-end `shaders/` + `shader_preload`).
- **`R1.29` (Localization, Docs & Installer):** `#882` (M10 localization), `#806` (`install.sh`), `#729`, `#821`–`#850` (docs), `#1023`.
- **`R1.30` (Runtime Remaining):** `#173` (device run), `#714`, `#720`, `#876` (`cfg(uncharted_loader)`).
- **`R1.31` (`src/` Deletion / M20):** `#911` (port 7 remaining `src/probe.c` patches to `uncharted-run`), `#912` (decouple C/smoke tests), `#883` (`tools/gpu_capabilities.c`), `#877` (`uncharted_run_main.c`), `#803`, `#639`, `#641`, `#619` (delete remaining `src/`).
- **`R1.32` (Stage 0 / CI Tests Remaining):** `#885`, `#887`, `#891`, `#903`, `#904`.
- **`R1.33` (GPU / M8 / M21 Remaining):** `#108`, `#128`–`#160`, `#667`, `#668`, `#897`, `#899`, `#908`.
- **`R1.34` (Linux LGPL-2.1 FFmpeg):** `#896`.

### 3. Owner-Gated & Frozen Tracks (Do Not Build Without Owner Action)
- **`.github/workflows/` edits (owner-only):** `#913` (`ci_unittest.py` workflow wiring), `#872` (release asset upload for `manifest.json`), `#909`.
- **Track 3 (`SPEC.md` freeze — DO NOT BUILD until owner re-approves `M15`, `M16`, `M18`):** `R3.01` (`#863`, `#439`), `R3.02` (`#396`, `#862`, `#873`–`#875`, `#878`, `#880`), `R3.03` (`#408` Route A Metal, `#884`, `#886`, `#888`, `#893`, `#894`, `#901`, `#906`), `R3.04` (`#409`, `#410`, `#441`, `#523`, `#251`, `#252`, `#858`–`#860`).
- **Track 2 (`needs-owner-device`):** `5.01`, `5.02`, `6.02`, `10.01`, `#638`, `#592`, `#153`, `#155`.
- **Track 4 (`1.x` Post-1.0 / Stage 7 Android):** `#1032`, `#682`, `#851`–`#855`, `#250`, `#536`, `#895`, `#620`, `8.08`–`8.10`, `#158`, `#167`, `#900`.
