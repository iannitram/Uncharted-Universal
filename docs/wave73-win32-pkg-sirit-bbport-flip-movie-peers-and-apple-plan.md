# Wave 73 Plan: Win32 Packaging, Sirit, bbport, Flip/Movie, Peers, and Apple

Wave Train 43 (`Wave 73`) spans Waves 4 and 5 across `iannitram/Uncharted-Universal`
(`GPL-2.0-only`). It upgrades the Wave 69 audit slot to the Wave 72 CLI and structured
JSON report contract across 14 disjoint invariants, backed by two read-only Python
auditors and 48 synthetic `unittest` cases (24 per wave, zero skips). All checks run
in-process without network access, shell execution, game assets, or build artifacts.

## Scope Summary

### Wave 4: Packaging, Sirit, bbport Video Core, Logging, Flip, and Movie

| Issue | Area | Primary Files | Contract |
| --- | --- | --- | --- |
| #641 | Win32 pkg | `packaging/windows/package.sh` | Sources `rust_faces.sh`, runs `rust_licences.py` |
| #845 | Sirit patch | `gpu/third_party/sirit/` | `OpNClamp`, `GLSLstd450NClamp`, `op-nclamp-test` |
| #843 | Video core | `gpu/shadps4/video_core/` | 5 files exist with SPDX; `bbport:` tracked as info |
| #842 | Log shim | `gpu/shim/common/logging/log.h` | `shim` before core dir; fmt only, no spdlog |
| #841 | Common hdrs | `gpu/shadps4/common/` | `TryRead`, `SlotVectorReservePages`, `lru-cache-test` |
| #592 | Flip handback | `tests/test_flip_handback.cpp` | CMake and `build.sh --test` run `flip-handback-test` |
| #675 | Movie scale | `gpu/shim/bbport_movie.h` | `tests/test_movie_scaling.cpp` and `movie-scaling-test` |

### Wave 5: Peers, Apple bbcpu, ARM64 HLE, Static Lib, IPA, and SideStore

| Issue | Area | Primary Files | Contract |
| --- | --- | --- | --- |
| #847 | Peers | `PEERS.md`, `gpu/VENDOR.txt` | Upstream and shadp2p provenance; scalar 64 test |
| #929 | Apple bbcpu | `crates/recomp/build.rs` | Uses `apple/vendor/bbcpu` and `apple/vendor/zydis` |
| #928 | Swift bridge | `apple/Runtime/module.modulemap` | C ABI header or `cbindgen.toml` for Swift host |
| #880 | ABI guards | `crates/runtime/src/abi.rs` | `x86_64` gates `libc`; Apple blocks GPU build |
| #878 | iOS archive | `crates/runtime/Cargo.toml` | `staticlib` crate type; `aarch64-apple-ios` CI |
| #874 | Thin IPA | `apple/package_ipa.sh` | `export_ipas.sh`, test, and `check_no_game_data.sh` |
| #873 | SideStore | `apple/check_games_json.py` | `games.json`, `Info.plist.in`, `check_ios.sh` |

## Wave 4 Contracts

- **#641 — Windows Packaging Alignment:** `packaging/windows/package.sh` must source
  `packaging/rust_faces.sh` and execute `packaging/rust_licences.py`. The faces script
  lists `uncharted-app`, `uncharted-universal`, and `uncharted-run`. The licence gate
  enforces copyleft v3 rejection dynamically.
- **#845 — Sirit `OpNClamp` Provenance:** `OpNClamp` must be declared in
  `gpu/third_party/sirit/include/sirit/sirit.h` and implemented via `GLSLstd450NClamp`
  in `gpu/third_party/sirit/src/instructions/extension.cpp`. `tests/test_op_nclamp.cpp`
  must be registered as `op-nclamp-test` in `gpu/CMakeLists.txt`.
- **#843 — Video Core Local Delta:** `scene_resolution.h`, `taa_sharpen.comp`,
  `vk_pipeline_common.cpp`, `pm4_cmds.h`, and `sampler.h` must exist with valid SPDX
  headers. Missing `bbport:` markers emit `info` findings (non-failing under `--strict`).
- **#842 — Logging Shim Shadowing:** `gpu/shim/common/logging/log.h` replaces spdlog
  with fmt. `gpu/CMakeLists.txt` lists `shim` before `${BB_SHADPS4_CORE_DIR}` and
  compiles `shim/common/logging/log.cpp` instead of `shadps4/common/logging/log.cpp`.
- **#841 — Common Headers and Metal Inventory:** `serdes.h` keeps `TryRead`,
  `slot_vector.h` keeps `SlotVectorReservePages`, `lru_cache.h` is covered by
  `lru-cache-test`, and `docs/apple/metal-renderer-inventory.md` is non-empty.
- **#592 — Deferred Flip Handback:** `tests/test_flip_handback.cpp` exists and both
  `gpu/CMakeLists.txt` and `build.sh` (`--test`) wire `flip-handback-test`.
- **#675 — Movie Stride and Crop:** `gpu/shim/bbport_movie.h` and
  `tests/test_movie_scaling.cpp` exist; both `gpu/CMakeLists.txt` and `build.sh` wire
  `movie-scaling-test`.

## Wave 5 Contracts

- **#847 — Peer Fork Provenance:** `PEERS.md` and `gpu/VENDOR.txt` track
  `shadps4-emu/shadPS4` and `Wozzardman/shadp2p` lineage. `tests/test_shader_scalar_64.cpp`
  is registered as `shader-scalar-64-test`. `(partial)` headings emit `info` findings.
- **#929 — Apple Vendored `bbcpu`:** Both `crates/recomp/build.rs` and
  `packaging/macos/bundle.sh` reference `apple/vendor`, `bbcpu`, and `zydis`.
- **#928 — ARM64 HLE and Swift Bridge:** `apple/Runtime/module.modulemap` exists
  alongside either `crates/runtime/include/uncharted_runtime.h` or
  `crates/runtime/cbindgen.toml`.
- **#880 — Non-`x86_64` ABI Guards:** `crates/runtime/src/abi.rs` guards `pub mod libc;`
  under `#[cfg(target_arch = "x86_64")]` with a `#[cfg(not(target_arch = "x86_64"))]`
  `host` module. `crates/runtime/build.rs` blocks `UNCHARTED_GPU_BUILD` on `"apple"`.
- **#878 — iOS Static Archive Linking:** `crates/runtime/Cargo.toml` declares
  `"staticlib"`; `apple/build_ios.sh` and `.github/workflows/check.yml` target
  `aarch64-apple-ios`.
- **#874 — Thin `.ipa` Packaging Gates:** `apple/package_ipa.sh`,
  `apple/export_ipas.sh`, and `apple/tests/package_ipa_test.sh` exist; both
  `packaging/macos/bundle.sh` and `apple/package_ipa.sh` invoke `check_no_game_data.sh`.
- **#873 — SideStore Layout and `games.json`:** `apple/check_games_json.py`,
  `apple/ios/games.json`, `apple/ios/Info.plist.in`, and `apple/check_ios.sh` exist,
  and `.github/workflows/check.yml` exempts `./apple/check_games_json.py`.

## Upgraded CLI and JSON Report Contract

Both auditors expose `Finding`, `audit_repo(root: Path) -> list[Finding]`,
`build_report(root: Path, *, strict: bool = False) -> dict[str, object]`, and
`main(argv: list[str] | None = None) -> int`.

- `--repo-root <path>` (with `--root <path>` alias targeting `repo_root`).
- `--strict` (fails with exit code `1` on warnings as well as errors).
- `--json` (outputs `wave`, `issues`, `clean`, `ok`, `error_count`, `warning_count`,
  `checks`, `errors`, `warnings`, `infos`, and `findings`).

## Standing #23 Hygiene

- Line 1 of every Python file carries `# SPDX-License-Identifier: GPL-2.0-only`,
  followed by a 3-line teaching guide header.
- Tests register `sys.modules[spec.name] = module` before `exec_module(module)`.
- Zero forbidden tokens, shell invocations, skip decorators, or hardcoded scratch paths.
