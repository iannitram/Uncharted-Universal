# U2 Jungle Train Physics, Jump Velocity, and Streaming Plan

> **Scope:** Engineering, profiling, and acceptance plan for Wave Train 19 Wave 2 issues **`#115`**, **`#117`**, and **`#109`** (which blocks **`#77`**).
> **License:** `GPL-2.0-only`
> **Companion checker:** `tools/check_u2_train_physics_and_streaming.py`
> **Companion tests:** `tests/test_wave49_u2_train_physics_and_streaming.py`

---

## 1. U2 Jungle Train ~23 FPS Profiling & `>= 20%` Target (`#115`)

### Upstream Context
- **Reports:** `Supermedo/uncharted_pc#633` and `spacepepperoni/uncharted_Linux#47`.
- **Symptom:** Uncharted 2 drops to ~23 FPS during the jungle train sequence versus 45–60 FPS elsewhere at 1080p.
- **Delta to Check First:** Compare `v0.3.9-linux.146` against the `#87`/`#133` draw-pipe readback and raycaster sync commits to isolate whether the stall originates from redundant CPU readbacks, barrier frequency, or guest thread scheduling under heavy train foliage/scrolling geometry.

### Profiling Harness
Use the existing frame-stats and A/B harness without changing default behavior:
- `BB_FRAME_STATS=1` wired in `gpu/` or `crates/runtime` to emit per-frame CPU/GPU timings, draw counts, readback waits, and p99 frame time.
- `tools/soak.sh` for sustained frame-time capture across the jungle train segment.
- `tools/ab.sh` for repeatable baseline vs. candidate A/B comparisons.

### Target Modules
- `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` — readback wait sites, raycaster copy batching, and buffer invalidation churn.
- `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` — draw-pipe barriers, small-buffer readback triggers, and `#115` profiling markers.
- `crates/runtime/src/thread` (roadmap 3.13, replacing legacy `src/runtime_thread.c`) — guest thread contention / wake latency during scene streaming and render-thread handoff.

### Acceptance Gate (`evaluate_jungle_train_ab_gain`)
- Require `>= 3` baseline runs and `>= 3` candidate runs reporting `avg_fps`, `low_1pct_fps`, and `p99_ms`.
- Pass criteria (`verdict == "meets_target"`):
  - `avg_fps` gain **`>= 20.0%`** over baseline mean (e.g., `23.0` FPS -> `>= 27.6` FPS).
  - Zero `low_1pct_fps` regression (`low_1pct_delta >= 0.0`).
- Verification label: `needs-owner-device`.

---

## 2. Steam Deck 30 Hz Jump/Climb Abnormal Launch Speed (`#117`)

### Upstream Context
- **Report:** `spacepepperoni/uncharted_Linux#54`.
- **Symptom:** Abnormal forward launch velocity on box climbs and rock-to-rope leaps in U1 and U2 when running at 30 Hz Steam Deck Gaming Mode, observed after the `#87`/`#133` draw-pipe readback and raycaster copy commits.
- **Hypothesis:** Frame-pacing stalls or altered readback synchronization can spike measured `dt` or desynchronize guest physics timestep queries at 30 Hz, amplifying jump/climb impulse integration.

### Target Modules
- `crates/runtime/src/time.rs` (or `crates/runtime/src/time/mod.rs`, roadmap 3.02) — guest monotonic clock / frame-delta queries and `#117` 30 Hz jump-velocity / raycaster-timestep guard marker.
- `crates/core/src/run_env.rs` (roadmap 1.15) — runtime environment toggle/configuration wiring for timestep/readback bisect diagnostics.
- `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` — raycaster copy sync bisect (`#133`).
- `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` — draw-pipe readback bisect (`#87`).

### Acceptance Gate
- Execute **20 jump/climb attempts in U1** and **20 jump/climb attempts in U2** at 30 Hz Steam Deck Gaming Mode.
- Record abnormal launch counts before and after bisecting `#133` (and `#87` if still reproducing).
- Pass criteria: 0/20 abnormal launches in both U1 and U2 at 30 Hz without regressing 60 Hz traversal feel.
- Verification label: `needs-owner-device`.

---

## 3. U2 `iSubMesh < m_numSubMeshInstances` Streaming Assertion (`#109`, blocks `#77`)

### Upstream Context
- **Reports:** `Supermedo/uncharted_pc#695`, `#479`, and `#401` (4 user reports).
- **Related State:** The U1 side (`#110`) is closed and tied to mesh raycaster copies, which `main` currently executes for U2 only.
- **Blocker:** Blocks `#77` (U2 acceptance milestone).

### Target Modules
- `crates/runtime/src/memory` (roadmap 3.12) — guest memory lifetime and mapping stability during async streaming.
- `crates/runtime/src/loader` (roadmap 3.16) — module/asset mapping lifecycle boundaries.
- `src/probe.c` — temporary diagnostic probe hooks (retained only until Stage 3.17e retirement).
- `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` — mesh raycaster buffer ownership, bounded resource-lifetime tracking, and EOP synchronization diagnostics (`#109`).

### Hard Rule: Never Suppress the Assertion
- Add bounded resource-lifetime and EOP synchronization diagnostics and fix the underlying ownership/sync root cause.
- **Never** suppress, bypass, or hide the `iSubMesh < m_numSubMeshInstances` assertion (no `suppress_isubmesh_assert` or equivalent hack).

### Acceptance Gate
- Complete a **30-minute U2 streaming soak at 60 Hz** with both:
  1. **Cold shader cache** (first-time compilation pressure).
  2. **Warm shader cache** (steady-state streaming cadence).
- Pass criteria: zero `iSubMesh < m_numSubMeshInstances` assertions and zero GPU synchronization hangs across both runs.
- Verification label: `needs-owner-device`.
