//! Teaching guide — What it does: Tests of `launch` with a fake `Relay` and a fake `Runner`.
//! How it fits: Called by cargo test / CMake / unittest test runners; coordinates with profile, savecard::SaveCard.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! Tests of `launch` with a fake `Relay` and a fake `Runner`. The LoadExec cases mirror the loop
//! of `run.py` `main`: the request file, exit code 101, the next executable and its arguments,
//! the collection-menu switch and the per-game defaults of each start.

use super::*;
use crate::profile;
use crate::savecard::SaveCard;
use std::cell::RefCell;
use std::collections::VecDeque;
use std::sync::atomic::{AtomicU32, Ordering};

/// A fresh temp folder under `std::env::temp_dir()`, removed on drop.
struct Temp(PathBuf);

impl Temp {
    fn new() -> Temp {
        static N: AtomicU32 = AtomicU32::new(0);
        let path = std::env::temp_dir().join(format!(
            "uncharted-launch-test-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        Temp(path)
    }
}

impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// One relay call: "pull" or "push", and the answer it carried.
type Call = (&'static str, Option<Keep>);

/// save-relay with scripted answers, recording every call.
#[derive(Default)]
struct FakeRelay {
    pulls: RefCell<VecDeque<Result<Sync>>>,
    pushes: RefCell<VecDeque<Result<Sync>>>,
    calls: RefCell<Vec<Call>>,
    targets: RefCell<Vec<(Game, u8, PathBuf)>>,
}

impl FakeRelay {
    fn new(pulls: Vec<Result<Sync>>, pushes: Vec<Result<Sync>>) -> FakeRelay {
        FakeRelay {
            pulls: RefCell::new(pulls.into()),
            pushes: RefCell::new(pushes.into()),
            calls: RefCell::default(),
            targets: RefCell::default(),
        }
    }

    fn calls(&self) -> Vec<Call> {
        self.calls.borrow().clone()
    }
}

impl Relay for FakeRelay {
    fn pull(&self, game: Game, slot: u8, saves_dir: &Path, resolve: Option<Keep>) -> Result<Sync> {
        self.targets
            .borrow_mut()
            .push((game, slot, saves_dir.to_path_buf()));
        self.calls.borrow_mut().push(("pull", resolve));
        self.pulls
            .borrow_mut()
            .pop_front()
            .expect("unexpected pull")
    }

    fn push(&self, game: Game, slot: u8, saves_dir: &Path, resolve: Option<Keep>) -> Result<Sync> {
        self.targets
            .borrow_mut()
            .push((game, slot, saves_dir.to_path_buf()));
        self.calls.borrow_mut().push(("push", resolve));
        self.pushes
            .borrow_mut()
            .pop_front()
            .expect("unexpected push")
    }
}

/// One scripted run: the exit code, and the LoadExec request it leaves behind, if any.
struct Exit {
    code: i32,
    loadexec: Option<&'static str>,
}

fn exit(code: i32) -> Exit {
    Exit {
        code,
        loadexec: None,
    }
}

fn switch(request: &'static str) -> Exit {
    Exit {
        code: LOADEXEC_EXIT,
        loadexec: Some(request),
    }
}

/// What one start saw.
#[derive(Debug, Clone)]
struct Start {
    game: Game,
    env: BTreeMap<String, String>,
    guest_argv: Option<String>,
    loadexec_present: bool,
}

/// The runtime with scripted exits, recording every start.
struct FakeRunner {
    exits: RefCell<VecDeque<Exit>>,
    starts: RefCell<Vec<Start>>,
}

impl FakeRunner {
    fn new(exits: Vec<Exit>) -> FakeRunner {
        FakeRunner {
            exits: RefCell::new(exits.into()),
            starts: RefCell::default(),
        }
    }

    fn starts(&self) -> Vec<Start> {
        self.starts.borrow().clone()
    }
}

impl Runner for FakeRunner {
    fn run(&self, game: Game, env: &[(String, String)], guest_argv: Option<&Path>) -> Result<i32> {
        let env: BTreeMap<String, String> = env.iter().cloned().collect();
        let file = PathBuf::from(&env["BB_LOADEXEC_FILE"]);
        self.starts.borrow_mut().push(Start {
            game,
            guest_argv: guest_argv.map(|p| fs::read_to_string(p).unwrap()),
            loadexec_present: file.exists(),
            env,
        });
        let next = self.exits.borrow_mut().pop_front().expect("unexpected run");
        if let Some(request) = next.loadexec {
            fs::create_dir_all(file.parent().unwrap()).unwrap();
            fs::write(&file, request).unwrap();
        }
        Ok(next.code)
    }
}

fn card(game: Game, saved_unix: u64) -> SaveCard {
    SaveCard {
        game,
        slot: "SAVEDATA00".to_owned(),
        picture: None,
        title: None,
        detail: None,
        saved_unix,
        play_time_secs: None,
        device: None,
        build_id: None,
    }
}

fn conflict() -> Sync {
    Sync::Conflict(Box::new(SideBySide {
        server: card(Game::U2, 200),
        local: card(Game::U2, 100),
        server_is_newer: true,
    }))
}

fn done(message: &str) -> Result<Sync> {
    Ok(Sync::Done(message.to_owned()))
}

/// A session in `temp` on the desktop profile with `player` as the player's variables.
struct Fixture {
    _temp: Temp,
    settings: Settings,
    player: BTreeMap<String, String>,
    paths: Paths,
}

impl Fixture {
    fn new(player: &[(&str, &str)]) -> Fixture {
        let temp = Temp::new();
        let paths = Paths::in_data_dir(&temp.0);
        Fixture {
            _temp: temp,
            settings: Settings::default(),
            player: player
                .iter()
                .map(|(k, v)| ((*k).to_owned(), (*v).to_owned()))
                .collect(),
            paths,
        }
    }

    fn session(&self, os: Os) -> Session<'_> {
        Session {
            settings: &self.settings,
            profile: profile::by_id("desktop").unwrap(),
            player_env: &self.player,
            paths: &self.paths,
            os,
        }
    }
}

fn never_asked(_: &str, _: &SideBySide) -> Result<Keep> {
    panic!("no conflict was expected")
}

#[test]
fn clean_pull_play_push() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(vec![done("pulled")], vec![done("pushed")]);
    let runner = FakeRunner::new(vec![exit(0)]);
    let played = play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Linux),
        &never_asked,
    )
    .unwrap();
    assert_eq!(
        played,
        Played {
            game: Game::U2,
            pulled: Sync::Done("pulled".to_owned()),
            exit_code: 0,
            pushed: Sync::Done("pushed".to_owned()),
        }
    );
    assert_eq!(relay.calls(), vec![("pull", None), ("push", None)]);
    assert_eq!(runner.starts().len(), 1);
    assert_eq!(runner.starts()[0].game, Game::U2);
}

#[test]
fn pull_conflict_keep_local_pulls_again_with_the_answer() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(
        vec![Ok(conflict()), done("kept local")],
        vec![done("pushed")],
    );
    let runner = FakeRunner::new(vec![exit(0)]);
    let asked = RefCell::new(0);
    let choose = |_: &str, cards: &SideBySide| {
        assert!(cards.server_is_newer);
        *asked.borrow_mut() += 1;
        Ok(Keep::Local)
    };
    let played = play(&relay, &runner, Game::U2, &fx.session(Os::Linux), &choose).unwrap();
    assert_eq!(*asked.borrow(), 1);
    assert_eq!(played.pulled, Sync::Done("kept local".to_owned()));
    assert_eq!(
        relay.calls(),
        vec![("pull", None), ("pull", Some(Keep::Local)), ("push", None)]
    );
}

#[test]
fn pull_conflict_keep_server() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(
        vec![Ok(conflict()), done("took the server's")],
        vec![done("pushed")],
    );
    let runner = FakeRunner::new(vec![exit(0)]);
    let played = play(
        &relay,
        &runner,
        Game::U3,
        &fx.session(Os::Linux),
        &|_, _| Ok(Keep::Server),
    )
    .unwrap();
    assert_eq!(played.pulled, Sync::Done("took the server's".to_owned()));
    assert_eq!(relay.calls()[1], ("pull", Some(Keep::Server)));
    assert_eq!(runner.starts().len(), 1);
}

#[test]
fn offline_pull_plays_on() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(vec![Ok(Sync::Offline)], vec![Ok(Sync::Offline)]);
    let runner = FakeRunner::new(vec![exit(0)]);
    let played = play(
        &relay,
        &runner,
        Game::U1,
        &fx.session(Os::Linux),
        &never_asked,
    )
    .unwrap();
    assert_eq!(played.pulled, Sync::Offline);
    assert_eq!(played.pushed, Sync::Offline);
    assert_eq!(runner.starts().len(), 1);
}

#[test]
fn pull_error_stops_before_the_game_starts() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(vec![Err(Error::Launch("relay broke".to_owned()))], vec![]);
    let runner = FakeRunner::new(vec![]);
    let err = play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Linux),
        &never_asked,
    )
    .unwrap_err();
    assert_eq!(err, Error::Launch("relay broke".to_owned()));
    assert!(runner.starts().is_empty());
    assert_eq!(relay.calls(), vec![("pull", None)]);
}

#[test]
fn error_on_the_resolved_pull_stops_before_the_game_starts() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(
        vec![Ok(conflict()), Err(Error::Launch("relay broke".to_owned()))],
        vec![],
    );
    let runner = FakeRunner::new(vec![]);
    let err = play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Linux),
        &|_, _| Ok(Keep::Local),
    )
    .unwrap_err();
    assert_eq!(err.code(), "launch");
    assert!(runner.starts().is_empty());
}

#[test]
fn a_conflict_left_after_the_answer_is_an_error() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(vec![Ok(conflict()), Ok(conflict())], vec![]);
    let runner = FakeRunner::new(vec![]);
    let err = play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Linux),
        &|_, _| Ok(Keep::Server),
    )
    .unwrap_err();
    assert_eq!(err.code(), "launch");
    assert!(err.to_string().contains("still reports a conflict"));
    assert!(runner.starts().is_empty());
}

#[test]
fn push_error_is_returned_after_the_game_quits() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(
        vec![done("pulled")],
        vec![Err(Error::Launch("push failed".to_owned()))],
    );
    let runner = FakeRunner::new(vec![exit(0)]);
    let err = play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Linux),
        &never_asked,
    )
    .unwrap_err();
    assert_eq!(err, Error::Launch("push failed".to_owned()));
    assert_eq!(runner.starts().len(), 1);
    assert_eq!(relay.calls(), vec![("pull", None), ("push", None)]);
}

#[test]
fn push_conflict_asks_and_pushes_again() {
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(
        vec![done("pulled")],
        vec![Ok(conflict()), done("pushed local")],
    );
    let runner = FakeRunner::new(vec![exit(0)]);
    let played = play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Linux),
        &|_, _| Ok(Keep::Local),
    )
    .unwrap();
    assert_eq!(played.pushed, Sync::Done("pushed local".to_owned()));
    assert_eq!(
        relay.calls(),
        vec![("pull", None), ("push", None), ("push", Some(Keep::Local))]
    );
}

#[test]
fn exit_code_is_passed_through() {
    for code in [1, -1, 3, 255] {
        let fx = Fixture::new(&[]);
        let relay = FakeRelay::new(vec![done("pulled")], vec![done("pushed")]);
        let runner = FakeRunner::new(vec![exit(code)]);
        let played = play(
            &relay,
            &runner,
            Game::U2,
            &fx.session(Os::Linux),
            &never_asked,
        )
        .unwrap();
        assert_eq!(played.exit_code, code);
    }
}

#[test]
fn runner_error_stops_before_the_push() {
    struct Broken;
    impl Runner for Broken {
        fn run(&self, _: Game, _: &[(String, String)], _: Option<&Path>) -> Result<i32> {
            Err(Error::Launch("could not start".to_owned()))
        }
    }
    let fx = Fixture::new(&[]);
    let relay = FakeRelay::new(vec![done("pulled")], vec![]);
    let err = play(
        &relay,
        &Broken,
        Game::U2,
        &fx.session(Os::Linux),
        &never_asked,
    )
    .unwrap_err();
    assert_eq!(err.code(), "launch");
    assert_eq!(relay.calls(), vec![("pull", None)]);
}

#[test]
fn loadexec_switch_starts_the_named_game_with_its_arguments() {
    let fx = Fixture::new(&[]);
    let runner = FakeRunner::new(vec![
        switch("/app0/big2-ps4_Shipping.elf\nbig2-ps4_Shipping.elf\nispartofuccollection"),
        exit(0),
    ]);
    let code = run_until_quit(&runner, Game::U1, &fx.session(Os::Linux)).unwrap();
    assert_eq!(code, 0);
    let starts = runner.starts();
    assert_eq!(starts.len(), 2);
    assert_eq!(starts[0].game, Game::U1);
    assert_eq!(starts[0].guest_argv, None);
    assert_eq!(starts[0].env["BB_EXE"], "eboot.bin");
    assert_eq!(starts[0].env["BB_SKIP_COLLECTION_MENU"], "1");
    assert_eq!(starts[1].game, Game::U2);
    assert_eq!(starts[1].env["BB_EXE"], "big2-ps4_Shipping.elf");
    assert_eq!(
        starts[1].guest_argv.as_deref(),
        Some("/app0/big2-ps4_Shipping.elf\nbig2-ps4_Shipping.elf\nispartofuccollection\n")
    );
    // Each start gets its own game's defaults (U1: no tiny readback, U2: on).
    assert_eq!(starts[0].env["BB_TINY_READBACK"], "0");
    assert_eq!(starts[1].env["BB_TINY_READBACK"], "1");
    // The request file is removed before every start.
    assert!(starts.iter().all(|s| !s.loadexec_present));
}

#[test]
fn back_to_the_collection_shows_its_menu() {
    let fx = Fixture::new(&[]);
    let runner = FakeRunner::new(vec![
        switch("/app0/big3-ps4_Shipping.elf"),
        switch("\\app0\\eboot.bin\r\neboot.bin"),
        exit(7),
    ]);
    let code = run_until_quit(&runner, Game::U1, &fx.session(Os::Linux)).unwrap();
    assert_eq!(code, 7);
    let starts = runner.starts();
    assert_eq!(
        starts.iter().map(|s| s.game).collect::<Vec<_>>(),
        vec![Game::U1, Game::U3, Game::U1]
    );
    assert_eq!(starts[0].env["BB_SKIP_COLLECTION_MENU"], "1");
    assert_eq!(starts[2].env["BB_SKIP_COLLECTION_MENU"], "0");
    assert_eq!(starts[1].env["BB_COPY64_EOP_READBACK"], "1");
    assert!(!starts[2].env.contains_key("BB_COPY64_EOP_READBACK"));
    assert_eq!(
        starts[2].guest_argv.as_deref(),
        Some("\\app0\\eboot.bin\neboot.bin\n")
    );
}

#[test]
fn exit_101_without_a_request_is_returned() {
    let fx = Fixture::new(&[]);
    let runner = FakeRunner::new(vec![exit(LOADEXEC_EXIT)]);
    let code = run_until_quit(&runner, Game::U2, &fx.session(Os::Linux)).unwrap();
    assert_eq!(code, LOADEXEC_EXIT);
    assert_eq!(runner.starts().len(), 1);
}

#[test]
fn a_stale_request_is_removed_before_the_start() {
    let fx = Fixture::new(&[]);
    fs::create_dir_all(&fx.paths.out_dir).unwrap();
    fs::write(fx.paths.loadexec_file(), "/app0/eboot.bin\n").unwrap();
    let runner = FakeRunner::new(vec![exit(LOADEXEC_EXIT)]);
    let code = run_until_quit(&runner, Game::U2, &fx.session(Os::Linux)).unwrap();
    assert_eq!(code, LOADEXEC_EXIT);
    assert!(!runner.starts()[0].loadexec_present);
    assert_eq!(runner.starts().len(), 1);
}

#[test]
fn a_request_without_a_name_is_an_error() {
    let fx = Fixture::new(&[]);
    let runner = FakeRunner::new(vec![switch("")]);
    let err = run_until_quit(&runner, Game::U2, &fx.session(Os::Linux)).unwrap_err();
    assert_eq!(err.code(), "launch");
    assert!(err.to_string().contains("without a name"));
}

#[test]
fn parse_loadexec_reads_the_first_line_name() {
    let req = parse_loadexec("/app0/big3-ps4_Shipping.elf\narg").unwrap();
    assert_eq!(req.game, Game::U3);
    assert_eq!(req.argv, vec!["/app0/big3-ps4_Shipping.elf", "arg"]);
    assert_eq!(
        parse_loadexec("C:\\dump\\eboot.bin").unwrap().game,
        Game::U1
    );
    assert_eq!(parse_loadexec("/app0/").unwrap_err().code(), "launch");
    let unknown = parse_loadexec("/app0/other.elf").unwrap_err();
    assert!(unknown.to_string().contains("other.elf"));
}

#[test]
fn u1_direct_starts_eboot_as_part_of_the_collection() {
    let fx = Fixture::new(&[("BB_U1_DIRECT", "1")]);
    let runner = FakeRunner::new(vec![exit(0)]);
    run_until_quit(&runner, Game::U1, &fx.session(Os::Linux)).unwrap();
    let start = &runner.starts()[0];
    assert_eq!(
        start.guest_argv.as_deref(),
        Some("/app0/eboot.bin\neboot.bin\nispartofuccollection\n")
    );
    assert!(!start.env.contains_key("BB_SKIP_COLLECTION_MENU"));
}

#[test]
fn session_env_sets_the_path_variables() {
    let fx = Fixture::new(&[]);
    let env: BTreeMap<String, String> = fx
        .session(Os::Linux)
        .env(Game::U2)
        .unwrap()
        .into_iter()
        .collect();
    let path = |p: PathBuf| p.to_string_lossy().into_owned();
    assert_eq!(env["BB_CONFIG"], path(fx.paths.data_dir.join("bbport.ini")));
    assert_eq!(
        env["BB_INPUT_CONFIG"],
        path(fx.paths.data_dir.join("input.ini"))
    );
    assert_eq!(env["BB_GPU_USER_DIR"], path(fx.paths.user_dir.clone()));
    assert_eq!(env["BB_USER_DIR"], path(fx.paths.user_dir.clone()));
    assert_eq!(env["BB_LOADEXEC_FILE"], path(fx.paths.loadexec_file()));
    assert_eq!(env["BB_EXE"], "big2-ps4_Shipping.elf");
    assert_eq!(env["BB_SAVEDATA_DIRS"], saves::mapping(&fx.paths.user_dir));
    // run_env's per-game defaults and fixed shader hashes are there too.
    assert_eq!(env["BB_GPU_MERGE"], "0");
    assert_eq!(env["BB_VELOCITY_PS"], "f4b18264");
}

#[test]
fn session_env_on_windows_uses_the_selected_slots() {
    let fx = Fixture::new(&[]);
    let env = fx.session(Os::Windows).env(Game::U2).unwrap();
    assert!(env.contains(&(
        "BB_SAVEDATA_DIRS".into(),
        saves::mapping(&fx.paths.user_dir)
    )));
}

#[test]
fn the_players_path_variables_win() {
    let fx = Fixture::new(&[
        ("BB_CONFIG", "/mine/bbport.ini"),
        ("BB_GPU_USER_DIR", "/mine/gpu"),
        ("BB_SAVEDATA_DIRS", "SAVEDATA01=Mine"),
    ]);
    let env: BTreeMap<String, String> = fx
        .session(Os::Linux)
        .env(Game::U1)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_CONFIG"], "/mine/bbport.ini");
    assert_eq!(env["BB_GPU_USER_DIR"], "/mine/gpu");
    assert_eq!(env["BB_SAVEDATA_DIRS"], "SAVEDATA01=Mine");
}

#[test]
fn session_env_includes_game_res_heaps() {
    let fx = Fixture::new(&[("BB_GAME_RES", "2560x1440")]);
    let env: BTreeMap<String, String> = fx
        .session(Os::Linux)
        .env(Game::U2)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_GAME_RES"], "2560x1440");
    assert!(env.contains_key("BB_GAME_RT_MB"));
}

#[test]
fn paths_follow_run_py_layout() {
    let paths = Paths::in_data_dir(Path::new("data"));
    assert_eq!(paths.out_dir, Path::new("data").join("out"));
    assert_eq!(paths.user_dir, Path::new("data").join("user"));
    assert_eq!(
        paths.guest_argv_file(),
        Path::new("data").join("out").join("guest-argv.txt")
    );
    assert_eq!(
        paths.game_out_dir(Game::U1),
        Path::new("data").join("out").join("eboot")
    );
    assert_eq!(
        paths.game_out_dir(Game::U2),
        Path::new("data").join("out").join("big2")
    );
    assert_eq!(
        paths.game_out_dir(Game::U3),
        Path::new("data").join("out").join("big3")
    );
}

fn child(program: &str) -> ChildRunner {
    ChildRunner {
        program: PathBuf::from(program),
        game_dirs: [(Game::U2, PathBuf::from("dump-u2"))].into(),
        prepared_dirs: BTreeMap::new(),
        paths: Paths::in_data_dir(Path::new("data")),
        timeout: "0".to_owned(),
        extra_args: vec!["--extra".into()],
    }
}

#[test]
fn child_runner_command_line_is_run_py_s() {
    let runner = child("uncharted-run");
    let out = Path::new("data").join("out").join("big2");
    let want: Vec<OsString> = vec![
        out.join("boot-linked.bin").into(),
        "--content-profile".into(),
        out.join("content.bin").into(),
        "--app0".into(),
        "dump-u2".into(),
        "--user".into(),
        Path::new("data").join("user").into(),
        "--timeout".into(),
        "0".into(),
        "--extra".into(),
    ];
    assert_eq!(runner.args(Game::U2, None).unwrap(), want);
    let with_argv = runner
        .args(Game::U2, Some(Path::new("guest-argv.txt")))
        .unwrap();
    assert_eq!(
        with_argv[9..],
        [
            OsString::from("--guest-argv"),
            "guest-argv.txt".into(),
            "--extra".into()
        ]
    );
}

#[test]
fn child_runner_reads_a_prepared_install_in_place_of_run_py_s_out_folder() {
    // The desktop CLI prepares each game into its own install folder, not `<data>/out/<stem>`
    // (#666): the boot image and the content profile come from there.
    let mut runner = child("uncharted-run");
    let install = Path::new("installs").join("u2");
    runner.prepared_dirs.insert(Game::U2, install.clone());
    assert_eq!(runner.prepared_dir(Game::U2), install);
    assert_eq!(
        runner.prepared_dir(Game::U3),
        Path::new("data").join("out").join("big3")
    );
    let args = runner.args(Game::U2, None).unwrap();
    assert_eq!(args[0], install.join("boot-linked.bin").into_os_string());
    assert_eq!(
        args[1..3],
        [
            OsString::from("--content-profile"),
            install.join("content.bin").into()
        ]
    );
    assert_eq!(args[3..5], [OsString::from("--app0"), "dump-u2".into()]);
}

#[test]
fn child_runner_needs_the_game_folder() {
    let err = child("uncharted-run").args(Game::U1, None).unwrap_err();
    assert_eq!(err.code(), "launch");
    assert!(err.to_string().contains("Uncharted 1"));
}

#[test]
fn child_runner_reports_a_missing_program() {
    let temp = Temp::new();
    let missing = temp.0.join("no-such-uncharted-run");
    let err = child(missing.to_str().unwrap())
        .run(Game::U2, &[], None)
        .unwrap_err();
    assert_eq!(err.code(), "launch");
    assert!(err.to_string().contains("could not start"));
}

#[test]
fn a_titles_slot_stays_fixed_through_conflicts_and_exit() {
    let fx = Fixture::new(&[]);
    saves::select(&fx.paths.user_dir, Game::U2, 3).unwrap();
    let relay = FakeRelay::new(
        vec![Ok(conflict()), done("pulled")],
        vec![Ok(conflict()), done("pushed")],
    );
    let runner = FakeRunner::new(vec![exit(0)]);
    let choose = |_: &str, _: &SideBySide| {
        // The user changes selection while this play session is active.
        saves::select(&fx.paths.user_dir, Game::U2, 1)?;
        Ok(Keep::Local)
    };
    play(&relay, &runner, Game::U2, &fx.session(Os::Windows), &choose).unwrap();
    assert_eq!(
        *relay.targets.borrow(),
        vec![
            (
                Game::U2,
                3,
                saves::slot_dir(&fx.paths.user_dir, Game::U2, 3)
            );
            4
        ]
    );
}

#[test]
fn a_runtime_slot_mapping_wins_over_a_changed_selection() {
    let fx = Fixture::new(&[(
        "BB_SAVEDATA_DIRS",
        "SAVEDATA02=Save slots/Uncharted 2/Slot 3",
    )]);
    saves::select(&fx.paths.user_dir, Game::U2, 1).unwrap();
    let relay = FakeRelay::new(vec![done("pulled")], vec![done("pushed")]);
    let runner = FakeRunner::new(vec![exit(0)]);
    play(
        &relay,
        &runner,
        Game::U2,
        &fx.session(Os::Windows),
        &never_asked,
    )
    .unwrap();
    assert_eq!(
        *relay.targets.borrow(),
        vec![
            (
                Game::U2,
                3,
                saves::slot_dir(&fx.paths.user_dir, Game::U2, 3)
            );
            2
        ]
    );
}

#[test]
fn u1_chapter_3_where_json_enables_copy64_eop_readback_and_gate() {
    let fx = Fixture::new(&[]);
    let save_dir = saves::slot_dir(&fx.paths.user_dir, Game::U1, 1);
    fs::create_dir_all(&save_dir).unwrap();
    fs::write(
        save_dir.join(crate::logs::WHERE_FILE),
        r#"{"game":"u1","title":"Uncharted: Drake's Fortune","subtitle":"A Surprising Find"}"#,
    )
    .unwrap();
    let env: BTreeMap<_, _> = fx
        .session(Os::Linux)
        .env(Game::U1)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_COPY64_EOP_READBACK"], "1");
    assert_eq!(env["BB_COPY64_EOP_GATE"], "1");

    // Another U1 chapter turns both off.
    fs::write(
        save_dir.join(crate::logs::WHERE_FILE),
        r#"{"game":"u1","title":"Uncharted: Drake's Fortune","subtitle":"Ambushed"}"#,
    )
    .unwrap();
    let env: BTreeMap<_, _> = fx
        .session(Os::Linux)
        .env(Game::U1)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_COPY64_EOP_READBACK"], "0");
    assert_eq!(env["BB_COPY64_EOP_GATE"], "0");
}

#[test]
fn chapter_fix_respects_player_and_settings_overrides_and_selected_slot() {
    let mut fx = Fixture::new(&[]);
    saves::select(&fx.paths.user_dir, Game::U1, 2).unwrap();
    let slot2 = saves::slot_dir(&fx.paths.user_dir, Game::U1, 2);
    fs::create_dir_all(&slot2).unwrap();
    fs::write(
        slot2.join(crate::logs::WHERE_FILE),
        r#"{"game":"u1","title":"Uncharted: Drake's Fortune","subtitle":"Chapter 3"}"#,
    )
    .unwrap();
    let env: BTreeMap<_, _> = fx
        .session(Os::Linux)
        .env(Game::U1)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_COPY64_EOP_READBACK"], "1");
    assert_eq!(env["BB_COPY64_EOP_GATE"], "1");

    // Launcher settings override wins over chapter fix.
    fx.settings
        .extra
        .insert("BB_COPY64_EOP_READBACK".into(), "0".into());
    let env: BTreeMap<_, _> = fx
        .session(Os::Linux)
        .env(Game::U1)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_COPY64_EOP_READBACK"], "0");
    assert!(!env.contains_key("BB_COPY64_EOP_GATE"));

    // Player env override also wins over chapter fix.
    fx.settings.extra.clear();
    fx.player.insert("BB_COPY64_EOP_GATE".into(), "0".into());
    let env: BTreeMap<_, _> = fx
        .session(Os::Linux)
        .env(Game::U1)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_COPY64_EOP_GATE"], "0");
    assert!(!env.contains_key("BB_COPY64_EOP_READBACK"));
}

#[test]
fn child_runner_passes_trophies_dir_when_cache_exists() {
    let fx = Fixture::new(&[]);
    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U1, fx._temp.0.join("dump"))]),
        prepared_dirs: BTreeMap::new(),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };
    let without = runner.args(Game::U1, None).unwrap();
    assert!(!without.iter().any(|arg| arg == "--trophies"));

    let trophy_dir = fx.paths.data_dir.join("trophy");
    fs::create_dir_all(&trophy_dir).unwrap();
    fs::write(trophy_dir.join(crate::trophies::CACHE_FILE), "format\t2\n").unwrap();
    let with_data_dir = runner.args(Game::U1, None).unwrap();
    assert!(with_data_dir
        .windows(2)
        .any(|w| w[0] == "--trophies" && w[1] == trophy_dir.as_os_str()));

    let out_trophy = fx.paths.game_out_dir(Game::U1).join("trophy");
    fs::create_dir_all(&out_trophy).unwrap();
    fs::write(out_trophy.join(crate::trophies::CACHE_FILE), "format\t2\n").unwrap();
    let with_out_dir = runner.args(Game::U1, None).unwrap();
    assert!(with_out_dir
        .windows(2)
        .any(|w| w[0] == "--trophies" && w[1] == out_trophy.as_os_str()));
}

#[test]
fn session_env_forwards_and_validates_bb_benchmark() {
    let mut fx = Fixture::new(&[]);
    fx.player.insert("BB_BENCHMARK".into(), "045".into());
    let env: BTreeMap<_, _> = fx
        .session(Os::Linux)
        .env(Game::U2)
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(env["BB_BENCHMARK"], "45");
    assert_eq!(env["BB_EXE"], Game::U2.executable());
    assert_eq!(env["BB_USER_DIR"], fx.paths.user_dir.to_string_lossy());

    fx.player.insert("BB_BENCHMARK".into(), "0".into());
    assert!(fx.session(Os::Linux).env(Game::U2).is_err());
}

#[test]
fn child_runner_passes_patches_cheats_and_mod_overlay_when_present() {
    let fx = Fixture::new(&[]);
    let dump = fx._temp.0.join("dump-u1");
    let install = fx._temp.0.join("install-u1");
    fs::create_dir_all(dump.join("dvdroot_ps4/u1data")).unwrap();
    fs::write(dump.join("dvdroot_ps4/u1data/base.txt"), b"base").unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"boot").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();
    fs::write(
        install.join("patches.bin"),
        b"BBPATCH2\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0",
    )
    .unwrap();
    fs::write(
        install.join("cheats.bin"),
        b"BBPATCH2\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0",
    )
    .unwrap();

    // Active mod under `<install>/mods/pack-a/u1data/custom.txt`.
    let mod_dir = install.join("mods/pack-a/u1data");
    fs::create_dir_all(&mod_dir).unwrap();
    fs::write(mod_dir.join("custom.txt"), b"modded").unwrap();

    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U1, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U1, install.clone())]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };
    let args = runner.args(Game::U1, None).unwrap();
    assert!(
        args.windows(2)
            .any(|w| w[0] == "--patches" && w[1] == install.join("patches.bin").as_os_str()),
        "expected --patches <install>/patches.bin in {args:?}"
    );
    assert!(
        args.windows(2)
            .any(|w| w[0] == "--patches" && w[1] == install.join("cheats.bin").as_os_str()),
        "expected --patches <install>/cheats.bin in {args:?}"
    );
    assert!(
        args.windows(2)
            .any(|w| w[0] == "--mods" && w[1] == install.join("overlay.json").as_os_str()),
        "expected --mods <install>/overlay.json in {args:?}"
    );
    assert!(install.join("overlay.json").is_file());
}

#[cfg(unix)]
#[test]
fn child_runner_selects_prebaked_boot_res_image_when_present() {
    let mut fx = Fixture::new(&[("BB_GAME_RES", "2560x1440")]);
    let dump = fx._temp.0.join("dump-u2");
    let install = fx._temp.0.join("install-u2");
    fs::create_dir_all(&dump).unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"linked").unwrap();
    fs::write(install.join("boot-res-2560x1440.bin"), b"res-patched").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();

    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U2, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U2, install.clone())]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };
    let env = fx.session(Os::Linux).env(Game::U2).unwrap();
    let probe_out = fx._temp.0.join("seen-arg0.txt");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let script = fx._temp.0.join("fake-uncharted-run.sh");
        fs::write(
            &script,
            format!(
                "#!/bin/sh\nprintf '%s' \"$1\" > '{}'\n",
                probe_out.display()
            ),
        )
        .unwrap();
        fs::set_permissions(&script, fs::Permissions::from_mode(0o755)).unwrap();
        let mut live = runner.clone();
        live.program = script;
        assert_eq!(live.run(Game::U2, &env, None).unwrap(), 0);
        assert_eq!(
            fs::read_to_string(&probe_out).unwrap(),
            install.join("boot-res-2560x1440.bin").to_string_lossy()
        );
    }
    let _ = &mut fx;
}

#[cfg(unix)]
#[test]
fn child_runner_populates_bb_restart_command_in_child_environment() {
    use std::os::unix::fs::PermissionsExt;

    let fx = Fixture::new(&[]);
    let dump = fx._temp.0.join("dump-u1");
    let install = fx._temp.0.join("install-u1");
    fs::create_dir_all(&dump).unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"linked").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();

    let seen = fx._temp.0.join("restart-cmd.txt");
    let script = fx._temp.0.join("record-restart.sh");
    fs::write(
        &script,
        format!(
            "#!/bin/sh\nprintf '%s\\n%s' \"$BB_RESTART_COMMAND\" \"$BB_RESTART_EXIT\" > '{}'\n",
            seen.display()
        ),
    )
    .unwrap();
    fs::set_permissions(&script, fs::Permissions::from_mode(0o755)).unwrap();

    let runner = ChildRunner {
        program: script.clone(),
        game_dirs: BTreeMap::from([(Game::U1, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U1, install)]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };
    let env = fx.session(Os::Linux).env(Game::U1).unwrap();
    assert_eq!(runner.run(Game::U1, &env, None).unwrap(), 0);
    let recorded = fs::read_to_string(&seen).unwrap();
    let mut lines = recorded.lines();
    let restart_cmd = lines.next().unwrap_or("");
    let restart_exit = lines.next().unwrap_or("");
    assert!(
        restart_cmd.contains("record-restart.sh") && restart_cmd.contains("boot-linked.bin"),
        "ChildRunner::run should populate BB_RESTART_COMMAND, got: {restart_cmd:?}"
    );
    assert_eq!(restart_exit, "102");
}

#[test]
fn play_loops_on_restart_exit_102_recomputing_env_before_single_save_relay_push() {
    struct RestartRunner {
        runs: RefCell<usize>,
        seen_envs: RefCell<Vec<BTreeMap<String, String>>>,
        save_dir: PathBuf,
    }

    impl Runner for RestartRunner {
        fn run(
            &self,
            _game: Game,
            env: &[(String, String)],
            _guest_argv: Option<&Path>,
        ) -> Result<i32> {
            let map: BTreeMap<String, String> = env.iter().cloned().collect();
            self.seen_envs.borrow_mut().push(map);
            let mut n = self.runs.borrow_mut();
            *n += 1;
            if *n == 1 {
                // During the first run, the game saves Chapter 3 ("An Unexpected Find") and triggers M21e restart (102).
                fs::create_dir_all(&self.save_dir).unwrap();
                fs::write(
                    self.save_dir.join(crate::logs::WHERE_FILE),
                    r#"{"game":"u1","title":"Uncharted: Drake's Fortune","subtitle":"A Surprising Find"}"#,
                )
                .unwrap();
                Ok(102)
            } else {
                Ok(0)
            }
        }
    }

    let fx = Fixture::new(&[]);
    let session = fx.session(Os::Windows);
    let initial_env = session.env(Game::U1).unwrap();
    let save_dir = saves::mapped_save_dir(Game::U1, &initial_env).unwrap();

    let relay = FakeRelay::new(vec![done("pulled")], vec![done("pushed")]);
    let runner = RestartRunner {
        runs: RefCell::new(0),
        seen_envs: RefCell::new(Vec::new()),
        save_dir,
    };
    let played = play(&relay, &runner, Game::U1, &session, &never_asked).unwrap();
    assert_eq!(
        played.exit_code, 0,
        "play should loop on RESTART_EXIT=102 until final exit 0"
    );
    assert_eq!(*runner.runs.borrow(), 2);
    assert_eq!(
        relay.calls(),
        vec![("pull", None), ("push", None)],
        "Save Relay must pull once before run 1 and push once after final exit"
    );
    let envs = runner.seen_envs.borrow();
    assert_eq!(
        envs[0].get("BB_RESTART_EXIT").map(String::as_str),
        Some("102")
    );
    assert_eq!(
        envs[1].get("BB_COPY64_EOP_READBACK").map(String::as_str),
        Some("1"),
        "restarted run must recompute Session::env (picking up newly written where.json)"
    );
}

#[test]
fn session_env_sets_bb_prompt_atlas_dir_when_prepared_prompts_exist() {
    let mut fx = Fixture::new(&[]);
    let prompts_dir = fx
        .paths
        .game_out_dir(Game::U2)
        .join(crate::artwork::PROMPT_ATLAS_DIR);
    // Absent before prepare -> BB_PROMPT_ATLAS_DIR is not set.
    let before = fx.session(Os::Linux).env(Game::U2).unwrap();
    assert!(!before.iter().any(|(k, _)| k == "BB_PROMPT_ATLAS_DIR"));

    // Present after prepare -> BB_PROMPT_ATLAS_DIR points to the prepared prompts/ folder.
    fs::create_dir_all(&prompts_dir).unwrap();
    let after = fx.session(Os::Linux).env(Game::U2).unwrap();
    let got = after
        .iter()
        .find(|(k, _)| k == "BB_PROMPT_ATLAS_DIR")
        .map(|(_, v)| v.as_str());
    assert_eq!(got, Some(prompts_dir.to_string_lossy().as_ref()));

    // Player override wins.
    fx.player
        .insert("BB_PROMPT_ATLAS_DIR".into(), "/custom/prompts".into());
    let overridden = fx.session(Os::Linux).env(Game::U2).unwrap();
    let got_override = overridden
        .iter()
        .find(|(k, _)| k == "BB_PROMPT_ATLAS_DIR")
        .map(|(_, v)| v.as_str());
    assert_eq!(got_override, Some("/custom/prompts"));
}

#[test]
fn session_env_sets_bb_recomp_lib_on_mac_when_dylib_exists() {
    let mut fx = Fixture::new(&[]);
    let dylib = fx.paths.game_out_dir(Game::U2).join("librecomp-u2.dylib");
    fs::create_dir_all(dylib.parent().unwrap()).unwrap();
    fs::write(&dylib, b"fake-macho-dylib").unwrap();

    // Linux does not set BB_RECOMP_LIB.
    let linux_env = fx.session(Os::Linux).env(Game::U2).unwrap();
    assert!(!linux_env.iter().any(|(k, _)| k == "BB_RECOMP_LIB"));

    // macOS sets BB_RECOMP_LIB to the prepared dylib.
    let mac_env = fx.session(Os::Mac).env(Game::U2).unwrap();
    let got = mac_env
        .iter()
        .find(|(k, _)| k == "BB_RECOMP_LIB")
        .map(|(_, v)| v.as_str());
    assert_eq!(got, Some(dylib.to_string_lossy().as_ref()));

    // Player override wins.
    fx.player
        .insert("BB_RECOMP_LIB".into(), "/custom/librecomp-u2.dylib".into());
    let overridden = fx.session(Os::Mac).env(Game::U2).unwrap();
    let got_override = overridden
        .iter()
        .find(|(k, _)| k == "BB_RECOMP_LIB")
        .map(|(_, v)| v.as_str());
    assert_eq!(got_override, Some("/custom/librecomp-u2.dylib"));
}

#[test]
fn child_runner_cleans_stale_cheats_bin_when_bb_cheats_clears_title() {
    let fx = Fixture::new(&[]);
    let dump = fx._temp.0.join("dump-u1");
    let install = fx._temp.0.join("install-u1");
    fs::create_dir_all(&dump).unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"boot").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();
    let cheats_bin = install.join("cheats.bin");
    fs::write(&cheats_bin, b"BBPATCH2\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0").unwrap();

    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U1, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U1, install.clone())]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };
    let env = vec![("BB_CHEATS".to_owned(), String::new())];
    let args = runner.args_with_env(Game::U1, &env, None).unwrap();
    assert!(
        !cheats_bin.exists(),
        "stale cheats.bin should be deleted when BB_CHEATS is empty"
    );
    assert!(
        !args
            .windows(2)
            .any(|w| w[0] == "--patches" && w[1] == cheats_bin.as_os_str()),
        "stale cheats.bin must not be passed in --patches: {args:?}"
    );
}

#[test]
fn child_runner_bb_mods_0_disables_overlay_and_enrich_env_wires_bb_mod_overlay() {
    let fx = Fixture::new(&[]);
    let dump = fx._temp.0.join("dump-u1");
    let install = fx._temp.0.join("install-u1");
    fs::create_dir_all(dump.join("dvdroot_ps4/u1data")).unwrap();
    fs::write(dump.join("dvdroot_ps4/u1data/base.txt"), b"base").unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"boot").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();
    let mod_dir = install.join("mods/pack-a/u1data");
    fs::create_dir_all(&mod_dir).unwrap();
    fs::write(mod_dir.join("custom.txt"), b"modded").unwrap();

    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U1, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U1, install.clone())]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };

    // With mods enabled, args include --mods <overlay.json> and enrich_env sets BB_MOD_OVERLAY.
    let enabled_args = runner.args_with_env(Game::U1, &[], None).unwrap();
    let overlay_path = install.join("overlay.json");
    assert!(enabled_args
        .windows(2)
        .any(|w| w[0] == "--mods" && w[1] == overlay_path.as_os_str()));
    let enriched: BTreeMap<_, _> =
        ChildRunner::enrich_env(&runner.program, &enabled_args, &[], Os::Linux)
            .into_iter()
            .collect();
    assert_eq!(
        enriched.get("BB_MOD_OVERLAY").map(String::as_str),
        Some(overlay_path.to_string_lossy().as_ref())
    );

    // Explicit BB_MOD_OVERLAY in caller env is preserved.
    let custom_env = vec![(
        "BB_MOD_OVERLAY".to_owned(),
        "/custom/overlay.json".to_owned(),
    )];
    let preserved: BTreeMap<_, _> =
        ChildRunner::enrich_env(&runner.program, &enabled_args, &custom_env, Os::Linux)
            .into_iter()
            .collect();
    assert_eq!(
        preserved.get("BB_MOD_OVERLAY").map(String::as_str),
        Some("/custom/overlay.json")
    );

    // With BB_MODS=0, --mods is omitted and BB_MOD_OVERLAY is not added.
    let disabled_env = vec![("BB_MODS".to_owned(), "0".to_owned())];
    let disabled_args = runner.args_with_env(Game::U1, &disabled_env, None).unwrap();
    assert!(
        !disabled_args.iter().any(|arg| arg == "--mods"),
        "BB_MODS=0 must suppress --mods: {disabled_args:?}"
    );
    let disabled_enriched: BTreeMap<_, _> =
        ChildRunner::enrich_env(&runner.program, &disabled_args, &disabled_env, Os::Linux)
            .into_iter()
            .collect();
    assert!(!disabled_enriched.contains_key("BB_MOD_OVERLAY"));
    assert!(
        !overlay_path.exists(),
        "BB_MODS=0 must clear stale overlay.json"
    );
}

#[test]
fn child_runner_omits_patches_and_mods_when_absent() {
    let fx = Fixture::new(&[]);
    let dump = fx._temp.0.join("dump-u1-clean");
    let install = fx._temp.0.join("install-u1-clean");
    fs::create_dir_all(&dump).unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"boot").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();

    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U1, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U1, install.clone())]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };
    let args = runner.args(Game::U1, None).unwrap();
    assert_eq!(args[0], install.join("boot-linked.bin").as_os_str());
    assert!(
        !args.iter().any(|a| a == "--patches"),
        "expected no --patches when patch/cheat files are absent: {args:?}"
    );
    assert!(
        !args.iter().any(|a| a == "--mods"),
        "expected no --mods when no mod layers exist: {args:?}"
    );
}

#[test]
fn child_runner_passes_deck_720p_patch_only_when_enabled_and_selects_bb_resolution_boot_res() {
    let fx = Fixture::new(&[]);
    let dump = fx._temp.0.join("dump-u2-res");
    let install = fx._temp.0.join("install-u2-res");
    fs::create_dir_all(&dump).unwrap();
    fs::create_dir_all(&install).unwrap();
    fs::write(install.join("boot-linked.bin"), b"linked").unwrap();
    fs::write(install.join("boot-res-2560x1440.bin"), b"qhd").unwrap();
    fs::write(install.join("content.bin"), b"BBCONT0100000000000000000000").unwrap();
    let deck_bin = install.join(crate::render_size::DECK_720P_FILE);
    fs::write(&deck_bin, b"BBPATCH2\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0").unwrap();

    let runner = ChildRunner {
        program: PathBuf::from("uncharted-run"),
        game_dirs: BTreeMap::from([(Game::U2, dump)]),
        prepared_dirs: BTreeMap::from([(Game::U2, install.clone())]),
        paths: fx.paths.clone(),
        timeout: "0".into(),
        extra_args: Vec::new(),
    };

    // Without BB_RENDER_720P=1, render-720p.bin is omitted; BB_RESOLUTION selects boot-res-2560x1440.bin.
    let qhd_env = vec![("BB_RESOLUTION".to_owned(), "2560x1440".to_owned())];
    let qhd_args = runner.args_with_env(Game::U2, &qhd_env, None).unwrap();
    assert_eq!(
        qhd_args[0],
        install.join("boot-res-2560x1440.bin").as_os_str()
    );
    assert!(
        !qhd_args
            .windows(2)
            .any(|w| w[0] == "--patches" && w[1] == deck_bin.as_os_str()),
        "render-720p.bin must not be passed when BB_RENDER_720P is unset: {qhd_args:?}"
    );

    // With BB_RENDER_720P=1 and missing boot-res-1280x720.bin, boot falls back to boot-linked.bin
    // and render-720p.bin is passed via --patches.
    let deck_env = vec![
        ("BB_RENDER_720P".to_owned(), "1".to_owned()),
        ("BB_RESOLUTION".to_owned(), "1280x720".to_owned()),
    ];
    let deck_args = runner.args_with_env(Game::U2, &deck_env, None).unwrap();
    assert_eq!(deck_args[0], install.join("boot-linked.bin").as_os_str());
    assert!(
        deck_args
            .windows(2)
            .any(|w| w[0] == "--patches" && w[1] == deck_bin.as_os_str()),
        "expected --patches <install>/render-720p.bin when BB_RENDER_720P=1: {deck_args:?}"
    );
}
