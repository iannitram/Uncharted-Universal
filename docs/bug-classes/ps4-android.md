# PS4-on-Android Bug-Class Catalog (`PA1`–`PA6`, `Universal-Lib`)

_SPDX-License-Identifier: GPL-2.0-only_

Recurring failure modes when running PS4 x86-64 workloads under **FEXCore** and **shadPS4 Vulkan** on Android ARM64 (Snapdragon Adreno/Turnip and Google Tensor Arm Mali).

| ID | Bug Class | Symptom | Mitigation |
|---|---|---|---|
| **PA1** | 16 KB kernel page mismatch | Immediate guest mmap / FEXCore abort on boot | Gate and fail closed on non-4 KB page kernels before guest init |
| **PA2** | Silent Vulkan driver fallback | Severe corruption or device lost on unvalidated stock Adreno | Verify loaded ICD/driver name explicitly; fail closed on mismatch |
| **PA3** | Missing Vulkan 1.3 / Mali feature | Pipeline creation failure or black screen on Tensor Mali | Probe required Vulkan 1.3 features at startup; gate unsupported paths |
| **PA4** | Foldable surface / swapchain churn | Stretched HUD, black bar, or swapchain panic on fold/unfold | Track `2208x1840` (6:5) ↔ `2092x1080` transitions with debounced resize and safe-area anchoring |
| **PA5** | Interrupted first-boot download | Corrupt or partial game files after force-close or battery loss | Resumable byte-range downloads verified by SHA-256 via `iannitram/save-relay` |
| **PA6** | Guest/host memory ceiling & OOM kill | Sudden LMK termination during shader compile or movie playback | Bound concurrent shader threads and keep arena/readback allocations within mobile RAM headroom |
