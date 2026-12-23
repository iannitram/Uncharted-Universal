# Waves 102–106: Imported `bbcpu` Semantics, `BB_ONLINE` Gating, and Shim Settings Parity

## Scope & Train Summary

Train 56 (`train/wave102-106-imported-code` -> `main`) prioritizes imported vendor and GPU shim code first across Waves 102–106 (`#928`, `#963`, `#1000`), following merged Trains 53–55 (`#1209` @ `e889b8b9c7f4`, `#1210` @ `36d66cabd176`, and `#1211` @ `64e79dc6c440`).

| Wave | Builder | Targets | Issue | Key Change |
| :--- | :--- | :--- | :--- | :--- |
| 102 | Neon | `x86_sem.h`, `interp.c`, `interp_vec.c`, `rc.h` | `#928` | Shared `bb_x86_*` scalar/SIMD/FP/flag/atomic helpers |
| 103 | Neon | `bbcpu_config.h`, `recomp.c`, `bbrecomp.c` | `#928` | `BBCPU_HOOKED_MAX` & `BB_ENABLE_RECOMP_ANNOTATIONS` gates |
| 104 | Helium | `gpu/CMakeLists.txt`, `gpu/shim/bbgpu.cpp` | `#963` | `option(BB_ONLINE ... OFF)` & offline `bbnet_configure` stub |
| 105 | Helium | `bbport_settings.{h,cpp}`, `bbport_overlay.cpp` | `#1000` | Dead Bloodborne effect/LOD purge + 12 output resolutions |
| 106 | Carbon | `x86_sem.h`, `interp.c`, `docs/`, `tools/`, `tests/` | `#928`, `#963`, `#1000` | Shift/mask UB fixes, strict `-Werror` compile, 48 unit tests |

## Architectural Details

1. **Wave 102 (`bbcpu` `x86_sem.h` Unification, `#928`):** Promotes `BB_X86_F_*` RFLAGS bitmasks and `static inline` semantic helpers (`bb_x86_mask`, `bb_x86_sign`, `bb_x86_szp_flags`, `bb_x86_carry_flags`, `bb_x86_shift_flags`, `bb_x86_comis_flags`, `bb_x86_atomic_cas`, `bb_x86_round_mxcsr`, `bb_x86_f2i32`, `bb_x86_f2i64`, `bb_x86_round_mode`, `bb_x86_fcompare`, `bb_x86_sat16`/`usat16`/`sat8`/`usat8`) into `apple/vendor/bbcpu/src/cpu/x86_sem.h`, eliminating parallel copies across `interp.c`, `interp_vec.c`, and `recomp/rc.h`.
2. **Wave 103 (Hook & Annotation Compile-Out Gating, `#928`):** Adds `BBCPU_HOOKED_MAX` (default `64`, allowing `-DBBCPU_HOOKED_MAX=0` to compile out all 64 static `hooked_00..hooked_77` wrappers in `recomp.c`) and `BB_ENABLE_RECOMP_ANNOTATIONS` (default `0`, compiling out Bloodborne `annotations/functions.tsv` parsing in `bbrecomp.c` unless opted in), recorded in both `VENDOR.txt` manifests.
3. **Wave 104 (`BB_ONLINE` CMake Option, `#963`):** Introduces `option(BB_ONLINE "Build and link shadNet/bbnet online co-op support" OFF)` in `gpu/CMakeLists.txt`, gating `Protobuf`, `shadnet.pb.cc`, `nlohmann_json`, `OpenSSL`, `ZLIB`, `wepoll`, `MINIUPNPC`, and `add_library(bbnet ...)` off in default offline builds while providing a no-op `extern "C" void bbnet_configure(...)` fallback in `gpu/shim/bbgpu.cpp`.
4. **Wave 105 (`bbport_settings` Cleanup & 12-Resolution Parity, `#1000`):** Removes dead Bloodborne `struct Effect`, `Effects[]` (`cheat_no_death`, `tweak_no_rally`, `tweak_ragdoll`, etc.), `EffectCount`, `effects`, `startup_effects`, `model_lod`, and `startup_model_lod` across `bbport_settings.{h,cpp}`, `bbport_overlay.cpp`, and `tests/test_settings_roundtrip.cpp`, and expands `OutputWidths[]` / `OutputHeights[]` (`OutputCount = 12`) to cover all 12 launcher resolutions through `5120x2160` while keeping indices `0..3` backward-compatible with `OutputDefault = 1` and `PresetForProfile`.

## Carbon Wave 106 Adversarial Review Catches

- **Catch 1 (`1ULL << 64` & `size <= 0` Shift UB in `bb_x86_mask` / `bb_x86_sign`):** Guarded `size <= 0` -> `0` and `size >= 8` -> `~UINT64_C(0)` / `UINT64_C(1) << 63` in `x86_sem.h` so 64-bit operands and invalid widths cannot trigger C11 shift undefined behavior.
- **Catch 2 (`count == 0`, Dirty Upper Bits on 8/16-bit Shifts, & `SAR` Shift Clamp in `bb_x86_shift_flags`):** Returned `f` unchanged when `count == 0 || size <= 0`, masked `am = a & m` before computing `CF`/`OF` on `SHL`/`SHR` (preventing dirty upper register bits on 8/16-bit `SHR` from corrupting `CF` or `OF`), guarded `count <= bits`, and clamped `SAR` right-shift count `sh` to `<= 63u`.
- **Catch 3 (`(uintptr_t)` Pointer-Cast & `-Wall -Wextra -Werror` Hygiene):** Cast `address` via `(uintptr_t)address` in `bb_x86_atomic_cas` and cast `(unsigned)(bits - 1)` in `interp.c` `SAR`, allowing `interp.c` to compile cleanly under `-std=c11 -Wall -Wextra -Werror` without `-Wno-sign-compare`.
- **Catch 4 (Offline `bbnet` Symbol Isolation):** Verified zero non-`bbnet` `.cpp` files reference internal `gpu/bbnet/` symbols when `BB_ONLINE=OFF`, and added edge-case assertions in `apple/vendor/bbcpu/tests/test_wave17_bbcpu.c` plus 48 unit tests across `check_wave102_103_*` and `check_wave104_106_*`.
