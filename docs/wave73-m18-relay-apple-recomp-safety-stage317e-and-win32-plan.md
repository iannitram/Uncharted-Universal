# Wave 73 Blueprint: M18 Relay, Apple Recomp, Safety, Stage 3.17e, and Win32

## Scope & Train Metadata

- **Repository:** `iannitram/Uncharted-Universal`
- **Train:** Wave Train 43 (`Wave 73`, Waves 2 & 3 — Neon Builder)
- **Wave 2 Issues (7):** `#249`, `#946`, `#944`, `#860`, `#859`, `#858`, `#848`
- **Wave 3 Issues (7):** `#834`, `#829`, `#827`, `#619`, `#877`, `#911`, `#639`
- **License:** `GPL-2.0-only` across all authored auditors, tests, and docs
- **Verification:** Pure Python 3 stdlib auditors using the upgraded Wave 72/73 CLI & JSON contract (`--repo-root` / `--root`, `--strict`, `--json`), verified against the live checkout and synthetic `tempfile.TemporaryDirectory()` fixtures (`48` tests: `24` Wave 2 + `24` Wave 3, `0` skips)

## Wave 2 Contract Matrix

| Issue | Domain | Live Paths | Auditor Rule |
| :--- | :--- | :--- | :--- |
| `#249` | M18 Save Relay parity | `packaging/*/components.lock.json`, `apple/ios/components.lock.json`, `packaging/save-relay/uncharted-{1,2,3}.json` | All four locks hold `save-relay` (`v1.*`, 40-hex `source_commit`) with matching version/commit recorded as informational if drifted; manifests hold `format: 1`, matching `id`, and `SAVEDATA0{1,2,3}` in `include` |
| `#946` | `uu-recomp` AOT layout | `crates/recomp/Cargo.toml`, `crates/recomp/src/{lib,main,pipeline,tools,guard,c_flags}.rs` | Package name `uncharted_recomp`; all six source modules exist and are non-empty |
| `#944` | Apple-gated vendored C | `crates/recomp/build.rs` | Vendored `apple/vendor` C gated on `CARGO_CFG_TARGET_VENDOR` (`apple`) and `aarch64` |
| `#860` | Synthetic no-JIT check | `tests/apple_nojit/run.sh`, `.github/workflows/check.yml` | Runner carries `GPL-2.0-only` SPDX and exercises `bbcpu` with `BB_JIT`/`BB_NO_JIT`; CI defines `apple-nojit-synthetic` and invokes `tests/apple_nojit/run.sh` |
| `#859` | Apple CI & licenses | `packaging/macos/bundle.sh`, `packaging/macos/bundle_relay.py`, `packaging/save_relay_common.py`, `.github/workflows/check.yml` | Bundle includes `rust_licences.py` and `save-relay-LICENSE.txt` (directly or via `bundle_relay.py`/`stage_support_files`); CI `ios` job targets `aarch64-apple-ios` and references `uncharted_runtime` |
| `#858` | iOS Relay host bridge | `apple/ios/App/RelayHost.swift`, `apple/ios/games.json`, `apple/tests/relay_host_test.sh` | Host bridge Swift source, game catalog JSON, and test harness exist and are non-empty |
| `#848` | Post-2.11 docs parity | `PIPELINE.md`, `docs/README.md`, repo root | Both docs reference `SPEC.md` and `ROADMAP.md`; retired `run.py` and `launcher/` remain absent |

### Wave 2 Auditor Details

- **Module:** `tools/check_wave73_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py`
- **Public API:** `Finding(issue, severity, path, message)`, `audit_repo(root: Path) -> list[Finding]`, `run_audit(root: Path) -> dict[str, object]`, `main(argv=None) -> int`.
- **Save Relay Parity (`#249`):** Validates `packaging/linux/components.lock.json`, `packaging/macos/components.lock.json`, `packaging/windows/components.lock.json`, and `apple/ios/components.lock.json`. All four pins currently align on `v1.0.0-rc.3` (`1bb84b888f43c531afe3181b0888098979df71cb`). Missing/invalid entries emit `error`; cross-lock drift emits non-blocking `info`.
- **Recomp & Apple Isolation (`#946`, `#944`):** Checks `uncharted_recomp` in `Cargo.toml`, six non-empty `.rs` modules, and `apple` + `aarch64` gating in `crates/recomp/build.rs`.
- **CI & Staging (`#860`, `#859`, `#858`):** Verifies `apple-nojit-synthetic`, `tests/apple_nojit/run.sh`, `ios`, `aarch64-apple-ios`, `uncharted_runtime`, `rust_licences.py`, `save-relay-LICENSE.txt`, and iOS Relay host artifacts.
- **Docs & Cleanup (`#848`):** Confirms `PIPELINE.md` and `docs/README.md` reference `SPEC.md` and `ROADMAP.md`, and guards against reintroduction of `run.py` or `launcher/`.

## Wave 3 Contract Matrix

| Issue | Domain | Live Paths | Auditor Rule |
| :--- | :--- | :--- | :--- |
| `#834` | ADR 0006 peer docs | `docs/apple/metal-peers.md`, `docs/apple/peer-findings-2026-11.md` | Both exist, reference `lumen`/`metal`/`peer` findings, and note read-only license hygiene |
| `#829` | Pad `unsafe` safety | `crates/runtime/src/pad/{hooks,u2sniper}.rs` | Files exist, carry `// SAFETY:`, reject `UNSAFE_NO_SAFETY_MARKER` and raw `transmute::<usize, &mut>`, and log unannotated `unsafe` counts as `info` |
| `#827` | `std::os::*` routing | `crates/runtime/src/os.rs`, `crates/runtime/src/*.rs` | Central `os.rs` exists; ten agnostic modules avoid `std::os::windows` and unguarded `std::os::unix`; tracked `file.rs`/`trophy.rs` allow guarded `#[cfg(unix)]` `OsStrExt` with `info` |
| `#619` | Stage 3.17e C cleanup | `src/*.c`, `crates/runtime/src/loader/{entry,cli}.rs` | `src/probe.c` is the sole `.c` file under `src/`; `entry.rs` and `cli.rs` exist and are non-empty |
| `#877` | Win32 entry & cbindgen | `crates/runtime/c/uncharted_run_main.c`, `crates/runtime/cbindgen.toml` | Entry references `uncharted_run`; `cbindgen.toml` defines `_WIN32`/`[defines]` and `exclude` |
| `#911` | Guest patch parity | `src/probe.c`, `crates/runtime/src/loader/{patches,game_patches}.rs` | All three exist and are non-empty; `patches.rs` carries `BBPATCH2` |
| `#639` | MSYS2 CLANG64 chain | `msys2-env.sh`, `packaging/windows/README.md`, `build.sh`, `gpu/CMakeLists.txt` | All four reference `CLANG64` and/or `x86_64-pc-windows-gnullvm` per role |

### Wave 3 Auditor Details

- **Module:** `tools/check_wave73_adr0006_pad_safety_std_os_probe_win32_and_clang64.py`
- **Public API:** Identical `Finding`, `audit_repo(root: Path) -> list[Finding]`, `run_audit(root: Path) -> dict[str, object]`, and `main(argv=None) -> int`.
- **Pad Safety (`#829`):** Tracks `hooks.rs` (3 unannotated blocks) and `u2sniper.rs` (54 unannotated blocks) as non-blocking `info` while rejecting missing safety markers, sentinel tokens, or raw integer-to-mut-ref transmutes as `error`.
- **Portability (`#827`):** Scans ten agnostic modules (`abi`, `audio`, `ajm`, `display`, `fiber`, `kernel`, `rtc`, `services`, `time`, `sync`). Tracked `file.rs` and `trophy.rs` emit `info` when `#[cfg(unix)]`-guarded and `error` when unguarded.
- **Stage 3.17e (`#619`):** Scans `src/*.c` and rejects any C file other than `src/probe.c`.

## Upgraded CLI & JSON Contract

- Flags: `--repo-root PATH` (alias `--root PATH`), `--strict` (warnings return exit code `1`), `--json`.
- JSON keys: `wave` (`73`), `track`, `issues`, `repo_root`, `clean`, `ok`, `error_count`, `warning_count`, `errors`, `warnings`, `checks` (per-issue `issue`, `status`, `errors`, `warnings`, `notes`), `findings`.
- Exit code: `1` if `error_count > 0` or (`--strict` and `warning_count > 0`), else `0`.

## Test Matrix & Standing Hygiene

| Suite | Tests | Coverage |
| :--- | :--- | :--- |
| `tests/test_wave73_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py` | `24` | Clean baseline, `#249` locks/manifests/drift, `#946` crate/modules, `#944` gate, `#860` runner/SPDX/CI, `#859` bundle/iOS CI, `#858` RelayHost/games, `#848` docs/retired paths, CLI `--repo-root`/`--root`/`--strict`/`--json` |
| `tests/test_wave73_adr0006_pad_safety_std_os_probe_win32_and_clang64.py` | `24` | Clean baseline, `#834` peer docs, `#829` safety/UB/info, `#827` shim/agnostic/unix, `#619` sole `probe.c`, `#877` win32/cbindgen, `#911` `BBPATCH2`/patches, `#639` CLANG64/triple, CLI `--repo-root`/`--root`/`--strict`/`--json` |

1. Line 1 of every `.py` file is `# SPDX-License-Identifier: GPL-2.0-only`, followed by a 3-line `# Teaching guide` header.
2. Tests register `sys.modules[spec.name] = module` before `spec.loader.exec_module(module)` and invoke auditors in-process with zero `skipTest`.
3. Zero forbidden tokens appear in any file; combined raw UTF-8 size stays at or below `52,000` bytes.
