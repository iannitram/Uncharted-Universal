//! Teaching guide — What it does: The guided first run (roadmap 2.05), as a view model: plain Rust, tested without a window.
//! How it fits: Called by app/src/main.rs, app/src/work.rs; coordinates with focus, screen::Input.
//! What to read next: app/src/main.rs and app/ui/app.slint.
//!
//! The guided first run (roadmap 2.05), as a view model: plain Rust, tested without a window.
//!
//! Two paths lead to Add to Steam. The hub path (this device has the game files): pick the dump,
//! check it (`dump::check`), prepare each game with progress and errors shown. The client path
//! (the games come from the hub): find or type the hub, type its six-digit pairing code, pair and
//! pull the prepared games (`setup::client::pair_and_pull`) with the bytes shown. Then Add to
//! Steam: the launcher's shortcut and artwork, and when Steam is open, a prompt to close it first
//! and start it again afterwards.
//!
//! The page is one vertical list of buttons (the D-pad or stick moves, A acts, B goes back); the
//! pairing code is six digit boxes (Left and Right move, Up and Down turn a digit, the keyboard
//! types). Work that takes time is a [`Job`] the caller runs off the UI thread; what it finds
//! comes back as an [`Event`].

use crate::focus::{self, Digits, Grid};
use crate::lang::Texts;
use crate::screen::Input;
use std::path::PathBuf;
use uncharted_core::dump::DumpReport;
use uncharted_core::games::Game;
use uncharted_core::platform::Os;
use uncharted_core::relay::{CloudService, RelayAccountStatus, RelayChallenge};
use uncharted_core::setup::client::{self, HubChoice, Pulled};
use uncharted_core::setup::{self, bytes_text, Prepared};

mod text_entry;

use text_entry::{Edit, Editor, EditorView};

/// How many steps the page counts: how to set up, the files or the hub, preparing or pulling,
/// Steam.
pub const STEPS: usize = 5;

/// A key the first-run page reads: an [`Input`] of the Continue screen, a typed digit (the
/// pairing code) or Backspace.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Key {
    Input(Input),
    Digit(u8),
    Backspace,
}

impl Key {
    /// The integer the `.slint` file passes through its `input` callback: the [`Input`] codes
    /// 0-10, the digits 20-29 and Backspace 30.
    pub fn from_code(code: i32) -> Option<Key> {
        match code {
            20..=29 => u8::try_from(code - 20).ok().map(Key::Digit),
            30 => Some(Key::Backspace),
            _ => Input::from_code(code).map(Key::Input),
        }
    }
}

/// Work for the caller to run off the UI thread (or, for the last two, to do at once).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Job {
    None,
    /// Look for dump folders (`setup::search_roots`, `setup::dump_candidates`).
    Scan,
    /// `dump::check` the folder.
    Check(PathBuf),
    /// `setup::prepare_all` of the plan.
    Prepare(Vec<(Game, PathBuf)>),
    /// Start `HubService` + mDNS announce on this device and show a 6-digit pairing code (#856).
    ServeHub {
        /// Optional connection cap for deterministic tests; `None` serves until cancelled.
        stop_after: Option<usize>,
    },
    /// `hub::discover`, as `client::choices`.
    Discover,
    /// `client::pair_and_pull` with the hub, the code typed.
    PairPull {
        hub: HubChoice,
        code: String,
    },
    /// Add to Steam, unless Steam is open (then [`Event::SteamOpen`]).
    AddToSteam,
    /// Ask Steam to quit, wait for it, then add to Steam.
    CloseSteamAndAdd,
    /// Sign in to Nextcloud via Save Relay (`save-relay` owns the OS credential store).
    RelaySignInNextcloud {
        url: String,
        account: String,
        password: String,
    },
    /// Start OAuth / QR sign-in via Save Relay for Google Drive or Dropbox.
    RelayStartOAuth(CloudService),
    /// Check Save Relay account status after browser/QR OAuth sign-in.
    RelayCheckStatus,
    /// Open a verification URL in the system browser (when not in Game Mode).
    OpenUrl(String),
    /// Give the text field the keyboard.
    EditField,
    /// Back to the Continue screen, which loads again; `start_steam` starts Steam first.
    Finish {
        start_steam: bool,
    },
}

/// What a job came to.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Event {
    Candidates(Vec<PathBuf>),
    Checked(PathBuf, Result<DumpReport, String>),
    /// Preparing game `index` of the plan has begun.
    Preparing {
        index: usize,
        game: Game,
    },
    Prepared(Vec<Prepared>),
    /// Hub listener started and pairing code is ready to show on screen (#856).
    HubServing {
        code: String,
        addr: String,
        targets: Vec<Os>,
    },
    /// A client paired with or pulled from the running hub (#856).
    HubServed(String),
    /// Starting or running the hub listener failed (#856).
    HubError(String),
    Hubs(Result<Vec<HubChoice>, String>),
    /// Bytes in the staging folder so far.
    PullBytes(u64),
    Pulled(Result<Pulled, String>),
    SteamOpen,
    /// Added to Steam: what was written, in a sentence; or why not.
    Added(Result<String, String>),
    RelaySignedIn(Result<RelayAccountStatus, String>),
    RelayChallenge(Result<RelayChallenge, String>),
    RelayStatus(Result<RelayAccountStatus, String>),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum NextcloudField {
    Url,
    Account,
    Password,
}

#[derive(Debug, Clone, PartialEq, Eq)]
enum Step {
    Welcome,
    PickDump {
        candidates: Vec<PathBuf>,
        searching: bool,
    },
    Checking(PathBuf),
    Report {
        lines: Vec<String>,
        plan: Vec<(Game, PathBuf)>,
    },
    Preparing {
        plan: Vec<(Game, PathBuf)>,
        index: usize,
        game: Game,
    },
    Prepared {
        lines: Vec<String>,
        /// The games that failed, to try again.
        retry: Vec<(Game, PathBuf)>,
    },
    ServingHub {
        code: Option<String>,
        addr: String,
        targets: Vec<Os>,
        activity: Vec<String>,
        after_lines: Vec<String>,
    },
    FindHub {
        hubs: Vec<HubChoice>,
        searching: bool,
        note: String,
    },
    Code {
        hub: HubChoice,
        digits: Digits,
    },
    Pulling {
        hub: HubChoice,
        bytes: u64,
    },
    Pulled {
        lines: Vec<String>,
    },
    Steam,
    SteamOpen,
    Adding {
        closing: bool,
    },
    SaveSync {
        after_lines: Vec<String>,
    },
    Nextcloud {
        url: String,
        account: String,
        password: String,
        active: NextcloudField,
        after_lines: Vec<String>,
    },
    SaveSyncBusy {
        service: CloudService,
        after_lines: Vec<String>,
        nextcloud: Option<(String, String)>,
    },
    OAuthChallenge {
        challenge: RelayChallenge,
        after_lines: Vec<String>,
    },
    Done {
        lines: Vec<String>,
    },
}

/// What the page shows.
pub struct FirstRunView {
    /// "Step 2 of 4".
    pub step: String,
    pub title: String,
    pub lines: Vec<String>,
    /// The buttons, top to bottom.
    pub options: Vec<String>,
    /// The focused button.
    pub focus: usize,
    /// The text field's placeholder; empty when the step has no field.
    pub field: String,
    /// True when the active field holds a secret (masked in `LineEdit` and the pad editor).
    pub field_secret: bool,
    /// The committed draft for the active field, separate for folder and hub.
    pub field_text: String,
    /// The six code boxes ("" for an empty one) and the cursor; empty when the step has none.
    pub code: Vec<String>,
    pub code_cursor: usize,
    /// 0.0 to 1.0, or `None` for no bar.
    pub progress: Option<f32>,
    /// Work is going on: keys other than the controller's movement do nothing.
    pub busy: bool,
    /// The last error, in a sentence; empty when none.
    pub error: String,
    /// The controller text editor, when manually entering a folder or hub address.
    pub editor: Option<EditorView>,
}

/// The first-run page.
pub struct FirstRun {
    step: Step,
    editor: Option<Editor>,
    dump_draft: Option<String>,
    hub_draft: Option<String>,
    focus: usize,
    error: String,
    /// The game whose card's Set up opened the page: only that one is prepared.
    only: Option<Game>,
    /// This device can have a Steam shortcut (Windows, Linux, Mac).
    steam: bool,
    /// Steam was closed for the shortcut and is not started again yet.
    steam_closed: bool,
    /// Running inside Steam Game Mode (no browser at hand; show QR code instead).
    game_mode: bool,
    /// Opened directly for Save sync from the Saves page, not full first-run setup.
    standalone_save_sync: bool,
    /// Opened directly to serve as a Build Hub from the Fleet page, not full first-run setup.
    standalone_serve_hub: bool,
    /// The games prepared on this page so far.
    ready: Vec<Game>,
}

const HUB: &str = "This device has the game files";
const CLIENT: &str = "Get the games from my hub";
const NOT_NOW: &str = "Not now";
const TYPE_FOLDER: &str = "Type the folder";
const TYPE_HUB: &str = "Type the hub's address";
const CHOOSE_ANOTHER: &str = "Choose another folder";
const TRY_AGAIN: &str = "Try again";
const NEXT: &str = "Next";
const ADD: &str = "Add to Steam";
const CLOSE_AND_ADD: &str = "Close Steam and add";
const BACK: &str = "Back";
const START_STEAM: &str = "Start Steam again";
const OPEN: &str = "Open the launcher";
const DONE_LABEL: &str = "Done";
const SYNC_NEXTCLOUD: &str = "Nextcloud";
const SYNC_GDRIVE: &str = "Google Drive";
const SYNC_DROPBOX: &str = "Dropbox";
const SKIP_SYNC: &str = "Skip for now";
const NC_URL: &str = "Server address";
const NC_ACCOUNT: &str = "Account";
const NC_PASSWORD: &str = "App password";
const SIGN_IN: &str = "Sign in";
const CONTINUE: &str = "Continue";
const SERVE_HUB: &str = "Serve to other devices";
const DONE_SERVING: &str = "Done serving";

impl FirstRun {
    /// The page at its first step. `only` is the game whose Set up button opened it; `steam`
    /// whether this device can have a Steam shortcut.
    pub fn new(only: Option<Game>, steam: bool) -> FirstRun {
        FirstRun {
            step: Step::Welcome,
            editor: None,
            dump_draft: None,
            hub_draft: None,
            focus: 0,
            error: String::new(),
            only,
            steam,
            steam_closed: false,
            game_mode: false,
            standalone_save_sync: false,
            standalone_serve_hub: false,
            ready: Vec::new(),
        }
    }

    /// Open directly on the Save sync step (e.g. from the Saves page).
    pub fn save_sync(game_mode: bool) -> FirstRun {
        FirstRun {
            step: Step::SaveSync {
                after_lines: Vec::new(),
            },
            editor: None,
            dump_draft: None,
            hub_draft: None,
            focus: 0,
            error: String::new(),
            only: None,
            steam: false,
            steam_closed: false,
            game_mode,
            standalone_save_sync: true,
            standalone_serve_hub: false,
            ready: Vec::new(),
        }
    }

    /// Open directly on the Build Hub serving step (e.g. from the Fleet page, #856).
    pub fn serve_hub() -> FirstRun {
        FirstRun {
            step: Step::ServingHub {
                code: None,
                addr: String::new(),
                targets: Vec::new(),
                activity: Vec::new(),
                after_lines: Vec::new(),
            },
            editor: None,
            dump_draft: None,
            hub_draft: None,
            focus: 0,
            error: String::new(),
            only: None,
            steam: false,
            steam_closed: false,
            game_mode: false,
            standalone_save_sync: false,
            standalone_serve_hub: true,
            ready: Vec::new(),
        }
    }

    pub fn set_game_mode(&mut self, game_mode: bool) {
        self.game_mode = game_mode;
    }

    fn go(&mut self, step: Step) {
        self.step = step;
        self.editor = None;
        self.focus = 0;
        self.error.clear();
    }

    fn options(&self) -> Vec<String> {
        let own = |items: &[&str]| items.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>();
        match &self.step {
            Step::Welcome => own(&[HUB, CLIENT, NOT_NOW]),
            Step::PickDump { candidates, .. } => candidates
                .iter()
                .map(|c| c.display().to_string())
                .chain([TYPE_FOLDER.to_owned()])
                .collect(),
            Step::Report { plan, .. } if !plan.is_empty() => {
                vec![prepare_label(plan), CHOOSE_ANOTHER.to_owned()]
            }
            Step::Report { .. } => own(&[CHOOSE_ANOTHER]),
            Step::Prepared { retry, .. } => {
                let mut items = Vec::new();
                if !self.ready.is_empty() {
                    items.push(NEXT);
                    items.push(SERVE_HUB);
                }
                if !retry.is_empty() {
                    items.push(TRY_AGAIN);
                }
                items.push(CHOOSE_ANOTHER);
                own(&items)
            }
            Step::ServingHub { .. } => own(&[DONE_SERVING]),
            Step::FindHub { hubs, .. } => hubs
                .iter()
                .map(|h| h.label.clone())
                .chain([TYPE_HUB.to_owned()])
                .collect(),
            Step::Pulled { .. } => own(&[NEXT]),
            Step::Steam => own(&[ADD, NOT_NOW]),
            Step::SteamOpen => own(&[CLOSE_AND_ADD, BACK]),
            Step::SaveSync { .. } => own(&[SYNC_NEXTCLOUD, SYNC_GDRIVE, SYNC_DROPBOX, SKIP_SYNC]),
            Step::Nextcloud { .. } => own(&[NC_URL, NC_ACCOUNT, NC_PASSWORD, SIGN_IN, BACK]),
            Step::OAuthChallenge { .. } => own(&[CONTINUE, BACK]),
            Step::Done { .. } if self.steam_closed => own(&[START_STEAM, OPEN]),
            Step::Done { .. } if self.standalone_save_sync => own(&[DONE_LABEL]),
            Step::Done { .. } => own(&[OPEN]),
            Step::Checking(_)
            | Step::Preparing { .. }
            | Step::Code { .. }
            | Step::Pulling { .. }
            | Step::Adding { .. }
            | Step::SaveSyncBusy { .. } => Vec::new(),
        }
    }

    /// Pad activation opens the text editor on the two manual-entry options.
    pub fn handle_pad(&mut self, input: Input, field_text: &str) -> Job {
        if self.editor.is_none() && input == Input::Activate {
            let job = self.handle(Key::Input(input));
            if job == Job::EditField {
                self.editor = Some(Editor::new(self.field_draft().unwrap_or(field_text)));
                self.error.clear();
                return Job::None;
            }
            return job;
        }
        self.handle(Key::Input(input))
    }

    pub fn editor_click(&mut self, key: Grid) -> Job {
        let Some(editor) = &mut self.editor else {
            return Job::None;
        };
        let edit = editor.press(key);
        self.finish_edit(edit)
    }

    fn finish_edit(&mut self, edit: Edit) -> Job {
        match edit {
            Edit::None => Job::None,
            Edit::Cancel => {
                self.editor = None;
                self.error.clear();
                Job::None
            }
            Edit::Submit => {
                let Some(editor) = &self.editor else {
                    return Job::None;
                };
                let job = self.field(&editor.text.clone());
                if matches!(self.step, Step::Nextcloud { .. }) && self.error.is_empty() {
                    self.editor = None;
                }
                job
            }
        }
    }

    /// A key from the keyboard or the controller.
    pub fn handle(&mut self, key: Key) -> Job {
        if let Some(editor) = &mut self.editor {
            let edit = match key {
                Key::Input(input) => editor.handle(input),
                Key::Backspace => {
                    editor.text.pop();
                    Edit::None
                }
                Key::Digit(_) => Edit::None,
            };
            return self.finish_edit(edit);
        }
        if let Step::Code { digits, .. } = &mut self.step {
            match key {
                Key::Input(Input::Move(nav)) => *digits = digits.step(nav),
                Key::Digit(d) => *digits = digits.type_digit(d),
                Key::Backspace => *digits = digits.backspace(),
                Key::Input(Input::Activate) => return self.pair(),
                Key::Input(Input::Back) => return self.back(),
                Key::Input(_) => {}
            }
            return Job::None;
        }
        let len = self.options().len();
        match key {
            Key::Input(Input::Move(nav)) => self.focus = focus::list_step(self.focus, nav, len),
            Key::Input(Input::Tab { back }) => self.focus = focus::list_tab(self.focus, back, len),
            Key::Input(Input::Activate) => return self.choose(self.focus),
            Key::Input(Input::Back) => return self.back(),
            _ => {}
        }
        Job::None
    }

    /// A click or tap on button `index`.
    pub fn click(&mut self, index: usize) -> Job {
        if index >= self.options().len() {
            return Job::None;
        }
        self.focus = index;
        self.choose(index)
    }

    fn field_draft(&self) -> Option<&str> {
        match &self.step {
            Step::PickDump { .. } => self.dump_draft.as_deref(),
            Step::FindHub { .. } => self.hub_draft.as_deref(),
            Step::Nextcloud {
                url,
                account,
                active,
                ..
            } => match active {
                NextcloudField::Url => Some(url.as_str()),
                NextcloudField::Account => Some(account.as_str()),
                // Never expose stored password bytes in view drafts.
                NextcloudField::Password => Some(""),
            },
            _ => None,
        }
    }

    /// Physical edits become the draft; controller edits commit only on Submit.
    pub fn edit_field(&mut self, text: &str) {
        match &mut self.step {
            Step::PickDump { .. } => self.dump_draft = Some(text.to_owned()),
            Step::FindHub { .. } => self.hub_draft = Some(text.to_owned()),
            Step::Nextcloud {
                url,
                account,
                password,
                active,
                ..
            } => match active {
                NextcloudField::Url => *url = text.to_owned(),
                NextcloudField::Account => *account = text.to_owned(),
                NextcloudField::Password => *password = text.to_owned(),
            },
            _ => (),
        }
    }

    /// Enter in the text field: a dump folder, a hub's address, or a Nextcloud field.
    /// Passwords are never trimmed so leading/trailing spaces survive (`#685`).
    pub fn field(&mut self, raw_text: &str) -> Job {
        if matches!(
            self.step,
            Step::Nextcloud {
                active: NextcloudField::Password,
                ..
            }
        ) {
            self.edit_field(raw_text);
            self.error.clear();
            return Job::None;
        }
        let text = raw_text.trim();
        match &self.step {
            Step::PickDump { .. } if text.is_empty() => {
                self.error = "Type the folder that holds the game files.".into();
                Job::None
            }
            Step::PickDump { .. } => {
                self.edit_field(text);
                self.check(PathBuf::from(text))
            }
            Step::FindHub { .. } => match client::hub_address(text) {
                Ok(hub) => {
                    self.edit_field(text);
                    self.go(Step::Code {
                        hub,
                        digits: Digits::default(),
                    });
                    Job::None
                }
                Err(err) => {
                    self.error = sentence(&message(&err));
                    Job::None
                }
            },
            Step::Nextcloud { .. } => {
                self.edit_field(text);
                self.error.clear();
                Job::None
            }
            _ => Job::None,
        }
    }

    fn check(&mut self, folder: PathBuf) -> Job {
        self.go(Step::Checking(folder.clone()));
        Job::Check(folder)
    }

    fn pair(&mut self) -> Job {
        let Step::Code { hub, digits } = &self.step else {
            return Job::None;
        };
        let Some(code) = digits.code() else {
            self.error = "Type all six digits of the code the hub shows.".into();
            return Job::None;
        };
        let hub = hub.clone();
        self.go(Step::Pulling {
            hub: hub.clone(),
            bytes: 0,
        });
        Job::PairPull { hub, code }
    }

    fn steam_or_done(&mut self, lines: Vec<String>) -> Job {
        if self.steam {
            self.go(Step::Steam);
        } else {
            self.go(Step::SaveSync { after_lines: lines });
        }
        Job::None
    }

    fn choose(&mut self, index: usize) -> Job {
        let options = self.options();
        let Some(label) = options.get(index).map(String::as_str) else {
            return Job::None;
        };
        match (&self.step, label) {
            (Step::Welcome, HUB) => {
                self.go(Step::PickDump {
                    candidates: Vec::new(),
                    searching: true,
                });
                Job::Scan
            }
            (Step::Welcome, CLIENT) => {
                self.go(Step::FindHub {
                    hubs: Vec::new(),
                    searching: true,
                    note: String::new(),
                });
                Job::Discover
            }
            (Step::Welcome, _) => Job::Finish { start_steam: false },
            (Step::PickDump { .. }, TYPE_FOLDER) | (Step::FindHub { .. }, TYPE_HUB) => {
                Job::EditField
            }
            (Step::PickDump { candidates, .. }, _) => match candidates.get(index) {
                Some(folder) => self.check(folder.clone()),
                None => Job::None,
            },
            (Step::Report { .. } | Step::Prepared { .. }, CHOOSE_ANOTHER) => self.rescan(),
            (Step::Report { plan, .. }, _) | (Step::Prepared { retry: plan, .. }, TRY_AGAIN) => {
                let plan = plan.clone();
                self.start_prepare(plan)
            }
            (Step::Prepared { lines, .. }, SERVE_HUB) => {
                let after_lines = lines.clone();
                self.go(Step::ServingHub {
                    code: None,
                    addr: String::new(),
                    targets: Vec::new(),
                    activity: Vec::new(),
                    after_lines,
                });
                Job::ServeHub { stop_after: None }
            }
            (Step::Prepared { lines, .. }, _) | (Step::Pulled { lines }, _) => {
                let lines = lines.clone();
                self.steam_or_done(lines)
            }
            (
                Step::ServingHub {
                    after_lines: lines, ..
                },
                _,
            ) => {
                if self.standalone_serve_hub {
                    return Job::Finish { start_steam: false };
                }
                let lines = lines.clone();
                self.steam_or_done(lines)
            }
            (Step::FindHub { hubs, .. }, _) => {
                if let Some(hub) = hubs.get(index) {
                    let hub = hub.clone();
                    self.go(Step::Code {
                        hub,
                        digits: Digits::default(),
                    });
                }
                Job::None
            }
            (Step::Steam, ADD) => {
                self.go(Step::Adding { closing: false });
                Job::AddToSteam
            }
            (Step::Steam, _) => {
                self.go(Step::SaveSync {
                    after_lines: vec!["The launcher is not in Steam. Add it later with \
                         uncharted-universal setup steam."
                        .into()],
                });
                Job::None
            }
            (Step::SaveSync { after_lines }, SYNC_NEXTCLOUD) => {
                let after_lines = after_lines.clone();
                self.go(Step::Nextcloud {
                    url: String::new(),
                    account: String::new(),
                    password: String::new(),
                    active: NextcloudField::Url,
                    after_lines,
                });
                Job::None
            }
            (Step::SaveSync { after_lines }, SYNC_GDRIVE) => {
                let after_lines = after_lines.clone();
                self.go(Step::SaveSyncBusy {
                    service: CloudService::GoogleDrive,
                    after_lines,
                    nextcloud: None,
                });
                Job::RelayStartOAuth(CloudService::GoogleDrive)
            }
            (Step::SaveSync { after_lines }, SYNC_DROPBOX) => {
                let after_lines = after_lines.clone();
                self.go(Step::SaveSyncBusy {
                    service: CloudService::Dropbox,
                    after_lines,
                    nextcloud: None,
                });
                Job::RelayStartOAuth(CloudService::Dropbox)
            }
            (Step::SaveSync { after_lines }, _) => {
                if self.standalone_save_sync {
                    return Job::Finish { start_steam: false };
                }
                let lines = after_lines.clone();
                self.go(Step::Done { lines });
                Job::None
            }
            (Step::Nextcloud { .. }, NC_URL) => {
                if let Step::Nextcloud { active, .. } = &mut self.step {
                    *active = NextcloudField::Url;
                }
                Job::EditField
            }
            (Step::Nextcloud { .. }, NC_ACCOUNT) => {
                if let Step::Nextcloud { active, .. } = &mut self.step {
                    *active = NextcloudField::Account;
                }
                Job::EditField
            }
            (Step::Nextcloud { .. }, NC_PASSWORD) => {
                if let Step::Nextcloud { active, .. } = &mut self.step {
                    *active = NextcloudField::Password;
                }
                Job::EditField
            }
            (
                Step::Nextcloud {
                    url,
                    account,
                    password,
                    after_lines,
                    ..
                },
                SIGN_IN,
            ) => {
                let (url, account) = (url.trim().to_owned(), account.trim().to_owned());
                let password = password.clone();
                if url.is_empty() || account.is_empty() || password.is_empty() {
                    self.error =
                        "Enter the Nextcloud address, account and app password first.".into();
                    return Job::None;
                }
                if url.chars().any(char::is_control)
                    || account.chars().any(char::is_control)
                    || password.contains(['\n', '\r'])
                {
                    self.error =
                        "Nextcloud sign-in fields cannot contain line breaks or control characters."
                            .into();
                    return Job::None;
                }
                let after_lines = after_lines.clone();
                self.go(Step::SaveSyncBusy {
                    service: CloudService::Nextcloud,
                    after_lines,
                    nextcloud: Some((url.clone(), account.clone())),
                });
                Job::RelaySignInNextcloud {
                    url,
                    account,
                    password,
                }
            }
            (Step::Nextcloud { after_lines, .. }, _) => {
                let after_lines = after_lines.clone();
                self.go(Step::SaveSync { after_lines });
                Job::None
            }
            (
                Step::OAuthChallenge {
                    challenge,
                    after_lines,
                },
                CONTINUE,
            ) => {
                let service = challenge.service;
                let after_lines = after_lines.clone();
                self.go(Step::SaveSyncBusy {
                    service,
                    after_lines,
                    nextcloud: None,
                });
                Job::RelayCheckStatus
            }
            (Step::OAuthChallenge { after_lines, .. }, _) => {
                let after_lines = after_lines.clone();
                self.go(Step::SaveSync { after_lines });
                Job::None
            }
            (Step::SteamOpen, CLOSE_AND_ADD) => {
                self.steam_closed = true;
                self.go(Step::Adding { closing: true });
                Job::CloseSteamAndAdd
            }
            (Step::SteamOpen, _) => {
                self.go(Step::Steam);
                Job::None
            }
            (Step::Done { .. }, START_STEAM) => Job::Finish { start_steam: true },
            (Step::Done { .. }, _) => Job::Finish { start_steam: false },
            _ => Job::None,
        }
    }

    fn start_prepare(&mut self, plan: Vec<(Game, PathBuf)>) -> Job {
        let Some(&(game, _)) = plan.first() else {
            return Job::None;
        };
        self.go(Step::Preparing {
            plan: plan.clone(),
            index: 0,
            game,
        });
        Job::Prepare(plan)
    }

    fn rescan(&mut self) -> Job {
        self.go(Step::PickDump {
            candidates: Vec::new(),
            searching: true,
        });
        Job::Scan
    }

    /// B (Circle), Esc: one step back; from the first step, leave. Work that is going on is not
    /// stopped.
    fn back(&mut self) -> Job {
        match &self.step {
            Step::Welcome => Job::Finish { start_steam: false },
            Step::PickDump { .. } | Step::FindHub { .. } => {
                self.go(Step::Welcome);
                Job::None
            }
            Step::Report { .. } | Step::Prepared { .. } => self.rescan(),
            Step::ServingHub { after_lines, .. } => {
                if self.standalone_serve_hub {
                    return Job::Finish { start_steam: false };
                }
                let lines = after_lines.clone();
                self.steam_or_done(lines)
            }
            Step::Code { .. } => {
                self.go(Step::FindHub {
                    hubs: Vec::new(),
                    searching: true,
                    note: String::new(),
                });
                Job::Discover
            }
            Step::SteamOpen => {
                self.go(Step::Steam);
                Job::None
            }
            Step::Steam => self.choose(1),
            Step::SaveSync { after_lines } => {
                if self.standalone_save_sync {
                    return Job::Finish { start_steam: false };
                }
                let lines = after_lines.clone();
                self.go(Step::Done { lines });
                Job::None
            }
            Step::Nextcloud { after_lines, .. } | Step::OAuthChallenge { after_lines, .. } => {
                let after_lines = after_lines.clone();
                self.go(Step::SaveSync { after_lines });
                Job::None
            }
            Step::Done { .. } => Job::Finish {
                start_steam: self.steam_closed,
            },
            Step::Checking(_)
            | Step::Preparing { .. }
            | Step::Pulling { .. }
            | Step::Pulled { .. }
            | Step::Adding { .. }
            | Step::SaveSyncBusy { .. } => Job::None,
        }
    }

    /// What a job came to. An event for a step the page has left is dropped.
    pub fn event(&mut self, event: Event) -> Job {
        match (event, &mut self.step) {
            (Event::Candidates(found), Step::PickDump { .. }) => {
                self.step = Step::PickDump {
                    candidates: found,
                    searching: false,
                };
                self.focus = 0;
            }
            (Event::Checked(folder, result), Step::Checking(at)) if *at == folder => match result {
                Ok(report) => {
                    let plan = if setup::can_prepare(&report) {
                        setup::prepare_plan(&report, self.only)
                    } else {
                        Vec::new()
                    };
                    let lines = report_lines(&folder, &report, self.only, &plan);
                    self.go(Step::Report { lines, plan });
                }
                Err(err) => {
                    self.go(Step::Report {
                        lines: vec![format!("Checked {}.", folder.display())],
                        plan: Vec::new(),
                    });
                    self.error = sentence(&err);
                }
            },
            (
                Event::Preparing { index, game },
                Step::Preparing {
                    index: at,
                    game: now,
                    ..
                },
            ) => {
                (*at, *now) = (index, game);
            }
            (Event::Prepared(done), Step::Preparing { plan, .. }) => {
                let plan = std::mem::take(plan);
                self.prepared(&plan, &done);
            }
            (Event::Hubs(result), Step::FindHub { .. }) => {
                let (hubs, note) = match result {
                    Ok(hubs) if hubs.is_empty() => (
                        hubs,
                        "No hub answered on the home network. Type its address instead.".into(),
                    ),
                    Ok(hubs) => (hubs, String::new()),
                    Err(err) => (
                        Vec::new(),
                        format!(
                            "Could not look for hubs: {} Type its address instead.",
                            sentence(&err)
                        ),
                    ),
                };
                self.step = Step::FindHub {
                    hubs,
                    searching: false,
                    note,
                };
                self.focus = 0;
            }
            (Event::PullBytes(now), Step::Pulling { bytes, .. }) => *bytes = now,
            (Event::Pulled(result), Step::Pulling { hub, .. }) => match result {
                Ok(pulled) => {
                    let lines = pulled_lines(&pulled);
                    self.go(Step::Pulled { lines });
                }
                Err(err) => {
                    let hub = hub.clone();
                    self.go(Step::Code {
                        hub,
                        digits: Digits::default(),
                    });
                    self.error = sentence(&err);
                }
            },
            (Event::SteamOpen, Step::Adding { .. }) => self.go(Step::SteamOpen),
            (Event::Added(result), Step::Adding { .. }) => match result {
                Ok(text) => {
                    let mut lines = vec![text];
                    if self.steam_closed {
                        lines.push("Steam was closed for this; start it again below.".into());
                    }
                    self.go(Step::SaveSync { after_lines: lines });
                }
                Err(err) => {
                    self.go(Step::Steam);
                    self.error = sentence(&err);
                }
            },
            (
                Event::RelaySignedIn(result),
                Step::SaveSyncBusy {
                    after_lines,
                    nextcloud,
                    ..
                },
            ) => {
                let after_lines = std::mem::take(after_lines);
                let nextcloud = nextcloud.take();
                match result {
                    Ok(status) => {
                        let mut lines = after_lines;
                        let who = status
                            .account
                            .as_deref()
                            .filter(|s| !s.is_empty())
                            .unwrap_or("signed in");
                        let svc = status.service.map(|s| s.name()).unwrap_or("Save sync");
                        lines.push(format!("Save sync ready ({svc}: {who})."));
                        self.go(Step::Done { lines });
                    }
                    Err(err) => {
                        if let Some((url, account)) = nextcloud {
                            self.go(Step::Nextcloud {
                                url,
                                account,
                                password: String::new(),
                                active: NextcloudField::Password,
                                after_lines,
                            });
                        } else {
                            self.go(Step::SaveSync { after_lines });
                        }
                        self.error = sentence(&err);
                    }
                }
            }
            (Event::RelayChallenge(result), Step::SaveSyncBusy { after_lines, .. }) => {
                let after_lines = std::mem::take(after_lines);
                match result {
                    Ok(challenge) => {
                        let url = challenge.verification_url.clone();
                        self.go(Step::OAuthChallenge {
                            challenge,
                            after_lines,
                        });
                        if !self.game_mode {
                            return Job::OpenUrl(url);
                        }
                    }
                    Err(err) => {
                        self.go(Step::SaveSync { after_lines });
                        self.error = sentence(&err);
                    }
                }
            }
            (Event::RelayStatus(result), Step::SaveSyncBusy { after_lines, .. }) => {
                let mut lines = std::mem::take(after_lines);
                match result {
                    Ok(status) if status.configured => {
                        let who = status
                            .account
                            .as_deref()
                            .filter(|s| !s.is_empty())
                            .unwrap_or("signed in");
                        let svc = status.service.map(|s| s.name()).unwrap_or("Save sync");
                        lines.push(format!("Save sync ready ({svc}: {who})."));
                    }
                    Ok(_) | Err(_) => {
                        lines.push(
                            "Save sync setup started; finish signing in to sync saves.".into(),
                        );
                    }
                }
                self.go(Step::Done { lines });
            }
            (
                Event::HubServing {
                    code,
                    addr,
                    targets,
                },
                Step::ServingHub {
                    code: slot,
                    addr: addr_slot,
                    targets: targets_slot,
                    ..
                },
            ) => {
                *slot = Some(code);
                *addr_slot = addr;
                *targets_slot = targets;
                self.error.clear();
            }
            (Event::HubServed(note), Step::ServingHub { activity, .. }) => {
                activity.push(note);
            }
            (Event::HubError(err), Step::ServingHub { .. }) => {
                self.error = sentence(&err);
            }
            _ => {}
        }
        Job::None
    }

    /// The results of a prepare: a line per game, and the failed games kept to try again.
    fn prepared(&mut self, plan: &[(Game, PathBuf)], done: &[Prepared]) {
        let mut lines = Vec::new();
        let mut retry = Vec::new();
        for prepared in done {
            match &prepared.result {
                Ok(_) => {
                    if !self.ready.contains(&prepared.game) {
                        self.ready.push(prepared.game);
                    }
                    lines.push(format!("{}: ready.", prepared.game.name()));
                }
                Err(err) => {
                    lines.push(format!("{}: {}", prepared.game.name(), sentence(err)));
                    retry.extend(plan.iter().filter(|(g, _)| *g == prepared.game).cloned());
                }
            }
        }
        self.go(Step::Prepared { lines, retry });
    }

    /// The page as it is now.
    pub fn view(&self) -> FirstRunView {
        let options = self.options();
        let (number, title, mut lines) = match &self.step {
            Step::Welcome => (
                1,
                "Set up Uncharted".to_owned(),
                vec![
                    "The hub is the device that holds your own dump of the game: it checks the \
                     files and prepares each game. Your other devices get the prepared games from \
                     it over the home network."
                        .to_owned(),
                    "Is this the hub, or does it get the games from one?".to_owned(),
                ],
            ),
            Step::PickDump {
                candidates,
                searching,
            } => (
                2,
                "Find the game files".to_owned(),
                vec![if *searching {
                    "Looking for a dump in Games, Downloads, Desktop and your home folder..."
                        .to_owned()
                } else if candidates.is_empty() {
                    "No dump found nearby. Type the folder that holds sce_sys and eboot.bin."
                        .to_owned()
                } else {
                    "Choose the folder of your dump, or type another.".to_owned()
                }],
            ),
            Step::Checking(folder) => (
                2,
                "Checking the files".to_owned(),
                vec![format!("Checking {}...", folder.display())],
            ),
            Step::Report { lines, .. } => (3, "The files".to_owned(), lines.clone()),
            Step::Preparing { plan, index, game } => (
                3,
                "Preparing".to_owned(),
                vec![
                    format!(
                        "Preparing {} ({} of {})...",
                        game.name(),
                        index + 1,
                        plan.len()
                    ),
                    "This copies and patches the game files; it can take a few minutes.".into(),
                ],
            ),
            Step::Prepared { lines, .. } => (3, "Prepared".to_owned(), lines.clone()),
            Step::ServingHub {
                code,
                addr,
                targets,
                activity,
                ..
            } => {
                let mut lines = Vec::new();
                if let Some(code) = code {
                    lines.push(format!("Pairing code: {code}"));
                    let target_list: Vec<&str> = targets.iter().map(|t| t.key()).collect();
                    lines.push(format!(
                        "Listening on {addr} (serving {}).",
                        target_list.join(", ")
                    ));
                    lines.push(
                        "On your other device, choose \"Get games from a hub\" and enter this code."
                            .to_owned(),
                    );
                } else {
                    lines.push("Starting the home build hub and publishing bundles...".to_owned());
                }
                lines.extend(activity.iter().cloned());
                (3, "Serving as a hub".to_owned(), lines)
            }
            Step::FindHub {
                searching, note, ..
            } => (
                2,
                "Find your hub".to_owned(),
                vec![if *searching {
                    "Looking for hubs on the home network...".to_owned()
                } else if note.is_empty() {
                    "Choose your hub, or type its address.".to_owned()
                } else {
                    note.clone()
                }],
            ),
            Step::Code { hub, .. } => (
                3,
                format!("Pair with {}", hub.label),
                vec!["Type the six-digit code the hub shows.".to_owned()],
            ),
            Step::Pulling { hub, bytes } => (
                3,
                "Getting the games".to_owned(),
                vec![format!(
                    "Pairing with {} and getting the prepared games: {} so far...",
                    hub.label,
                    bytes_text(*bytes)
                )],
            ),
            Step::Pulled { lines } => (3, "Got the games".to_owned(), lines.clone()),
            Step::Steam => (
                4,
                "Add to Steam".to_owned(),
                vec![
                    "Add the launcher to Steam, with its artwork, so it starts from the library \
                     and from Game Mode."
                        .to_owned(),
                ],
            ),
            Step::SteamOpen => (
                4,
                "Steam is open".to_owned(),
                vec![
                    "Steam writes its own shortcuts when it closes, so it has to be closed while \
                     the launcher is added. Close it now? It can start again afterwards."
                        .to_owned(),
                ],
            ),
            Step::Adding { closing } => (
                4,
                "Adding to Steam".to_owned(),
                vec![if *closing {
                    "Closing Steam, then adding the launcher...".to_owned()
                } else {
                    "Adding the launcher...".to_owned()
                }],
            ),
            Step::SaveSync { .. } => (
                if self.steam { 5 } else { 4 },
                "Save sync".to_owned(),
                vec![
                    "Sync your saves across devices with Save Relay, or skip for now and play on \
                     local saves."
                        .to_owned(),
                ],
            ),
            Step::Nextcloud {
                url,
                account,
                password,
                ..
            } => (
                if self.steam { 5 } else { 4 },
                "Nextcloud sign-in".to_owned(),
                vec![
                    format!(
                        "Address: {}",
                        if url.is_empty() {
                            "not set"
                        } else {
                            url.as_str()
                        }
                    ),
                    format!(
                        "Account: {}",
                        if account.is_empty() {
                            "not set"
                        } else {
                            account.as_str()
                        }
                    ),
                    format!(
                        "App password: {}",
                        if password.is_empty() {
                            "not set"
                        } else {
                            "entered (kept only in system credential store)"
                        }
                    ),
                ],
            ),
            Step::SaveSyncBusy { service, .. } => (
                if self.steam { 5 } else { 4 },
                format!("Signing in to {}", service.name()),
                vec!["Storing credentials in your system credential store...".to_owned()],
            ),
            Step::OAuthChallenge { challenge, .. } => {
                let mut lines = vec![if self.game_mode {
                    format!(
                        "Scan this QR code or open the address to sign in to {}:",
                        challenge.service.name()
                    )
                } else {
                    format!(
                        "Open this address in your browser to sign in to {}:",
                        challenge.service.name()
                    )
                }];
                if self.game_mode {
                    if let Some(qr) = &challenge.qr {
                        lines.extend(qr.lines().map(str::to_owned));
                    }
                }
                lines.push(challenge.verification_url.clone());
                if let Some(code) = &challenge.user_code {
                    lines.push(format!("Code: {code}"));
                }
                (
                    if self.steam { 5 } else { 4 },
                    format!("{} sign-in", challenge.service.name()),
                    lines,
                )
            }
            Step::Done { lines } => (0, "All set".to_owned(), lines.clone()),
        };
        let (code, code_cursor) = match &self.step {
            Step::Code { digits, .. } => (
                digits
                    .digits
                    .iter()
                    .map(|d| d.map(|d| d.to_string()).unwrap_or_default())
                    .collect(),
                digits.cursor,
            ),
            _ => (Vec::new(), 0),
        };
        let field_secret = matches!(
            self.step,
            Step::Nextcloud {
                active: NextcloudField::Password,
                ..
            }
        );
        let field = match &self.step {
            Step::PickDump { .. } => "The dump folder, as /home/deck/Games/<TITLE_ID>",
            Step::FindHub { .. } => "The hub's address and port, as 192.168.1.20:47210",
            Step::Nextcloud { active, .. } => match active {
                NextcloudField::Url => "Nextcloud address, as https://cloud.example.com",
                NextcloudField::Account => "Nextcloud username",
                NextcloudField::Password => "Nextcloud app password",
            },
            _ => "",
        };
        let progress = match &self.step {
            Step::Preparing { plan, index, .. } if !plan.is_empty() => {
                Some(*index as f32 / plan.len() as f32)
            }
            _ => None,
        };
        let busy = matches!(
            self.step,
            Step::Checking(_)
                | Step::Preparing { .. }
                | Step::Pulling { .. }
                | Step::Adding { .. }
                | Step::SaveSyncBusy { .. }
                | Step::PickDump {
                    searching: true,
                    ..
                }
                | Step::FindHub {
                    searching: true,
                    ..
                }
        );
        if lines.is_empty() {
            lines.push(String::new());
        }
        let total_steps = if self.steam { STEPS } else { STEPS - 1 };
        FirstRunView {
            step: if self.standalone_save_sync {
                "Save sync".to_owned()
            } else if self.standalone_serve_hub {
                "Build hub".to_owned()
            } else if number == 0 {
                "Setup complete".to_owned()
            } else {
                format!("Step {number} of {total_steps}")
            },
            title,
            lines,
            focus: self.focus.min(options.len().saturating_sub(1)),
            options,
            field: field.to_owned(),
            field_secret,
            field_text: self.field_draft().unwrap_or_default().to_owned(),
            code,
            code_cursor,
            progress,
            busy,
            error: self.error.clone(),
            editor: self
                .editor
                .as_ref()
                .map(|editor| editor.view_masked(field_secret)),
        }
    }

    /// Localized view using `texts`.
    pub fn view_in(&self, texts: &Texts) -> FirstRunView {
        let mut view = self.view();
        view.title = texts.tr(&view.title);
        for line in &mut view.lines {
            *line = texts.tr(line);
        }
        for option in &mut view.options {
            *option = texts.tr(option);
        }
        view.field = texts.tr(&view.field);
        view.error = texts.tr(&view.error);
        view
    }
}

/// "Prepare Uncharted 2" or "Prepare the 3 games".
fn prepare_label(plan: &[(Game, PathBuf)]) -> String {
    match plan {
        [(game, _)] => format!("Prepare {}", game.name()),
        _ => format!("Prepare the {} games", plan.len()),
    }
}

/// The lines of the dump check: what was found, then every problem.
fn report_lines(
    folder: &std::path::Path,
    report: &DumpReport,
    only: Option<Game>,
    plan: &[(Game, PathBuf)],
) -> Vec<String> {
    let mut lines = vec![format!(
        "{}{}",
        folder.display(),
        report
            .title_id
            .as_deref()
            .map(|t| format!(" ({t})"))
            .unwrap_or_default()
    )];
    for found in &report.games {
        lines.push(format!(
            "{}: found{}",
            found.game.name(),
            found
                .app_ver
                .as_deref()
                .map(|v| format!(", version {v}"))
                .unwrap_or_default()
        ));
    }
    lines.extend(report.problems.iter().cloned());
    if let Some(game) = only {
        if setup::can_prepare(report) && plan.is_empty() {
            lines.push(format!("{} is not in this dump.", game.name()));
        }
    }
    if plan.is_empty() {
        lines.push("Nothing here can be prepared; choose another folder.".into());
    }
    lines
}

/// The lines after a pull.
fn pulled_lines(pulled: &Pulled) -> Vec<String> {
    let names: Vec<&str> = pulled.games.iter().map(|g| g.name()).collect();
    let mut lines = vec![format!(
        "Installed {} ({}).",
        names.join(", "),
        bytes_text(pulled.bytes)
    )];
    if let Some(note) = &pulled.peer_note {
        lines.push(format!(
            "The hub was not remembered ({note}); the next update pairs again."
        ));
    }
    lines
}

/// The sentence of a core error for the page: a hub's or Steam's own words without the
/// "Build hub:" prefix of its `Display`.
pub fn message(err: &uncharted_core::Error) -> String {
    match err {
        uncharted_core::Error::Hub(m) => m.clone(),
        other => other.to_string(),
    }
}

/// `text` with a capital first letter and a full stop.
fn sentence(text: &str) -> String {
    let text = text.trim();
    let mut chars = text.chars();
    let mut out: String = match chars.next() {
        Some(first) => first.to_uppercase().chain(chars).collect(),
        None => return String::new(),
    };
    if !out.ends_with(['.', '!', '?']) {
        out.push('.');
    }
    out
}

#[cfg(test)]
mod tests;
