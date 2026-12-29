//! Teaching guide — What it does: `uu-recomp`: builds the AOT library of one title from the owner's own dump, on a Mac.
//! How it fits: Called by CLI/launcher/build entry points; coordinates with core::games::Game, core::link::recomp_inputs.
//! What to read next: crates/recomp/src/pipeline.rs and apple/vendor/bbcpu/VENDOR.txt.
//!
//! `uu-recomp`: builds the AOT library of one title from the owner's own dump, on a Mac.
//!
//! ```text
//! uu-recomp --title u1|u2|u3 [--game-dir <folder>] [--out <folder>] [--jobs <n>] [--allow-no-dynamic]
//! ```
//!
//! `--game-dir` is the dump's game folder (default `~/Games/shadps4 games/<title>`); the
//! executable is the title's (`eboot.bin`, `big2-ps4_Shipping.elf`, `big3-ps4_Shipping.elf`).
//! `--out` defaults to `~/Games/Uncharted-Universal/recomp-out/<title>/` and is refused when
//! it is inside a git checkout or the dump: the library holds the game's code and is never
//! committed or distributed. The run is `prepare::load_image`, `uu-scan`, `uu-bbrecomp` and
//! `clang -dynamiclib`; `summary.json` in the output folder holds counts and timings only.
//! `--allow-no-dynamic` accepts an executable without dynamic data (a plain ELF, as the tests
//! use): its setjmp callers cannot be told apart, so a real title never needs it.
//!
//! Exit status: 0 done; 1 failed; 2 bad arguments.

#[cfg(all(target_os = "macos", target_arch = "aarch64"))]
mod apple {
    use std::ffi::OsString;
    use std::path::{Path, PathBuf};
    use std::process::ExitCode;
    use uncharted_core::games::Game;
    use uncharted_core::link::recomp_inputs_from_image;
    use uncharted_core::platform::{AppDirs, Os, Vars};
    use uncharted_core::prepare::prepare_recomp_input;
    use uncharted_core::setup::dump_folder;
    use uncharted_recomp::guard::{check_output_dir, expand_home, resolve};
    use uncharted_recomp::pipeline::{run, Request};

    const USAGE: &str = "usage: uu-recomp --title u1|u2|u3 [--game-dir <folder>] [--out <folder>] [--jobs <n>] [--allow-no-dynamic]";

    #[derive(Debug, PartialEq, Eq)]
    struct Args {
        game: Game,
        game_dir: Option<PathBuf>,
        out: Option<PathBuf>,
        jobs: usize,
        allow_no_dynamic: bool,
    }

    #[derive(Debug, PartialEq, Eq)]
    enum Action {
        Help,
        Run(Args),
    }

    fn parse(args: &[OsString]) -> Result<Action, String> {
        let mut game = None;
        let mut game_dir: Option<PathBuf> = None;
        let mut out = None;
        let mut jobs = std::thread::available_parallelism()
            .map_or(2, |n| n.get())
            .min(4);
        let mut allow_no_dynamic = false;
        let mut it = args.iter();
        while let Some(arg) = it.next() {
            let text = arg.to_str();
            let (flag, inline_val) = match text {
                Some(s) if s.starts_with("--") => match s.split_once('=') {
                    Some((k, v)) => (Some(k), Some(OsString::from(v))),
                    None => (Some(s), None),
                },
                _ => (text, None),
            };
            let mut value = |name: &str| -> Result<OsString, String> {
                if let Some(v) = inline_val.clone() {
                    if v.is_empty() {
                        return Err(format!("{name} needs a value"));
                    }
                    return Ok(v);
                }
                let next = it
                    .next()
                    .cloned()
                    .ok_or_else(|| format!("{name} needs a value"))?;
                if next.to_str().is_some_and(|s| s.starts_with("--")) {
                    return Err(format!("{name} needs a value"));
                }
                Ok(next)
            };
            match flag {
                Some("--help" | "-h") => return Ok(Action::Help),
                Some("--title") => {
                    let key = value("--title")?;
                    game = Some(key.to_str().and_then(Game::from_key).ok_or_else(|| {
                        format!("--title {}: expected u1, u2 or u3", key.to_string_lossy())
                    })?);
                }
                Some("--game-dir") => game_dir = Some(PathBuf::from(value("--game-dir")?)),
                Some("--out") => out = Some(PathBuf::from(value("--out")?)),
                Some("--jobs") => {
                    jobs = value("--jobs")?
                        .to_str()
                        .and_then(|s| s.parse::<usize>().ok())
                        .filter(|n| *n > 0)
                        .ok_or_else(|| "--jobs needs a positive number".to_string())?
                }
                Some("--allow-no-dynamic") => allow_no_dynamic = true,
                _ => return Err(format!("unknown argument {}", arg.to_string_lossy())),
            }
        }
        Ok(Action::Run(Args {
            game: game.ok_or("--title is required")?,
            game_dir,
            out,
            jobs,
            allow_no_dynamic,
        }))
    }

    pub fn main() -> ExitCode {
        let args: Vec<OsString> = std::env::args_os().skip(1).collect();
        let args = match parse(&args) {
            Ok(Action::Help) => {
                println!("{USAGE}");
                return ExitCode::SUCCESS;
            }
            Ok(Action::Run(args)) => args,
            Err(message) => {
                eprintln!("uu-recomp: {message}\n{USAGE}");
                return ExitCode::from(2);
            }
        };
        match go(&args) {
            Ok(()) => ExitCode::SUCCESS,
            Err(message) => {
                eprintln!("uu-recomp: {message}");
                ExitCode::from(1)
            }
        }
    }

    fn go(args: &Args) -> Result<(), String> {
        let home = std::env::var_os("HOME").map(PathBuf::from);
        let expand = |path: &Path| match path.to_str() {
            Some(text) => expand_home(text, home.as_deref()),
            None => path.to_path_buf(),
        };
        let env = |k: &str| std::env::var(k).ok();
        let dirs = Vars::from_lookup(Os::current(), env)
            .ok()
            .map(|vars| AppDirs::new(&vars));
        let game_dir = match &args.game_dir {
            Some(path) => expand(path),
            None => dump_folder(args.game, env, dirs.as_ref())
                .ok_or("--game-dir is required (or set BB_GAME_DIR)")?,
        };
        let key = args.game.key();
        let out_default = PathBuf::from(format!("~/Games/Uncharted-Universal/recomp-out/{key}"));
        let out = expand(args.out.as_deref().unwrap_or(&out_default));
        // Resolve game_dir before reading so the kernel cannot follow a different symlink target.
        let game_dir = resolve(&game_dir).map_err(|e| format!("{}: {e}", game_dir.display()))?;
        // The folder is checked before anything is read, let alone written.
        let out = check_output_dir(&out, &game_dir).map_err(|e| e.to_string())?;

        let prepared = prepare_recomp_input(&game_dir, args.game)
            .map_err(|e| format!("{}: {e}", game_dir.display()))?;
        let image = prepared.image;
        let inputs = recomp_inputs_from_image(&image)
            .map_err(|e| format!("{}: {e}", prepared.executable))?;
        if !inputs.has_dynamic {
            if !args.allow_no_dynamic {
                return Err(format!(
                    "{} has no dynamic data: import names and function pointers are unknown, so setjmp callers \
                     could not be left to the interpreter (--allow-no-dynamic for a synthetic ELF)",
                    args.game.executable()
                ));
            }
            eprintln!("uu-recomp: no dynamic data: setjmp callers are not known");
        }
        let summary = run(&Request {
            title: key,
            elf: &image.elf,
            inputs: &inputs,
            out: &out,
            jobs: args.jobs,
        })?;
        report(&summary, &out);
        Ok(())
    }

    fn report(s: &uncharted_recomp::pipeline::Summary, out: &Path) {
        println!(
            "{}: {} functions found ({} from unwind tables), {} generated, {} of {} instructions in C, \
             {} C files ({} bytes), library {} bytes, {:.1}s",
            s.title,
            s.functions_found,
            s.functions_unwound,
            s.functions_generated,
            s.instructions_in_c,
            s.instructions,
            s.c_files,
            s.generated_c_bytes,
            s.library_bytes,
            s.seconds_total
        );
        println!("wrote {}", out.display());
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        use std::os::unix::ffi::OsStringExt;

        fn os(s: &str) -> OsString {
            OsString::from(s)
        }

        #[test]
        fn help_triggers_only_in_option_position() {
            assert_eq!(parse(&[os("--help")]), Ok(Action::Help));
            assert_eq!(parse(&[os("-h")]), Ok(Action::Help));

            let out_h = parse(&[os("--title"), os("u1"), os("--out"), os("-h")]).unwrap();
            match out_h {
                Action::Run(a) => assert_eq!(a.out, Some(PathBuf::from("-h"))),
                Action::Help => panic!("--out -h should not trigger help"),
            }

            assert!(parse(&[os("--title"), os("u2"), os("--game-dir"), os("--help")]).is_err());

            let game_help = parse(&[os("--title"), os("u2"), os("--game-dir=--help")]).unwrap();
            match game_help {
                Action::Run(a) => assert_eq!(a.game_dir, Some(PathBuf::from("--help"))),
                Action::Help => panic!("--game-dir=--help should not trigger help"),
            }
        }

        #[test]
        fn non_utf8_arguments_do_not_panic() {
            let bad = OsString::from_vec(vec![b'/', b't', b'm', b'p', b'/', 0xff]);
            let parsed = parse(&[os("--title"), os("u1"), os("--out"), bad.clone()]).unwrap();
            match parsed {
                Action::Run(a) => assert_eq!(a.out, Some(PathBuf::from(bad.clone()))),
                Action::Help => panic!("unexpected help"),
            }

            let unknown = parse(std::slice::from_ref(&bad));
            assert!(unknown.is_err());

            let bad_title = parse(&[os("--title"), bad]);
            assert!(bad_title.is_err());
        }
    }
}

#[cfg(all(target_os = "macos", target_arch = "aarch64"))]
fn main() -> std::process::ExitCode {
    apple::main()
}

#[cfg(not(all(target_os = "macos", target_arch = "aarch64")))]
fn main() -> std::process::ExitCode {
    eprintln!("uu-recomp: the AOT recompiler runs on macOS arm64 hosts only");
    std::process::ExitCode::from(3)
}
