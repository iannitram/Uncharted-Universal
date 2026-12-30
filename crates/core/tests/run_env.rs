//! Teaching guide — What it does: Launch environment assembly, including the explicit game-render size heap settings.
//! How it fits: Called by cargo test / CMake / unittest test runners; coordinates with core::games::Game, core::platform::Os.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! Launch environment assembly, including the explicit game-render size heap settings.

use std::collections::BTreeMap;
use uncharted_core::games::Game;
use uncharted_core::platform::Os;
use uncharted_core::profile::DeviceProfile;
use uncharted_core::run_env::{build_env, fix_defaults, Settings};

const PROFILE_ENV: &[(&str, &str)] = &[("BB_GAME_RES", "3840x2160"), ("PROFILE_ONLY", "profile")];
const PROFILE: DeviceProfile = DeviceProfile {
    id: "test",
    name: "Test",
    hardware: "synthetic",
    os: Os::Linux,
    env: PROFILE_ENV,
    frame_rates: &[30, 60],
    power: "",
};

fn map(pairs: &[(&str, &str)]) -> BTreeMap<String, String> {
    pairs
        .iter()
        .map(|(name, value)| ((*name).to_owned(), (*value).to_owned()))
        .collect()
}

fn env(pairs: &[(&str, &str)]) -> BTreeMap<String, String> {
    build_env(Game::U1, &Settings::default(), &PROFILE, &map(pairs))
        .unwrap()
        .into_iter()
        .collect()
}

#[test]
fn launch_env_derives_game_heap_values_from_the_selected_game_resolution() {
    let built = env(&[("BB_GAME_RES", "2560X1440")]);

    assert_eq!(built["BB_GAME_RES"], "2560x1440");
    assert_eq!(built["BB_GAME_RT_MB"], "256");
    assert_eq!(built["BB_GAME_RT2_MB"], "128");
    assert_eq!(built["BB_GAME_FREE_MB"], "0");
    assert_eq!(built["BB_GAME_MOVIE_MB"], "6");
    assert_eq!(built["BB_DMEM_MB"], "5440");
}

#[test]
fn game_resolution_preserves_explicit_heap_values_and_player_precedence() {
    let built = env(&[
        ("BB_GAME_RES", "2560x1440"),
        ("BB_GAME_RT_MB", "512"),
        ("PROFILE_ONLY", "player"),
    ]);

    assert_eq!(built["BB_GAME_RES"], "2560x1440");
    assert_eq!(built["BB_GAME_RT_MB"], "512");
    assert_eq!(built["PROFILE_ONLY"], "player");
}

#[test]
fn invalid_game_resolution_is_removed_from_the_launch_env() {
    for value in ["bad", "7681x4320"] {
        let built = env(&[("BB_GAME_RES", value)]);
        assert!(!built.contains_key("BB_GAME_RES"), "{value:?}");
    }
}

#[test]
fn explicit_native_resolution_disables_automatic_sizing_without_patching() {
    let built = env(&[("BB_GAME_RES", "1920×1080")]);
    assert_eq!(built["BB_GAME_RES"], "1920x1080");
    for key in [
        "BB_GAME_RT_MB",
        "BB_GAME_MOVIE_MB",
        "BB_SCENE_SIZE",
        "BB_MOVIE_SIZE",
    ] {
        assert!(!built.contains_key(key), "{key}");
    }
}

#[test]
fn per_game_defaults_are_applied_only_when_the_player_did_not_set_them() {
    let defaults = fix_defaults(&BTreeMap::new(), Game::U2);
    assert_eq!(defaults["BB_GPU_MERGE"], "0");
    assert_eq!(defaults["BB_TINY_READBACK"], "1");
    assert_eq!(defaults["BB_SCALAR_COPY64_SYNC"], "2");
    assert_eq!(defaults["BB_SCALAR_COPY64_DEFER"], "1");
    assert_eq!(defaults["BB_READBACK_SMALL_BUFFERS"], "1");

    let player = map(&[("BB_GPU_MERGE", "1"), ("BB_SCALAR_COPY64_SYNC", "5")]);
    let defaults = fix_defaults(&player, Game::U1);
    assert!(!defaults.contains_key("BB_GPU_MERGE"));
    assert!(!defaults.contains_key("BB_SCALAR_COPY64_SYNC"));
    assert!(!defaults.contains_key("BB_SCALAR_COPY64_DEFER"));
    assert_eq!(defaults["BB_TOGGLE2"], "0");
}

#[test]
fn small_buffer_readback_is_explicitly_off_for_uncharted_1_and_3() {
    for game in [Game::U1, Game::U3] {
        let defaults = fix_defaults(&BTreeMap::new(), game);
        assert_eq!(defaults["BB_READBACK_SMALL_BUFFERS"], "0", "{game:?}");

        let player = map(&[("BB_READBACK_SMALL_BUFFERS", "1")]);
        let defaults = fix_defaults(&player, game);
        assert!(
            !defaults.contains_key("BB_READBACK_SMALL_BUFFERS"),
            "{game:?}"
        );
    }

    let defaults = fix_defaults(&BTreeMap::new(), Game::U2);
    assert_eq!(defaults["BB_READBACK_SMALL_BUFFERS"], "1");
}

#[test]
fn small_buffer_player_override_is_kept_in_the_launch_env() {
    let built = env(&[("BB_READBACK_SMALL_BUFFERS", "1")]);
    assert_eq!(built["BB_READBACK_SMALL_BUFFERS"], "1");
}

fn env_for(game: Game, pairs: &[(&str, &str)]) -> BTreeMap<String, String> {
    let plain = DeviceProfile {
        env: &[],
        ..PROFILE
    };
    build_env(game, &Settings::default(), &plain, &map(pairs))
        .unwrap()
        .into_iter()
        .collect()
}

#[test]
fn fixed_renderer_values_and_vblank_default_are_set_unless_the_player_sets_them() {
    let built = env_for(Game::U2, &[]);
    assert_eq!(built["BB_VELOCITY_PS"], "f4b18264");
    assert_eq!(built["BB_UPSCALE_BEFORE_CS"], "aec539f0");
    assert_eq!(built["BB_HUDLESS_PS"], "484cdbf5");
    assert_eq!(built["BB_JITTER_PS"], "f614041e,b2a42acf,1a08df2d");
    assert_eq!(built["BB_VBLANK_HZ"], "60");

    let built = env_for(Game::U2, &[("BB_VBLANK_HZ", "30"), ("BB_HUDLESS_PS", "x")]);
    assert_eq!(built["BB_VBLANK_HZ"], "30");
    assert_eq!(built["BB_HUDLESS_PS"], "x");
}

#[test]
fn profile_vblank_beats_the_default_and_settings_beat_the_profile() {
    const HANDHELD: &[(&str, &str)] = &[("BB_VBLANK_HZ", "30"), ("BB_RESOLUTION", "1280x720")];
    let profile = DeviceProfile {
        env: HANDHELD,
        ..PROFILE
    };
    let settings = Settings {
        resolution: Some("2560x1440".to_owned()),
        upscale_quality: Some("balanced".to_owned()),
        ..Settings::default()
    };
    let built: BTreeMap<_, _> = build_env(Game::U1, &settings, &profile, &BTreeMap::new())
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(built["BB_VBLANK_HZ"], "30");
    assert_eq!(built["BB_RESOLUTION"], "2560x1440");
    assert_eq!(built["BB_UPSCALE_QUALITY"], "balanced");
}

#[test]
fn handheld_profile_sets_frame_delta_clamp_unless_player_overrides() {
    let handheld = uncharted_core::profile::by_id("amd-handheld").unwrap();
    let default_env: BTreeMap<_, _> =
        build_env(Game::U1, &Settings::default(), handheld, &BTreeMap::new())
            .unwrap()
            .into_iter()
            .collect();
    assert_eq!(default_env["BB_VBLANK_HZ"], "30");
    assert_eq!(default_env["BB_MAX_FRAME_DELTA_MS"], "50");

    let player_env: BTreeMap<_, _> = build_env(
        Game::U2,
        &Settings::default(),
        handheld,
        &map(&[("BB_MAX_FRAME_DELTA_MS", "0")]),
    )
    .unwrap()
    .into_iter()
    .collect();
    assert_eq!(player_env["BB_MAX_FRAME_DELTA_MS"], "0");
}

#[test]
fn copy64_eop_readback_is_on_for_u3_only_and_the_player_wins() {
    assert_eq!(env_for(Game::U3, &[])["BB_COPY64_EOP_READBACK"], "1");
    assert!(!env_for(Game::U1, &[]).contains_key("BB_COPY64_EOP_READBACK"));
    assert!(!env_for(Game::U2, &[]).contains_key("BB_COPY64_EOP_READBACK"));
    let built = env_for(Game::U3, &[("BB_COPY64_EOP_READBACK", "0")]);
    assert_eq!(built["BB_COPY64_EOP_READBACK"], "0");
    let built = env_for(Game::U2, &[("BB_COPY64_EOP_READBACK", "1")]);
    assert_eq!(built["BB_COPY64_EOP_READBACK"], "1");
}

#[test]
fn u1_skips_the_collection_menu_unless_told_otherwise() {
    assert_eq!(env_for(Game::U1, &[])["BB_SKIP_COLLECTION_MENU"], "1");
    let built = env_for(Game::U1, &[("BB_SKIP_COLLECTION_MENU", "0")]);
    assert_eq!(built["BB_SKIP_COLLECTION_MENU"], "0");
    let built = env_for(Game::U1, &[("BB_U1_DIRECT", "1")]);
    assert!(!built.contains_key("BB_SKIP_COLLECTION_MENU"));
    assert!(!env_for(Game::U2, &[]).contains_key("BB_SKIP_COLLECTION_MENU"));
    assert!(!env_for(Game::U3, &[]).contains_key("BB_SKIP_COLLECTION_MENU"));
}

#[test]
fn game_res_sets_scene_and_movie_size_and_stale_derived_values_are_dropped() {
    let built = env_for(Game::U2, &[("BB_GAME_RES", "2560x1440")]);
    assert_eq!(built["BB_SCENE_SIZE"], "2560x1440");
    assert_eq!(built["BB_MOVIE_SIZE"], "2560x1440");
    assert_eq!(built["BB_DMEM_MB_USER"], built["BB_DMEM_MB"]);

    let built = env_for(
        Game::U2,
        &[
            ("BB_SCENE_SIZE", "1x1"),
            ("BB_RENDER_RES", "1x1"),
            ("BB_OUTPUT_RES", "1x1"),
        ],
    );
    for name in ["BB_SCENE_SIZE", "BB_RENDER_RES", "BB_OUTPUT_RES"] {
        assert!(!built.contains_key(name), "{name}");
    }

    // Handheld 720p mode (`BB_RENDER_720P=1`) without explicit `BB_GAME_RES` sets BB_SCENE_SIZE
    // so CameraMotion, Stereo 3D depth reprojection, and FSR match the patched 1280x720 scene.
    let deck_720p = env_for(Game::U2, &[("BB_RENDER_720P", "1")]);
    assert_eq!(deck_720p["BB_SCENE_SIZE"], "1280x720");
    assert!(!deck_720p.contains_key("BB_MOVIE_SIZE"));

    let deck_override = env_for(
        Game::U2,
        &[("BB_RENDER_720P", "1"), ("BB_GAME_RES", "1920x1080")],
    );
    assert!(!deck_override.contains_key("BB_SCENE_SIZE"));
}

#[test]
fn a_direct_memory_size_the_player_set_is_remembered() {
    let built = env_for(Game::U2, &[("BB_DMEM_MB", "8192")]);
    assert_eq!(built["BB_DMEM_MB_USER"], "8192");
    assert!(!env_for(Game::U2, &[]).contains_key("BB_DMEM_MB_USER"));
}

#[test]
fn u3_defaults_match_run_py() {
    let defaults = fix_defaults(&BTreeMap::new(), Game::U3);
    assert_eq!(defaults["BB_SCALAR_COPY64_SYNC"], "0");
    assert_eq!(defaults["BB_SCALAR_COPY64_DEFER"], "0");
    assert_eq!(defaults["BB_TINY_READBACK"], "0");
    assert_eq!(defaults["BB_TOGGLE2"], "0");
    assert!(!fix_defaults(&BTreeMap::new(), Game::U2).contains_key("BB_TOGGLE2"));
}

#[test]
fn settings_extra_preserves_u1_copy64_eop_readback_override() {
    let profile = uncharted_core::profile::by_id("desktop").unwrap();
    let mut settings = uncharted_core::run_env::Settings::default();
    settings
        .extra
        .insert("BB_COPY64_EOP_READBACK".into(), "1".into());
    settings
        .extra
        .insert("BB_COPY64_EOP_GATE".into(), "1".into());
    let built: BTreeMap<_, _> =
        uncharted_core::run_env::build_env(Game::U1, &settings, profile, &BTreeMap::new())
            .unwrap()
            .into_iter()
            .collect();
    assert_eq!(
        built.get("BB_COPY64_EOP_READBACK").map(String::as_str),
        Some("1")
    );
    assert_eq!(
        built.get("BB_COPY64_EOP_GATE").map(String::as_str),
        Some("1")
    );
}

#[test]
fn benchmark_seconds_validates_and_normalizes_launch_env() {
    assert!(!env(&[]).contains_key("BB_BENCHMARK"));

    for (raw, normalized) in [("1", "1"), ("90", "90"), ("090", "90"), ("86400", "86400")] {
        let built = env(&[("BB_BENCHMARK", raw)]);
        assert_eq!(
            built.get("BB_BENCHMARK").map(String::as_str),
            Some(normalized)
        );
        assert_eq!(
            uncharted_core::run_env::benchmark_seconds(raw).unwrap(),
            normalized.parse::<u32>().unwrap()
        );
    }

    for invalid in ["", "0", "-1", "1.5", "abc", "86401", "4294967296"] {
        let err = build_env(
            Game::U2,
            &Settings::default(),
            &PROFILE,
            &map(&[("BB_BENCHMARK", invalid)]),
        )
        .unwrap_err();
        assert_eq!(err.code(), "launch", "{invalid:?}");
    }
}

#[test]
fn launch_session_forwards_validated_benchmark_seconds_and_player_wins_over_settings() {
    let mut settings = Settings::default();
    settings.extra.insert("BB_BENCHMARK".into(), "30".into());
    let player_env = map(&[("BB_BENCHMARK", "90")]);
    let paths = uncharted_core::launch::Paths::in_data_dir(std::path::Path::new("data"));
    let session = uncharted_core::launch::Session {
        settings: &settings,
        profile: &PROFILE,
        player_env: &player_env,
        paths: &paths,
        os: Os::Linux,
    };
    let built: BTreeMap<_, _> = session.env(Game::U2).unwrap().into_iter().collect();
    assert_eq!(built["BB_BENCHMARK"], "90");
    assert_eq!(built["BB_EXE"], "big2-ps4_Shipping.elf");

    let invalid_env = map(&[("BB_BENCHMARK", "0")]);
    let invalid_session = uncharted_core::launch::Session {
        player_env: &invalid_env,
        ..session
    };
    assert_eq!(invalid_session.env(Game::U2).unwrap_err().code(), "launch");
}

#[test]
fn ultrawide_5k2k_settings_and_game_res_env() {
    let settings = Settings {
        resolution: Some("5120x2160".to_owned()),
        ..Settings::default()
    };
    let built: BTreeMap<_, _> = build_env(Game::U2, &settings, &PROFILE, &BTreeMap::new())
        .unwrap()
        .into_iter()
        .collect();
    assert_eq!(built["BB_RESOLUTION"], "5120x2160");

    let with_game_res = env_for(Game::U2, &[("BB_GAME_RES", "5120x2160")]);
    assert_eq!(with_game_res["BB_GAME_RES"], "5120x2160");
    assert_eq!(with_game_res["BB_SCENE_SIZE"], "5120x2160");
    assert_eq!(with_game_res["BB_MOVIE_SIZE"], "5120x2160");
    assert_eq!(with_game_res["BB_GAME_RT_MB"], "1344");
    assert_eq!(with_game_res["BB_GAME_RT2_MB"], "704");
    assert_eq!(with_game_res["BB_GAME_MOVIE_MB"], "16");
    assert_eq!(with_game_res["BB_DMEM_MB"], "7104");
    assert_eq!(with_game_res["BB_DMEM_MB_USER"], "7104");
}

#[test]
fn stereo_mode_propagates_for_all_three_games_and_omits_off_or_empty() {
    for mode in [
        "sbs",
        "full-sbs",
        "xreal-auto",
        "tb",
        "anaglyph",
        "passthrough",
        "side-by-side",
        "top-bottom",
    ] {
        let settings = Settings {
            extra: map(&[("BB_STEREO_MODE", mode)]),
            ..Settings::default()
        };
        for game in [Game::U1, Game::U2, Game::U3] {
            let built: BTreeMap<_, _> = build_env(game, &settings, &PROFILE, &BTreeMap::new())
                .unwrap()
                .into_iter()
                .collect();
            assert_eq!(
                built.get("BB_STEREO_MODE").map(String::as_str),
                Some(mode),
                "{game:?} settings.extra mode={mode:?}"
            );

            let from_player = env_for(game, &[("BB_STEREO_MODE", mode)]);
            assert_eq!(
                from_player.get("BB_STEREO_MODE").map(String::as_str),
                Some(mode),
                "{game:?} player_env mode={mode:?}"
            );
        }
    }

    for disabled in ["off", "OFF", "", "   "] {
        let settings = Settings {
            extra: map(&[("BB_STEREO_MODE", disabled)]),
            ..Settings::default()
        };
        for game in [Game::U1, Game::U2, Game::U3] {
            let built: BTreeMap<_, _> = build_env(game, &settings, &PROFILE, &BTreeMap::new())
                .unwrap()
                .into_iter()
                .collect();
            assert!(
                !built.contains_key("BB_STEREO_MODE"),
                "{game:?} should omit settings.extra BB_STEREO_MODE={disabled:?}"
            );

            let from_player = env_for(game, &[("BB_STEREO_MODE", disabled)]);
            assert!(
                !from_player.contains_key("BB_STEREO_MODE"),
                "{game:?} should omit player_env BB_STEREO_MODE={disabled:?}"
            );
        }
    }

    // Explicit player_env="off" overrides an active launcher setting and omits BB_STEREO_MODE.
    let active_settings = Settings {
        extra: map(&[("BB_STEREO_MODE", "full-sbs")]),
        ..Settings::default()
    };
    for game in [Game::U1, Game::U2, Game::U3] {
        let overridden: BTreeMap<_, _> = build_env(
            game,
            &active_settings,
            &PROFILE,
            &map(&[("BB_STEREO_MODE", "off")]),
        )
        .unwrap()
        .into_iter()
        .collect();
        assert!(!overridden.contains_key("BB_STEREO_MODE"), "{game:?}");
    }
}

#[test]
fn benchmark_enables_offline_npid_by_default_unless_explicitly_set() {
    assert!(!env(&[]).contains_key("BB_OFFLINE_NPID"));

    let built = env(&[("BB_BENCHMARK", "30")]);
    assert_eq!(built.get("BB_BENCHMARK").map(String::as_str), Some("30"));
    assert_eq!(built.get("BB_OFFLINE_NPID").map(String::as_str), Some("1"));

    let player_off = env(&[("BB_BENCHMARK", "30"), ("BB_OFFLINE_NPID", "0")]);
    assert_eq!(
        player_off.get("BB_OFFLINE_NPID").map(String::as_str),
        Some("0")
    );

    let mut settings = Settings::default();
    settings.extra.insert("BB_OFFLINE_NPID".into(), "0".into());
    let from_settings: BTreeMap<_, _> = build_env(
        Game::U2,
        &settings,
        &PROFILE,
        &map(&[("BB_BENCHMARK", "30")]),
    )
    .unwrap()
    .into_iter()
    .collect();
    assert_eq!(
        from_settings.get("BB_OFFLINE_NPID").map(String::as_str),
        Some("0")
    );
}
