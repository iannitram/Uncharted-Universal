# Wave 77 Plan: Win32 Packaging, Sirit, bbport Logging, Flip/Movie Scaling, Peers, and Apple iOS

<!-- SPDX-License-Identifier: GPL-2.0-only -->

This document records the Wave 77 read-only audit plan for `iannitram/Uncharted-Universal` covering Waves 9 and 10 (`14` issues total). Both auditors inspect the repository layout purely with Python 3 standard library modules and emit structured findings without modifying repository files.

## Wave 9 Auditor

Tool: `tools/check_wave77_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py`
Tests: `tests/test_wave77_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py` (`24` tests)
Issues: `641`, `845`, `843`, `842`, `841`, `592`, `675`

| Issue | Scope | Required Invariants |
| ---: | --- | --- |
| `641` | Win32 packaging & licenses | `packaging/windows/package.sh` references `rust_faces.sh` and `rust_licences.py`; `packaging/rust_faces.sh` lists `uncharted-app`, `uncharted-universal`, and `uncharted-run`; `packaging/rust_licences.py` is non-empty and mentions `gpl`, `agpl`, or `copyleft` (case-insensitive). |
| `845` | Sirit `OpNClamp` support | `gpu/third_party/sirit/include/sirit/sirit.h` contains `OpNClamp`; `gpu/third_party/sirit/src/instructions/extension.cpp` contains `GLSLstd450NClamp`; `tests/test_op_nclamp.cpp` is non-empty; `gpu/CMakeLists.txt` registers `op-nclamp-test`. |
| `843` | SPDX headers in GPU files | Five files (`scene_resolution.h`, `taa_sharpen.comp`, `vk_pipeline_common.cpp`, `pm4_cmds.h`, `sampler.h`) exist and carry `SPDX-License-Identifier:`. |
| `842` | bbport logging shim | `gpu/shim/common/logging/log.h` uses `fmt` and excludes `#include <spdlog`; `gpu/shadps4/common/logging/log.h` is non-empty; `gpu/CMakeLists.txt` builds `shim/common/logging/log.cpp` and excludes `shadps4/common/logging/log.cpp`. |
| `841` | Common utilities & Metal inventory | `serdes.h` contains `TryRead`; `slot_vector.h` contains `SlotVectorReservePages`; `lru_cache.h` and `docs/apple/metal-renderer-inventory.md` are non-empty; `gpu/CMakeLists.txt` registers `lru-cache-test`. |
| `592` | Flip handback test | `tests/test_flip_handback.cpp` is non-empty; `gpu/CMakeLists.txt` and `build.sh` both reference `flip-handback-test`. |
| `675` | Movie scaling shim & test | `gpu/shim/bbport_movie.h` and `tests/test_movie_scaling.cpp` are non-empty; `gpu/CMakeLists.txt` and `build.sh` both reference `movie-scaling-test`. |

## Wave 10 Auditor

Tool: `tools/check_wave77_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py`
Tests: `tests/test_wave77_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py` (`24` tests)
Issues: `847`, `929`, `928`, `880`, `878`, `874`, `873`

| Issue | Scope | Required Invariants |
| ---: | --- | --- |
| `847` | Peer attribution & 64-bit scalar test | `PEERS.md` mentions `shadps4-emu/shadPS4`; `gpu/VENDOR.txt` mentions `shadps4-emu/shadPS4` and `Wozzardman/shadp2p`; `tests/test_shader_scalar_64.cpp` is non-empty; `gpu/CMakeLists.txt` registers `shader-scalar-64-test`. |
| `929` | bbcpu & Zydis vendoring | `crates/recomp/build.rs` and `packaging/macos/bundle.sh` both reference `apple/vendor`, `bbcpu`, and `zydis`. |
| `928` | Apple Runtime C bridge | `apple/Runtime/module.modulemap` and `crates/runtime/cbindgen.toml` exist and are non-empty. |
| `880` | ARM64 HLE & runtime build | `crates/runtime/src/abi.rs` contains `target_arch = "x86_64"` and `pub mod libc;`; `crates/runtime/build.rs` contains `UNCHARTED_GPU_BUILD` and `apple`. |
| `878` | iOS staticlib & CI target | `crates/runtime/Cargo.toml` contains `"staticlib"`; `apple/build_ios.sh` and `.github/workflows/check.yml` both contain `aarch64-apple-ios`. |
| `874` | IPA packaging & game-data guard | `apple/package_ipa.sh`, `apple/export_ipas.sh`, and `apple/tests/package_ipa_test.sh` are non-empty; `packaging/macos/bundle.sh` references `check_no_game_data.sh`; `apple/package_ipa.sh` references `check_no_game_data.sh` directly or delegates to `apple/check_ios.sh` containing it. |
| `873` | SideStore games metadata & check | `apple/check_games_json.py`, `apple/ios/games.json`, `apple/ios/Info.plist.in`, and `apple/check_ios.sh` are non-empty; `.github/workflows/check.yml` runs `./apple/check_games_json.py`. |

## CLI Contract

Both tools expose `audit_repo(root: Path) -> dict[str, Any]`, alias `run_audit = audit_repo`, and `main(argv: list[str] | None = None) -> int` supporting `--root` (`--repo-root`), `--json`, and `--strict`. Exit code is `1` when `error_count > 0` or when `--strict` is set and any finding exists; otherwise `0`.

## Hygiene

- Pure Python 3 standard library only; no external process calls.
- All file reads are wrapped in `try ... except (OSError, UnicodeDecodeError)` and report `"error"` findings on failure.
- No game data paths, title identifiers, or incompatible license strings appear in any Wave 77 file.
