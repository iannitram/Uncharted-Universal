//! Teaching guide — What it does: The three games of the collection, and which executable revisions the port supports.
//! How it fits: Called by app/src/firstrun.rs, app/src/load.rs; coordinates with error.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! The three games of the collection, and which executable revisions the port supports.
//! Replaces `NDC_IDS` / `NDC_ELFS` in `scripts/patches.py` and `EXECUTABLES` in `run.py`.
//!
//! All three games ship together under each collection title ID, so the three games are told
//! apart by executable name (`eboot.bin`, `big2-ps4_Shipping.elf`, `big3-ps4_Shipping.elf`)
//! rather than by title ID, while [`title_region`] maps each documented collection SKU
//! (`docs/ARCHITECTURE.md`) to its region code (`"US"`, `"EU"`, `"AS"`).

use crate::error::{Error, Result};

/// One of the collection's games.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Game {
    /// Uncharted: Drake's Fortune.
    U1,
    /// Uncharted 2: Among Thieves.
    U2,
    /// Uncharted 3: Drake's Deception.
    U3,
}

/// The collection's title ids: `NDC_IDS` in `scripts/patches.py`. All three games ship under
/// each of them.
pub const TITLE_IDS: [&str; 4] = ["CUSA02320", "CUSA02343", "CUSA02344", "CUSA02826"];

impl Game {
    /// Every game, in order.
    pub const ALL: [Game; 3] = [Game::U1, Game::U2, Game::U3];

    /// "u1", "u2", "u3": the keys of `EXECUTABLES` in `run.py` and of `BB_*_U1` variables.
    pub fn key(self) -> &'static str {
        match self {
            Game::U1 => "u1",
            Game::U2 => "u2",
            Game::U3 => "u3",
        }
    }

    /// The inverse of [`Game::key`], case-insensitive.
    pub fn from_key(key: &str) -> Option<Game> {
        Game::ALL
            .into_iter()
            .find(|g| g.key().eq_ignore_ascii_case(key))
    }

    /// "Uncharted 1", "Uncharted 2", "Uncharted 3": the folder names of `SAVE_FOLDERS` in `run.py`.
    pub fn name(self) -> &'static str {
        match self {
            Game::U1 => "Uncharted 1",
            Game::U2 => "Uncharted 2",
            Game::U3 => "Uncharted 3",
        }
    }

    /// The executable in the dump's game folder (`EXECUTABLES` in `run.py`, `NDC_ELFS` in
    /// `scripts/patches.py`, which is also the patch files' `AppElf`).
    pub fn executable(self) -> &'static str {
        match self {
            Game::U1 => "eboot.bin",
            Game::U2 => "big2-ps4_Shipping.elf",
            Game::U3 => "big3-ps4_Shipping.elf",
        }
    }

    /// The game an executable file name belongs to (case-sensitive, as the dump has it).
    pub fn from_executable(name: &str) -> Option<Game> {
        Game::ALL.into_iter().find(|g| g.executable() == name)
    }
}

/// True for one of [`TITLE_IDS`].
pub fn is_collection_title_id(title_id: &str) -> bool {
    TITLE_IDS.contains(&title_id)
}

/// The `APP_VER` values the port supports per game, newest last: the code map's `SUPPORTED`.
/// 01.00 for all three games, by owner ruling 2026-11-26 (issue #627): the revision README.md
/// asks for ("CUSA02320 v1.00") and the one the dump check expects (`dump::check`). 01.02
/// (the merged update) stays refused: `cheats` knows its executables, but the port does not
/// claim to play it.
pub const SUPPORTED: [(Game, &[&str]); 3] = [
    (Game::U1, &["01.00"]),
    (Game::U2, &["01.00"]),
    (Game::U3, &["01.00"]),
];

/// The `APP_VER` values in [`SUPPORTED`] for `game`.
pub fn supported(game: Game) -> &'static [&'static str] {
    SUPPORTED
        .iter()
        .find(|(g, _)| *g == game)
        .map_or(&[], |(_, vers)| *vers)
}

/// The region a collection title id stands for (`docs/ARCHITECTURE.md`): `"US"` for
/// `CUSA02320`, `"EU"` for `CUSA02343` / `CUSA02344` / `CUSA02826`, and `"AS"` for `CUSA01399`;
/// `Error::BadDump` for an unrecognized title id.
pub fn title_region(title_id: &str) -> Result<&'static str> {
    match title_id {
        "CUSA02320" => Ok("US"),
        "CUSA02343" | "CUSA02344" | "CUSA02826" => Ok("EU"),
        "CUSA01399" => Ok("AS"),
        _ => Err(Error::BadDump("Unknown collection title id.".into())),
    }
}

/// The revision gate (SPEC.md M11): `Ok` when `app_ver` is in [`supported`] for `game`,
/// else `Error::WrongRevision` with the plain refusal.
pub fn check_revision(game: Game, app_ver: &str) -> Result<()> {
    check_revision_in(game, app_ver, &SUPPORTED)
}

/// [`check_revision`] against an explicit table, so `prepare`'s tests can open the gate
/// for a revision [`SUPPORTED`] does not list.
pub(crate) fn check_revision_in(
    game: Game,
    app_ver: &str,
    supported: &[(Game, &[&str])],
) -> Result<()> {
    if supported
        .iter()
        .find(|(candidate, _)| *candidate == game)
        .is_some_and(|(_, versions)| versions.contains(&app_ver))
    {
        return Ok(());
    }

    Err(Error::WrongRevision {
        game: game.key().to_owned(),
        found: app_ver.to_owned(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn game_names_keys_executables_and_collection_ids_match_legacy_contracts() {
        let expected = [
            (Game::U1, "u1", "Uncharted 1", "eboot.bin"),
            (Game::U2, "u2", "Uncharted 2", "big2-ps4_Shipping.elf"),
            (Game::U3, "u3", "Uncharted 3", "big3-ps4_Shipping.elf"),
        ];
        for (game, key, name, executable) in expected {
            assert_eq!(game.key(), key);
            assert_eq!(game.name(), name);
            assert_eq!(game.executable(), executable);
            assert_eq!(Game::from_key(&key.to_ascii_uppercase()), Some(game));
            assert_eq!(Game::from_executable(executable), Some(game));
        }
        assert_eq!(Game::from_key("unknown"), None);
        assert_eq!(Game::from_executable("unknown"), None);
        assert_eq!(
            TITLE_IDS,
            ["CUSA02320", "CUSA02343", "CUSA02344", "CUSA02826"]
        );
        assert!(TITLE_IDS.iter().all(|id| is_collection_title_id(id)));
        assert!(!is_collection_title_id("CUSA00000"));
    }

    #[test]
    fn title_region_maps_collection_ids_and_fails_closed_for_unknown() {
        assert_eq!(title_region("CUSA02320"), Ok("US"));
        assert_eq!(title_region("CUSA02343"), Ok("EU"));
        assert_eq!(title_region("CUSA02344"), Ok("EU"));
        assert_eq!(title_region("CUSA02826"), Ok("EU"));
        assert_eq!(title_region("CUSA01399"), Ok("AS"));
        assert_eq!(
            title_region("CUSA00000"),
            Err(Error::BadDump("Unknown collection title id.".into()))
        );
        assert_eq!(
            title_region(""),
            Err(Error::BadDump("Unknown collection title id.".into()))
        );
    }

    #[test]
    fn crate_skeleton_unused_variables_allow_and_not_built_helpers_are_retired() {
        let lib_rs = include_str!("lib.rs");
        let error_rs = include_str!("error.rs");
        assert!(
            !lib_rs.contains("#![allow(unused_variables)]"),
            "crate-wide #![allow(unused_variables)] must be retired (#865)"
        );
        assert!(
            !lib_rs.contains("macro_rules! not_built"),
            "unused not_built! macro must be retired (#865)"
        );
        assert!(
            !error_rs.contains("pub fn not_built"),
            "unused error::not_built helper must be retired (#865)"
        );
    }

    #[test]
    fn revision_gate_accepts_injected_entries_and_refuses_the_rest() {
        let synthetic = [(Game::U1, &["test-only" as &str][..])];
        assert_eq!(check_revision_in(Game::U1, "test-only", &synthetic), Ok(()));
        assert_eq!(
            check_revision_in(Game::U1, "unknown", &synthetic),
            Err(Error::WrongRevision {
                game: "u1".into(),
                found: "unknown".into(),
            })
        );
        assert_eq!(
            check_revision_in(Game::U2, "test-only", &synthetic),
            Err(Error::WrongRevision {
                game: "u2".into(),
                found: "test-only".into(),
            })
        );
        assert_eq!(
            check_revision(Game::U3, "unknown"),
            Err(Error::WrongRevision {
                game: "u3".into(),
                found: "unknown".into(),
            })
        );
    }

    #[test]
    fn the_shipped_gate_accepts_01_00_for_every_game_and_nothing_else() {
        // Owner ruling 2026-11-26 (#627): 01.00 for U1, U2 and U3.
        for game in Game::ALL {
            assert_eq!(supported(game), ["01.00"]);
            assert_eq!(check_revision(game, "01.00"), Ok(()));
            for refused in ["01.02", "1.00", "01.01", "", "unknown"] {
                assert_eq!(
                    check_revision(game, refused),
                    Err(Error::WrongRevision {
                        game: game.key().into(),
                        found: refused.into(),
                    }),
                    "{} {refused:?}",
                    game.key()
                );
            }
        }
        assert_eq!(SUPPORTED.map(|(game, _)| game), Game::ALL);
    }
}
