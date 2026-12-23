# Wave 69 Plan: Win32 Packaging, Sirit, bbport, Flip/Movie, Peers, and Apple

Wave Train 39 (`Wave 69`) spans Waves 4 and 5 across `iannitram/Uncharted-Universal`.
It defines 14 Helium audit invariants backed by two read-only Python auditors and 48
synthetic `unittest` cases (24 per wave). All checks run locally without network access,
game assets, or build artifacts.

## Scope Summary

### Wave 4: Packaging, Sirit, bbport Video Core, Logging, Flip, and Movie

| Issue | Area | Primary Files | Contract | Auditor |
| --- | --- | --- | --- | --- |
| #641 | Win32 pkg | `packaging/windows/package.sh` | Sources `rust_faces.sh`, runs `rust_licences.py` | W4 |
| #845 | Sirit patch | `gpu/third_party/sirit/` | `OpNClamp`, `GLSLstd450NClamp`, `op-nclamp-test` | W4 |
| #843 | Video core | `gpu/shadps4/video_core/` | 5 files exist with SPDX; `bbport:` tracked as info | W4 |
| #842 | Log shim | `gpu/shim/common/logging/log.h` | `shim` before core dir; fmt only, no spdlog | W4 |
| #841 | Common hdrs | `gpu/shadps4/common/` | `TryRead`, `SlotVectorReservePages`, `lru-cache-test` | W4 |
| #592 | Flip handback | `tests/test_flip_handback.cpp` | CMake and `build.sh --test` run `flip-handback-test` | W4 |
| #675 | Movie scale | `gpu/shim/bbport_movie.h` | `tests/test_movie_scaling.cpp` and `movie-scaling-test` | W4 |

### Wave 5: Peers, Apple bbcpu, ARM64 HLE, Static Lib, IPA, and SideStore

| Issue | Area | Primary Files | Contract | Auditor |
| --- | --- | --- | --- | --- |
| #847 | Peers | `PEERS.md`, `gpu/VENDOR.txt` | Upstream and shadp2p provenance; scalar 64 test | W5 |
| #929 | Apple bbcpu | `crates/recomp/build.rs` | Uses `apple/vendor/bbcpu` and `apple/vendor/zydis` | W5 |
| #928 | Swift bridge | `apple/Runtime/module.modulemap` | C ABI header or `cbindgen.toml` for Swift host | W5 |
| #880 | ABI guards | `crates/runtime/src/abi.rs` | `x86_64` gates `libc`; Apple blocks GPU build | W5 |
| #878 | iOS archive | `crates/runtime/Cargo.toml` | `staticlib` crate type; `aarch64-apple-ios` CI | W5 |
| #874 | Thin IPA | `apple/package_ipa.sh` | `export_ipas.sh`, test, and `check_no_game_data.sh` | W5 |
| #873 | SideStore | `apple/check_games_json.py` | `games.json`, `Info.plist.in`, `check_ios.sh` | W5 |

## Wave 4 Contracts

- **#641 — Windows Packaging Alignment:** `packaging/windows/package.sh` must source
  `packaging/rust_faces.sh` and execute `packaging/rust_licences.py`. The faces script
  must enumerate the three shipped faces (`uncharted-app`, `uncharted-universal`,
  `uncharted-run`). The licence gate must enforce copyleft v3 rejection dynamically
  without embedding prohibited licence literals in source files.
- **#845 — Sirit `OpNClamp` Provenance:** Local shader compilation relies on `OpNClamp`
  being declared in `gpu/third_party/sirit/include/sirit/sirit.h` and implemented via
  `GLSLstd450NClamp` in `gpu/third_party/sirit/src/instructions/extension.cpp`.
  `tests/test_op_nclamp.cpp` must exist and be registered as `op-nclamp-test` inside
  `gpu/CMakeLists.txt`.
- **#843 — Video Core Local Delta:** Five vendor-derived files must exist with valid
  `SPDX-License-Identifier` headers: `scene_resolution.h`, `taa_sharpen.comp`,
  `vk_pipeline_common.cpp`, `pm4_cmds.h`, and `sampler.h`. Missing `bbport:` inline
  markers emit `info` findings so tracked vendor-marker drift stays visible without
  failing builds.
- **#842 — Logging Shim Shadowing:** `gpu/shim/common/logging/log.h` replaces spdlog
  with a fmt-based logger. `gpu/CMakeLists.txt` must list `shim` ahead of
  `${BB_SHADPS4_CORE_DIR}` in `target_include_directories` and compile
  `shim/common/logging/log.cpp` rather than `shadps4/common/logging/log.cpp` into
  `bbgpu`.
- **#841 — Common Headers and Metal Inventory:** `serdes.h` must keep `TryRead` bounds
  checks, `slot_vector.h` must delegate page reservation to `SlotVectorReservePages`,
  and `lru_cache.h` must remain covered by `lru-cache-test` in `gpu/CMakeLists.txt`.
  `docs/apple/metal-renderer-inventory.md` must stay present and non-empty.
- **#592 — Deferred Flip Handback:** `tests/test_flip_handback.cpp` guards deferred
  presentation handback to the GPU command thread. Both `gpu/CMakeLists.txt` and
  `build.sh` (`--test`) must wire `flip-handback-test`.
- **#675 — Movie Stride and Crop:** `gpu/shim/bbport_movie.h` handles U1 `1835x1032`
  movie stride/crop scaling. `tests/test_movie_scaling.cpp` must exist and both
  `gpu/CMakeLists.txt` and `build.sh` must build and run `movie-scaling-test`.

## Wave 5 Contracts

- **#847 — Peer Fork Provenance:** `PEERS.md` and `gpu/VENDOR.txt` track upstream
  `shadps4-emu/shadPS4` commit provenance and `Wozzardman/shadp2p` co-op lineage.
  `tests/test_shader_scalar_64.cpp` must be registered as `shader-scalar-64-test` in
  `gpu/CMakeLists.txt`. Any `(partial)` heading in `PEERS.md` emits an `info` finding
  for tracked hot-file drift.
- **#929 — Apple Vendored `bbcpu` Deduplication:** Both `crates/recomp/build.rs` and
  `packaging/macos/bundle.sh` must reference `apple/vendor/bbcpu` and
  `apple/vendor/zydis` as the single vendored Apple AOT and interpreter source tree.
- **#928 — ARM64 HLE and Swift Bridge:** `apple/Runtime/module.modulemap` must exist
  alongside either `crates/runtime/include/uncharted_runtime.h` or
  `crates/runtime/cbindgen.toml` to expose the Rust runtime C ABI to `apple/ios/App/`.
- **#880 — Non-`x86_64` ABI Guards:** `crates/runtime/src/abi.rs` must guard
  `pub mod libc;` under `#[cfg(target_arch = "x86_64")]` and provide a
  `#[cfg(not(target_arch = "x86_64"))]` `host` module. `crates/runtime/build.rs` must
  reject `UNCHARTED_GPU_BUILD` when `CARGO_CFG_TARGET_VENDOR` is `"apple"`.
- **#878 — iOS Static Archive Linking:** `crates/runtime/Cargo.toml` must declare
  `"staticlib"` in its crate types, and both `apple/build_ios.sh` and
  `.github/workflows/check.yml` must target `aarch64-apple-ios`.
- **#874 — Thin `.ipa` Packaging Gates:** `apple/package_ipa.sh`,
  `apple/export_ipas.sh`, and `apple/tests/package_ipa_test.sh` must exist. Both
  `packaging/macos/bundle.sh` and `apple/package_ipa.sh` must invoke
  `tools/check_no_game_data.sh`.
- **#873 — SideStore Layout and `games.json`:** `apple/check_games_json.py`,
  `apple/ios/games.json`, `apple/ios/Info.plist.in`, and `apple/check_ios.sh` must
  exist, and `.github/workflows/check.yml` must exempt `./apple/check_games_json.py`
  in the Python-runtime check step.

## Auditor Entrypoints and Test Matrix

Both auditors expose a `Finding` dataclass (`issue`, `severity`, `path`, `message`),
`audit_repo(root: Path) -> list[Finding]`, and `main(argv: list[str] | None = None) -> int`.
Supported CLI flags are `--root <path>` and `--json`. Exit code is `1` if any finding
has `severity == "error"`, otherwise `0`.

| Suite | Auditor | Tests | Coverage |
| --- | --- | --- | --- |
| Wave 4 | `tools/check_wave69_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py` | 24 | Positive, info drift, 7 issues, CLI |
| Wave 5 | `tools/check_wave69_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py` | 24 | Positive, info drift, 7 issues, CLI |

## Standing #23 Hygiene

- Line 1 of every Python file carries `# SPDX-License-Identifier: GPL-2.0-only`,
  followed by a 3-line teaching guide header.
- Tests load auditors via `importlib.util.spec_from_file_location` and register
  `sys.modules[spec.name] = module` before `exec_module`.
- No forbidden substrings, raw game title IDs, or hardcoded scratch paths appear
  anywhere in these files.
