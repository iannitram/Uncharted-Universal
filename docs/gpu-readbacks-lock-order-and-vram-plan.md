# GPU Readback Defaults, Lock Ordering & Small-Card VRAM Plan

> **Wave Train 18 (Wave 4)** — Covers `#191`, `#157`, `#112`, `#111`, and `#140` on `iannitram/Uncharted-Universal` (`GPL-2.0-only`).
> Stacked on `swarm/wave47-roadmap-build-train` @ `604cffaff93b54492eaac4e2ccf657a705551344`.
> All gameplay and device measurements remain `needs-owner-device` (AMD Radeon 780M handheld + RTX 3090 Ti desktop).

---

## 1. U3 Readback Default Inversion & U2 Jungle Cost (`#191`, `#157`)

### 1.1 Owner Ruling vs. Actual Default Behavior (`#191`)

Owner ruling (`2026-11-02`, `#191`): **both** `BB_TINY_READBACK` (aim-and-turret blur fix) and `BB_READBACK_SMALL_BUFFERS` (small-buffer readback fix) stay **OFF by default for Uncharted 3** until measured on both handheld (Radeon 780M) and desktop (RTX 3090 Ti).

However, `#191` documents a critical default inversion between launcher/env setup and C++ GPU code:

| Layer | File / Symbol | Behavior When Unset | Required Fix |
| --- | --- | --- | --- |
| Environment / launcher | `crates/core/src/run_env.rs` (migrated from legacy `run.py` `fix_defaults`, `u3` branch) | Leaves `BB_READBACK_SMALL_BUFFERS` unset for U1/U3 while `BB_TINY_READBACK` is off. | Explicitly emit `BB_READBACK_SMALL_BUFFERS=0` for U3 (and U1 where off) so launcher "Automatic" text matches runtime behavior. |
| Vulkan rasterizer | `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` (`Rasterizer::NoteSmallWrittenBuffers`) | Treats **unset** `BB_READBACK_SMALL_BUFFERS` as **ON** (disabled only when value starts with `'0'`; upstream treats unset as off unless `'1'`). | Change unset fallback to OFF **or** keep explicit `BB_READBACK_SMALL_BUFFERS=0` from `run_env.rs` and document parity. |

Until that parity is enforced, **any baseline OFF measurement MUST pass `BB_READBACK_SMALL_BUFFERS=0` explicitly** on the command line or environment.

### 1.2 Measurement Protocol (`#191`, `#157`)

- **U3 scenes (`#191`):** Cartagena square and Chateau fight.
- **U2 scene (`#157`):** Jungle chapter 2 (where upstream `Supermedo/uncharted_pc#627` reported an RTX 5080 / 7800X3D drop from ~120 FPS to ~55 FPS, and `Supermedo/uncharted_pc#678` reported 15–20 FPS with glitch fixes enabled).
- **Runs:** 3 runs OFF and 3 runs ON per device (same save, same render size, same TDP/power profile, `BB_FRAME_STATS=1`).
- **Metrics recorded per run:** `avg_fps`, `low_1pct_fps`, `p99_ms`, plus visual checks (aim blur at reticle, black/untextured weapons).
- **Decision rule (`tools/check_gpu_readbacks_locks_and_vram.py::evaluate_readback_ab_cost`):**
  - `fps_cost_pct <= 5.0` → `default_on_candidate` (still requires owner confirmation + `CHANGELOG.md` update).
  - `fps_cost_pct > 5.0` → `keep_off_or_location_gate` (use per-chapter/location gating tracked under `#178` / `#157`).

---

## 2. M2 GPU Thread / Flip Lock Ordering (`#112`) & M3 Readback Frame Pacing (`#111`)

### 2.1 Lock-Order Deadlock Prevention (`#112`)

- **Symptom:** Uncharted 2 freezes without crashing at tower puzzles, deaths, cutscenes, and movie transitions; same stall pattern is a lead for U3 video freezes (`#64`).
- **Primary lock sites:**
  - `gpu/shadps4/video_core/buffer_cache/buffer_cache.h` and `buffer_cache.cpp`: `gpu_modified_ranges` and `IsRegionGpuModified`.
  - `gpu/shadps4/video_core/amdgpu/liverpool.cpp` and `landing_gate.h`: flip/label waits interacting with the thread that raised them.
- **Invariants to audit and enforce:**
  1. Never acquire flip/label wait locks while holding the `gpu_modified_ranges` lock.
  2. Snapshot or copy range metadata before yielding/waiting on Liverpool flip or EOP labels.
  3. Soak acceptance (`needs-owner-device`): 30-minute U2 run across chapters 1–2, 13, and tower puzzles at 60 Hz with deaths, checkpoint reloads, and cutscene skips; attach lock-order note / thread dump to `#112`.

### 2.2 U3 Mitigation vs. Open U1 Chapter 3 Coverage (`#111`)

- **U3 already wired on `main` (`dca99bb`):** `BB_READBACK_SMALL_GATE` and `BB_COPY64_EOP_READBACK` are already wired in production defaults (audited at `ef27c862dd15` in `run.py` and `vk_rasterizer.cpp`). Do **not** reimplement the U3 toggle.
- **Remaining open scope:**
  - Uncharted 1 chapter 3 vine/rope-swing physics (legs sinking, bouncing, clipping through rock, falling through map).
  - Replay matrix across **30 Hz** and **60 Hz** with both **Mailbox** and **FIFO** presentation modes (`<= 5 FPS` budget vs `main` with `BB_FRAME_STATS=1`).
  - Related time-step path: `src/runtime_time.c` (Rust target: `crates/runtime` `time`, roadmap 3.02).

---

## 3. Small-Card VRAM Budget & Buffer-Arena Probation (`#140`)

Two peer approaches address GPU memory pressure on `< 6 GB` cards and integrated APUs (Radeon 780M at 540p/720p):

| Peer Approach | Reference Commits | Mechanism | Target Directories | Trade-offs |
| --- | --- | --- | --- | --- |
| `drakolordx7` VRAM budget + FSR 3 FG leak fix | `0cdde58e4` (`vk_vram.h`, ~400 lines / 13 files) & `a20187bcd` (`Supermedo/uncharted_pc#700`) | Explicit VRAM eviction budget across buffer/texture caches + bounds FSR 3 frame-generation VRAM growth. | `gpu/shadps4/video_core/buffer_cache/`, `gpu/shadps4/video_core/texture_cache/`, `gpu/shadps4/video_core/renderer_vulkan/vk_instance.*` | Low risk for preventing OOM on `< 6 GB` GPUs; requires eviction-threshold tuning so 720p doesn't thrash. |
| `Mevlock` buffer-arena probation | `2d0b81552` (+77/-9) & `8174c3153` | Defers unmapping returned buffer-arena memory into a probation queue until the GPU fence retires. | `gpu/shadps4/video_core/buffer_cache/`, `gpu/shadps4/video_core/renderer_vulkan/vk_instance.*` | Prevents use-after-unmap GPU faults when reclaiming aggressively; slightly delays peak-to-idle RSS drop by 1–3 frames. |

### Recommended Combined Path

1. Measure baseline 540p and 720p VRAM usage on Radeon 780M (`needs-owner-device`).
2. Adopt `Mevlock`'s fence-retired buffer-arena probation **first** so aggressive eviction cannot trigger GPU page faults.
3. Layer `drakolordx7`'s `vk_vram.h` eviction budget and `a20187bcd` FSR 3 FG growth cap on top of the probation queue.
4. Track static presence via `tools/check_gpu_readbacks_locks_and_vram.py` (report mode exits `0`; `--strict` exits `1` until markers land in `gpu/` and `run_env.rs`).

---

## 4. Audit & Verification Tooling

- Checker: `tools/check_gpu_readbacks_locks_and_vram.py` (`--root`, `--json`, `--strict`)
- Unit tests: `tests/test_wave48_gpu_readbacks_locks_and_vram.py`
- Run locally:
  ```bash
  python3 -m unittest tests/test_wave48_gpu_readbacks_locks_and_vram.py
  python3 tools/check_gpu_readbacks_locks_and_vram.py --root . --json
  ```
