# Tune/Benchmark Deduplication and Controller Hygiene Plan (`#943`, `#624`, `#167`)

Wave Train 19 — Wave 4 architecture and remediation plan for `iannitram/Uncharted-Universal` (`GPL-2.0-only`).
Read-only audit counterpart: `tools/check_tune_bench_dedup_and_controller_hygiene.py`.
Unit test suite: `tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py`.

---

## 1. `crates/core::tune` vs `app/src/vm/settings.rs` Benchmark Parsing & Upscaler Label Deduplication (`#943`)

**Roadmap context:** Stage 2.06 (see also `#173`).

### Current Divergence
- `crates/core/src/tune.rs` defines:
  - `pub fn bench_from` (line 364)
  - `pub fn cards_from` (line 391)
  - Legacy pre-`#147` `pub fn pick` (line 428), whose `anti_aliasing` and `frame_generation` choices are immediately overwritten by `pick_for`.
  - All three have zero callers outside `crates/core/tests/bench.rs`.
- `app/src/vm/settings.rs::bench_from_reports` (lines 201–223) re-implements `benchmark.json` parsing directly on raw `serde_json::Value` (`r["ended"] == "ok"`, `r["avg_fps"].as_f64()`) without `tune::parse_bench` validation (`game` match, positive finite `avg_fps`, required `seconds`, `frame_ms`, and `vram` fields). Corrupt or `NaN` JSON can therefore poison GUI card selection.
- `app/src/vm/settings.rs` `upscaler_label` (line 297) carries unreachable `"fsr411"` and `"xess"` match arms that are never emitted by `core::tune::upscalers`.

### Remediation Design
1. Extend `tune::BenchReport` / `tune::parse_bench` with slice-based report matching so `bench_from_reports` delegates strictly to `core::tune::parse_bench` instead of raw `serde_json::Value` indexing.
2. Retire unused `pub fn bench_from` and `pub fn cards_from` from `crates/core/src/tune.rs`.
3. Fold legacy `pub fn pick` into `pick_for` after migrating `crates/core/tests/bench.rs` to construct and pass `HardwareReport` directly.
4. Remove unreachable `"fsr411"` and `"xess"` match arms from `upscaler_label`, or source all offered upscaler IDs and display labels from `core::tune::upscalers` as the single source of truth.

### Acceptance Criteria
- `app/src/vm/settings.rs` never parses `r["avg_fps"].as_f64()` without calling `parse_bench`.
- `crates/core/src/tune.rs` no longer exposes unused `pub fn bench_from(` or `pub fn cards_from(`.
- Every upscaler ID matched in `app/src/vm/settings.rs` (`"fsr411"`, `"xess"`, etc.) is also emitted by `crates/core/src/tune.rs`.

---

## 2. Windows ViGEmBus MSI / Elevated Driver Test-Step Hygiene (`#624`)

### Root Cause
During Windows 1.0 Phase 3 (`desktop-3090ti` `live-controllers` step), automated `pip install vgamepad==0.2.0` spawned the bundled ViGEmBus MSI installer (`msiexec.exe`). When interrupted, it left an incomplete `MsiInstaller` transaction (Event Id `1040` without matching `1042`) alongside an orphaned `consent.exe` UAC prompt.

### Policy & Guardrails
1. **No automated driver installation:** Automated scripts and tests under `packaging/windows/`, `tools/`, and `tests/` must **never** invoke `pip install vgamepad`, pin `vgamepad==` for installation, or launch elevated driver MSIs (`msiexec` / ViGEmBus).
2. **Preflight check:** Windows controller automation must pre-check `sc query ViGEmBus` before touching virtual controller tooling:
   - Error `1060` (service not installed) is treated as blocked (`needs-owner-device`), not an automatic install trigger.
3. **Owner-supervised verification:** Any owner-supervised ViGEmBus installer run must verify:
   - Paired `MsiInstaller` Windows Event Log entries: start Event Id `1040` and completion Event Id `1042`.
   - Zero live `msiexec.exe` or `consent.exe` processes remaining before reporting the step clean.

---

## 3. After-1.0 Full-Screen Game Mode Controller Menu Boundary (`#167`)

### Scope & `SPEC.md` Won't `#10` Boundary
- `#167` is explicitly scoped **`after-1.0`** under `SPEC.md` Won't `#10`.
- Before 1.0, do **not** mutate `SPEC.md` or ship a half-wired game-mode menu without an explicit owner `SPEC.md` revision.
- Preserve controller navigation readiness in `gpu/shim/bbport_overlay.cpp` via `ImGuiConfigFlags_NavEnableGamepad`.

### Planned 6-Slice Decomposition (Post-1.0 Promotion)
1. **(a) Menu shell & style:** Build the full-screen shell and visual style in `gpu/shim/bbport_overlay.cpp` (where ImGui gamepad navigation `ImGuiConfigFlags_NavEnableGamepad` is already enabled).
2. **(b) Lifecycle exit codes:** Wire Resume / Quit / Switch-game exit code contract (`Supermedo/uncharted_pc#732`, `#746`).
3. **(c) Saves page:** Connect save slot browsing and actions via `crates/core::saves` + `save-relay` (`#163`, `Supermedo/uncharted_pc#704`).
4. **(d) Trophies page:** Surface trophy status and icons inside the overlay menu.
5. **(e) 3-card live-preview quick settings:** Reuse the 3-card quick-settings model (`#166`) with live preview feedback.
6. **(f) Advanced pad features:** Add SDL3 gyro aiming and opt-in DualSense adaptive triggers, haptics, and light bar support in `crates/runtime::pad` (`Supermedo/uncharted_pc#738`, `#741`, `#744`, `#748`).
