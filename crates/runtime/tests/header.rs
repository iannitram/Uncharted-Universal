//! Teaching guide — What it does: `include/uncharted_runtime.h` is what `cbindgen` makes of this crate now (the drift check CI runs with `cargo test`).
//! How it fits: Called by cargo test / CMake / unittest test runners; coordinates with standard library / OS primitives.
//! What to read next: crates/runtime/src/lib.rs and gpu/CMakeLists.txt.
//!
//! `include/uncharted_runtime.h` is what `cbindgen` makes of this crate now (the drift check CI
//! runs with `cargo test`). After changing an exported symbol, rewrite it with
//! `UNCHARTED_WRITE_HEADER=1 cargo test -p uncharted_runtime --test header` and commit it.

use std::path::Path;

#[test]
fn header_matches_the_exported_symbols() {
    let crate_dir = Path::new(env!("CARGO_MANIFEST_DIR"));
    let config = cbindgen::Config::from_file(crate_dir.join("cbindgen.toml")).unwrap();
    let mut generated = Vec::new();
    cbindgen::Builder::new()
        .with_crate(crate_dir)
        .with_config(config)
        .generate()
        .expect("cbindgen")
        .write(&mut generated);
    let generated = String::from_utf8(generated).unwrap();
    let path = crate_dir.join("include/uncharted_runtime.h");
    if std::env::var_os("UNCHARTED_WRITE_HEADER").is_some_and(|value| value == "1") {
        std::fs::write(&path, &generated).unwrap();
    }
    let checked_in = std::fs::read_to_string(&path)
        .unwrap_or_default()
        .replace("\r\n", "\n");
    assert!(
        checked_in == generated,
        "{} is out of date: run UNCHARTED_WRITE_HEADER=1 cargo test -p uncharted_runtime --test header",
        path.display()
    );
    let toml_text = std::fs::read_to_string(crate_dir.join("cbindgen.toml")).unwrap();
    assert!(
        toml_text.contains(r#""target_os = windows" = "_WIN32""#),
        "cbindgen.toml must map target_os = windows to _WIN32 (#877)"
    );
    for symbol in [
        "void runtime_start(uint64_t flags);",
        "void runtime_report(void);",
        "void runtime_finalize(void *dso);",
        "uintptr_t runtime_resolve(const char *name, int is_data);",
    ] {
        assert!(
            checked_in.contains(symbol),
            "missing C-unwind-backed declaration in header: {symbol}"
        );
    }
}
