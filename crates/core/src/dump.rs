//! Teaching guide — What it does: The early check on the player's dump, before any prepare (SPEC.md M11; issue #172 folds in): folder layout, whether...
//! How it fits: Called by app/src/firstrun.rs, app/src/firstrun/tests.rs; coordinates with error, games::Game.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! The early check on the player's dump, before any prepare (SPEC.md M11; issue #172 folds in):
//! folder layout, whether it is decrypted, which games and revisions it holds. Only file names,
//! `param.sfo`, `.pkg` headers (`pkg::analyse_path`), and each executable's header (a SELF's
//! entry table) are read; nothing is copied, uploaded or logged (M9). Replaces the checks
//! scattered through `run.py` (`locate`, `find_executable`) and `launcher/` start-up code.

use crate::error::{Error, Result};
use crate::games::Game;
use crate::pkg;
use crate::sfo::{self, TITLE_ID};
use std::fs::{self, File};
use std::io::Read;
use std::path::{Path, PathBuf};

/// One game found in a dump folder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FoundGame {
    pub game: Game,
    /// The folder holding that game's executable (a collection dump has all three in one folder;
    /// a game dumped on its own has its own: `BB_GAME_DIR_U1` .. `_U3` in `run.py`).
    pub folder: PathBuf,
    /// `APP_VER` (or `VERSION` fallback) from `sce_sys/param.sfo`, if readable.
    pub app_ver: Option<String>,
}

/// First four bytes of a PS4 SELF container (an executable that is not a plain ELF).
const PS4_SELF_MAGIC: [u8; 4] = [0x4f, 0x15, 0x3d, 0x1d];

/// SELF entry flag: the entry holds a segment (`prepare::load_image` skips entries without it).
const SELF_ENTRY_SEGMENT: u64 = 0x800;
/// SELF entry flags: encrypted (0x2) or compressed (0x8), which `prepare::load_image` refuses.
const SELF_ENTRY_ENCRYPTED_OR_COMPRESSED: u64 = 0x2 | 0x8;

/// After the 4-byte magic, read a SELF's entry table (count at offset 24, 32-byte entries from
/// offset 32) and say whether no segment entry is encrypted or compressed. A table cut short
/// counts as not plain.
fn self_is_plain(file: &mut File) -> bool {
    let mut head = [0; 28];
    if file.read_exact(&mut head).is_err() {
        return false;
    }
    // `head` starts at file offset 4, so the u16 entry count at offset 24 is head[20..22].
    let count = u16::from_le_bytes([head[20], head[21]]) as usize;
    let mut table = vec![0; count * 32];
    if file.read_exact(&mut table).is_err() {
        return false;
    }
    table.as_chunks::<32>().0.iter().all(|entry| {
        let flags = u64::from_le_bytes(entry[..8].try_into().expect("eight byte range"));
        flags & SELF_ENTRY_SEGMENT == 0 || flags & SELF_ENTRY_ENCRYPTED_OR_COMPRESSED == 0
    })
}

/// What `check` found.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DumpReport {
    /// `TITLE_ID` from `param.sfo` ("CUSA02320"), if readable.
    pub title_id: Option<String>,
    pub games: Vec<FoundGame>,
    /// False when an executable is still an encrypted container (a `.pkg` from PSN, or an
    /// encrypted SELF) instead of a decrypted dump.
    pub decrypted: bool,
    /// Plain sentences for the first-run page, in order; empty when all is well.
    pub problems: Vec<String>,
}

fn cusa_from_content_id(content_id: &str) -> Option<String> {
    let bytes = content_id.as_bytes();
    for window in bytes.windows(9) {
        if window.starts_with(b"CUSA") && window[4..].iter().all(u8::is_ascii_digit) {
            return std::str::from_utf8(window).ok().map(str::to_owned);
        }
    }
    None
}

fn looks_like_pkg_file(path: &Path) -> bool {
    if path
        .extension()
        .and_then(|ext| ext.to_str())
        .is_some_and(|ext| ext.eq_ignore_ascii_case("pkg"))
    {
        return true;
    }
    let Ok(mut file) = File::open(path) else {
        return false;
    };
    let mut head = [0u8; 4];
    file.read_exact(&mut head).is_ok() && head == pkg::MAGIC
}

fn pkg_files_in_dir(folder: &Path) -> Vec<PathBuf> {
    let Ok(entries) = fs::read_dir(folder) else {
        return Vec::new();
    };
    let mut found: Vec<PathBuf> = entries
        .filter_map(|entry| entry.ok().map(|e| e.path()))
        .filter(|path| path.is_file() && looks_like_pkg_file(path))
        .collect();
    found.sort();
    found
}

fn inspect_pkg_files(paths: &[PathBuf]) -> DumpReport {
    let mut title_id = None;
    let mut problems = Vec::new();
    for path in paths {
        let name = path
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_else(|| path.display().to_string());
        match pkg::analyse_path(path) {
            Ok(info) => {
                if title_id.is_none() {
                    title_id = cusa_from_content_id(&info.header.content_id);
                }
                let encrypted_entries = info
                    .entries
                    .iter()
                    .filter(|e| {
                        e.id >= pkg::STRUCTURAL_ID_MAX && e.flags & pkg::FLAG_ENCRYPTED != 0
                    })
                    .count();
                let cid = if info.header.content_id.is_empty() {
                    String::new()
                } else {
                    format!(" ({})", info.header.content_id)
                };
                if info.header.drm_type != 0 || encrypted_entries > 0 {
                    problems.push(format!(
                        "{name}{cid} is an unextracted, encrypted PS4 .pkg container; install and dump the decrypted game folder from your console instead."
                    ));
                } else {
                    problems.push(format!(
                        "{name}{cid} is an unextracted PS4 .pkg container ({} entries); unpack it into a game dump folder before preparing.",
                        info.header.entry_count
                    ));
                }
            }
            Err(Error::Pkg(reason)) => {
                problems.push(format!(
                    "{name} is an unusable PS4 .pkg container: {reason}."
                ));
            }
            Err(err) => {
                problems.push(format!("{name} could not be inspected as a .pkg: {err}"));
            }
        }
    }
    DumpReport {
        title_id,
        games: Vec::new(),
        decrypted: false,
        problems,
    }
}

fn is_standalone_cusa_id(title_id: &str) -> bool {
    title_id.len() == 9
        && title_id.starts_with("CUSA")
        && title_id[4..].bytes().all(|b| b.is_ascii_digit())
        && title_id != "CUSA00000"
}

fn game_data_folder(game: Game) -> &'static str {
    match game {
        Game::U1 => "u1data",
        Game::U2 => "u2data",
        Game::U3 => "u3data",
    }
}

fn check_executable(
    folder: &Path,
    exe_name: &str,
    decrypted: &mut bool,
    problems: &mut Vec<String>,
) -> Result<bool> {
    let path = folder.join(exe_name);
    if !path.is_file() {
        problems.push(format!("The dump is missing {exe_name}."));
        return Ok(false);
    }
    let mut header = [0; 4];
    let mut file = File::open(&path)?;
    let count = file.read(&mut header)?;
    if count == 4 && header == PS4_SELF_MAGIC {
        // A fake-signed SELF (fSELF) stores every segment plain, and `prepare::load_image`
        // reads it like an ELF; only a SELF with an encrypted or compressed segment fails.
        if !self_is_plain(&mut file) {
            *decrypted = false;
            problems.push(format!(
                "{exe_name} is still an encrypted PS4 SELF; use a decrypted ELF dump."
            ));
        }
    } else if count != 4 || &header != b"\x7fELF" {
        *decrypted = false;
        problems.push(format!("{exe_name} is not a decrypted ELF."));
    }
    Ok(true)
}

/// Check a dump folder (or an unextracted `.pkg` file). Every problem, even a folder that is no
/// dump at all (no executable of any game, or an unextracted `.pkg`), is one plain sentence in
/// `problems`. A revision the port does not support is listed in `problems` and left to
/// `games::check_revision` to refuse at prepare.
pub fn check(folder: &Path) -> Result<DumpReport> {
    if folder.is_file() {
        if looks_like_pkg_file(folder) {
            return Ok(inspect_pkg_files(&[folder.to_path_buf()]));
        }
        return Err(Error::BadDump(
            "The dump is missing sce_sys/param.sfo.".into(),
        ));
    }

    // A dump's collection family must be known before inspecting executable files. When
    // `sce_sys/param.sfo` is missing, inspect any unextracted `.pkg` files in the folder via
    // `pkg::analyse_path` first so the user gets an actionable `.pkg` diagnostic (#868).
    let param = folder.join("sce_sys").join("param.sfo");
    let data = match fs::read(&param) {
        Ok(bytes) => bytes,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            let pkgs = pkg_files_in_dir(folder);
            if !pkgs.is_empty() {
                return Ok(inspect_pkg_files(&pkgs));
            }
            return Err(Error::BadDump(
                "The dump is missing sce_sys/param.sfo.".into(),
            ));
        }
        Err(_) => {
            return Err(Error::BadDump(
                "sce_sys/param.sfo is damaged or unreadable.".into(),
            ))
        }
    };
    let values = sfo::parse(&data)
        .map_err(|_| Error::BadDump("sce_sys/param.sfo is damaged or unreadable.".into()))?;
    let title_id = sfo::text(&values, TITLE_ID)
        .ok_or_else(|| Error::BadDump("param.sfo is missing the CUSA title ID.".into()))?
        .to_owned();

    let is_collection_id = crate::games::title_region(&title_id).is_ok();
    let present_data: Vec<Game> = Game::ALL
        .into_iter()
        .filter(|&game| folder.join(game_data_folder(game)).is_dir())
        .collect();

    // Determine whether this folder is a single-game standalone/split dump or a full collection
    // dump, aligning with `prepare::locate` / `prepare::executable_in` (#868).
    let single_game: Option<(Game, String)> = if !is_collection_id {
        if is_standalone_cusa_id(&title_id) && present_data.len() == 1 {
            let game = present_data[0];
            let exe = crate::prepare::executable_in(folder, game);
            Some((game, exe))
        } else {
            return Err(Error::BadDump(
                "param.sfo has an unrecognized CUSA title ID.".into(),
            ));
        }
    } else if present_data.len() == 1 {
        let game = present_data[0];
        let own_exe = game.executable();
        let has_only_own_exe = folder.join(own_exe).is_file()
            && Game::ALL
                .into_iter()
                .filter(|&other| other != game)
                .all(|other| !folder.join(other.executable()).is_file());
        has_only_own_exe.then(|| (game, own_exe.to_owned()))
    } else {
        None
    };

    let app_ver = sfo::app_version(&values).map(str::to_owned);

    let mut problems = Vec::new();
    let mut games = Vec::new();
    let mut decrypted = true;

    if let Some((game, exe_name)) = &single_game {
        if check_executable(folder, exe_name, &mut decrypted, &mut problems)? {
            games.push(FoundGame {
                game: *game,
                folder: folder.to_path_buf(),
                app_ver: None,
            });
        }
    } else {
        for game in Game::ALL {
            if check_executable(folder, game.executable(), &mut decrypted, &mut problems)? {
                games.push(FoundGame {
                    game,
                    folder: folder.to_path_buf(),
                    app_ver: None,
                });
            }
        }
    }

    if games.is_empty() {
        let pkgs = pkg_files_in_dir(folder);
        if !pkgs.is_empty() {
            let pkg_report = inspect_pkg_files(&pkgs);
            decrypted = false;
            problems.extend(pkg_report.problems);
        }
    }

    if let Some(ver) = app_ver.as_deref() {
        if !Game::ALL
            .into_iter()
            .any(|game| crate::games::check_revision(game, ver).is_ok())
        {
            if ver == "01.02" || ver == "1.02" {
                problems.push(
                    "This dump is version 1.02; the port expects version 01.00 and does not support the merged update."
                        .into(),
                );
            } else {
                let expected = crate::games::supported(Game::U1).join(", ");
                problems.push(format!(
                    "This dump is version {ver}; the port expects version {expected}."
                ));
            }
        }
    } else {
        problems.push("param.sfo is missing APP_VER and VERSION.".into());
    }

    if let Some((game, _)) = single_game {
        for name in ["sce_sys", game_data_folder(game)] {
            if !folder.join(name).is_dir() {
                problems.push(format!("The dump is missing the {name} folder."));
            }
        }
    } else {
        for name in ["sce_sys", "u1data", "u2data", "u3data"] {
            if !folder.join(name).is_dir() {
                problems.push(format!("The dump is missing the {name} folder."));
            }
        }
    }

    for found in &mut games {
        found.app_ver = app_ver.clone();
    }
    Ok(DumpReport {
        title_id: Some(title_id),
        decrypted,
        games,
        problems,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    static NEXT_TEMP_DIR: AtomicU64 = AtomicU64::new(0);

    struct TempDir(PathBuf);
    impl TempDir {
        fn new(label: &str) -> Self {
            let nonce = NEXT_TEMP_DIR.fetch_add(1, Ordering::Relaxed);
            let path = std::env::temp_dir()
                .join(format!("uu-dump-{}-{label}-{nonce}", std::process::id()));
            fs::create_dir_all(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn put_sfo(dir: &Path, version: &str) {
        put_sfo_with_title(dir, "CUSA02320", version);
    }

    fn put_sfo_pairs(dir: &Path, pairs: &[(&str, &str)]) {
        let mut keys = Vec::new();
        let mut vals = Vec::new();
        let mut entries = Vec::new();
        for (key, value) in pairs {
            let ko = keys.len() as u16;
            keys.extend_from_slice(key.as_bytes());
            keys.push(0);
            let vo = vals.len() as u32;
            vals.extend_from_slice(value.as_bytes());
            vals.push(0);
            entries.extend_from_slice(&ko.to_le_bytes());
            entries.extend_from_slice(&0x0204u16.to_le_bytes());
            entries.extend_from_slice(&((value.len() + 1) as u32).to_le_bytes());
            entries.extend_from_slice(&((value.len() + 1) as u32).to_le_bytes());
            entries.extend_from_slice(&vo.to_le_bytes());
        }
        let key_base = 20 + entries.len();
        let value_base = key_base + keys.len();
        let mut data = Vec::new();
        data.extend_from_slice(b"\0PSF");
        data.extend_from_slice(&0x00000101u32.to_le_bytes());
        data.extend_from_slice(&(key_base as u32).to_le_bytes());
        data.extend_from_slice(&(value_base as u32).to_le_bytes());
        data.extend_from_slice(&(pairs.len() as u32).to_le_bytes());
        data.extend(entries);
        data.extend(keys);
        data.extend(vals);
        fs::create_dir_all(dir.join("sce_sys")).unwrap();
        fs::write(dir.join("sce_sys/param.sfo"), data).unwrap();
    }

    fn put_sfo_with_title(dir: &Path, title_id: &str, version: &str) {
        put_sfo_pairs(dir, &[("TITLE_ID", title_id), ("APP_VER", version)]);
    }

    fn synthetic_pkg(
        content_id: &str,
        drm_type: u32,
        content_type: u32,
        entry_flags: u32,
    ) -> Vec<u8> {
        let mut blob = vec![0u8; 0x1040];
        blob[..4].copy_from_slice(b"\x7fCNT");
        blob[0x10..0x14].copy_from_slice(&1u32.to_be_bytes()); // entry_count = 1
        blob[0x18..0x1c].copy_from_slice(&0x1000u32.to_be_bytes()); // table_offset = 0x1000
        let cid = content_id.as_bytes();
        let n = cid.len().min(0x23);
        blob[0x40..0x40 + n].copy_from_slice(&cid[..n]);
        blob[0x70..0x74].copy_from_slice(&drm_type.to_be_bytes());
        blob[0x74..0x78].copy_from_slice(&content_type.to_be_bytes());
        // Single 32-byte entry at 0x1000..0x1020 pointing to 0x1020..0x1030
        blob[0x1000..0x1004].copy_from_slice(&0x1001u32.to_be_bytes());
        blob[0x1008..0x100c].copy_from_slice(&entry_flags.to_be_bytes());
        blob[0x1010..0x1014].copy_from_slice(&0x1020u32.to_be_bytes());
        blob[0x1014..0x1018].copy_from_slice(&16u32.to_be_bytes());
        blob
    }

    /// A SELF header with one 32-byte entry per flag value (count at offset 24, table at 32).
    fn tiny_self(entry_flags: &[u64]) -> Vec<u8> {
        let mut data = PS4_SELF_MAGIC.to_vec();
        data.resize(24, 0);
        data.extend_from_slice(&(entry_flags.len() as u16).to_le_bytes());
        data.resize(32, 0);
        for flags in entry_flags {
            data.extend_from_slice(&flags.to_le_bytes());
            data.extend_from_slice(&[0; 24]);
        }
        data
    }

    fn good(label: &str, version: &str) -> TempDir {
        let dir = TempDir::new(label);
        fs::create_dir(dir.0.join("sce_sys")).unwrap();
        for name in ["u1data", "u2data", "u3data"] {
            fs::create_dir(dir.0.join(name)).unwrap();
        }
        for game in Game::ALL {
            fs::write(dir.0.join(game.executable()), b"\x7fELF\x02fake header").unwrap();
        }
        put_sfo(&dir.0, version);
        dir
    }

    #[test]
    fn accepts_a_complete_decrypted_dump() {
        let dir = good("good", "01.00");
        let report = check(&dir.0).unwrap();
        assert!(report.problems.is_empty(), "{:?}", report.problems);
        assert!(report.decrypted);
        assert_eq!(report.title_id.as_deref(), Some("CUSA02320"));
        assert_eq!(report.games.len(), 3);
    }

    #[test]
    fn every_revision_the_gate_accepts_passes_the_version_check() {
        // The dump check and `games::check_revision` give one answer (#636).
        for game in Game::ALL {
            for version in crate::games::supported(game) {
                let dir = good("gate-version", version);
                let report = check(&dir.0).unwrap();
                assert!(
                    !report.problems.iter().any(|p| p.contains("version")),
                    "{} {version}: {:?}",
                    game.key(),
                    report.problems
                );
                assert_eq!(crate::games::check_revision(game, version), Ok(()));
            }
        }
    }

    #[test]
    fn identifies_self_version_missing_data_and_wrong_folder() {
        let self_dir = good("self", "01.00");
        fs::write(
            self_dir.0.join("eboot.bin"),
            [&PS4_SELF_MAGIC[..], b"encrypted"].concat(),
        )
        .unwrap();
        assert!(check(&self_dir.0)
            .unwrap()
            .problems
            .iter()
            .any(|p| p.contains("encrypted PS4 SELF")));

        let fself_dir = good("fself", "01.00");
        for game in Game::ALL {
            fs::write(
                fself_dir.0.join(game.executable()),
                tiny_self(&[0x800, 0x801, 0x0]),
            )
            .unwrap();
        }
        let report = check(&fself_dir.0).unwrap();
        assert!(report.problems.is_empty(), "{:?}", report.problems);
        assert!(report.decrypted);

        for (label, flags) in [("enc", 0x802u64), ("cmp", 0x808u64)] {
            let dir = good(label, "01.00");
            fs::write(dir.0.join("eboot.bin"), tiny_self(&[0x800, flags])).unwrap();
            let report = check(&dir.0).unwrap();
            assert!(!report.decrypted, "{label}");
            assert_eq!(
                report.problems,
                ["eboot.bin is still an encrypted PS4 SELF; use a decrypted ELF dump."],
                "{label}"
            );
        }

        let cut = good("cut", "01.00");
        let mut short = tiny_self(&[0x800, 0x800]);
        short.truncate(32 + 40);
        fs::write(cut.0.join("eboot.bin"), short).unwrap();
        assert!(!check(&cut.0).unwrap().decrypted);

        let version_dir = good("version", "01.02");
        assert!(check(&version_dir.0)
            .unwrap()
            .problems
            .iter()
            .any(|p| p.contains("version 1.02")));

        let missing = good("missing", "01.00");
        fs::remove_dir_all(missing.0.join("u3data")).unwrap();
        assert!(check(&missing.0)
            .unwrap()
            .problems
            .iter()
            .any(|p| p == "The dump is missing the u3data folder."));

        let wrong = TempDir::new("wrong");
        fs::create_dir(wrong.0.join("sce_sys")).unwrap();
        for name in ["u1data", "u2data", "u3data"] {
            fs::create_dir(wrong.0.join(name)).unwrap();
        }
        put_sfo(&wrong.0, "01.00");
        let report = check(&wrong.0).unwrap();
        assert!(report
            .problems
            .iter()
            .any(|p| p == "The dump is missing eboot.bin."));
    }

    #[test]
    fn refuses_missing_unreadable_and_unknown_title_metadata_before_reporting() {
        let missing = good("missing-sfo", "01.00");
        fs::remove_file(missing.0.join("sce_sys/param.sfo")).unwrap();
        assert_eq!(
            check(&missing.0),
            Err(crate::error::Error::BadDump(
                "The dump is missing sce_sys/param.sfo.".into()
            ))
        );

        let unreadable = good("unreadable-sfo", "01.00");
        fs::write(unreadable.0.join("sce_sys/param.sfo"), b"not an SFO").unwrap();
        assert_eq!(
            check(&unreadable.0),
            Err(crate::error::Error::BadDump(
                "sce_sys/param.sfo is damaged or unreadable.".into()
            ))
        );

        let unknown = good("unknown-title", "01.00");
        put_sfo_with_title(&unknown.0, "CUSA00000", "01.00");
        assert_eq!(
            check(&unknown.0),
            Err(crate::error::Error::BadDump(
                "param.sfo has an unrecognized CUSA title ID.".into()
            ))
        );
    }

    #[test]
    fn revision_check_matches_prepare_gate_and_version_fallback() {
        let short_ver = good("short-ver", "1.00");
        assert!(
            !check(&short_ver.0).unwrap().problems.is_empty(),
            "1.00 must record a revision problem"
        );

        let ver_only = good("ver-only", "01.00");
        let pairs = [("TITLE_ID", "CUSA02320"), ("VERSION", "01.00")];
        let (mut keys, mut vals, mut entries) = (Vec::new(), Vec::new(), Vec::new());
        for (k, v) in pairs {
            let (ko, vo) = (keys.len() as u16, vals.len() as u32);
            keys.extend_from_slice(k.as_bytes());
            keys.push(0);
            vals.extend_from_slice(v.as_bytes());
            vals.push(0);
            let len = (v.len() + 1) as u32;
            entries.extend_from_slice(&ko.to_le_bytes());
            entries.extend_from_slice(&0x0204u16.to_le_bytes());
            entries.extend_from_slice(&len.to_le_bytes());
            entries.extend_from_slice(&len.to_le_bytes());
            entries.extend_from_slice(&vo.to_le_bytes());
        }
        let kb = (20 + entries.len()) as u32;
        let vb = kb + keys.len() as u32;
        let mut sfo_bytes = b"\0PSF\x01\x01\0\0".to_vec();
        for n in [kb, vb, pairs.len() as u32] {
            sfo_bytes.extend_from_slice(&n.to_le_bytes());
        }
        sfo_bytes.extend(entries);
        sfo_bytes.extend(keys);
        sfo_bytes.extend(vals);
        fs::write(ver_only.0.join("sce_sys/param.sfo"), sfo_bytes).unwrap();
        let report = check(&ver_only.0).unwrap();
        assert!(report.problems.is_empty(), "{:?}", report.problems);
        assert_eq!(report.games[0].app_ver.as_deref(), Some("01.00"));
    }

    #[test]
    fn reports_actionable_pkg_diagnostics_for_pkg_file_and_pkg_folder() {
        let dir = TempDir::new("pkg-diag");
        let pkg_file = dir.0.join("UP9000-CUSA02320_00-UNCHARTEDTRILOGY.pkg");
        fs::write(
            &pkg_file,
            synthetic_pkg(
                "UP9000-CUSA02320_00-UNCHARTEDTRILOGY",
                0x0F,
                0x01,
                0x8000_0000,
            ),
        )
        .unwrap();

        // Checking the .pkg file directly inspects its header via pkg::analyse.
        let file_report = check(&pkg_file).expect("expected actionable DumpReport for .pkg file");
        assert!(!file_report.decrypted);
        assert!(file_report.games.is_empty());
        assert_eq!(file_report.title_id.as_deref(), Some("CUSA02320"));
        assert!(
            file_report
                .problems
                .iter()
                .any(|p| p.contains(".pkg") && p.contains("UP9000-CUSA02320_00-UNCHARTEDTRILOGY")),
            "expected .pkg diagnostic with content_id, got: {:?}",
            file_report.problems
        );

        // Checking a folder holding unextracted .pkg files inspects them instead of generic missing param.sfo.
        let folder_report =
            check(&dir.0).expect("expected actionable DumpReport for .pkg-only folder");
        assert!(!folder_report.decrypted);
        assert_eq!(folder_report.title_id.as_deref(), Some("CUSA02320"));
        assert!(
            folder_report
                .problems
                .iter()
                .any(|p| p.contains(".pkg") && p.contains("encrypted")),
            "expected encrypted .pkg diagnostic, got: {:?}",
            folder_report.problems
        );

        // Delta patch .pkg reports pkg::analyse's delta patch diagnostic.
        let delta_dir = TempDir::new("pkg-delta");
        let delta_pkg = delta_dir.0.join("patch.pkg");
        fs::write(
            &delta_pkg,
            synthetic_pkg("EP9000-CUSA02344_00-UNCHARTEDTRILOGY", 0x0, 0x1E, 0),
        )
        .unwrap();
        let delta_report = check(&delta_pkg).expect("expected DumpReport for delta .pkg");
        assert!(!delta_report.decrypted);
        assert!(
            delta_report
                .problems
                .iter()
                .any(|p| p.contains("delta patch")),
            "expected delta patch diagnostic, got: {:?}",
            delta_report.problems
        );
    }

    #[test]
    fn aligns_version_fallback_and_single_game_dumps_with_prepare() {
        // 1. VERSION fallback when APP_VER is absent or empty, plus Asian CUSA01399 collection ID.
        let ver_only = TempDir::new("version-fallback");
        for name in ["u1data", "u2data", "u3data"] {
            fs::create_dir(ver_only.0.join(name)).unwrap();
        }
        for game in Game::ALL {
            fs::write(
                ver_only.0.join(game.executable()),
                b"\x7fELF\x02fake header",
            )
            .unwrap();
        }
        put_sfo_pairs(
            &ver_only.0,
            &[
                ("TITLE_ID", "CUSA01399"),
                ("APP_VER", ""),
                ("VERSION", "01.00"),
            ],
        );
        let ver_report = check(&ver_only.0).unwrap();
        assert!(ver_report.problems.is_empty(), "{:?}", ver_report.problems);
        assert_eq!(ver_report.title_id.as_deref(), Some("CUSA01399"));
        assert_eq!(ver_report.games[0].app_ver.as_deref(), Some("01.00"));

        // Unpadded "1.00" is refused by games::check_revision and must be flagged by dump::check too.
        let short_ver = good("short-1-00", "1.00");
        let short_report = check(&short_ver.0).unwrap();
        assert!(
            short_report.problems.iter().any(|p| p.contains("version")),
            "expected 1.00 to be flagged like games::check_revision, got: {:?}",
            short_report.problems
        );

        // 2. Split single-game dump from the collection (U2 only: big2-ps4_Shipping.elf + u2data).
        let split_u2 = TempDir::new("split-u2");
        fs::create_dir_all(split_u2.0.join("u2data")).unwrap();
        fs::write(
            split_u2.0.join(Game::U2.executable()),
            b"\x7fELF\x02fake header",
        )
        .unwrap();
        put_sfo_pairs(
            &split_u2.0,
            &[("TITLE_ID", "CUSA02320"), ("VERSION", "01.00")],
        );
        let split_report = check(&split_u2.0).unwrap();
        assert!(
            split_report.problems.is_empty(),
            "{:?}",
            split_report.problems
        );
        assert_eq!(split_report.games.len(), 1);
        assert_eq!(split_report.games[0].game, Game::U2);

        // 3. Standalone single-game U2 & U3 dumps storing their executable as eboot.bin must NOT
        //    be misidentified as Uncharted 1.
        for (label, title_id, data_dir, expected_game) in [
            ("standalone-u2", "CUSA03281", "u2data", Game::U2),
            ("standalone-u3", "CUSA07737", "u3data", Game::U3),
        ] {
            let standalone = TempDir::new(label);
            fs::create_dir_all(standalone.0.join(data_dir)).unwrap();
            fs::write(standalone.0.join("eboot.bin"), b"\x7fELF\x02fake header").unwrap();
            put_sfo_with_title(&standalone.0, title_id, "01.00");
            let report = check(&standalone.0).expect(label);
            assert!(report.problems.is_empty(), "{label}: {:?}", report.problems);
            assert!(report.decrypted, "{label}");
            assert_eq!(report.games.len(), 1, "{label}");
            assert_eq!(report.games[0].game, expected_game, "{label}");
            assert_eq!(report.games[0].app_ver.as_deref(), Some("01.00"), "{label}");
        }
    }
}
