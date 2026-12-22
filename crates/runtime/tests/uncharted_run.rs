//! Teaching guide — What it does: Unit/integration test suite in `crates/runtime/tests/uncharted_run.rs` verifying `crates/runtime/tests` contracts.
//! How it fits: Called by cargo test / CMake / unittest test runners; coordinates with standard library / OS primitives.
//! What to read next: crates/runtime/src/lib.rs and gpu/CMakeLists.txt.
//!
use std::process::Command;

#[test]
fn uncharted_run_probe_force_fault_and_list_missing() {
    let bin = env!("CARGO_BIN_EXE_uncharted-run");

    // 1. Bad args exit 2
    let bad = Command::new(bin).output().unwrap();
    assert_eq!(bad.status.code(), Some(2));

    // 2. --probe succeeds with JSON on Vulkan-capable hosts, or exits 1 with a clean
    //    diagnostic on headless runners without a Vulkan loader/device.
    let probe = Command::new(bin).arg("--probe").output().unwrap();
    match probe.status.code() {
        Some(0) => {
            let stdout = String::from_utf8_lossy(&probe.stdout);
            assert!(
                stdout.trim().starts_with('{'),
                "expected JSON probe report, got: {stdout}"
            );
        }
        Some(1) => {
            let stderr = String::from_utf8_lossy(&probe.stderr);
            assert!(
                stderr.contains("uncharted-run:"),
                "expected clean probe diagnostic on stderr, got: {stderr}"
            );
        }
        other => panic!(
            "unexpected --probe exit code {other:?}; stderr: {}",
            String::from_utf8_lossy(&probe.stderr)
        ),
    }

    // 3. --force-fault exits non-zero and prints exactly one Crash: line (#168, #951)
    let fault = Command::new(bin).arg("--force-fault").output().unwrap();
    assert!(!fault.status.success());
    assert!(fault.stdout.is_empty());
    let stderr = String::from_utf8(fault.stderr).unwrap();
    let crash_lines: Vec<&str> = stderr.lines().filter(|l| l.starts_with("Crash:")).collect();
    assert_eq!(
        crash_lines,
        ["Crash: kind=fault where=0x1234 text=read access to 0x5678 (forced test fault)"]
    );
    assert_eq!(stderr.lines().count(), 1);

    // 4. --list-missing on a synthetic BBPROBE2 boot image with 0 missing imports
    let mut img = Vec::new();
    img.extend_from_slice(b"BBPROBE2");
    img.extend_from_slice(&4096u64.to_le_bytes()); // size
    img.extend_from_slice(&0u64.to_le_bytes()); // entry
    img.extend_from_slice(&1u64.to_le_bytes()); // n_segments
    img.extend_from_slice(&0u64.to_le_bytes()); // n_relocs
    img.extend_from_slice(&0u64.to_le_bytes()); // n_imports
    img.extend_from_slice(&1u64.to_le_bytes()); // capabilities
    img.extend_from_slice(&0u64.to_le_bytes()); // seg 0 offset
    img.extend_from_slice(&4096u64.to_le_bytes()); // seg 0 size
    img.extend_from_slice(&7u64.to_le_bytes()); // seg 0 prot (rwx)
    img.resize(img.len() + 4096, 0);

    let path = std::env::temp_dir().join(format!("uncharted-run-test-{}.bin", std::process::id()));
    std::fs::write(&path, &img).unwrap();
    let list = Command::new(bin)
        .args([path.to_str().unwrap(), "--list-missing"])
        .output()
        .unwrap();
    let _ = std::fs::remove_file(&path);
    assert_eq!(list.status.code(), Some(0));
    assert!(String::from_utf8_lossy(&list.stdout).contains("0 of 0 imports missing"));
}

// The BB_BENCHMARK check is in the guest boot path, which only x86-64 Linux and Windows build;
// elsewhere uncharted-run exits 3 before reaching it.
#[cfg(all(
    target_arch = "x86_64",
    any(target_os = "linux", target_os = "windows")
))]
#[test]
fn uncharted_run_rejects_invalid_bb_benchmark() {
    let bin = env!("CARGO_BIN_EXE_uncharted-run");
    let mut img = Vec::new();
    img.extend_from_slice(b"BBPROBE2");
    img.extend_from_slice(&4096u64.to_le_bytes()); // size
    img.extend_from_slice(&0u64.to_le_bytes()); // entry
    img.extend_from_slice(&1u64.to_le_bytes()); // n_segments
    img.extend_from_slice(&0u64.to_le_bytes()); // n_relocs
    img.extend_from_slice(&0u64.to_le_bytes()); // n_imports
    img.extend_from_slice(&1u64.to_le_bytes()); // capabilities
    img.extend_from_slice(&0u64.to_le_bytes()); // seg 0 offset
    img.extend_from_slice(&4096u64.to_le_bytes()); // seg 0 size
    img.extend_from_slice(&7u64.to_le_bytes()); // seg 0 prot (rwx)
    img.resize(img.len() + 4096, 0);

    let path = std::env::temp_dir().join(format!(
        "uncharted-run-bench-invalid-{}.bin",
        std::process::id()
    ));
    let user_dir =
        std::env::temp_dir().join(format!("uncharted-run-bench-user-{}", std::process::id()));
    std::fs::write(&path, &img).unwrap();
    let out = Command::new(bin)
        .args([
            path.to_str().unwrap(),
            "--cpu-only",
            "--user",
            user_dir.to_str().unwrap(),
        ])
        .env("BB_BENCHMARK", "0")
        .output()
        .unwrap();
    let _ = std::fs::remove_file(&path);
    let _ = std::fs::remove_dir_all(&user_dir);

    assert_eq!(out.status.code(), Some(2));
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(
        stderr.contains("BB_BENCHMARK is set but cannot run"),
        "expected benchmark startup failure, got: {stderr}"
    );
}

#[cfg(all(
    target_arch = "x86_64",
    any(target_os = "linux", target_os = "windows")
))]
#[test]
fn uncharted_run_starts_valid_bb_benchmark_and_exits_on_guest_fault() {
    let bin = env!("CARGO_BIN_EXE_uncharted-run");
    let mut img = Vec::new();
    img.extend_from_slice(b"BBPROBE2");
    img.extend_from_slice(&4096u64.to_le_bytes()); // size
    img.extend_from_slice(&0u64.to_le_bytes()); // entry
    img.extend_from_slice(&1u64.to_le_bytes()); // n_segments
    img.extend_from_slice(&0u64.to_le_bytes()); // n_relocs
    img.extend_from_slice(&0u64.to_le_bytes()); // n_imports
    img.extend_from_slice(&1u64.to_le_bytes()); // capabilities
    img.extend_from_slice(&0u64.to_le_bytes()); // seg 0 offset
    img.extend_from_slice(&4096u64.to_le_bytes()); // seg 0 size
    img.extend_from_slice(&7u64.to_le_bytes()); // seg 0 prot (rwx)
                                                // ud2 at entry -> SIGILL (128 + 4 = 132)
    let mut code = vec![0x0fu8, 0x0b];
    code.resize(4096, 0);
    img.extend_from_slice(&code);

    let path = std::env::temp_dir().join(format!(
        "uncharted-run-bench-valid-{}.bin",
        std::process::id()
    ));
    let user_dir = std::env::temp_dir().join(format!(
        "uncharted-run-bench-valid-user-{}",
        std::process::id()
    ));
    std::fs::write(&path, &img).unwrap();
    let out = Command::new(bin)
        .args([
            path.to_str().unwrap(),
            "--cpu-only",
            "--user",
            user_dir.to_str().unwrap(),
        ])
        .env("BB_BENCHMARK", "5")
        .env("BB_EXE", "u2")
        .output()
        .unwrap();
    let _ = std::fs::remove_file(&path);
    let _ = std::fs::remove_dir_all(&user_dir);

    assert_eq!(out.status.code(), Some(if cfg!(windows) { 3 } else { 132 }));
    let stdout = String::from_utf8_lossy(&out.stdout);
    assert!(
        stdout.contains("Benchmark: on (BB_BENCHMARK)"),
        "expected benchmark startup banner, got: {stdout}"
    );
}

#[cfg(all(
    target_arch = "x86_64",
    any(target_os = "linux", target_os = "windows")
))]
mod loader_integration {
    use std::process::{Command, Output};
    use std::sync::atomic::{AtomicUsize, Ordering};

    static TEMP_SEQ: AtomicUsize = AtomicUsize::new(0);

    fn next_temp_dir(prefix: &str) -> std::path::PathBuf {
        let id = TEMP_SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!(
            "uncharted-run-{prefix}-{}-{id}",
            std::process::id()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn package_bbprobe2(
        code: &[u8],
        relocs: &[(u64, u64, i64, i64)],
        names: &[&str],
        capabilities: u64,
    ) -> Vec<u8> {
        let mut image = code.to_vec();
        image.resize(4096, 0);
        let mut out = Vec::new();
        out.extend_from_slice(b"BBPROBE2");
        out.extend_from_slice(&(image.len() as u64).to_le_bytes());
        out.extend_from_slice(&0u64.to_le_bytes()); // entry
        out.extend_from_slice(&1u64.to_le_bytes()); // n_segments
        out.extend_from_slice(&(relocs.len() as u64).to_le_bytes());
        out.extend_from_slice(&(names.len() as u64).to_le_bytes());
        out.extend_from_slice(&capabilities.to_le_bytes());
        out.extend_from_slice(&0u64.to_le_bytes()); // seg 0 offset
        out.extend_from_slice(&(image.len() as u64).to_le_bytes());
        out.extend_from_slice(&5u64.to_le_bytes()); // RX
        for name in names {
            let mut slot = [0u8; 128];
            let b = name.as_bytes();
            slot[..b.len()].copy_from_slice(b);
            out.extend_from_slice(&slot);
        }
        for &(target, kind, value, addend) in relocs {
            out.extend_from_slice(&target.to_le_bytes());
            out.extend_from_slice(&kind.to_le_bytes());
            out.extend_from_slice(&value.to_le_bytes());
            out.extend_from_slice(&addend.to_le_bytes());
        }
        out.extend_from_slice(&image);
        out
    }

    fn run_image(data: &[u8], extra_args: &[&str]) -> Output {
        let bin = env!("CARGO_BIN_EXE_uncharted-run");
        let dir = next_temp_dir("boot");
        let img_path = dir.join("boot.bin");
        let user_dir = dir.join("user");
        std::fs::write(&img_path, data).unwrap();
        let out = Command::new(bin)
            .arg(img_path.to_str().unwrap())
            .arg("--cpu-only")
            .arg("--user")
            .arg(user_dir.to_str().unwrap())
            .args(extra_args)
            .output()
            .unwrap();
        let _ = std::fs::remove_dir_all(&dir);
        out
    }

    #[test]
    fn uncharted_run_boots_init_env_atexit_and_exit() {
        const INIT_ENV: &str = "bzQExy189ZI#q#q";
        const ATEXIT: &str = "8G2LB+A3rzg#q#q";
        const EXIT: &str = "uMei1W9uyNo#q#q";

        let mut code = Vec::new();
        code.extend_from_slice(&[
            0x48, 0x83, 0xec, 0x08, // sub rsp, 8
            0xff, 0x15, 0x1e, 0, 0, 0, // call [rip+30] _init_env
            0x48, 0x8d, 0x3d, 0x2f, 0, 0, 0, // lea rdi, [rip+47] handler at 64
            0xff, 0x15, 0x19, 0, 0, 0, // call [rip+25] atexit
            0x31, 0xff, // xor edi, edi
            0xff, 0x15, 0x19, 0, 0, 0, // call [rip+25] exit(0)
            0x0f, 0x0b, // ud2
        ]);
        code.resize(64, 0);
        code.push(0xc3); // ret

        let relocs = [(40, 1, 0, 0), (48, 1, 1, 0), (56, 1, 2, 0)];
        let img = package_bbprobe2(&code, &relocs, &[INIT_ENV, ATEXIT, EXIT], 1);
        let out = run_image(&img, &[]);
        let stdout = String::from_utf8_lossy(&out.stdout);
        let stderr = String::from_utf8_lossy(&out.stderr);
        assert_eq!(out.status.code(), Some(0), "{stdout}{stderr}");
        assert!(stdout.contains("Runtime: _init_env returned"), "{stdout}");
        assert!(
            stdout.contains("Runtime: guest requested exit(0)"),
            "{stdout}"
        );
        assert!(
            stdout.contains("Runtime: _init_env=1, atexit=1"),
            "{stdout}"
        );
        assert!(!stdout.contains("STOP:"), "{stdout}");

        let no_cap = package_bbprobe2(&code, &relocs, &[INIT_ENV, ATEXIT, EXIT], 0);
        let stopped = run_image(&no_cap, &[]);
        let stopped_out = String::from_utf8_lossy(&stopped.stdout);
        assert_eq!(stopped.status.code(), Some(20), "{stopped_out}");
        assert!(
            stopped_out.contains(&format!("first unsupported PS4 import: {INIT_ENV}")),
            "{stopped_out}"
        );
    }

    #[test]
    fn uncharted_run_links_bbprobe3_modules_and_validates_metadata() {
        fn native_package(
            name: &str,
            binding_address: u64,
            binding_kind: u64,
            lib_flags: u64,
            init: &[u8],
            metadata: [u64; 8],
        ) -> Vec<u8> {
            // sub rsp, 8; call [rip+22]; add rsp, 8; jmp [rip+20]
            let code = [
                0x48u8, 0x83, 0xec, 0x08, 0xff, 0x15, 0x16, 0, 0, 0, 0x48, 0x83, 0xc4, 0x08, 0xff,
                0x25, 0x14, 0, 0, 0,
            ];
            let mut image = code.to_vec();
            image.resize(4096, 0);
            let mut init_seg = init.to_vec();
            init_seg.resize(16, 0);
            image.extend_from_slice(&init_seg);
            image.push(0xc3); // native export `ret`
            image.resize(12288, 0);

            let mut out = Vec::new();
            out.extend_from_slice(b"BBPROBE3");
            for v in [image.len() as u64, 0, 3, 2, 2, 1] {
                out.extend_from_slice(&v.to_le_bytes());
            }
            for v in metadata {
                out.extend_from_slice(&v.to_le_bytes());
            }
            for v in [0u64, binding_address, binding_kind] {
                out.extend_from_slice(&v.to_le_bytes());
            }
            for v in [0u64, 4096, 5, 4096, 4096, lib_flags, 8192, 4096, 6] {
                out.extend_from_slice(&v.to_le_bytes());
            }
            for s in [name, "after-native"] {
                let mut slot = [0u8; 128];
                slot[..s.len()].copy_from_slice(s.as_bytes());
                out.extend_from_slice(&slot);
            }
            for v in [32u64, 1, 0, 0, 40, 1, 1, 0] {
                out.extend_from_slice(&v.to_le_bytes());
            }
            out.extend_from_slice(&image);
            out
        }

        let default_meta = [4096, 8192, 4096, 8192, 32, 4, 1, 256];
        let ok_pkg = native_package(
            "fixture-native",
            4112,
            1,
            5,
            &[0x31, 0xc0, 0xc3],
            default_meta,
        );
        let ok = run_image(&ok_pkg, &[]);
        let ok_out = String::from_utf8_lossy(&ok.stdout);
        assert_eq!(ok.status.code(), Some(20), "{ok_out}");
        assert!(
            ok_out.contains("Module 0 initializer returned 0"),
            "{ok_out}"
        );
        assert!(
            ok_out.contains("first unsupported PS4 import: after-native"),
            "{ok_out}"
        );

        let strict = run_image(&ok_pkg, &["--strict-imports"]);
        let strict_out = String::from_utf8_lossy(&strict.stdout);
        assert_eq!(strict.status.code(), Some(20), "{strict_out}");
        assert!(
            strict_out.contains("first unsupported PS4 import: fixture-native"),
            "{strict_out}"
        );
        assert!(!strict_out.contains("Starting native libc"), "{strict_out}");

        let failed_init = native_package(
            "fixture-native",
            4112,
            1,
            5,
            &[0xb8, 0x01, 0, 0, 0, 0xc3],
            default_meta,
        );
        let fail_out = run_image(&failed_init, &[]);
        assert_eq!(fail_out.status.code(), Some(1));
        assert!(String::from_utf8_lossy(&fail_out.stderr).contains("module initializer failed"));

        let bad_meta = native_package(
            "fixture-native",
            12288,
            1,
            5,
            &[0x31, 0xc0, 0xc3],
            default_meta,
        );
        let bad = run_image(&bad_meta, &[]);
        assert_eq!(bad.status.code(), Some(1));
        assert!(String::from_utf8_lossy(&bad.stderr).contains("invalid native binding"));
    }

    #[test]
    fn uncharted_run_applies_bbpatch2_files_and_caps_count() {
        const EXIT: &str = "uMei1W9uyNo#q#q";
        // Entry starts with `ud2` (0f 0b) followed by `xor edi, edi; call [rip+28]; ud2`.
        // Patch 1 replaces `ud2` at 0 with `nop; nop`; Patch 2 writes `nop; nop` at 2 or
        // completes the exit sequence. Using two patches in order reaches `exit(0)`.
        let mut code = vec![
            0x48, 0x83, 0xec, 0x08, // sub rsp, 8
            0x0f, 0x0b, // offset 4: patched to nop; nop by patch0
            0x0f, 0x0b, // offset 6: patched to xor edi, edi by patch1
            0xff, 0x15, 0x1a, 0, 0, 0, // offset 8..14: call [rip+26] -> slot at 40
            0x0f, 0x0b, // ud2
        ];
        code.resize(40, 0);
        let img = package_bbprobe2(&code, &[(40, 1, 0, 0)], &[EXIT], 1);

        let dir = next_temp_dir("patches");
        let p1 = dir.join("p1.bin");
        let p2 = dir.join("p2.bin");
        let make_patch = |base: u64, offset: u64, bytes: &[u8]| -> Vec<u8> {
            let mut b = Vec::new();
            b.extend_from_slice(b"BBPATCH2");
            b.extend_from_slice(&base.to_le_bytes());
            b.extend_from_slice(&1u64.to_le_bytes());
            b.extend_from_slice(&offset.to_le_bytes());
            b.extend_from_slice(&(bytes.len() as u64).to_le_bytes());
            b.extend_from_slice(bytes);
            b
        };
        std::fs::write(&p1, make_patch(0x40_0000, 4, &[0x90, 0x90])).unwrap();
        std::fs::write(&p2, make_patch(0, 6, &[0x31, 0xff])).unwrap();

        let out = run_image(
            &img,
            &[
                "--patches",
                p1.to_str().unwrap(),
                "--patches",
                p2.to_str().unwrap(),
            ],
        );
        let stdout = String::from_utf8_lossy(&out.stdout);
        let stderr = String::from_utf8_lossy(&out.stderr);
        assert_eq!(out.status.code(), Some(0), "{stdout}{stderr}");
        assert_eq!(
            stdout.matches("Patches: 2 bytes applied").count(),
            2,
            "{stdout}"
        );

        let too_many = run_image(
            &img,
            &[
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
                "--patches",
                "x",
            ],
        );
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(too_many.status.code(), Some(2));
        assert!(String::from_utf8_lossy(&too_many.stderr).contains("too many --patches"));
    }

    #[test]
    fn uncharted_run_validates_bbcont01_content_profile() {
        let img = package_bbprobe2(&[0xc3], &[], &[], 1);
        let dir = next_temp_dir("content");
        let profile = dir.join("content.bin");

        let mut v2 = Vec::from(*b"BBCONT01");
        for v in [2u32, 0, 0, 0, 0] {
            v2.extend_from_slice(&v.to_le_bytes());
        }
        let mut v3_extra = Vec::from(*b"BBCONT01");
        for v in [3u32, 0, 0, 0, 0] {
            v3_extra.extend_from_slice(&v.to_le_bytes());
        }
        v3_extra.push(0);

        for bad in [b"BBCONT01".as_slice(), v2.as_slice(), v3_extra.as_slice()] {
            std::fs::write(&profile, bad).unwrap();
            let out = run_image(&img, &["--content-profile", profile.to_str().unwrap()]);
            assert_eq!(out.status.code(), Some(1));
            assert!(
                String::from_utf8_lossy(&out.stderr).contains("content profile"),
                "{}",
                String::from_utf8_lossy(&out.stderr)
            );
        }
        let _ = std::fs::remove_dir_all(&dir);
    }
}
