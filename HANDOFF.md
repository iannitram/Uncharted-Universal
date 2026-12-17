# Uncharted-Universal Handoff (2026-12-16 — Post-Wave-3 & Spec Approved)

## Hard Rules (Must Follow)
1. **No game data:** Never commit game data, dumps, extracted assets, keys, firmware, or offsets (`tools/check_no_game_data.sh` must pass).
2. **Privacy:** Never write the owner's personal first or last name anywhere; always write `"the owner"`.
3. **Branch safety:** Never push raw unreviewed commits directly to `main`, never force-push, and never delete branches (use PRs + Carbon review + `merge_pull_request`).
4. **Protected files:** Do not edit `.github/workflows/`; never add secrets. (`SPEC.md` and `PIPELINE.md` were explicitly approved on `2026-12-16`; any new Must/Won't change requires owner approval.)
5. **Licensing:** Preserve `GPL-2.0-only` (and upstream `SPDX-License-Identifier`) licence headers.

---

## 2026-12-16 Owner Rulings & Approvals (Active on `main`)
1. **iOS / iPadOS Retired:** *"Take ios builds off the table. Ios dev has been too much of a pain-in-the-ass to be a hobby."* — iOS/iPadOS `.ipa` / SideStore / Simulator device builds are retired from 1.0 and 1.x (`SPEC.md` `Won'ts`); **macOS (Apple silicon)** remains in 1.0 (`M15`, `M16`, `M18`).
2. **Controller (`M16`) Approved:** *"Controller Approved"* — full controller play, hotplug, controller-driven launcher, and setup-generated Xbox/PlayStation/Nintendo button prompts across all four 1.0 devices (AMD handheld, Strix Halo tablet, RTX 3090 Ti desktop, and Mac).
3. **Save Relay (`M18`) Approved for 1.0 (Upstream-Trackable):** *"Yes. Use the save relay repo. Don't write it from scratch. Incorporate it such a manner that will make bringing in upstream save relay fixes/commits/easier. But 1.0, yes"* — incorporate `iannitram/save-relay` through clean upstream-trackable boundaries (pinned release locks/C-FFI/CLI contracts verified by `relay/contract.rs`) so upstream fixes pull in directly.
4. **Android (`M17`, 1.x) Approved with Dropbox & Google Drive via `save-relay`:** *"Android/thin/resuable - Dropbox/Google Drive downloads. Yes. That's part of the save relay code (you may need to rewrite the code and roadmaps for this.)"* — three thin per-game APKs pulling resumable game-file downloads from Dropbox or Google Drive via `iannitram/save-relay` (`#852`).
5. **`SPEC.md` & `PIPELINE.md` Approved (`2026-12-16`):** `SPEC.md` and `PIPELINE.md` are flipped to **approved `2026-12-16`**, lifting the `Track 3` freeze for `M15` (Mac), `M16` (Controller), and `M18` (Save Relay).

---

## Merged Waves on `main` (2026-12-16)
- **Audit & Wave 1 (`#1033`–`#1043`):** Merged into `main` (`#1024`–`#1030`, `#634`, `#696`–`#707`, `#710`, `#716`, `#717`, `#719`, `#724`, `#727`, `#861`, `#869`, `#907`).
- **Wave 2 (`#1046`, `#1052`, and rebased Wave 2 Mixdown superseding `#1044`, `#1045`, `#1047`–`#1051`):** Merged into `main` (`#642`, `#664`, `#669`, `#670`, `#672`, `#674`, `#685`, `#686`, `#688`–`#690`, `#715`, `#718`, `#721`–`#723`, `#725`, `#726`, `#728`, `#780`, `#784`, `#864`, `#865`, `#868`, `#871`, `#879`, `#881`, `#889`, `#890`, `#892`, `#898`, `#902`, `#910`, `#1016`, `#1031`).
- **Wave 3 Stacked Train (Car 1 + Car 2):**
  - **Car 1 (GPU, Benchmark & M21):** Merged into `main` (`#667` `PipelineCache::ScopedClaim` + driver-DLL VEH filtering + lock-free `SignalDispatch`, `#668` `BB_BENCHMARK` auto-`BB_OFFLINE_NPID=1` + `Ended::NoGameplay` + follow-camera hooks, `#885` `SlotVector` hardening, `#887` `spirv-val`, `#891` `PendingFenceValue` shortcut, `#897` M21c tall-screen Vert+ 3D projection scaling, `#899` M21e narrow/portrait overlay clamping, `#903` `OP_NCLAMP` Lavapipe test, `#904` custom border-color sampler key, `#908` 5-aspect + portrait Lavapipe screenshot test).
  - **Car 2 (`#912`):** Merged into `main` (Rust `iced_x86` `patch_eop_tick_wait` in `crates/runtime/src/loader/hooks.rs`, wired into `entry.rs`, and `test_eop_matcher.c`, `test_runtime.c`, `test_boot_smoke.py`, `test_probe.py` decoupled from `src/`).

---

## Next Dev Round — Remaining Unblocked Work to 1.0

### 1. Track 1 Remaining (`M1`–`M14`, `M19`–`M21`)
- **`R1.28` (Hubs & Shader Preload):** `#856` (GUI Build Hub serving & pairing code), `#857` (remaining `bundle.txt`/`fleet.txt` publishing hooks), `#905` (M12 end-to-end `shaders/` + `shader_preload`).
- **`R1.29` (Localization, Docs & Installer):** `#882` (M10 dynamic Rust/Slint localization across `.po` catalogues), `#806` (`install.sh`), `#729`, `#821`–`#850` (docs), `#1023`.
- **`R1.30` (Runtime Remaining):** `#714`, `#720`, `#876` (`cfg(uncharted_loader)` gating), `#173` (device run).
- **`R1.31` (`src/` Deletion / M20):** `#911` (port remaining `src/probe.c` patches to `uncharted-run` & cut desktop play/packaging over from `bb-probe`), `#883` (`tools/gpu_capabilities.c`), `#877` (`uncharted_run_main.c`), `#803`, `#639`, `#641`, `#619` (delete remaining `src/`).
- **`R1.33` (Remaining `M8` GPU Bugs):** `#108`, `#128`–`#130`, `#140`, `#144`, `#154`, `#155`, `#160`, `#733`–`#800`.
- **`R1.34` (Linux LGPL-2.1 FFmpeg):** `#896`.

### 2. Track 3 Unblocked (`M15` Mac Apple Silicon, `M16` Prompts, `M18` Save Relay 1.0)
- **`R3.01` (`M16` Dump Icon-Sheet Prompt Generator):** `#863`, `#439` (`3.23`).
- **`R3.02` (`M15` Mac Recompiler & Packaging):** `#396`, `#862`, `#873`–`#875`, `#878`, `#880` (`8.03`, macOS Apple silicon scope — no iOS `.ipa` builds).
- **`R3.03` (`M15` Mac Route A Metal Renderer):** `#408`, `#884`, `#886`, `#888`, `#893`, `#894`, `#901`, `#906` (`8.04`, macOS ARM64).
- **`R3.04` (`M15`/`M16`/`M18` Mac App, GameController & Upstream-Trackable Save Relay):** `#409` (Mac app half), `#410` (Mac GameController), `#441` (Mac Metal button prompts), `#252` (`9.03` Mac Save Relay), `#859`, `#860`, and 4-device `9.02` Save Relay round trip.

### 3. Owner-Only & Post-1.0 (`1.x`)
- **`.github/workflows/` edits (owner-only):** `#913` (`ci_unittest.py` workflow wiring), `#872` (release `manifest.json` upload), `#909`, and removing/retiring `apple-ios.yml` if desired.
- **Track 2 (`needs-owner-device`):** `5.01` (Strix Halo), `5.02` (AMD handheld), `6.02` (RTX 3090 Ti desktop), `8.05`/`8.06`/`9.02` (Mac + 4-device Save Relay round trip), `10.01` (final design pass).
- **Track 4 (`1.x` Android & Won'ts):** `R4.01`–`R4.02` (Android thin APKs + `#852` rewriting custom `GameDownload.java` onto upstream-trackable `iannitram/save-relay` resumable Dropbox & Google Drive downloads + `#536`/`#895` Tensor/Mali + `#620` full Android game boot), `R4.03` (`8.08` Mac 1-hr soak, `8.10` Mac M21 resize, `#158`, `#167`, `#900`).
