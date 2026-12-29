# Android Arm Mali & PS4-on-ARM64 Platform Notes (`Universal-Lib`)

_SPDX-License-Identifier: GPL-2.0-only_

Platform reference for running **Uncharted-Universal** on Android ARM64 devices with **Google Tensor (Arm Mali, e.g., Pixel Fold 1 Tensor G2 / Mali-G710)** alongside **Snapdragon (Adreno + Turnip via `libadrenotools`)**.

## Kernel & Page-Size Requirement

- FEXCore requires a **4 KB kernel page size**. Android devices running **16 KB pages** are unsupported and fail closed during startup validation.

## Vulkan Driver Selection

- **Snapdragon / Adreno:** load Turnip explicitly via `libadrenotools` (BSD-2-Clause), verify the loaded driver string, and fail closed rather than silently falling back to unvalidated stock Adreno.
- **Google Tensor / Arm Mali:** bind the system `libvulkan.so` explicitly, validate required Vulkan 1.3 features and extensions up front, and fail closed when any required capability is absent.

## Thin Per-Game APKs & Display Transitions

- Android (1.x) ships as **three separate per-game thin APKs** (`android/apk/` for U1, U2, and U3) with zero bundled game assets.
- On first boot each APK prompts to download prepared game files from Dropbox or Google Drive through `iannitram/save-relay` with resumable transfers.
- Foldable displays (Pixel Fold 1) transition live between inside (`2208x1840`, 6:5) and outside (`2092x1080` / `1080x2092`, ~17.4:9) viewports using M21 safe-area anchoring (`docs/resolution.md`).

## Related Docs

- [../bug-classes/ps4-android.md](../bug-classes/ps4-android.md) — `PA1`–`PA6` Arm Mali + FEXCore bug-class catalog
- [../resolution.md](../resolution.md) — M21 aspect-ratio and live-resize behavior
