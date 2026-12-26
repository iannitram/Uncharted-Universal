//! Teaching guide — What it does: Builds the vendored C of ADR 0006 (`apple/vendor`) for Apple arm64 targets, and nothing anywhere else.
//! How it fits: Called by CLI/launcher/build entry points; coordinates with standard library / OS primitives.
//! What to read next: crates/recomp/src/pipeline.rs and apple/vendor/bbcpu/VENDOR.txt.
//!
//! Builds the vendored C of ADR 0006 (`apple/vendor`) for Apple arm64 targets, and nothing
//! anywhere else.
//!
//! * `libuu_zydis.a`: Zydis v4.1.1 with its bundled Zycore (MIT), the x86-64 decoder.
//! * `libuu_bbcpu.a`: bbcpu's `src/cpu` (interpreter, arm64 translator, recompiled-library
//!   loader). The host it links into provides `runtime_low_map` and `bb_image_base`.
//! * On a macOS host building for macOS, the three host tools in `$OUT_DIR/tools`: `uu-scan`
//!   (function discovery), `uu-bbrecomp` (the C generator) and `uu-fuzz-recomp` (generated C
//!   against the interpreter). `uu-recomp` finds them through `UU_RECOMP_TOOLS_DIR`.
//!
//! bbcpu's marker addresses are configuration (feasibility gate 2): set `UU_BBCPU_SENTINEL_BASE`,
//! `UU_BBCPU_RECORD_SENTINEL`, `UU_BBCPU_THREAD_SENTINEL` or `UU_BBCPU_FRAME_BASE` (decimal or
//! 0x-hex) when building to move one; the defaults are bbcpu's.

#[cfg(target_vendor = "apple")]
use std::env;
#[cfg(target_vendor = "apple")]
use std::fs;
#[cfg(target_vendor = "apple")]
use std::path::{Path, PathBuf};
#[cfg(target_vendor = "apple")]
use std::process::Command;

#[cfg(target_vendor = "apple")]
#[path = "src/api_version.rs"]
mod api_version;
#[cfg(target_vendor = "apple")]
#[path = "src/c_flags.rs"]
mod c_flags;

#[cfg(target_vendor = "apple")]
const MARKERS: [(&str, &str); 4] = [
    ("UU_BBCPU_SENTINEL_BASE", "BBCPU_SENTINEL_BASE"),
    ("UU_BBCPU_RECORD_SENTINEL", "BBCPU_RECORD_SENTINEL"),
    ("UU_BBCPU_THREAD_SENTINEL", "BBCPU_THREAD_SENTINEL"),
    ("UU_BBCPU_FRAME_BASE", "BBCPU_FRAME_BASE"),
];

#[cfg(target_vendor = "apple")]
fn sources(dir: &Path, extensions: &[&str]) -> Vec<PathBuf> {
    let mut found: Vec<PathBuf> = fs::read_dir(dir)
        .unwrap_or_else(|e| panic!("{}: {e}", dir.display()))
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .filter(|path| {
            path.extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| extensions.contains(&e))
        })
        .collect();
    found.sort();
    found
}

#[cfg(target_vendor = "apple")]
fn parse_address(name: &str, value: &str) -> u64 {
    let parsed = match value
        .strip_prefix("0x")
        .or_else(|| value.strip_prefix("0X"))
    {
        Some(hex) => {
            if hex.is_empty() || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
                Err(())
            } else {
                u64::from_str_radix(hex, 16).map_err(|_| ())
            }
        }
        None => {
            if value.is_empty() || !value.bytes().all(|b| b.is_ascii_digit()) {
                Err(())
            } else {
                value.parse::<u64>().map_err(|_| ())
            }
        }
    };
    parsed.unwrap_or_else(|_| panic!("{name}={value}: not an address"))
}

#[cfg(target_vendor = "apple")]
fn build_apple() {
    let apple_arm64 = env::var("CARGO_CFG_TARGET_VENDOR").as_deref() == Ok("apple")
        && env::var("CARGO_CFG_TARGET_ARCH").as_deref() == Ok("aarch64");
    if !apple_arm64 {
        return;
    }
    let manifest = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let vendor = manifest.join("../../apple/vendor");
    println!("cargo:rerun-if-changed={}", vendor.display());
    for (variable, _) in MARKERS {
        println!("cargo:rerun-if-env-changed={variable}");
    }
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());

    let bbcpu = vendor.join("bbcpu/src");
    let rc = fs::read_to_string(bbcpu.join("recomp/rc.h")).expect("rc.h");
    let version = rc
        .lines()
        .find_map(|line| line.strip_prefix("#define BB_RECOMP_API_VERSION "))
        .map(|rest| {
            rest.trim_end_matches(|c: char| c == 'u' || c.is_whitespace())
                .to_string()
        });
    let expected = api_version::API_VERSION.to_string();
    assert_eq!(
        version.as_deref(),
        Some(expected.as_str()),
        "the vendored recompiler expects BB_RECOMP_API_VERSION {expected}"
    );

    let zydis = vendor.join("zydis");
    let zycore = zydis.join("dependencies/zycore");
    let includes = c_flags::build_include_dirs(&vendor);

    let mut z = cc::Build::new();
    z.std("c11")
        .opt_level(2)
        .debug(false)
        .warnings(false)
        .extra_warnings(false);
    for dir in &includes {
        z.include(dir);
    }
    for name in c_flags::ZYDIS_DEFINES {
        z.define(name, None);
    }
    z.files(sources(&zydis.join("src"), &["c"]));
    z.files(sources(&zycore.join("src"), &["c"]));
    z.files(sources(&zycore.join("src/API"), &["c"]));
    z.compile("uu_zydis");

    let mut markers = Vec::new();
    for (variable, define) in MARKERS {
        if let Ok(value) = env::var(variable) {
            markers.push((
                define,
                format!("UINT64_C({:#x})", parse_address(variable, &value)),
            ));
        }
    }
    let mut b = cc::Build::new();
    b.std("gnu11")
        .opt_level(2)
        .debug(false)
        .warnings(false)
        .extra_warnings(false);
    for dir in &includes {
        b.include(dir);
    }
    b.include(&bbcpu);
    for name in c_flags::ZYDIS_DEFINES {
        b.define(name, None);
    }
    for (name, value) in &markers {
        b.define(name, Some(value.as_str()));
    }
    b.files(sources(&bbcpu.join("cpu"), &["c", "S"]));
    b.compile("uu_bbcpu");

    // Host driver modules, vendor header env var, and host tools are macOS-only.
    // An iOS build gets libuu_zydis.a and libuu_bbcpu.a and returns before these.
    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("macos") {
        return;
    }

    println!("cargo:rustc-env=UU_RECOMP_VENDOR={}", vendor.display());
    let tools = out.join("tools");
    println!("cargo:rustc-env=UU_RECOMP_TOOLS_DIR={}", tools.display());

    // The host tools run on this machine: only when it is the target (a macOS host building
    // for macOS). A cross build has the libraries and no tools.
    let host = env::var("HOST").unwrap();
    let target = env::var("TARGET").unwrap();
    if host != target {
        return;
    }
    fs::create_dir_all(&tools).unwrap();
    let recomp = vendor.join("bloodborne-recomp");
    let tool_sources = [
        ("uu-scan", recomp.join("tools/recomp/scan.c")),
        ("uu-bbrecomp", recomp.join("tools/recomp/bbrecomp.c")),
        ("uu-fuzz-recomp", recomp.join("tests/fuzz_recomp.c")),
        // The test host (tests/recomp/host.c): a minimal bbcpu host for the end-to-end tests.
        ("uu-recomp-host", manifest.join("../../tests/recomp/host.c")),
    ];
    println!(
        "cargo:rerun-if-changed={}",
        manifest.join("../../tests/recomp").display()
    );
    let compiler = cc::Build::new().opt_level(2).debug(false).get_compiler();
    for (name, source) in tool_sources {
        println!("cargo:rerun-if-changed={}", source.display());
        let mut command: Command = compiler.to_command();
        command.arg("-std=gnu11").arg("-w");
        for dir in &includes {
            command.arg(format!("-I{}", dir.display()));
        }
        command.arg(format!("-I{}", bbcpu.display()));
        command.args(c_flags::ZYDIS_DEFINE_FLAGS);
        for (define, value) in &markers {
            command.arg(format!("-D{define}={value}"));
        }
        command
            .arg(&source)
            .arg(out.join("libuu_bbcpu.a"))
            .arg(out.join("libuu_zydis.a"))
            .arg("-o")
            .arg(tools.join(name));
        let status = command
            .status()
            .unwrap_or_else(|e| panic!("{name}: cannot run the C compiler: {e}"));
        assert!(status.success(), "{name}: the C compiler failed");
    }
}

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=src/api_version.rs");
    println!("cargo:rerun-if-changed=src/c_flags.rs");
    #[cfg(target_vendor = "apple")]
    build_apple();
}
