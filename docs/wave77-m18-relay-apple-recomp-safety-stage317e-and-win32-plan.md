<!-- SPDX-License-Identifier: GPL-2.0-only -->
# Wave 77 Plan — M18 Save-Relay, Apple Recomp, Pad Safety, Probe & Win32/CLANG64

Wave 77 covers 14 issues across Wave 7 and Wave 8 of Wave Train 47. Both auditors are read-only Python 3 stdlib scripts that verify structural invariants, fail cleanly on unreadable or invalid UTF-8 inputs, and return a shared JSON-serializable report schema.

## Wave 7 — `check_wave77_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py`

Issues: `(249, 946, 944, 860, 859, 858, 848)`

| Issue | Scope | Key Invariants |
| --- | --- | --- |
| `#249` | M18 Save-Relay pin & manifests | All 4 `components.lock.json` files (`packaging/linux`, `packaging/macos`, `packaging/windows`, `apple/ios`) parse as JSON and reference `save-relay` and `v1.0.0-rc.3`; `packaging/save-relay/uncharted-{1,2,3}.json` parse as JSON and reference `SAVEDATA01`–`SAVEDATA03`. |
| `#946` | Recomp crate layout | `crates/recomp/Cargo.toml` declares `name = "uncharted_recomp"`; `lib.rs`, `main.rs`, `pipeline.rs`, `tools.rs`, `guard.rs`, and `c_flags.rs` under `crates/recomp/src/` exist and are non-empty. |
| `#944` | Apple ARM64 build gating | `crates/recomp/build.rs` checks `CARGO_CFG_TARGET_VENDOR`, `apple`, and `aarch64`. |
| `#860` | Apple no-JIT synthetic check | `tests/apple_nojit/run.sh` contains `GPL-2.0-only` and `bbcpu`; `.github/workflows/check.yml` wires `apple-nojit-synthetic` and `tests/apple_nojit/run.sh`. |
| `#859` | macOS bundle & iOS CI | `packaging/macos/bundle.sh` calls `rust_licences.py` and `bundle_relay.py`; one of `bundle.sh`, `bundle_relay.py`, or `packaging/save_relay_common.py` references `save-relay-LICENSE.txt`; `.github/workflows/check.yml` checks `aarch64-apple-ios` and `uncharted_runtime`. |
| `#858` | iOS RelayHost & test | `apple/ios/App/RelayHost.swift`, `apple/ios/games.json`, and `apple/tests/relay_host_test.sh` exist and are non-empty. |
| `#848` | Docs & retired paths | `PIPELINE.md` and `docs/README.md` reference `SPEC.md` and `ROADMAP.md`; retired `run.py` and `launcher` are absent. |

## Wave 8 — `check_wave77_adr0006_pad_safety_std_os_probe_win32_and_clang64.py`

Issues: `(834, 829, 827, 619, 877, 911, 639)`

| Issue | Scope | Key Invariants |
| --- | --- | --- |
| `#834` | Apple Metal peer notes | `docs/apple/metal-peers.md` mentions `lumen` and `metal`; `docs/apple/peer-findings-2026-11.md` mentions `metal` and `peer` (case-insensitive). |
| `#829` | Pad hook safety markers | `crates/runtime/src/pad/hooks.rs` and `u2sniper.rs` contain `// SAFETY:` and reject `transmute::<usize, &mut` and `UNSAFE_NO_SAFETY_MARKER`. |
| `#827` | Platform-agnostic runtime | `crates/runtime/src/os.rs` is non-empty; 10 core modules (`abi`, `audio`, `ajm`, `display`, `fiber`, `kernel`, `rtc`, `services`, `sync`, `time`) exist, are non-empty, and contain neither `std::os::windows` nor `std::os::unix`. |
| `#619` | Single C probe & loader | `src/probe.c` is the sole `*.c` file directly in `src/` and is non-empty; `crates/runtime/src/loader/{entry,cli}.rs` exist and are non-empty. |
| `#877` | Win32 entry & cbindgen | `crates/runtime/c/uncharted_run_main.c` contains `uncharted_run`; `crates/runtime/cbindgen.toml` contains `_WIN32` and `exclude`. |
| `#911` | Probe & patch format | `src/probe.c` and `crates/runtime/src/loader/game_patches.rs` exist and are non-empty; `crates/runtime/src/loader/patches.rs` contains `BBPATCH2`. |
| `#639` | CLANG64 toolchain | `msys2-env.sh` mentions `CLANG64`; `packaging/windows/README.md` and `build.sh` mention `CLANG64` and `x86_64-pc-windows-gnullvm`; `gpu/CMakeLists.txt` exists and is non-empty. |

## CLI & Verification Contract

Both scripts expose `audit_repo(root: Path) -> dict[str, Any]` (alias `run_audit`) and `main(argv: list[str] | None = None) -> int` supporting `--root` / `--repo-root`, `--json`, and `--strict`. Exit code is `1` when `error_count > 0` or when `--strict` is set and findings exist; otherwise `0`.

Each test module loads its target auditor via `importlib.util.spec_from_file_location`, registers `sys.modules[spec.name] = module` before `exec_module`, and executes 24 deterministic unit tests with zero skips.
