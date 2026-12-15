# Whole-Codebase Swarm Audit — 2026-12-15

- **Repository**: `iannitram/Uncharted-Universal`
- **Audited Commit (`main`)**: `963ad6d6b4fc1b8b9658302cc1e691619a7ec9c4`
- **Swarm Audit Team**: Gemini 4 Neon (Core/Faces & Runtime/Recomp/Legacy) and Gemini 4 Hydrogen (GPU Shim/Tests & Platforms/Packaging/Tools)
- **Line-Number Anchor**: Every `file:line` citation below is verified directly against `main` @ `963ad6d6b4fc1b8b9658302cc1e691619a7ec9c4` (before Phase 3 teaching-comment header insertions on `gemini/audit-2026-12-15`).
- **SPEC Approval Boundary**: `SPEC.md:3` records that changes of `2026-11-18` and `2026-11-23` to **M15, M16, and M18** (plus M17 1.x) are **not yet re-approved by the owner**. Per owner rules, `SPEC.md` is untouched and Phase 5 builds only against approved Musts (`M1`–`M14`, `M19`–`M21`).

---

## 1. Executive Summary of Findings

1. **Baseline Build & Test Verification on Linux (`main` @ `963ad6d6`)**:
   - `cargo fmt --all -- --check`: PASS (`exit 0`)
   - `cargo clippy --workspace --all-targets --all-features -- -D warnings`: PASS (`exit 0`)
   - `cargo test --workspace --all-features -- --skip real_mdns_finds_a_fake_hub_on_loopback`: **1,289 passed, 0 failed** (`uncharted_core`: 595, `uncharted_runtime`: 433, `uncharted-app`: 189, `uncharted_cli`: 72)
   - `cargo test --manifest-path android/apk/Cargo.toml`: **33 passed, 0 failed**
   - `python3 packaging/licence_check.py apple`: PASS (`exit 0`)
   - `python3 -m unittest discover -s tests -p "test_*.py"`: **2 errors** in `tests/test_apprun.py` (`test_rust_faces_are_cleaned_too`, `test_earlier_diagnostic_copy_is_kept_when_the_value_is_empty`) on Debian 12 (`glibc 2.36`) because `packaging/linux/AppRun:25-34` runs host `getconf GNU_LIBC_VERSION` and exits `1` below `2.38`, while `tests/test_apprun.py:48-65` neither stubs `getconf` on `PATH` nor tests the `glibc < 2.38` refusal (filed as `#1024`).
2. **Documentation Drift & `"doc is wrong"` Findings in `ROADMAP.md` and `docs/code-map.md`**:
   - **Wrong issue numbers in `2026-11-26` checkpoint prose**:
     - `docs/code-map.md:15` cites `#699` for `dump::check` `"1.00"` vs `"01.00"` mismatch; `#699` is CLI `setup client` protocol mismatch, whereas `dump::check` revision mismatch is `#700`.
     - `docs/code-map.md:16,231,235,403` and `ROADMAP.md:113,123` cite `#686` for Linux `package.sh` shipping Cargo's GPU-less `uncharted-run` stub; `#686` is `app::main` after-crash Slot 1 `where.json`, whereas the Linux packaging bug is `#803`.
     - `docs/code-map.md:17,181` and `ROADMAP.md:111` cite `#697` for CLI `setup client` speaking the pre-`UUHUB1` protocol; `#697` is `commands::dispatch` ignoring `Ctx` for `setup`, whereas the pre-`UUHUB1` protocol bug is `#699`.
     - `docs/code-map.md:402` cites `#688` for `install.sh` targeting `spacepepperoni/uncharted_Linux`; `#688` is `app` save-conflict drop, whereas `install.sh` is `#806`.
   - **False technical claims (`doc is wrong`)**:
     - `docs/code-map.md:399` claims Linux `build.sh` builds GPU-linked `uncharted-run`; in fact `build.sh:185` passes `--lib` (`cargo build -q -p uncharted_runtime --lib --release`) and **never** builds the `uncharted-run` binary on Linux.
     - `docs/code-map.md:407` lists `test_ci_manifest.py`; no such file exists (the file is `tests/test_write_ci_manifest.py:1-53`).
     - `docs/code-map.md:101` claims `crates/core` depends on `serde`; `crates/core/Cargo.toml:22-41` has **no `serde` dependency** (only `serde_json`).
     - `docs/code-map.md:215` claims `content` and `display` tests came from deleted `test_content.py` and `test_display.py`; `crates/runtime/tests/content_stops.rs:2` and `crates/runtime/src/display.rs:5` came from C tests `tests/test_content.c` and `tests/test_display.c`.
     - `docs/code-map.md:351` claims `savedata::commit` is at `savedata.rs#L22-L65` and `"guest save ABI is not wired"`; `savedata::commit` is at `crates/runtime/src/savedata.rs:64-103` and all 10 guest save functions are wired in `crates/runtime/src/savedata/guest.rs:514-635,733-745`.
     - `docs/code-map.md:19,395` claims 16 CMake GPU test targets (`shader-preload-test`, `shim-boundary-test`, and 14 others) and 3 Android C++ test suites run nowhere in `build.sh --test` or CI; actually 11 of the 14 Linux-skipped targets (`build.sh:217` `${tests[@]:0:13}`) **do** run on Windows CI (`build.sh:106-113`), leaving 5 CMake targets unexecuted everywhere (`vram-probation-test`, `bind-state-cache-test`, `nv-perf-diag-test`, `shader-preload-test`, `shim-boundary-test`), and `tests/test_android_fex_bridge.cpp` **does** run in `.github/workflows/check.yml:138-142`.
     - `docs/code-map.md:229` claims `cpu_patch` includes `TSC_SCALE` RDTSC scaling (`#428`), whereas `crates/runtime/src/cpu_patch.rs:912-918` (`patch_image`) never enables `NEED_RDTSC` and nothing calls `set_tsc_scale` (`#955`).
3. **Unmapped Files**: `164` tracked code/script/test files in our non-vendored source tree are not named by path or filename in `docs/code-map.md` or `docs/maps/overview.md` (enumerated in Section 4 below and fixed in Phase 2).
4. **Nine Newly Discovered Bugs Filed in Phase 4 (`#1024`–`#1032`)**: See `docs/audits/2026-12-15-problems.md` for full register entries covering `#1024`–`#1032` alongside open architectural/bug issues.
5. **Issue `#1022` Audit Finding (Per-Game Save Folders)**: Confirmed directly in `crates/core/src/saves.rs:30-128,170-290`: `SaveLayout::PerGameSlots` (`saves.rs:206-215`) keeps each game's saves in its own folder (`<user_dir>/Uncharted 1`, `<user_dir>/Uncharted 2`, `<user_dir>/Uncharted 3` for Slot 1, and `<user_dir>/Save slots/<Game Name>/Slot <2..10>` for additional slots) on Linux/macOS/mobile, and `saves::split_saves` (`saves.rs:116-152`) migrates shared title-ID folders into per-game folders, while Windows intentionally uses `SaveLayout::SameAsWindows` (`<user_dir>/savedata/1/<CUSA_ID>` for Slot 1, `saves.rs:212,240-264`, per `#431` brief `docs/work-briefs/431-save-layout.md`) with `migrate_windows_slots` (`saves.rs:266-311`). Note that `saves::split_saves` currently has zero non-test callers on Linux (`#941`), and `app/` ignores `BB_USER_DIR` (`#670`) and Slot 2..10 `where.json` (`#686`).

---

## 2. Step-by-Step Audit Against `ROADMAP.md`

### Stage 0 — Housekeeping & Build Verification (`M6`)

| Step | Description | Verdict | `file:line` Evidence (`main` @ `963ad6d6`) |
|---|---|---|---|
| `0.01` | Repo rename (`uncharted_pc` / `linux` branch -> `Uncharted-Universal` / `main`) | `partly done` | `Cargo.toml:14` and `crates/core/src/logs.rs:41,1261-1283` point to `iannitram/Uncharted-Universal`, but `install.sh:3,9,43` still fetches from `spacepepperoni/uncharted_Linux` (`#806`), `.github/ISSUE_TEMPLATE/bug_report.yml:2,10,25-32,50` targets the old Linux-only Python fork (`#821`), `packaging/linux/package.sh:52-54` writes orphaned `LINUX_BUILD`/`NO_UPDATE_CHECK` (`#872`), and `README.md` / `docs/BUILDING_LINUX.md:56` retain pre-Universal commands (`#729`, `#833`, `#849`). |
| `0.02` | Rust workspace CI check (`check.yml`) on Linux, Windows, macOS beside `build.yml` | `done` | `.github/workflows/check.yml:24-195` runs fmt, clippy, workspace tests (`--all-features`), `relay::contract`, loopback hub, headless `uncharted-app`, and MSYS2 CLANG64 `x86_64-pc-windows-gnullvm` tests across Linux, Windows, and macOS. |
| `0.03+` (`#859`, `#860`, `#885`, `#887`, `#889`–`#892`, `#898`, `#903`, `#904`, `#908`, `#909`, `#913`) | Audit-identified CI, shader, container, and test-harness verification steps (`ROADMAP.md:107`) | `not started` | Verified unimplemented: `build.sh:217` still slices `${tests[@]:0:13}` skipping 14 built Linux GPU tests (`#909`), `gpu/CMakeLists.txt:404` builds `image-sample-dref-grad-test` without `-UNDEBUG` (`#634`), `tests/test_motion_shaders.cpp:12-62` runs no `spirv-val` (`#887`), `build.yml:254` leaves `BB_PGO_MAX_UNMATCHED` unset (`#909`), and `tools/ci_unittest.py:1-51` runs only on Linux (`#913`), failing `test_apprun.py` on `glibc < 2.38` (`#1024`). |

### Stage 1 — Engine Core (`crates/core`, `M5`, `M7`, `M9`, `M11`–`M13`, `M18`–`M21`)

| Step | Module | Verdict | `file:line` Evidence (`main` @ `963ad6d6`) |
|---|---|---|---|
| `1.01` | `error`, `platform` | `done` | `crates/core/src/error.rs:14-118`, `crates/core/src/platform.rs:17-352`, `crates/core/src/platform/private_acl.rs:1-457` (unused `not_built` helpers remain at `lib.rs:14,20` and `error.rs:116`, `#865`). |
| `1.02` | `sfo` | `done` | `crates/core/src/sfo.rs:7-120` (bounds-checked PSF reader, synthetic fixtures `sfo.rs:161-248`). |
| `1.03` | `games` & revision gate | `partly done` | `crates/core/src/games.rs:14-135` (`SUPPORTED` lists `"01.00"` for U1/U2/U3 at `games.rs:82`; `title_region` at `games.rs:100-108` still returns `Error::NotBuilt`, `#865`). |
| `1.04` | `pkg` | `partly done` | `crates/core/src/pkg.rs:27-427` implemented and unit-tested (`pkg.rs:514-735`), but has **zero non-test callers** in workspace (`#868`). |
| `1.05` | `dump` check (`#172`) | `partly done` | `crates/core/src/dump.rs:15-152`, wired to CLI `check` (`crates/cli/src/commands.rs:92-102`) and GUI `work.rs:82-85`; diverges from `prepare` on `"1.00"` vs `"01.00"` (`dump.rs:130`), `VERSION` fallback (`dump.rs:93`), single-game dumps (`dump.rs:98-103`), and `sce_module` check (`#700`, `#868`). |
| `1.06` | `content_profile` | `done` | `crates/core/src/content_profile.rs:11-122`; written at `prepare.rs:549-550` and passed as `--content-profile` at `launch.rs:368-376`. |
| `1.07` | `patches` | `partly done` | `crates/core/src/patches.rs:17-675`; `prepare.rs:554-560` writes `patches.bin`, but `launch.rs:356-412` never passes `--patches` (`#866`), `patches.rs:463` rejects `vaddr == 0` (`#705`), and `app/src/main.rs:439` never populates `Lang.patches` for About (`#1027`). |
| `1.08` | `link` (modules) | `done` | `crates/core/src/link.rs:55-84,1185-1484` (`BBPROBE2` -> `BBPROBE5` `boot-linked.bin`; missing `DT_INIT` fallback bug tracked in `#704`). |
| `1.09` | `link` (libc) | `done` | `crates/core/src/link.rs:87-91,652-1035` (`eboot.bin` + `libc.prx` -> `BBPROBE4` `boot-libc.bin`). |
| `1.10` | `prepare` | `partly done` | `crates/core/src/prepare.rs:81-656`; active defects at `prepare.rs:225-229` (double-counted `ELF_HEADER_SIZE`, `#707`), `prepare.rs:486-490,621` (missing `is_collection_title_id` check & omitted `CUSA02826`, `#707`), and `prepare.rs:1179` (`dvdroot_ps4` scan, `#869`). |
| `1.11` | `mods` | `partly done` | `crates/core/src/mods.rs:32-475` implemented with 15 tests (`mods/tests.rs:120-454`), **zero non-test callers** (`#866`). |
| `1.12` | `cheats` | `partly done` | `crates/core/src/cheats.rs:20-380` implemented with 18 tests (`cheats.rs:489-751`), **zero non-test callers** (`#866`). |
| `1.13` | `trophies` | `partly done` | `crates/core/src/trophies.rs:35-963`; wired to CLI `prepare` (`commands.rs:176-184`), `launch.rs:394-399`, and `app/src/vm/trophies.rs:1-212`, but omitted in `setup::prepare_all` (`setup.rs:199-243`, `#871`) and missing XML depth pre-check (`trophies.rs:475`, `#710`). |
| `1.14` | `render_size` | `partly done` | `crates/core/src/render_size.rs:17-879`; `automatic_size` and `game_res_env` are active, whereas `boot-res-<W>x<H>.bin` (`prepare.rs:561-579`) and `deck_720p_patches` (`render_size.rs:579-684`) are unwired (`#866`, `#870`). |
| `1.15` | `run_env` & `launch_settings` | `partly done` | `crates/core/src/run_env.rs:12-206` and `crates/core/src/launch_settings.rs:9-153`; omits `stereo_mode` in `has_display_values` (`launch_settings.rs:39`, `#703`) and `BB_FRAME_GEN_MULTIPLIER` (`#867`). |
| `1.16` | `profile` | `done` | `crates/core/src/profile.rs:13-173` (6 built-in profiles; Android hardware string omits Google Tensor Mali, `#826`). |
| `1.17` | `saves` & relay manifest | `done` | `crates/core/src/saves.rs:30-597` (`PerGameSlots` vs `SameAsWindows`, `relay_manifest`, slot 1..10 CRUD; confirms `#1022`). |
| `1.18` | `savecard` | `done` | `crates/core/src/savecard.rs:25-173` (`read_card`, `latest`, `side_by_side`). |
| `1.19` | `backup` | `done` | `crates/core/src/backup.rs:14-92` (`backup_saves`, `list`, `prune`, keep 10). |
| `1.20` | `update` | `partly done` | `crates/core/src/update.rs:16-83` implemented and tested (`crates/core/tests/update.rs:67-232`), **zero non-test callers** (`#872`). |
| `1.21` | `vdf` & `steam` | `done` | `crates/core/src/vdf.rs:26-139` and `crates/core/src/steam.rs:18-271` (AppImage `$APPIMAGE` caller path bug tracked in `#691`). |
| `1.22` | `artwork` | `partly done` | `crates/core/src/artwork.rs:41-376` (`render` and `generate_collection_art` wired; `render_custom` unused; M16 dump button-prompt sheet generator not built, `#863`, on M16 hold). |
| `1.23` | `bundle` & `fleet` | `partly done` | `crates/core/src/bundle.rs:16-563` and `crates/core/src/fleet.rs:14-179`; `bundle::manifest`/`install` have no production callers and `app/src/main.rs:1217` passes `(None, &[])` disabling Continue drift warnings (`#857`). |
| `1.24` | `recipe` | `partly done` | `crates/core/src/recipe.rs:23-325`; `serves` and `chapter_env` are active, while `recipe_for` (`recipe.rs:132-177`) is unused and retains pre-SideStore `INSTALL_BY_CABLE` (`#862`). |
| `1.25` | `launch` | `partly done` | `crates/core/src/launch.rs:33-447`; LoadExec `101` loop and Save Relay wrap work, but `--patches`, mods, cheats, `boot-res` (`#866`) and `BB_RESTART_COMMAND` (`#879`) are unwired. |
| `1.26` | `logs` | `done` | `crates/core/src/logs.rs:18-1296` (`redact`, `crash_line`, 19 `known_issues.json` entries, `playthrough.jsonl`, `issue_text`, `bug_form_url`; `create_report`/`health` CLI exposure in `#806`). |
| `1.27` | `tune` | `done` | `crates/core/src/tune.rs:27-559` (`parse_probe`, `upscalers`, `pick_for`, `parse_bench`, `cards_from`; launcher Settings `Tune` runs `--probe` only, `#857`). |
| `1.28` | `aspect` | `done` | `crates/core/src/aspect.rs:14-188` (pure `u64` integer safe-area, fit-rect, resize decision, and Hor+/Vert+ FOV factors). |

### Stage 2 & Stage 10 — Faces (`crates/cli` & `app/`, `M7`, `M10`, `M16`, `M18`)

| Step | Description | Verdict | `file:line` Evidence (`main` @ `963ad6d6`) |
|---|---|---|---|
| `2.01` | Continue screen brief (`#288`) | `partly done` | `docs/continue-screen.md:1-181` written; line `3` still marked `draft, waiting for the owner's 'approved' on #288`. |
| `2.02` | CLI (`uncharted-universal`, `#316`) | `done` | `crates/cli/src/{main.rs,args.rs,commands.rs,commands/hub.rs,setup.rs}` implements all 10 subcommands (`args.rs` `--` bug `#696`, non-UTF-8 panic `#698`, `setup` `Ctx` bypass `#697`). |
| `2.03` | Slint scaffold | `done` | `app/Cargo.toml:1-33`, `app/build.rs:1-16`, `app/ui/app.slint:540-568`. |
| `2.04` | Continue screen (`#293`) | `partly done` | `app/src/{screen.rs,load.rs,card.rs,play.rs,main.rs}` and `app/ui/app.slint:1344-1608`; open bugs `#669` (silent failed start), `#670` (`BB_USER_DIR` ignored at `main.rs:1187`), `#672` (title over cover art at `app.slint:138-148`), `#688`/`#857` (conflict drop & disabled drift banner at `main.rs:1217`). |
| `2.05` | Guided first run (`#369`) | `partly done` | `crates/core/src/setup.rs:23-671`, `app/src/{firstrun.rs,work.rs,firstrun/text_entry.rs}`, `crates/cli/src/setup.rs:1-403`; open gaps `#674` (step counter at `firstrun.rs:1092-1192`), `#685` (Nextcloud password trim), `#691` (`$APPIMAGE`), `#699` (CLI pre-`UUHUB1`), `#856` (GUI hub serving), and `#1030` (typo port `47120` at `setup.rs:390,397,399` and `firstrun.rs:1213`). |
| `2.06` | Saves and Settings (`#357`, `#444`, `#453`, `#454`) | `partly done` | `app/src/vm/{saves.rs,settings.rs}`, `app/src/{pages_io.rs,settings_store.rs,input_settings.rs}`; open bugs `#642` (1920x1080 pinning), `#687` (1s backup stamp collision), `#690` (`SettingsVm::fit` clobber), `#867` (`BB_FRAME_GEN_MULTIPLIER`), `#882` (English-only strings). |
| `2.07` | After-crash screen (`#343`, `#185`) | `partly done` | `app/src/vm/after_crash.rs:28-308`, `app/ui/app.slint:1867-1882`; active bugs `#686` (reads Slot 1 `where.json` and logs spurious `Ended::Ok` on pre-launch errors) and `#689` (no `ScrollView` at `640x400`). |
| `2.08` | Fleet page (`#340`) | `partly done` | `app/src/vm/fleet.rs:24-210`, `app/ui/app.slint:1800-1863`; records loaded once at startup without auto-upsert (`#857`). |
| `2.09` | About and languages (`#322`, `#379`, `#146`) | `partly done` | `app/src/lang.rs:1-331`, `app/src/vm/about.rs:1-367`, 7 `.po` files; `app/src/main.rs:439` never loads patches for About (`#1027`), and dynamic Rust/Slint strings remain English-only (`#882`). |
| `2.10` | Release builds (`#356`) | `partly done` | `packaging/rust_faces.sh:1-26`, `packaging/{linux,windows}/package.sh`; omits `--features hub` (`#861`), ships Cargo's GPU-less `uncharted-run` stub (`#639`, `#803`), builds Windows faces for MSVC instead of `gnullvm` (`#641`), and `AppRun:39` omits `setup`/`playtest` (`#907`). |
| `2.11` | Retire `launcher/`, `scripts/`, `run.py`, PyInstaller (`#377`) | `done` | Deleted and guarded by `.github/workflows/check.yml:47-57`. |
| `2.12` | Controller navigation & Button prompts choice (`#438`) | `partly done` | `app/src/{input.rs,focus.rs,prompts.rs}` implemented; Trophies double focus ring (`#664`, `app.slint:1906`) and physical device controller checks (`needs-owner-device`; note M16 hold) remain. |
| `10.01` | Pre-1.0 design pass | `not started` | Scheduled last before 1.0 (`#647`, `#664`, `#669`–`#674`, `#689`, `#864`, `#882`). |

### Stage 3 — Runtime to Rust (`crates/runtime` & `src/`, `M7`, `M8`, `M14`, `M16`, `M20`, `M21`)

| Step | Module(s) | Verdict | `file:line` Evidence (`main` @ `963ad6d6`) |
|---|---|---|---|
| `3.01` | `abi` & `build.rs` (`#337`) | `partly done` | `crates/runtime/src/abi.rs:11-175` (`RUNTIME_ABI_VERSION = 9`), `abi/libc.rs:1-732`, `abi/host.rs:1-268`, `build.rs:1-273`; Windows non-loader `resolve_chain` omits `thread`/`fiber` (`abi/host.rs:168-202`, `#714`) and `cbindgen.toml:14` omits `_WIN32` (`#877`). |
| `3.02` | `time`, `rtc` (`#366`) | `done` | `crates/runtime/src/time.rs:1-302`, `crates/runtime/src/rtc.rs:1-748` (handheld check `needs-owner-device`). |
| `3.03` | `sync` (`#361`) | `done` | `crates/runtime/src/sync.rs:1-337`, `sync/{mutex,sema,rwlock}.rs` (`destroy_cond` UAF tracked in `#725`). |
| `3.04` | `content`, `display` (`#367`) | `done` | `crates/runtime/src/content.rs:1-592`, `crates/runtime/src/display.rs:1-1670` (`patch_movie_slots` `>= 4096` overflow `#716`). |
| `3.05` | `trophy` (`#326`) | `partly done` | `crates/runtime/src/trophy.rs:1-1557`; `guest_struct` / `trophy_info` OOB slice bug at `trophy.rs:457-465,880-893` (`#728`). |
| `3.06` | `savedata` & `where.json` (`#360`) | `partly done` | `crates/runtime/src/savedata.rs:1-248`, `savedata/{guest,store}.rs`; `save_icon` buffer validation `#723` and live mid-run `BB_TOGGLE_FILE` chapter-fix push `#881` remain open. |
| `3.07` | `audio` (`#364`) | `done` | `crates/runtime/src/audio.rs:1-1930`, `audio/device.rs:1-247`. |
| `3.08` | `ajm` (`#368`) | `partly done` | `crates/runtime/src/ajm.rs:1-2110` (`LibAtrac9` + `symphonia-bundle-mp3`); `IDENT_INLINE` bounds check `#715` and `cfg(uncharted_loader)` gating `#876` open. |
| `3.09` | `file` (`#359`) | `partly done` | `crates/runtime/src/file.rs:1-1732`, `file/guest.rs:1-311`; `PATH_MAX - 1` truncation before `..` check (`#718`) and split `GUEST_ERRNO` TLS (`#953`) open. |
| `3.10` | `pad` (`#370`) | `partly done` | `crates/runtime/src/pad.rs:1-568`, `pad/{camera,hooks,host,input,read,u2sniper}.rs`; `pad_read` lock-drop TOCTOU (`#722`) and missing `// SAFETY:` comments (`#829`) open. |
| `3.11` | `services`, `kernel` (`#373`) | `partly done` | `crates/runtime/src/services.rs:1-2442`, `kernel.rs:1-2333`; Win32 `SLEEP_TIMER` handle leak (`kernel.rs:581-617`, `#719`) and uninitialized `PLAYGO_CHUNKS` cast (`#724`) open. |
| `3.12` | `memory` (`#325`, `3.17a`) | `partly done` | `crates/runtime/src/memory.rs:1-2548`, `memory/{abi,linux,windows,apple}.rs`; `MemfdHost::pool` fd leak on retry (`#721`) and unwired `AppleHost::claim` (`#396`, `#880`) open. |
| `3.13` | `fiber`, `thread` (`#362`, `3.17a`) | `partly done` | `crates/runtime/src/fiber.rs:1-915`, `thread.rs:1-1220`; `fiber_run_with` pre-claim mutation (`#717`) and `attr_destroy` double-free race (`#726`) open. |
| `3.14` | `cpu_patch`, `red_zone` (`#328`) | `partly done` | `crates/runtime/src/cpu_patch.rs:1-1165`, `red_zone.rs:1-998`, `patch_util.rs:1-319`; `red_zone_patch` runs **before** `cpu_patch_image` in both loaders (`loader/entry.rs:1018-1042`, `src/probe.c:1918-1927`, `#1025`). |
| `3.15` | `os` Windows shims (`#358`) | `partly done` | `crates/runtime/src/os.rs:1-960` (`Description`, `bb_setjmp`/`bb_longjmp`); Windows `utc_offset` bug (`#727`) open. |
| `3.16` / `3.16a` / `3.17a–d` | `loader` & `uncharted-run` (`#457`, `#443`) | `partly done` | `crates/runtime/src/loader.rs:1-770`, `loader/{cli,entry,fault,hooks,image,patches}.rs`, `bin/uncharted-run.rs:1-78`; open bugs `#720` (Windows TEB/thunk red-zone/`allocate_rw`), `#879` (`runtime_restart` `./run.sh`), `#1026` (`runtime_quit` false benchmark crash at `entry.rs:228-230`), and `#1029` (`LinuxDirent64` offset `24` vs `19` at `fault.rs:475-507`). |
| `3.17e` | Delete `src/*.c` & `src/*.h`, retire `bb-probe` & `tools/gpu_capabilities.c` (`#619`, `#877`, `#883`, `#910`–`#912`) | `partly done` | 7 C files deleted in PR `#622`; 6 files remain in `src/` (`probe.c`, `runtime.h`, `compat_win.h`, `cpu_patch.h`, `red_zone.h`, `import_names.inc`), 7 gameplay patches in `src/probe.c:870-1559` still need Rust ports (`#911`), and `tools/gpu_capabilities.c` is still built/packaged (`#883`). |
| `3.18`–`3.22` | M21a–e resolution independence (`#432`–`#436`, `#297`) | `partly done` | `3.18` M21a (`#432`) and `3.21` M21d (`#435`) code complete; `3.19` M21b (`#433`, `ui_composition.h`) and `3.22` M21e (`#436`, `bbport_resize.h`, narrow overlay `#899`) merged awaiting gameplay/portrait checks; `3.20` M21c (`#434`) lacks 3D projection scaling on taller screens (`vk_camera_motion.cpp:184-192`, `#897`) and simulated-window CI screenshots (`#908`). |
| `3.23` | Button prompts (`#439`, M16 — **unapproved SPEC hold**) | `partly done` | `crates/runtime/src/pad/host.rs:31-49` and `gpu/shadps4/video_core/texture_cache/button_prompts.cpp` switch glyphs live; setup-time dump icon-sheet generator (`#863`) is unbuilt and held pending owner M16 re-approval. |

### Stages 4, 5, 6, 7, 8, 9 — Hubs, Platforms & Save Relay

| Step | Description | Verdict | `file:line` Evidence (`main` @ `963ad6d6`) |
|---|---|---|---|
| `4.01`–`4.05` | Build hubs: mDNS discovery, SPAKE2 pairing, sealed bundle & game-data transfer, fleet records, CLI `hub`/`fleet` | `partly done` | `crates/core/src/hub.rs:1-2793`, `hub/{discovery,service}.rs`, `crates/cli/src/commands/hub.rs:1-643`; open blockers `#699` (CLI `setup client` protocol), `#701` (bare relative path `parent()`), `#856` (GUI hub serving), `#857` (`bundle.txt`/`fleet.txt`), `#861` (`rust_faces.sh:16` omits `--features hub`), `#905` (end-to-end `shaders/` translation pipeline), and `#1030` (`47120` typo). |
| `5.01`–`5.02` | SteamOS handhelds (Strix Halo tablet hub & AMD handheld 1.0 playthroughs/soak) | `partly done` | Profiles (`crates/core/src/profile.rs:28-80`) and Strix Halo U1–U3 boots (`ROADMAP.md:131`) exist; full 1-hour Game Mode runs, M5 power/FPS soak, and U2/U3 handheld playthroughs (`#77`, `#78`, `#63`, `#64`, `#109`, `#111`, `#112`) are `needs-owner-device`. |
| `6.01`–`6.02` | Windows desktop CI & 1-hour play per game (`M6`, `M14`) | `partly done` | `check.yml:162-194` builds and tests `x86_64-pc-windows-gnullvm`; release zip still ships top-level Cargo `uncharted-run.exe` stub (`#639`) and MSVC faces (`#641`), `vk_dlss.cpp`/`vk_xess.cpp` miss `bin/` DLLs (`#780`), `emulator_settings.h:42-60` freezes startup frame caps (`#1028`), `StereoAnaglyph` lacks red/cyan composition (`#1031`), U3 hangs in `PipelineCache::AcquireClaim` (`#667`), and 1-hour desktop controller runs are `needs-owner-device`. |
| `7.01`–`7.09` | Android (`M17`, **1.x after 1.0**) | `partly done` / `7.06` & `7.09` `not started` | `7.02` (`check.yml:196-225`) is `done`; `7.01`, `7.03`–`7.05`, `7.07`, `7.08` are `partly done` (`android/components.lock.json:44-47` 404s on `v1.0.0-rc.2` `#682`, `GameDownload.java` bypasses `save-relay` `#852`, `Home.java:360` reads `"outcome"` instead of `"action"` `#678`, `SharedTokenProvider` is exported unprotected and `pushSaves` is unwired `#1032`); `7.06` and `7.09` (`#620`) are `not started`. |
| `8.01`–`8.13` | Mac, iPhone & iPad (`M15`, `M16`, `M18` — **8.01/8.02 done; M15/M16/M18 items on owner SPEC re-approval hold**) | `8.01`/`8.02` `done`; `8.03`–`8.06`, `8.12` `partly done`; `8.08`–`8.10`, `8.13` `not started` | `8.01`/`8.02` (`check.yml:134-141,227-254`) pass in CI; `crates/recomp` (`8.03`, `#396`) emits macOS `.dylib` only without static `.a` iOS archive (`#874`) or `prepare` integration (`#873`); Metal Route A (`8.04`, `#408`) has probes only (`#884`, `#886`, `#888`, `#893`, `#894`, `#901`, `#906`); `apple/ios/App/TitleViewController.swift:44` disables Play (`8.05`, `#409`), links no `GameController` (`8.06`, `#410`), and has no `8.13` download prompt (`#523`, `#858`). |
| `9.01`–`9.05` | Save Relay everywhere (`M18` — **unapproved SPEC hold for 2026-11-18/23 changes**) | `9.01`/`9.05` `done` (code/CI); `9.03`/`9.04` `partly done`; `9.02` `not started` | Linux/Windows/macOS/iOS pin `v1.0.0-rc.3`; `RelayHost.swift` has zero callers in the iOS app UI (`SettingsViewController.swift:40`, `#858`), Mac Developer ID signing (`#252`) and cross-device 1.0 round trip (`9.02`) remain open. |

---

## 3. Map Entries in `docs/code-map.md` & `ROADMAP.md` Pointing at Nothing or Wrong Targets

1. `docs/code-map.md:407` -> `test_ci_manifest.py` (does not exist; actual path is `tests/test_write_ci_manifest.py`).
2. `docs/code-map.md:399` -> Claims Linux `build.sh` builds GPU-linked `uncharted-run` (`build.sh:185` passes `--lib`, producing only `libuncharted_runtime.a`).
3. `docs/code-map.md:215` -> Cites deleted `test_content.py` and `test_display.py` (actual historical sources were `tests/test_content.c` and `tests/test_display.c`).
4. `docs/code-map.md:351` -> Links `crates/runtime/src/savedata.rs#L22-L65` and states `"guest save ABI is not wired"` (`savedata::commit` is at `savedata.rs:64-103` and guest save ABI is wired in `savedata/guest.rs:514-635`).
5. `docs/code-map.md:101` -> Lists `serde` as a `crates/core` dependency (`crates/core/Cargo.toml` does not depend on `serde`).
6. `docs/code-map.md:19,395` -> Misstates CMake/Android unexecuted test counts (11 of the 14 Linux-skipped CMake tests run on Windows; `test_android_fex_bridge.cpp` runs on Ubuntu in `check.yml:138-142`).
7. `docs/code-map.md:15,16,17,181,231,235,402,403` & `ROADMAP.md:111,113,123` -> Misnumbered issue links (`#699` instead of `#700` for `dump::check`; `#686` instead of `#803` for Linux `uncharted-run` stub; `#697` instead of `#699` for `setup client` `UUHUB1`; `#688` instead of `#806` for `install.sh`).
8. `.github/workflows/build.yml:16,18` -> `paths-ignore` names non-existent `.github/workflows/sync-upstream.yml`.
9. `shell.nix:1` -> Names deleted `native_probe/shell.nix` and `native_probe/run.sh`.
10. `crates/runtime/src/loader/entry.rs:251-263` -> `runtime_restart()` falls back to deleted `./run.sh` (`#879`).
11. `gpu/shim/window.cpp:69` -> `SetWindowIcon()` searches deleted `launcher/uncharted.ico` (`#902`).
12. `tools/{try.py,missing.py,import_names.py,restart.sh,soak.sh}` -> Invoke deleted `scripts/*.py` and `run.sh`.

---

## 4. Tracked Source, Script & Test Files Omitted from `docs/code-map.md` (`164` Files)

Every non-vendored code/script/test file below existed on `main` @ `963ad6d6` without being named in `docs/code-map.md` or `docs/maps/overview.md` (all are added to `docs/code-map.md` in Phase 2):

- `android/apk/java/org/saverelay/SaveRelay.java` (`77` lines)
- `android/apk/java/org/saverelay/SaveRelayHost.java` (`13` lines)
- `android/apk/java/org/saverelay/SaveRelayResponse.java` (`28` lines)
- `android/apk/java/org/uncharted/universal/DropboxAuth.java` (`364` lines)
- `android/apk/java/org/uncharted/universal/GameDownloadJob.java` (`48` lines)
- `android/apk/java/org/uncharted/universal/GameInfo.java` (`107` lines)
- `android/apk/java/org/uncharted/universal/Home.java` (`442` lines)
- `android/apk/java/org/uncharted/universal/Relay.java` (`368` lines)
- `android/apk/java/org/uncharted/universal/Screen.java` (`136` lines)
- `android/apk/java/org/uncharted/universal/SharedTokenProvider.java` (`72` lines)
- `android/apk/src/lib.rs` (`17` lines)
- `android/driver_loader.cpp` (`507` lines)
- `android/fex_bridge.h` (`81` lines)
- `android/save_relay_bridge.h` (`279` lines)
- `android/synthetic/fex_smoke.h` (`80` lines)
- `app/src/firstrun/tests.rs` (`901` lines)
- `app/src/screen/tests.rs` (`732` lines)
- `app/src/vm/after_crash/tests.rs` (`361` lines)
- `app/src/vm/saves/tests.rs` (`284` lines)
- `app/src/vm/settings/tests.rs` (`576` lines)
- `apple/ios/App/AppDelegate.swift` (`22` lines)
- `apple/ios/App/AppLog.swift` (`31` lines)
- `apple/ios/App/GameConfig.swift` (`32` lines)
- `apple/ios/App/RelayHost.swift` (`191` lines)
- `apple/ios/App/SceneDelegate.swift` (`19` lines)
- `apple/ios/App/SettingsViewController.swift` (`62` lines)
- `apple/ios/App/TitleViewController.swift` (`66` lines)
- `crates/cli/src/args.rs` (`116` lines)
- `crates/cli/src/commands/tests.rs` (`1493` lines)
- `crates/cli/src/fixtures.rs` (`77` lines)
- `crates/core/src/launch/tests.rs` (`914` lines)
- `crates/core/src/lib.rs` (`68` lines)
- `crates/core/src/link/tests.rs` (`1589` lines)
- `crates/core/src/mods/tests.rs` (`455` lines)
- `crates/core/src/prepare/tests.rs` (`951` lines)
- `crates/core/src/relay/tests.rs` (`485` lines)
- `crates/core/src/saves/tests.rs` (`775` lines)
- `crates/core/src/setup/tests.rs` (`692` lines)
- `crates/core/src/shader_preload/tests.rs` (`300` lines)
- `crates/core/src/steam/tests.rs` (`419` lines)
- `crates/core/tests/bench.rs` (`173` lines)
- `crates/core/tests/chapter_fixes.rs` (`233` lines)
- `crates/core/tests/known_issues.rs` (`260` lines)
- `crates/core/tests/logs_report.rs` (`304` lines)
- `crates/core/tests/overlay_widget_order.rs` (`280` lines)
- `crates/core/tests/playthrough.rs` (`219` lines)
- `crates/core/tests/skeleton.rs` (`71` lines)
- `crates/core/tests/u3_readback_default_off.rs` (`194` lines)
- `crates/recomp/src/lib.rs` (`24` lines)
- `crates/recomp/src/pipeline.rs` (`457` lines)
- `crates/recomp/src/tools.rs` (`43` lines)
- `crates/runtime/src/ajm/tests.rs` (`1031` lines)
- `crates/runtime/src/cpu_patch/tests.rs` (`661` lines)
- `crates/runtime/src/file/tests.rs` (`1030` lines)
- `crates/runtime/src/lib.rs` (`121` lines)
- `crates/runtime/src/pad/camera.rs` (`985` lines)
- `crates/runtime/src/pad/device_tests.rs` (`1594` lines)
- `crates/runtime/src/red_zone/tests.rs` (`446` lines)
- `crates/runtime/src/savedata/store_tests.rs` (`498` lines)
- `gpu/dlss_bridge/bbport_dlss_bridge.cpp` (`482` lines)
- `gpu/dlss_bridge/bbport_dlss_bridge.h` (`112` lines)
- `gpu/shim/bbport_copy.cpp` (`307` lines)
- `gpu/shim/bbport_copy.h` (`45` lines)
- `gpu/shim/bbport_dlss_policy.h` (`95` lines)
- `gpu/shim/bbport_focus_fix.h` (`25` lines)
- `gpu/shim/bbport_movie.cpp` (`304` lines)
- `gpu/shim/bbport_movie.h` (`62` lines)
- `gpu/shim/bbport_nan_guard.h` (`30` lines)
- `gpu/shim/bbport_overlay.h` (`56` lines)
- `gpu/shim/bbport_resize.h` (`104` lines)
- `gpu/shim/bbport_settings.cpp` (`731` lines)
- `gpu/shim/bbport_settings.h` (`217` lines)
- `gpu/shim/bbport_video_pacing.h` (`113` lines)
- `gpu/shim/bbport_write_log.h` (`19` lines)
- `gpu/shim/common/debug.h` (`28` lines)
- `gpu/shim/common/logging/log.h` (`45` lines)
- `gpu/shim/core/address_space.h` (`26` lines)
- `gpu/shim/core/bloodborne_re.h` (`14` lines)
- `gpu/shim/core/debug_state.h` (`43` lines)
- `gpu/shim/core/debugger.h` (`7` lines)
- `gpu/shim/core/devtools/widget/gpu_memory.h` (`13` lines)
- `gpu/shim/core/emulator_settings.h` (`99` lines)
- `gpu/shim/core/file_sys/fs.h` (`74` lines)
- `gpu/shim/core/libraries/invitation_dialog/invitation_dialog.h` (`37` lines)
- `gpu/shim/core/libraries/kernel/file_system.h` (`30` lines)
- `gpu/shim/core/libraries/kernel/kernel.h` (`15` lines)
- `gpu/shim/core/libraries/kernel/memory.h` (`9` lines)
- `gpu/shim/core/libraries/kernel/threads/pthread.h` (`63` lines)
- `gpu/shim/core/libraries/libs.h` (`22` lines)
- `gpu/shim/core/libraries/rtc/rtc.h` (`96` lines)
- `gpu/shim/core/memory.h` (`35` lines)
- `gpu/shim/core/signals.h` (`45` lines)
- `gpu/shim/core/tls.h` (`2` lines)
- `gpu/shim/core/user_manager.h` (`56` lines)
- `gpu/shim/core/user_settings.h` (`17` lines)
- `gpu/shim/equeue_request_gate.h` (`32` lines)
- `gpu/shim/imgui/invitation_prompt_layer.h` (`35` lines)
- `gpu/shim/imgui/renderer/imgui_core.h` (`12` lines)
- `gpu/shim/imgui/renderer/texture_manager.h` (`12` lines)
- `gpu/shim/imgui/shadnet_notifications_layer.h` (`52` lines)
- `gpu/shim/tracy/Tracy.hpp` (`29` lines)
- `gpu/shim/tracy/TracyVulkan.hpp` (`10` lines)
- `gpu/shim/vertex_input_deny.cpp` (`55` lines)
- `gpu/shim/vertex_input_deny.h` (`11` lines)
- `tests/apple_metal/expected_crc.py` (`60` lines)
- `tests/apple_nojit/backend_bbcpu.c` (`137` lines)
- `tests/apple_nojit/nojit_abi.h` (`31` lines)
- `tests/apple_nojit/test_nojit.c` (`144` lines)
- `tests/paths.py` (`55` lines)
- `tests/portable.h` (`65` lines)
- `tests/recomp/fixture.rs` (`323` lines)
- `tests/recomp/host.c` (`104` lines)
- `tests/test_bind_state_cache.cpp` (`162` lines)
- `tests/test_button_prompts.cpp` (`78` lines)
- `tests/test_camera_motion.cpp` (`135` lines)
- `tests/test_clear_state_and_submit_waits.cpp` (`32` lines)
- `tests/test_dlss_policy.cpp` (`64` lines)
- `tests/test_eop_matcher.c` (`258` lines)
- `tests/test_flip_handback.cpp` (`409` lines)
- `tests/test_fsr4_assets.py` (`80` lines)
- `tests/test_gfx_menu_profiles.cpp` (`196` lines)
- `tests/test_gpu_runtime_stubs.cpp` (`40` lines)
- `tests/test_image_sample_dref_grad.cpp` (`199` lines)
- `tests/test_macro_mip_tiling.cpp` (`65` lines)
- `tests/test_measure_u3_readback.py` (`347` lines)
- `tests/test_motion_history.cpp` (`113` lines)
- `tests/test_motion_shaders.cpp` (`62` lines)
- `tests/test_movie_scaling.cpp` (`245` lines)
- `tests/test_nan_guard.cpp` (`154` lines)
- `tests/test_nv_perf_diag.cpp` (`99` lines)
- `tests/test_runtime.py` (`18` lines)
- `tests/test_runtime_resize.cpp` (`90` lines)
- `tests/test_settings_default.cpp` (`54` lines)
- `tests/test_settings_roundtrip.cpp` (`240` lines)
- `tests/test_shader_preload.cpp` (`143` lines)
- `tests/test_shader_scalar_64.cpp` (`173` lines)
- `tests/test_shared_memory_bounds.cpp` (`147` lines)
- `tests/test_shim_boundary.cpp` (`58` lines)
- `tests/test_signal_flip_gate.cpp` (`45` lines)
- `tests/test_small_readback_batch.cpp` (`127` lines)
- `tests/test_stage_specialization_start.cpp` (`69` lines)
- `tests/test_stereo.cpp` (`117` lines)
- `tests/test_tiny_readback.cpp` (`63` lines)
- `tests/test_u2_stall_guards.cpp` (`70` lines)
- `tests/test_ui_composition.cpp` (`98` lines)
- `tests/test_upscaler_support.cpp` (`190` lines)
- `tests/test_vertex_input_deny.cpp` (`36` lines)
- `tests/test_video_pacing.cpp` (`120` lines)
- `tests/test_videodec_recovery.cpp` (`215` lines)
- `tests/test_vram_fallback.cpp` (`95` lines)
- `tests/test_vram_probation.cpp` (`156` lines)
- `tests/test_wait_backoff.cpp` (`63` lines)
- `tests/test_write_ci_manifest.py` (`53` lines)
- `tools/bridge_helper/bridge_helper.c` (`205` lines)
- `tools/fsr4cap/analyze.py` (`44` lines)
- `tools/fsr4cap/build_assets.sh` (`61` lines)
- `tools/fsr4cap/capture.c` (`488` lines)
- `tools/fsr4cap/capture.h` (`14` lines)
- `tools/fsr4cap/capture_all.sh` (`23` lines)
- `tools/fsr4cap/compare.py` (`26` lines)
- `tools/fsr4cap/extract.py` (`132` lines)
- `tools/fsr4cap/fsr4cap.c` (`332` lines)
- `tools/fsr4cap/postpass_lds.py` (`185` lines)
- `tools/fsr4cap/rootsig.c` (`61` lines)

## 7. Pre-Build Peer Repository Swarm Scan (`PEERS.md` + GitHub Ecosystem, `2026-12-15`)

- **CRITICAL LICENCE QUARANTINE (`2026-12-15T11:08Z`)**: On `2026-12-15`, `bloodborne-native/bloodborne-runtime` (`d415d5184071`), `bloodborne-recomp` (`fd9a2213b6d6`), `bloodborne-mac` (`d32b9035cdc1`), and `bloodborne-ios` (`2491c432c9e3`) switched their root `LICENSE` to `GPL-3.0-or-later`. Under `PEERS.md` and `packaging/licence_check.py` (which excludes `GPL-3.0`/`LGPL-3.0` repo-wide and `Apache-2.0` under `apple/`), all `bloodborne-native` imports MUST stay frozen strictly prior to `2026-12-15T11:08Z` (`bloodborne-runtime <= 1b0808d6dca5`, `bloodborne-recomp <= 120424b5f6f2`, `bbcpu <= 977fff40838f` `MPL-2.0`), and `tests/apple_nojit/run.sh` (`#1016`) must build from `apple/vendor/bbcpu` instead of `git clone` at `HEAD`.
- **Additional Licence Quarantines (`LEARN` only, zero code copy)**: `iannitram/OOT-Universal` (`GPL-3.0`), `erickmendes22/uncharted-android` (`GPL-3.0`), `emurphy04/LBPPC` (`GPL-3.0`), `oneup03/VRto3D` (`LGPL-3.0`), `MohinShaikh5689/god-of-war-3-ios` (`GPL-3.0`), `willfaust/Madeira` (`GPL-3.0`), and `aenu1/aps3e` (no licence).
- **Licence-Compatible `ADOPT` / Port-to-Rust Candidates Identified**:
  - `Supermedo/uncharted_pc` `0.3.16` (`8b6877be074c`, `GPL-2.0`): `e201dce20db8` (`srt.h` `ReadConstWindowDwords` `256 -> 8192` U2 museum lighting fix), `9c497e2b4fc3` (`shared_memory_barrier_pass.cpp` wave32 rejoin barrier U3 Cartagena exposure fix), `deba616f4adf` (`vector_alu.cpp` bounded `V_MOVREL`), `81245c70c61b` (`BB_READBACK_GUARD`), `18b8e17b1849` + `7abee63a9e73` (U1 Sanctuary async compute chain), `2f36920976c0` (`BB_VIEW_CHUNKS` 2 MiB Windows unmap `#592`).
  - `Mevlock/uncharted_pc-dev` (`GPL-2.0`, `dlss_bridge` `MIT`): PR `#56` `d7064249a250` (`bbport_dlss_bridge.cpp` DLSS-G `mvecScale` `1/w, 1/h` `#155`), `642f82dd7354` (`InRenderSubrectDimensions` clamp), `bf36c3b51567` (`ajm.rs` exact-boundary `RESULT_PARTIAL_INPUT` sound-drop fix), `30190f1518db` (`cache_storage.cpp` `DataBase::Open`/`Close` mutex `#905`/`#1008`), `14ede4fd2d2e` (`ymm0..15` callback thunk spill).
  - `UC-Resurrected/UCMR` (`c7bf1124`, `GPL-2.0`) & `Wooloomooloo2/bloodborne_mac_port` (`9eb3c610e30f`, `GPL-2.0-or-later`): `range_set.h` (`std::map<VAddr, VAddr>` replacing `boost::icl::interval_set` on LLVM 22/23), `e5d9706542c9` (`FitCopyRegion` `CopyImage` clamp), `9be0aadb4a5d` (strided `ObtainBuffer`).
  - `shadps4-emu/shadPS4` (`GPL-2.0-or-later`): `0579998122d9` (`#5771` `IMAGE_SAMPLE_D_CL`), `9c7b73828ba6` (`#5820` texture-cache GC download race `#140`), `da1b59f4ba21` (`#5759` 228x128 `icon0.png` PNG header validation `#723`).
  - `wie-project/PS4Recomp` (`GPL-2.0`): `9c29f65871d5` (read `SAVEDATA_BLOCKS` from `param.sfo` in `sceSaveDataDirNameSearch`, fixing hardcoded `32768`-block 8-save quota saturation in `crates/runtime/src/savedata/guest.rs:534`) and `0c2ab2223358` (quit write drain `#1023`).
  - `ARMSX2/ARMSX3` (`6e2d86b9efcf`, `GPL-2.0`): Vulkan red/cyan stereo anaglyph composition (`#1031`); `GNSB/UFC-3-PS4-PORT-LINUX-WINDOWS` (`4f128a57c99c`, `GPL-2.0`): `bbport_overlay.cpp` `icon->GetTexRef()` trophy toast fix.
  - Sibling `MIT` repos: `iannitram/save-relay` (`0d2a04f80138`, `SaveRelaySession` JNI/FFI `#852`/`#1032`), `iannitram/universal-libs` (`f393f7c5ffb8`, `universal-macos` / `universal-android`), `iannitram/ACNH-Universal` (`d970317be364`, `bundle::recover_install` & deterministic zip normalizer).
