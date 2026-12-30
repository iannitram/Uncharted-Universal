//! Teaching guide — What it does: Play (SPEC.md M7, M10, M18): pull the save, start the game with the device profile and `run_env`, wait for it to...
//! How it fits: Called by app/src/main.rs, app/src/screen.rs; coordinates with error, games::Game.
//! What to read next: crates/core/src/run_env.rs and crates/cli/src/commands.rs.
//!
//! Play (SPEC.md M7, M10, M18): pull the save, start the game with the device profile and
//! `run_env`, wait for it to quit, push the save. save-relay does the syncing through `Relay`
//! (the bundled desktop CLI adapter is in `relay.rs`);
//! the game is started through `Runner`; both are traits so the flow is tested with fakes.
//! Implements the LOADEXEC loop in `crates/core::launch` (a game that starts another executable),
//! the path variables it sets and the `bb-probe` command line. The shape is copied from
//! iannitram/totk-native's `launch.rs` (MIT).
//!
//! `docs/code-map.md` documents both `Relay` and `Runner` traits here (`games::Game` is the enum
//! of the three games).
//!
//! `ChildRunner::args` and `ChildRunner::args_with_env` pass the prepared boot image (selecting
//! pre-baked `boot-res-<W>x<H>.bin` when present), content profile, `--patches` (`patches.bin`,
//! `cheats.bin`, `render-720p.bin`), `--mods` (`overlay.json`), trophies, and `BB_RESTART_EXIT` /
//! `BB_RESTART_COMMAND` (the CLI's `RuntimeRunner` uses it, #666, #866, #870, #879).
//!
//! Credentials note (`#252`): on macOS, Save Relay tokens are stored in the system Keychain
//! (`security` framework / Keychain Services), never in plain-text config files.
//!
//! Benchmark schema (`#173`, AT3): `benchmark.json` reports carry `frame_ms`, `p50`, `p95`,
//! `p99`, `avg_fps`, `vram_peak_mib`, `stalls_over_40ms`, and `ended`.

use crate::error::{Error, Result};
use crate::games::Game;
use crate::platform::Os;
use crate::profile::DeviceProfile;
use crate::run_env::{self, Settings};
use crate::savecard::SideBySide;
use crate::saves;
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

/// Exit code of a run whose game asked to start another executable
/// (`crates/runtime::services`); `play` then starts that game.
pub const LOADEXEC_EXIT: i32 = 101;

/// Clean supervisor restart exit code (`BB_RESTART_EXIT=102`): `runtime_restart()` exits with
/// this code when supervised by the launcher so `play` re-runs the same title with recomputed
/// arguments and environment before pushing saves once on final game exit (#879).
pub const RESTART_EXIT: i32 = 102;

/// What one save-relay pull or push did.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Sync {
    /// Done (pulled, pushed, or nothing to do); the message is save-relay's.
    Done(String),
    /// The server is unreachable: play on (pull) or push next time (push).
    Offline,
    /// Sync is unavailable until setup, or the platform has no packaged relay yet.
    LocalOnly(&'static str),
    /// Both sides changed since the last sync; nothing was touched. The two cards are what the
    /// side-by-side prompt shows (boxed: a card holds a picture).
    Conflict(Box<SideBySide>),
}

/// The player's answer to a conflict.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Keep {
    Server,
    Local,
}

/// save-relay, as the launcher uses it.
pub trait Relay {
    /// Unbundled/local-only builds do not need a relay-compatible save mapping.
    fn requires_save_mapping(&self) -> bool {
        true
    }

    fn pull(&self, game: Game, slot: u8, saves_dir: &Path, resolve: Option<Keep>) -> Result<Sync>;
    fn push(&self, game: Game, slot: u8, saves_dir: &Path, resolve: Option<Keep>) -> Result<Sync>;
}

/// The runtime, started as a child process.
pub trait Runner {
    /// Start `uncharted-run` once for `game` with `env` added and `guest_argv` (the
    /// `--guest-argv` file a LoadExec switch hands the next game) when set, and wait until it
    /// quits; Ok with its exit code.
    fn run(&self, game: Game, env: &[(String, String)], guest_argv: Option<&Path>) -> Result<i32>;
}

/// What a play session did.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Played {
    /// The final title when the collection switched executables.
    pub game: Game,
    pub pulled: Sync,
    pub exit_code: i32,
    pub pushed: Sync,
}

/// The folders a play session uses: `BB_DATA_DIR`, its `out/` and the user folder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Paths {
    /// `BB_DATA_DIR`: `bbport.ini`, `input.ini`.
    pub data_dir: PathBuf,
    /// `<data>/out`: the prepared games, `loadexec.txt`, `guest-argv.txt`.
    pub out_dir: PathBuf,
    /// `BB_USER_DIR`: saves and GPU caches.
    pub user_dir: PathBuf,
}

impl Paths {
    /// `run.py`'s layout: `out` and `user` inside `data_dir`.
    pub fn in_data_dir(data_dir: &Path) -> Paths {
        Paths {
            data_dir: data_dir.to_path_buf(),
            out_dir: data_dir.join("out"),
            user_dir: data_dir.join("user"),
        }
    }

    /// `BB_LOADEXEC_FILE`: where the runtime writes a LoadExec request.
    pub fn loadexec_file(&self) -> PathBuf {
        self.out_dir.join("loadexec.txt")
    }

    /// The `--guest-argv` file: the argument list of the game a LoadExec switch starts.
    pub fn guest_argv_file(&self) -> PathBuf {
        self.out_dir.join("guest-argv.txt")
    }

    /// The prepared folder of `game`: `out/eboot`, `out/big2`, `out/big3` (`run.py`: the
    /// executable's stem before its first `-`).
    pub fn game_out_dir(&self, game: Game) -> PathBuf {
        let exe = game.executable();
        let stem = exe.split('.').next().unwrap_or(exe);
        self.out_dir.join(stem.split('-').next().unwrap_or(stem))
    }
}

/// Everything the environment of one start is made from.
#[derive(Debug, Clone, Copy)]
pub struct Session<'a> {
    pub settings: &'a Settings,
    pub profile: &'a DeviceProfile,
    /// The variables the player set; a name here always keeps the player's value.
    pub player_env: &'a BTreeMap<String, String>,
    pub paths: &'a Paths,
    /// The OS the game runs on.
    pub os: Os,
}

impl Session<'_> {
    /// The environment to start `game` with, in name order: `run_env::build_env` (per-game
    /// defaults, the device profile, the settings, `render_size` heaps, the player's own
    /// variables), then the path variables of `run.py` `main` the player did not set
    /// (`BB_CONFIG`, `BB_INPUT_CONFIG`, `BB_GPU_USER_DIR`, `BB_USER_DIR`, and `BB_SAVEDATA_DIRS`
    /// on desktop), then `BB_LOADEXEC_FILE` and `BB_EXE`, which `run.py` always sets, then
    /// per-chapter fixes (`recipe::chapter_env`) from `<save_dir>/where.json` when neither
    /// `settings.extra` nor `player_env` overrides them.
    pub fn env(&self, game: Game) -> Result<Vec<(String, String)>> {
        let built = run_env::build_env(game, self.settings, self.profile, self.player_env)?;
        let mut env: BTreeMap<String, String> = built.into_iter().collect();
        let paths = self.paths;
        let text = |p: PathBuf| p.to_string_lossy().into_owned();
        let defaults = [
            ("BB_CONFIG", text(paths.data_dir.join("bbport.ini"))),
            ("BB_INPUT_CONFIG", text(paths.data_dir.join("input.ini"))),
            ("BB_GPU_USER_DIR", text(paths.user_dir.clone())),
            ("BB_USER_DIR", text(paths.user_dir.clone())),
            ("BB_SAVEDATA_DIRS", saves::mapping(&paths.user_dir)),
        ];
        for (name, value) in defaults {
            env.entry(name.to_owned()).or_insert(value);
        }
        env.entry("BB_RESTART_EXIT".to_owned())
            .or_insert_with(|| RESTART_EXIT.to_string());
        let prompts_dir = paths
            .game_out_dir(game)
            .join(crate::artwork::PROMPT_ATLAS_DIR);
        if prompts_dir.is_dir() {
            env.entry("BB_PROMPT_ATLAS_DIR".to_owned())
                .or_insert_with(|| text(prompts_dir));
        }
        if self.os == Os::Mac {
            let recomp_lib = paths
                .game_out_dir(game)
                .join(format!("librecomp-{}.dylib", game.key()));
            if recomp_lib.is_file() {
                env.entry("BB_RECOMP_LIB".to_owned())
                    .or_insert_with(|| text(recomp_lib));
            }
        }
        env.insert("BB_LOADEXEC_FILE".to_owned(), text(paths.loadexec_file()));
        env.insert("BB_EXE".to_owned(), game.executable().to_owned());
        let shaders_dir = paths.game_out_dir(game).join(crate::bundle::SHADER_DIR);
        if shaders_dir
            .join(crate::shader_preload::SHADER_PRELOAD_FILENAME)
            .is_file()
        {
            env.entry(crate::shader_preload::ENV_SHADER_PRELOAD_DIR.to_owned())
                .or_insert_with(|| text(shaders_dir));
        }

        let env_vec: Vec<(String, String)> =
            env.iter().map(|(k, v)| (k.clone(), v.clone())).collect();
        let save_dir = saves::mapped_save_dir(game, &env_vec)
            .unwrap_or_else(|_| saves::relay_saves_dir(&paths.user_dir, game));
        if let Ok(where_json) = fs::read_to_string(save_dir.join(crate::logs::WHERE_FILE)) {
            let where_json = crate::language::strip_utf8_bom(&where_json);
            let mut explicit = self.settings.extra.clone();
            explicit.extend(self.player_env.iter().map(|(k, v)| (k.clone(), v.clone())));
            env.extend(crate::recipe::chapter_env(
                &explicit,
                game,
                Some(where_json),
            ));
        }
        Ok(env.into_iter().collect())
    }
}

/// A LoadExec request (`crates/runtime::services`: the guest path, then one argument per line).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LoadExec {
    /// The game whose executable the first line names.
    pub game: Game,
    /// Every line, the guest path first: the next start's `--guest-argv` list.
    pub argv: Vec<String>,
}

/// Read a LoadExec request. `run.py` takes the file name of the first line (`\` or `/`
/// separated); an empty name, or one that is not a collection executable, is a plain error.
pub fn parse_loadexec(text: &str) -> Result<LoadExec> {
    let argv: Vec<String> = text.lines().map(str::to_owned).collect();
    let first = argv
        .first()
        .map(|l| l.replace('\\', "/"))
        .unwrap_or_default();
    let target = first.rsplit('/').next().unwrap_or("").trim();
    if target.is_empty() {
        return Err(Error::Launch(
            "the game asked for another executable without a name".to_owned(),
        ));
    }
    let game = Game::from_executable(target).ok_or_else(|| {
        Error::Launch(format!(
            "the game asked for {target}, which is not one of the collection's games"
        ))
    })?;
    Ok(LoadExec { game, argv })
}

/// Start `game` and follow its LoadExec switches until a run quits for good (`run.py` `main`):
/// before each start the request file is removed; exit code `LOADEXEC_EXIT` with the file
/// present starts the executable it names, with its lines written to the `--guest-argv` file
/// and the environment built again for that game; `BB_SKIP_COLLECTION_MENU=1` (the first start
/// of U1 only) becomes `0`, so a game that returns to the collection shows its menu. Any other
/// exit code, or 101 without the file, is returned as it is. The player's `BB_U1_DIRECT=1`
/// starts U1 with the collection menu's arguments (`eboot.bin ispartofuccollection`).
// Why: Selecting Uncharted 1, 2, or 3 inside the collection menu triggers PS4 LoadExec (exit 101);
// supervising that loop in the host launcher instead of exec-ing in-place lets each title start
// with a fresh address space, its own per-game BB_* fix defaults, and updated chapter fixes.
pub fn run_until_quit(runner: &dyn Runner, game: Game, session: &Session) -> Result<i32> {
    let direct = session
        .player_env
        .get("BB_U1_DIRECT")
        .is_some_and(|v| v == "1");
    run_collection_with(
        game,
        session.paths,
        direct,
        |title| session.env(title),
        |title, mut env, guest, recompute_env| loop {
            let code = runner.run(title, &env, guest)?;
            if code != RESTART_EXIT {
                return Ok((code, code));
            }
            env = recompute_env(title)?;
        },
    )
}

fn apply_switched_menu_flag(env: &mut [(String, String)], switched: bool) {
    if switched {
        for (name, value) in env.iter_mut() {
            if name == "BB_SKIP_COLLECTION_MENU" && value == "1" {
                *value = "0".to_owned();
            }
        }
    }
}

fn run_collection_with<T>(
    game: Game,
    paths: &Paths,
    u1_direct: bool,
    mut build_env: impl FnMut(Game) -> Result<Vec<(String, String)>>,
    mut run: impl FnMut(
        Game,
        Vec<(String, String)>,
        Option<&Path>,
        &mut dyn FnMut(Game) -> Result<Vec<(String, String)>>,
    ) -> Result<(i32, T)>,
) -> Result<T> {
    let loadexec = paths.loadexec_file();
    let guest_file = paths.guest_argv_file();
    let mut game = game;
    let mut guest: Option<PathBuf> = None;
    let mut switched = false;
    let mut first_argv = (game == Game::U1 && u1_direct).then(|| {
        vec![
            "/app0/eboot.bin".to_owned(),
            "eboot.bin".to_owned(),
            "ispartofuccollection".to_owned(),
        ]
    });
    loop {
        if let Some(argv) = first_argv.take() {
            write_guest_argv(&guest_file, &argv)?;
            guest = Some(guest_file.clone());
        }
        let mut make_for_title = |title: Game| -> Result<Vec<(String, String)>> {
            let mut env = build_env(title)?;
            apply_switched_menu_flag(&mut env, switched);
            Ok(env)
        };
        let env = make_for_title(game)?;
        remove_if_present(&loadexec)?;
        let (code, result) = run(game, env, guest.as_deref(), &mut make_for_title)?;
        if code != LOADEXEC_EXIT || !loadexec.is_file() {
            return Ok(result);
        }
        let bytes = fs::read(&loadexec)?;
        let next = parse_loadexec(&String::from_utf8_lossy(&bytes))?;
        write_guest_argv(&guest_file, &next.argv)?;
        game = next.game;
        guest = Some(guest_file.clone());
        switched = true;
    }
}

fn write_guest_argv(file: &Path, argv: &[String]) -> Result<()> {
    let content = argv.join("\n") + "\n";
    crate::language::write_atomic_bytes(file, content.as_bytes())
}

fn remove_if_present(path: &Path) -> Result<()> {
    match fs::remove_file(path) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => Err(e.into()),
        _ => Ok(()),
    }
}

/// The play flow: `relay.pull`; on `Conflict` ask `choose` and pull again with its answer;
/// `Offline` plays on. Then the game (`run_until_quit`: `runner.run` with the session's
/// environment, LoadExec switches followed), then `relay.push` (a conflict asks again). A
/// relay error before the game starts stops the flow (the game does not start); a push error
/// is returned after the game has quit. A conflict that save-relay still reports after the
/// player's answer is an error, so the flow never asks twice for one sync.
pub fn play(
    relay: &dyn Relay,
    runner: &dyn Runner,
    game: Game,
    session: &Session,
    choose: &dyn Fn(&str, &SideBySide) -> Result<Keep>,
) -> Result<Played> {
    let direct = session
        .player_env
        .get("BB_U1_DIRECT")
        .is_some_and(|v| v == "1");
    play_with_env(
        relay,
        runner,
        game,
        session.paths,
        direct,
        |title| session.env(title),
        choose,
    )
}

/// [`play`] with a dynamic environment builder called on the initial start and on every
/// in-game `RESTART_EXIT` (`102`) or `LOADEXEC_EXIT` (`101`), so CLI `play` can re-read
/// `settings.json` and `<save_dir>/where.json` across restarts while pulling once before the
/// first run and pushing once after final exit.
pub fn play_with_env(
    relay: &dyn Relay,
    runner: &dyn Runner,
    game: Game,
    paths: &Paths,
    u1_direct: bool,
    build_env: impl FnMut(Game) -> Result<Vec<(String, String)>>,
    choose: &dyn Fn(&str, &SideBySide) -> Result<Keep>,
) -> Result<Played> {
    run_collection_with(
        game,
        paths,
        u1_direct,
        build_env,
        |title, mut env, guest, recompute_env| {
            let user_buf = env
                .iter()
                .find(|(key, _)| key == "BB_USER_DIR")
                .map(|(_, value)| PathBuf::from(value))
                .unwrap_or_else(|| paths.user_dir.clone());
            // Snapshot the namespace before play: changing the selection while a game runs must
            // not upload this title's save to a different slot on exit or a conflict retry.
            let folder = if relay.requires_save_mapping() {
                saves::mapped_save_dir(title, &env)?
            } else {
                user_buf.clone()
            };
            // Use the runtime's snapshotted slot folder even if the selection changed since
            // its environment was built. Custom mappings retain the explicit selection.
            let slot = (1..=saves::MOST)
                .find(|&number| saves::slot_dir(&user_buf, title, number) == folder)
                .unwrap_or_else(|| saves::selected(&user_buf, title));
            let pulled = sync(
                |keep| relay.pull(title, slot, &folder, keep),
                choose,
                "pull",
            )?;
            let exit_code = loop {
                let code = runner.run(title, &env, guest)?;
                if code != RESTART_EXIT {
                    break code;
                }
                remove_if_present(&paths.loadexec_file())?;
                env = recompute_env(title)?;
            };
            let pushed = sync(
                |keep| relay.push(title, slot, &folder, keep),
                choose,
                "push",
            )?;
            Ok((
                exit_code,
                Played {
                    game: title,
                    pulled,
                    exit_code,
                    pushed,
                },
            ))
        },
    )
}

/// One pull or push: once as it is, once more with the player's answer to a conflict.
fn sync(
    step: impl Fn(Option<Keep>) -> Result<Sync>,
    choose: &dyn Fn(&str, &SideBySide) -> Result<Keep>,
    what: &str,
) -> Result<Sync> {
    let first = step(None)?;
    let Sync::Conflict(cards) = first else {
        return Ok(first);
    };
    let keep = choose(what, &cards)?;
    match step(Some(keep))? {
        Sync::Conflict(_) => Err(Error::Launch(format!(
            "save-relay still reports a conflict after the {what} was resolved"
        ))),
        done => Ok(done),
    }
}

/// The desktop runner: starts `uncharted-run` (today `bb-probe`, until piece 3.16) as a child
/// process with stdin closed (an inherited pipe cost the game its console output, `run.py`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChildRunner {
    /// The `uncharted-run` executable.
    pub program: PathBuf,
    /// Each game's dump folder (`--app0`; `run.py` `locate`: `BB_GAME_DIR[_U1..]`).
    pub game_dirs: BTreeMap<Game, PathBuf>,
    /// Each game's prepared folder, the one `prepare::prepare` wrote `boot-linked.bin` and
    /// `content.bin` into (the desktop CLI: the game's own install, `AppDirs::install`). A
    /// game not listed uses `run.py`'s layout, `Paths::game_out_dir`.
    pub prepared_dirs: BTreeMap<Game, PathBuf>,
    pub paths: Paths,
    /// `BB_TIMEOUT`: seconds until the runtime stops the game, `0` for none.
    pub timeout: String,
    /// The player's extra arguments, added last (`run.py`: `*args`).
    pub extra_args: Vec<OsString>,
}

impl ChildRunner {
    /// The folder holding `game`'s `boot-linked.bin` and `content.bin`: its entry in
    /// `prepared_dirs`, else `Paths::game_out_dir`.
    pub fn prepared_dir(&self, game: Game) -> PathBuf {
        self.prepared_dirs
            .get(&game)
            .cloned()
            .unwrap_or_else(|| self.paths.game_out_dir(game))
    }

    /// The command line after the program for one start of `game` (`run.py` `main`, the order
    /// `src/probe.c` reads: the boot image first, then options): the linked boot image,
    /// `--content-profile`, `--app0`, `--user`, `--timeout`, `--trophies` when cached, then
    /// `--guest-argv` after a switch, then the player's arguments.
    pub fn args(&self, game: Game, guest_argv: Option<&Path>) -> Result<Vec<OsString>> {
        self.args_with_env(game, &[], guest_argv)
    }

    /// Build the runtime argument vector for `game` using launch `env` to select a pre-baked
    /// `boot-res-<W>x<H>.bin` image when present (#870), wire `--patches` (`patches.bin`,
    /// `cheats.bin`, `render-720p.bin`), and build/pass `--mods <overlay.json>` (#866).
    pub fn args_with_env(
        &self,
        game: Game,
        env: &[(String, String)],
        guest_argv: Option<&Path>,
    ) -> Result<Vec<OsString>> {
        let app0 = self
            .game_dirs
            .get(&game)
            .ok_or_else(|| Error::Launch(format!("no game folder is set for {}", game.name())))?;
        let out = self.prepared_dir(game);
        let boot = crate::render_size::select_boot_image(&out, env);
        let mut args: Vec<OsString> = vec![
            boot.into(),
            "--content-profile".into(),
            out.join("content.bin").into(),
            "--app0".into(),
            app0.into(),
            "--user".into(),
            self.paths.user_dir.clone().into(),
            "--timeout".into(),
            self.timeout.clone().into(),
        ];

        let lookup = |key: &str| env.iter().find(|(k, _)| k == key).map(|(_, v)| v.as_str());
        let exe_path = {
            let candidate = app0.join(game.executable());
            if candidate.is_file() {
                candidate
            } else {
                app0.join("eboot.bin")
            }
        };

        // Up to 4 `--patches` files (`patches.bin`, `cheats.bin`, `render-720p.bin`).
        let mut patch_files: Vec<PathBuf> = Vec::new();
        let patches_bin = out.join(crate::prepare::PATCHES_FILE);
        if patches_bin.is_file() {
            patch_files.push(patches_bin);
        }
        let cheats_bin = out.join(crate::cheats::CHEATS_FILE);
        if let Some(bb_cheats) = lookup("BB_CHEATS") {
            let _ = crate::cheats::sync_cheats_bin(&exe_path, &cheats_bin, game, Some(bb_cheats));
        }
        if cheats_bin.is_file() {
            patch_files.push(cheats_bin);
        }
        if lookup("BB_RENDER_720P") == Some("1") {
            let deck_bin = out.join(crate::render_size::DECK_720P_FILE);
            let existing_ok = fs::read(&deck_bin)
                .map(|b| crate::render_size::deck_720p_bin_valid(&b))
                .unwrap_or(false);
            if !existing_ok {
                let _ = fs::remove_file(&deck_bin);
                if let Ok(elf) = fs::read(&exe_path) {
                    if let Ok(bytes) = crate::render_size::to_deck_720p_bin(&elf) {
                        let _ = fs::write(&deck_bin, bytes);
                    }
                }
            }
            if deck_bin.is_file() {
                patch_files.push(deck_bin);
            }
        }
        for pf in patch_files.into_iter().take(4) {
            args.push("--patches".into());
            args.push(pf.into());
        }

        // Mod overlay (`--mods <install>/overlay.json`).
        let mods_enabled = lookup("BB_MODS") != Some("0");
        let mods_dir = lookup("BB_MODS_DIR")
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                let in_out = out.join("mods");
                if in_out.is_dir() {
                    in_out
                } else {
                    self.paths.data_dir.join("mods")
                }
            });
        let overlay_path = out.join("overlay.json");
        if app0.is_dir() {
            let config_path = if out.join("mods.json").is_file() {
                out.join("mods.json")
            } else {
                mods_dir.join("mods.json")
            };
            if let Ok(cfg) = crate::mods::ModConfig::load(&config_path) {
                if let Ok(layers) = crate::mods::layers(app0, &mods_dir, &cfg, mods_enabled) {
                    if !layers.is_empty() || overlay_path.is_file() {
                        let _ = crate::mods::build_overlay(app0, &overlay_path, &layers);
                    }
                }
            }
        }
        if mods_enabled && overlay_path.is_file() {
            args.push("--mods".into());
            args.push(overlay_path.into());
        }

        if let Some(dir) = [out.join("trophy"), self.paths.data_dir.join("trophy")]
            .into_iter()
            .find(|dir| dir.join(crate::trophies::CACHE_FILE).is_file())
        {
            args.push("--trophies".into());
            args.push(dir.into());
        }
        if let Some(file) = guest_argv {
            args.push("--guest-argv".into());
            args.push(file.into());
        }
        args.extend(self.extra_args.iter().cloned());
        Ok(args)
    }

    /// Format a standalone `BB_RESTART_COMMAND` string for `program` + `args` on `os`.
    pub fn format_restart_command(program: &Path, args: &[OsString], os: Os) -> String {
        let quote = |raw: &str| -> String {
            if os == Os::Windows {
                if !raw.is_empty() && !raw.contains([' ', '\t', '"']) {
                    return raw.to_owned();
                }
                let escaped = raw.replace('"', "\\\"");
                format!("\"{escaped}\"")
            } else {
                if !raw.is_empty()
                    && raw
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"-_./:=+@".contains(&b))
                {
                    return raw.to_owned();
                }
                format!("'{}'", raw.replace('\'', "'\\''"))
            }
        };
        std::iter::once(quote(&program.to_string_lossy()))
            .chain(args.iter().map(|a| quote(&a.to_string_lossy())))
            .collect::<Vec<_>>()
            .join(" ")
    }

    /// Enrich `env` with `BB_RESTART_EXIT=102`, `BB_RESTART_COMMAND`, and `BB_MOD_OVERLAY`
    /// (when `--mods <path>` is present in `args`), preserving any explicit caller values.
    pub fn enrich_env(
        program: &Path,
        args: &[OsString],
        env: &[(String, String)],
        os: Os,
    ) -> Vec<(String, String)> {
        let mut map: BTreeMap<String, String> = env.iter().cloned().collect();
        map.entry("BB_RESTART_EXIT".to_owned())
            .or_insert_with(|| RESTART_EXIT.to_string());
        map.entry("BB_RESTART_COMMAND".to_owned())
            .or_insert_with(|| Self::format_restart_command(program, args, os));
        if let Some(overlay) = args
            .windows(2)
            .find(|w| w[0] == "--mods")
            .map(|w| w[1].to_string_lossy().into_owned())
        {
            map.entry("BB_MOD_OVERLAY".to_owned()).or_insert(overlay);
        }
        map.into_iter().collect()
    }
    /// Build the child-process `Command` for `program` with `args`, `env`, closed stdin,
    /// optional stdout-to-stderr relay for interactive prompts, and `host_env` cleanups.
    pub fn build_command(
        program: &Path,
        args: Vec<OsString>,
        env: &[(String, String)],
        relay_prompt_stdio: bool,
        host: &[crate::host_env::Change],
    ) -> Command {
        let mut command = Command::new(program);
        command
            .args(args)
            .envs(env.iter().map(|(k, v)| (k, v)))
            .stdin(Stdio::null());
        if relay_prompt_stdio {
            command.stdout(Stdio::from(std::io::stderr()));
        }
        if !host.is_empty() {
            crate::host_env::apply_to_command(&mut command, host);
        }
        command
    }
}

impl Runner for ChildRunner {
    fn run(&self, game: Game, env: &[(String, String)], guest_argv: Option<&Path>) -> Result<i32> {
        let args = self.args_with_env(game, env, guest_argv)?;
        let child_env = Self::enrich_env(&self.program, &args, env, Os::current());
        let status = Self::build_command(&self.program, args, &child_env, false, &[])
            .status()
            .map_err(|e| {
                Error::Launch(format!("could not start {}: {e}", self.program.display()))
            })?;
        status.code().ok_or_else(|| {
            Error::Launch(format!(
                "{} was stopped before it returned an exit code",
                self.program.display()
            ))
        })
    }
}

/// A program in the same folder as `exe`, with the OS's executable suffix.
pub fn beside_exe(exe: &Path, name: &str) -> PathBuf {
    let file = format!("{name}{}", std::env::consts::EXE_SUFFIX);
    match exe.parent() {
        Some(dir) if !dir.as_os_str().is_empty() => dir.join(file),
        _ => PathBuf::from(file),
    }
}

/// A program in the same folder as `exe`, using `os`'s executable suffix (`.exe` on
/// [`Os::Windows`], empty elsewhere) so cross-OS callers and tests resolve deterministically (#911).
pub fn beside_exe_for_os(exe: &Path, name: &str, os: Os) -> PathBuf {
    let suffix = if os == Os::Windows { ".exe" } else { "" };
    let file = format!("{name}{suffix}");
    match exe.parent() {
        Some(dir) if !dir.as_os_str().is_empty() => dir.join(file),
        _ => PathBuf::from(file),
    }
}

/// Resolves the pure-Rust `uncharted-run` loader (#911, #803, #639).
///
/// Packaged desktop layouts stage the GPU-linked `uncharted-run` binary inside `bin/` next to its
/// bundled shared libraries (`bin/uncharted-run.exe` on Windows, `bin/uncharted-run` on Linux);
/// prefer that copy when it is a file and fall back to `uncharted-run` beside `exe`.
pub fn resolve_runtime_program(exe: &Path, os: Os) -> PathBuf {
    if matches!(os, Os::Windows | Os::Linux) {
        if let Some(dir) = exe.parent().filter(|d| !d.as_os_str().is_empty()) {
            let bin_name = if os == Os::Windows {
                "uncharted-run.exe"
            } else {
                "uncharted-run"
            };
            let candidate = dir.join("bin").join(bin_name);
            if candidate.is_file() {
                return candidate;
            }
        }
    }
    beside_exe(exe, "uncharted-run")
}

#[cfg(test)]
mod tests;

#[cfg(test)]
mod exe_resolution_tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(label: &str) -> Self {
            static NEXT: AtomicUsize = AtomicUsize::new(0);
            let n = NEXT.fetch_add(1, Ordering::Relaxed);
            let dir = std::env::temp_dir().join(format!(
                "uncharted-launch-exe-{label}-{}-{n}",
                std::process::id()
            ));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            Self(dir)
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn beside_exe_handles_parent_relative_and_root_paths() {
        let suffix = std::env::consts::EXE_SUFFIX;
        let expected_cli = format!("uncharted-universal{suffix}");

        assert_eq!(
            beside_exe(
                Path::new("/opt/uncharted/uncharted-app"),
                "uncharted-universal"
            ),
            Path::new("/opt/uncharted").join(&expected_cli)
        );
        assert_eq!(
            beside_exe(Path::new("uncharted-universal"), "uncharted-universal"),
            PathBuf::from(&expected_cli)
        );
        assert_eq!(
            beside_exe(Path::new("/"), "uncharted-universal"),
            PathBuf::from(&expected_cli)
        );
        assert_eq!(
            beside_exe(Path::new(""), "uncharted-universal"),
            PathBuf::from(&expected_cli)
        );
    }

    #[test]
    fn resolve_runtime_program_prefers_packaged_bin_on_linux_and_ignores_dir() {
        let temp = TempDir::new("linux-bin");
        let exe = temp.0.join("uncharted-universal");
        let bin_runner = temp.0.join("bin").join("uncharted-run");
        fs::create_dir_all(&bin_runner).unwrap();
        assert_eq!(
            resolve_runtime_program(&exe, Os::Linux),
            beside_exe(&exe, "uncharted-run")
        );

        fs::remove_dir_all(&bin_runner).unwrap();
        fs::write(&bin_runner, b"runner").unwrap();
        assert_eq!(resolve_runtime_program(&exe, Os::Linux), bin_runner);
    }

    #[test]
    fn resolve_runtime_program_prefers_packaged_bin_on_windows() {
        let temp = TempDir::new("win-bin");
        let exe = temp.0.join("uncharted-universal.exe");
        let bin_runner = temp.0.join("bin").join("uncharted-run.exe");
        fs::create_dir_all(bin_runner.parent().unwrap()).unwrap();
        fs::write(&bin_runner, b"runner").unwrap();

        assert_eq!(resolve_runtime_program(&exe, Os::Windows), bin_runner);
    }

    #[test]
    fn resolve_runtime_program_falls_back_when_bin_absent_or_on_mac() {
        let temp = TempDir::new("fallback");
        let exe = temp.0.join("uncharted-universal");
        assert_eq!(
            resolve_runtime_program(&exe, Os::Linux),
            beside_exe(&exe, "uncharted-run")
        );

        let bin_runner = temp.0.join("bin").join("uncharted-run");
        fs::create_dir_all(bin_runner.parent().unwrap()).unwrap();
        fs::write(&bin_runner, b"runner").unwrap();
        assert_eq!(
            resolve_runtime_program(&exe, Os::Mac),
            beside_exe(&exe, "uncharted-run")
        );
    }

    #[test]
    fn beside_exe_for_os_appends_exe_only_for_windows_and_handles_bare_exe() {
        let dir_exe = Path::new("/opt/uu/uncharted-universal");
        assert_eq!(
            beside_exe_for_os(dir_exe, "uncharted-app", Os::Linux),
            PathBuf::from("/opt/uu/uncharted-app")
        );
        assert_eq!(
            beside_exe_for_os(dir_exe, "uncharted-app", Os::Mac),
            PathBuf::from("/opt/uu/uncharted-app")
        );
        assert_eq!(
            beside_exe_for_os(dir_exe, "uncharted-app", Os::Windows),
            PathBuf::from("/opt/uu/uncharted-app.exe")
        );
        assert_eq!(
            beside_exe_for_os(
                Path::new("uncharted-universal"),
                "uncharted-app",
                Os::Windows
            ),
            PathBuf::from("uncharted-app.exe")
        );
    }

    #[test]
    fn write_guest_argv_writes_atomically_with_trailing_newline() {
        let temp = TempDir::new("guest-argv-atomic");
        let target = temp.0.join("nested").join("guest_argv.txt");
        write_guest_argv(&target, &["/app0/eboot.bin".into(), "arg1".into()]).unwrap();
        assert_eq!(
            fs::read_to_string(&target).unwrap(),
            "/app0/eboot.bin\narg1\n"
        );
    }
}
