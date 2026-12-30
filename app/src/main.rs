//! Teaching guide — What it does: The launcher (ADR 0003): the Continue screen (docs/continue-screen.md, roadmap 2.04).
//! How it fits: Called by CLI/launcher/build entry points; coordinates with mod card, mod firstrun.
//! What to read next: app/src/main.rs and app/ui/app.slint.
//!
//! The launcher (ADR 0003): the Continue screen (docs/continue-screen.md, roadmap 2.04). One
//! card per game from `core::savecard`, Continue and Play, Other saves, the sync-conflict
//! prompt and the fleet warning; keyboard, mouse and controller move the same focus. Its Saves
//! and Settings buttons open those pages (roadmap 2.06, `src/vm/`). The page row's About opens
//! About (2.09): version, patches, licences, the Slint notice, and the language button (put
//! there until Settings existed, owner ruling 2026-11-12; it has not moved yet). The page row's
//! Fleet opens the Fleet page (2.08) the same way. The Continue screen's own texts are English
//! until they are in the catalogues.
//!
//! The view models are `screen.rs` and `vm/` (tested without a window); this file draws their
//! views into the Slint window and carries out their commands, the files through `pages_io.rs`
//! and `settings_store.rs` (display) or `input_settings.rs` (raw mouse in `input.ini`). Continue and Play run
//! `uncharted-universal play <game>` (the command line, roadmap 2.02) beside this program and
//! wait for it: that command pulls the save, starts the game and pushes the save. Its output
//! goes to `<logs>/last_run.log`; when the run crashed, the after-crash screen (2.07,
//! `vm::after_crash`) comes up over the Continue screen, and a run the app did not see end is
//! picked up on the next start.
//!
//! `uncharted-app --play <u1|u2|u3> [-- <runtime arguments>]` starts that game at once (as a
//! Steam shortcut does). When the pickup shows the after-crash screen, `--play` waits for it:
//! the screen's Play again button starts the game.
//!
//! The guided first run (roadmap 2.05) opens over the screen when nothing is installed and no
//! hub is paired (`setup::is_first_run`), or from a card's Set up button: its view model is
//! `firstrun.rs`, its jobs run on threads in `work.rs`.
//!
//! Release builds (roadmap 2.10) ship this program as the AppImage's entry, in the Windows zip
//! and in the macOS app bundle, with `uncharted-universal` and `uncharted-run` beside it. On
//! Linux it first takes Steam's `LD_PRELOAD` overlay and the other host library variables out
//! of its own environment (`core::host_env`, which replaced `packaging/bbport-entry.c`), so
//! the programs it starts never load them. On Windows a release build is a window program (no
//! console window of its own) and starts the command line without one either.

// A release build on Windows opens no console window; debug builds and tests keep theirs.
#![cfg_attr(all(not(debug_assertions), not(test)), windows_subsystem = "windows")]

mod card;
mod firstrun;
mod focus;
mod input;
mod input_settings;
mod lang;
mod load;
mod pages_io;
mod play;
mod prompts;
mod screen;
mod settings_file;
mod settings_store;
mod vm;
mod work;

use card::Clock;
use firstrun::{FirstRun, FirstRunView, Job, Key};
use focus::{AboutFocus, CrashFocus, Effect, FleetFocus, Grid, Nav};
use input::{Controller, PadInput};
use lang::Texts;
use screen::{Command, GameData, Input, OverlayView, Page, Screen, Start, View};
use slint::{ComponentHandle, Image, ModelRc, SharedString, VecModel};
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::hash::{Hash, Hasher};
use std::path::{Path, PathBuf};
use std::process::{Child, Stdio};
use std::rc::Rc;
use std::sync::mpsc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use uncharted_core::games::Game;
use uncharted_core::language::{self, Language};
use uncharted_core::launch::Keep;
use uncharted_core::logs::{self, Redact, ReportDetails, RUN_LOG};
use uncharted_core::patches::{Patch, Selection, Target};
use uncharted_core::platform::{AppDirs, Os, Vars};
use uncharted_core::saves;
use uncharted_core::setup;
use vm::after_crash::{self, AfterCrash, Context, Host, Pressed};
use vm::saves::{GameSaves, SavesCommand, SavesView};
use vm::settings::{SettingsCommand, SettingsView};
use vm::trophies::TrophiesCommand;
use vm::{FleetVm, SavesVm, SettingsVm, TrophiesVm};

slint::include_modules!();

/// `known_issues.json`, built in.
const KNOWN_ISSUES: &str = include_str!("../../crates/core/data/known_issues.json");

/// What the command line asks for.
#[derive(Debug, Default, PartialEq, Eq)]
struct Args {
    play: Option<Game>,
    report: bool,
    report_out: Option<PathBuf>,
    run_args: Vec<String>,
}

/// `--play <game>`, then everything after `--` for the runtime; or
/// `--report [<output folder> | --output <path>]`. Anything else is an error.
fn parse_args(args: &[String]) -> Result<Args, String> {
    let mut parsed = Args::default();
    let mut saw_dash_dash = false;
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        match arg.as_str() {
            "--play" => {
                let key = rest.next().ok_or("--play needs a game: u1, u2 or u3")?;
                parsed.play =
                    Some(Game::from_key(key).ok_or_else(|| format!("unknown game: {key}"))?);
            }
            "--report" => {
                parsed.report = true;
            }
            "--output" => {
                let value = rest
                    .next()
                    .filter(|v| !v.starts_with("--") && !v.is_empty())
                    .ok_or("--output needs a path")?;
                if parsed.report_out.replace(PathBuf::from(value)).is_some() {
                    return Err("output folder is given twice".into());
                }
            }
            other if other.starts_with("--output=") => {
                let value = &other["--output=".len()..];
                if value.is_empty() {
                    return Err("--output needs a path".into());
                }
                if parsed.report_out.replace(PathBuf::from(value)).is_some() {
                    return Err("output folder is given twice".into());
                }
            }
            "--" => {
                saw_dash_dash = true;
                parsed.run_args = rest.by_ref().cloned().collect();
            }
            other if parsed.report && !other.starts_with('-') && !other.is_empty() => {
                if parsed.report_out.replace(PathBuf::from(other)).is_some() {
                    return Err("output folder is given twice".into());
                }
            }
            other => return Err(format!("unknown argument: {other}")),
        }
    }
    if parsed.report_out.is_some() && !parsed.report {
        return Err("--output can only be used with --report".into());
    }
    if parsed.report && (parsed.play.is_some() || saw_dash_dash) {
        return Err("--report cannot be combined with --play or runtime arguments".into());
    }
    Ok(parsed)
}

/// Write a redacted bug-report bundle without opening a GUI window (`--report`),
/// returning the printable summary (redacted path and recent-log health lines).
fn run_report(vars: &Vars, out_override: Option<&Path>) -> Result<String, String> {
    let folders = Folders {
        dirs: AppDirs::new(vars),
        vars: vars.clone(),
    };
    let context = folders.context();
    let out_dir = out_override
        .map(Path::to_path_buf)
        .unwrap_or_else(|| folders.dirs.data.join("reports"));
    let path = logs::create_report(&context.logs, &out_dir, &context.details, &context.redact)
        .map_err(|err| err.to_string())?;
    let findings =
        logs::health(&context.logs, context.details.free_bytes).map_err(|err| err.to_string())?;
    let shown_path = logs::redact(
        &path.display().to_string().replace('\\', "/"),
        &context.redact,
    );
    let mut text = format!("report: {shown_path}\n");
    if findings.is_empty() {
        text.push_str("health: No problems found in the recent logs.\n");
    } else {
        text.push_str("health:\n");
        for line in findings {
            text.push_str(&format!("  - {}\n", logs::redact(&line, &context.redact)));
        }
    }
    Ok(text)
}

/// The game `--play` starts at once: none when the pickup of an unfinished run put the
/// after-crash screen up, since starting would replace that screen before it is drawn. The
/// screen's Play again button starts the game instead.
fn start_now(play: Option<Game>, crash_up: bool) -> Option<Game> {
    play.filter(|_| !crash_up)
}

/// The launcher's folders, for crash help.
struct Folders {
    vars: Vars,
    dirs: AppDirs,
}

impl Folders {
    fn settings(&self) -> PathBuf {
        self.dirs.config.join(settings_file::SETTINGS_FILE)
    }

    fn user_dir(&self, game: Game) -> PathBuf {
        load::user_dir(Os::current(), &self.vars, &self.dirs.install(game.key()))
            .unwrap_or_else(|_| self.dirs.data.join("user"))
    }

    /// The game's active save-slot folder, where the runtime writes `where.json` (`#670`, `#686`).
    fn saves(&self, game: Game) -> PathBuf {
        saves::relay_saves_dir(&self.user_dir(game), game)
    }

    fn context(&self) -> Context {
        let settings = settings_file::read(&self.settings());
        let preset = settings
            .get("preset")
            .and_then(|value| value.as_str())
            .unwrap_or("default")
            .to_string();
        let launcher = std::env::current_exe()
            .map(|exe| exe.display().to_string())
            .unwrap_or_else(|_| "?".into());
        Context {
            logs: self.dirs.logs(),
            build: env!("CARGO_PKG_VERSION").to_string(),
            preset,
            issues: logs::parse_known_issues(KNOWN_ISSUES).unwrap_or_default(),
            details: ReportDetails {
                version: env!("CARGO_PKG_VERSION").to_string(),
                at_unix: local_clock_now(),
                system: vec![format!("Launcher: {launcher}")],
                settings,
                // Not measured here: no low-space line in the report.
                free_bytes: u64::MAX,
            },
            redact: Redact::for_home(&self.vars.home, Vec::new()),
        }
    }
}

/// The after-crash screen while it is up: the crashed run, the focus, the note under the
/// buttons.
struct Crash {
    run: AfterCrash,
    focus: CrashFocus,
    note: String,
}

/// The real [`Host`] of the after-crash buttons: settings in `settings.json`, the browser and
/// the clipboard. The game starts through `Command::Start` after `Pressed::Playing`, and
/// `Ui::begin` puts a start that fails on the screen as its "could not start" note.
struct AppHost<'a> {
    window: &'a AppWindow,
    folders: &'a Folders,
}

impl Host for AppHost<'_> {
    fn set_setting(&mut self, key: &str, value: &str) -> Result<(), String> {
        settings_file::set_extra(&self.folders.settings(), key, value).map_err(|e| e.to_string())
    }

    fn play(&mut self, _game: Game) -> Result<(), String> {
        // Intentional no-op: the caller handles `Pressed::Playing` by routing through
        // `Screen::request_start` so unresolved save conflicts ask first (#688).
        Ok(())
    }

    fn open_url(&mut self, url: &str) {
        if let Err(error) = play::open_url(url) {
            eprintln!("could not open {url}: {error}");
        }
    }

    fn copy_text(&mut self, text: &str) {
        self.window.invoke_copy_text(text.into());
    }
}

/// A file of fleet records (`fleet::to_line` lines, this device first) the Fleet page reads
/// when `UNCHARTED_FLEET_RECORDS` is set, overriding `<config>/fleet.txt` (roadmap 4.04).
const FLEET_RECORDS_VAR: &str = "UNCHARTED_FLEET_RECORDS";
const FLEET_FILE: &str = "fleet.txt";

fn load_fleet_records(config: Option<&Path>) -> Vec<uncharted_core::fleet::DeviceRecord> {
    if let Some(path) = std::env::var_os(FLEET_RECORDS_VAR) {
        return uncharted_core::fleet::read_records(Path::new(&path)).unwrap_or_default();
    }
    config
        .and_then(|c| uncharted_core::fleet::read_records(&c.join(FLEET_FILE)).ok())
        .unwrap_or_default()
}

fn load_fleet(config: Option<&Path>) -> FleetVm {
    if let Some(path) = std::env::var_os(FLEET_RECORDS_VAR) {
        let read = std::fs::read_to_string(&path)
            .map_err(|err| err.to_string())
            .and_then(|text| FleetVm::from_text(&text).map_err(|err| err.to_string()));
        return read.unwrap_or_else(|err| {
            eprintln!(
                "fleet records unreadable ({}): {err}",
                path.to_string_lossy()
            );
            FleetVm::empty()
        });
    }
    let Some(config) = config else {
        return FleetVm::empty();
    };
    let path = config.join(FLEET_FILE);
    match uncharted_core::fleet::read_records(&path) {
        Ok(records) => FleetVm::from_records(records),
        Err(err) => {
            eprintln!("fleet records unreadable ({}): {err}", path.display());
            FleetVm::empty()
        }
    }
}

/// Copy the Fleet page's rows and texts into the window.
fn show_fleet(window: &AppWindow, fleet: &FleetVm, texts: &Texts) {
    let rows: Vec<FleetRow> = fleet
        .rows()
        .iter()
        .map(|r| FleetRow {
            name: r.name.as_str().into(),
            detail: r.detail.as_str().into(),
            sync: r.sync.as_str().into(),
            free: r.free.as_str().into(),
        })
        .collect();
    window.set_fleet_rows(ModelRc::new(VecModel::from(rows)));
    window.set_fleet_warning(fleet.warning_in(texts).unwrap_or_default().into());
    window.set_fleet_empty(fleet.empty_text_in(texts).unwrap_or_default().into());
    window.set_fleet_back_index(fleet.back_index() as i32);
    window.set_fleet_serve_hub_index(fleet.serve_hub_index() as i32);
    window.set_fleet_focus(fleet.focused() as i32);
}

/// The status line until save-relay is linked (roadmap 9.01).
const NO_RELAY: &str = "Saves stay on this device: save-relay is not in this build yet";

/// Decoded pictures, by the hash of their PNG bytes, so a key press does not decode again.
#[derive(Default)]
struct Pictures(HashMap<u64, Option<Image>>);

impl Pictures {
    fn get(&mut self, png: Option<&[u8]>) -> Option<Image> {
        let png = png?;
        let mut hasher = std::collections::hash_map::DefaultHasher::new();
        png.hash(&mut hasher);
        self.0
            .entry(hasher.finish())
            .or_insert_with(|| Image::load_from_data(png, Some("png")).ok())
            .clone()
    }
}

fn model<T: Clone + 'static>(items: Vec<T>) -> ModelRc<T> {
    ModelRc::new(VecModel::from(items))
}

fn strings(items: &[String]) -> ModelRc<SharedString> {
    model(items.iter().map(SharedString::from).collect())
}

/// Draw `view` into the window.
fn apply(window: &AppWindow, view: &View, pictures: &mut Pictures, style: prompts::Style) {
    window.set_prompt_hints(PromptHints {
        confirm: style.button(Input::Activate).into(),
        back: style.button(Input::Back).into(),
        prev: style.button(Input::PrevGame).into(),
        next: style.button(Input::NextGame).into(),
    });
    window.set_games(model(view.games.iter().map(|g| (*g).into()).collect()));
    window.set_current_game(view.current as i32);
    let picture = pictures.get(view.card.picture.as_deref());
    window.set_card(CardData {
        title: view.card.title.as_str().into(),
        lines: strings(&view.card.lines),
        has_picture: picture.is_some(),
        picture: picture.unwrap_or_default(),
        picture_label: view.card.picture_label.as_str().into(),
    });
    window.set_actions(model(
        view.actions
            .iter()
            .zip(&view.action_hints)
            .map(|(label, hint)| ButtonData {
                label: label.as_str().into(),
                hint: hint.map_or("", |input| style.button(input)).into(),
            })
            .collect(),
    ));
    window.set_pages(strings(&view.pages));
    window.set_focus_row(view.focus.row.code());
    window.set_focus_index(view.focus.index as i32);
    window.set_status(view.status.as_str().into());
    window.set_overlay(view.overlay.code());
    match &view.overlay {
        OverlayView::None => {}
        OverlayView::Quit { stay } => window.set_quit_stay(*stay),
        OverlayView::Warning(text) | OverlayView::Running(text) => {
            window.set_overlay_text(text.as_str().into());
        }
        OverlayView::OtherSaves { title, rows, index } => {
            window.set_overlay_title(title.as_str().into());
            window.set_row_index(*index as i32);
            window.set_rows(model(
                rows.iter()
                    .map(|row| {
                        let picture = pictures.get(row.picture.as_deref());
                        RowData {
                            has_picture: picture.is_some(),
                            picture: picture.unwrap_or_default(),
                            title: row.title.as_str().into(),
                            detail: row.detail.as_str().into(),
                            when: row.when.as_str().into(),
                            device: row.device.as_str().into(),
                            slot: row.slot.as_str().into(),
                            note: row.note.as_str().into(),
                        }
                    })
                    .collect(),
            ));
        }
        OverlayView::Conflict {
            title,
            sides,
            server,
        } => {
            window.set_overlay_title(title.as_str().into());
            window.set_side_index(i32::from(*server));
            window.set_sides(model(
                sides
                    .iter()
                    .map(|side| {
                        let picture = pictures.get(side.picture.as_deref());
                        SideData {
                            heading: side.heading.as_str().into(),
                            newer: side.newer,
                            has_picture: picture.is_some(),
                            picture: picture.unwrap_or_default(),
                            title: side.title.as_str().into(),
                            lines: strings(&side.lines),
                        }
                    })
                    .collect(),
            ));
        }
    }
}

/// Draw the first-run page into the window.
fn apply_first(window: &AppWindow, view: &FirstRunView, texts: &Texts) {
    let prev_field = window.get_fr_field().to_string();
    let prev_secret = window.get_fr_field_secret();
    window.set_fr_step(view.step.as_str().into());
    window.set_fr_title(texts.tr(&view.title).into());
    let lines: Vec<String> = view.lines.iter().map(|line| texts.tr(line)).collect();
    window.set_fr_lines(strings(&lines));
    let options: Vec<String> = view.options.iter().map(|opt| texts.tr(opt)).collect();
    window.set_fr_options(strings(&options));
    window.set_fr_focus(view.focus as i32);
    let field = texts.tr(&view.field);
    window.set_fr_field(field.as_str().into());
    window.set_fr_field_secret(view.field_secret);
    if prev_field != field
        || prev_secret != view.field_secret
        || (!view.field_secret && window.get_fr_field_text().as_str() != view.field_text)
    {
        window.set_fr_field_text(view.field_text.as_str().into());
    }
    window.set_fr_code(strings(&view.code));
    window.set_fr_code_cursor(view.code_cursor as i32);
    window.set_fr_has_progress(view.progress.is_some());
    window.set_fr_busy(view.busy);
    window.set_fr_progress(view.progress.unwrap_or(0.0));
    window.set_fr_error(texts.tr(&view.error).into());
    let rows = view.editor.as_ref().map_or_else(Vec::new, |editor| {
        editor
            .rows
            .iter()
            .map(|keys| EntryRow {
                keys: strings(keys),
            })
            .collect()
    });
    window.set_fr_editor_rows(model(rows));
    let (text, focus) = view
        .editor
        .as_ref()
        .map_or(("", Grid::default()), |editor| {
            (editor.text.as_str(), editor.focus)
        });
    window.set_fr_editor_text(text.into());
    window.set_fr_editor_row(focus.row as i32);
    window.set_fr_editor_col(focus.col as i32);
    window.set_fr_editor_open(view.editor.is_some());
}

/// The interface language and what About shows, outside the window.
struct Lang {
    /// `ui_language`: "" is Automatic.
    setting: String,
    /// Where the setting is saved; `None` when the platform folders are not set.
    settings_file: Option<PathBuf>,
    system_locale: Option<String>,
    texts: Texts,
    /// The chosen game's patches and identity, for About. Preparation picks the game's patches;
    /// until then the list is empty.
    patches: Vec<Patch>,
    target: Target,
    selection: Selection,
}

impl Lang {
    fn new(setting: String, settings_file: Option<PathBuf>, system_locale: Option<String>) -> Lang {
        let language = language::resolve(&setting, system_locale.as_deref());
        Lang {
            setting,
            settings_file,
            system_locale,
            texts: Texts::new(language),
            patches: Vec::new(),
            target: Target {
                title_id: String::new(),
                executable: String::new(),
                app_ver: String::new(),
            },
            selection: Selection::default(),
        }
    }

    fn language(&self) -> Language {
        self.texts.language()
    }

    /// The language button's value.
    fn language_name(&self) -> String {
        let name = self.language().native_name();
        if self.setting.is_empty() {
            self.texts.tr1("Automatic ({})", name)
        } else {
            name.to_owned()
        }
    }

    /// Set the interface language choice, save it, and switch the texts.
    fn set_language(&mut self, setting: &str) {
        self.setting = setting.to_owned();
        if let Some(file) = &self.settings_file {
            if let Err(err) = language::write_setting(file, &self.setting) {
                eprintln!("could not save the interface language: {err}");
            }
        }
        let language = language::resolve(&self.setting, self.system_locale.as_deref());
        self.texts = Texts::new(language);
    }

    #[cfg(test)]
    fn about_patches(&self) -> Vec<vm::about::PatchRow> {
        vm::about::patch_rows(&self.patches, &self.target, &self.selection, &self.texts)
    }

    fn load_prepared_patches(&mut self, installs: &Path, patches_dir: &Path) {
        use {serde_json::Value, std::fs, uncharted_core::patches::parse};
        let json = |p: PathBuf| serde_json::from_str::<Value>(&fs::read_to_string(p).ok()?).ok();
        self.patches.clear();
        self.target = Self::new(String::new(), None, None).target;
        for g in Game::ALL {
            if let Some(v) = json(installs.join(g.key()).join("install.json")) {
                let exe = v["executable"].as_str().filter(|e| !e.is_empty());
                self.target.title_id = v["title_id"].as_str().unwrap_or("").into();
                self.target.executable = exe.unwrap_or(g.executable()).into();
                self.target.app_ver = v["app_ver"].as_str().unwrap_or("").into();
                break;
            }
        }
        let s = json(patches_dir.join("patches.json")).unwrap_or_default();
        let arr = |k| s[k].as_array().into_iter().flatten();
        let f = |v: &Value| v.as_str().map(String::from);
        self.selection.enabled = arr("enabled").filter_map(f).collect();
        self.selection.disabled = arr("disabled").filter_map(f).collect();
        if let Ok(rd) = fs::read_dir(patches_dir) {
            let mut ps: Vec<_> = rd.flatten().map(|e| e.path()).collect();
            ps.sort();
            for p in ps {
                if p.extension().is_some_and(|e| e.eq_ignore_ascii_case("xml")) {
                    let n = p.file_name().unwrap_or_default().to_string_lossy();
                    let x = fs::read_to_string(&p).unwrap_or_default();
                    self.patches.extend(parse(&n, &x).unwrap_or_default());
                }
            }
        }
    }

    fn reload(&mut self, dirs: Option<&AppDirs>) {
        if let Some(d) = dirs {
            let bundled = std::env::current_exe()
                .ok()
                .and_then(|exe| exe.parent().map(Path::to_path_buf));
            let p = uncharted_core::setup::resolve_patch_source(
                d,
                |k| std::env::var(k).ok(),
                bundled.as_deref(),
            )
            .ok()
            .flatten()
            .map(|src| src.dir)
            .unwrap_or_else(|| d.data.join("patches"));
            self.load_prepared_patches(&d.data.join("installs"), &p);
        }
    }

    /// Push the language and everything About shows that Rust builds, in the current language.
    fn show(&self, window: &AppWindow) {
        if let Err(err) = slint::select_bundled_translation(self.language().code()) {
            eprintln!("could not select the interface language: {err}");
        }
        window.set_version(env!("CARGO_PKG_VERSION").into());
        let patches: Vec<PatchRow> =
            vm::about::patch_rows(&self.patches, &self.target, &self.selection, &self.texts)
                .into_iter()
                .map(|row| PatchRow {
                    name: row.name.into(),
                    author: row.author.into(),
                    status: row.status.into(),
                    available: row.available,
                })
                .collect();
        window.set_patches(model(patches));
        window.set_shipped_licences(licence_model(vm::about::SHIPPED, &self.texts));
        window.set_learned_licences(licence_model(vm::about::LEARNED_FROM, &self.texts));
    }
}

fn licence_model(list: &[vm::about::Licence], texts: &Texts) -> ModelRc<LicenceRow> {
    model(
        vm::about::licence_rows(list, texts)
            .into_iter()
            .map(|row| LicenceRow {
                name: row.name.into(),
                licence: row.licence.into(),
                role: row.role.into(),
            })
            .collect(),
    )
}

/// This device's clock and time zone.
fn local_clock_now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs())
}

fn local_offset(unix: u64) -> i64 {
    use chrono::{Local, Offset, TimeZone};
    i64::try_from(unix)
        .ok()
        .and_then(|secs| Local.timestamp_opt(secs, 0).single())
        .map_or(0, |at| i64::from(at.offset().fix().local_minus_utc()))
}

/// Draw the Saves page.
fn apply_saves(window: &AppWindow, view: &SavesView, texts: &Texts) {
    window.set_page_games(model(view.games.iter().map(|g| (*g).into()).collect()));
    window.set_page_game(view.current as i32);
    let rows = |rows: &[vm::saves::SavesRow]| {
        model(
            rows.iter()
                .map(|row| {
                    let buttons: Vec<String> = row.buttons.iter().map(|b| texts.tr(b)).collect();
                    SlotRowData {
                        title: texts.tr(&row.title).into(),
                        detail: texts.tr(&row.detail).into(),
                        mark: texts.tr(&row.mark).into(),
                        buttons: strings(&buttons),
                    }
                })
                .collect(),
        )
    };
    window.set_save_slots(rows(&view.slots));
    window.set_save_backups(rows(&view.backups));
    let save_sync = match &view.save_sync {
        Some(row) => {
            let buttons: Vec<String> = row.buttons.iter().map(|b| texts.tr(b)).collect();
            SlotRowData {
                title: texts.tr(&row.title).into(),
                detail: texts.tr(&row.detail).into(),
                mark: texts.tr(&row.mark).into(),
                buttons: strings(&buttons),
            }
        }
        None => SlotRowData::default(),
    };
    window.set_save_sync(save_sync);
    window.set_saves_relay(texts.tr(&view.relay).into());
    window.set_saves_confirm(
        view.confirm
            .as_deref()
            .map(|c| texts.tr(c))
            .unwrap_or_default()
            .into(),
    );
    window.set_page_row(view.focus.row as i32);
    window.set_page_col(view.focus.col as i32);
    window.set_page_status(texts.tr(&view.status).into());
}

/// Draw the Settings page.
fn apply_settings(window: &AppWindow, view: &SettingsView, lang: &Lang, texts: &Texts) {
    window.set_tune_cards(model(
        view.cards
            .iter()
            .map(|card| {
                let lines: Vec<String> = card.lines.iter().map(|l| texts.tr(l)).collect();
                TuneCardData {
                    title: texts.tr(&card.title).into(),
                    lines: strings(&lines),
                    in_use: card.in_use,
                }
            })
            .collect(),
    ));
    window.set_choices(model(
        view.choices
            .iter()
            .map(|choice| {
                let label = match choice.choice {
                    vm::settings::Choice::Profile
                    | vm::settings::Choice::FrameRate
                    | vm::settings::Choice::Resolution
                    | vm::settings::Choice::Upscaler
                    | vm::settings::Choice::Quality
                    | vm::settings::Choice::FrameGeneration
                    | vm::settings::Choice::FrameGenMultiplier
                    | vm::settings::Choice::StereoMode
                    | vm::settings::Choice::RawMouse
                    | vm::settings::Choice::AimSensitivity
                    | vm::settings::Choice::ButtonPrompts
                    | vm::settings::Choice::Language => texts.tr(&choice.label),
                };
                let value = match choice.choice {
                    vm::settings::Choice::Profile
                    | vm::settings::Choice::FrameRate
                    | vm::settings::Choice::Resolution
                    | vm::settings::Choice::Upscaler
                    | vm::settings::Choice::Quality
                    | vm::settings::Choice::FrameGeneration
                    | vm::settings::Choice::FrameGenMultiplier
                    | vm::settings::Choice::StereoMode
                    | vm::settings::Choice::RawMouse
                    | vm::settings::Choice::AimSensitivity
                    | vm::settings::Choice::ButtonPrompts => texts.tr(&choice.value),
                    vm::settings::Choice::Language if choice.value.is_empty() => {
                        lang.language_name().to_owned()
                    }
                    vm::settings::Choice::Language => choice.value.clone(),
                };
                ChoiceData {
                    label: label.into(),
                    value: value.into(),
                    can_prev: choice.can_prev,
                    can_next: choice.can_next,
                    checkbox: choice.choice == vm::settings::Choice::RawMouse,
                    checked: choice.value == "1",
                }
            })
            .collect(),
    ));
    let notes: Vec<String> = view.notes.iter().map(|n| texts.tr(n)).collect();
    window.set_setting_notes(strings(&notes));
    window.set_tuning(view.tuning);
    window.set_page_row(view.focus.row as i32);
    window.set_page_col(view.focus.col as i32);
    window.set_page_status(texts.tr(&view.status).into());
}

fn apply_trophies(window: &AppWindow, vm: &TrophiesVm, pictures: &mut Pictures, texts: &Texts) {
    let page = vm.page_in(texts);
    let games: Vec<SharedString> = vm.games().into_iter().map(SharedString::from).collect();
    window.set_trophy_games(ModelRc::new(VecModel::from(games)));
    window.set_trophy_current(vm.current() as i32);
    window.set_trophy_title(page.title.as_str().into());
    window.set_trophy_summary(page.summary.as_str().into());
    window.set_trophy_empty(page.empty_text.as_str().into());
    window.set_trophy_rows(ModelRc::new(VecModel::from(
        page.rows
            .iter()
            .map(|r| {
                let (icon, has_icon) = match pictures.get(r.icon.as_deref()) {
                    Some(img) => (img, true),
                    None => (Image::default(), false),
                };
                TrophyRowData {
                    name: texts.tr(&r.name).into(),
                    detail: texts.tr(&r.detail).into(),
                    grade: texts.tr(&r.grade).into(),
                    unlocked: r.unlocked,
                    when: texts.tr(&r.when).into(),
                    icon,
                    has_icon,
                }
            })
            .collect::<Vec<_>>(),
    )));
    window.set_trophy_back_index(vm.back_index() as i32);
    window.set_trophy_focus(vm.focused() as i32);
}

/// What the window shows over the Continue screen.
#[allow(clippy::large_enum_variant)]
enum Shown {
    Continue,
    Saves(SavesVm),
    Settings(SettingsVm),
    Trophies(TrophiesVm),
}

/// `page` of the window while About is open (over the Continue screen, whatever `Shown` is).
const ABOUT_PAGE: i32 = 3;
/// `page` of the window while Fleet is open, the same way as About.
const FLEET_PAGE: i32 = 4;
/// `page` of the window while the after-crash screen is up, over everything else but the first
/// run.
const CRASH_PAGE: i32 = 5;

impl Shown {
    /// `page` of the window: 0 the Continue screen, 1 Saves, 2 Settings ([`ABOUT_PAGE`] is 3,
    /// [`FLEET_PAGE`] 4, [`CRASH_PAGE`] 5), 6 Trophies.
    fn code(&self) -> i32 {
        match self {
            Shown::Continue => 0,
            Shown::Saves(_) => 1,
            Shown::Settings(_) => 2,
            Shown::Trophies(_) => 6,
        }
    }
}

/// A command of the screen or of a page, for `main` to carry out.
#[derive(Debug, Clone, PartialEq)]
enum Cmd {
    Screen(Command),
    Saves(SavesCommand),
    Settings(SettingsCommand),
    Trophies(TrophiesCommand),
    ServeHub,
}

/// The screen, the page over it and the window, redrawn after every change.
struct Ui {
    screen: RefCell<Screen>,
    shown: RefCell<Shown>,
    lang: RefCell<Lang>,
    prompt_choice: Cell<prompts::Choice>,
    last_pad: Cell<prompts::Style>,
    /// About's focus while About is open over the Continue screen.
    about: RefCell<Option<AboutFocus>>,
    /// Fleet's records and focus; open over the Continue screen like About.
    fleet: RefCell<FleetFocus>,
    /// The after-crash screen while it is up over the Continue screen.
    crash: RefCell<Option<Crash>>,
    /// The launcher's folders; `None` turns crash help off.
    folders: Option<Folders>,
    window: slint::Weak<AppWindow>,
    pictures: RefCell<Pictures>,
    now: Box<dyn Fn() -> u64>,
    offset: Box<dyn Fn(u64) -> i64>,
    /// The first-run page while it is open.
    first: RefCell<Option<FirstRun>>,
}

impl Ui {
    fn redraw(&self) {
        let Some(window) = self.window.upgrade() else {
            return;
        };
        let clock = Clock {
            now: (self.now)(),
            offset: &*self.offset,
        };
        let view = self
            .screen
            .borrow()
            .view_in(&clock, &self.lang.borrow().texts);
        let style = self.prompt_choice.get().resolve(self.last_pad.get());
        apply(&window, &view, &mut self.pictures.borrow_mut(), style);
        let shown = self.shown.borrow();
        let lang = self.lang.borrow();
        let texts = &lang.texts;
        match &*shown {
            Shown::Continue => {}
            Shown::Saves(vm) => apply_saves(&window, &vm.view_in(&clock, texts), texts),
            Shown::Settings(vm) => apply_settings(&window, &vm.view(), &lang, texts),
            Shown::Trophies(vm) => {
                apply_trophies(&window, vm, &mut self.pictures.borrow_mut(), texts)
            }
        }
        let about = self.about.borrow();
        let fleet = self.fleet.borrow();
        let crash = self.crash.borrow();
        window.set_page(if crash.is_some() {
            CRASH_PAGE
        } else if about.is_some() {
            ABOUT_PAGE
        } else if fleet.is_open() {
            FLEET_PAGE
        } else {
            shown.code()
        });
        window.set_about_focus(about.as_ref().map_or(0, |a| a.focused() as i32));
        window.set_fleet_focus(fleet.fleet().focused() as i32);
        if let Some(crash) = crash.as_ref() {
            let texts = crash.run.screen(&self.crash_lang());
            window.set_crash_heading(texts.heading.into());
            window.set_crash_game(texts.game.into());
            window.set_crash_chapter(texts.chapter.into());
            window.set_crash_summary(texts.summary.into());
            window.set_crash_detail(texts.detail.into());
            window.set_crash_buttons(strings(&texts.buttons));
            window.set_crash_note(crash.note.as_str().into());
            window.set_crash_focus(crash.focus.focused() as i32);
        }
        match self.first.borrow().as_ref() {
            Some(first) => {
                apply_first(&window, &first.view_in(texts), texts);
                window.set_mode(1);
            }
            None => window.set_mode(0),
        }
        window.invoke_follow_focus();
    }

    /// Open the first-run page; `only` is the game whose Set up button opened it.
    fn open_first(&self, only: Option<Game>, steam: bool) {
        let mut first = FirstRun::new(only, steam);
        first.set_game_mode(work::is_game_mode(|k| std::env::var(k).ok()));
        *self.first.borrow_mut() = Some(first);
        if let Some(window) = self.window.upgrade() {
            window.set_fr_field_text(SharedString::new());
        }
        self.redraw();
    }

    /// Open the Save sync setup/sign-in page from the Saves page.
    fn open_save_sync(&self) {
        let game_mode = work::is_game_mode(|k| std::env::var(k).ok());
        *self.first.borrow_mut() = Some(FirstRun::save_sync(game_mode));
        if let Some(window) = self.window.upgrade() {
            window.set_fr_field_text(SharedString::new());
        }
        self.redraw();
    }

    /// Open Build Hub serving mode directly from the Fleet page (#856).
    fn open_serve_hub(&self) {
        *self.first.borrow_mut() = Some(FirstRun::serve_hub());
        if let Some(window) = self.window.upgrade() {
            window.set_fr_field_text(SharedString::new());
        }
        self.redraw();
    }

    /// Do `f` to the first-run page, if open, and redraw.
    fn first_do(&self, f: impl FnOnce(&mut FirstRun) -> Job) -> Job {
        let job = match self.first.borrow_mut().as_mut() {
            Some(first) => f(first),
            None => Job::None,
        };
        self.redraw();
        job
    }

    fn handle_key(&self, key: Key, run: &dyn Fn(Cmd), jobs: &dyn Fn(Job)) {
        if self.first.borrow().is_some() {
            jobs(self.first_do(|first| first.handle(key)));
        } else if let Key::Input(input) = key {
            run(self.input(input));
        }
    }

    fn pad_input(&self, event: PadInput, run: &dyn Fn(Cmd), jobs: &dyn Fn(Job)) {
        let changed = self.last_pad.replace(event.style) != event.style;
        if self.first.borrow().is_some() {
            if let Some(window) = self.window.upgrade() {
                let text = window.get_fr_field_text();
                jobs(self.first_do(|first| first.handle_pad(event.input, &text)));
            }
        } else {
            self.handle_key(Key::Input(event.input), run, jobs);
        }
        if changed {
            // About, Fleet and crash focus effects can update a single widget.
            self.redraw();
        }
    }

    /// Open a page over the Continue screen.
    fn show(&self, shown: Shown) {
        *self.shown.borrow_mut() = shown;
        self.redraw();
    }

    /// Back to the Continue screen, focus on the button of the page left.
    fn close(&self, page: Page) {
        *self.shown.borrow_mut() = Shown::Continue;
        self.screen.borrow_mut().focus_page(page);
    }

    /// The after-crash texts' language: the interface language.
    fn crash_lang(&self) -> Texts {
        self.lang.borrow().texts.clone()
    }

    fn clear_run_mark(&self) {
        if let Some(folders) = &self.folders {
            let _ = std::fs::remove_file(folders.dirs.logs().join(after_crash::RUN_MARK));
        }
    }

    /// Handle completion of a `play` child process (`#669`, `#686`).
    /// Skips `after_crash::after_run` (so no spurious `Ended::Ok` is appended to
    /// `playthrough.jsonl`) when the run aborted on a pre-launch conflict or failed with a
    /// non-zero status and no `Crash:` line, and opens `AfterCrashPage` visibly for non-conflict
    /// start/launch failures.
    fn finish_run(&self, game: Game, ok: bool, had_conflict: bool, failure_detail: &str) -> bool {
        if had_conflict {
            self.clear_run_mark();
            return false;
        }
        let has_crash_line = self
            .folders
            .as_ref()
            .and_then(|f| logs::last_crash(&f.dirs.logs()))
            .is_some();
        if !ok && !has_crash_line {
            self.clear_run_mark();
            let chapter = self
                .folders
                .as_ref()
                .and_then(|f| logs::load_where(&f.saves(game).join(logs::WHERE_FILE)))
                .map(|w| w.location());
            let crash_msg = if failure_detail.trim().is_empty() {
                format!("{} failed to start.", game.name())
            } else {
                failure_detail.to_owned()
            };
            let run = AfterCrash {
                game,
                chapter,
                crash: crash_msg,
                known: None,
            };
            *self.crash.borrow_mut() = Some(Crash {
                focus: CrashFocus::new(run.buttons().len()),
                run,
                note: String::new(),
            });
            self.redraw();
            return true;
        }
        self.run_ended(game)
    }

    /// The after-run step for `game`: the after-crash screen when it crashed. `true` when the
    /// screen is up.
    fn run_ended(&self, game: Game) -> bool {
        let Some(folders) = &self.folders else {
            return false;
        };
        let run = after_crash::after_run(
            &folders.context(),
            game,
            &folders.saves(game),
            local_clock_now(),
        );
        *self.crash.borrow_mut() = run.map(|run| Crash {
            focus: CrashFocus::new(run.buttons().len()),
            run,
            note: String::new(),
        });
        self.redraw();
        self.crash.borrow().is_some()
    }

    /// After-crash button `index`.
    fn press(&self, index: usize) -> Command {
        let (Some(window), Some(folders)) = (self.window.upgrade(), &self.folders) else {
            return Command::None;
        };
        let Some(run) = self.crash.borrow().as_ref().map(|c| c.run.clone()) else {
            return Command::None;
        };
        let Some(&button) = run.buttons().get(index) else {
            return Command::None;
        };
        let mut host = AppHost {
            window: &window,
            folders,
        };
        match run.press(button, &folders.context(), &mut host, &self.crash_lang()) {
            Pressed::Stay(note) => {
                window.set_crash_note(note.as_str().into());
                if let Some(crash) = self.crash.borrow_mut().as_mut() {
                    crash.note = note;
                }
                Command::None
            }
            // Route through `Screen::request_start` so an unresolved conflict asks first (#688);
            // otherwise the after-crash screen stays up until `begin` succeeds.
            Pressed::Playing => {
                let cmd = self.screen.borrow_mut().request_start(Start {
                    game: run.game,
                    slot: None,
                    keep: None,
                });
                if cmd == Command::None {
                    *self.crash.borrow_mut() = None;
                }
                self.redraw();
                cmd
            }
            Pressed::Home => {
                *self.crash.borrow_mut() = None;
                self.redraw();
                Command::None
            }
        }
    }

    /// Start the game run of `start`: `program` with `args`, its output in `<logs>/last_run.log`
    /// and the player's `BB_*` settings in its environment. The child to wait for when it
    /// started: the after-crash screen goes and the Running overlay comes. `None` when it did not
    /// start: no run ended, so there is no after-run step; the after-crash screen, when the start
    /// came from it, stays with the "could not start" note, and the status line says so.
    fn begin(&self, start: &Start, program: &Path, args: &[String]) -> Option<Child> {
        let started = match &self.folders {
            Some(folders) => play::start(
                program,
                start.game,
                args,
                &play_environment(
                    settings_file::extra(&folders.settings()),
                    self.prompt_choice.get(),
                ),
                &folders.dirs.logs(),
            ),
            None => {
                let mut command = std::process::Command::new(program);
                command
                    .args(args)
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::piped());
                no_console_window(&mut command);
                command.spawn()
            }
        };
        match started {
            Ok(child) => {
                *self.crash.borrow_mut() = None;
                self.screen
                    .borrow_mut()
                    .running(&format!("Starting {}...", start.game.name()));
                self.redraw();
                Some(child)
            }
            Err(error) => {
                let note = self
                    .crash_lang()
                    .tr1("Could not start the game: {}", &error.to_string());
                if let Some(crash) = self.crash.borrow_mut().as_mut() {
                    crash.note = note;
                }
                self.screen
                    .borrow_mut()
                    .finished(&run_status(start.game, &Err(error)));
                self.redraw();
                None
            }
        }
    }

    fn input(&self, input: Input) -> Cmd {
        let crash = self.crash.borrow_mut().as_mut().map(|crash| match input {
            Input::Move(nav) => crash.focus.nav(nav),
            Input::Tab { back } => crash.focus.nav(if back { Nav::Up } else { Nav::Down }),
            Input::Activate => crash.focus.activate(),
            Input::Back => Effect::Close,
            _ => Effect::None,
        });
        if let Some(effect) = crash {
            return self.page_effect(effect);
        }
        let about = self.about.borrow_mut().as_mut().map(|about| match input {
            Input::Move(nav) => about.nav(nav),
            Input::Tab { back } => about.nav(if back { Nav::Left } else { Nav::Right }),
            Input::Activate => about.activate(),
            Input::Back => Effect::Close,
            _ => Effect::None,
        });
        if let Some(effect) = about {
            return self.page_effect(effect);
        }
        let mut fleet = self.fleet.borrow_mut();
        if fleet.is_open() {
            let effect = match input {
                Input::Move(nav) => fleet.nav(nav),
                Input::Tab { back } => fleet.nav(if back { Nav::Up } else { Nav::Down }),
                Input::Activate => fleet.activate(),
                Input::Back => fleet.back(),
                _ => Effect::None,
            };
            drop(fleet);
            return self.page_effect(effect);
        }
        drop(fleet);
        let command = match &mut *self.shown.borrow_mut() {
            Shown::Continue => Cmd::Screen(self.screen.borrow_mut().handle(input)),
            Shown::Saves(vm) => Cmd::Saves(vm.handle(input)),
            Shown::Settings(vm) => Cmd::Settings(vm.handle(input)),
            Shown::Trophies(vm) => Cmd::Trophies(vm.handle(input)),
        };
        let command = self.opened(command);
        self.after(&command);
        command
    }

    /// `area` 7 is a button of About (`AboutFocus::click`), 8 an item of Fleet
    /// (`FleetFocus::click`), 9 a button of the after-crash screen (`CrashFocus::click`); the
    /// others are `Screen::click`'s.
    fn click(&self, area: i32, index: i32) -> Cmd {
        let Ok(index) = usize::try_from(index) else {
            return Cmd::Screen(Command::None);
        };
        let crash = self.crash.borrow_mut().as_mut().map(|crash| match area {
            9 => crash.focus.click(index),
            _ => Effect::None,
        });
        if let Some(effect) = crash {
            return self.page_effect(effect);
        }
        let about = self.about.borrow_mut().as_mut().map(|about| match area {
            7 => about.click(index),
            _ => Effect::None,
        });
        if let Some(effect) = about {
            return self.page_effect(effect);
        }
        if self.fleet.borrow().is_open() {
            let effect = match area {
                8 => self.fleet.borrow_mut().click(index),
                _ => Effect::None,
            };
            return self.page_effect(effect);
        }
        let command = Cmd::Screen(self.screen.borrow_mut().click(area, index));
        self.opened(command)
    }

    /// About and Fleet open here; every other command goes on to the app.
    fn opened(&self, command: Cmd) -> Cmd {
        if command == Cmd::Screen(Command::Open(Page::About)) {
            *self.about.borrow_mut() = Some(AboutFocus::default());
            self.redraw();
            return Cmd::Screen(Command::None);
        }
        if command == Cmd::Screen(Command::Open(Page::Fleet)) {
            self.fleet.borrow_mut().open();
            self.redraw();
            return Cmd::Screen(Command::None);
        }
        self.redraw();
        command
    }

    /// A click on a page: `row` and `col` as the page's view model takes them; `row` -3 is the
    /// page's Back button.
    fn page_click(&self, row: i32, col: i32) -> Cmd {
        let Ok(col) = usize::try_from(col) else {
            return Cmd::Screen(Command::None);
        };
        if row == -3 {
            return self.input(Input::Back);
        }
        let command = match &mut *self.shown.borrow_mut() {
            Shown::Continue => Cmd::Screen(Command::None),
            Shown::Saves(vm) => Cmd::Saves(vm.click(row, col)),
            Shown::Settings(vm) => match usize::try_from(row) {
                Ok(row) => Cmd::Settings(vm.click(row, col)),
                Err(_) => Cmd::Settings(SettingsCommand::None),
            },
            Shown::Trophies(vm) => Cmd::Trophies(vm.click(row, col)),
        };
        self.after(&command);
        command
    }

    /// Back closes the page; then redraw.
    fn after(&self, command: &Cmd) {
        match command {
            Cmd::Saves(SavesCommand::Back) => self.close(Page::Saves),
            Cmd::Settings(SettingsCommand::Back) => self.close(Page::Settings),
            Cmd::Trophies(TrophiesCommand::Back) => self.close(Page::Trophies),
            Cmd::Settings(SettingsCommand::SaveButtonPrompts(choice)) => {
                self.prompt_choice.set(*choice)
            }
            Cmd::Settings(SettingsCommand::SaveLanguage(setting)) => {
                let mut lang = self.lang.borrow_mut();
                lang.set_language(setting);
                if let Some(window) = self.window.upgrade() {
                    lang.show(&window);
                }
            }
            _ => {}
        }
        self.redraw();
    }

    /// Carry out what an input on About, Fleet or the after-crash screen means; an after-crash
    /// button may start a game.
    fn page_effect(&self, effect: Effect) -> Cmd {
        let Some(window) = self.window.upgrade() else {
            return Cmd::Screen(Command::None);
        };
        match effect {
            Effect::None => {}
            Effect::Focus(index) => window.set_about_focus(index as i32),
            Effect::FleetFocus(index) => window.set_fleet_focus(index as i32),
            Effect::CrashFocus(index) => {
                window.set_crash_focus(index as i32);
                window.invoke_follow_focus();
            }
            Effect::Press(index) => return Cmd::Screen(self.press(index)),
            Effect::ServeHub => {
                self.redraw();
                return Cmd::ServeHub;
            }
            Effect::Scroll(steps) => window.invoke_scroll_about(steps),
            Effect::Close => {
                // B on the after-crash screen closes it alone.
                if self.crash.borrow_mut().take().is_none() {
                    *self.about.borrow_mut() = None;
                }
                self.redraw();
            }
        }
        Cmd::Screen(Command::None)
    }
}

/// Connect the window's callbacks to the screen, the pages and the first-run page; every
/// command goes to `run`, every first-run job to `jobs`.
fn wire(window: &AppWindow, ui: &Rc<Ui>, run: Rc<dyn Fn(Cmd)>, jobs: Rc<dyn Fn(Job)>) {
    window.on_input({
        let (ui, run, jobs) = (ui.clone(), run.clone(), jobs.clone());
        move |code| {
            if let Some(key) = Key::from_code(code) {
                ui.handle_key(key, run.as_ref(), jobs.as_ref());
            }
        }
    });
    window.on_clicked({
        let (ui, run) = (ui.clone(), run.clone());
        move |area, index| run(ui.click(area, index))
    });
    window.on_page_clicked({
        let ui = ui.clone();
        move |row, col| run(ui.page_click(row, col))
    });
    window.on_fr_clicked({
        let (ui, jobs) = (ui.clone(), jobs.clone());
        move |index| {
            if let Ok(index) = usize::try_from(index) {
                jobs(ui.first_do(|first| first.click(index)));
            }
        }
    });
    window.on_editor_clicked({
        let (ui, jobs) = (ui.clone(), jobs.clone());
        move |row, col| {
            if let (Ok(row), Ok(col)) = (usize::try_from(row), usize::try_from(col)) {
                jobs(ui.first_do(|first| first.editor_click(Grid::at(row, col))));
            }
        }
    });
    window.on_field_edited({
        let ui = ui.clone();
        move |text| {
            ui.first_do(|first| {
                first.edit_field(&text);
                Job::None
            });
        }
    });
    window.on_field_accepted({
        let ui = ui.clone();
        move |text| jobs(ui.first_do(|first| first.field(&text)))
    });
    ui.lang.borrow().show(window);
    show_fleet(window, ui.fleet.borrow().fleet(), &ui.lang.borrow().texts);
    ui.redraw();
}

/// Where one game's files are on this device.
struct Place {
    game: Game,
    install: PathBuf,
    user_dir: PathBuf,
    dump: Option<PathBuf>,
}

fn places(os: Os, vars: &Vars) -> Vec<Place> {
    let dirs = AppDirs::new(vars);
    let migrate = std::env::var_os("BB_SAVEDATA_DIRS").is_none();
    Game::ALL
        .into_iter()
        .filter_map(|game| {
            let install = dirs.install(game.key());
            let user_dir = load::user_dir(os, vars, &install).ok()?;
            if migrate && user_dir.is_dir() {
                let _ = saves::migrate_windows_slots(&user_dir);
            }
            Some(Place {
                game,
                dump: load::dump_dir(game, |k| std::env::var(k).ok(), Some(&dirs)),
                install,
                user_dir,
            })
        })
        .collect()
}

#[cfg(test)]
fn load_all(places: &[Place]) -> Vec<GameData> {
    load_all_from(places, None)
}

fn load_all_from(places: &[Place], config: Option<&Path>) -> Vec<GameData> {
    if places.is_empty() {
        return Game::ALL
            .into_iter()
            .map(|game| GameData {
                set_up: false,
                ..GameData::empty(game)
            })
            .collect();
    }
    let records = load_fleet_records(config);
    let os = Os::current();
    let device_name = pages_io::detected_profile(os).name;
    places
        .iter()
        .map(|p| {
            let mut data = load::game_data(p.game, &p.install, &p.user_dir, p.dump.as_deref());
            let bundle = load::bundle_of(&p.install);
            let here = load::local_record(&records, device_name, os, bundle.as_ref());
            data.warning = data
                .saves
                .first()
                .and_then(|s| load::warning_for(here.as_ref(), &records, &s.card));
            data
        })
        .collect()
}

/// `uncharted-universal` beside this program.
fn cli_path() -> PathBuf {
    let file = format!("uncharted-universal{}", std::env::consts::EXE_SUFFIX);
    std::env::current_exe()
        .ok()
        .and_then(|exe| exe.parent().map(|dir| dir.join(&file)))
        .unwrap_or_else(|| PathBuf::from(file))
}

/// Windows: start the command line (a console program) without opening a console window over
/// the launcher (`CREATE_NO_WINDOW`). Nothing to do elsewhere.
fn no_console_window(command: &mut std::process::Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = command;
}

/// The arguments of `uncharted-universal play` for `start`.
fn play_args(start: &Start) -> Vec<String> {
    let mut args = vec!["play".to_owned(), start.game.key().to_owned()];
    if let Some(keep) = start.keep {
        args.push("--keep".into());
        args.push(match keep {
            Keep::Server => "server".into(),
            Keep::Local => "local".into(),
        });
    }
    args
}

/// Extracts a `save-conflict` JSON event emitted by `uncharted-universal play` (9.01).
fn extract_conflict_event(
    stdout: &[u8],
    stderr: &[u8],
) -> Option<(Game, String, uncharted_core::savecard::SideBySide)> {
    for stream in [stdout, stderr] {
        let text = String::from_utf8_lossy(stream);
        for line in text.lines() {
            if let Some(found) = uncharted_core::relay::parse_conflict_event_with_phase(line) {
                return Some(found);
            }
        }
    }
    None
}

/// Detect the final game title played when an in-collection `LoadExec` switched titles mid-run
/// (`#686`): inspect CLI summary/executable lines in `stdout`/`stderr`, then `<install>/out/guest-argv.txt`.
fn detected_played_game(
    started: Game,
    install: Option<&Path>,
    stdout: &[u8],
    stderr: &[u8],
) -> Game {
    for stream in [stderr, stdout] {
        let text = String::from_utf8_lossy(stream);
        for line in text.lines().rev() {
            let trimmed = line.trim();
            for candidate in Game::ALL {
                if trimmed.starts_with(&format!("{} quit with exit status", candidate.name()))
                    || trimmed.contains(candidate.executable())
                {
                    return candidate;
                }
            }
        }
    }
    if let Some(install) = install {
        if let Ok(argv) = std::fs::read_to_string(install.join("out").join("guest-argv.txt")) {
            for candidate in Game::ALL {
                if argv.contains(candidate.executable()) {
                    return candidate;
                }
            }
        }
    }
    started
}

/// The status line after a run of the play command (`#669`: skip trailing `before play:` /
/// `after play:` relay progress lines so the actual failure surfaces).
fn run_status(game: Game, result: &std::io::Result<std::process::Output>) -> String {
    match result {
        Err(err) => format!("Could not start {}: {err}", cli_path().display()),
        Ok(out) if out.status.success() => format!("{} closed.", game.name()),
        Ok(out) => String::from_utf8_lossy(&out.stderr)
            .lines()
            .rev()
            .map(str::trim)
            .find(|l| {
                !l.is_empty()
                    && !l.starts_with("before play:")
                    && !l.starts_with("after play:")
                    && uncharted_core::relay::parse_conflict_event_with_phase(l).is_none()
            })
            .map(str::to_owned)
            .unwrap_or_else(|| {
                format!(
                    "{} stopped with exit status {}.",
                    game.name(),
                    out.status.code().unwrap_or(-1)
                )
            }),
    }
}

fn relay_status_line(
    program_present: bool,
    status: Result<uncharted_core::relay::RelayAccountStatus, String>,
) -> String {
    if !program_present {
        return NO_RELAY.to_owned();
    }
    match status {
        Ok(status) if status.configured => {
            let svc = status.service.map(|s| s.name()).unwrap_or("Save Relay");
            match status.account.as_deref().filter(|a| !a.is_empty()) {
                Some(account) => format!("Save sync ready ({svc}: {account})."),
                None => format!("Save sync ready ({svc})."),
            }
        }
        Ok(_) => "Save sync is not set up yet: saves stay on this device.".into(),
        Err(err) => {
            let err = err.trim().trim_end_matches('.');
            format!("Save sync unavailable ({err}): saves stay on this device.")
        }
    }
}

fn resolve_conflict(
    relay: &dyn uncharted_core::launch::Relay,
    game: Game,
    phase: &str,
    slot: u8,
    folder: &Path,
    keep: Keep,
) -> Result<uncharted_core::launch::Sync, String> {
    let res = if phase == "push" {
        relay.push(game, slot, folder, Some(keep))
    } else {
        relay.pull(game, slot, folder, Some(keep))
    };
    res.map_err(|e| e.to_string())
}

fn keep_result_status(
    game: Game,
    keep: Keep,
    result: Result<uncharted_core::launch::Sync, String>,
) -> (String, Option<uncharted_core::savecard::SideBySide>) {
    use uncharted_core::launch::Sync;
    match result {
        Ok(Sync::Done(_)) => (keep_status(game, keep), None),
        Ok(Sync::Offline) => (
            format!(
                "Save server is offline; keeping {} locally for {}.",
                match keep {
                    Keep::Server => "the synced save",
                    Keep::Local => "this device's save",
                },
                game.name()
            ),
            None,
        ),
        Ok(Sync::LocalOnly(msg)) => (msg.to_owned(), None),
        Ok(Sync::Conflict(pair)) => (
            format!("Save Relay still reports a conflict for {}.", game.name()),
            Some(*pair),
        ),
        Err(err) => (err, None),
    }
}

/// What the Saves page shows of every game: from disk where the game has a place, else empty.
fn saves_data(places: &[Place], backups: &std::path::Path) -> Vec<GameSaves> {
    Game::ALL
        .into_iter()
        .map(|game| match places.iter().find(|p| p.game == game) {
            Some(place) => pages_io::game_saves(game, &place.user_dir, backups),
            None => GameSaves::empty(game),
        })
        .collect()
}

/// The save folders save-relay syncs, where the runtime's benchmark reports are.
fn relay_dirs(places: &[Place]) -> Vec<PathBuf> {
    places
        .iter()
        .map(|p| saves::relay_saves_dir(&p.user_dir, p.game))
        .collect()
}

fn keep_status(game: Game, keep: Keep) -> String {
    let side = match keep {
        Keep::Server => "the synced",
        Keep::Local => "this device's",
    };
    format!("Keeping {side} save of {}.", game.name())
}

fn main() -> Result<(), slint::PlatformError> {
    // First, before any thread (Slint's and gilrs's included): the host's library injection
    // out of this process, so `uncharted-universal play` and the game never inherit it.
    uncharted_core::host_env::clean_process();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args = match parse_args(&args) {
        Ok(args) => args,
        Err(problem) => {
            eprintln!(
                "{problem}\nusage: uncharted-app [--play <u1|u2|u3> [-- <runtime arguments>]] | [--report [<output folder> | --output <path>]]"
            );
            std::process::exit(2);
        }
    };
    let os = Os::current();
    let vars = Vars::from_lookup(os, |k| std::env::var(k).ok());
    if args.report {
        let vars = match vars {
            Ok(vars) => vars,
            Err(err) => {
                eprintln!("uncharted-app --report: {err}");
                std::process::exit(1);
            }
        };
        match run_report(&vars, args.report_out.as_deref()) {
            Ok(summary) => {
                print!("{summary}");
                return Ok(());
            }
            Err(err) => {
                eprintln!("uncharted-app --report: {err}");
                std::process::exit(1);
            }
        }
    }
    let window = AppWindow::new()?;
    let (places, status, dirs) = match &vars {
        Ok(vars) => (
            places(os, vars),
            if work::desktop_relay().program.is_file() {
                "Checking save sync...".to_owned()
            } else {
                NO_RELAY.to_owned()
            },
            Some(AppDirs::new(vars)),
        ),
        Err(err) => {
            eprintln!("crash help is off: {err}");
            (Vec::new(), format!("Cannot find the saves: {err}"), None)
        }
    };
    let relay_status = Rc::new(RefCell::new(status.clone()));
    let conflict_phases = Rc::new(RefCell::new(HashMap::<Game, String>::new()));
    let folders = vars.as_ref().ok().map(|vars| Folders {
        dirs: AppDirs::new(vars),
        vars: vars.clone(),
    });
    let settings_file = dirs.as_ref().map(AppDirs::settings);
    let setting = settings_file
        .as_deref()
        .map(language::read_setting)
        .unwrap_or_default();
    let mut lang = Lang::new(setting, settings_file, sys_locale::get_locale());
    lang.reload(dirs.as_ref());
    // Where the first run works; without the folders there is nowhere to set up.
    let cx = vars.ok().map(|vars| work::Context::here(os, vars));
    let steam = setup::steam_command(os, false).is_some();
    let places = Rc::new(RefCell::new(places));
    let config = dirs.as_ref().map(|d| d.config.clone());
    let backups = dirs.as_ref().map(AppDirs::backups);
    let detected = pages_io::detected_profile(os);
    let prompt_choice = config
        .as_deref()
        .map(|path| settings_store::load(path).button_prompts)
        .unwrap_or_default();
    let last = config.as_deref().and_then(load::last_started);
    let screen = Screen::new(
        load_all_from(&places.borrow(), config.as_deref()),
        last,
        &status,
    );
    let ui = Rc::new(Ui {
        screen: RefCell::new(screen),
        shown: RefCell::new(Shown::Continue),
        lang: RefCell::new(lang),
        prompt_choice: Cell::new(prompt_choice),
        last_pad: Cell::default(),
        about: RefCell::default(),
        fleet: RefCell::new(FleetFocus::new(load_fleet(config.as_deref()))),
        crash: RefCell::default(),
        folders,
        window: window.as_weak(),
        pictures: RefCell::default(),
        now: Box::new(local_clock_now),
        offset: Box::new(local_offset),
        first: RefCell::new(None),
    });

    // A finished game run comes back from its thread through this channel, the hardware probe
    // through the second, the first run's jobs through the third, and Save Relay status /
    // conflict resolution through the fourth and fifth.
    type DoneRun = (
        Start,
        Game,
        bool,
        String,
        Option<(Game, String, uncharted_core::savecard::SideBySide)>,
    );
    let (done_tx, done_rx) = mpsc::channel::<DoneRun>();
    let (probe_tx, probe_rx) = mpsc::channel::<Result<String, String>>();
    let (event_tx, event_rx) = mpsc::channel::<firstrun::Event>();
    let relay_available = work::desktop_relay().program.is_file();
    let relay_configured = Rc::new(Cell::new(false));
    let (relay_tx, relay_rx) = mpsc::channel::<(
        bool,
        String,
        Vec<(Game, uncharted_core::savecard::SideBySide)>,
    )>();
    let (sign_out_tx, sign_out_rx) = mpsc::channel::<Result<(), String>>();
    let (keep_tx, keep_rx) =
        mpsc::channel::<(Game, Keep, Result<uncharted_core::launch::Sync, String>)>();
    let refresh_relay = {
        let relay_tx = relay_tx.clone();
        let places = places.clone();
        move || {
            let relay = work::desktop_relay();
            if relay.program.is_file() {
                let tx = relay_tx.clone();
                let targets: Vec<(Game, u8, PathBuf)> = places
                    .borrow()
                    .iter()
                    .filter(|p| p.install.is_dir())
                    .map(|p| {
                        let slot = saves::selected(&p.user_dir, p.game);
                        let dir = saves::relay_saves_dir(&p.user_dir, p.game);
                        (p.game, slot, dir)
                    })
                    .collect();
                std::thread::spawn(move || {
                    use uncharted_core::launch::{Relay, Sync};
                    use uncharted_core::relay::RelaySetup;
                    let status = relay.status().map_err(|e| firstrun::message(&e));
                    let configured = status.as_ref().is_ok_and(|s| s.configured);
                    let line = relay_status_line(true, status);
                    let mut pulled_conflicts = Vec::new();
                    if configured {
                        for (game, slot, dir) in targets {
                            if let Ok(Sync::Conflict(pair)) = relay.pull(game, slot, &dir, None) {
                                pulled_conflicts.push((game, *pair));
                            }
                        }
                    }
                    let _ = tx.send((configured, line, pulled_conflicts));
                });
            }
        }
    };
    refresh_relay();
    let run_args = args.run_args;

    let run: Rc<dyn Fn(Cmd)> = Rc::new({
        let (
            ui,
            places,
            config,
            cx,
            relay_status,
            relay_configured,
            conflict_phases,
            keep_tx,
            sign_out_tx,
            event_tx,
        ) = (
            ui.clone(),
            places.clone(),
            config.clone(),
            cx.clone(),
            relay_status.clone(),
            relay_configured.clone(),
            conflict_phases.clone(),
            keep_tx.clone(),
            sign_out_tx.clone(),
            event_tx.clone(),
        );
        move |command| match command {
            Cmd::Screen(Command::None)
            | Cmd::Saves(SavesCommand::None | SavesCommand::Back)
            | Cmd::Settings(
                SettingsCommand::None | SettingsCommand::Back | SettingsCommand::SaveLanguage(_),
            ) => {}
            Cmd::Screen(Command::Quit) => {
                let _ = slint::quit_event_loop();
            }
            Cmd::Screen(Command::Open(Page::Saves)) => match &backups {
                Some(backups) if !places.borrow().is_empty() => {
                    let game = ui.screen.borrow().current_game();
                    let mut vm = SavesVm::new(
                        saves_data(&places.borrow(), backups),
                        game,
                        &relay_status.borrow(),
                    );
                    vm.set_relay_account(relay_available, relay_configured.get());
                    ui.show(Shown::Saves(vm));
                }
                _ => {
                    ui.screen
                        .borrow_mut()
                        .set_status("Cannot find the saves on this device.");
                    ui.redraw();
                }
            },
            Cmd::Screen(Command::Open(Page::Settings)) => {
                let mut stored = config
                    .as_deref()
                    .map(settings_store::load)
                    .unwrap_or_default();
                ui.prompt_choice.set(stored.button_prompts);
                let mouse = ui
                    .folders
                    .as_ref()
                    .map(|folders| input_settings::load(&folders.dirs.data));
                let mouse_error = match mouse {
                    Some(Ok(mouse)) => {
                        stored.mouse = mouse;
                        None
                    }
                    Some(Err(err)) => Some(format!("Could not read input.ini: {err}")),
                    None => None,
                };
                let tune = config
                    .as_deref()
                    .and_then(pages_io::load_cache)
                    .and_then(|probe| {
                        pages_io::tune_from(
                            &probe,
                            &pages_io::read_reports(&relay_dirs(&places.borrow())),
                        )
                        .ok()
                    });
                stored.ui_language = ui.lang.borrow().setting.clone();
                let mut vm = SettingsVm::new(stored, detected, tune);
                if let Some(err) = mouse_error {
                    vm.set_status(&err);
                }
                ui.show(Shown::Settings(vm));
            }
            Cmd::Screen(Command::Open(Page::Trophies)) => {
                let current = ui.screen.borrow().current_game();
                let clock = Clock {
                    now: (ui.now)(),
                    offset: &*ui.offset,
                };
                let games: Vec<load::GameTrophies> = Game::ALL
                    .into_iter()
                    .map(
                        |game| match places.borrow().iter().find(|p| p.game == game) {
                            Some(place) => load::trophies_of(game, &place.install, &place.user_dir),
                            None => load::empty_trophies(game),
                        },
                    )
                    .collect();
                ui.show(Shown::Trophies(TrophiesVm::new(games, current, &clock)));
            }
            Cmd::Screen(Command::Open(Page::About | Page::Fleet)) => {
                // Intercepted in `Ui::opened`.
            }
            Cmd::Screen(Command::SetUp(game)) => {
                if cx.is_some() {
                    ui.open_first(Some(game), steam);
                } else {
                    ui.screen
                        .borrow_mut()
                        .set_status("Cannot set up: this device's folders are unknown.");
                    ui.redraw();
                }
            }
            Cmd::Screen(Command::Keep { game, keep }) => {
                let relay = work::desktop_relay();
                let place = places.borrow().iter().find(|p| p.game == game).map(|p| {
                    let slot = saves::selected(&p.user_dir, game);
                    let folder = saves::relay_saves_dir(&p.user_dir, game);
                    (slot, folder)
                });
                if relay.program.is_file() {
                    if let Some((slot, folder)) = place {
                        let phase = conflict_phases
                            .borrow()
                            .get(&game)
                            .cloned()
                            .unwrap_or_else(|| "pull".into());
                        ui.screen.borrow_mut().set_status(&format!(
                            "Applying your save choice for {}...",
                            game.name()
                        ));
                        ui.redraw();
                        let tx = keep_tx.clone();
                        std::thread::spawn(move || {
                            let res = resolve_conflict(&relay, game, &phase, slot, &folder, keep);
                            let _ = tx.send((game, keep, res));
                        });
                        return;
                    }
                }
                let mut screen = ui.screen.borrow_mut();
                screen.restore_conflict(game, None);
                screen
                    .set_status("Save sync is unavailable; choose again when Save Relay is ready.");
                drop(screen);
                ui.redraw();
            }
            Cmd::Screen(Command::Start(start)) => {
                let places = places.borrow();
                let place = places.iter().find(|p| p.game == start.game);
                if let (Some(slot), Some(place)) = (start.slot, place) {
                    if let Err(err) = saves::select(&place.user_dir, start.game, slot) {
                        ui.screen
                            .borrow_mut()
                            .set_status(&format!("Could not choose slot {slot}: {err}"));
                        ui.redraw();
                        return;
                    }
                }
                if let Some(place) = place {
                    let _ = std::fs::remove_file(place.install.join("out").join("guest-argv.txt"));
                }
                if let Some(config) = &config {
                    let _ = load::remember_started(config, start.game);
                }
                let install_dir = place.map(|p| p.install.clone());
                let args = play::with_run_args(play_args(&start), &run_args);
                let Some(child) = ui.begin(&start, &cli_path(), &args) else {
                    return;
                };
                let done = done_tx.clone();
                let logs = ui.folders.as_ref().map(|f| f.dirs.logs());
                std::thread::spawn(move || {
                    let result = match &logs {
                        Some(logs) => {
                            let mut child = child;
                            child.wait().map(|status| std::process::Output {
                                status,
                                stdout: Vec::new(),
                                stderr: std::fs::read(logs.join(RUN_LOG)).unwrap_or_default(),
                            })
                        }
                        None => child.wait_with_output(),
                    };
                    let played_game = match &result {
                        Ok(out) => detected_played_game(
                            start.game,
                            install_dir.as_deref(),
                            &out.stdout,
                            &out.stderr,
                        ),
                        Err(_) => start.game,
                    };
                    let ok = result.as_ref().is_ok_and(|out| out.status.success());
                    let conflict = result
                        .as_ref()
                        .ok()
                        .and_then(|out| extract_conflict_event(&out.stdout, &out.stderr));
                    let status = match &conflict {
                        Some((conflict_game, _, _)) => {
                            format!("Two saves of {} need your choice.", conflict_game.name())
                        }
                        None => run_status(played_game, &result),
                    };
                    let _ = done.send((start, played_game, ok, status, conflict));
                });
            }
            Cmd::Saves(SavesCommand::RelaySignIn) => {
                ui.open_save_sync();
            }
            Cmd::Saves(SavesCommand::RelaySignOut) => {
                if let Shown::Saves(vm) = &mut *ui.shown.borrow_mut() {
                    vm.set_status("Signing out of Save Relay...");
                }
                ui.redraw();
                let tx = sign_out_tx.clone();
                std::thread::spawn(move || {
                    use uncharted_core::relay::RelaySetup;
                    let res = work::desktop_relay()
                        .sign_out()
                        .map_err(|e| firstrun::message(&e));
                    let _ = tx.send(res);
                });
            }
            Cmd::Saves(command) => {
                let places = places.borrow();
                let Some(backups) = &backups else {
                    return;
                };
                {
                    let mut shown = ui.shown.borrow_mut();
                    let Shown::Saves(vm) = &mut *shown else {
                        return;
                    };
                    let game = vm.current_game();
                    let status = match places.iter().find(|p| p.game == game) {
                        Some(place) => {
                            pages_io::run(&command, &place.user_dir, backups, local_clock_now())
                                .unwrap_or_else(|err| format!("Could not do that: {err}"))
                        }
                        None => "Cannot find the saves of this game on this device.".to_owned(),
                    };
                    vm.reload(saves_data(&places, backups));
                    vm.set_status(&status);
                }
                // The Continue screen shows the active slot too.
                ui.screen
                    .borrow_mut()
                    .reload(load_all_from(&places, config.as_deref()));
                ui.redraw();
            }
            Cmd::Settings(SettingsCommand::Save(stored)) => {
                let saved = match &config {
                    Some(config) => settings_store::save(config, &stored)
                        .and_then(|()| {
                            let folders = ui.folders.as_ref().ok_or_else(|| {
                                std::io::Error::other("no input settings folder on this device")
                            })?;
                            input_settings::save(&folders.dirs.data, stored.mouse)
                        })
                        .map_err(|e| e.to_string()),
                    None => Err("no settings folder on this device".to_owned()),
                };
                if let Err(err) = saved {
                    if let Shown::Settings(vm) = &mut *ui.shown.borrow_mut() {
                        vm.set_status(&format!("Could not save the settings: {err}"));
                    }
                }
                ui.redraw();
            }
            Cmd::Settings(SettingsCommand::SaveButtonPrompts(choice)) => {
                let result = config
                    .as_deref()
                    .ok_or_else(|| std::io::Error::other("no settings folder on this device"))
                    .and_then(|path| settings_store::set_button_prompts(path, choice));
                if let Err(err) = result {
                    if let Shown::Settings(vm) = &mut *ui.shown.borrow_mut() {
                        vm.set_status(&format!("Could not save the settings: {err}"));
                    }
                    ui.redraw();
                }
            }
            Cmd::Settings(SettingsCommand::Tune) => {
                let probe = probe_tx.clone();
                let first_game = places.borrow().first().map(|p| p.game);
                let bench_secs = pages_io::tune_benchmark_seconds(
                    std::env::var("BB_TUNE_BENCHMARK").ok().as_deref(),
                );
                let has_reports = !pages_io::read_reports(&relay_dirs(&places.borrow())).is_empty();
                let should_bench = bench_secs.is_some()
                    && first_game.is_some()
                    && pages_io::cli_path().is_file()
                    && (!has_reports || std::env::var_os("BB_TUNE_BENCHMARK").is_some());
                if should_bench {
                    if let Shown::Settings(vm) = &mut *ui.shown.borrow_mut() {
                        vm.set_status("Running benchmark and hardware probe...");
                    }
                    ui.redraw();
                }
                std::thread::spawn(move || {
                    if should_bench {
                        if let (Some(game), Some(secs)) = (first_game, bench_secs) {
                            let _ = pages_io::benchmark_command(game, secs).status();
                        }
                    }
                    let _ = probe.send(pages_io::run_probe());
                });
            }
            Cmd::ServeHub => {
                ui.open_serve_hub();
                if let Some(cx) = &cx {
                    work::start(Job::ServeHub { stop_after: None }, cx, event_tx.clone());
                }
            }
            Cmd::Trophies(_) => {}
        }
    });
    let jobs: Rc<dyn Fn(Job)> = Rc::new({
        let (ui, places, cx, refresh_relay) = (
            ui.clone(),
            places.clone(),
            cx.clone(),
            refresh_relay.clone(),
        );
        move |job| match job {
            Job::None => {}
            Job::EditField => {
                if let Some(window) = ui.window.upgrade() {
                    window.invoke_focus_field();
                }
            }
            Job::OpenUrl(url) => {
                if let Err(err) = play::open_url(&url) {
                    eprintln!("could not open {url}: {err}");
                }
            }
            Job::Finish { start_steam } => {
                if start_steam {
                    work::start_steam(os);
                }
                *ui.first.borrow_mut() = None;
                // Installs and the noted dump folder may have changed: load the cards again.
                if let Some(cx) = &cx {
                    *places.borrow_mut() = self::places(os, &cx.vars);
                }
                let games = load_all_from(
                    &places.borrow(),
                    cx.as_ref().map(|c| c.dirs.config.as_path()),
                );
                ui.screen.borrow_mut().reload(games);
                ui.lang.borrow_mut().reload(cx.as_ref().map(|c| &c.dirs));
                *ui.fleet.borrow_mut() =
                    FleetFocus::new(load_fleet(cx.as_ref().map(|c| c.dirs.config.as_path())));
                if let Some(w) = ui.window.upgrade() {
                    ui.lang.borrow().show(&w);
                    show_fleet(&w, ui.fleet.borrow().fleet(), &ui.lang.borrow().texts);
                }
                refresh_relay();
                ui.redraw();
            }
            job => {
                if let Some(cx) = &cx {
                    work::start(job, cx, event_tx.clone());
                }
            }
        }
    });
    wire(&window, &ui, run.clone(), jobs.clone());
    if cx.as_ref().is_some_and(|cx| setup::is_first_run(&cx.dirs)) {
        ui.open_first(None, steam);
    }

    // A run the app started but did not see end (closed, or left by Game Mode).
    let unfinished = ui
        .folders
        .as_ref()
        .and_then(|folders| after_crash::unfinished(&folders.dirs.logs()));
    let crash_up = unfinished.is_some_and(|game| ui.run_ended(game));
    if let Some(game) = start_now(args.play, crash_up) {
        run(Cmd::Screen(Command::Start(Start {
            game,
            slot: None,
            keep: None,
        })));
    }

    // Poll the controller, the game run, the probe and the first run's jobs on the UI thread;
    // all are cheap to drain.
    let mut controller = Controller::new();
    let timer = slint::Timer::default();
    timer.start(
        slint::TimerMode::Repeated,
        Duration::from_millis(16),
        move || {
            if let Ok((started, played_game, ok, status, conflict)) = done_rx.try_recv() {
                let games = load_all_from(&places.borrow(), config.as_deref());
                let mut screen = ui.screen.borrow_mut();
                screen.reload(games);
                screen.finished(&status);
                let had_conflict = conflict.is_some();
                if let Some((conflict_game, phase, pair)) = conflict {
                    let pending = (phase == "pull").then_some(Start {
                        keep: None,
                        ..started
                    });
                    conflict_phases.borrow_mut().insert(conflict_game, phase);
                    screen.set_conflict_with_start(conflict_game, pair, pending);
                }
                drop(screen);
                ui.redraw();
                ui.finish_run(played_game, ok, had_conflict, &status);
            }
            if let Ok((game, keep, res)) = keep_rx.try_recv() {
                let settled = matches!(
                    res,
                    Ok(uncharted_core::launch::Sync::Done(_)
                        | uncharted_core::launch::Sync::LocalOnly(_))
                );
                let (status, still_conflict) = keep_result_status(game, keep, res);
                let games = load_all_from(&places.borrow(), config.as_deref());
                let mut screen = ui.screen.borrow_mut();
                screen.reload(games);
                screen.set_status(&status);
                if settled {
                    screen.conflict_resolved(game);
                    conflict_phases.borrow_mut().remove(&game);
                } else {
                    screen.restore_conflict(game, still_conflict);
                }
                drop(screen);
                ui.redraw();
            }
            if let Ok((configured, line, pulled_conflicts)) = relay_rx.try_recv() {
                relay_configured.set(configured);
                *relay_status.borrow_mut() = line.clone();
                let games = load_all_from(&places.borrow(), config.as_deref());
                let mut screen = ui.screen.borrow_mut();
                screen.reload(games);
                screen.set_status(&line);
                for (conflict_game, pair) in pulled_conflicts {
                    conflict_phases
                        .borrow_mut()
                        .insert(conflict_game, "pull".into());
                    screen.set_conflict(conflict_game, pair);
                }
                drop(screen);
                if let Shown::Saves(vm) = &mut *ui.shown.borrow_mut() {
                    vm.set_relay(&line);
                    vm.set_relay_account(relay_available, configured);
                }
                ui.redraw();
            }
            if let Ok(res) = sign_out_rx.try_recv() {
                match res {
                    Ok(()) => {
                        relay_configured.set(false);
                        if let Shown::Saves(vm) = &mut *ui.shown.borrow_mut() {
                            vm.set_relay_account(relay_available, false);
                            vm.set_status("Signed out of Save Relay.");
                        }
                        refresh_relay();
                    }
                    Err(err) => {
                        if let Shown::Saves(vm) = &mut *ui.shown.borrow_mut() {
                            vm.set_status(&err);
                        }
                    }
                }
                ui.redraw();
            }
            if let Ok(probe) = probe_rx.try_recv() {
                let result = probe.and_then(|text| {
                    let tuned = pages_io::tune_from(
                        &text,
                        &pages_io::read_reports(&relay_dirs(&places.borrow())),
                    );
                    if let (Ok(_), Some(config)) = (&tuned, &config) {
                        let _ = pages_io::save_cache(config, &text);
                    }
                    tuned
                });
                let save_cmd = if let Shown::Settings(vm) = &mut *ui.shown.borrow_mut() {
                    vm.tuned(result)
                } else {
                    SettingsCommand::None
                };
                if !matches!(save_cmd, SettingsCommand::None) {
                    run(Cmd::Settings(save_cmd));
                }
                ui.redraw();
            }
            while let Ok(event) = event_rx.try_recv() {
                jobs(ui.first_do(|first| first.event(event)));
            }
            let Some(controller) = controller.as_mut() else {
                return;
            };
            for input in controller.poll() {
                ui.pad_input(input, run.as_ref(), jobs.as_ref());
            }
        },
    );

    window.run()
}

fn play_environment(
    mut extra: std::collections::BTreeMap<String, String>,
    choice: prompts::Choice,
) -> std::collections::BTreeMap<String, String> {
    if let prompts::Choice::Fixed(_) = choice {
        extra.insert("BB_BUTTON_PROMPTS".into(), choice.id().into());
    }
    extra
}

#[cfg(test)]
mod tests {
    use super::*;
    use i_slint_backend_testing::ElementHandle;
    use slint::Model;

    fn shows(window: &AppWindow, label: &str) -> bool {
        !ElementHandle::find_by_accessible_label(window, label)
            .collect::<Vec<_>>()
            .is_empty()
    }

    /// One headless Slint run of the page: the window built from `ui/app.slint`, drawn from the
    /// view model, driven through its own callbacks.
    #[test]
    fn headless_run_of_the_page() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let mut games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        games[1].saves.push(screen::SaveEntry {
            slot: 2,
            card: uncharted_core::savecard::SaveCard {
                game: Game::U2,
                slot: "SAVEDATA02".into(),
                picture: Some(b"not a png".to_vec()),
                title: Some("Synthetic title".into()),
                detail: None,
                saved_unix: 1_794_518_040,
                play_time_secs: None,
                device: None,
                build_id: None,
            },
        });
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let commands = commands.clone();
            move |c| commands.borrow_mut().push(c)
        });
        wire(&window, &ui, run, Rc::new(|_| {}));
        assert_eq!(window.get_mode(), 0);

        // Opens on Uncharted 2 (the only save), focus on Continue.
        assert_eq!(window.get_current_game(), 1);
        let card = window.get_card();
        assert_eq!(card.title, "Synthetic title");
        assert_eq!(
            card.lines.iter().collect::<Vec<_>>(),
            [SharedString::from("Saved today 21:14")]
        );
        // The bytes are not a PNG: no picture, and no crash.
        assert!(!card.has_picture);
        let actions: Vec<_> = window.get_actions().iter().collect();
        assert_eq!(actions.len(), 2);
        assert_eq!(
            (actions[0].label.as_str(), actions[0].hint.as_str()),
            ("Continue", "A")
        );
        assert_eq!(window.get_status(), NO_RELAY);
        assert_eq!((window.get_focus_row(), window.get_focus_index()), (0, 0));

        // Right, then down to the pages, through the window's own `input` callback.
        window.invoke_input(3);
        assert_eq!(window.get_focus_index(), 1);
        window.invoke_input(1);
        assert_eq!((window.get_focus_row(), window.get_focus_index()), (1, 1));
        window.invoke_input(6);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Screen(Command::Open(Page::Settings)))
        );

        // RB to Uncharted 3: no save, Play only; A starts it.
        window.invoke_input(9);
        assert_eq!(window.get_current_game(), 2);
        assert_eq!(window.get_card().title, "Uncharted 3");
        window.invoke_input(6);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Screen(Command::Start(Start {
                game: Game::U3,
                slot: None,
                keep: None,
            })))
        );

        // A click on the strip, then B opens the quit prompt.
        window.invoke_clicked(2, 1);
        assert_eq!(window.get_current_game(), 1);
        window.invoke_input(7);
        assert_eq!(window.get_overlay(), 1);
        window.invoke_clicked(5, 0);
        assert_eq!(commands.borrow().last(), Some(&Cmd::Screen(Command::Quit)));
    }

    /// The Saves and Settings pages in the same headless window: drawn, driven by keys and
    /// clicks, and B back to the Continue screen on the page's button.
    #[test]
    fn headless_run_of_the_saves_and_settings_pages() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let commands = commands.clone();
            move |c| commands.borrow_mut().push(c)
        });
        wire(&window, &ui, run, Rc::new(|_| {}));
        assert_eq!(window.get_page(), 0);

        // Saves: Uncharted 2 with a save in slot 1 and one backup.
        let mut data: Vec<GameSaves> = Game::ALL.into_iter().map(GameSaves::empty).collect();
        data[1].slots[0].used = true;
        data[1].slots[0].saved_unix = 1_794_518_040;
        data[1].backups = vec![vm::saves::stamp(1_794_500_000, 1)];
        ui.show(Shown::Saves(SavesVm::new(data, Game::U2, NO_RELAY)));
        assert_eq!(window.get_page(), 1);
        assert_eq!(window.get_page_game(), 1);
        let slots: Vec<_> = window.get_save_slots().iter().collect();
        assert_eq!(slots[0].title, "Slot 1");
        assert_eq!(slots[0].mark, "Active");
        assert_eq!(
            slots[0].buttons.iter().collect::<Vec<_>>(),
            ["Active", "Copy to slot 2", "Back up", "Delete"]
        );
        assert_eq!(window.get_save_backups().row_count(), 1);
        assert!(window
            .get_saves_relay()
            .starts_with("save-relay syncs the active slot of Uncharted 2: Slot 1."));
        window.invoke_input(3);
        assert_eq!((window.get_page_row(), window.get_page_col()), (0, 1));
        window.invoke_input(6);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Saves(SavesCommand::Copy {
                game: Game::U2,
                from: 1,
                to: 2
            }))
        );
        // Delete asks; the prompt's Keep button closes it.
        window.invoke_page_clicked(0, 3);
        assert!(window
            .get_saves_confirm()
            .starts_with("Delete the saves in slot 1"));
        window.invoke_page_clicked(-2, 1);
        assert_eq!(window.get_saves_confirm(), "");
        // B: back on the Saves button.
        window.invoke_input(7);
        assert_eq!(window.get_page(), 0);
        assert_eq!((window.get_focus_row(), window.get_focus_index()), (1, 0));

        // Settings, not tuned yet, on the desktop profile.
        let desktop = uncharted_core::profile::by_id("desktop").unwrap();
        let settings = SettingsVm::new(vm::settings::Stored::default(), desktop, None);
        ui.show(Shown::Settings(settings));
        assert_eq!(window.get_page(), 2);
        let cards: Vec<_> = window.get_tune_cards().iter().collect();
        assert_eq!(cards.len(), 3);
        assert_eq!(cards[1].title, "Balanced 60");
        assert!(cards[1].in_use);
        let choices: Vec<_> = window.get_choices().iter().collect();
        assert_eq!(choices.len(), vm::settings::Choice::ALL.len());
        assert_eq!(
            (choices[1].label.as_str(), choices[1].value.as_str()),
            ("Frame rate", "60 FPS")
        );
        // An arrow at the end of its range is left out, not greyed: the window draws one "<"
        // per row that can step back and one ">" per row that can step on, and no more. The
        // window is made tall enough that every row is on screen, where the search looks.
        window
            .window()
            .set_size(slint::LogicalSize::new(1280.0, 1600.0));
        let arrows = |window: &AppWindow, text: &str| {
            ElementHandle::find_by_accessible_label(window, text).count()
        };
        let can = |window: &AppWindow| {
            let rows: Vec<_> = window.get_choices().iter().collect();
            (
                rows.iter().filter(|c| !c.checkbox && c.can_prev).count(),
                rows.iter().filter(|c| !c.checkbox && c.can_next).count(),
            )
        };
        assert!(choices[1].can_prev && !choices[1].can_next);
        assert!(choices.iter().any(|c| !c.checkbox && !c.can_prev));
        assert_eq!((arrows(&window, "<"), arrows(&window, ">")), can(&window));
        // A click on the frame rate's "<" saves 30 (desktop offers [30, 60] per #152).
        window.invoke_page_clicked(3, 0);
        assert_eq!(window.get_choices().row_data(1).unwrap().value, "30 FPS");
        let frame_rate = window.get_choices().row_data(1).unwrap();
        assert!(!frame_rate.can_prev && frame_rate.can_next);
        assert_eq!((arrows(&window, "<"), arrows(&window, ">")), can(&window));
        assert!(matches!(
            commands.borrow().last(),
            Some(Cmd::Settings(SettingsCommand::Save(stored))) if stored.frame_rate == "30"
        ));
        // The raw mouse checkbox and sensitivity share mouse, keyboard and controller handling.
        let raw_idx = vm::settings::Choice::ALL
            .iter()
            .position(|c| *c == vm::settings::Choice::RawMouse)
            .unwrap();
        let aim_idx = vm::settings::Choice::ALL
            .iter()
            .position(|c| *c == vm::settings::Choice::AimSensitivity)
            .unwrap();
        assert!(choices[raw_idx].checkbox && !choices[raw_idx].checked);
        assert_eq!(choices[aim_idx].value, "1.00");
        window.invoke_page_clicked((2 + raw_idx) as i32, 1);
        assert!(window.get_choices().row_data(raw_idx).unwrap().checked);
        window.invoke_page_clicked((2 + aim_idx) as i32, 1);
        assert_eq!(
            window.get_choices().row_data(aim_idx).unwrap().value,
            "1.01"
        );
        assert!(
            matches!(commands.borrow().last(), Some(Cmd::Settings(SettingsCommand::Save(stored)))
            if stored.mouse.raw && stored.mouse.sensitivity() == "1.01")
        );
        window.invoke_page_clicked(1, 0);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Settings(SettingsCommand::Tune))
        );
        assert!(window.get_tuning());
        // The page's Back button.
        window.invoke_page_clicked(-3, 0);
        assert_eq!(window.get_page(), 0);
        assert_eq!((window.get_focus_row(), window.get_focus_index()), (1, 1));
    }

    /// The Saves page's rows are not squeezed to a sliver: opened before Settings was ever
    /// drawn, the hidden Settings layout capped the list at the Tune button's width. The slot and
    /// backup titles get their full width at several window sizes.
    #[test]
    fn saves_rows_fill_the_page_width() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        wire(&window, &ui, Rc::new(|_| {}), Rc::new(|_| {}));
        let mut data: Vec<GameSaves> = Game::ALL.into_iter().map(GameSaves::empty).collect();
        data[1].slots[0].used = true;
        data[1].slots[0].saved_unix = 1_794_518_040;
        data[1].backups = vec![vm::saves::stamp(1_794_500_000, 1)];
        ui.show(Shown::Saves(SavesVm::new(data, Game::U2, NO_RELAY)));
        let mut titles: Vec<_> = window.get_save_slots().iter().map(|r| r.title).collect();
        titles.push(window.get_save_backups().row_data(0).unwrap().title);
        for (w, h) in [(1600, 900), (640, 400), (900, 1000), (3440, 1440)] {
            window
                .window()
                .set_size(slint::LogicalSize::new(w as f32, h as f32));
            for label in titles.iter().map(|t| t.as_str()) {
                let text = ElementHandle::find_by_accessible_label(&window, label)
                    .next()
                    .unwrap_or_else(|| panic!("{label} not drawn at {w}x{h}"));
                let size = text.size();
                assert!(
                    size.width >= 30.0,
                    "{label} squeezed to {}px at {w}x{h}",
                    size.width
                );
            }
        }
    }

    /// One headless Slint run of the first-run page: the client path through the window's own
    /// callbacks, as far as a job leaves the UI thread.
    #[test]
    fn headless_run_of_the_first_run() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let seen = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let commands = commands.clone();
            move |c| commands.borrow_mut().push(c)
        });
        let jobs: Rc<dyn Fn(Job)> = Rc::new({
            let seen = seen.clone();
            move |j| seen.borrow_mut().push(j)
        });
        wire(&window, &ui, run, jobs.clone());
        ui.open_first(None, true);
        assert_eq!(window.get_mode(), 1);
        assert_eq!(window.get_page(), 0);
        assert_eq!(window.get_fr_step(), "Step 1 of 5");
        assert_eq!(window.get_fr_options().row_count(), 3);
        assert_eq!(window.get_fr_focus(), 0);

        // Down, A: the client path looks for hubs.
        window.invoke_input(1);
        assert_eq!(window.get_fr_focus(), 1);
        window.invoke_input(6);
        assert_eq!(seen.borrow().last(), Some(&Job::Discover));
        assert!(commands.borrow().is_empty());
        jobs(ui.first_do(|f| f.event(firstrun::Event::Hubs(Ok(Vec::new())))));
        assert_eq!(window.get_fr_options().row_count(), 1);
        assert_ne!(window.get_fr_field(), "");
        window.invoke_fr_clicked(0);
        assert_eq!(seen.borrow().last(), Some(&Job::EditField));

        // The address typed, then the code from the keyboard's digits.
        window.invoke_field_accepted("192.168.1.20:47210".into());
        assert_eq!(window.get_fr_title(), "Pair with 192.168.1.20:47210");
        assert_eq!(window.get_fr_code().row_count(), 6);
        window.invoke_input(7); // Back from pairing to the address field.
        jobs(ui.first_do(|f| f.event(firstrun::Event::Hubs(Ok(Vec::new())))));
        assert_eq!(window.get_fr_field_text(), "192.168.1.20:47210");
        ui.pad_input(
            PadInput {
                input: Input::Activate,
                style: prompts::Style::Xbox,
            },
            &|_| {},
            &|_| {},
        );
        assert_eq!(window.get_fr_editor_text(), "192.168.1.20:47210");
        window.invoke_editor_clicked(4, 0); // erase final character
        window.invoke_editor_clicked(0, 8); // append 9
        window.invoke_editor_clicked(4, 1); // commit through production callback
        window.invoke_input(7);
        jobs(ui.first_do(|f| f.event(firstrun::Event::Hubs(Ok(Vec::new())))));
        assert_eq!(window.get_fr_field_text(), "192.168.1.20:47219");
        // Cancel must not replace the committed value with the edited buffer.
        ui.pad_input(
            PadInput {
                input: Input::Activate,
                style: prompts::Style::Xbox,
            },
            &|_| {},
            &|_| {},
        );
        window.invoke_editor_clicked(0, 0);
        window.invoke_input(7);
        assert_eq!(window.get_fr_field_text(), "192.168.1.20:47219");
        window.invoke_field_accepted("192.168.1.20:47210".into());
        for code in [21, 22, 23, 24, 25, 26] {
            window.invoke_input(code);
        }
        window.invoke_input(30);
        window.invoke_input(29);
        assert_eq!(
            window.get_fr_code().iter().collect::<Vec<_>>(),
            ["1", "2", "3", "4", "5", "9"].map(SharedString::from)
        );
        window.invoke_input(6);
        assert!(matches!(
            seen.borrow().last(),
            Some(Job::PairPull { code, .. }) if code == "123459"
        ));
        assert_eq!(window.get_fr_step(), "Step 3 of 5");
        assert!(window.get_fr_options().row_count() == 0);

        // A failed pull returns to the code; B, B, B leaves for the Continue screen.
        ui.first_do(|f| f.event(firstrun::Event::Pulled(Err("no".into()))));
        assert_eq!(window.get_fr_error(), "No.");
        window.invoke_input(7);
        window.invoke_input(7);
        window.invoke_input(7);
        assert_eq!(
            seen.borrow().last(),
            Some(&Job::Finish { start_steam: false })
        );
        // No key reached the Continue screen or a page while the first run was open.
        assert!(commands.borrow().is_empty());
    }

    // The testing backend, and with it Slint's translation choice, is per thread: this test's
    // language switches do not reach the one above.
    #[test]
    fn about_and_the_language_button_in_the_window() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let dir = std::env::temp_dir().join(format!("uncharted-app-ui-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let file = dir.join("settings.json");
        let games = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            lang: RefCell::new(Lang::new(
                String::new(),
                Some(file.clone()),
                Some("ko_KR".into()),
            )),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            shown: RefCell::new(Shown::Continue),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let commands = commands.clone();
            let ui = ui.clone();
            move |c| {
                commands.borrow_mut().push(c.clone());
                if let Cmd::Screen(Command::Open(Page::Settings)) = c {
                    let desktop = uncharted_core::profile::by_id("desktop").unwrap();
                    let stored = vm::settings::Stored {
                        ui_language: ui.lang.borrow().setting.clone(),
                        ..Default::default()
                    };
                    ui.show(Shown::Settings(SettingsVm::new(stored, desktop, None)));
                }
            }
        });
        wire(&window, &ui, run, Rc::new(|_| {}));

        // Automatic with an unsupported locale is English. The Slint notice is on About only.
        assert_eq!(window.get_page(), 0);
        assert!(!shows(&window, "Built with Slint"));
        assert_eq!(
            window.get_shipped_licences().row_count(),
            vm::about::SHIPPED.len()
        );

        // Down to the page row, right to About, A: About opens, focus on Back.
        window.invoke_input(1);
        for _ in 0..3 {
            window.invoke_input(3);
        }
        window.invoke_input(6);
        assert_eq!(window.get_page(), ABOUT_PAGE);
        assert_eq!(window.get_about_focus(), 0);
        assert!(
            commands
                .borrow()
                .iter()
                .all(|c| *c == Cmd::Screen(Command::None)),
            "About opens in the window"
        );
        // Only what is on screen is found: the top of About, not yet its end.
        assert!(shows(&window, "Patches"));
        assert!(!shows(&window, "Built with Slint"));
        // Down scrolls to the end (and stops there); the Slint notice is at the bottom.
        for _ in 0..40 {
            window.invoke_input(1);
        }
        assert!(shows(&window, "Built with Slint"));
        assert!(!shows(&window, "Patches"));
        window.invoke_input(0);
        assert!(shows(&window, "Back"), "the Back button stays on screen");
        // A on Back: the Continue screen, focus still on About.
        window.invoke_input(6);
        assert_eq!(window.get_page(), 0);
        assert_eq!((window.get_focus_row(), window.get_focus_index()), (1, 3));

        // Open Settings and move down to the Language row; Right steps Automatic -> English ->
        // Spanish, Slint's own texts and the Continue screen follow, and the choice is saved.
        window.invoke_input(2);
        window.invoke_input(2);
        window.invoke_input(6);
        assert_eq!(window.get_page(), 2);
        let language_row = 2 + vm::settings::Choice::ALL
            .iter()
            .position(|c| *c == vm::settings::Choice::Language)
            .unwrap();
        for _ in 0..language_row {
            window.invoke_input(1);
        }
        window.invoke_input(3);
        assert_eq!(language::read_setting(&file), "en");
        window.invoke_input(3);
        assert_eq!(language::read_setting(&file), "es");
        // Back to Continue screen, then open About to verify Slint texts are in Spanish.
        window.invoke_input(7);
        assert_eq!(window.get_page(), 0);
        assert!(
            shows(&window, "Ajustes") || shows(&window, "Jugar") || shows(&window, "Configuración")
        );
        window.invoke_input(3);
        window.invoke_input(3);
        window.invoke_input(6);
        assert_eq!(window.get_page(), ABOUT_PAGE);
        assert!(shows(&window, "Volver"), "Slint texts are in Spanish");
        assert!(!shows(&window, "Back"));
        let roles = window.get_shipped_licences();
        assert_eq!(
            roles.row_data(0).unwrap().role,
            "Motor gráfico (nuestro fork, en gpu/)"
        );

        // The after-crash screen speaks the chosen language, the d-pad moves its focus, and
        // B closes it alone.
        *ui.crash.borrow_mut() = Some(Crash {
            focus: CrashFocus::new(3),
            run: AfterCrash {
                game: Game::U2,
                chapter: None,
                crash: "boom".into(),
                known: None,
            },
            note: String::new(),
        });
        ui.redraw();
        let heading = Texts::new(Language::Spanish).tr("The game stopped");
        assert_eq!(window.get_page(), CRASH_PAGE);
        assert_eq!(window.get_crash_heading(), heading);
        assert!(shows(&window, &heading));
        assert_eq!(window.get_crash_buttons().row_count(), 3);
        window.invoke_input(1);
        assert_eq!(window.get_crash_focus(), 1);
        window.invoke_input(7);
        assert_eq!(window.get_page(), ABOUT_PAGE);
        assert!(!shows(&window, &heading));

        // B closes About.
        window.invoke_input(7);
        assert_eq!(window.get_page(), 0);
        // Back to Settings, step Language through every remaining choice back to Automatic.
        window.invoke_input(2);
        window.invoke_input(2);
        window.invoke_input(6);
        for _ in 0..language_row {
            window.invoke_input(1);
        }
        for _ in 0..6 {
            window.invoke_input(3);
        }
        assert_eq!(language::read_setting(&file), "zh-CN");
        for _ in 0..8 {
            window.invoke_input(2);
        }
        assert_eq!(language::read_setting(&file), "");
        window.invoke_input(7);
        assert_eq!(window.get_page(), 0);
        // Move focus back to About on the page row for the Fleet check below.
        window.invoke_input(3);
        window.invoke_input(3);

        // Fleet from the page row: with no records it shows the empty state on Back, and B
        // returns to the Continue screen with the focus still on Fleet.
        window.invoke_input(2);
        window.invoke_input(6);
        assert_eq!(window.get_page(), FLEET_PAGE);
        assert!(shows(&window, vm::fleet::EMPTY));
        assert_eq!(window.get_fleet_focus(), window.get_fleet_back_index());
        window.invoke_input(7);
        assert_eq!(window.get_page(), 0);
        assert_eq!((window.get_focus_row(), window.get_focus_index()), (1, 2));
        let _ = std::fs::remove_dir_all(&dir);
    }

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn play_and_runtime_arguments() {
        assert_eq!(parse_args(&[]), Ok(Args::default()));
        assert_eq!(
            parse_args(&args(&["--play", "U2", "--", "--force-fault", "x"])),
            Ok(Args {
                play: Some(Game::U2),
                report: false,
                report_out: None,
                run_args: args(&["--force-fault", "x"]),
            })
        );
        assert_eq!(
            parse_args(&args(&["--report"])),
            Ok(Args {
                play: None,
                report: true,
                report_out: None,
                run_args: Vec::new(),
            })
        );
        assert_eq!(
            parse_args(&args(&["--report", "--output", "/tmp/out"])),
            Ok(Args {
                play: None,
                report: true,
                report_out: Some(PathBuf::from("/tmp/out")),
                run_args: Vec::new(),
            })
        );
        assert_eq!(
            parse_args(&args(&["--report", "/tmp/out"])),
            Ok(Args {
                play: None,
                report: true,
                report_out: Some(PathBuf::from("/tmp/out")),
                run_args: Vec::new(),
            })
        );
        assert!(parse_args(&args(&["--play"])).is_err());
        assert!(parse_args(&args(&["--play", "u9"])).is_err());
        assert!(parse_args(&args(&["--fast"])).is_err());
        assert_eq!(
            parse_args(&args(&["--report", "--output=/tmp/out"])),
            Ok(Args {
                play: None,
                report: true,
                report_out: Some(PathBuf::from("/tmp/out")),
                run_args: Vec::new(),
            })
        );
        assert!(parse_args(&args(&["--output", "/tmp/out"])).is_err());
        assert!(parse_args(&args(&["--report", "--output"])).is_err());
        assert!(parse_args(&args(&["--report", "--output="])).is_err());
        assert!(parse_args(&args(&["--report", "--play", "u1"])).is_err());
        assert!(parse_args(&args(&["--report", "--"])).is_err());
        assert!(parse_args(&args(&["--report", "--", "--foo"])).is_err());
        assert!(parse_args(&args(&["--report", "/tmp/a", "--output", "/tmp/b"])).is_err());
        assert!(parse_args(&args(&["--report", ""])).is_err());
    }

    #[test]
    fn run_report_writes_redacted_bundle_without_gui() {
        let dir = std::env::temp_dir().join(format!("uncharted-app-report-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let vars = Vars {
            home: dir.join("home"),
            data: dir.join("data"),
            config: dir.join("config"),
        };
        let dirs = AppDirs::new(&vars);
        std::fs::create_dir_all(dirs.logs()).unwrap();
        let home_str = vars.home.display().to_string();
        std::fs::write(
            dirs.logs().join("last_run.log"),
            format!("Crash: failed in {home_str}/save.bin\n"),
        )
        .unwrap();
        let out_dir = vars.home.join("reports-out");
        let summary = run_report(&vars, Some(&out_dir)).unwrap();
        assert!(
            summary.contains("report: ~/reports-out/uncharted-report-"),
            "{summary}"
        );
        assert!(!summary.contains(&home_str), "home path leaked: {summary}");
        assert!(summary.contains("failed in ~/save.bin"), "{summary}");
        let entries: Vec<_> = std::fs::read_dir(&out_dir)
            .unwrap()
            .filter_map(|e| e.ok())
            .map(|e| e.path())
            .collect();
        assert_eq!(entries.len(), 1);
        let health_txt = std::fs::read_to_string(entries[0].join("health.txt")).unwrap();
        assert!(!health_txt.contains(&home_str), "{health_txt}");
        assert!(!health_txt.contains("Only 0.0 GB free"), "{health_txt}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn play_waits_for_the_after_crash_screen() {
        // No pickup screen: --play starts its game at once.
        assert_eq!(start_now(Some(Game::U2), false), Some(Game::U2));
        // The pickup of an unfinished run showed the after-crash screen: keep it up.
        assert_eq!(start_now(Some(Game::U2), true), None);
        // Without --play nothing starts.
        assert_eq!(start_now(None, false), None);
        assert_eq!(start_now(None, true), None);
    }

    /// A game that does not start is no run (#343 Done-when 3): Play again on the after-crash
    /// screen with a missing command line writes no playthrough record, leaves no run for the
    /// next launch to pick up, and keeps the screen up with the "could not start" note.
    #[test]
    fn a_game_that_does_not_start_is_not_a_run() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let dir = std::env::temp_dir().join(format!("uncharted-app-start-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let vars = Vars {
            home: dir.join("home"),
            data: dir.join("data"),
            config: dir.join("config"),
        };
        let dirs = AppDirs::new(&vars);
        let logs = dirs.logs();
        let games = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::new(Some(Crash {
                focus: CrashFocus::new(3),
                run: AfterCrash {
                    game: Game::U2,
                    chapter: None,
                    crash: "boom".into(),
                    known: None,
                },
                note: String::new(),
            })),
            folders: Some(Folders { vars, dirs }),
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let commands = commands.clone();
            move |c| commands.borrow_mut().push(c)
        });
        wire(&window, &ui, run, Rc::new(|_| {}));
        ui.redraw();
        // An unknown crash: Report, Play again, Back. Play again asks for a start and the
        // screen waits for it.
        window.invoke_clicked(9, 1);
        let start = match commands.borrow().last() {
            Some(Cmd::Screen(Command::Start(start))) => *start,
            other => panic!("Play again gave {other:?}"),
        };
        assert_eq!(start.game, Game::U2);
        assert_eq!(window.get_page(), CRASH_PAGE);
        // The command line is missing: the start fails.
        let missing = dir.join("no-such-uncharted-universal");
        let args = play_args(&start);
        assert!(ui.begin(&start, &missing, &args).is_none());
        assert_eq!(
            window.get_page(),
            CRASH_PAGE,
            "the after-crash screen stays"
        );
        let note = window.get_crash_note().to_string();
        assert!(note.starts_with("Could not start the game: "), "{note:?}");
        assert!(
            !logs.join(logs::PLAYTHROUGH_FILE).exists(),
            "no playthrough record for a run that never ran"
        );
        assert_eq!(after_crash::unfinished(&logs), None);
        let clock = Clock {
            now: 0,
            offset: &|_| 0,
        };
        let view = ui.screen.borrow().view(&clock);
        assert_eq!(view.overlay, OverlayView::None, "no Running overlay");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_pad_navigates_every_launcher_page_with_hotplug() {
        use gilrs::Button::{
            self, DPadDown, DPadLeft, DPadRight, East, LeftTrigger, RightTrigger, South,
        };
        use prompts::{Choice, Style};

        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let mut games: Vec<_> = Game::ALL.into_iter().map(GameData::empty).collect();
        games[1].set_up = false;
        let fleet = FleetVm::from_text(include_str!("../fixtures/fleet.tsv")).unwrap();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("de".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::new(FleetFocus::new(fleet)),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let (ui, commands) = (ui.clone(), commands.clone());
            move |command| {
                match command {
                    Cmd::Screen(Command::Open(Page::Saves)) => {
                        let saves = Game::ALL.into_iter().map(GameSaves::empty).collect();
                        ui.show(Shown::Saves(SavesVm::new(saves, Game::U1, NO_RELAY)));
                    }
                    Cmd::Screen(Command::Open(Page::Settings)) => {
                        let desktop = uncharted_core::profile::by_id("desktop").unwrap();
                        ui.show(Shown::Settings(SettingsVm::new(
                            vm::settings::Stored::default(),
                            desktop,
                            None,
                        )));
                    }
                    Cmd::Screen(Command::SetUp(game)) => ui.open_first(Some(game), false),
                    Cmd::Screen(Command::Start(_)) => {
                        ui.screen.borrow_mut().running("Starting the game");
                        ui.redraw();
                    }
                    _ => {}
                }
                commands.borrow_mut().push(command);
            }
        });
        let seen = Rc::new(RefCell::new(Vec::new()));
        let jobs: Rc<dyn Fn(Job)> = Rc::new({
            let (ui, seen) = (ui.clone(), seen.clone());
            move |job| {
                if matches!(job, Job::Finish { .. }) {
                    *ui.first.borrow_mut() = None;
                    ui.redraw();
                }
                seen.borrow_mut().push(job);
            }
        });
        wire(&window, &ui, run.clone(), jobs.clone());
        let mut pads = input::Pads::default();
        let press = |pads: &input::Pads, id, button: Button| {
            let event = pads
                .button(id, button)
                .expect("mapped input from a connected pad");
            ui.pad_input(event, run.as_ref(), jobs.as_ref());
        };

        assert_eq!(window.get_prompt_hints().confirm, "A");
        pads.connect(1, Style::PlayStation);
        press(&pads, 1, DPadDown);
        press(&pads, 1, South);
        assert_eq!(window.get_page(), 1);
        assert_eq!(window.get_prompt_hints().confirm, "×");
        assert_eq!(window.get_prompt_hints().next, "R1");
        press(&pads, 1, RightTrigger);
        assert_eq!(window.get_page_game(), 1);
        press(&pads, 1, East);
        assert_eq!(window.get_page(), 0);

        press(&pads, 1, DPadRight);
        press(&pads, 1, South);
        assert_eq!(window.get_page(), 2);
        pads.connect(2, Style::Nintendo);
        assert_eq!(window.get_prompt_hints().confirm, "×");
        let prompt_idx = vm::settings::Choice::ALL
            .iter()
            .position(|c| *c == vm::settings::Choice::ButtonPrompts)
            .unwrap();
        let prompt_row = 2 + prompt_idx;
        for _ in 0..prompt_row {
            press(&pads, 2, DPadDown);
        }
        assert_eq!(window.get_page_row(), prompt_row as i32);
        assert_eq!(window.get_prompt_hints().confirm, "B");
        assert_eq!(window.get_prompt_hints().back, "A");
        let choice = window.get_choices().row_data(prompt_idx).unwrap();
        assert_eq!(choice.label, "Tastenhinweise");
        assert_eq!(choice.value, "Automatisch");

        press(&pads, 2, South);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Settings(SettingsCommand::SaveButtonPrompts(
                Choice::Fixed(Style::Xbox)
            )))
        );
        assert_eq!(window.get_prompt_hints().confirm, "A");
        pads.disconnect(2);
        assert!(pads.button(2, DPadRight).is_none());
        press(&pads, 1, DPadLeft);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Settings(SettingsCommand::SaveButtonPrompts(
                Choice::Automatic
            )))
        );
        assert_eq!(window.get_prompt_hints().confirm, "×");
        press(&pads, 1, East);

        press(&pads, 1, DPadRight);
        press(&pads, 1, South);
        assert_eq!(window.get_page(), FLEET_PAGE);
        press(&pads, 1, DPadDown);
        assert_eq!(window.get_fleet_focus(), 1);
        press(&pads, 1, East);
        press(&pads, 1, DPadRight);
        press(&pads, 1, South);
        assert_eq!(window.get_page(), ABOUT_PAGE);
        press(&pads, 1, DPadDown);
        assert_eq!(window.get_about_focus(), 0);
        press(&pads, 1, South);
        assert_eq!(window.get_page(), 0);

        press(&pads, 1, RightTrigger);
        press(&pads, 1, South);
        assert_eq!(window.get_mode(), 1);
        press(&pads, 1, South);
        assert_eq!(seen.borrow().last(), Some(&Job::Scan));
        ui.first_do(|first| first.event(firstrun::Event::Candidates(Vec::new())));
        press(&pads, 1, South);
        assert!(window.get_fr_editor_open());
        press(&pads, 1, South);
        assert_eq!(window.get_fr_editor_text(), "1");
        press(&pads, 1, East);
        press(&pads, 1, East);
        press(&pads, 1, East);
        assert_eq!(window.get_mode(), 0);

        press(&pads, 1, LeftTrigger);
        press(&pads, 1, South);
        assert_eq!(
            commands.borrow().last(),
            Some(&Cmd::Screen(Command::Start(Start {
                game: Game::U1,
                slot: None,
                keep: None,
            })))
        );
        assert_eq!(window.get_overlay(), 5);
        ui.screen.borrow_mut().finished("The game exited");
        let crash = AfterCrash {
            game: Game::U1,
            chapter: None,
            crash: "synthetic".into(),
            known: None,
        };
        *ui.crash.borrow_mut() = Some(Crash {
            focus: CrashFocus::new(crash.buttons().len()),
            run: crash,
            note: String::new(),
        });
        ui.redraw();
        assert_eq!(window.get_page(), CRASH_PAGE);
        press(&pads, 1, DPadDown);
        assert_eq!(window.get_crash_focus(), 1);
        press(&pads, 1, East);
        assert_eq!(window.get_page(), 0);
        assert_eq!(window.get_overlay(), 0);
    }

    #[test]
    fn play_gets_only_the_manual_override() {
        let inherited = std::collections::BTreeMap::from([
            ("BB_OTHER".into(), "1".into()),
            ("BB_BUTTON_PROMPTS".into(), "steamdeck".into()),
        ]);
        assert_eq!(
            play_environment(inherited.clone(), prompts::Choice::Automatic),
            inherited
        );
        for choice in prompts::Choice::ALL.into_iter().skip(1) {
            let env = play_environment(inherited.clone(), choice);
            assert_eq!(env["BB_OTHER"], "1");
            assert_eq!(env["BB_BUTTON_PROMPTS"], choice.id());
        }
    }

    #[test]
    fn play_arguments() {
        let start = Start {
            game: Game::U2,
            slot: Some(3),
            keep: None,
        };
        assert_eq!(play_args(&start), ["play", "u2"]);
        let start = Start {
            keep: Some(Keep::Server),
            ..start
        };
        assert_eq!(play_args(&start), ["play", "u2", "--keep", "server"]);
        let start = Start {
            keep: Some(Keep::Local),
            ..start
        };
        assert_eq!(play_args(&start), ["play", "u2", "--keep", "local"]);
    }

    #[test]
    fn status_after_a_run() {
        assert!(run_status(Game::U1, &Err(std::io::Error::other("missing")))
            .starts_with("Could not start "));
        assert_eq!(
            keep_status(Game::U3, Keep::Local),
            "Keeping this device's save of Uncharted 3."
        );
    }

    #[test]
    fn gui_play_settings_reach_runtime_environment() {
        let dir = std::env::temp_dir().join(format!("uu-gui-play-env-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let settings_path = dir.join("settings.json");
        let desktop = uncharted_core::profile::by_id("desktop").unwrap();

        let build = |choice: prompts::Choice, explicit: &[(&str, &str)]| {
            let mut player_env = play_environment(settings_file::extra(&settings_path), choice);
            for (k, v) in explicit {
                player_env.insert((*k).to_owned(), (*v).to_owned());
            }
            let resolved =
                uncharted_core::launch_settings::load_for_launch(&settings_path, desktop);
            let env: std::collections::BTreeMap<String, String> =
                uncharted_core::run_env::build_env(
                    Game::U2,
                    &resolved.settings,
                    resolved.profile,
                    &player_env,
                )
                .unwrap()
                .into_iter()
                .collect();
            (resolved.profile.id, env)
        };

        // 1. No saved settings: detected profile and defaults.
        let (profile, baseline) = build(prompts::Choice::Automatic, &[]);
        assert_eq!(profile, "desktop");
        assert!(!baseline.contains_key("BB_BUTTON_PROMPTS"));

        // 2. Changed persisted display settings + fixed button prompts.
        std::fs::write(
            &settings_path,
            r#"{"device_profile":"amd-handheld","frame_rate":"30","render_resolution":"1280x720","anti_aliasing":"fsr1","upscale_preset":"quality","frame_generation":"off","extra":{"BB_RESOLUTION_U2":"960x540"}}"#,
        )
        .unwrap();
        let (profile, env) = build(prompts::Choice::Fixed(prompts::Style::Nintendo), &[]);
        assert_eq!(profile, "amd-handheld");
        assert_eq!(env.get("BB_VBLANK_HZ").map(String::as_str), Some("30"));
        assert_eq!(
            env.get("BB_RESOLUTION").map(String::as_str),
            Some("1280x720")
        );
        assert_eq!(
            env.get("BB_RESOLUTION_U2").map(String::as_str),
            Some("960x540")
        );
        assert_eq!(env.get("BB_FSR1").map(String::as_str), Some("1"));
        assert_eq!(
            env.get("BB_BUTTON_PROMPTS").map(String::as_str),
            Some("nintendo")
        );

        // 3. Explicit process override wins over persisted settings.
        let (_, overridden) = build(prompts::Choice::Automatic, &[("BB_VBLANK_HZ", "120")]);
        assert_eq!(
            overridden.get("BB_VBLANK_HZ").map(String::as_str),
            Some("120")
        );

        // 4. Malformed config falls back to baseline without panicking.
        std::fs::write(&settings_path, "{broken").unwrap();
        let (malformed_profile, malformed_env) = build(prompts::Choice::Automatic, &[]);
        assert_eq!(malformed_profile, "desktop");
        assert_eq!(malformed_env, baseline);

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn relay_status_line_and_conflict_resolution_handle_offline_and_errors() {
        use uncharted_core::launch::{Keep, Relay, Sync};
        use uncharted_core::relay::{conflict_event, CloudService, RelayAccountStatus};
        use uncharted_core::savecard::{side_by_side, SaveCard};

        assert_eq!(relay_status_line(false, Ok(Default::default())), NO_RELAY);
        assert_eq!(
            relay_status_line(
                true,
                Ok(RelayAccountStatus {
                    service: Some(CloudService::Nextcloud),
                    account: Some("nathan".into()),
                    configured: true,
                })
            ),
            "Save sync ready (Nextcloud: nathan)."
        );
        assert_eq!(
            relay_status_line(
                true,
                Ok(RelayAccountStatus {
                    service: Some(CloudService::GoogleDrive),
                    account: None,
                    configured: true,
                })
            ),
            "Save sync ready (Google Drive)."
        );
        assert!(
            relay_status_line(true, Ok(RelayAccountStatus::default())).contains("not set up yet")
        );
        assert_eq!(
            relay_status_line(
                true,
                Err("Save Relay could not access the system credential store.".into())
            ),
            "Save sync unavailable (Save Relay could not access the system credential store): saves stay on this device."
        );

        let card = |device: &str, saved_unix| SaveCard {
            game: Game::U2,
            slot: "Revision 1".into(),
            picture: None,
            title: None,
            detail: Some("Chapter 4".into()),
            saved_unix,
            play_time_secs: None,
            device: Some(device.into()),
            build_id: None,
        };
        let pair = side_by_side(card("tablet", 200), card("desktop", 100));
        let event_line = conflict_event("push", &pair).to_string();
        let log_bytes = format!("Error: Launch: Save conflict\n{event_line}\n");
        let extracted = extract_conflict_event(&[], log_bytes.as_bytes()).unwrap();
        assert_eq!(extracted.0, Game::U2);
        assert_eq!(extracted.1, "push");
        assert_eq!(extracted.2.server.device.as_deref(), Some("tablet"));

        // run_status ignores JSON conflict lines even if printed last.
        let status_out = std::process::Output {
            status: failed_exit_status(),
            stdout: Vec::new(),
            stderr: log_bytes.into_bytes(),
        };
        assert_eq!(
            run_status(Game::U2, &Ok(status_out)),
            "Error: Launch: Save conflict"
        );

        struct FakeRelay(Sync);
        impl Relay for FakeRelay {
            fn pull(
                &self,
                _game: Game,
                _slot: u8,
                _saves_dir: &Path,
                _resolve: Option<Keep>,
            ) -> uncharted_core::Result<Sync> {
                Ok(self.0.clone())
            }
            fn push(
                &self,
                _game: Game,
                _slot: u8,
                _saves_dir: &Path,
                _resolve: Option<Keep>,
            ) -> uncharted_core::Result<Sync> {
                Ok(self.0.clone())
            }
        }

        let (msg, still) = keep_result_status(
            Game::U2,
            Keep::Server,
            resolve_conflict(
                &FakeRelay(Sync::Done("ok".into())),
                Game::U2,
                "push",
                1,
                Path::new("."),
                Keep::Server,
            ),
        );
        assert_eq!(msg, "Keeping the synced save of Uncharted 2.");
        assert!(still.is_none());

        let (msg, still) = keep_result_status(
            Game::U2,
            Keep::Local,
            resolve_conflict(
                &FakeRelay(Sync::Offline),
                Game::U2,
                "pull",
                1,
                Path::new("."),
                Keep::Local,
            ),
        );
        assert!(msg.contains("offline"));
        assert!(still.is_none());

        let (msg, still) = keep_result_status(
            Game::U2,
            Keep::Server,
            resolve_conflict(
                &FakeRelay(Sync::Conflict(Box::new(pair))),
                Game::U2,
                "pull",
                1,
                Path::new("."),
                Keep::Server,
            ),
        );
        assert!(msg.contains("still reports a conflict"));
        assert!(still.is_some());
    }

    #[test]
    fn headless_first_run_nextcloud_line_edit_does_not_wipe_password_on_edit() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let seen = Rc::new(RefCell::new(Vec::new()));
        let jobs: Rc<dyn Fn(Job)> = Rc::new({
            let seen = seen.clone();
            move |j| seen.borrow_mut().push(j)
        });
        wire(&window, &ui, Rc::new(|_| {}), jobs.clone());
        ui.open_first(None, false);

        // Navigate Hub -> Prepared -> SaveSync -> Nextcloud.
        window.invoke_fr_clicked(0);
        ui.first_do(|f| f.event(firstrun::Event::Candidates(vec![PathBuf::from("/dump")])));
        window.invoke_fr_clicked(0);
        ui.first_do(|f| {
            f.event(firstrun::Event::Checked(
                PathBuf::from("/dump"),
                Ok(uncharted_core::dump::DumpReport {
                    title_id: Some("CUSA02320".into()),
                    games: vec![uncharted_core::dump::FoundGame {
                        game: Game::U1,
                        folder: PathBuf::from("/dump"),
                        app_ver: None,
                    }],
                    decrypted: true,
                    problems: Vec::new(),
                }),
            ))
        });
        window.invoke_fr_clicked(0);
        ui.first_do(|f| {
            f.event(firstrun::Event::Prepared(vec![
                uncharted_core::setup::Prepared {
                    game: Game::U1,
                    result: Ok(uncharted_core::prepare::InstallManifest {
                        game: Game::U1,
                        title_id: "CUSA02320".into(),
                        app_ver: "01.00".into(),
                        files: Vec::new(),
                    }),
                },
            ]))
        });
        window.invoke_fr_clicked(0); // Next -> SaveSync
        window.invoke_fr_clicked(0); // Nextcloud
        assert_eq!(window.get_fr_title(), "Nextcloud sign-in");
        assert!(!window.get_fr_field().is_empty());
        assert!(!window.get_fr_field_secret());

        window.invoke_field_edited("https://nc.example.invalid".into());
        window.invoke_fr_clicked(1); // Account
        assert_eq!(window.get_fr_field_text(), "");
        window.invoke_field_edited("nathan".into());
        window.invoke_fr_clicked(2); // App password
        assert!(window.get_fr_field_secret());

        // Typing into the LineEdit must preserve the widget's text while keeping fr_field_secret true.
        window.set_fr_field_text("p1".into());
        window.invoke_field_edited("p1".into());
        assert_eq!(window.get_fr_field_text(), "p1");
        window.set_fr_field_text("p123".into());
        window.invoke_field_edited("p123".into());
        assert_eq!(window.get_fr_field_text(), "p123");

        window.invoke_fr_clicked(3); // Sign in
        assert_eq!(
            seen.borrow().last(),
            Some(&Job::RelaySignInNextcloud {
                url: "https://nc.example.invalid".into(),
                account: "nathan".into(),
                password: "p123".into(),
            })
        );
        // Busy step clears fr_field_text and fr_field_secret.
        assert_eq!(window.get_fr_field_text(), "");
        assert!(!window.get_fr_field_secret());
    }

    #[test]
    fn lang_loads_prepared_game_patches_for_about_screen() {
        let dir = std::env::temp_dir().join(format!("uu-about-patches-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let install = dir.join("installs").join("u1");
        let patches_dir = dir.join("patches");
        std::fs::create_dir_all(&install).unwrap();
        std::fs::create_dir_all(&patches_dir).unwrap();
        std::fs::write(
            install.join("install.json"),
            r#"{"title_id":"CUSA02320","executable":"eboot.bin","app_ver":"01.00"}"#,
        )
        .unwrap();
        std::fs::write(
            patches_dir.join("test.xml"),
            "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n\
             <Patch><Metadata Title=\"Uncharted\" Name=\"Skip Intro\" Author=\"Tester\" AppVer=\"01.00\" AppElf=\"eboot.bin\">\
             <PatchList><Line Type=\"bytes\" Address=\"0x00400100\" Value=\"90\"/></PatchList>\
             </Metadata></Patch>",
        )
        .unwrap();
        let mut lang = Lang::new(String::new(), None, Some("en".into()));
        lang.load_prepared_patches(&dir.join("installs"), &patches_dir);
        let rows = lang.about_patches();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].name, "Skip Intro");
        let _ = std::fs::remove_dir_all(&dir);
    }

    fn failed_exit_status() -> std::process::ExitStatus {
        #[cfg(unix)]
        {
            use std::os::unix::process::ExitStatusExt;
            std::process::ExitStatus::from_raw(1 << 8)
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::ExitStatusExt;
            std::process::ExitStatus::from_raw(1)
        }
    }

    #[test]
    fn run_status_surfaces_real_failure_instead_of_after_play_relay_line() {
        let stderr = b"before play: Save Relay needs setup; using local saves.\n                       Error: Runtime: missing eboot.bin\n                       after play: Save Relay needs setup; using local saves.\n";
        let out = std::process::Output {
            status: failed_exit_status(),
            stdout: Vec::new(),
            stderr: stderr.to_vec(),
        };
        assert_eq!(
            run_status(Game::U1, &Ok(out)),
            "Error: Runtime: missing eboot.bin"
        );
    }

    #[test]
    fn folders_saves_reads_active_slot_and_honors_bb_user_dir() {
        let temp = load::tests::Temp::new();
        let custom_user = temp.0.join("custom-user");
        saves::select(&custom_user, Game::U2, 3).unwrap();

        let vars = Vars {
            home: temp.0.join("home"),
            data: temp.0.join("data"),
            config: temp.0.join("config"),
        };
        let folders = Folders {
            dirs: AppDirs::new(&vars),
            vars,
        };

        let prev = std::env::var_os("BB_USER_DIR");
        std::env::set_var("BB_USER_DIR", &custom_user);
        let active_dir = folders.saves(Game::U2);
        match prev {
            Some(v) => std::env::set_var("BB_USER_DIR", v),
            None => std::env::remove_var("BB_USER_DIR"),
        }

        assert_eq!(active_dir, saves::slot_dir(&custom_user, Game::U2, 3));
    }

    #[test]
    fn after_crash_play_again_routes_through_unresolved_save_conflict() {
        use uncharted_core::savecard::{side_by_side, SaveCard};

        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let temp = load::tests::Temp::new();
        let vars = Vars {
            home: temp.0.join("home"),
            data: temp.0.join("data"),
            config: temp.0.join("config"),
        };
        let dirs = AppDirs::new(&vars);
        let mut games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        let card = |device: &str, saved_unix| SaveCard {
            game: Game::U2,
            slot: "SAVEDATA02".into(),
            picture: None,
            title: Some("Chapter 5".into()),
            detail: None,
            saved_unix,
            play_time_secs: None,
            device: Some(device.into()),
            build_id: None,
        };
        games[1].saves.push(screen::SaveEntry {
            slot: 1,
            card: card("desktop", 100),
        });
        let mut screen = Screen::new(games, Some(Game::U2), NO_RELAY);
        screen.set_conflict(
            Game::U2,
            side_by_side(card("tablet", 200), card("desktop", 100)),
        );
        // Dismiss conflict ("Decide later") so it stays open on U2.
        screen.handle(Input::Back);

        let ui = Rc::new(Ui {
            screen: RefCell::new(screen),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::new(Some(Crash {
                focus: CrashFocus::new(3),
                run: AfterCrash {
                    game: Game::U2,
                    chapter: None,
                    crash: "VK_ERROR_DEVICE_LOST".into(),
                    known: None,
                },
                note: String::new(),
            })),
            folders: Some(Folders { vars, dirs }),
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        let commands = Rc::new(RefCell::new(Vec::new()));
        let run: Rc<dyn Fn(Cmd)> = Rc::new({
            let commands = commands.clone();
            move |c| commands.borrow_mut().push(c)
        });
        wire(&window, &ui, run, Rc::new(|_| {}));
        assert_eq!(window.get_page(), CRASH_PAGE);

        // Activate button 1 ("Play again"): must NOT emit Command::Start bypassing the conflict,
        // and must show the conflict overlay instead.
        window.invoke_clicked(9, 1);
        assert!(
            !commands
                .borrow()
                .contains(&Cmd::Screen(Command::Start(Start {
                    game: Game::U2,
                    slot: None,
                    keep: None,
                }))),
            "Play again bypassed unresolved conflict: {:?}",
            commands.borrow()
        );
        assert_eq!(window.get_page(), 0);
        assert_eq!(window.get_overlay(), 3);
    }

    #[test]
    fn slint_cover_hides_name_overlay_and_small_viewport_scrolls_crash_and_trophies() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let mut games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        games[0].fallback_picture = Some(uncharted_core::artwork::emblem_png().to_vec());

        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: None,
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        wire(&window, &ui, Rc::new(|_| {}), Rc::new(|_| {}));

        // #672: With cover art present (width > 0), only the game strip tab and CardText show
        // "Uncharted 1" (count == 2), not a third text overlaid on Picture.
        assert!(window.get_card().has_picture);
        assert!(window.get_card().picture.size().width > 0);
        let u1_labels = ElementHandle::find_by_accessible_label(&window, "Uncharted 1").count();
        assert_eq!(
            u1_labels, 2,
            "expected no extra game-name overlay over cover art"
        );

        // #689 part 1: At 640x400, AfterCrashPage scrolls focused buttons into view without clipping.
        window
            .window()
            .set_size(slint::LogicalSize::new(640.0, 400.0));
        *ui.crash.borrow_mut() = Some(Crash {
            focus: CrashFocus::new(3),
            run: AfterCrash {
                game: Game::U1,
                chapter: Some("Chapter 12 — A long chapter name that wraps across lines".into()),
                crash: "VK_ERROR_DEVICE_LOST while submitting command buffer on queue 0 with extra diagnostic details that wrap across multiple lines at 640x400".into(),
                known: None,
            },
            note: "The log is copied. Paste it into the Log field of the form.".into(),
        });
        ui.redraw();
        window.invoke_input(1);
        window.invoke_input(1);
        assert_eq!(window.get_crash_focus(), 2);
        let back_btn = ElementHandle::find_by_accessible_label(&window, "Back")
            .find(|el| el.size().width > 0.0)
            .expect("Back button drawn on AfterCrashPage");
        let bottom = back_btn.absolute_position().y + back_btn.size().height;
        assert!(
            back_btn.absolute_position().y >= 0.0 && bottom <= 400.0,
            "AfterCrashPage Back button clipped at 640x400: y={}, bottom={bottom}",
            back_btn.absolute_position().y
        );
        *ui.crash.borrow_mut() = None;

        // #664 & #689 part 2: Trophies scrolls focused rows into view and resets scroll on game switch.
        let clock = Clock {
            now: 1_794_519_000,
            offset: &|_| 0,
        };
        let trophy_temp = load::tests::Temp::new();
        let u1_inst = trophy_temp.0.join("u1");
        let empty_inst = trophy_temp.0.join("empty");
        std::fs::create_dir_all(u1_inst.join("trophy")).unwrap();
        let mut cache = String::from("format\t2\nnpcommid\tNPWR09798_00\ntitle\tDrake's Fortune\n");
        for id in 0..30 {
            cache.push_str(&format!("trophy\t{id}\tB\t0\tTrophy {id}\tCollectible\n"));
        }
        std::fs::write(
            u1_inst
                .join("trophy")
                .join(uncharted_core::trophies::CACHE_FILE),
            cache,
        )
        .unwrap();
        let u1_trophies = load::trophies_of(Game::U1, &u1_inst, &empty_inst);
        let u2_trophies = load::trophies_of(Game::U2, &empty_inst, &empty_inst);
        let u3_trophies = load::trophies_of(Game::U3, &empty_inst, &empty_inst);
        ui.show(Shown::Trophies(TrophiesVm::new(
            vec![u1_trophies, u2_trophies, u3_trophies],
            Game::U1,
            &clock,
        )));
        for _ in 0..25 {
            window.invoke_input(1);
        }
        let row25 = ElementHandle::find_by_accessible_label(&window, "Trophy 25  ·  Bronze")
            .next()
            .expect("Trophy 25 drawn");
        let row25_bottom = row25.absolute_position().y + row25.size().height;
        assert!(
            row25.absolute_position().y >= 0.0 && row25_bottom <= 400.0,
            "Trophy 25 not scrolled into view: y={}, bottom={row25_bottom}",
            row25.absolute_position().y
        );
        // Switch to U2 (empty): scroll position resets so empty message is visible inside viewport.
        window.invoke_input(9);
        let empty_msg = window.get_trophy_empty().to_string();
        let empty_el = ElementHandle::find_by_accessible_label(&window, &empty_msg)
            .next()
            .expect("empty trophy text drawn");
        assert!(
            empty_el.absolute_position().y >= 0.0
                && empty_el.absolute_position().y + empty_el.size().height <= 400.0,
            "Trophy empty state scrolled out of view after game switch: y={}",
            empty_el.absolute_position().y
        );
    }

    #[test]
    fn load_all_wires_loaded_fleet_records_into_continue_drift_warning() {
        let temp = load::tests::Temp::new();
        let config = temp.0.join("config");
        let user = temp.0.join("user");
        let install = temp.0.join("install");
        std::fs::create_dir_all(&config).unwrap();
        std::fs::create_dir_all(user.join("Uncharted 2").join("SAVEDATA02")).unwrap();
        std::fs::write(
            user.join("Uncharted 2").join("SAVEDATA02").join("USR-DATA"),
            b"synthetic",
        )
        .unwrap();
        std::fs::create_dir_all(&install).unwrap();

        let here = uncharted_core::fleet::DeviceRecord {
            device: "Desktop".into(),
            os: Os::Linux,
            build_id: "build-old".into(),
            patch_level: 3,
            last_sync_unix: 100,
            free_bytes: 10_000_000_000,
        };
        let remote = uncharted_core::fleet::DeviceRecord {
            device: "AMD handheld".into(),
            os: Os::Linux,
            build_id: "build-new".into(),
            patch_level: 5,
            last_sync_unix: 200,
            free_bytes: 10_000_000_000,
        };
        uncharted_core::fleet::write_records(&config.join(FLEET_FILE), &[here, remote]).unwrap();

        let prev_fleet = std::env::var_os(FLEET_RECORDS_VAR);
        std::env::set_var(FLEET_RECORDS_VAR, config.join(FLEET_FILE));
        let places = [Place {
            game: Game::U2,
            install,
            user_dir: user,
            dump: None,
        }];
        let loaded = load_all(&places);
        match prev_fleet {
            Some(v) => std::env::set_var(FLEET_RECORDS_VAR, v),
            None => std::env::remove_var(FLEET_RECORDS_VAR),
        }

        let warning = loaded[0].warning.as_deref().unwrap_or("");
        assert!(
            warning.contains("AMD handheld"),
            "expected fleet build-drift warning on Continue GameData, got: {:?}",
            loaded[0].warning
        );
    }

    #[test]
    fn trophies_game_tabs_do_not_bind_launcher_button_focus_accent() {
        let slint_src = include_str!("../ui/app.slint");
        assert!(
            !slint_src.contains("focused: i == root.trophy-current"),
            "Trophies game tabs still draw focus accent ring simultaneously with focused control"
        );
    }

    #[test]
    fn failed_start_without_crash_line_shows_failure_page_and_writes_no_ended_ok() {
        i_slint_backend_testing::init_no_event_loop();
        let window = AppWindow::new().unwrap();
        let temp = load::tests::Temp::new();
        let vars = Vars {
            home: temp.0.join("home"),
            data: temp.0.join("data"),
            config: temp.0.join("config"),
        };
        let dirs = AppDirs::new(&vars);
        let logs = dirs.logs();
        after_crash::mark_started(&logs, Game::U2).unwrap();
        std::fs::write(
            logs.join(RUN_LOG),
            "before play: Save Relay needs setup; using local saves.\n             Uncharted 2 quit with exit status 1\n             after play: Save Relay needs setup; using local saves.\n",
        )
        .unwrap();

        let games: Vec<GameData> = Game::ALL.into_iter().map(GameData::empty).collect();
        let ui = Rc::new(Ui {
            screen: RefCell::new(Screen::new(games, None, NO_RELAY)),
            shown: RefCell::new(Shown::Continue),
            lang: RefCell::new(Lang::new("en".into(), None, None)),
            prompt_choice: Cell::default(),
            last_pad: Cell::default(),
            about: RefCell::default(),
            fleet: RefCell::default(),
            crash: RefCell::default(),
            folders: Some(Folders { vars, dirs }),
            window: window.as_weak(),
            pictures: RefCell::default(),
            now: Box::new(|| 1_794_519_000),
            offset: Box::new(|_| 0),
            first: RefCell::new(None),
        });
        wire(&window, &ui, Rc::new(|_| {}), Rc::new(|_| {}));

        assert!(ui.finish_run(
            Game::U2,
            false,
            false,
            "Uncharted 2 quit with exit status 1"
        ));
        assert_eq!(window.get_page(), CRASH_PAGE);
        assert!(window
            .get_crash_detail()
            .contains("Uncharted 2 quit with exit status 1"));
        assert!(
            !logs.join(logs::PLAYTHROUGH_FILE).exists(),
            "failed start without Crash: line must not write spurious Ended::Ok"
        );
        assert_eq!(after_crash::unfinished(&logs), None);
    }

    #[test]
    fn detected_played_game_attributes_loadexec_switches_to_final_title() {
        let temp = load::tests::Temp::new();
        let install = temp.0.join("u1");
        std::fs::create_dir_all(install.join("out")).unwrap();

        assert_eq!(
            detected_played_game(
                Game::U1,
                Some(&install),
                b"",
                b"Uncharted 2 quit with exit status 1\n",
            ),
            Game::U2
        );

        std::fs::write(
            install.join("out").join("guest-argv.txt"),
            "/app0/big3-ps4_Shipping.elf\nbig3-ps4_Shipping.elf\nispartofuccollection\n",
        )
        .unwrap();
        assert_eq!(
            detected_played_game(Game::U1, Some(&install), b"", b""),
            Game::U3
        );
    }
}
