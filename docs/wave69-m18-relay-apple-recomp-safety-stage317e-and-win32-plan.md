# Wave 69 Blueprint: M18 Relay, Apple Recomp, Safety, Stage 3.17e, and Win32

## Scope & Train Metadata

- **Repository:** `iannitram/Uncharted-Universal`
- **Train:** Wave Train 39 (`Wave 69`, Waves 2 & 3 — Neon Builder)
- **Wave 2 Issues (7):** `#249`, `#946`, `#944`, `#860`, `#859`, `#858`, `#848`
- **Wave 3 Issues (7):** `#834`, `#829`, `#827`, `#619`, `#877`, `#911`, `#639`
- **License:** `GPL-2.0-only` across all authored auditors, tests, and docs
- **Verification:** Pure Python 3 stdlib auditors returning `Finding` records, verified on synthetic `tempfile.TemporaryDirectory()` fixtures (`48` tests: `24` Wave 2 + `24` Wave 3)

## Wave 2 Contract Matrix

| Issue | Domain | Live Paths | Auditor Rule |
| :--- | :--- | :--- | :--- |
| `#249` | M18 Save Relay parity | `packaging/*/components.lock.json`, `apple/ios/components.lock.json`, `packaging/save-relay/uncharted-{1,2,3}.json` | Locks hold `save-relay` (`v1.*`, 40-hex `source_commit`); manifests hold `format: 1`, matching `id`, and `SAVEDATA0{1,2,3}` in `include` |
| `#946` | `uu-recomp` AOT layout | `crates/recomp/Cargo.toml`, `crates/recomp/src/{lib,main,pipeline,tools,guard,c_flags}.rs` | Package `uncharted_recomp`; all six source modules present and non-empty |
| `#944` | Apple-gated vendored C | `crates/recomp/build.rs` | Vendored `apple/vendor` C gated on `CARGO_CFG_TARGET_VENDOR` (`apple`) and `aarch64` |
| `#860` | Synthetic no-JIT check | `tests/apple_nojit/run.sh`, `.github/workflows/check.yml` | Runner has `GPL-2.0-only` SPDX and `bbcpu` no-JIT cases; CI defines `apple-nojit-synthetic` |
| `#859` | Apple CI & licenses | `packaging/macos/bundle.sh`, `.github/workflows/check.yml` | Bundle includes `rust_licences.py` and `save-relay-LICENSE.txt`; CI `ios` job builds `aarch64-apple-ios` |
| `#858` | iOS Relay host bridge | `apple/ios/App/RelayHost.swift`, `apple/ios/games.json`, `apple/tests/relay_host_test.sh` | Host bridge, game catalog JSON, and test harness exist and are non-empty |
| `#848` | Post-2.11 docs parity | `PIPELINE.md`, `docs/README.md`, repo root | Both docs reference `SPEC.md` and `ROADMAP.md`; retired `run.py` and `launcher/` stay absent |

### Wave 2 Auditor Details

- **Module:** `tools/check_wave69_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py`
- **Public API:** `Finding(issue, severity, path, message)`, `audit_repo(root: Path) -> list[Finding]`, `main(argv=None) -> int` (`--root`, `--json`).
- **Exit Semantics:** `1` iff any finding has `severity == "error"`; `0` otherwise.
- **Lock & Manifest Parity (`#249`):** Checks four locks (`linux`, `macos`, `windows`, `apple/ios`). Missing/invalid entries emit `error`; cross-lock version or commit drift emits `info`. Manifests for `1..3` enforce `format == 1`, `id == uncharted-{n}`, and `SAVEDATA0{n}` in `include`.
- **Recomp & Apple Isolation (`#946`, `#944`):** Checks `uncharted_recomp` in `Cargo.toml`, six non-empty `.rs` modules, and `apple` + `aarch64` gating in `build.rs`.
- **CI & Staging (`#860`, `#859`, `#858`):** Verifies `apple-nojit-synthetic`, `tests/apple_nojit/run.sh`, `ios`, `aarch64-apple-ios`, `uncharted_runtime`, `rust_licences.py`, and `save-relay-LICENSE.txt`.

## Wave 3 Contract Matrix

| Issue | Domain | Live Paths | Auditor Rule |
| :--- | :--- | :--- | :--- |
| `#834` | ADR 0006 peer docs | `docs/apple/metal-peers.md`, `docs/apple/peer-findings-2026-11.md` | Both exist, mention `lumen` / Metal findings, and note read-only license hygiene |
| `#829` | Pad `unsafe` safety | `crates/runtime/src/pad/{hooks,u2sniper}.rs` | Files exist, carry `// SAFETY:`, avoid raw transmute UB; excess `unsafe` logged as `info` |
| `#827` | `std::os::*` routing | `crates/runtime/src/os.rs`, `crates/runtime/src/*.rs` | Central `os.rs` exists; agnostic modules avoid `std::os::windows` and unguarded `std::os::unix` |
| `#619` | Stage 3.17e C cleanup | `src/*.c`, `crates/runtime/src/loader/{entry,cli}.rs` | `src/probe.c` is the sole `.c` file under `src/`; `entry.rs` and `cli.rs` exist |
| `#877` | Win32 entry & cbindgen | `crates/runtime/c/uncharted_run_main.c`, `crates/runtime/cbindgen.toml` | Entry references `uncharted_run`; `cbindgen.toml` sets `_WIN32`/`[defines]` and `exclude` |
| `#911` | Guest patch parity | `src/probe.c`, `crates/runtime/src/loader/{patches,game_patches}.rs` | All three exist and are non-empty; `patches.rs` carries `BBPATCH2` |
| `#639` | MSYS2 CLANG64 chain | `msys2-env.sh`, `packaging/windows/README.md`, `build.sh`, `gpu/CMakeLists.txt` | All four files reference `CLANG64` and `x86_64-pc-windows-gnullvm` |

### Wave 3 Auditor Details

- **Module:** `tools/check_wave69_adr0006_pad_safety_std_os_probe_win32_and_clang64.py`
- **Public API:** Identical `Finding`, `audit_repo(root: Path) -> list[Finding]`, and `main(argv=None) -> int`.
- **Pad Safety (`#829`):** Missing files, zero `// SAFETY:` comments, `UNSAFE_NO_SAFETY_MARKER`, or raw integer-to-mut-ref transmute emit `error`; excess `unsafe` blocks emit `info`.
- **Portability (`#827`):** Scans ten agnostic modules (`abi`, `audio`, `ajm`, `display`, `fiber`, `kernel`, `rtc`, `services`, `sync`, `time`). Tracked Unix-capable `file.rs`/`trophy.rs` emit `info` when `#[cfg(unix)]`-guarded and `error` when unguarded.
- **Stage 3.17e (`#619`):** Scans `src/*.c` and rejects any C file other than `src/probe.c`.

## Test Matrix & Standing Hygiene

| Suite | Tests | Coverage |
| :--- | :--- | :--- |
| `tests/test_wave69_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py` | `24` | Baseline, `#249` locks/manifests/drift, `#946` crate/modules, `#944` gate, `#860` runner/SPDX/CI, `#859` bundle/iOS CI, `#858` RelayHost/games, `#848` docs/retired paths, CLI `--json`/exit codes |
| `tests/test_wave69_adr0006_pad_safety_std_os_probe_win32_and_clang64.py` | `24` | Baseline, `#834` peer docs, `#829` safety/UB/info, `#827` shim/agnostic/unix, `#619` sole `probe.c`, `#877` win32/cbindgen, `#911` `BBPATCH2`/patches, `#639` CLANG64/triple, CLI `--json`/exit codes |

1. Line 1 of every `.py` file is `# SPDX-License-Identifier: GPL-2.0-only` followed by a 3-line `# Teaching guide` header.
2. Tests load auditors via `importlib.util.spec_from_file_location` and register `sys.modules[spec.name] = module` before `exec_module`.
3. Zero forbidden substrings appear anywhere; combined byte size stays at or below `52,000` bytes.

## CLI Usage & Exit Contract

Run either auditor directly against the repository root or pass `--json` for machine-readable output:

- `python3 tools/check_wave69_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py --root . --json`
- `python3 tools/check_wave69_adr0006_pad_safety_std_os_probe_win32_and_clang64.py --root . --json`

Each JSON item contains four string fields: `issue`, `severity` (`error`, `warn`, or `info`), `path`, and `message`. Process exit code `0` means zero `error`-level findings (informational deltas such as cross-lock drift or tracked `#[cfg(unix)]` `OsStrExt` usage remain non-blocking); exit code `1` indicates at least one `error`-level regression requiring remediation before merge.
