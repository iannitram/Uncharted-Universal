# Apple Platform Notes (macOS 1.0 & Retired iOS Shell)

- **macOS 1.0 (`arm64`):** Active desktop target. Uses Metal (`lumen-emu` Route A), `GameController`, `SDL3`, and the AOT recompiler (`crates/recomp`, static `.a` or `-dynamiclib` output outside the repository tree). Per-game `.app` bundles are packaged by `packaging/macos/bundle.sh` with `save-relay` pinned at `v1.0.0-rc.3`.
- **iOS (`apple/ios/`, `apple/build_ios.sh`, `apple/package_ipa.sh`):** Retired on **2026-12-16**. Retained only so legacy CI checks and cross-platform `save-relay` pin audits remain reproducible; active development targets macOS 1.0, Linux, Windows, and Android.
- **License boundary:** All authored files in `apple/` (outside `apple/vendor/`) are `GPL-2.0-only`. Run `python3 packaging/licence_check.py apple` to verify vendor notices and SPDX headers.
