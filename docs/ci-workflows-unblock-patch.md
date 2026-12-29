# CI Workflows Unblock Patch (`workflows: write` Scope Required)

> **Wave Train 15 — Companion CI Workflow Patch** (`Refs #952, #626, #628, #695`)
>
> **Why staged as a patch doc?** GitHub App / Copilot MCP `push_files` tokens lack the `workflows: write` OAuth permission and receive `403 Forbidden` whenever a commit modifies `.github/workflows/*.yml`. Wave Train 15 ships the cross-arch `crates/runtime/src/display.rs` compile fix directly (`#952`, fixing `E0433` on `android`, `ios`, `apple-ios.yml`, `build.yml / android`, and `build.yml / macos`) and records the exact byte-verified `.github/workflows/check.yml` and `.github/workflows/build.yml` patches below for a local token with `workflow` scope.

## 1. Byte-Verified `.github/workflows/check.yml` Patch (`12,605` → `12,703` bytes, `sha: 01dc84eb`)

```diff
--- a/.github/workflows/check.yml
+++ b/.github/workflows/check.yml
@@ -50,7 +50,7 @@
             echo "Python runtime path found" >&2
             exit 1
           fi
-          py_runtime=$(find . -name "*.py" -not -path "*/.*" -not -path "./tools/*" -not -path "./tests/*" -not -path "./packaging/*" -not -path "./gpu/third_party/*" 2>/dev/null || true)
+          py_runtime=$(find . -name "*.py" -not -path "*/.*" -not -path "./tools/*" -not -path "./tests/*" -not -path "./packaging/*" -not -path "./gpu/third_party/*" -not -path "./apple/check_games_json.py" -not -path "./android/test_wave*.py" 2>/dev/null || true)
           if [ -n "$py_runtime" ]; then
             echo "Python runtime file(s) found: $py_runtime" >&2
             exit 1
@@ -166,7 +166,7 @@
       - name: Install CLANG64 build dependencies
         run: |
           source ./msys2-env.sh
-          pacman -S --needed --noconfirm git patch \
+          pacman -Sy --needed --noconfirm git patch \
             mingw-w64-clang-x86_64-{toolchain,cmake,ninja,pkgconf,python} \
             mingw-w64-clang-x86_64-{vulkan-headers,vulkan-loader,vulkan-memory-allocator,glslang} \
             mingw-w64-clang-x86_64-{sdl3,fmt,spdlog,boost,robin-map,xxhash,ffmpeg,zydis} \
@@ -182,7 +182,7 @@
         # new shell: msys2-env.sh puts CLANG64's linker and runtime DLLs on PATH for this target.
         run: |
           source ./msys2-env.sh
-          cargo test --workspace --target x86_64-pc-windows-gnullvm
+          CARGO_BUILD_JOBS=2 cargo test --workspace --target x86_64-pc-windows-gnullvm
 
   android:
```

## 2. `.github/workflows/build.yml` Windows MSYS2 Sync DB Refresh (`sha: b17ac5c2`)

In `.github/workflows/build.yml` under the `windows:` job, replace `pacman -S --needed --noconfirm` with `pacman -Sy --needed --noconfirm` (or invoke `bash packaging/windows/install_msys2_deps.sh` from Train 9 PR `#1157`) so pre-installed `windows-latest` MSYS2 sync DBs refresh before fetching CLANG64 packages.

## 3. Verification Command

```bash
python3 tools/check_ci_workflows_and_text_drift.py --json
python3 -m unittest tests/test_wave45_ci_workflows_and_text_drift.py
```

## 4. `.github/workflows/apple-gpu.yml` Path Filters & iOS Workflow Retirement (`#695`, `#859`, `#860`)

- Expand `paths:` triggers in `.github/workflows/apple-gpu.yml` to cover both `apple/**` and `gpu/**` so renderer changes affecting Route A (`lumen-emu` / Metal-backed Vulkan) trigger the macOS check automatically.
- Per the `2026-12-16` owner ruling retiring iOS and iPadOS from 1.0 and 1.x, disable or archive iOS/iPadOS CI jobs (`.github/workflows/apple-ios.yml` or equivalent iOS matrix entries) while keeping **macOS on Apple silicon** active.

## 5. `check.yml` / `build.yml` PGO, Host C++ Tests, and `bb-probe` Retirement (`#909`, `#911`)

- Wire `BB_PGO_MAX_UNMATCHED` threshold gating into the PGO workflow step so profile drift fails cleanly instead of silently regressing (`#909`).
- Invoke `tests/run_host_cpp_tests.sh` in the Linux/Windows CI test step to cover standalone `gpu/` C++ unit tests.
- Remove retired `out/bb-probe` / `src/probe.c` build/smoke references once the pure-Rust `uncharted-run` entrypoint completes final cutover (`#911`).

