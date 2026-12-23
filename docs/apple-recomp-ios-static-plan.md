# Apple Recomp iOS Static Archive & `prepare` / `uu-recomp` Gate Parity Plan

> **Wave Train 15, Wave 3** — Architecture and implementation blueprint tracking open issues **`#874`** and **`#873`** (`SPEC.md` M11, M15, ADR 0006, Stages 8.03 / 8.05 / 8.13).

---

## 1. Static Archive Emission & No-`dlopen` Registration on iOS (`#874`)

### Verified Current State
- `crates/recomp/src/pipeline.rs` (`:336-355, :365-378`) invokes host `clang` with no `-target` or `-isysroot` flags and links solely via `clang -dynamiclib ... -o librecomp-<title>.dylib`.
- `apple/vendor/bbcpu/src/cpu/recomp.c` (`:510-519`, `bbcpu_recomp_load`) loads AOT code strictly via `dlopen(getenv("BB_RECOMP_LIB"), RTLD_NOW | RTLD_LOCAL)` and `dlsym(..., BB_RECOMP_INIT)`.
- `apple/build_ios.sh` (`:71-79`) links only `libuncharted_runtime.a` and `libsave_relay.a`.
- `apple/check_ios.sh` (`:23-38, :63-67, :97-101`) enforces a strict `Payload/*.app` allowlist (`$exe`, `Info.plist`, `PkgInfo`, `components.lock.json`, `licenses/*.txt`, `save-relay-manifests/*.json`), forbids `Frameworks/` and non-system `otool -L` dependencies, and requires ad-hoc signing (`Signature=adhoc`) with empty entitlements.
- `tools/check_no_game_data.sh` (`:13, :41`) caps any `.ipa` file at 64 MiB.
- On unsigned / SideStore free-Apple-ID `.ipa` builds, iOS blocks `dlopen` of unsigned `.dylib` files downloaded at runtime from Dropbox.

### Target Design
1. **Target-aware static archive emission in `crates/recomp/src/pipeline.rs`:**
   - Add `--target` handling (defaulting to host macOS `.dylib` for local desktop runs).
   - For `--target aarch64-apple-ios` (and simulator variant `-simulator`):
     - Resolve SDK path via `xcrun --sdk iphoneos --show-sdk-path` (or `iphonesimulator`).
     - Compile generated C units with `clang -target arm64-apple-ios15.0 -isysroot <sdk> -c`.
     - Archive objects with `ar rcs libuu_recomp_<game>.a <objs...>` instead of `clang -dynamiclib`.
   - Keep macOS `clang -dynamiclib` `.dylib` output intact for macOS `uncharted-run` (and wire `BB_RECOMP_LIB` discovery in the macOS runtime launch path).
2. **Compile-time / static registration in `apple/vendor/bbcpu/src/cpu/recomp.c`:**
   - Guard dynamic loading (`dlopen(getenv("BB_RECOMP_LIB"), ...)`) out under `#if !TARGET_OS_IPHONE`.
   - Under `#if TARGET_OS_IPHONE`, register the statically linked init symbol (`bb_recomp_init_<game>` or a weak/linker-table entry) directly inside `bbcpu_recomp_load` with zero `dlopen`/`dlsym` calls.
3. **Preserve `apple/build_ios.sh`, `apple/check_ios.sh`, and `check_no_game_data.sh` invariants:**
   - Because `libuu_recomp_<game>.a` is linked statically into `$exe` on the owner's Mac during per-game `.ipa` assembly, the `Payload/*.app` file allowlist stays unchanged (no extra `.dylib`, no `Frameworks/`, no non-system `otool -L` libraries).
   - Thin CI/public `.ipa` builds remain free of game code and well under the 64 MiB cap enforced by `tools/check_no_game_data.sh`.

---

## 2. Closing the `prepare` / `uu-recomp` Two-Way Gate Divergence (`#873`)

### Verified Current State
- **`crates/core/src/recipe.rs` (`:101-161`):** Marks `Os::Mac` and `Os::Ios` as `recompiled_library: true` requiring `CHECK_DUMP`, `CHECK_REVISION`, `BOOT_IMAGE`, `LINK_MODULES`, `LINK_LIBC`, `RENDER_SIZE`, and `PATCHES` before `RECOMPILE`. Still lists obsolete `[BUILD_IOS_APP, INSTALL_BY_CABLE]` for `recipe_for(Os::Ios)`.
- **`crates/core/src/prepare.rs` (`:462-583`):** Takes no `recipe::Target` / `Os`, always emits x86-64 `boot-linked.bin` + separate runtime `patches.bin`, and never invokes `crates/recomp` (`uu-recomp`).
- **`crates/recomp/src/main.rs` (`:111-133`):** Reads raw `game_dir.join(args.game.executable())` and passes `load_image(&bytes)` / `recomp_inputs(&bytes)` straight to `pipeline::run`, bypassing:
  - `dump::check` (`sce_sys/param.sfo`)
  - `games::check_revision` (SPEC M11, e.g. refusing unsupported `01.02`)
  - `prepare::uses_own_eboot` (standalone `eboot.bin` handling for U2/U3)
  - `link::link_modules` (`sce_module/libc.prx`, `sce_module/libSceFios2.prx`)
  - `render_size::patch_image` (M21 render-size pre-patching)
  - `patches::compile` / byte patches before scanning and hashing (any byte mismatch trips `bbcpu_recomp_hash` in `recomp.c:540-546` and falls back to slow interpretation).

### Target Design
1. **Update `recipe_for(Os::Ios)` in `crates/core/src/recipe.rs`:**
   - Replace `INSTALL_BY_CABLE` with the SideStore unsigned `.ipa` + Dropbox staging flow matching the 2026-11-18 / 2026-11-23 rulings.
2. **Parameterize `crates/core/src/prepare.rs` by `recipe::Target`:**
   - Emit `game_download::GameAssetManifest` per target directly from `crates/core` (retiring ad-hoc staging logic in `android/scripts/stage_dropbox_game.sh`).
   - Invoke `crates/recomp` (`uu-recomp`) on `Os::Mac` / `Os::Ios` after `LINK_MODULES`, `LINK_LIBC`, `RENDER_SIZE`, and `PATCHES` have transformed the executable image.
3. **Gate `crates/recomp/src/main.rs` (`uu-recomp`) through the same pipeline:**
   - Run `dump::check` and `games::check_revision` before any scanning or codegen.
   - Resolve standalone `eboot.bin` via `prepare::uses_own_eboot` when applicable.
   - Link `sce_module/libc.prx` and `sce_module/libSceFios2.prx` via `link::link_modules`.
   - Apply `render_size::patch_image` and `patches::compile` prior to `uu-scan` / `uu-bbrecomp` so `bbcpu_recomp_hash` matches at runtime.
4. **Mac launcher bundle support:**
   - Bundle `uu-recomp`, `uu-scan`, `uu-bbrecomp`, and `apple/vendor` headers inside `packaging/macos/bundle.sh` with bundle-relative lookup in `tools.rs`.

---

## 3. Automated Verification

```bash
# Report mode (always exits 0 for a valid repo root)
python3 tools/check_recomp_ios_and_prepare_gates.py --json

# Strict CI gate (exits 1 while open gaps remain)
python3 tools/check_recomp_ios_and_prepare_gates.py --strict

# Wave 3 unit tests
python3 -m unittest tests/test_wave45_recomp_ios_and_prepare_gates.py
```
