//! Teaching guide — What it does: Unit/integration test suite in `app/src/vm/settings/tests.rs` verifying `app/src/vm/settings` contracts.
//! How it fits: Called by cargo test / CMake / unittest test runners; coordinates with core::games::Game.
//! What to read next: app/src/screen.rs and app/src/main.rs.
//!
use super::*;
use serde_json::json;
use std::collections::BTreeMap;
use uncharted_core::games::Game;
use uncharted_core::launch_settings;
use uncharted_core::run_env;

fn desktop() -> &'static DeviceProfile {
    profile::by_id("desktop").unwrap()
}

fn handheld() -> &'static DeviceProfile {
    profile::by_id("amd-handheld").unwrap()
}

/// A synthetic probe report (the #171 format).
fn probe(
    vendor: &str,
    generation: &str,
    name: &str,
    vram_mib: u32,
    refresh: u32,
) -> HardwareReport {
    tune::parse_probe(
        &json!({
            "vendor": vendor,
            "name": name,
            "generation": generation,
            "vram_mib": vram_mib,
            "shared_memory": false,
            "integrated_gpu": false,
            "hybrid_graphics": false,
            "refresh_hz": refresh,
            "cpu_cores": 16,
            "cpu_supported": true,
        })
        .to_string(),
    )
    .unwrap()
}

fn rtx30() -> HardwareReport {
    probe("nvidia", "rtx30", "Synthetic RTX 30", 24_576, 144)
}

fn env_of(stored: &Stored, profile: &DeviceProfile) -> BTreeMap<String, String> {
    run_env::build_env(
        Game::U2,
        &launch_settings::run_settings(&stored.display.for_launch(), profile),
        profile,
        &BTreeMap::new(),
    )
    .unwrap()
    .into_iter()
    .collect()
}

#[test]
fn each_card_writes_the_pickers_settings() {
    let bench = Bench {
        handheld30: Some(31.0),
        balanced60: Some(40.0),
        max: None,
    };
    let mut vm = SettingsVm::new(Stored::default(), desktop(), Some((rtx30(), bench.clone())));
    let cards = tune::pick_for(&rtx30(), &bench);
    for (i, card) in [&cards.handheld30, &cards.balanced60, &cards.max]
        .into_iter()
        .enumerate()
    {
        vm.focus = Grid::at(0, 0);
        for _ in 0..i {
            vm.handle(Input::Move(Nav::Right));
        }
        let SettingsCommand::Save(stored) = vm.handle(Input::Activate) else {
            panic!("card {i} saved nothing");
        };
        assert_eq!(stored.with_card(card), stored, "card {i}");
        assert!(vm.view().cards[i].in_use);
        let env = env_of(&stored, desktop());
        assert_eq!(env["BB_VBLANK_HZ"], card.frame_rate);
        assert_eq!(env["BB_RESOLUTION"], card.render_resolution);
        assert_eq!(env["BB_UPSCALER"], card.anti_aliasing);
        assert_eq!(env["BB_UPSCALE_QUALITY"], card.upscale_preset);
        assert_eq!(env["BB_FRAME_GEN"], card.frame_generation);
    }
    // The balanced card missed 60 and stepped down; its line says so.
    let view = vm.view();
    assert!(cards.balanced60.stepped_down);
    assert!(view.cards[1]
        .lines
        .contains(&"Quality stepped down: the benchmark missed 60 FPS".to_owned()));
    assert!(view.cards[0]
        .lines
        .contains(&"Last benchmark 31 FPS".to_owned()));
    assert!(view.cards[2]
        .lines
        .contains(&"Not benchmarked yet".to_owned()));
}

#[test]
fn the_amd_handheld_caps_the_frame_rate_like_steam_deck_mode() {
    // tests/test_deck_framerate.py: 30 and 60 stay, anything else is 30.
    for (chosen, expected) in [
        ("30", "30"),
        ("60", "60"),
        ("120", "30"),
        ("144", "30"),
        ("", "30"),
    ] {
        let stored = Stored {
            display: Display {
                frame_rate: chosen.into(),
                ..Default::default()
            },
            ..Stored::default()
        };
        assert_eq!(
            env_of(&stored, handheld())["BB_VBLANK_HZ"],
            expected,
            "{chosen}"
        );
    }
}

#[test]
fn the_amd_handheld_never_runs_what_its_gpu_cannot() {
    // DECK_UNAVAILABLE in launcher/uncharted_linux.py.
    let stored = Stored {
        display: Display {
            anti_aliasing: "dlss".into(),
            upscale_preset: "quality".into(),
            frame_generation: "dlss".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let env = env_of(&stored, handheld());
    assert_eq!(env["BB_UPSCALER"], "off");
    assert_eq!(env["BB_UPSCALE_QUALITY"], "off");
    assert_eq!(env["BB_FRAME_GEN"], "off");
    for value in ["fsr4", "fsr411", "dlss"] {
        assert!(!profile_allows(handheld(), "anti_aliasing", value));
        assert!(profile_allows(desktop(), "anti_aliasing", value));
    }
    assert!(profile_allows(handheld(), "anti_aliasing", "fsr3"));
}

#[test]
fn fsr1_is_its_own_switch() {
    let stored = Stored {
        display: Display {
            frame_rate: "60".into(),
            render_resolution: "2560x1440".into(),
            anti_aliasing: "fsr1".into(),
            upscale_preset: "balanced".into(),
            frame_generation: "off".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let env = env_of(&stored, desktop());
    assert_eq!(env["BB_FSR1"], "1");
    assert_eq!(env["BB_UPSCALER"], "off");
    assert_eq!(env["BB_UPSCALE_QUALITY"], "balanced");
    // With no upscaler the preset does nothing.
    let off = Stored {
        display: Display {
            anti_aliasing: "off".into(),
            ..stored.display.clone()
        },
        ..stored
    };
    let env = env_of(&off, desktop());
    assert_eq!(env["BB_UPSCALE_QUALITY"], "off");
    assert!(!env.contains_key("BB_FSR1"));
}

#[test]
fn empty_values_become_the_devices_defaults() {
    let vm = SettingsVm::new(
        Stored::default(),
        desktop(),
        Some((rtx30(), Bench::default())),
    );
    let stored = vm.stored();
    assert_eq!(stored.device_profile, "auto");
    assert_eq!(stored.frame_rate, "60");
    assert_eq!(stored.render_resolution, "auto");
    assert_eq!(stored.anti_aliasing, "dlss");
    assert_eq!(stored.upscale_preset, "quality");
    assert_eq!(stored.frame_generation, "off");

    let vm = SettingsVm::new(Stored::default(), handheld(), None);
    assert_eq!(vm.stored().frame_rate, "30");
    assert_eq!(vm.stored().anti_aliasing, "off");
}

#[test]
fn choices_offer_only_what_the_gpu_and_profile_allow() {
    // An RDNA 2 handheld GPU with 4 GB: no FSR 4, no DLSS, no frame generation, 1080p at most.
    let small = probe("amd", "rdna2", "Synthetic RDNA 2", 4_096, 60);
    let vm = SettingsVm::new(
        Stored::default(),
        handheld(),
        Some((small, Bench::default())),
    );
    let values = |choice| {
        vm.options(choice)
            .into_iter()
            .map(|(v, _)| v)
            .collect::<Vec<_>>()
    };
    assert_eq!(values(Choice::FrameRate), ["30", "60"]);
    assert_eq!(values(Choice::Upscaler), ["off", "taa", "fsr1", "fsr3"]);
    assert_eq!(values(Choice::FrameGeneration), ["off"]);
    assert_eq!(
        values(Choice::Resolution),
        ["auto", "1280x720", "1600x900", "1920x1080"]
    );
    let notes = vm.view().notes;
    assert!(notes.contains(&"GPU: Synthetic RDNA 2".to_owned()));
    assert!(notes.contains(&"DLSS: needs a GeForce RTX.".to_owned()));
    assert!(notes.contains(&"FSR 3 Frame Generation: needs 6 GB of video memory.".to_owned()));
    assert!(notes.contains(&"Resolutions above 1920 x 1080: need 6 GB of video memory.".to_owned()));
    assert!(notes.iter().any(|n| n.starts_with("Power: 20 W")));

    // An RTX 40 on the handheld profile: DLSS is the GPU's, the profile still leaves it out.
    let rtx40 = probe("nvidia", "rtx40", "Synthetic RTX 40", 16_384, 144);
    let vm = SettingsVm::new(
        Stored::default(),
        handheld(),
        Some((rtx40, Bench::default())),
    );
    assert!(!vm
        .options(Choice::Upscaler)
        .iter()
        .any(|(v, _)| v == "dlss"));
    assert!(vm
        .view()
        .notes
        .contains(&"DLSS: not with the AMD handheld profile.".to_owned()));
    // Its cards keep to the profile too.
    let cards = vm.cards();
    assert_eq!(cards.max.anti_aliasing, "off");
    assert_eq!(cards.max.frame_generation, "off");
}

#[test]
fn left_and_right_change_a_choice_and_a_cycles_it() {
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    // Down past the cards and Tune to the frame rate (desktop offers [30, 60], default 60).
    vm.handle(Input::Move(Nav::Down));
    vm.handle(Input::Move(Nav::Down));
    vm.handle(Input::Move(Nav::Down));
    assert_eq!(vm.focus(), Grid::at(3, 0));
    assert_eq!(vm.view().choices[1].value, "60 FPS");
    // At the end Right does nothing; Left steps back to 30.
    assert_eq!(vm.handle(Input::Move(Nav::Right)), SettingsCommand::None);
    assert!(!vm.view().choices[1].can_next);
    let SettingsCommand::Save(stored) = vm.handle(Input::Move(Nav::Left)) else {
        panic!("no save");
    };
    assert_eq!(stored.frame_rate, "30");
    assert_eq!(vm.handle(Input::Move(Nav::Left)), SettingsCommand::None);
    assert_eq!(vm.stored().frame_rate, "30");
    // A cycles forward (30 -> 60 -> 30).
    vm.handle(Input::Activate);
    assert_eq!(vm.stored().frame_rate, "60");
    vm.handle(Input::Activate);
    assert_eq!(vm.stored().frame_rate, "30");
    // A click on a choice row's arrows.
    assert!(matches!(vm.click(3, 1), SettingsCommand::Save(_)));
    assert_eq!(vm.stored().frame_rate, "60");
}

#[test]
fn a_profile_change_fits_the_values_to_it() {
    // 120 FPS is outside 1.0's <=60 Hz profiles (SPEC Won't / #152), so it clamps to 60.
    let stored = Stored {
        display: Display {
            frame_rate: "120".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let mut vm = SettingsVm::new(stored, desktop(), None);
    assert_eq!(vm.stored().frame_rate, "60");
    vm.focus = Grid::at(2, 0);
    // auto, amd-handheld, ...
    vm.handle(Input::Move(Nav::Right));
    assert_eq!(vm.stored().device_profile, "amd-handheld");
    assert_eq!(vm.profile().id, "amd-handheld");
    assert_eq!(vm.stored().frame_rate, "60");
    assert_eq!(vm.view().choices[0].value, "AMD handheld");
    // An unknown profile id is auto.
    let vm = SettingsVm::new(
        Stored {
            display: Display {
                device_profile: "toaster".into(),
                ..Default::default()
            },
            ..Stored::default()
        },
        desktop(),
        None,
    );
    assert_eq!(vm.stored().device_profile, "auto");
    assert_eq!(vm.view().choices[0].value, "Auto (Desktop)");
}

#[test]
fn raw_mouse_settings_survive_display_changes_and_obey_the_limits() {
    let stored = Stored {
        mouse: input_settings::Settings::new(true, 2.37),
        ..Stored::default()
    };
    let mut vm = SettingsVm::new(stored.clone(), desktop(), None);
    assert_eq!(vm.stored().mouse, stored.mouse);
    vm.click(0, 1); // A display card must keep the input values.
    vm.click(2, 1); // So must a device profile change.
    assert_eq!(vm.stored().mouse, stored.mouse);
    let row_of = |vm: &SettingsVm, target: Choice| {
        FIRST_CHOICE
            + vm.view()
                .choices
                .iter()
                .position(|c| c.choice == target)
                .unwrap()
    };
    let raw_mouse_row = row_of(&vm, Choice::RawMouse);
    let sensitivity_row = row_of(&vm, Choice::AimSensitivity);
    vm.click(raw_mouse_row, 0);
    assert!(!vm.stored().mouse.raw);
    vm.handle(Input::Activate);
    assert!(vm.stored().mouse.raw);
    for _ in 0..300 {
        vm.click(sensitivity_row, 0);
    }
    assert_eq!(vm.stored().mouse.sensitivity(), "0.10");
    assert_eq!(vm.click(sensitivity_row, 0), SettingsCommand::None);
    for _ in 0..300 {
        vm.handle(Input::Move(Nav::Right));
    }
    assert_eq!(vm.stored().mouse.sensitivity(), "3.00");
    assert_eq!(vm.handle(Input::Move(Nav::Right)), SettingsCommand::None);
}

#[test]
fn tune_runs_once_and_takes_the_result() {
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    assert!(vm
        .view()
        .notes
        .iter()
        .any(|n| n.starts_with("Not tuned yet")));
    // The untuned cards stay at 1080p without frame generation.
    assert_eq!(vm.cards().max.render_resolution, "1920x1080");
    vm.handle(Input::Move(Nav::Down));
    assert_eq!(vm.handle(Input::Activate), SettingsCommand::Tune);
    assert!(vm.view().tuning);
    assert_eq!(vm.handle(Input::Activate), SettingsCommand::None);
    vm.tuned(Ok((rtx30(), Bench::default())));
    assert!(!vm.is_tuning());
    assert_eq!(vm.view().status, "Tuned for Synthetic RTX 30.");
    assert_eq!(vm.cards().max.render_resolution, "3840x2160");
    assert_eq!(vm.cards().max.anti_aliasing, "dlss");

    vm.handle(Input::Activate);
    vm.tuned(Err("no Vulkan".into()));
    assert_eq!(vm.view().status, "Could not tune this device: no Vulkan");
    // The last good tune stays.
    assert_eq!(vm.cards().max.anti_aliasing, "dlss");
}

#[test]
fn benchmarks_match_their_card() {
    let report = rtx30();
    let cards = tune::pick_for(&report, &Bench::default());
    let run = |card: &Card, fps: f64, ended: &str| {
        json!({
            "game": "u2",
            "seconds": 90,
            "ended": ended,
            "avg_fps": fps,
            "frame_ms": {
                "p50": 16.0,
                "p95": 19.0,
                "p99": 22.0,
            },
            "vram_peak_mib": 4096,
            "stalls_over_40ms": 0,
            "settings": {
                "BB_VBLANK_HZ": card.frame_rate,
                "BB_RESOLUTION": card.render_resolution,
                "BB_UPSCALE_QUALITY": card_quality(card),
            },
        })
    };
    let mut unreached = run(&cards.balanced60, 61.0, "ok");
    unreached["reached_gameplay"] = json!(false);
    let reports = [
        run(&cards.handheld30, 33.0, "ok"),
        run(&cards.handheld30, 0.0, "ok"),
        unreached,
        run(&cards.balanced60, 59.0, "no_gameplay"),
        run(&cards.max, 58.0, "ok"),
        run(&cards.max, 52.0, "ok"),
        run(&cards.max, 10.0, "crash"),
        json!({"ended": "ok", "avg_fps": 99.0, "settings": {}}),
    ];
    let bench = bench_from_reports(&report, &reports);
    assert_eq!(bench.handheld30, Some(33.0));
    assert_eq!(bench.balanced60, None);
    assert_eq!(bench.max, Some(52.0));
}

#[test]
fn back_and_tab() {
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    assert_eq!(vm.handle(Input::Back), SettingsCommand::Back);
    // The defaults are the Balanced 60 card: focus starts there.
    assert_eq!(vm.focus(), Grid::at(0, 1));
    assert!(vm.view().cards[1].in_use);
    vm.handle(Input::Tab { back: false });
    assert_eq!(vm.focus(), Grid::at(0, 2));
    vm.handle(Input::Tab { back: true });
    vm.handle(Input::Tab { back: true });
    vm.handle(Input::Tab { back: true });
    // Last row: button prompts.
    assert_eq!(
        vm.focus(),
        Grid::at(FIRST_CHOICE + Choice::ALL.len() - 1, 0)
    );
    // LB and RB do nothing here.
    assert_eq!(vm.handle(Input::NextGame), SettingsCommand::None);
}

#[test]
fn ultrawide_5k2k_preset_is_offered_and_selectable() {
    let vm = SettingsVm::new(
        Stored::default(),
        desktop(),
        Some((rtx30(), Bench::default())),
    );
    let options = vm.options(Choice::Resolution);
    assert!(options.contains(&("5120x2160".into(), "5120 x 2160".into())));

    let mut stored = Stored {
        display: Display {
            render_resolution: "3840x2160".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let mut vm = SettingsVm::new(stored.clone(), desktop(), Some((rtx30(), Bench::default())));
    // Move down to Resolution (cards=0, Tune=1, Profile=2, FrameRate=3, Resolution=4).
    for _ in 0..4 {
        vm.handle(Input::Move(Nav::Down));
    }
    let SettingsCommand::Save(saved) = vm.handle(Input::Move(Nav::Right)) else {
        panic!("expected Save when stepping to 5120x2160");
    };
    assert_eq!(saved.render_resolution, "5120x2160");
    let env = run_env::build_env(
        Game::U2,
        &launch_settings::run_settings(&saved.display.for_launch(), desktop()),
        desktop(),
        &Default::default(),
    )
    .unwrap();
    assert!(env.contains(&("BB_RESOLUTION".into(), "5120x2160".into())));

    // Low-VRAM GPUs (< 6 GB) fall back to 1080p instead of offering 5120x2160.
    stored.render_resolution = "5120x2160".into();
    let small = probe("amd", "rdna2", "Synthetic RDNA 2", 4096, 60);
    let vm_small = SettingsVm::new(stored, handheld(), Some((small, Bench::default())));
    assert_eq!(vm_small.stored().render_resolution, "1920x1080");
}

#[test]
fn button_prompts_choice_cycles_and_preserves_display_settings() {
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    let before = vm.stored().clone();
    let row = FIRST_CHOICE
        + Choice::ALL
            .iter()
            .position(|c| *c == Choice::ButtonPrompts)
            .unwrap();
    vm.focus = Grid::at(row, 0);
    assert_eq!(
        vm.handle(Input::Move(Nav::Right)),
        SettingsCommand::SaveButtonPrompts(prompts::Choice::Fixed(prompts::Style::Xbox))
    );
    assert_eq!(
        vm.handle(Input::Move(Nav::Right)),
        SettingsCommand::SaveButtonPrompts(prompts::Choice::Fixed(prompts::Style::PlayStation))
    );
    assert_eq!(
        vm.handle(Input::Move(Nav::Right)),
        SettingsCommand::SaveButtonPrompts(prompts::Choice::Fixed(prompts::Style::Nintendo))
    );
    assert_eq!(
        vm.handle(Input::Move(Nav::Right)),
        SettingsCommand::SaveButtonPrompts(prompts::Choice::Fixed(prompts::Style::Keyboard))
    );
    // Display settings did not change while changing button prompts.
    assert_eq!(vm.stored().frame_rate, before.frame_rate);
    assert_eq!(vm.stored().render_resolution, before.render_resolution);
    // Activate wraps Keyboard back to Automatic.
    assert_eq!(
        vm.handle(Input::Activate),
        SettingsCommand::SaveButtonPrompts(prompts::Choice::Automatic)
    );
}

#[test]
fn notes_document_supported_aspects_and_bar_fallback() {
    let vm = SettingsVm::new(Stored::default(), desktop(), None);
    let view = vm.view();
    assert!(
        view.notes.iter().any(|note| {
            note.contains("6:5")
                && note.contains("3:2")
                && note.contains("16:10")
                && note.contains("16:9")
                && note.contains("21:9")
                && note.contains("bars")
        }),
        "expected aspect-ratio support note in {:?}",
        view.notes
    );
}

#[test]
fn stereo_mode_defaults_off_cycles_and_maps_to_bb_stereo_mode_for_all_games() {
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    assert_eq!(vm.stored().stereo_mode, "off");
    let init_run = launch_settings::run_settings(&vm.stored().display.for_launch(), desktop());
    assert!(!init_run.extra.contains_key("BB_STEREO_MODE"));

    let row = FIRST_CHOICE
        + Choice::ALL
            .iter()
            .position(|c| *c == Choice::StereoMode)
            .unwrap();
    vm.focus = Grid::at(row, 0);

    for expected in [
        "passthrough",
        "side-by-side",
        "top-bottom",
        "anaglyph",
        "full-sbs",
        "xreal-auto",
    ] {
        let SettingsCommand::Save(saved) = vm.handle(Input::Move(Nav::Right)) else {
            panic!("expected Save for stereo mode change to {expected}");
        };
        assert_eq!(saved.stereo_mode, expected);
        let run = launch_settings::run_settings(&saved.display.for_launch(), desktop());
        assert_eq!(
            run.extra.get("BB_STEREO_MODE").map(String::as_str),
            Some(expected)
        );
        for game in [Game::U1, Game::U2, Game::U3] {
            let built: std::collections::BTreeMap<_, _> =
                run_env::build_env(game, &run, desktop(), &std::collections::BTreeMap::new())
                    .unwrap()
                    .into_iter()
                    .collect();
            assert_eq!(
                built.get("BB_STEREO_MODE").map(String::as_str),
                Some(expected),
                "{game:?} mode={expected}"
            );
        }
    }

    // Activate at the end wraps back to "off" and omits BB_STEREO_MODE across all three games.
    let SettingsCommand::Save(off_saved) = vm.handle(Input::Activate) else {
        panic!("expected Save when wrapping stereo mode back to off");
    };
    assert_eq!(off_saved.stereo_mode, "off");
    let off_run = launch_settings::run_settings(&off_saved.display.for_launch(), desktop());
    assert!(!off_run.extra.contains_key("BB_STEREO_MODE"));
    for game in [Game::U1, Game::U2, Game::U3] {
        let built: std::collections::BTreeMap<_, _> = run_env::build_env(
            game,
            &off_run,
            desktop(),
            &std::collections::BTreeMap::new(),
        )
        .unwrap()
        .into_iter()
        .collect();
        assert!(!built.contains_key("BB_STEREO_MODE"), "{game:?}");
    }

    // Legacy "sbs" and "tb" aliases stay preserved in-place without duplicating UI choices.
    let mut legacy_vm = SettingsVm::new(
        Stored {
            display: Display {
                stereo_mode: "sbs".into(),
                ..Default::default()
            },
            ..Stored::default()
        },
        desktop(),
        None,
    );
    assert_eq!(legacy_vm.stored().stereo_mode, "sbs");
    assert_eq!(
        legacy_vm.options(Choice::StereoMode).len(),
        STEREO_MODES.len()
    );
    legacy_vm.focus = Grid::at(row, 0);
    let SettingsCommand::Save(next_after_sbs) = legacy_vm.handle(Input::Move(Nav::Right)) else {
        panic!("expected Save when stepping right from legacy sbs");
    };
    assert_eq!(next_after_sbs.stereo_mode, "top-bottom");
}

#[test]
fn one_card_in_use_when_balanced_and_max_are_the_same() {
    // Not tuned: Max quality is capped to Balanced 60's values (#645).
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    let cards = vm.cards();
    assert_eq!(
        vm.stored().with_card(&cards.max),
        vm.stored().with_card(&cards.balanced60)
    );
    let in_use = |vm: &SettingsVm| {
        vm.view()
            .cards
            .iter()
            .enumerate()
            .filter(|(_, card)| card.in_use)
            .map(|(i, _)| i)
            .collect::<Vec<_>>()
    };
    // The defaults match both; the first one shows.
    assert_eq!(in_use(&vm), vec![1]);
    assert!(vm.view().notes.contains(
        &"Max quality is the same as Balanced 60 until Tune this device reads the GPU.".to_owned()
    ));
    // Picking Max quality moves the badge to it alone; picking Balanced 60 moves it back.
    vm.click(0, 2);
    assert_eq!(in_use(&vm), vec![2]);
    vm.click(0, 1);
    assert_eq!(in_use(&vm), vec![1]);
    // A tuned RTX 30 has a distinct Max quality card: no note.
    let vm = SettingsVm::new(
        Stored::default(),
        desktop(),
        Some((rtx30(), Bench::default())),
    );
    assert!(!vm
        .view()
        .notes
        .iter()
        .any(|note| note.starts_with("Max quality is the same")));
}

#[test]
fn resolution_defaults_to_auto_and_offers_ultrawide_without_pinning_1080p() {
    let mut vm = SettingsVm::new(Stored::default(), desktop(), None);
    assert_eq!(vm.stored().render_resolution, "auto");
    let init_run = launch_settings::run_settings(&vm.stored().display.for_launch(), desktop());
    assert_eq!(init_run.resolution, None);

    let options = vm.options(Choice::Resolution);
    assert_eq!(options.first(), Some(&("auto".into(), "Auto".into())));
    assert!(options.contains(&("2560x1080".into(), "2560 x 1080".into())));
    assert!(options.contains(&("3440x1440".into(), "3440 x 1440".into())));

    // Changing an unrelated setting must keep "auto" rather than pinning "1920x1080".
    let fps_row = FIRST_CHOICE
        + Choice::ALL
            .iter()
            .position(|c| *c == Choice::FrameRate)
            .unwrap();
    vm.focus = Grid::at(fps_row, 0);
    let SettingsCommand::Save(saved) = vm.handle(Input::Move(Nav::Left)) else {
        panic!("expected Save when stepping frame rate");
    };
    assert_eq!(saved.frame_rate, "30");
    assert_eq!(saved.render_resolution, "auto");
    let saved_run = launch_settings::run_settings(&saved.display.for_launch(), desktop());
    assert_eq!(saved_run.resolution, None);

    // Low-VRAM GPUs (< 6 GB) still offer "auto" and <= 1080p, excluding 2560x1080 and 3440x1440.
    let small = probe("amd", "rdna2", "Synthetic RDNA 2", 4_096, 60);
    let vm_small = SettingsVm::new(
        Stored::default(),
        handheld(),
        Some((small, Bench::default())),
    );
    assert_eq!(vm_small.stored().render_resolution, "auto");
    let small_vals: Vec<String> = vm_small
        .options(Choice::Resolution)
        .into_iter()
        .map(|(v, _)| v)
        .collect();
    assert_eq!(small_vals, ["auto", "1280x720", "1600x900", "1920x1080"]);
}

#[test]
fn untuned_fit_preserves_saved_dlss_fsr4_and_frame_generation_on_unrelated_save() {
    let stored = Stored {
        display: Display {
            device_profile: "desktop".into(),
            frame_rate: "60".into(),
            render_resolution: "2560x1440".into(),
            anti_aliasing: "dlss".into(),
            upscale_preset: "quality".into(),
            frame_generation: "dlss".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let mut vm = SettingsVm::new(stored, desktop(), None);
    assert_eq!(vm.stored().anti_aliasing, "dlss");
    assert_eq!(vm.stored().frame_generation, "dlss");

    // Saving an unrelated choice (frame rate) while untuned must not wipe dlss/fg.
    let fps_row = FIRST_CHOICE
        + Choice::ALL
            .iter()
            .position(|c| *c == Choice::FrameRate)
            .unwrap();
    vm.focus = Grid::at(fps_row, 0);
    let SettingsCommand::Save(saved) = vm.handle(Input::Move(Nav::Left)) else {
        panic!("expected Save when stepping frame rate");
    };
    assert_eq!(saved.anti_aliasing, "dlss");
    assert_eq!(saved.frame_generation, "dlss");

    // Likewise for saved FSR 4 + FSR 3 frame generation on an untuned desktop profile.
    let fsr_stored = Stored {
        display: Display {
            device_profile: "desktop".into(),
            frame_rate: "60".into(),
            anti_aliasing: "fsr4".into(),
            upscale_preset: "quality".into(),
            frame_generation: "fsr3".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let vm_fsr = SettingsVm::new(fsr_stored, desktop(), None);
    assert_eq!(vm_fsr.stored().anti_aliasing, "fsr4");
    assert_eq!(vm_fsr.stored().frame_generation, "fsr3");
}

#[test]
fn tuned_emits_save_when_clamping_unsupported_settings() {
    let stored = Stored {
        display: Display {
            device_profile: "desktop".into(),
            frame_rate: "60".into(),
            render_resolution: "3840x2160".into(),
            anti_aliasing: "dlss".into(),
            upscale_preset: "quality".into(),
            frame_generation: "dlss".into(),
            ..Default::default()
        },
        ..Stored::default()
    };
    let mut vm = SettingsVm::new(stored, desktop(), None);
    let small_amd = probe("amd", "rdna2", "Synthetic RDNA 2", 4_096, 60);
    let SettingsCommand::Save(clamped) = vm.tuned(Ok((small_amd, Bench::default()))) else {
        panic!("expected SettingsCommand::Save when tuning clamps unsupported settings");
    };
    assert_eq!(clamped.render_resolution, "1920x1080");
    assert_eq!(clamped.anti_aliasing, "off");
    assert_eq!(clamped.frame_generation, "off");
}

#[test]
fn frame_gen_multiplier_is_gated_by_dlss_multipliers_and_profile() {
    let rtx50 = probe("nvidia", "rtx50", "Synthetic RTX 50", 24_576, 144);
    let rtx40 = probe("nvidia", "rtx40", "Synthetic RTX 40", 16_384, 144);

    // RTX 50 on desktop offers 2x, 3x, 4x and defaults to 2x.
    let mut vm50 = SettingsVm::new_with_packaged(
        Stored {
            display: Display {
                frame_generation: "dlss".into(),
                ..Default::default()
            },
            ..Stored::default()
        },
        desktop(),
        Some((rtx50.clone(), Bench::default())),
        PackagedUpscalers::default(),
    );
    assert_eq!(
        vm50.options(Choice::FrameGenMultiplier),
        vec![
            ("2".into(), "2x".into()),
            ("3".into(), "3x".into()),
            ("4".into(), "4x".into()),
        ]
    );
    assert_eq!(vm50.stored().frame_gen_multiplier, Some(2));
    let mult_row = FIRST_CHOICE
        + vm50
            .view()
            .choices
            .iter()
            .position(|c| c.choice == Choice::FrameGenMultiplier)
            .unwrap();
    vm50.focus = Grid::at(mult_row, 0);
    let SettingsCommand::Save(saved) = vm50.handle(Input::Move(Nav::Right)) else {
        panic!("expected Save when stepping frame generation multiplier");
    };
    assert_eq!(saved.frame_gen_multiplier, Some(3));
    assert_eq!(
        env_of(&saved, desktop())
            .get("BB_FRAME_GEN_MULTIPLIER")
            .map(String::as_str),
        Some("3")
    );

    // RTX 40 clamps 4x down to 2x.
    let vm40 = SettingsVm::new_with_packaged(
        Stored {
            display: Display {
                frame_generation: "dlss".into(),
                frame_gen_multiplier: Some(4),
                ..Default::default()
            },
            ..Stored::default()
        },
        desktop(),
        Some((rtx40, Bench::default())),
        PackagedUpscalers::default(),
    );
    assert_eq!(
        vm40.options(Choice::FrameGenMultiplier),
        vec![("2".into(), "2x".into())]
    );
    assert_eq!(vm40.stored().frame_gen_multiplier, Some(2));

    // RTX 30 has no DLSS frame generation multipliers: clears multiplier.
    let vm30 = SettingsVm::new_with_packaged(
        Stored {
            display: Display {
                frame_gen_multiplier: Some(3),
                ..Default::default()
            },
            ..Stored::default()
        },
        desktop(),
        Some((rtx30(), Bench::default())),
        PackagedUpscalers::default(),
    );
    assert!(vm30.options(Choice::FrameGenMultiplier).is_empty());
    assert_eq!(vm30.stored().frame_gen_multiplier, None);

    // Handheld profile blocks DLSS FG even on an RTX 50.
    let vm_handheld = SettingsVm::new_with_packaged(
        Stored {
            display: Display {
                frame_gen_multiplier: Some(4),
                ..Default::default()
            },
            ..Stored::default()
        },
        handheld(),
        Some((rtx50, Bench::default())),
        PackagedUpscalers::default(),
    );
    assert!(vm_handheld.options(Choice::FrameGenMultiplier).is_empty());
    assert_eq!(vm_handheld.stored().frame_gen_multiplier, None);
    let handheld_env = env_of(vm_handheld.stored(), handheld());
    assert!(!handheld_env.contains_key("BB_FRAME_GEN_MULTIPLIER"));
}

#[test]
fn packaged_upscalers_offer_fsr411_and_xess_before_dlss_when_profile_allows() {
    let both = PackagedUpscalers {
        fsr411: true,
        xess: true,
    };
    let vm_desktop = SettingsVm::new_with_packaged(
        Stored::default(),
        desktop(),
        Some((rtx30(), Bench::default())),
        both,
    );
    let values: Vec<String> = vm_desktop
        .options(Choice::Upscaler)
        .into_iter()
        .map(|(v, _)| v)
        .collect();
    assert_eq!(
        values,
        ["off", "taa", "fsr1", "fsr3", "fsr411", "xess", "dlss"]
    );

    // On handheld, fsr411 is disallowed by profile_allows while xess stays available.
    let small = probe("amd", "rdna2", "Synthetic RDNA 2", 4_096, 60);
    let vm_handheld = SettingsVm::new_with_packaged(
        Stored::default(),
        handheld(),
        Some((small, Bench::default())),
        both,
    );
    let handheld_values: Vec<String> = vm_handheld
        .options(Choice::Upscaler)
        .into_iter()
        .map(|(v, _)| v)
        .collect();
    assert_eq!(handheld_values, ["off", "taa", "fsr1", "fsr3", "xess"]);
}
