//! Smoke run of the built `uncharted-universal` binary: every command once, with its exit
//! status, on a synthetic dump in a temp folder (no game files, no Steam, no network).

mod common;

use common::{code, dump, stderr, stdout, uu, TempDir};
use std::fs;
use std::path::Path;

#[test]
fn every_command_runs_with_its_documented_exit_status() {
    let root = TempDir::new("all");
    let dump = dump(&root.0);
    let dump_arg = dump.display().to_string();
    let empty = root.0.join("empty");
    fs::create_dir_all(&empty).unwrap();
    let art = root.0.join("art").display().to_string();

    let help = uu(&root.0, &["--help"]);
    assert_eq!(code(&help), 0);
    let text = stdout(&help);
    for name in [
        "check",
        "prepare",
        "play",
        "steam-add",
        "patches",
        "hub",
        "fleet",
        "generate-art",
    ] {
        assert!(text.contains(name), "{name} missing from --help");
    }

    let check = uu(&root.0, &["check", &dump_arg]);
    assert_eq!(code(&check), 0, "{check:?}");
    assert!(stdout(&check).contains("ready to prepare"));
    assert_eq!(
        code(&uu(&root.0, &["check", &empty.display().to_string()])),
        1
    );

    assert_eq!(code(&uu(&root.0, &["frobnicate"])), 2);
    assert_eq!(code(&uu(&root.0, &["prepare"])), 2);
    assert_eq!(code(&uu(&root.0, &["play", "u4"])), 2);
    assert_eq!(code(&uu(&root.0, &["hub"])), 2);
    // Without the hub feature `hub serve` is not built (3); with it, there is no builds folder
    // yet (and Windows refuses paired-device storage), so it fails (1). It never listens here.
    let serve = uu(
        &root.0,
        &["hub", "serve", "--bind", "127.0.0.1", "--port", "0"],
    );
    let expected = if cfg!(feature = "hub") { 1 } else { 3 };
    assert_eq!(code(&serve), expected, "{serve:?}");

    let patches = uu(
        &root.0,
        &[
            "patches",
            &dump_arg,
            "--patches-dir",
            &empty.display().to_string(),
        ],
    );
    assert_eq!(code(&patches), 0, "{patches:?}");
    let fleet = uu(&root.0, &["fleet"]);
    assert_eq!(code(&fleet), 0, "{fleet:?}");
    assert!(stdout(&fleet).contains("no paired devices yet"));

    let generate = uu(&root.0, &["generate-art", &art]);
    assert_eq!(code(&generate), 0, "{generate:?}");
    assert!(Path::new(&art).join("u1.jpg").is_file());

    // `prepare` and `steam-add` are built: prepare fails on the fake ELF headers (status 1),
    // steam-add reaches Steam and ends there (0 when it writes nothing, 1 when Steam is open
    // or missing). Status 3 would mean one of them regressed to a stub.
    let prepare = uu(&root.0, &["prepare", "u1", "--dump", &dump_arg]);
    assert_eq!(code(&prepare), 1, "{prepare:?}");
    // No stub panics reach the screen as a panic.
    assert!(!stderr(&prepare).contains("panicked"));
    let steam = uu(
        &root.0,
        &["steam-add", "--userdata", &empty.display().to_string()],
    );
    assert!(matches!(code(&steam), 0 | 1), "{steam:?}");
    assert!(!stderr(&steam).contains("panicked"));
    // Without --userdata it looks for Steam on this device: not found, or open ("close Steam
    // first"); both end failed (1). A stub that panics is reported as not built (3), which
    // must not happen.
    let steam = uu(&root.0, &["steam-add"]);
    assert_eq!(code(&steam), 1, "{steam:?}");
    assert!(!stderr(&steam).contains("panicked"));
}
