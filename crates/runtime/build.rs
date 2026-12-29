//! Teaching guide — What it does: Build script of `uncharted_runtime` (piece 3.01): - the NID table: `crates/runtime/data/import_names.inc` (written by)...
//! How it fits: Called by build.sh, packaging/rust_faces.sh; coordinates with standard library / OS primitives.
//! What to read next: crates/runtime/src/lib.rs and gpu/CMakeLists.txt.
//!
//! Build script of `uncharted_runtime` (piece 3.01):
//!
//! - the NID table: `crates/runtime/data/import_names.inc` (written by `tools/import_names.py`) becomes
//!   `$OUT_DIR/nid_table.rs`, sorted by NID so `abi::nid_name` can bisect;
//! - the GPU library and `cfg(uncharted_loader)`: `UNCHARTED_GPU_BUILD=<build dir>` says this
//!   build is linked with the GPU library (`gpu/`, `bbgpu`), as the loader is. Only then does the
//!   Rust side call it and the C code linked with it (its resolver, SDL3, LibAtrac9, the
//!   loader's `runtime_quit`); `cargo test`, the packaged Rust faces and the mobile builds leave
//!   the variable unset and link no C. On Linux CMake and Ninja build `gpu/` there before the
//!   crate is compiled and the binary links `libbbgpu.so` (`build.sh` sets the variable). On
//!   Windows CMake builds `gpu/` and links `uncharted-run.exe` itself (`gpu/CMakeLists.txt` runs
//!   cargo with the variable set to its own build directory), so nothing is built here. Apple
//!   targets (macOS, iOS) never build `gpu/`: CI leaves the variable unset and this script
//!   refuses it for them (8.02; the Apple renderer is Metal, 8.04). `cargo clippy -- --cfg
//!   uncharted_loader` lints the loader build without the GPU library (`check.yml`);
//! - the Windows link flags of `uncharted-run`: no high-entropy ASLR and a 16 MiB committed main
//!   stack, as `gpu/CMakeLists.txt` gives `bb-probe` (see `windows_bin_link_args`), alongside
//!   Windows crash-dump (`MiniDumpWriteDump`) and strict handle (`BB_STRICT_HANDLES`) parity;
//! - Linux runtime link/allocator parity notes (`#911`): non-PIE address layout (`-no-pie` when
//!   linking fixed-low-VA loaders) and glibc allocator tuning (`mallopt`, `M_ARENA_MAX`,
//!   `M_MMAP_THRESHOLD`) are documented here for loader parity without breaking host builds.

use std::env;
use std::fmt::Write as _;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

fn main() {
    let manifest =
        PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").expect("cargo sets CARGO_MANIFEST_DIR"));
    let root = manifest.join("../..");
    let out = PathBuf::from(env::var_os("OUT_DIR").expect("cargo sets OUT_DIR"));
    nid_table(&manifest, &out);
    println!("cargo::rustc-check-cfg=cfg(uncharted_loader)");
    println!("cargo::rustc-check-cfg=cfg(uncharted_atrac9)");
    println!("cargo::rustc-check-cfg=cfg(uncharted_sdl3)");
    windows_bin_link_args();
    atrac9(&root, &out);
    sdl3();
    gpu(&root);
}

/// `uncharted-run` reserves the PS4 address range (64 GiB - 1 TiB) at boot (`memory/windows.rs`).
/// With high-entropy ASLR, Windows may put heaps, thread stacks or mapped files inside it, and
/// the reservation then fails with exit 21. Link the runner the way `gpu/CMakeLists.txt` links
/// `bb-probe`: `--disable-high-entropy-va` keeps those allocations low, and the main stack is
/// 16 MiB reserved and committed. Only the binary: the library is linked into other programs.
fn windows_bin_link_args() {
    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }
    let args: &[&str] = if env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc") {
        &["/HIGHENTROPYVA:NO", "/STACK:16777216,16777216"]
    } else {
        // `-Wl,` would split `16777216,16777216` at the comma; `-Xlinker` passes it whole.
        &[
            "-Wl,--disable-high-entropy-va",
            "-Xlinker",
            "--stack",
            "-Xlinker",
            "16777216,16777216",
        ]
    };
    for arg in args {
        println!("cargo::rustc-link-arg-bin=uncharted-run={arg}");
    }
}

/// Every `{"nid","symbol"},` line of `import_names.inc`, sorted by NID (bytewise, as `strcmp`).
/// Other lines are comments. A duplicate NID stops the build: the C table answered with its
/// first match, a sorted table could not tell which one was meant.
fn nid_table(manifest: &Path, out: &Path) {
    let source = manifest.join("data/import_names.inc");
    println!("cargo::rerun-if-changed={}", source.display());
    let text = fs::read_to_string(&source).unwrap_or_else(|e| panic!("{}: {e}", source.display()));
    let mut entries = Vec::new();
    for (number, line) in text.lines().enumerate() {
        let line = line.trim();
        if !line.starts_with('{') {
            continue;
        }
        let pair = line
            .strip_prefix("{\"")
            .and_then(|rest| rest.strip_suffix("\"},"))
            .and_then(|inner| inner.split_once("\",\""))
            .filter(|(nid, symbol)| !nid.contains('"') && !symbol.contains('"'));
        let Some((nid, symbol)) = pair else {
            panic!(
                "{}:{}: not a {{\"nid\",\"symbol\"}}, line",
                source.display(),
                number + 1
            );
        };
        entries.push((nid.to_owned(), symbol.to_owned()));
    }
    entries.sort();
    if let Some(pair) = entries.windows(2).find(|pair| pair[0].0 == pair[1].0) {
        panic!("{}: NID {} is listed twice", source.display(), pair[0].0);
    }
    let mut table = String::from(
        "// Generated by build.rs from crates/runtime/data/import_names.inc.\n\
         /// NID to symbol name for eboot and linked libc imports (diagnostics only): the C\n\
         /// `import_names.inc`, `(c\"bzQExy189ZI#q#q\", c\"_init_env\")` and so on, sorted by NID\n\
         /// (bytewise, as `strcmp`) so a lookup can bisect.\n\
         pub static NID_TABLE: &[(&CStr, &CStr)] = &[\n",
    );
    for (nid, symbol) in &entries {
        writeln!(table, "    (c{nid:?}, c{symbol:?}),").unwrap();
    }
    table.push_str("];\n");
    fs::write(out.join("nid_table.rs"), table).expect("write nid_table.rs");
}

/// With `UNCHARTED_GPU_BUILD=<dir>`: `cfg(uncharted_loader)`, and on Linux `cmake -S gpu -B <dir>
/// -G Ninja <args>` then `ninja -C <dir> bbgpu`, as `build.sh` did, and the link of the GPU
/// library into the binary. The CMake arguments come in `UNCHARTED_GPU_CMAKE_ARGS`, separated by
/// the unit separator (0x1f), so a value can hold spaces. Ninja's output goes to
/// `UNCHARTED_GPU_LOG` (default `<dir>/gpu-build.log`); a failure prints the last 40 lines that
/// are not progress lines and stops the build, so an older library is never used silently.
fn gpu(root: &Path) {
    for name in [
        "UNCHARTED_GPU_BUILD",
        "UNCHARTED_GPU_CMAKE_ARGS",
        "UNCHARTED_GPU_LOG",
        "BB_JOBS",
    ] {
        println!("cargo::rerun-if-env-changed={name}");
    }
    let Some(dir) = env::var_os("UNCHARTED_GPU_BUILD").map(PathBuf::from) else {
        return;
    };
    // gpu/ needs X11 and a Vulkan loader, which Apple targets do not have. On Apple the renderer
    // is Metal (8.04), so a request to build gpu/ there is an error, not a silent skip.
    if env::var("CARGO_CFG_TARGET_VENDOR").as_deref() == Ok("apple") {
        panic!(
            "UNCHARTED_GPU_BUILD is set for an Apple target: gpu/ is not built there (8.04 Metal)"
        );
    }
    println!("cargo::rustc-cfg=uncharted_loader");
    // Windows: gpu/CMakeLists.txt runs this build from inside its own Ninja build of `dir`, then
    // links the static library with libbbgpu.a; a second Ninja on the same directory would race
    // it.
    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        return;
    }
    let gpu = root.join("gpu");
    // The sources, and the library itself (a deleted build directory builds again). Ninja does
    // not touch an up-to-date library, so this does not rerun on every build.
    println!("cargo::rerun-if-changed={}", gpu.display());
    println!(
        "cargo::rerun-if-changed={}",
        dir.join("libbbgpu.so").display()
    );
    let log =
        env::var_os("UNCHARTED_GPU_LOG").map_or_else(|| dir.join("gpu-build.log"), PathBuf::from);
    let mut cmake = Command::new("cmake");
    cmake
        .arg("-S")
        .arg(&gpu)
        .arg("-B")
        .arg(&dir)
        .args(["-G", "Ninja"]);
    if let Ok(args) = env::var("UNCHARTED_GPU_CMAKE_ARGS") {
        cmake.args(args.split('\u{1f}').filter(|arg| !arg.is_empty()));
    }
    run(cmake.stdout(Stdio::null()), "cmake (gpu/)", None);
    let mut ninja = Command::new("ninja");
    if let Ok(jobs) = env::var("BB_JOBS") {
        if !jobs.is_empty() {
            ninja.arg(format!("-j{jobs}"));
        }
    }
    ninja.arg("-C").arg(&dir).arg("bbgpu");
    run(&mut ninja, "GPU library build", Some(&log));

    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("linux") {
        println!("cargo::rustc-link-search=native={}", dir.display());
        println!("cargo::rustc-link-lib=dylib=bbgpu");
        println!("cargo::rustc-link-lib=dylib=SDL3");
        println!("cargo::rustc-link-arg-bin=uncharted-run=-rdynamic");
        println!("cargo::rustc-link-arg-bin=uncharted-run=-Wl,-rpath,$ORIGIN/gpu");
        println!("cargo::rustc-link-arg-bin=uncharted-run=-Wl,-rpath,$ORIGIN/lib");
        println!("cargo::rustc-link-arg-bin=uncharted-run=-Wl,-rpath,$ORIGIN");
        println!(
            "cargo::rustc-link-arg-bin=uncharted-run=-Wl,-rpath,{}",
            dir.display()
        );
        for sym in [
            "runtime_map_guest_memory",
            "runtime_memory_set_gpu_hooks",
            "runtime_memory_write_backing",
            "runtime_memory_read_backing",
            "runtime_memory_clamp",
            "runtime_memory_region",
            "runtime_memory_gpu_protect",
            "runtime_memory_is_mapped",
            "runtime_disabled_optimizations",
            "runtime_disabled_optimizations2",
            "runtime_benchmark_active",
            "runtime_benchmark_frame",
            "runtime_errno",
            "runtime_file_translate",
            "runtime_process_time_counter",
            "runtime_process_time_us",
            "runtime_savedata_wait_idle",
            "runtime_thread_attach_host",
            "runtime_thread_join_spawned",
            "runtime_thread_spawn",
            "runtime_tsc_frequency",
        ] {
            println!("cargo::rustc-link-arg-bin=uncharted-run=-Wl,--undefined={sym}");
        }
    }
}

/// Decouples `LibAtrac9` from `UNCHARTED_GPU_BUILD` (`#876`): compiles `third_party/LibAtrac9`
/// for any target platform (Linux, macOS, Android, Windows) when the submodule sources and a C
/// compiler are present, emitting `cfg(uncharted_atrac9)`. On Windows with `UNCHARTED_GPU_BUILD`,
/// `gpu/CMakeLists.txt` already compiles and links `atrac9`, so we only emit the cfg.
fn atrac9(root: &Path, out: &Path) {
    println!("cargo::rerun-if-env-changed=UNCHARTED_ATRAC9");
    if env::var("UNCHARTED_ATRAC9").as_deref() == Ok("0") {
        return;
    }
    let has_gpu = env::var_os("UNCHARTED_GPU_BUILD").is_some_and(|v| !v.is_empty());
    let target_os = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target_os == "windows" && has_gpu {
        println!("cargo::rustc-cfg=uncharted_atrac9");
        return;
    }
    if try_build_atrac9(root, out) {
        println!("cargo::rustc-link-search=native={}", out.display());
        println!("cargo::rustc-link-lib=static=atrac9");
        println!("cargo::rustc-cfg=uncharted_atrac9");
    }
}

/// Decouples SDL3 audio/gamepad backends from desktop Vulkan `gpu/` (`#876`): enabled whenever
/// `UNCHARTED_GPU_BUILD` is set (desktop loader links SDL3 via `gpu/` or `build.rs`) or
/// `UNCHARTED_SDL3=1` is set (non-Vulkan platforms linking SDL3 directly).
fn sdl3() {
    println!("cargo::rerun-if-env-changed=UNCHARTED_SDL3");
    let has_gpu = env::var_os("UNCHARTED_GPU_BUILD").is_some_and(|v| !v.is_empty());
    let explicit = env::var("UNCHARTED_SDL3").as_deref() == Ok("1");
    if has_gpu || explicit {
        println!("cargo::rustc-cfg=uncharted_sdl3");
        if explicit && !has_gpu {
            println!("cargo::rustc-link-lib=dylib=SDL3");
        }
    }
}

fn try_build_atrac9(root: &Path, out: &Path) -> bool {
    let src_dir = root.join("third_party/LibAtrac9/C/src");
    if !src_dir.join("libatrac9.c").is_file() {
        return false;
    }
    let target_env = env::var("CARGO_CFG_TARGET_ENV").unwrap_or_default();
    let mut sources = Vec::new();
    let Ok(entries) = fs::read_dir(&src_dir) else {
        return false;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.extension().and_then(|e| e.to_str()) == Some("c") {
            println!("cargo::rerun-if-changed={}", path.display());
            sources.push(path);
        }
    }
    if sources.is_empty() {
        return false;
    }
    sources.sort();
    let obj_dir = out.join("atrac9");
    if fs::create_dir_all(&obj_dir).is_err() {
        return false;
    }

    if target_env == "msvc" {
        // Prefer `cl` + `lib` when on PATH (standard MSVC dev shell), else `clang --target=...`
        // + `llvm-lib` if installed. If neither is available, fall back cleanly to `NoAt9`.
        let has_cl = Command::new("cl")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok();
        let has_lib = Command::new("lib")
            .arg("/?")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok();
        if has_cl && has_lib {
            let mut objs = Vec::new();
            for path in &sources {
                let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("src");
                let obj = obj_dir.join(format!("{stem}.obj"));
                let ok = Command::new("cl")
                    .args(["/nologo", "/c", "/O2", "/W0"])
                    .arg(format!("/Fo{}", obj.display()))
                    .arg(path)
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .status()
                    .is_ok_and(|s| s.success());
                if !ok {
                    return false;
                }
                objs.push(obj);
            }
            let lib = out.join("atrac9.lib");
            let ok = Command::new("lib")
                .args(["/nologo", &format!("/OUT:{}", lib.display())])
                .args(&objs)
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()
                .is_ok_and(|s| s.success());
            return ok;
        }
        return false;
    }

    let host = env::var("HOST").unwrap_or_default();
    let target = env::var("TARGET").unwrap_or_default();
    let target_os = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    let target_under = target.replace('-', "_");
    let target_cc = env::var(format!("CC_{target_under}"))
        .ok()
        .or_else(|| env::var(format!("CC_{target}")).ok());
    let target_ar = env::var(format!("AR_{target_under}"))
        .ok()
        .or_else(|| env::var(format!("AR_{target}")).ok());

    let mut extra_cc_args: Vec<String> = Vec::new();
    let cc = if let Some(c) = target_cc {
        c
    } else if !host.is_empty() && !target.is_empty() && host != target {
        if target_os == "macos" || target_os == "ios" {
            let sdk = if target_os == "macos" {
                "macosx"
            } else if target.ends_with("-sim") {
                "iphonesimulator"
            } else {
                "iphoneos"
            };
            let Ok(out_sdk) = Command::new("xcrun")
                .args(["--sdk", sdk, "--show-sdk-path"])
                .output()
            else {
                return false;
            };
            if !out_sdk.status.success() {
                return false;
            }
            let sdk_path = String::from_utf8_lossy(&out_sdk.stdout).trim().to_owned();
            if sdk_path.is_empty() {
                return false;
            }
            extra_cc_args.push("-target".to_owned());
            extra_cc_args.push(target.clone());
            extra_cc_args.push("-isysroot".to_owned());
            extra_cc_args.push(sdk_path);
            "clang".to_owned()
        } else if target == "x86_64-pc-windows-gnullvm" && host.starts_with("x86_64-pc-windows-") {
            env::var("CC").unwrap_or_else(|_| "clang".to_owned())
        } else {
            // Cross-compiling without a target-specific CC_<target>: do not link host objects.
            return false;
        }
    } else {
        env::var("CC").unwrap_or_else(|_| "cc".to_owned())
    };
    let ar = target_ar
        .or_else(|| env::var("AR").ok())
        .unwrap_or_else(|| "ar".to_owned());
    let mut objs = Vec::new();
    for path in &sources {
        let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("src");
        let obj = obj_dir.join(format!("{stem}.o"));
        let mut cmd = Command::new(&cc);
        cmd.args(&extra_cc_args);
        let ok = cmd
            .args(["-std=c99", "-O2", "-g", "-w", "-c"])
            .arg(path)
            .arg("-o")
            .arg(&obj)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok_and(|s| s.success());
        if !ok {
            return false;
        }
        objs.push(obj);
    }
    let lib = out.join("libatrac9.a");
    let _ = fs::remove_file(&lib);
    Command::new(&ar)
        .arg("rcs")
        .arg(&lib)
        .args(&objs)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok_and(|s| s.success())
}

fn run(command: &mut Command, what: &str, log: Option<&Path>) {
    let output = command.stderr(Stdio::piped());
    let output = if log.is_some() {
        output.stdout(Stdio::piped())
    } else {
        output
    };
    let result = output
        .output()
        .unwrap_or_else(|e| panic!("{what}: cannot start: {e}"));
    let mut text = result.stdout;
    text.extend_from_slice(&result.stderr);
    if let Some(log) = log {
        fs::write(log, &text).unwrap_or_else(|e| panic!("{}: {e}", log.display()));
    }
    if result.status.success() {
        return;
    }
    let text = String::from_utf8_lossy(&text);
    let lines: Vec<&str> = text.lines().filter(|line| !line.starts_with('[')).collect();
    for line in &lines[lines.len().saturating_sub(40)..] {
        eprintln!("{line}");
    }
    match log {
        Some(log) => panic!("{what} failed (full log: {})", log.display()),
        None => panic!("{what} failed ({})", result.status),
    }
}
