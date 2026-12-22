# Wave Trains Status (Companion Codemap & Roadmap Sync)

> **Purpose:** Authoritative companion codemap and roadmap sync ledger for **Wave Trains 1–9** (`#1149`–`#1156` and stacked Train 9 `swarm/wave39-roadmap-build-train`).
>
> **Why a companion file?** `ROADMAP.md`, `docs/code-map.md`, `PEERS.md`, and `SPEC.md` are intentionally preserved untouched in automated swarm trains due to their large commit histories and high merge-conflict risk across stacked PRs. Note that `docs/ROADMAP.md` is a redirect pointer to root `ROADMAP.md` (per PR `#292`).
>
> **Refs:** `#847`, `#850`, `#854`, `#855`, `#930`, `#933`, `#937`, `#938`, `#941`, `#841`, `#842`, `#843`, `#845`

---

## 1. Live Stacked PR Train Index (Trains 1–9)

| Train | PR | Head Branch | Head SHA | Base Branch | Issues (`Closes` / `Refs`) | Summary |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | [`#1149`](https://github.com/iannitram/Uncharted-Universal/pull/1149) | `swarm/wave31-save-relay-3app-train` | `f4947ad798984f8d7bd5c888d9f8dadcb957b417` | `main` (`013968125466fed56f8553ccbd9ed1682e9fc52d`) | `Closes #819`; `Refs #1148, #249, #250, #251, #252, #917, #1022` | `save-relay/*` three-app Save Relay integration train |
| 2 | [`#1150`](https://github.com/iannitram/Uncharted-Universal/pull/1150) | `swarm/wave32-roadmap-build-train` | `627269325d3ed8ad351e5841322e8d491ab0f6d9` | `swarm/wave31-save-relay-3app-train` | `Closes #824, #829`; `Refs #820, #851` | Android APK driver/docs, core patches & link, pad hooks & U2 sniper (`android/apk/README.md`, `android/apk/src/driver.rs`, `crates/core/src/patches.rs`, `crates/core/src/link.rs`, `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs`) |
| 3 | [`#1151`](https://github.com/iannitram/Uncharted-Universal/pull/1151) | `swarm/wave33-ci-unblock-roadmap-train` | `4556727261c7cde2ec15ce840ad6f59df3cbffac` | `swarm/wave32-roadmap-build-train` | `Closes #837, #932`; `Refs #830` | CI unblock, core delta doc, CLI setup/tests, runtime benchmark (`docs/shadps4-core-delta.md`, `crates/cli/src/setup.rs`, `crates/cli/tests/common/mod.rs`, `crates/cli/tests/cli.rs`, `crates/runtime/src/benchmark.rs`) |
| 4 | [`#1152`](https://github.com/iannitram/Uncharted-Universal/pull/1152) | `swarm/wave34-roadmap-build-train` | `d3f68b33a68092dd9da8fa773efe69831ecde1db` | `swarm/wave33-ci-unblock-roadmap-train` | `Refs #838, #834, #832, #833, #841, #843, #845` | Triage/peer/platform docs and vendor manifest (`docs/shadps4-triage.md`, `docs/apple/metal-peers.md`, `docs/apple/peer-findings-2026-11.md`, `docs/continue-screen.md`, `docs/PKG.md`, `gpu/VENDOR.txt`) |
| 5 | [`#1153`](https://github.com/iannitram/Uncharted-Universal/pull/1153) | `swarm/wave35-roadmap-build-train` | `10d056da323323307945ff636e4ba3ac6b8a2e45` | `swarm/wave34-roadmap-build-train` | `Refs #843, #828, #943, #834, #841, #832` | Metal renderer inventory, keyboard prompts, Vulkan scene resolution & TAA sharpen shader, Linux memory & core tune (`docs/apple/metal-renderer-inventory.md`, `docs/keyboard-prompts.md`, `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`, `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`, `crates/runtime/src/memory/linux.rs`, `crates/core/src/tune.rs`) |
| 6 | [`#1154`](https://github.com/iannitram/Uncharted-Universal/pull/1154) | `swarm/wave36-roadmap-build-train` | `3e999b6f888bbbabb10901a2a56e3e0489dc548c` | `swarm/wave35-roadmap-build-train` | `Refs #921, #853, #850, #250` | App settings file, synthetic FEX smoke probes, trophies doc/code sync, pipeline & Android licenses (`app/src/settings_file.rs`, `android/synthetic/fex_smoke.cpp`, `android/synthetic/fexcore_smoke_entry.cpp`, `crates/core/src/trophies.rs`, `PIPELINE.md`, `android/LICENSES.md`) |
| 7 | [`#1155`](https://github.com/iannitram/Uncharted-Universal/pull/1155) | `swarm/wave37-roadmap-build-train` | `b9c43d0a16bdf5294c1ad1a0c0d38852bdfa49e5` | `swarm/wave36-roadmap-build-train` | `Refs #853, #921, #877, #942` | Android bridge/entry, core language, settings store, runtime C entry, CLI hub command (`android/apk/native/android_bridge.cpp`, `android/apk/src/entry.rs`, `crates/core/src/language.rs`, `app/src/settings_store.rs`, `crates/runtime/c/uncharted_run_main.c`, `crates/cli/src/commands/hub.rs`) |
| 8 | [`#1156`](https://github.com/iannitram/Uncharted-Universal/pull/1156) | `swarm/wave38-roadmap-build-train` | `ca4890dc3c2a3b05cd63e26905d859d3bd4fec89` | `swarm/wave37-roadmap-build-train` | `Refs #847, #850, #841, #842, #843, #845, #854` | Companion status ledger, GPU vendor markers audit, tech-debt plan, Dropbox staging gate, local APK exporter & tests (`docs/wave-trains-status.md`, `docs/gpu-vendor-markers-audit.md`, `docs/tech-debt-wave38-plan.md`, `android/scripts/stage_dropbox_game.sh`, `android/scripts/export_apks.sh`, `tests/test_wave38_stage_dropbox_game.py`, `tests/test_wave38_export_apks.py`) |

**Train 9 (current):** `swarm/wave39-roadmap-build-train` stacked on `swarm/wave38-roadmap-build-train` (`#1156`).

---

## 2. Code Map Delta (`docs/code-map.md` Sync)

File-by-file module mapping for new or substantially updated files across Trains 1–9:

| Module / Area | File Path | Train | Change | Purpose |
| --- | --- | --- | --- | --- |
| `save-relay` | `save-relay/*` | 1 (`#1149`) | Updated | Three-app Save Relay integration (`#819`, `#1148`, `#249`–`#252`, `#917`, `#1022`) |
| `android::apk` | `android/apk/README.md` | 2 (`#1150`) | Updated | Android APK documentation (`#824`, `#829`, `#820`, `#851`) |
| `android::apk` | `android/apk/src/driver.rs` | 2 (`#1150`) | Updated | Android APK runtime driver |
| `android::apk` | `android/apk/native/android_bridge.cpp` | 7 (`#1155`) | Updated | Native JNI/runtime bridge (`#853`, `#921`, `#877`, `#942`) |
| `android::apk` | `android/apk/src/entry.rs` | 7 (`#1155`) | Updated | Rust Android entry point |
| `android::synthetic` | `android/synthetic/fex_smoke.cpp` | 6 (`#1154`) | Updated | Synthetic FEX guest smoke checks |
| `android::synthetic` | `android/synthetic/fexcore_smoke_entry.cpp` | 6 (`#1154`) | Updated | Self-contained FEXCore smoke probe |
| `android::scripts` | `android/scripts/stage_dropbox_game.sh` | 8 (`#1156`) | Modified | Gates Dropbox `game.tar` staging on `--prepared-dir` (`install.json`, `boot-linked.bin`, `content.bin`, `patches.bin`) with `--allow-raw-dump` override (`#854` Finding 2) |
| `android::scripts` | `android/scripts/export_apks.sh` | 8 (`#1156`) | New | Local-only atomic `.partial` → final exporter for `uncharted-u[123]-*.apk` to `${UU_ANDROID_EXPORT:-$HOME/Dropbox/_transfers/Uncharted-Universal/android}` mirroring `apple/export_ipas.sh` (`#854` Finding 1) |
| `android::scripts` | `android/scripts/run_host_cpp_tests.sh` | 9 | New | Host C++17 runner compiling and executing `tests/test_android_vulkan_loader.cpp`, `android/test_save_relay_bridge.cpp`, and optional `android/test_save_relay_real.cpp` (`#855`) |
| `android` | `android/LICENSES.md` | 6 (`#1154`) | Updated | Android third-party license ledger |
| `crates::core` | `crates/core/src/patches.rs` | 2 (`#1150`) | Updated | Game patch management |
| `crates::core` | `crates/core/src/link.rs` | 2 (`#1150`) | Updated | Module/libc linking |
| `crates::core` | `crates/core/src/tune.rs` | 5 (`#1153`) | Updated | Runtime tuning configuration |
| `crates::core` | `crates/core/src/trophies.rs` | 6 (`#1154`) | Updated | Trophy metadata/cache handling (`#850`) |
| `crates::core` | `crates/core/src/language.rs` | 7 (`#1155`) | Updated | Language configuration |
| `crates::core` | `crates/core/src/hub_android.rs` | 9 | Modified | Streaming SHA-256 via `crate::game_download::sha256_file` with symlink/`Error::Hub` guard and >64 KiB chunk test (`#933`) |
| `crates::runtime` | `crates/runtime/src/pad/hooks.rs` | 2 (`#1150`) | Updated | Controller input hooks |
| `crates::runtime` | `crates/runtime/src/pad/u2sniper.rs` | 2 (`#1150`) | Updated | Uncharted 2 sniper input handling |
| `crates::runtime` | `crates/runtime/src/benchmark.rs` | 3 (`#1151`) | Updated | Runtime benchmarking |
| `crates::runtime` | `crates/runtime/src/memory/linux.rs` | 5 (`#1153`) | Updated | Linux memory management |
| `crates::runtime` | `crates/runtime/c/uncharted_run_main.c` | 7 (`#1155`) | Updated | C host runner entry point |
| `crates::cli` | `crates/cli/src/setup.rs` | 3 (`#1151`) | Updated | CLI setup workflow |
| `crates::cli` | `crates/cli/src/commands/hub.rs` | 7 (`#1155`) | Updated | CLI hub command |
| `crates::cli::tests` | `crates/cli/tests/common/mod.rs` | 3 (`#1151`) | Updated | Shared CLI test harness |
| `crates::cli::tests` | `crates/cli/tests/cli.rs` | 3 (`#1151`) | Updated | CLI integration tests |
| `app` | `app/src/settings_file.rs` | 6 (`#1154`) | Updated | Launcher settings file I/O |
| `app` | `app/src/settings_store.rs` | 7 (`#1155`) | Updated | Launcher settings store |
| `gpu` | `gpu/VENDOR.txt` | 4 (`#1152`) | Updated | Vendored upstream provenance manifest |
| `gpu::shadps4` | `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h` | 5 (`#1153`) | Updated | Vulkan scene resolution handling |
| `gpu::shadps4` | `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp` | 5 (`#1153`) | Updated | TAA sharpen compute shader |
| `packaging::windows` | `packaging/windows/msys2-deps.txt` | 9 | New | Shared MSYS2 dependency manifest for Windows build/packaging (`#930`, `#937`, `#938`, `#941`) |
| `packaging::windows` | `packaging/windows/install_msys2_deps.sh` | 9 | New | Installer consuming `packaging/windows/msys2-deps.txt` (`#930`, `#937`, `#938`, `#941`) |
| `docs` | `docs/shadps4-core-delta.md` | 3 (`#1151`) | Updated | Core delta notes against upstream shadPS4 |
| `docs` | `docs/shadps4-triage.md` | 4 (`#1152`) | Updated | shadPS4 triage log |
| `docs` | `docs/apple/metal-peers.md` | 4 (`#1152`) | Updated | Apple Metal peer comparison |
| `docs` | `docs/apple/peer-findings-2026-11.md` | 4 (`#1152`) | Updated | Apple peer findings snapshot |
| `docs` | `docs/apple/metal-renderer-inventory.md` | 5 (`#1153`) | Updated | Metal renderer inventory |
| `docs` | `docs/continue-screen.md` | 4 (`#1152`) | Updated | Continue screen spec/notes |
| `docs` | `docs/PKG.md` | 4 (`#1152`) | Updated | PKG format notes |
| `docs` | `docs/keyboard-prompts.md` | 5 (`#1153`) | Updated | Keyboard prompt mapping docs |
| `docs` | `PIPELINE.md` | 6 (`#1154`) | Updated | Pipeline overview sync |
| `docs` | `docs/wave-trains-status.md` | 8 (`#1156`), 9 | Modified | Companion codemap & roadmap sync ledger updated for Train 8 PR `#1156` and Train 9 |
| `tests` | `tests/test_wave38_stage_dropbox_game.py` | 8 (`#1156`) | New | Unit tests for `android/scripts/stage_dropbox_game.sh` prepared-dir gate |
| `tests` | `tests/test_wave38_export_apks.py` | 8 (`#1156`) | New | Unit tests for `android/scripts/export_apks.sh` CI guard & atomic export |
| `tests` | `tests/test_wave39_android_cpp_runner.py` | 9 | New | Unit tests for `android/scripts/run_host_cpp_tests.sh` syntax, dry-run, and error handling (`#855`) |
| `tests` | `tests/test_wave39_msys2_deps.py` | 9 | New | Unit tests validating `packaging/windows/msys2-deps.txt` and `install_msys2_deps.sh` (`#930`, `#937`, `#938`, `#941`) |
| `tests` | `tests/test_wave39_cross_crate_parity.py` | 9 | New | Cross-crate parity checks across Train 9 targets (`#943`) |

---

## 3. Roadmap & Issue Status Delta (`ROADMAP.md` Sync)

### In Review Across Stacked Trains 1–9

- **Train 1 (`#1149`):** `Closes #819` (in review); `Refs #1148, #249, #250, #251, #252, #917, #1022`.
- **Train 2 (`#1150`):** `Closes #824, #829` (in review); `Refs #820, #851`.
- **Train 3 (`#1151`):** `Closes #837, #932` (in review); `Refs #830`.
- **Train 4 (`#1152`):** `Refs #838, #834, #832, #833, #841, #843, #845`.
- **Train 5 (`#1153`):** `Refs #843, #828, #943, #834, #841, #832`.
- **Train 6 (`#1154`):** `Refs #921, #853, #850, #250`.
- **Train 7 (`#1155`):** `Refs #853, #921, #877, #942`.
- **Train 8 (`#1156`):** `Refs #847, #850, #841, #842, #843, #845, #854`.
- **Train 9 (`swarm/wave39-roadmap-build-train`):** `Refs #855, #930, #933, #937, #938, #941, #943`.

### Already Landed on `main` (prior to Train 8)

- `#821`, `#839`, `#840`, `#844`, `#848`
- `#877` Finding 2 (`crates/runtime/cbindgen.toml`)

---

## 4. `PEERS.md` Delta (Refs `#847`)

Pending updates recorded from issue `#847` (without mutating `PEERS.md` directly during stacked trains):

1. **Remove `(partial)` from shader scalar/conversion imports heading (`PEERS.md:67`):**
   - Current heading: `## Shader scalar and conversion imports (#427, partial)`.
   - All five upstream commits (`#5723`, `#5724`, `#5725` in `scalar_alu.cpp`/`translate.h`, `#5719` in `format.cpp`, and `#5714` in `emit_spirv_atomic.cpp` `FMinMaxFallback`) plus `tests/test_shader_scalar_64.cpp` (`shader-scalar-64-test`) are already imported on `main`.
   - `#427` (PR `#451`, `896ac130`) and `#450` (PR `#472`, `64d657d1`) are merged on `main` and closed (as recorded in `ROADMAP.md:81,143` and `docs/code-map.md:17,45`).
   - Update heading to reflect `#427` and `#450` as imported/closed (device gameplay verification may be noted separately if desired).
2. **Add missing vendored peer forks to `## Imported code` (`PEERS.md:52-59`):**
   - **`Wozzardman/shadp2p`** — vendored into `gpu/shadps4/core/libraries/{network,np}` and `gpu/shadps4/shadnet/` (already tracked in `ROADMAP.md:225-226`, `docs/code-map.md:248`, `README.md:93-94`, and `gpu/VENDOR.txt:5-8`).
   - **`IFreemz/shadPS4-Bloodborne-DLSS-FSR`** — vendored into `gpu/shadps4/core/libraries/videodec/{videodec2,videodec2_impl}.{h,cpp}` and `videodec_error.h` (already tracked in `ROADMAP.md:225-226`, `docs/code-map.md:248`, `README.md:93-94`, and `gpu/VENDOR.txt:5-8`).
   - Include pinned revisions/dates and license notes matching `ROADMAP.md:225-226` and `gpu/VENDOR.txt:5-8`.

---

## 5. `SPEC.md` Delta (Refs `#850`)

Pending spec deltas recorded from issue `#850` (without mutating `SPEC.md` directly during stacked trains):

1. **`SPEC.md:15` — Runtime path (`crates/runtime` vs stale `src/`):**
   - `SPEC.md:15` says the host runtime lives in `src/`.
   - Current tree: the Rust host runtime is `crates/runtime`, and all `src/*.c` files except `src/probe.c` have been deleted.
2. **`SPEC.md:49` — Art generator script name (`launcher/uncharted_art.py`):**
   - `SPEC.md:49` (M20) names `packaging/windows/make_uncharted_art.py` as ported in `#190`.
   - Current tree: `packaging/windows/` contains only `make_icon.py` and `make_uncharted_icon.py`. The script ported and deleted in `#190`/`#377` was `launcher/uncharted_art.py` (`docs/code-map.md:63`).
3. **`SPEC.md:88` & `PIPELINE.md:6` — Windows CMake→Cargo build order:**
   - `SPEC.md:88` claims `crates/runtime`'s build script builds `gpu/` everywhere.
   - Current tree: `crates/runtime/build.rs:133-138` returns early on Windows (`cfg(target_os = "windows")`); on Windows, `gpu/CMakeLists.txt:350-367` builds `gpu/` and invokes `cargo build -p uncharted_runtime`.
   - `PIPELINE.md:6` also contains stale pre-Rust-CLI/pre-runtime wording describing a legacy path with a skeleton CLI.
4. **`SPEC.md:61` — `bbnet` provenance & local edits:**
   - `SPEC.md:61` says `Online play (bbnet stays as upstream has it, untested)` where `SPEC.md:11` defines upstream as `Supermedo/uncharted_pc`.
   - Current tree: `bbnet` (`gpu/shadps4/core/libraries/{network,np}` and `gpu/shadps4/shadnet/`) was vendored from `Wozzardman/shadp2p` (`gpu/VENDOR.txt:7-8`, `gpu/CMakeLists.txt:246-247`, `ROADMAP.md:225`), carries local `bbport:` TUS stub edits in `gpu/shadps4/core/libraries/np/np_tus.cpp:990-1000` and `1143-1150` (`sceNpTusPollAsync` / `sceNpTusWaitAsync`), excludes `np_trophy`/`trophy_ui` in `gpu/CMakeLists.txt:264-265`, and uses custom glue in `gpu/bbnet/bbnet_glue.cpp`.
5. **`SPEC.md:63` & `crates/core/src/trophies.rs:2,18` — Shipped launcher trophies (`#12`):**
   - `SPEC.md:63` still lists `trophies to the launcher (#12)` under `Won'ts (1.0)` / `After 1.0`.
   - `#12` closed via PR `#563`: `trophies` is wired into `crates/cli` `prepare`, `launch::ChildRunner` (`--trophies`), and `app/` `Page::Trophies` (`docs/code-map.md:158`, `ROADMAP.md:20,264`).
   - `crates/core/src/trophies.rs:2,18` also contains stale Won't and deleted `src/runtime_trophy.c` (removed in 3.05) references.
6. **`SPEC.md:63` & `ROADMAP.md:20,264` — Selectable `5120x2160` (`#158`):**
   - Still listed as an unimplemented `After 1.0` Won't, whereas `app/src/vm/settings.rs:33` already includes `"5120x2160"` in `RESOLUTIONS` and `app/src/vm/settings/tests.rs:397-433` verifies selecting it and passing `BB_RESOLUTION=5120x2160`.
   - `#158` should track full display/runtime validation rather than UI selection being unimplemented.

---

## 6. Follow-Up Ledger

- **Already landed `#859` / `#913` commits:** `2c0eceb3` (`#859`) and `c64b48d3` (`#913`) are already on `main` and do not need re-application in Train 9.
- **GPU vendor markers audit:** `docs/gpu-vendor-markers-audit.md` (`#841`, `#842`, `#843`, `#845`).
- **Tech debt plan:** `docs/tech-debt-wave38-plan.md` (`#933`, `#937`, `#938`, `#940`, `#943`).
- **`.apk` zip-scanning & Android release signing follow-up (`#854` Finding 1):** Extending `tools/check_no_game_data.sh:72` to scan `*.apk` archives for ELF/SELF headers, parameterizing `versionName`/`versionCode` and output filenames (`uncharted-<game>-<version>.apk`), and using a single non-ephemeral shared keystore across U1/U2/U3 remain open follow-up items beyond Train 8's local-only `android/scripts/export_apks.sh`.
- **`hub_android` CLI/service wiring (`#854` Finding 2):** Wiring `crates/core/src/hub_android.rs` (`AndroidHubManifest`) into `hub::serve` and `crates/cli/src/commands/hub.rs` remains open follow-up work beyond Train 8's staging gate in `android/scripts/stage_dropbox_game.sh` and Train 9's streaming SHA-256 upgrade (`#933`).
