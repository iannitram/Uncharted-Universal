//! Teaching guide — What it does: Play (SPEC.md M7, M10, M18): pull the save, start the game with the device profile and `run_env`, wait for it to...
//! How it fits: Called by app/src/main.rs, app/src/screen.rs; coordinates with error, games::Game.
//! What to read next: crates/core/src/run_env.rs and crates/cli/src/commands.rs.
//!
//! Play (SPEC.md M7, M10, M18): pull the save, start the game with the device profile and
//! `run_env`, wait for it to quit, push the save. save-relay does the syncing through `Relay`
//! (the bundled desktop CLI adapter is in `relay.rs`);
//! the game is started through `Runner`; both are traits so the flow is tested with fakes.
//! Replaces `main` of `run.py`: the LOADEXEC loop (a game that starts another executable), the
//! path variables it sets and the `bb-probe` command line. The shape is copied from
//! iannitram/totk-native's `launch.rs` (MIT).
//!
//! `docs/code-map.md` calls the second trait `Game`; it is `Runner` here because `games::Game`
//! is the enum of the three games.
//!
//! `ChildRunner::args` passes the prepared boot image, content profile and trophies (the CLI's
//! `RuntimeRunner` uses it, #666). Not here yet: `run.py`'s render-size image, patch files and
//! cheats, `BB_RESTART_COMMAND`, and the Windows no-console flag (`std::os` stays out of this
//! module; the app is a window app).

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

/// `run.py`'s `LOADEXEC_EXIT`: the exit code of a run whose game asked to start another
/// executable (`runtime_services.c`); `play` then starts that game.
pub const LOADEXEC_EXIT: i32 = 101;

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

/// The folders a play session uses: `run.py`'s `BB_DATA_DIR`, its `out/` and the user folder.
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
        env.insert("BB_LOADEXEC_FILE".to_owned(), text(paths.loadexec_file()));
        env.insert("BB_EXE".to_owned(), game.executable().to_owned());

        let env_vec: Vec<(String, String)> =
            env.iter().map(|(k, v)| (k.clone(), v.clone())).collect();
        let save_dir = saves::mapped_save_dir(game, &env_vec)
            .unwrap_or_else(|_| saves::relay_saves_dir(&paths.user_dir, game));
        if let Ok(where_json) = fs::read_to_string(save_dir.join(crate::logs::WHERE_FILE)) {
            let mut explicit = self.settings.extra.clone();
            explicit.extend(self.player_env.iter().map(|(k, v)| (k.clone(), v.clone())));
            env.extend(crate::recipe::chapter_env(
                &explicit,
                game,
                Some(&where_json),
            ));
        }
        Ok(env.into_iter().collect())
    }
}

/// A LoadExec request (`runtime_services.c`: the guest path, then one argument per line).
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
    run_collection(game, session, |title, env, guest| {
        let code = runner.run(title, env, guest)?;
        Ok((code, code))
    })
}

fn run_collection<T>(
    game: Game,
    session: &Session,
    mut run: impl FnMut(Game, &[(String, String)], Option<&Path>) -> Result<(i32, T)>,
) -> Result<T> {
    let loadexec = session.paths.loadexec_file();
    let guest_file = session.paths.guest_argv_file();
    let mut game = game;
    let mut guest: Option<PathBuf> = None;
    let mut switched = false;
    // `BB_U1_DIRECT=1` (Linux fork experiment): start eboot.bin the way the collection menu
    // starts a game, to boot Uncharted 1 past the menu.
    let direct = session
        .player_env
        .get("BB_U1_DIRECT")
        .is_some_and(|v| v == "1");
    let mut first_argv = (game == Game::U1 && direct).then(|| {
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
        let mut env = session.env(game)?;
        if switched {
            for (name, value) in env.iter_mut() {
                if name == "BB_SKIP_COLLECTION_MENU" && value == "1" {
                    *value = "0".to_owned();
                }
            }
        }
        remove_if_present(&loadexec)?;
        let (code, result) = run(game, &env, guest.as_deref())?;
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
    if let Some(dir) = file.parent() {
        fs::create_dir_all(dir)?;
    }
    fs::write(file, argv.join("\n") + "\n")?;
    Ok(())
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
    run_collection(game, session, |title, env, guest| {
        let user = env
            .iter()
            .find(|(key, _)| key == "BB_USER_DIR")
            .map(|(_, value)| Path::new(value))
            .unwrap_or(&session.paths.user_dir);
        // Snapshot the namespace before play: changing the selection while a game runs must
        // not upload this title's save to a different slot on exit or a conflict retry.
        let folder = if relay.requires_save_mapping() {
            saves::mapped_save_dir(title, env)?
        } else {
            user.to_path_buf()
        };
        // Use the runtime's snapshotted slot folder even if the selection changed since
        // its environment was built. Custom mappings retain the explicit selection.
        let slot = (1..=saves::MOST)
            .find(|&number| saves::slot_dir(user, title, number) == folder)
            .unwrap_or_else(|| saves::selected(user, title));
        let pulled = sync(
            |keep| relay.pull(title, slot, &folder, keep),
            choose,
            "pull",
        )?;
        let exit_code = runner.run(title, env, guest)?;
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
    })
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
        let app0 = self
            .game_dirs
            .get(&game)
            .ok_or_else(|| Error::Launch(format!("no game folder is set for {}", game.name())))?;
        let out = self.prepared_dir(game);
        let mut args: Vec<OsString> = vec![
            out.join("boot-linked.bin").into(),
            "--content-profile".into(),
            out.join("content.bin").into(),
            "--app0".into(),
            app0.into(),
            "--user".into(),
            self.paths.user_dir.clone().into(),
            "--timeout".into(),
            self.timeout.clone().into(),
        ];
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
}

impl Runner for ChildRunner {
    fn run(&self, game: Game, env: &[(String, String)], guest_argv: Option<&Path>) -> Result<i32> {
        let args = self.args(game, guest_argv)?;
        let status = Command::new(&self.program)
            .args(args)
            .envs(env.iter().map(|(k, v)| (k, v)))
            .stdin(Stdio::null())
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

#[cfg(test)]
mod tests;
