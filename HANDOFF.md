# Uncharted-Universal Handoff (2026-12-17 — Wave 3, Upstream 0.3.16, Peer Sync, Track 1 & Track 3 Software Foundation Merged)

## Hard Rules (Must Follow)
1. **No game data:** Never commit game data, dumps, extracted assets, keys, firmware, or offsets (`tools/check_no_game_data.sh` must pass).
2. **Privacy:** Never write the owner's personal first or last name anywhere; always write `"the owner"`.
3. **Branch safety:** Never push raw unreviewed commits directly to `main`, never force-push, and never delete branches (use PRs + Carbon review + merge).
4. **Protected files:** Do not edit `.github/workflows/`; never add secrets. (`SPEC.md` and `PIPELINE.md` were approved on `2026-12-16`; any new Must/Won't change requires owner approval.)
5. **Licensing:** Preserve `GPL-2.0-only` (and upstream `SPDX-License-Identifier`) licence headers.
6. **`bloodborne-native/*` GPL-3.0 quarantine:** Never pull commits after `2026-12-15T11:08Z` into this `GPL-2.0-only` repo.
7. **Code-enforced invariants:**
   - `cargo test -p uncharted-app about` parses `ROADMAP.md` `## Open-source pieces and where they fit` — never alter that table without matching `app/src/vm/about.rs`.
   - `cargo test -p uncharted_runtime --test header` checks `crates/runtime/include/uncharted_runtime.h` via `cbindgen`.
   - `cargo test -p uncharted-app --bin uncharted-app lang::` checks all `@tr(...)` / `.tr(...)` strings across all 7 `.po` catalogues.
   - `python3 packaging/licence_check.py apple` scans `apple/`, `crates/recomp/`, and `tests/recomp/`.

---

## Active Owner Rulings (`2026-12-16`, Live on `main` via PR `#1061`)
1. **iOS / iPadOS Retired:** iOS/iPadOS `.ipa` / SideStore / Simulator device builds are retired from `1.0` and `1.x` (`SPEC.md` `Won'ts`, `crates/core/src/recipe.rs`); **macOS (Apple silicon)** remains in `1.0` (`M15`, `M16`, `M18`).
2. **Controller (`M16`) Approved:** Full controller play, hotplug, controller-driven launcher, and setup-generated Xbox/PlayStation/Nintendo button prompts across all four `1.0` devices (AMD handheld, Strix Halo tablet, RTX 3090 Ti desktop, and Mac).
3. **Save Relay (`M18`) Approved for `1.0` (Upstream-Trackable):** Incorporate `iannitram/save-relay` through clean upstream-trackable boundaries (pinned release locks/C-FFI/CLI contracts verified by `relay/contract.rs`) so upstream fixes pull in directly; never rewrite from scratch.
4. **Android (`M17`, `1.x`) Approved with Dropbox & Google Drive via `save-relay`:** Three thin per-game APKs pulling resumable game-file downloads from Dropbox or Google Drive via `iannitram/save-relay` (`#852`).
5. **`SPEC.md` & `PIPELINE.md` Approved (`2026-12-16`):** `Track 3` (`M15` Mac, `M16`, `M18`) unblocked and its software foundation is now merged on `main`.

---

## Live GitHub State (`2026-12-17`, `main` @ `f7cf0a52` + RTX 3090 Ti Live Pass)

**0 open PRs** were left behind after landing all **19 Carbon-reviewed PRs (`#1061`–`#1079`)** on top of Audit + Waves 1–2 (`#1033`–`#1060`):

| PR | Branch | Area | Key Issues / Commits Landed |
|---|---|---|---|
| `#1061` | `gemini/spec-approve-2026-12-16` | Spec Approval | Approved `SPEC.md`, `PIPELINE.md`, `2026-12-16` owner rulings |
| `#1064` | `gemini/wave3-car1-track1-mixdown` | Wave 3 Car 1 | `Closes #667, #668, #885, #887, #891, #897, #899, #903, #904, #908` (`vk_rasterizer_tail.inc` split, all 8 GPU tests verified on RTX 3090 Ti) |
| `#1065` | `gemini/wave3-car2-912-eop-and-smoke-tests` | Wave 3 Car 2 | `Closes #912, Refs #619` (`iced_x86` `patch_eop_tick_wait`, 4 `uncharted_run` tests, `src/` test decoupling) |
| `#1062` | `gemini/upstream-sync-view-chunks` | Upstream `0.3.16` | `Supermedo/uncharted_pc@2f369209` (`BB_VIEW_CHUNKS` 2 MiB Win32 placeholder view chunks in Rust + live `WinHost` test) |
| `#1063` | `gemini/peer-sync-upstream-0316` | Upstream `0.3.16` | 6 zero-conflict `0.3.16` fixes (`e201dce2`, `9c497e2b`, `deba616f`, `20f1650a`, `146306bb`, `81245c70`) + `upstream-0316-sync-test` (`ShaderBinaryVersion` base `17u`) |
| `#1066` | `gemini/peer-sync-shadps4` | `shadPS4` Peers | 4 `shadPS4` fixes (`#5742`, `#5769`, `#5771`, `#5796`) + `shadps4-peer-sync-test` |
| `#1068` | `gemini/upstream-sync-0316` | Upstream `0.3.16` + `spacepepperoni` | Remaining `0.3.16` GPU/raycaster fixes (`e9199e13`, `88916193`, `a3c31e38`, `18b8e17b`, `7abee63a`) + `spacepepperoni@dc00ff68` (`BB_U1_DT_SMOOTH`) |
| `#1067` | `gemini/r130-runtime-714-720-876` | `R1.30` Runtime | `Closes #714, #720, Refs #876` (Win `thread`/`fiber` resolvers, 16 MiB OS stack + TEB `StackLimit`, signal-safe Linux fault formatting, +128 red-zone sync) |
| `#1069` | `gemini/r128-hubs-shader-preload` | `R1.28` Hubs & Preload | `Closes #856, #857, #905` (first-run + Fleet `"Serve as Build Hub"`, `bundle.txt`/`fleet.txt`, Tune default benchmark, `BB_SHADER_PRELOAD_DIR` + `MatchesPortable` in `gpu/` + `shader-preload-test`) |
| `#1070` | `gemini/r301-button-prompts` | `R3.01` (`M16`) | `Closes #863, Refs #439` (setup-time `.bbpr` v1 prompt generator, 3-px glow clear, controller-only `LoadPreparedAtlas`, default `button-prompts-test`) |
| `#1071` | `gemini/r129-r131-tools-883-877-806-729` | `R1.29` / `R1.31` | `Closes #883, #729, Refs #806, #877` (deleted `tools/gpu_capabilities.c` & `docs/LINUX_BUILD.md`, wired `uncharted-universal report` + `install.sh` + `AppRun`) |
| `#1072` | `gemini/r129-882-1023-l10n` | `R1.29` L10n & Docs | `Closes #1023, Refs #882` (`docs/apple/mac-playtest-lessons.md`, `@tr(...)` wrapping, all 11 `Choice::ALL` labels + `"Serve as Build Hub"` across all 7 `.po` catalogues) |
| `#1073` | `gemini/r134-896-lgpl-ffmpeg` | `R1.34` FFmpeg | `Closes #896` (`packaging/linux/build_ffmpeg.sh`, relative-only `$ORIGIN/../lib` RPATH, CI chroot `--disable-x86asm`/Python `tarfile` fallbacks, `licence_check.py ffmpeg`) |
| `#1074` | `gemini/r131-911-probe-cutover` | `R1.31` (`M20`) | `Refs #911, #619` (all 6 remaining `src/probe.c` patches ported to `loader/game_patches.rs`, desktop `play` + Linux/Windows packaging cut over to GPU-linked `uncharted-run`) |
| `#1075` | `gemini/r302-mac-recomp` | `R3.02` (`M15`) | `Closes #875, #862, Refs #873, #874, #878, #880` (`uu-recomp` macOS `.app` bundling + `lipo arm64`, retired `Os::Ios` in `recipe.rs`, `prepare_recomp_input` M11 gate, `BB_RECOMP_LIB`) |
| `#1076` | `gemini/r304-859-860-mac-relay` | `R3.04` (`M15`/`M18`) | `Refs #859, #860, #252` (`--target aarch64-apple-darwin` licence audit, `licence_check.py apple` expanded, `tcb_load` + `call_reenter` nested `e2e.rs` tests) |
| `#1077` | `gemini/r133-m8-gpu-fixes` | `R1.33` (`M8`) | `Refs #155, #140, #160, #154, #144` (`ClampDlssFrameGenCount`, `BindState::ShouldBindPipeline` live-toggle coherence, `r133-gpu-fixes-test`) |
| `#1078` | `gemini/r130-876-loader-gating` | `R1.30` Runtime | `Closes #876` (independent `cfg(uncharted_atrac9)` & `cfg(uncharted_sdl3)`, real C99 `LibAtrac9` tests, `build.sh --test` expanded to 32 non-Vulkan C++ targets) |
| `#1079` | `gemini/r303-mac-metal-route-a` | `R3.03` (`M15` Metal) | `Closes #884, #886, #888, #893, #894, #901, #906, Refs #408` (portable `ReadTickCounter`, `RUSAGE_THREAD`, external surface `BbGpuConfig`, `Shader::Profile` fallbacks, std430 `tiling.comp`, portable no-JIT `SrtOp` walker `ShaderMetaVersion = 11u`, 16 KiB Apple Silicon `PageManager`, `route-a-metal-test`) |


### RTX 3090 Ti Windows 11 Live Verification Pass (`2026-12-17`, `main` @ `f7cf0a52`, driver `621.40`)
- **Closed & verified live (0 GPU System-log events):**
  - `#153`: `Insert` overlay checkbox (`FPS counter in the corner`) toggled ON, persisted `show_fps=1` to `bbport.ini`, and stayed checked across full process restart.
  - `#155`: U2 Istanbul Museum (`bc-183`) with `BB_UPSCALER=dlss`, `BB_OUTPUT_RES=3440x1440`, `BB_BENCHMARK=45`, `BB_SCALAR_COPY64_DEFER=1` — DLSS FG cleanly gated off (`code 0x4`), DLSS SR ran cleanly, exited `0` (`benchmark.json`: `reached_gameplay: true`, `ended: ok`, `avg_fps: 58.24`, `vram_peak_mib: 2674`, 0 `nvoglv64.dll` crashes).
  - `#638`: ViGEmBus + `vgamepad 0.2.0` live controller matrix (`X360`, `DS4`, hot-plug, disconnect/reconnect, two-pad switch, launcher navigation, SDL3 prompt detection, `.bbpr` prompt tests).
  - `#647`: `uncharted-app.exe` verified at `1600x900` and `640x400` (clean scaling, single orange focus ring, `#670` `BB_USER_DIR` saves shown, `#672` clean cover art).
- **Live-confirmed & commented:**
  - `#667` (closed) + `#911` cutover: U3 (`bc-277`) launched via `bin/uncharted-run.exe`, ran 210 s at `59.7 FPS` with **0 `Claim wait` hangs** and auto-passed Friend Stats (`#668`).
  - `#592` (open): `PrepareEopFlipInline` fix active and crash-free in short `BB_SCALAR_COPY64_DEFER=1` run; remains open for full 30-min cutscene soak.
  - `#173` (open): `BB_BENCHMARK` + `benchmark.json` verified on RTX 3090 Ti; remains open for AMD handheld 20 W soak.
- **Confirmed still reproducing (top next fix on 3090 Ti):**
  - **`#675` (open):** U1 intro movie at `1835x1032` still has a ~12 px black right-edge column (`x=1823..1834` = `0.0` mean RGB in `shot-159s.png`/`shot-189s.png`), while U1 gameplay fills the full `1835x1032` width cleanly.

**Codebase Annotation & Map Status (`2026-12-17`):**
- **Teaching guide annotations:** `419 / 419` (100%) own-code source and test files carry Teaching guide headers (`What it does:`, `How it fits:`, `What to read next:`), and `packaging/linux/build_ffmpeg.sh` carries `SPDX-License-Identifier: GPL-2.0-only`.
- **`docs/code-map.md`, `ROADMAP.md`, `CHANGELOG.md`, `HANDOFF.md`:** Synchronized to `main` (`8f19252a` + this audit PR), with all 18 newly added source/test files mapped.

---

## Remaining Work to 1.0 & 1.x

### 1. Owner-Only `.github/workflows/` Edits (Agents Cannot Edit `.github/workflows/`)
- **`#911` / `#619` (`src/` deletion):** Remove the remaining `bb-probe` references in `.github/workflows/build.yml:98,268`, then delete the remaining 6 files in `src/` to close `#911` and `#619`.
- **`#913`:** Wire `tools/ci_unittest.py` and `tools/check_no_game_data.sh` on Windows/Linux release archives in `.github/workflows/`.
- **`#872`:** Upload release `manifest.json` in release workflow.
- **`#909`:** Set `BB_PGO_MAX_UNMATCHED` in `build.yml` and refresh `pgo/merged.profdata`.
- **iOS Retirement Cleanup:** Retire/remove `.github/workflows/apple-ios.yml` (per 2026-12-16 ruling).

### 2. Remaining Track 1 / Track 3 Software Polish (No Hardware Required)
- **`R1.29` Docs & Localization:** Remaining doc cleanup issues (`#821`–`#850`), remaining `#806` installer polish, and any remaining dynamic Rust strings in `#882`.
- **`R1.31` Stub Cleanup:** `#877` (`crates/runtime/c/uncharted_run_main.c` Win64 CMake stub decision once `bb-probe` is retired) and `#803` / `#639` / `#641`.
- **`R3.02` / `R3.04` Non-x86_64 Runtime & Mac Polish:** `#880` (non-x86_64 HLE resolvers & AAPCS64 guest entries), `#873` / `#874` / `#878` Mac runtime integration, `#409` / `#410` / `#441` Mac app + GameController + Metal prompts.

### 3. Track 2 — Hardware Acceptance (`needs-owner-device`)
- **`5.01` (Strix Halo tablet):** Prepare U1/U2/U3 from Game Mode, 1-hour play per game, zero crashes.
- **`5.02` (AMD handheld):** LAN pull from Strix Halo (`M12`), Steam artwork (`M13`), 30-min `BB_BENCHMARK` (`#173`), `M8` GPU bug closure (`#108`, `#128`–`#160`), U2 (`#77`) & U3 (`#78`) playthroughs.
- **`6.02` (RTX 3090 Ti Windows desktop):** 1-hour play per game with physical controller (`M14`), 30-min cutscene soak (`#592`), museum DLSS FG check (`#155`).
- **`8.05` / `8.06` / `9.02` (macOS Apple silicon + 4-device Save Relay round trip):** Verify Mac app, GameController, Metal prompts, and Save Relay round trip across all four `1.0` devices.
- **`10.01` (`#647`):** Final design pass across all launcher pages and M21 aspect targets.

### 4. Track 4 — Post-1.0 (`1.x` Scope: Android `M17` & Mac Soaks)
- **`R4.01`–`R4.02`:** Three thin per-game Android APKs + **`#852`** rewriting custom `GameDownload.java` onto upstream-trackable `iannitram/save-relay` resumable **Dropbox & Google Drive** downloads + Tensor/Mali 16-lane subgroups (`#536`, `#895`) + full Android boot (`#620`).
- **`R4.03`:** Mac 1-hour soak (`8.08`), Mac M21 window resize (`8.10`), 5120x2160 ultrawide (`#158`), Game Mode in-game menu (`#167`), `fsr4_411/` support detection (`#900`).
