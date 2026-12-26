//! Teaching guide — What it does: executable -> normalized ELF -> scan -> bbrecomp -> clang -> library, in one output folder.
//! How it fits: Called by crates/recomp/src/lib.rs, crates/recomp/src/main.rs; coordinates with tools, core::link::ImportSlot.
//! What to read next: crates/recomp/src/pipeline.rs and apple/vendor/bbcpu/VENDOR.txt.
//!
//! executable -> normalized ELF -> scan -> bbrecomp -> clang -> library, in one output folder.
//!
//! ```text
//! <out>/image.elf                  the normalized ELF (prepare::load_image), what the tools read
//! <out>/scan/functions.tsv ...     uu-scan's tables, imports.tsv and pointers.txt from the executable
//! <out>/gen/recomp*.c              uu-bbrecomp's C, one file per 128 KiB window and the table
//! <out>/obj/*.o                    clang's objects
//! <out>/librecomp-<title>.dylib    what BB_RECOMP_LIB names
//! <out>/summary.json               counts and timings only: no offsets, hashes or names
//! ```
//!
//! Nothing here chooses the folder: the caller passes one `guard::check_output_dir` accepted.
//! `BB_RECOMP_ANNOTATIONS` is removed from the generator's environment, so no name table can
//! reach the generated code.

use crate::tools;
use std::borrow::Cow;
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;
use std::time::Instant;
use uncharted_core::link::RecompInputs;
use uncharted_core::prepare::nid;
use uncharted_core::render_size::{self, AotRenderPatch};

/// What to build.
pub struct Request<'a> {
    /// "u1", "u2" or "u3": names the library.
    pub title: &'a str,
    /// The normalized ELF (`prepare::Image::elf`, or an authored plain ELF).
    pub elf: &'a [u8],
    /// Import slots and code pointers read from the executable's dynamic data.
    pub inputs: &'a RecompInputs,
    /// An accepted output folder (created if needed).
    pub out: &'a Path,
    /// Compiler processes at a time.
    pub jobs: usize,
}

/// Aggregates of a run. Counts, sizes and seconds only.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Summary {
    pub title: String,
    /// Functions the scan found: the unwind tables plus what control flow and pointers reach.
    pub functions_found: u64,
    pub functions_unwound: u64,
    /// Import stubs (a jump through an import slot) named in imports.tsv.
    pub import_stubs: u64,
    /// Functions the generator wrote C for.
    pub functions_generated: u64,
    pub instructions: u64,
    /// Instructions translated to C; the rest are interpreted when run.
    pub instructions_in_c: u64,
    /// Callers of setjmp-like imports, and import stubs, left to the translator.
    pub setjmp_callers_left: u64,
    pub import_stubs_left: u64,
    pub c_files: u64,
    pub generated_c_bytes: u64,
    pub library_bytes: u64,
    pub seconds_scan: f64,
    pub seconds_generate: f64,
    pub seconds_compile: f64,
    pub seconds_total: f64,
}

impl Summary {
    /// `summary.json`: the fields above, nothing else.
    pub fn to_json(&self) -> String {
        let value = serde_json::json!({
            "title": self.title,
            "functions_found": self.functions_found,
            "functions_unwound": self.functions_unwound,
            "import_stubs": self.import_stubs,
            "functions_generated": self.functions_generated,
            "instructions": self.instructions,
            "instructions_in_c": self.instructions_in_c,
            "setjmp_callers_left": self.setjmp_callers_left,
            "import_stubs_left": self.import_stubs_left,
            "c_files": self.c_files,
            "generated_c_bytes": self.generated_c_bytes,
            "library_bytes": self.library_bytes,
            "seconds": {
                "scan": self.seconds_scan,
                "generate": self.seconds_generate,
                "compile": self.seconds_compile,
                "total": self.seconds_total,
            },
        });
        let mut text = serde_json::to_string_pretty(&value).expect("a JSON value");
        text.push('\n');
        text
    }
}

/// The imports whose behaviour the generator depends on, by the names the guest library
/// exports them under: setjmp-like imports (their callers stay with the translator) and the
/// ones that never return (nothing after the call is its fall-through).
const NAMED_IMPORTS: [&str; 10] = [
    "setjmp",
    "_setjmp",
    "sigsetjmp",
    "longjmp",
    "_longjmp",
    "siglongjmp",
    "__stack_chk_fail",
    "abort",
    "exit",
    "_exit",
];

/// `imports.tsv`: the import stubs of the scan, by name (`stub offset<TAB>name`). A stub is a
/// function of at most two instructions that jumps through an import slot; the name is one of
/// `NAMED_IMPORTS` when the slot's NID is that name's, else the NID.
pub fn imports_tsv(functions_tsv: &str, slots_tsv: &str, inputs: &RecompInputs) -> (String, u64) {
    let functions_tsv = uncharted_core::language::strip_utf8_bom(functions_tsv);
    let slots_tsv = uncharted_core::language::strip_utf8_bom(slots_tsv);
    let names: BTreeMap<String, &str> = NAMED_IMPORTS.iter().map(|n| (nid(n), *n)).collect();
    let slot_nid: BTreeMap<u64, &str> = inputs
        .import_slots
        .iter()
        .map(|s| (s.slot, s.nid.as_str()))
        .collect();
    let mut small: BTreeMap<u64, bool> = BTreeMap::new();
    for line in functions_tsv.lines().skip(1) {
        let mut cells = line.split('\t');
        if let (Some(address), Some(_size), Some(instructions)) =
            (cells.next(), cells.next(), cells.next())
        {
            if let (Some(address), Ok(instructions)) = (hex(address), instructions.parse::<u64>()) {
                small.insert(address, instructions <= 2);
            }
        }
    }
    let mut stubs: BTreeMap<u64, String> = BTreeMap::new();
    for line in slots_tsv.lines().skip(1) {
        let mut cells = line.split('\t');
        if let (Some(caller), Some(slot)) = (cells.next().and_then(hex), cells.next().and_then(hex))
        {
            if small.get(&caller) == Some(&true) {
                if let Some(nid) = slot_nid.get(&slot) {
                    let name = names.get(*nid).copied().unwrap_or(nid);
                    stubs.insert(caller, name.to_string());
                }
            }
        }
    }
    let mut text = String::from("stub\tname\n");
    for (stub, name) in &stubs {
        text.push_str(&format!("{stub:#x}\t{name}\n"));
    }
    (text, stubs.len() as u64)
}

fn hex(text: &str) -> Option<u64> {
    uncharted_core::game_download::parse_hex_u64(text.trim())
}

/// The unsigned integers in a line, in order ("12 functions (3 from ...)" gives 12, 3).
fn numbers(line: &str) -> Vec<u64> {
    line.split(|c: char| !c.is_ascii_digit())
        .filter(|part| !part.is_empty())
        .filter_map(|part| part.parse().ok())
        .collect()
}

fn run_tool(command: &mut Command, what: &str) -> Result<String, String> {
    let output = command
        .output()
        .map_err(|e| format!("{what}: cannot run: {e}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let tail: Vec<&str> = stderr.lines().rev().take(8).collect();
        let tail: Vec<&str> = tail.into_iter().rev().collect();
        return Err(format!(
            "{what} failed ({}): {}",
            output.status,
            tail.join(" | ")
        ));
    }
    Ok(String::from_utf8_lossy(&output.stdout).into_owned())
}

fn reset(dir: &Path) -> Result<(), String> {
    match fs::remove_dir_all(dir) {
        Ok(()) => {}
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        Err(e) => return Err(format!("{}: {e}", dir.display())),
    }
    fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))
}

/// Name of the file that marks a folder as made by `uu-recomp`.
const MARKER: &str = ".uu-recomp";

/// Make `out` ours, or refuse. An existing folder that has files and no marker is somebody
/// else's: the pipeline deletes `scan`, `gen` and `obj` inside its folder, so it never starts in
/// one it did not make.
fn claim_output(out: &Path) -> Result<(), String> {
    let marker = out.join(MARKER);
    if !marker.exists() {
        let occupied = match fs::read_dir(out) {
            Ok(mut entries) => entries.next().is_some(),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => false,
            Err(e) => return Err(format!("{}: {e}", out.display())),
        };
        if occupied {
            return Err(format!(
                "{}: the folder already has files and was not made by uu-recomp (no {MARKER}); \
                 use a new or empty folder",
                out.display()
            ));
        }
    }
    fs::create_dir_all(out).map_err(|e| format!("{}: {e}", out.display()))?;
    uncharted_core::language::write_atomic_bytes(
        &marker,
        b"made by uu-recomp: scan, gen and obj here are rebuilt on every run\n",
    )
    .map_err(|e| format!("{}: {e}", marker.display()))
}

fn seconds(since: Instant) -> f64 {
    (since.elapsed().as_secs_f64() * 100.0).round() / 100.0
}

/// Prepare the normalized ELF bytes for AOT scanning and code generation.
///
/// When `mode` is `Some(patch)`, applies the static render-size patch via
/// [`render_size::patch_elf_for_aot`] before any output folder is claimed or cleared.
/// When `mode` is `None`, borrows `elf` unchanged.
pub fn prepare_aot_elf<'a>(
    elf: &'a [u8],
    mode: Option<AotRenderPatch>,
) -> Result<Cow<'a, [u8]>, String> {
    match mode {
        None => Ok(Cow::Borrowed(elf)),
        Some(patch) => render_size::patch_elf_for_aot(elf, patch)
            .map(|patched| Cow::Owned(patched.elf))
            .map_err(|err| err.to_string()),
    }
}

/// Run the whole pipeline without static AOT render-size pre-patching.
pub fn run(request: &Request) -> Result<Summary, String> {
    run_with_render_patch(request, None)
}

/// Run the whole pipeline, optionally baking an AOT render-size patch into the normalized ELF
/// before scanning and C generation.
///
/// `prepare_aot_elf` runs before `claim_output` and `reset` so a failing patch leaves
/// `request.out` completely untouched.
pub fn run_with_render_patch(
    request: &Request,
    mode: Option<AotRenderPatch>,
) -> Result<Summary, String> {
    let prepared_elf = prepare_aot_elf(request.elf, mode)?;
    let started = Instant::now();
    let out = request.out;
    let scan_dir = out.join("scan");
    let gen_dir = out.join("gen");
    let obj_dir = out.join("obj");
    claim_output(out)?;
    for dir in [&scan_dir, &gen_dir, &obj_dir] {
        reset(dir)?;
    }
    let write = |path: PathBuf, bytes: &[u8]| {
        uncharted_core::language::write_atomic_bytes(&path, bytes)
            .map_err(|e| format!("{}: {e}", path.display()))
    };
    let elf = out.join("image.elf");
    write(elf.clone(), prepared_elf.as_ref())?;

    let mut pointers = String::new();
    for target in &request.inputs.code_pointers {
        pointers.push_str(&format!("{target:#x}\n"));
    }
    let pointers_file = scan_dir.join("pointers.txt");
    write(pointers_file.clone(), pointers.as_bytes())?;

    // Scan: functions.tsv, calls.tsv, slots.tsv (and strings.tsv, which nothing reads: removed).
    let scan_started = Instant::now();
    let scan_out = run_tool(
        Command::new(tools::tool("uu-scan")?)
            .arg(&elf)
            .arg(&scan_dir)
            .arg(&pointers_file),
        "uu-scan",
    )?;
    let _ = fs::remove_file(scan_dir.join("strings.tsv"));
    let functions_tsv = scan_dir.join("functions.tsv");
    let functions_raw =
        fs::read_to_string(&functions_tsv).map_err(|e| format!("functions.tsv: {e}"))?;
    let functions_text = uncharted_core::language::strip_utf8_bom(&functions_raw);
    let slots_raw =
        fs::read_to_string(scan_dir.join("slots.tsv")).map_err(|e| format!("slots.tsv: {e}"))?;
    let slots_text = uncharted_core::language::strip_utf8_bom(&slots_raw);
    let (imports, import_stubs) = imports_tsv(functions_text, slots_text, request.inputs);
    write(scan_dir.join("imports.tsv"), imports.as_bytes())?;
    let mut list = String::new();
    for line in functions_text.lines().skip(1) {
        if let Some(address) = line.split('\t').next() {
            list.push_str(address);
            list.push('\n');
        }
    }
    let list_file = gen_dir.join("functions.list");
    write(list_file.clone(), list.as_bytes())?;
    let seconds_scan = seconds(scan_started);
    let scan_numbers = scan_out
        .lines()
        .find(|line| line.contains("from the unwind tables"))
        .map(numbers)
        .unwrap_or_default();

    // Generate.
    let generate_started = Instant::now();
    let generated = run_tool(
        Command::new(tools::tool("uu-bbrecomp")?)
            .env("BB_JIT", "0")
            .env_remove("BB_RECOMP_ANNOTATIONS")
            .env_remove("BB_RECOMP_TRACE")
            .arg(&elf)
            .arg(&functions_tsv)
            .arg(gen_dir.join("recomp.c"))
            .arg(format!("@{}", list_file.display())),
        "uu-bbrecomp",
    )?;
    let seconds_generate = seconds(generate_started);
    let main_line = generated
        .lines()
        .find(|line| line.contains("instructions:") && line.contains("in C"))
        .map(numbers)
        .unwrap_or_default();
    let line_count = |needle: &str| {
        generated
            .lines()
            .find(|line| line.contains(needle))
            .and_then(|line| numbers(line).first().copied())
            .unwrap_or(0)
    };

    // Compile every C file, then link.
    let compile_started = Instant::now();
    let mut sources: Vec<PathBuf> = fs::read_dir(&gen_dir)
        .map_err(|e| format!("{}: {e}", gen_dir.display()))?
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .filter(|path| path.extension().is_some_and(|e| e == "c"))
        .collect();
    sources.sort();
    let generated_c_bytes: u64 = sources
        .iter()
        .filter_map(|path| fs::metadata(path).ok())
        .map(|meta| meta.len())
        .sum();
    let includes = tools::include_dirs();
    let next = AtomicUsize::new(0);
    let failure: Mutex<Option<String>> = Mutex::new(None);
    std::thread::scope(|scope| {
        for _ in 0..request.jobs.clamp(1, 64) {
            scope.spawn(|| loop {
                let index = next.fetch_add(1, Ordering::Relaxed);
                let Some(source) = sources.get(index) else {
                    return;
                };
                if failure.lock().unwrap().is_some() {
                    return;
                }
                let object = obj_dir.join(format!(
                    "{}.o",
                    source.file_stem().unwrap().to_string_lossy()
                ));
                let result = run_tool(
                    Command::new("clang")
                        .args(crate::c_flags::clang_c_args("-O2", true))
                        .args(includes.iter().map(|dir| format!("-I{}", dir.display())))
                        .arg("-c")
                        .arg(source)
                        .arg("-o")
                        .arg(&object),
                    &format!("clang {}", source.file_name().unwrap().to_string_lossy()),
                );
                if let Err(message) = result {
                    failure.lock().unwrap().get_or_insert(message);
                }
            });
        }
    });
    if let Some(message) = failure.into_inner().unwrap() {
        return Err(message);
    }
    let library = out.join(format!("librecomp-{}.dylib", request.title));
    let mut objects: Vec<PathBuf> = fs::read_dir(&obj_dir)
        .map_err(|e| format!("{}: {e}", obj_dir.display()))?
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .collect();
    objects.sort();
    run_tool(
        Command::new("clang")
            .arg("-dynamiclib")
            .args(&objects)
            .arg("-o")
            .arg(&library),
        "clang -dynamiclib",
    )?;
    let seconds_compile = seconds(compile_started);

    let summary = Summary {
        title: request.title.to_string(),
        functions_found: scan_numbers.first().copied().unwrap_or(0),
        functions_unwound: scan_numbers.get(1).copied().unwrap_or(0),
        import_stubs,
        functions_generated: main_line.first().copied().unwrap_or(0),
        instructions: main_line.get(1).copied().unwrap_or(0),
        instructions_in_c: main_line.get(2).copied().unwrap_or(0),
        setjmp_callers_left: line_count("call setjmp"),
        import_stubs_left: line_count("import stubs"),
        c_files: sources.len() as u64,
        generated_c_bytes,
        library_bytes: fs::metadata(&library).map(|m| m.len()).unwrap_or(0),
        seconds_scan,
        seconds_generate,
        seconds_compile,
        seconds_total: seconds(started),
    };
    write(out.join("summary.json"), summary.to_json().as_bytes())?;
    Ok(summary)
}

#[cfg(test)]
mod tests {
    use super::*;
    use uncharted_core::link::ImportSlot;

    #[test]
    fn numbers_reads_the_integers_of_a_tool_line() {
        assert_eq!(
            numbers("21640 functions (21000 from the unwind tables), 9 instructions"),
            vec![21640, 21000, 9]
        );
        assert!(numbers("no digits").is_empty());
    }

    #[test]
    fn imports_tsv_names_small_stubs_through_known_slots_only() {
        let inputs = RecompInputs {
            has_dynamic: true,
            import_slots: vec![
                ImportSlot {
                    slot: 0x3000,
                    nid: nid("setjmp"),
                },
                ImportSlot {
                    slot: 0x3008,
                    nid: "UNKNOWNNID1".into(),
                },
            ],
            code_pointers: Vec::new(),
        };
        let functions = "address\tsize\tinstructions\tundecodable\n\
            0x1000\t6\t1\t0\n0x1010\t6\t1\t0\n0x1020\t40\t12\t0\n0x1100\t6\t1\t0\n";
        let slots =
            "caller\tslot\n0x1000\t0x3000\n0x1010\t0x3008\n0x1020\t0x3000\n0x1100\t0x3999\n";
        let (text, count) = imports_tsv(functions, slots, &inputs);
        assert_eq!(count, 2);
        assert_eq!(text, "stub\tname\n0x1000\tsetjmp\n0x1010\tUNKNOWNNID1\n");

        let bom_functions = format!("\u{feff}{functions}");
        let bom_slots = format!("\u{feff}{slots}");
        let (bom_text, bom_count) = imports_tsv(&bom_functions, &bom_slots, &inputs);
        assert_eq!(bom_count, 2);
        assert_eq!(bom_text, text);
    }

    #[test]
    fn hex_accepts_single_prefix_or_bare_and_rejects_signs_or_double_prefix() {
        assert_eq!(hex("0x1000"), Some(0x1000));
        assert_eq!(hex(" 0X1010 "), Some(0x1010));
        assert_eq!(hex("3008"), Some(0x3008));
        assert_eq!(hex("0x+1000"), None);
        assert_eq!(hex("+1000"), None);
        assert_eq!(hex("0x0x1000"), None);
        assert_eq!(hex(""), None);
    }

    #[test]
    fn the_summary_json_has_counts_and_seconds_only() {
        let summary = Summary {
            title: "u1".into(),
            functions_found: 7,
            ..Summary::default()
        };
        let json: serde_json::Value = serde_json::from_str(&summary.to_json()).unwrap();
        assert_eq!(json["functions_found"], 7);
        assert!(json["seconds"]["total"].is_number());
        let keys: Vec<&String> = json.as_object().unwrap().keys().collect();
        assert!(keys
            .iter()
            .all(|k| !k.contains("offset") && !k.contains("hash") && !k.contains("name")));
    }

    #[test]
    fn reset_creates_missing_dir_clears_existing_and_propagates_remove_errors() {
        let root = std::env::temp_dir().join(format!("uu-recomp-reset-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(&root).unwrap();

        let missing = root.join("missing");
        reset(&missing).unwrap();
        assert!(missing.is_dir());

        let stale = missing.join("stale.txt");
        fs::write(&stale, b"old").unwrap();
        reset(&missing).unwrap();
        assert!(missing.is_dir());
        assert!(!stale.exists());

        let file = root.join("not-a-dir");
        fs::write(&file, b"plain").unwrap();
        let err = reset(&file).unwrap_err();
        assert!(err.contains(&file.display().to_string()), "{err}");

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn prepare_aot_elf_borrows_when_none_and_errors_on_invalid_elf() {
        let bytes = b"raw-elf-bytes";
        let prepared = prepare_aot_elf(bytes, None).unwrap();
        assert!(matches!(prepared, Cow::Borrowed(_)));
        assert_eq!(prepared.as_ref(), bytes);

        let err = prepare_aot_elf(&[0u8; 16], Some(AotRenderPatch::Deck720p)).unwrap_err();
        assert!(err.contains("64-bit ELF"), "{err}");
    }

    #[test]
    fn run_with_render_patch_leaves_out_untouched_when_patch_fails() {
        let root =
            std::env::temp_dir().join(format!("uu-recomp-patch-fail-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let out = root.join("never-created");
        let inputs = RecompInputs {
            has_dynamic: false,
            import_slots: Vec::new(),
            code_pointers: Vec::new(),
        };
        let req = Request {
            title: "u1",
            elf: &[0u8; 16],
            inputs: &inputs,
            out: &out,
            jobs: 1,
        };
        let err = run_with_render_patch(&req, Some(AotRenderPatch::Deck720p)).unwrap_err();
        assert!(err.contains("64-bit ELF"), "{err}");
        assert!(!out.exists(), "failing patch must not create or touch out");
        let _ = fs::remove_dir_all(&root);
    }
}
