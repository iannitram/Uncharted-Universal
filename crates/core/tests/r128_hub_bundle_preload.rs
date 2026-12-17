//! Teaching guide — What it does: End-to-end tests for R1.28 hub bundle publishing, fleet updates, and portable shader preload (#856, #857, #905).
//! How it fits: Run by cargo test -p uncharted_core --all-features; coordinates with core::setup, core::bundle, core::fleet, and core::shader_preload.
//! What to read next: crates/core/src/setup.rs and crates/core/src/shader_preload.rs.
//!
//! Integration tests for R1.28 (#856, #857, #905):
//! - `setup::publish_hub_bundles_for_hub` writes `bundle.txt` with `shaders/` as `Kind::ShaderTranslation`
//! - `setup::record_local_fleet` writes `<config>/fleet.txt` readable by `fleet::read_records`
//! - `launch::Session::env` sets `BB_SHADER_PRELOAD_DIR` when `shaders/preload.manifest` exists

use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use uncharted_core::bundle::{self, Kind, SHADER_DIR};
use uncharted_core::fleet;
use uncharted_core::games::Game;
use uncharted_core::launch::{Paths, Session};
use uncharted_core::platform::{AppDirs, Os};
use uncharted_core::prepare::{MANIFEST_FILE, SHADER_PRELOAD_FILE};
use uncharted_core::profile::DeviceProfile;
use uncharted_core::recipe::Hub;
use uncharted_core::run_env::Settings;
use uncharted_core::setup;
use uncharted_core::shader_preload::{
    CacheKey, PreloadManifest, ENV_SHADER_PRELOAD_DIR, MANIFEST_VERSION,
};

const BUNDLE_TEXT: &str = "bundle.txt";

struct TempDir(PathBuf);
impl TempDir {
    fn new(tag: &str) -> Self {
        static SEQ: AtomicU64 = AtomicU64::new(0);
        let n = SEQ.fetch_add(1, Ordering::Relaxed);
        let p = std::env::temp_dir().join(format!("uu-r128-{tag}-{}-{n}", std::process::id()));
        let _ = fs::remove_dir_all(&p);
        fs::create_dir_all(&p).unwrap();
        Self(p)
    }
}
impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const PROFILE: DeviceProfile = DeviceProfile {
    id: "test",
    name: "Test",
    hardware: "synthetic",
    os: Os::Linux,
    env: &[],
    frame_rates: &[30, 60],
    power: "",
};

#[test]
fn publish_hub_bundles_and_record_fleet_include_shader_translations() {
    let dir = TempDir::new("publish");
    let dirs = AppDirs {
        config: dir.0.join("config"),
        data: dir.0.join("data"),
    };

    // Create a minimal prepared U2 install with a portable shader preload manifest.
    let u2 = dirs.install("u2");
    fs::create_dir_all(u2.join(SHADER_DIR)).unwrap();
    fs::write(u2.join(MANIFEST_FILE), r#"{"game":"u2","files":[]}"#).unwrap();
    let manifest = PreloadManifest::new(CacheKey::portable(Game::U2, "01.00", MANIFEST_VERSION, 0));
    fs::write(
        u2.join(SHADER_PRELOAD_FILE),
        manifest.to_json_string().unwrap(),
    )
    .unwrap();

    // Publish bundles for every target served by StrixHalo (Linux, Android).
    let published = setup::publish_hub_bundles_for_hub(&dirs, Hub::StrixHalo, 3);
    assert_eq!(published.len(), 2);
    for (target, res) in &published {
        let b = res.as_ref().expect("bundle should publish");
        assert_eq!(b.target, *target);
        assert_eq!(b.patch_level, 3);
        let shader_file = b
            .files
            .iter()
            .find(|f| f.kind == Kind::ShaderTranslation)
            .expect("bundle must carry shader translation manifest");
        assert!(shader_file.path.starts_with("shaders/"));
        let short_id: String = b.build_id.chars().take(12).collect();
        let bundle_txt = setup::builds_dir(&dirs)
            .join(format!("{}-{short_id}", target.key()))
            .join(BUNDLE_TEXT);
        assert!(bundle_txt.is_file());
        let parsed = bundle::from_text(&fs::read_to_string(&bundle_txt).unwrap()).unwrap();
        assert_eq!(parsed.build_id, b.build_id);
    }

    // Record local device into fleet.txt and read it back.
    let linux_id = &published[0].1.as_ref().unwrap().build_id;
    let records = setup::record_local_fleet(&dirs, "strix-halo", Os::Linux, linux_id, 3).unwrap();
    assert_eq!(records.len(), 1);
    assert_eq!(records[0].device, "strix-halo");
    assert_eq!(records[0].build_id, *linux_id);
    let read_back = fleet::read_records(&dirs.config.join(setup::FLEET_FILE)).unwrap();
    assert_eq!(read_back, records);
}

#[test]
fn launch_session_sets_bb_shader_preload_dir_when_manifest_exists() {
    let dir = TempDir::new("launch");
    let paths = Paths::in_data_dir(&dir.0);
    let shaders_dir = paths.game_out_dir(Game::U2).join(SHADER_DIR);
    fs::create_dir_all(&shaders_dir).unwrap();
    let manifest = PreloadManifest::new(CacheKey::portable(Game::U2, "01.00", MANIFEST_VERSION, 0));
    fs::write(
        shaders_dir.join(uncharted_core::shader_preload::SHADER_PRELOAD_FILENAME),
        manifest.to_json_string().unwrap(),
    )
    .unwrap();

    let session = Session {
        settings: &Settings::default(),
        profile: &PROFILE,
        player_env: &BTreeMap::new(),
        paths: &paths,
        os: Os::Linux,
    };
    let built: BTreeMap<_, _> = session.env(Game::U2).unwrap().into_iter().collect();
    assert_eq!(
        built.get(ENV_SHADER_PRELOAD_DIR).map(String::as_str),
        Some(shaders_dir.to_string_lossy().as_ref())
    );

    // Player override wins.
    let mut override_env = BTreeMap::new();
    override_env.insert(ENV_SHADER_PRELOAD_DIR.to_owned(), "/custom/shaders".into());
    let custom_session = Session {
        player_env: &override_env,
        ..session
    };
    let built_custom: BTreeMap<_, _> = custom_session.env(Game::U2).unwrap().into_iter().collect();
    assert_eq!(
        built_custom.get(ENV_SHADER_PRELOAD_DIR).map(String::as_str),
        Some("/custom/shaders")
    );
}
