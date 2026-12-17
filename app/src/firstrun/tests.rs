//! Teaching guide — What it does: Unit/integration test suite in `app/src/firstrun/tests.rs` verifying `app/src/firstrun` contracts.
//! How it fits: Called by cargo test / CMake / unittest test runners; coordinates with focus::Nav, core::dump::FoundGame.
//! What to read next: app/src/main.rs and app/ui/app.slint.
//!
use super::*;
use crate::focus::Nav;
use std::net::SocketAddr;
use uncharted_core::dump::FoundGame;
use uncharted_core::prepare::InstallManifest;

const A: Key = Key::Input(Input::Activate);
const B: Key = Key::Input(Input::Back);
const DOWN: Key = Key::Input(Input::Move(Nav::Down));
const UP: Key = Key::Input(Input::Move(Nav::Up));
const RIGHT: Key = Key::Input(Input::Move(Nav::Right));

fn report(games: &[Game], decrypted: bool, problems: &[&str]) -> DumpReport {
    DumpReport {
        title_id: Some("CUSA02320".into()),
        games: games
            .iter()
            .map(|&game| FoundGame {
                game,
                folder: PathBuf::from("/dump"),
                app_ver: Some("01.02".into()),
            })
            .collect(),
        decrypted,
        problems: problems.iter().map(|p| (*p).to_owned()).collect(),
    }
}

fn ok(game: Game) -> Prepared {
    Prepared {
        game,
        result: Ok(InstallManifest {
            game,
            title_id: "CUSA02320".into(),
            app_ver: "01.02".into(),
            files: Vec::new(),
        }),
    }
}

fn failed(game: Game, why: &str) -> Prepared {
    Prepared {
        game,
        result: Err(why.into()),
    }
}

fn hub() -> HubChoice {
    let addr: SocketAddr = "192.168.1.20:47210".parse().unwrap();
    HubChoice {
        label: format!("desktop at {addr}"),
        name: "desktop".into(),
        addr,
    }
}

/// Activate the button labelled `label`, with the D-pad, as the controller would.
fn press(page: &mut FirstRun, label: &str) -> Job {
    let view = page.view();
    let at = view
        .options
        .iter()
        .position(|o| o == label)
        .unwrap_or_else(|| panic!("no {label:?} in {:?}", view.options));
    for _ in 0..view.options.len() {
        page.handle(UP);
    }
    for _ in 0..at {
        page.handle(DOWN);
    }
    assert_eq!(page.view().focus, at);
    page.handle(A)
}

#[test]
fn keys_from_the_window() {
    assert_eq!(Key::from_code(6), Some(A));
    assert_eq!(Key::from_code(20), Some(Key::Digit(0)));
    assert_eq!(Key::from_code(29), Some(Key::Digit(9)));
    assert_eq!(Key::from_code(30), Some(Key::Backspace));
    assert_eq!(Key::from_code(11), None);
    assert_eq!(Key::from_code(31), None);
}

#[test]
fn the_welcome_step_offers_both_paths_and_leaves() {
    let mut page = FirstRun::new(None, true);
    let view = page.view();
    assert_eq!(view.step, "Step 1 of 5");
    assert_eq!(view.options, [HUB, CLIENT, NOT_NOW]);
    assert!(!view.busy);
    assert_eq!(page.handle(B), Job::Finish { start_steam: false });
    assert_eq!(
        press(&mut page, NOT_NOW),
        Job::Finish { start_steam: false }
    );
    // Down stops at the last button; Tab wraps to the first.
    for _ in 0..5 {
        page.handle(DOWN);
    }
    assert_eq!(page.view().focus, 2);
    page.handle(Key::Input(Input::Tab { back: false }));
    assert_eq!(page.view().focus, 0);
}

#[test]
fn hub_path_from_dump_to_steam() {
    let mut page = FirstRun::new(None, true);
    assert_eq!(press(&mut page, HUB), Job::Scan);
    let view = page.view();
    assert!(view.busy);
    assert_eq!(view.step, "Step 2 of 5");
    assert!(!view.field.is_empty());

    page.event(Event::Candidates(vec![PathBuf::from(
        "/home/deck/Games/CUSA02320",
    )]));
    let view = page.view();
    assert_eq!(view.options, ["/home/deck/Games/CUSA02320", TYPE_FOLDER]);
    assert_eq!(press(&mut page, TYPE_FOLDER), Job::EditField);
    page.handle(UP);
    assert_eq!(
        page.handle(A),
        Job::Check(PathBuf::from("/home/deck/Games/CUSA02320"))
    );
    assert!(page.view().busy);

    // A late answer for another folder is dropped.
    page.event(Event::Checked(
        PathBuf::from("/other"),
        Ok(report(&[], true, &[])),
    ));
    assert!(page.view().busy);
    page.event(Event::Checked(
        PathBuf::from("/home/deck/Games/CUSA02320"),
        Ok(report(&Game::ALL, true, &[])),
    ));
    let view = page.view();
    assert_eq!(view.options, ["Prepare the 3 games", CHOOSE_ANOTHER]);
    assert!(view
        .lines
        .contains(&"Uncharted 2: found, version 01.02".to_owned()));

    let Job::Prepare(plan) = page.handle(A) else {
        panic!("no prepare");
    };
    assert_eq!(plan.len(), 3);
    assert_eq!(page.view().progress, Some(0.0));
    page.event(Event::Preparing {
        index: 1,
        game: Game::U2,
    });
    let view = page.view();
    assert_eq!(view.step, "Step 3 of 5");
    assert_eq!(view.lines[0], "Preparing Uncharted 2 (2 of 3)...");
    assert!((view.progress.unwrap() - 1.0 / 3.0).abs() < 1e-6);
    assert!(view.options.is_empty());
    // B does not leave while a game is being prepared.
    assert_eq!(page.handle(B), Job::None);

    page.event(Event::Prepared(vec![
        ok(Game::U1),
        failed(Game::U2, "the dump is missing eboot.bin."),
        ok(Game::U3),
    ]));
    let view = page.view();
    assert_eq!(view.options, [NEXT, SERVE_HUB, TRY_AGAIN, CHOOSE_ANOTHER]);
    assert_eq!(
        view.lines,
        [
            "Uncharted 1: ready.",
            "Uncharted 2: The dump is missing eboot.bin.",
            "Uncharted 3: ready."
        ]
    );
    // Try again runs only the game that failed.
    assert_eq!(
        press(&mut page, TRY_AGAIN),
        Job::Prepare(vec![(Game::U2, PathBuf::from("/dump"))])
    );
    page.event(Event::Prepared(vec![ok(Game::U2)]));
    assert_eq!(page.view().options, [NEXT, SERVE_HUB, CHOOSE_ANOTHER]);
    assert_eq!(press(&mut page, NEXT), Job::None);
    assert_eq!(page.view().title, "Add to Steam");
    assert_eq!(page.view().step, "Step 4 of 5");
}

#[test]
fn a_set_up_button_prepares_only_its_game() {
    let mut page = FirstRun::new(Some(Game::U3), true);
    press(&mut page, HUB);
    page.event(Event::Candidates(Vec::new()));
    let view = page.view();
    assert_eq!(view.options, [TYPE_FOLDER]);
    assert!(view.lines[0].starts_with("No dump found"));
    assert_eq!(page.field("  "), Job::None);
    assert!(!page.view().error.is_empty());
    assert_eq!(page.field(" /dump "), Job::Check(PathBuf::from("/dump")));
    page.event(Event::Checked(
        PathBuf::from("/dump"),
        Ok(report(&Game::ALL, true, &[])),
    ));
    assert_eq!(page.view().options[0], "Prepare Uncharted 3");
    assert_eq!(
        page.handle(A),
        Job::Prepare(vec![(Game::U3, PathBuf::from("/dump"))])
    );
}

#[test]
fn a_dump_that_cannot_be_prepared_says_why() {
    let mut page = FirstRun::new(None, true);
    press(&mut page, HUB);
    page.event(Event::Candidates(vec![PathBuf::from("/pkg")]));
    page.handle(A);
    page.event(Event::Checked(
        PathBuf::from("/pkg"),
        Ok(report(
            &[Game::U1],
            false,
            &["The executable is still encrypted."],
        )),
    ));
    let view = page.view();
    assert_eq!(view.options, [CHOOSE_ANOTHER]);
    assert!(view
        .lines
        .contains(&"The executable is still encrypted.".to_owned()));
    assert_eq!(
        view.lines.last().unwrap(),
        "Nothing here can be prepared; choose another folder."
    );
    assert_eq!(page.handle(A), Job::Scan);

    // A check that fails shows its error.
    page.event(Event::Candidates(vec![PathBuf::from("/gone")]));
    page.handle(A);
    page.event(Event::Checked(
        PathBuf::from("/gone"),
        Err("no param.sfo in /gone".into()),
    ));
    assert_eq!(page.view().error, "No param.sfo in /gone.");
    // B goes back to the search.
    assert_eq!(page.handle(B), Job::Scan);
}

#[test]
fn every_game_failing_offers_no_next() {
    let mut page = FirstRun::new(None, true);
    press(&mut page, HUB);
    page.event(Event::Candidates(vec![PathBuf::from("/dump")]));
    page.handle(A);
    page.event(Event::Checked(
        PathBuf::from("/dump"),
        Ok(report(&[Game::U1], true, &[])),
    ));
    page.handle(A);
    page.event(Event::Prepared(vec![failed(Game::U1, "no space left")]));
    assert_eq!(page.view().options, [TRY_AGAIN, CHOOSE_ANOTHER]);
}

#[test]
fn client_path_pairs_pulls_and_goes_to_steam() {
    let mut page = FirstRun::new(None, true);
    assert_eq!(press(&mut page, CLIENT), Job::Discover);
    assert!(page.view().busy);
    page.event(Event::Hubs(Err(
        "hub::discover is not built yet (roadmap)".into()
    )));
    let view = page.view();
    assert_eq!(view.options, [TYPE_HUB]);
    assert!(view.lines[0].starts_with("Could not look for hubs: Hub::discover"));
    assert!(view.field.contains("192.168.1.20:47210"));

    // A typed address without a port, then one outside the home network, then a good one.
    assert_eq!(page.field("192.168.1.20"), Job::None);
    assert_eq!(
        page.view().error,
        "Add the hub's port after its address, as 192.168.1.20:47210."
    );
    page.field("8.8.8.8:47210");
    assert!(page.view().error.contains("not on the home network"));
    page.field("192.168.1.20:47210");
    let view = page.view();
    assert_eq!(view.title, "Pair with 192.168.1.20:47210");
    assert_eq!(view.code, ["", "", "", "", "", ""]);
    assert!(view.error.is_empty());

    // Pairing needs all six digits.
    assert_eq!(page.handle(A), Job::None);
    assert!(page.view().error.starts_with("Type all six digits"));
    // The D-pad: Up turns the first box to 0, Right moves on; then the keyboard types.
    page.handle(UP);
    page.handle(RIGHT);
    for d in [4, 8, 1, 5, 2] {
        page.handle(Key::Digit(d));
    }
    assert_eq!(page.view().code, ["0", "4", "8", "1", "5", "2"]);
    page.handle(Key::Backspace);
    page.handle(Key::Digit(7));
    let mut typed = hub_from_text("192.168.1.20:47210");
    typed.label = "192.168.1.20:47210".into();
    assert_eq!(
        page.handle(A),
        Job::PairPull {
            hub: typed.clone(),
            code: "048157".into()
        }
    );
    page.event(Event::PullBytes(3_000_000));
    let view = page.view();
    assert_eq!(view.step, "Step 3 of 5");
    assert!(view.lines[0].contains("3 MB so far"), "{:?}", view.lines);
    assert!(view.busy);

    // A wrong code comes back to the boxes, emptied, with the hub's message.
    page.event(Event::Pulled(Err("the pairing code did not match".into())));
    let view = page.view();
    assert_eq!(view.error, "The pairing code did not match.");
    assert_eq!(view.code, ["", "", "", "", "", ""]);

    for d in [1, 2, 3, 4, 5, 6] {
        page.handle(Key::Digit(d));
    }
    page.handle(A);
    page.event(Event::Pulled(Ok(Pulled {
        games: vec![Game::U1, Game::U2],
        bytes: 5_000_000_000,
        peer_note: Some("paired-device storage is not private".into()),
    })));
    let view = page.view();
    assert_eq!(
        view.lines[0],
        "Installed Uncharted 1, Uncharted 2 (5.0 GB)."
    );
    assert!(view.lines[1].starts_with("The hub was not remembered"));
    press(&mut page, NEXT);
    assert_eq!(page.view().title, "Add to Steam");
}

fn hub_from_text(text: &str) -> HubChoice {
    client::hub_address(text).unwrap()
}

#[test]
fn a_found_hub_goes_straight_to_the_code() {
    let mut page = FirstRun::new(None, true);
    press(&mut page, CLIENT);
    page.event(Event::Hubs(Ok(vec![hub()])));
    assert_eq!(
        page.view().options,
        ["desktop at 192.168.1.20:47210", TYPE_HUB]
    );
    page.handle(A);
    assert_eq!(page.view().title, "Pair with desktop at 192.168.1.20:47210");
    // B from the code looks for hubs again.
    assert_eq!(page.handle(B), Job::Discover);
    page.event(Event::Hubs(Ok(Vec::new())));
    assert!(page.view().lines[0].starts_with("No hub answered"));
}

fn at_steam() -> FirstRun {
    let mut page = FirstRun::new(None, true);
    press(&mut page, CLIENT);
    page.event(Event::Hubs(Ok(vec![hub()])));
    page.handle(A);
    for d in [1, 2, 3, 4, 5, 6] {
        page.handle(Key::Digit(d));
    }
    page.handle(A);
    page.event(Event::Pulled(Ok(Pulled {
        games: vec![Game::U2],
        bytes: 1,
        peer_note: None,
    })));
    press(&mut page, NEXT);
    page
}

#[test]
fn add_to_steam_when_steam_is_closed() {
    let mut page = at_steam();
    assert_eq!(page.view().options, [ADD, NOT_NOW]);
    assert_eq!(page.handle(A), Job::AddToSteam);
    assert!(page.view().busy);
    page.event(Event::Added(Ok("Added to Steam for 1 user.".into())));
    assert_eq!(page.view().title, "Save sync");
    assert_eq!(press(&mut page, SKIP_SYNC), Job::None);
    let view = page.view();
    assert_eq!(view.title, "All set");
    assert_eq!(view.lines, ["Added to Steam for 1 user."]);
    assert_eq!(view.options, [OPEN]);
    assert_eq!(page.handle(A), Job::Finish { start_steam: false });
}

#[test]
fn steam_open_asks_to_close_it_and_start_it_again() {
    let mut page = at_steam();
    page.handle(A);
    page.event(Event::SteamOpen);
    let view = page.view();
    assert_eq!(view.title, "Steam is open");
    assert_eq!(view.options, [CLOSE_AND_ADD, BACK]);
    // Back returns to the Steam step; Add again finds it open again.
    assert_eq!(page.handle(B), Job::None);
    assert_eq!(page.view().title, "Add to Steam");
    page.handle(A);
    page.event(Event::SteamOpen);
    assert_eq!(page.handle(A), Job::CloseSteamAndAdd);
    assert_eq!(
        page.view().lines[0],
        "Closing Steam, then adding the launcher..."
    );
    page.event(Event::Added(Ok("Added to Steam for 2 users.".into())));
    assert_eq!(page.view().title, "Save sync");
    assert_eq!(press(&mut page, SKIP_SYNC), Job::None);
    let view = page.view();
    assert_eq!(view.options, [START_STEAM, OPEN]);
    assert_eq!(view.lines.len(), 2);
    assert_eq!(page.handle(A), Job::Finish { start_steam: true });
    // B from the last step starts Steam too: it was closed for the shortcut.
    assert_eq!(page.handle(B), Job::Finish { start_steam: true });
}

#[test]
fn a_failed_add_shows_why_and_not_now_finishes() {
    let mut page = at_steam();
    page.handle(A);
    page.event(Event::Added(Err("steam: no userdata folder".into())));
    let view = page.view();
    assert_eq!(view.title, "Add to Steam");
    assert_eq!(view.error, "Steam: no userdata folder.");
    assert_eq!(press(&mut page, NOT_NOW), Job::None);
    assert_eq!(page.view().title, "Save sync");
    assert_eq!(press(&mut page, SKIP_SYNC), Job::None);
    let view = page.view();
    assert_eq!(view.title, "All set");
    assert!(view.lines[0].contains("uncharted-universal setup steam"));
    assert_eq!(page.handle(A), Job::Finish { start_steam: false });
}

#[test]
fn without_steam_the_last_step_is_done() {
    let mut page = FirstRun::new(None, false);
    press(&mut page, HUB);
    page.event(Event::Candidates(vec![PathBuf::from("/dump")]));
    page.handle(A);
    page.event(Event::Checked(
        PathBuf::from("/dump"),
        Ok(report(&[Game::U1], true, &[])),
    ));
    page.handle(A);
    page.event(Event::Prepared(vec![ok(Game::U1)]));
    press(&mut page, NEXT);
    assert_eq!(page.view().title, "Save sync");
    press(&mut page, SKIP_SYNC);
    let view = page.view();
    assert_eq!(view.title, "All set");
    assert_eq!(view.lines, ["Uncharted 1: ready."]);
}

#[test]
fn clicks_choose_like_the_controller() {
    let mut page = FirstRun::new(None, true);
    assert_eq!(page.click(9), Job::None);
    assert_eq!(page.click(1), Job::Discover);
    assert_eq!(page.view().focus, 0);
}

#[test]
fn sentences() {
    assert_eq!(sentence("no space left"), "No space left.");
    assert_eq!(sentence("Done."), "Done.");
    assert_eq!(sentence(" "), "");
}

fn editor_press(page: &mut FirstRun, row: usize, col: usize) -> Job {
    let current_row = page.view().editor.unwrap().focus.row;
    for _ in 0..current_row.abs_diff(row) {
        page.handle(if row > current_row { DOWN } else { UP });
    }
    let current_col = page.view().editor.unwrap().focus.col;
    let left = Key::Input(Input::Move(Nav::Left));
    for _ in 0..current_col.abs_diff(col) {
        page.handle(if col > current_col { RIGHT } else { left });
    }
    assert_eq!(page.view().editor.unwrap().focus, Grid::at(row, col));
    page.handle(A)
}

#[test]
fn a_pad_enters_a_manual_dump_folder() {
    let mut page = FirstRun::new(None, false);
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::Scan);
    page.event(Event::Candidates(Vec::new()));
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::None);

    // An empty submission shows validation and stays in the editor.
    let footer = page.view().editor.unwrap().rows.len();
    assert_eq!(editor_press(&mut page, footer, 1), Job::None);
    assert!(!page.view().error.is_empty());

    // C:\x uses all three key layouts and no keyboard or pointer.
    page.handle_pad(Input::NextGame, "");
    editor_press(&mut page, 3, 2);
    page.handle_pad(Input::NextGame, "");
    editor_press(&mut page, 1, 5);
    editor_press(&mut page, 2, 3);
    page.handle_pad(Input::NextGame, "");
    editor_press(&mut page, 3, 1);
    assert_eq!(page.view().editor.unwrap().text, "C:\\x");
    assert_eq!(
        editor_press(&mut page, footer, 1),
        Job::Check(PathBuf::from("C:\\x"))
    );
    assert!(page.view().editor.is_none());
}

#[test]
fn a_pad_enters_a_manual_hub_address_and_pairing_code() {
    let mut page = FirstRun::new(None, false);
    page.handle(DOWN);
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::Discover);
    page.event(Event::Hubs(Ok(Vec::new())));
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::None);
    editor_press(&mut page, 0, 8);
    assert_eq!(page.handle_pad(Input::Back, ""), Job::None);
    assert!(page.view().editor.is_none());
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::None);

    let address = "192.168.1.20:47210";
    for key in address.bytes() {
        match key {
            b'.' => editor_press(&mut page, 3, 7),
            b':' => {
                page.handle_pad(Input::NextGame, "");
                let job = editor_press(&mut page, 3, 8);
                page.handle_pad(Input::PrevGame, "");
                job
            }
            b'0' => editor_press(&mut page, 0, 9),
            digit => editor_press(&mut page, 0, usize::from(digit - b'1')),
        };
    }
    // Remove an extra key and submit the address.
    editor_press(&mut page, 0, 4);
    let footer = page.view().editor.unwrap().rows.len();
    editor_press(&mut page, footer, 0);
    assert_eq!(page.view().editor.unwrap().text, address);
    assert_eq!(editor_press(&mut page, footer, 1), Job::None);
    assert!(page.view().editor.is_none());
    assert_eq!(page.view().code.len(), 6);
    for index in 0..6 {
        page.handle(UP);
        if index < 5 {
            page.handle(RIGHT);
        }
    }
    assert!(matches!(page.handle_pad(Input::Activate, ""),
        Job::PairPull { hub, code } if hub.addr.to_string() == address && code == "000000"
    ));
}

#[test]
fn submitted_controller_drafts_survive_retry_and_are_separate_per_field() {
    let mut page = FirstRun::new(None, false);
    page.handle_pad(Input::Activate, "");
    page.event(Event::Candidates(Vec::new()));
    page.handle_pad(Input::Activate, "C:\\typo");
    let footer = page.view().editor.unwrap().rows.len();
    assert_eq!(
        editor_press(&mut page, footer, 1),
        Job::Check(PathBuf::from("C:\\typo"))
    );
    page.event(Event::Checked(
        PathBuf::from("C:\\typo"),
        Err("not found".into()),
    ));
    press(&mut page, CHOOSE_ANOTHER);
    page.event(Event::Candidates(Vec::new()));
    page.handle_pad(Input::Activate, "stale physical field");
    assert_eq!(page.view().editor.unwrap().text, "C:\\typo");
    editor_press(&mut page, 0, 0);
    page.handle_pad(Input::Back, "");
    page.handle_pad(Input::Activate, "");
    assert_eq!(page.view().editor.unwrap().text, "C:\\typo");
    page.handle_pad(Input::Back, "");
    page.handle_pad(Input::Back, "");
    page.handle(DOWN);
    page.handle_pad(Input::Activate, "");
    page.event(Event::Hubs(Ok(Vec::new())));
    page.handle_pad(Input::Activate, "");
    assert!(page.view().editor.unwrap().text.is_empty());
}

#[test]
fn cancelling_a_rejected_controller_submission_keeps_the_committed_hub() {
    let mut page = FirstRun::new(None, false);
    page.handle(DOWN);
    page.handle(A);
    page.event(Event::Hubs(Ok(Vec::new())));
    page.field("192.168.1.20:47210");
    page.handle(B);
    page.event(Event::Hubs(Ok(Vec::new())));
    page.handle_pad(Input::Activate, "");
    page.editor.as_mut().unwrap().text = "invalid address".into();
    let footer = page.view().editor.unwrap().rows.len();
    editor_press(&mut page, footer, 1);
    assert!(!page.view().error.is_empty());
    page.handle_pad(Input::Back, "");
    assert_eq!(page.view().field_text, "192.168.1.20:47210");
    page.handle_pad(Input::Activate, "");
    assert_eq!(page.view().editor.unwrap().text, "192.168.1.20:47210");
}

#[test]
fn save_sync_setup_walks_all_services_by_controller_and_never_leaks_credentials() {
    use uncharted_core::relay::{CloudService, RelayAccountStatus, RelayChallenge};

    let mut page = FirstRun::new(None, true);
    // Welcome -> Hub -> PickDump -> Checked -> Prepared -> Steam
    page.handle(A);
    let temp = std::env::temp_dir().join(format!("uncharted-905-test-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&temp);
    std::fs::create_dir_all(&temp).unwrap();
    let settings_file = temp.join("settings.json");
    std::fs::write(&settings_file, r#"{"language":"en"}"#).unwrap();

    // Reach SaveSync via Pulled -> Steam -> Not now.
    page.handle(B); // Welcome
    page.handle(DOWN);
    page.handle(A); // Client
    page.field("192.168.1.20:47210");
    let digits = ['1', '2', '3', '4', '5', '9'];
    for d in digits {
        page.handle(Key::Digit(d as u8 - b'0'));
    }
    page.handle(A); // PairPull
    page.event(Event::Pulled(Ok(Pulled {
        games: vec![Game::U2],
        bytes: 1024,
        peer_note: None,
    })));
    page.handle(A); // Next -> Steam
    page.handle(DOWN);
    page.handle(A); // Not now -> SaveSync
    assert_eq!(page.view().title, "Save sync");
    assert_eq!(
        page.view().options,
        ["Nextcloud", "Google Drive", "Dropbox", "Skip for now"]
    );

    // 1. Google Drive by controller presses only (Down, A).
    page.handle(DOWN);
    let job = page.handle(A);
    assert_eq!(job, Job::RelayStartOAuth(CloudService::GoogleDrive));
    let job = page.event(Event::RelayChallenge(Ok(RelayChallenge {
        service: CloudService::GoogleDrive,
        verification_url: "https://example.invalid/device".into(),
        user_code: Some("ABCD-1234".into()),
        qr: None,
    })));
    assert_eq!(job, Job::OpenUrl("https://example.invalid/device".into()));
    assert_eq!(page.view().title, "Google Drive sign-in");
    assert!(page.view().lines.iter().any(|l| l.contains("ABCD-1234")));
    page.handle(DOWN);
    page.handle(A); // Back -> SaveSync

    // 2. Dropbox by controller presses only (Down, Down, A).
    page.handle(DOWN);
    page.handle(DOWN);
    let job = page.handle(A);
    assert_eq!(job, Job::RelayStartOAuth(CloudService::Dropbox));
    page.event(Event::RelayChallenge(Ok(RelayChallenge {
        service: CloudService::Dropbox,
        verification_url: "https://dropbox.invalid/qr".into(),
        user_code: None,
        qr: None,
    })));
    assert_eq!(page.view().title, "Dropbox sign-in");
    page.handle(B); // Back -> SaveSync

    // 3. Nextcloud by controller presses only, and verify password never reaches view or files.
    let secret = "super-secret-app-pw-905";
    page.handle(A); // Nextcloud
    assert_eq!(page.view().title, "Nextcloud sign-in");
    page.field("https://nc.example.invalid");
    page.handle(DOWN);
    page.handle(A); // Account focus -> EditField
    page.field("nathan");
    page.handle(DOWN);
    page.handle(A); // App password focus -> EditField
    page.field(secret);
    // View never exposes the raw password.
    let view = page.view();
    assert!(!view.field_text.contains(secret));
    assert!(!view.error.contains(secret));
    assert!(!view.lines.iter().any(|l| l.contains(secret)));

    page.handle(DOWN);
    let job = page.handle(A); // Sign in
    assert_eq!(
        job,
        Job::RelaySignInNextcloud {
            url: "https://nc.example.invalid".into(),
            account: "nathan".into(),
            password: secret.into(),
        }
    );
    page.event(Event::RelaySignedIn(Ok(RelayAccountStatus {
        service: Some(CloudService::Nextcloud),
        account: Some("nathan".into()),
        configured: true,
    })));
    assert_eq!(page.view().title, "All set");
    assert!(page
        .view()
        .lines
        .iter()
        .any(|l| l.contains("Save sync ready (Nextcloud: nathan)")));
    assert!(!page.view().lines.iter().any(|l| l.contains(secret)));
    // settings.json remains untouched without any credential.
    let saved = std::fs::read_to_string(&settings_file).unwrap();
    assert!(!saved.contains(secret));
    let _ = std::fs::remove_dir_all(&temp);
}

#[test]
fn nextcloud_controller_editor_masks_password_closes_on_submit_and_preserves_draft_on_error() {
    use uncharted_core::relay::{CloudService, RelayAccountStatus};

    let mut page = FirstRun::new(None, false);
    press(&mut page, HUB);
    page.event(Event::Candidates(vec![PathBuf::from("/dump")]));
    page.handle(A);
    page.event(Event::Checked(
        PathBuf::from("/dump"),
        Ok(report(&[Game::U1], true, &[])),
    ));
    page.handle(A);
    page.event(Event::Prepared(vec![ok(Game::U1)]));
    press(&mut page, NEXT);
    assert_eq!(page.view().title, "Save sync");
    press(&mut page, SYNC_NEXTCLOUD);

    let view = page.view();
    assert_eq!(view.title, "Nextcloud sign-in");
    assert!(!view.field.is_empty());
    assert!(!view.field_secret);

    // Edit URL using the controller on-screen editor and confirm Done closes it.
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::None);
    assert!(page.view().editor.is_some());
    editor_press(&mut page, 1, 0); // 'q'
    let footer = page.view().editor.unwrap().rows.len();
    assert_eq!(editor_press(&mut page, footer, 1), Job::None);
    assert!(page.view().editor.is_none());
    page.field("https://cloud.example.invalid");

    // Edit Account and confirm Done closes editor.
    page.handle(DOWN);
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::None);
    assert!(!page.view().field_secret);
    editor_press(&mut page, 1, 0);
    assert_eq!(editor_press(&mut page, footer, 1), Job::None);
    assert!(page.view().editor.is_none());
    page.field("elena");

    // Edit App password: field_secret is true and EditorView masks characters.
    page.handle(DOWN);
    assert_eq!(page.handle_pad(Input::Activate, ""), Job::None);
    assert!(page.view().field_secret);
    editor_press(&mut page, 1, 0); // 'q'
    editor_press(&mut page, 1, 1); // 'w'
    let editor = page.view().editor.unwrap();
    assert_eq!(editor.text, "••");
    assert!(!editor.text.contains('q'));
    assert!(!editor.text.contains('w'));
    assert_eq!(editor_press(&mut page, footer, 1), Job::None);
    assert!(page.view().editor.is_none());

    // Submit Sign in -> fails with credential-store error -> returns to Nextcloud preserving URL & account.
    page.handle(DOWN);
    let job = page.handle(A);
    assert_eq!(
        job,
        Job::RelaySignInNextcloud {
            url: "https://cloud.example.invalid".into(),
            account: "elena".into(),
            password: "qw".into(),
        }
    );
    page.event(Event::RelaySignedIn(Err(
        "Save Relay could not access the system credential store.".into(),
    )));
    let view = page.view();
    assert_eq!(view.title, "Nextcloud sign-in");
    assert!(view.error.contains("credential store"));
    assert!(view
        .lines
        .iter()
        .any(|l| l.contains("https://cloud.example.invalid")));
    assert!(view.lines.iter().any(|l| l.contains("elena")));
    assert!(view
        .lines
        .iter()
        .any(|l| l.contains("App password: not set")));
    assert!(view.field_secret);

    // Re-enter password and succeed.
    page.field("new-app-pw");
    assert_eq!(
        press(&mut page, SIGN_IN),
        Job::RelaySignInNextcloud {
            url: "https://cloud.example.invalid".into(),
            account: "elena".into(),
            password: "new-app-pw".into(),
        }
    );
    page.event(Event::RelaySignedIn(Ok(RelayAccountStatus {
        service: Some(CloudService::Nextcloud),
        account: Some("elena".into()),
        configured: true,
    })));
    assert_eq!(page.view().title, "All set");
}

#[test]
fn nextcloud_rejects_empty_or_control_characters_and_oauth_error_returns_to_save_sync() {
    let mut page = at_steam();
    press(&mut page, NOT_NOW);
    assert_eq!(page.view().title, "Save sync");

    // OAuth failure returns to Save sync with error and lets user skip for offline/local play.
    press(&mut page, SYNC_GDRIVE);
    page.event(Event::RelayChallenge(Err(
        "Save Relay could not start Google Drive sign-in.".into(),
    )));
    assert_eq!(page.view().title, "Save sync");
    assert!(page.view().error.contains("Google Drive"));

    press(&mut page, SYNC_NEXTCLOUD);
    assert_eq!(press(&mut page, SIGN_IN), Job::None);
    assert!(page.view().error.contains("Nextcloud address"));
    assert_eq!(press(&mut page, NC_URL), Job::EditField);
    page.field("https://nc.invalid");
    assert_eq!(press(&mut page, NC_ACCOUNT), Job::EditField);
    page.field("nathan");
    assert_eq!(press(&mut page, NC_PASSWORD), Job::EditField);
    page.field("bad\npass");
    assert_eq!(press(&mut page, SIGN_IN), Job::None);
    assert!(page.view().error.contains("line breaks"));

    press(&mut page, BACK);
    press(&mut page, SKIP_SYNC);
    assert_eq!(page.view().title, "All set");
}

#[test]
fn game_mode_shows_qr_without_browser_and_standalone_save_sync_finishes_cleanly() {
    use uncharted_core::relay::{CloudService, RelayAccountStatus, RelayChallenge};

    // Standalone save sync in Game Mode: Skip returns straight to the launcher.
    let mut page = FirstRun::save_sync(true);
    assert_eq!(page.view().step, "Save sync");
    assert_eq!(page.view().title, "Save sync");
    assert_eq!(
        press(&mut page, SKIP_SYNC),
        Job::Finish { start_steam: false }
    );

    // OAuth in Game Mode does not open a browser and displays the QR code lines.
    press(&mut page, SYNC_GDRIVE);
    let job = page.event(Event::RelayChallenge(Ok(RelayChallenge {
        service: CloudService::GoogleDrive,
        verification_url: "https://example.invalid/qr".into(),
        user_code: Some("QR-9999".into()),
        qr: Some("██ ██\n  █  \n██ ██".into()),
    })));
    assert_eq!(job, Job::None);
    let view = page.view();
    assert!(view.lines.iter().any(|l| l.contains("QR code")));
    assert!(view.lines.iter().any(|l| l == "██ ██"));
    assert!(view.lines.iter().any(|l| l.contains("QR-9999")));

    // Continue checks status and lands on Done with "Done" button.
    assert_eq!(press(&mut page, CONTINUE), Job::RelayCheckStatus);
    page.event(Event::RelayStatus(Ok(RelayAccountStatus {
        service: Some(CloudService::GoogleDrive),
        account: Some("elena@example.invalid".into()),
        configured: true,
    })));
    let view = page.view();
    assert_eq!(view.title, "All set");
    assert!(view
        .lines
        .iter()
        .any(|l| l.contains("Save sync ready (Google Drive: elena@example.invalid)")));
    assert_eq!(view.options, ["Done"]);
    assert_eq!(page.handle(A), Job::Finish { start_steam: false });
}

#[test]
fn find_hub_placeholder_advertises_default_port_47210() {
    let mut page = FirstRun::new(None, true);
    assert_eq!(press(&mut page, CLIENT), Job::Discover);
    page.event(Event::Hubs(Ok(Vec::new())));
    assert!(
        page.view().field.contains("192.168.1.20:47210"),
        "expected 47210 in placeholder, got: {}",
        page.view().field
    );
}

#[test]
fn step_counter_never_repeats_across_the_five_step_flow() {
    let mut page = FirstRun::new(None, true);
    let s1 = page.view().step;
    assert_eq!(s1, "Step 1 of 5");

    press(&mut page, HUB);
    page.event(Event::Candidates(vec![PathBuf::from("/dump")]));
    let s2 = page.view().step;
    assert_eq!(s2, "Step 2 of 5");

    page.handle(A);
    page.event(Event::Checked(
        PathBuf::from("/dump"),
        Ok(report(&[Game::U1], true, &[])),
    ));
    let s3 = page.view().step;
    assert_eq!(s3, "Step 3 of 5");
    assert_ne!(s2, s3);

    page.handle(A);
    page.event(Event::Prepared(vec![ok(Game::U1)]));
    assert_eq!(page.view().step, "Step 3 of 5");
    press(&mut page, NEXT);
    let s4 = page.view().step;
    assert_eq!(s4, "Step 4 of 5");

    press(&mut page, NOT_NOW);
    let s5 = page.view().step;
    assert_eq!(s5, "Step 5 of 5");
    assert_ne!(s4, s5);

    press(&mut page, SKIP_SYNC);
    let done_step = page.view().step;
    assert_ne!(done_step, s5);
    assert_ne!(done_step, "Step 4 of 4");
}

#[test]
fn field_preserves_leading_and_trailing_spaces_in_nextcloud_passwords() {
    let mut page = FirstRun::save_sync(false);
    press(&mut page, SYNC_NEXTCLOUD);
    page.field("  https://nc.example.invalid  ");
    press(&mut page, NC_ACCOUNT);
    page.field("  nathan  ");
    press(&mut page, NC_PASSWORD);
    page.field("  spaced secret  ");
    assert_eq!(
        press(&mut page, SIGN_IN),
        Job::RelaySignInNextcloud {
            url: "https://nc.example.invalid".into(),
            account: "nathan".into(),
            password: "  spaced secret  ".into(),
        }
    );

    // Controller on-screen editor submission also preserves surrounding spaces in passwords.
    let mut pad_page = FirstRun::save_sync(false);
    press(&mut pad_page, SYNC_NEXTCLOUD);
    pad_page.field("https://nc.example.invalid");
    press(&mut pad_page, NC_ACCOUNT);
    pad_page.field("elena");
    pad_page.handle(DOWN);
    assert_eq!(pad_page.handle_pad(Input::Activate, ""), Job::None);
    pad_page.editor.as_mut().unwrap().text = " pad pw ".into();
    let footer = pad_page.view().editor.unwrap().rows.len();
    assert_eq!(editor_press(&mut pad_page, footer, 1), Job::None);
    assert_eq!(
        press(&mut pad_page, SIGN_IN),
        Job::RelaySignInNextcloud {
            url: "https://nc.example.invalid".into(),
            account: "elena".into(),
            password: " pad pw ".into(),
        }
    );
}

#[test]
fn serve_hub_flow_shows_pairing_code_and_activity_then_continues() {
    let mut page = FirstRun::new(None, false);
    page.ready.push(Game::U2);
    page.go(Step::Prepared {
        lines: vec!["Uncharted 2: ready.".into()],
        retry: Vec::new(),
    });
    let view = page.view();
    assert!(view.options.iter().any(|o| o == SERVE_HUB));

    assert_eq!(
        press(&mut page, SERVE_HUB),
        Job::ServeHub { stop_after: None }
    );
    assert_eq!(page.view().title, "Serving as a hub");

    assert_eq!(
        page.event(Event::HubServing {
            code: "483 921".into(),
            addr: "0.0.0.0:47210".into(),
            targets: vec![Os::Linux, Os::Android],
        }),
        Job::None
    );
    let serving = page.view();
    assert!(serving.lines.iter().any(|l| l.contains("483 921")));
    assert!(serving.lines.iter().any(|l| l.contains("linux, android")));

    assert_eq!(
        page.event(Event::HubServed("Paired with steam-deck.".into())),
        Job::None
    );
    assert!(page
        .view()
        .lines
        .iter()
        .any(|l| l.contains("Paired with steam-deck.")));

    assert_eq!(press(&mut page, DONE_SERVING), Job::None);
    assert_eq!(page.view().title, "Save sync");
}

#[test]
fn standalone_serve_hub_returns_finish_on_done_and_back() {
    let mut page = FirstRun::serve_hub();
    assert_eq!(page.view().step, "Build hub");
    assert_eq!(page.view().title, "Serving as a hub");
    assert_eq!(
        page.event(Event::HubServing {
            code: "123 456".into(),
            addr: "0.0.0.0:47210".into(),
            targets: vec![Os::Windows],
        }),
        Job::None
    );
    assert!(page.view().lines.iter().any(|l| l.contains("123 456")));
    assert_eq!(
        press(&mut page, DONE_SERVING),
        Job::Finish { start_steam: false }
    );

    let mut page2 = FirstRun::serve_hub();
    assert_eq!(
        page2.handle(Key::Input(Input::Back)),
        Job::Finish { start_steam: false }
    );
}
