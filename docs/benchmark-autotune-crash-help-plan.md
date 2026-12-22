# Runtime Benchmark AT3 (`BB_BENCHMARK`), Auto-Tune & Crash-Help Plan

> **Refs:** `#173` (AT3 runtime benchmark), `#166` (Auto-tune tracker), `#165` (Crash-help tracker), `#168` (`where.json` + `Crash:`), `#169` (`known_issues.json` matcher), `#171` (hardware probe), `#172` (dump check), `#174` (three display cards), `#175` (seed `known_issues.json`), `#176` (pre-filled report), `#177` (Display page cards), `#178` (per-chapter toggles), `#1026` (`runtime_quit` exit classification)
>
> **Companion Auditor:** `tools/check_benchmark_autotune_and_crash_help.py` (`tests/test_wave47_benchmark_autotune_and_crash_help.py`)

---

## 1. Verified Live Repository State (`3ef278eba77552e9cc27cc93d342ee531421edf6` / `swarm/wave46-roadmap-build-train`)

| Area | Path | Verified State |
| --- | --- | --- |
| Benchmark config & report contract | `crates/runtime/src/benchmark.rs` | Defines validated `BB_BENCHMARK=<seconds>` (`1..=86400`, matching `crates/core/src/run_env.rs` `MAX_BENCHMARK_SECONDS`) and optional `BB_BENCHMARK_GAMEPLAY_TIMEOUT=<seconds>`. |
| Benchmark lifecycle & report writer | `crates/runtime/src/benchmark_run.rs` | Runs `Phase`/`Progress` state machine, drives `uncharted_benchmark_pad` and `uncharted_benchmark_frame`, writes `benchmark.json`, and is invoked per flip from `gpu/shadps4/core/libraries/videoout/driver.cpp`. |
| Scripted pad override | `crates/runtime/src/pad/read.rs`, `crates/runtime/src/pad/host.rs` | `BB_BENCHMARK` replaces the entire pad/keyboard/mouse read with `benchmark_pad()` from `benchmark_run.rs`. |
| GPU VRAM sampling | `gpu/shim/bbport_overlay.cpp`, `gpu/shim/bbport_overlay.h` | `DeviceLocalMemoryMiB()` caches device-local VRAM usage for 1s so per-flip sampling remains cheap. |
| Offline NPID bypass | `crates/runtime/src/services.rs` | Auto-enables offline NPID bypass during `BB_BENCHMARK` unless `BB_OFFLINE_NPID` is explicitly set (prevents Friend Stats modal stall). |
| Auto-tune picker | `crates/core/src/tune.rs` | Implements `parse_probe`, `upscalers`, `pick_for`, `parse_bench`, `bench_from`, and `cards_from` for the three outcome cards: `Handheld 30`, `Balanced 60`, and `Max quality`. |
| Dump validation | `crates/core/src/dump.rs` | Validates PS4 dump headers and fSELF entry tables (`#635` accepts fake-signed SELFs with plain segments; rejects encrypted `0x2` or compressed `0x8` segments). |
| Crash catalog & matcher | `crates/core/src/logs.rs`, `crates/core/data/known_issues.json` | Defines `KnownIssue` (`id`, `signature`, etc.), `redact`, `crash_line`, `playthrough.jsonl` writer, `issue_text`, and `bug_form_url`; `known_issues.json` is present with seeded entries (19 recorded in `docs/audits/2026-12-15-gemini-audit.md`). |
| After-crash UI & `where.json` | `app/src/vm/after_crash.rs`, `crates/runtime/src/savedata/` | Reads `where.json` from the active save-slot folder, matches `Crash:` lines against `known_issues.json`, and appends runs to `playthrough.jsonl`. |
| Settings UI tuning hook | `app/src/vm/settings.rs`, `app/src/pages_io.rs` | Displays `Handheld 30`, `Balanced 60`, and `Max quality` cards; `pages_io.rs` builds `uncharted-universal play <game>` with `BB_BENCHMARK=<seconds>` and `BB_OFFLINE_NPID=1`. |

---

## 2. AT3 Runtime Benchmark Contract (`#173`)

### 2.1 Environment & Lifecycle
- `BB_BENCHMARK=<seconds>`: whole positive decimal integer in `1..=86400`. Invalid values fail fast before guest boot (exit `2` in `crates/runtime/src/loader/entry.rs` and `src/probe.c`).
- `BB_BENCHMARK_GAMEPLAY_TIMEOUT=<seconds>`: optional override for waiting until gameplay begins.
- Stale `<user-dir>/benchmark.json` must be unlinked before each run so a crash or timeout cannot reuse an earlier report.
- `crates/runtime/src/loader/entry.rs` (`#1026`): gate `uncharted_benchmark_crash()` so clean exit (`0`) and `LoadExec` game-switch exit (`101`) are never recorded as `"ended": "crash"`.

### 2.2 `benchmark.json` Schema
Required top-level fields:
- `game`: string game key (`u1`, `u2`, `u3`, or title ID)
- `seconds`: positive integer measured duration
- `settings`: object capturing normalized runtime settings
- `frame_ms`: object containing numeric percentiles `p50`, `p95`, and `p99` (`0 < p50 <= p95 <= p99`)
- `avg_fps`: positive number
- `vram_peak_mib`: non-negative number
- `stalls_over_40ms`: non-negative integer count of frame times `> 40 ms`
- `ended`: terminal state (`"ok"`, `"crash"`, `"timeout"`, etc.)

### 2.3 Repeatability Gate
- Across 3 consecutive runs on identical hardware and settings:
  `spread = (max(avg_fps) - min(avg_fps)) / mean(avg_fps) <= 0.05` (5% max spread).
- Open hardware acceptance: RTX 3090 Ti pass is recorded in `HANDOFF.md` (`avg_fps: 58.24`, `vram_peak_mib: 2674`, `ended: ok`); AMD handheld 20 W soak remains open on `#173`.

---

## 3. Auto-Tune Contract (`#166`)

1. **Outcome Cards (`crates/core/src/tune.rs`, `app/src/vm/settings.rs`):**
   - `Handheld 30`
   - `Balanced 60`
   - `Max quality`
2. **VRAM & Hardware Gates (`#171`, `#174`):**
   - Dedicated VRAM `< 6 GB` (`< 6144 MiB`) gates off frame generation and `4K` output options.
   - Integrated-GPU detection surfaces a user-facing warning rather than silently selecting discrete-GPU defaults.
   - `app/src/pages_io.rs` currently runs `--probe` for Tune; full on-device multi-card `BB_BENCHMARK` stepping remains tracked under `#857` / `#166`.
3. **Dump Check (`#172`):**
   - `crates/core/src/dump.rs` validates dump layout and checks SELF entry flags before first start so encrypted (`0x2`) or compressed (`0x8`) executables produce an actionable error rather than a late loader crash.

---

## 4. Crash-Help Contract (`#165`)

1. **Location Tracking (`#168`, `#686`):**
   - Runtime writes `where.json` atomically on save commits into the active save-slot directory.
   - Known active bug `#686` tracks avoiding hardcoded Slot 1 `where.json` reads and suppressing spurious `Ended::Ok` appends on pre-launch errors.
2. **Catalog Schema (`#169`, `#175`):**
   - `crates/core/data/known_issues.json` stores entries matched by `crates/core/src/logs.rs` (`KnownIssue`).
   - Core matching fields: `id`, `game`, `contains` (or `signature` in Rust struct mapping), `message`.
   - Extended `#175` / `#165` fix metadata: `toggle` (one-click fix flag), `build` (affected build/range), and `issue` (GitHub issue link).
3. **After-Crash Flow (`#176`, `#689`):**
   - `app/src/vm/after_crash.rs` matches the `Crash:` line against `known_issues.json`, offers the one-click fix when present or a redacted pre-filled report (`issue_text` / `bug_form_url`), and appends every run to `playthrough.jsonl`.
   - `#689` tracks adding a `ScrollView` so the after-crash screen fits cleanly at `640x400`.

---

## 5. Verification Command

```bash
python3 tools/check_benchmark_autotune_and_crash_help.py --root . --json
python3 -m unittest tests/test_wave47_benchmark_autotune_and_crash_help.py
```

- Default mode exits `0` and emits a structured JSON/text report of live repo readiness and open gaps.
- `--strict` exits `1` if any required contract check has findings, and `0` when all checks pass cleanly.
