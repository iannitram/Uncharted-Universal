//! Teaching guide — What it does: The first run's jobs, carried out on their own thread with `uncharted_core::setup`; what each comes to goes back to...
//! How it fits: Called by app/src/main.rs; coordinates with firstrun, core::games::Game.
//! What to read next: app/src/main.rs and app/ui/app.slint.
//!
//! The first run's jobs, carried out on their own thread with `uncharted_core::setup`; what each
//! comes to goes back to the UI thread as a `firstrun::Event` through a channel.

use crate::firstrun::{message, Event, Job};
use std::path::PathBuf;
use std::sync::mpsc::Sender;
use std::time::Duration;
use uncharted_core::games::Game;
use uncharted_core::hub;
use uncharted_core::platform::{AppDirs, Os, Vars};
use uncharted_core::prepare::PrepareOptions;
use uncharted_core::setup::{self, client};

/// How long discovery listens for hubs.
const DISCOVER_MS: u64 = 1_500;
/// How often the bytes of a pull are counted.
const PULL_POLL: Duration = Duration::from_millis(500);
/// How long Steam gets to quit.
const STEAM_QUIT: Duration = Duration::from_secs(60);

/// Where the jobs work.
#[derive(Clone)]
pub struct Context {
    pub os: Os,
    pub vars: Vars,
    pub dirs: AppDirs,
    pub env: fn(&str) -> Option<String>,
}

impl Context {
    /// This device: its OS, its folders and the process environment.
    pub fn here(os: Os, vars: Vars) -> Context {
        Context {
            os,
            dirs: AppDirs::new(&vars),
            vars,
            env: |k| std::env::var(k).ok(),
        }
    }
}

/// True when running inside Steam Game Mode (Gamescope / GamepadUI), where no browser is at hand.
pub fn is_game_mode(env: fn(&str) -> Option<String>) -> bool {
    env("GAMESCOPE_WAYLAND_DISPLAY").is_some_and(|v| !v.is_empty())
        || env("SteamGamepadUI").as_deref() == Some("1")
        || env("STEAM_GAMEPADUI").as_deref() == Some("1")
}

/// Run `job` on a new thread; its events go to `tx`. Jobs the UI does itself (`EditField`,
/// `Finish`, `OpenUrl`) and `None` start nothing.
pub fn start(job: Job, cx: &Context, tx: Sender<Event>) {
    if matches!(
        job,
        Job::None | Job::EditField | Job::Finish { .. } | Job::OpenUrl(_)
    ) {
        return;
    }
    let cx = cx.clone();
    std::thread::spawn(move || run(job, &cx, &tx));
}

/// Run `job` here, sending its events to `tx`. A closed channel (the page went away) drops them.
pub fn run(job: Job, cx: &Context, tx: &Sender<Event>) {
    run_with_relay(job, cx, &desktop_relay(), tx);
}

pub(crate) fn run_with_relay(
    job: Job,
    cx: &Context,
    relay: &dyn uncharted_core::relay::RelaySetup,
    tx: &Sender<Event>,
) {
    let send = |event| {
        let _ = tx.send(event);
    };
    match job {
        Job::None | Job::EditField | Job::Finish { .. } | Job::OpenUrl(_) => {}
        Job::Scan => {
            let roots = setup::search_roots(&cx.vars, cx.env, Some(&cx.dirs));
            send(Event::Candidates(setup::dump_candidates(&roots)));
        }
        Job::Check(folder) => {
            let result = uncharted_core::dump::check(&folder).map_err(|e| message(&e));
            send(Event::Checked(folder, result));
        }
        Job::Prepare(plan) => {
            let bundled_root = std::env::current_exe()
                .ok()
                .and_then(|exe| exe.parent().map(std::path::Path::to_path_buf));
            let patches = setup::resolve_patch_source(&cx.dirs, cx.env, bundled_root.as_deref())
                .unwrap_or(None);
            let options = PrepareOptions {
                patches,
                ..PrepareOptions::default()
            };
            let done = setup::prepare_all(&plan, &cx.dirs, &options, |index, game| {
                send(Event::Preparing { index, game })
            });
            setup::prepare_trophies_for_results(&plan, &done, &cx.dirs, cx.env);
            // M12 (#857, #905): publish cross-target hub bundles and record this device in fleet.txt.
            let role = uncharted_core::recipe::hub_for(cx.os);
            let published = setup::publish_hub_bundles_for_hub(&cx.dirs, role, 0);
            let build_id = published
                .iter()
                .find_map(|(t, r)| (*t == cx.os).then(|| r.as_ref().ok()).flatten())
                .map(|b| b.build_id.as_str())
                .unwrap_or("local");
            let _ = setup::record_local_fleet(
                &cx.dirs,
                &setup::device_name(cx.env),
                cx.os,
                build_id,
                0,
            );
            send(Event::Prepared(done));
        }
        Job::ServeHub { stop_after } => {
            serve_hub(cx, stop_after, &send);
        }
        Job::Discover => send(hubs(hub::discover(DISCOVER_MS), cx.os)),
        Job::PairPull { hub, code } => {
            let staged = client::staging(&cx.dirs);
            let (done_tx, done_rx) = std::sync::mpsc::channel();
            std::thread::scope(|scope| {
                scope.spawn(|| {
                    let result = client::pair_and_pull_service(
                        hub.addr,
                        &code,
                        &setup::device_name(cx.env),
                        &cx.dirs,
                        cx.os,
                    );
                    let _ = done_tx.send(result.map_err(|e| message(&e)));
                });
                loop {
                    match done_rx.recv_timeout(PULL_POLL) {
                        Ok(result) => {
                            send(Event::Pulled(result));
                            break;
                        }
                        Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {
                            send(Event::PullBytes(setup::folder_bytes(&staged)));
                        }
                        Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => break,
                    }
                }
            });
        }
        Job::AddToSteam => {
            if setup::steam_running() {
                send(Event::SteamOpen);
            } else {
                send(Event::Added(add_to_steam(cx)));
            }
        }
        Job::CloseSteamAndAdd => {
            let result = close_steam(cx.os).and_then(|()| add_to_steam(cx));
            send(Event::Added(result));
        }
        Job::RelaySignInNextcloud {
            url,
            account,
            password,
        } => {
            let res = relay
                .sign_in_nextcloud(&url, &account, &password)
                .map_err(|e| message(&e));
            send(Event::RelaySignedIn(res));
        }
        Job::RelayStartOAuth(service) => {
            let res = relay.start_oauth(service).map_err(|e| message(&e));
            send(Event::RelayChallenge(res));
        }
        Job::RelayCheckStatus => {
            let res = relay.status().map_err(|e| message(&e));
            send(Event::RelayStatus(res));
        }
    }
}

pub(crate) fn desktop_relay() -> uncharted_core::relay::DesktopRelay {
    let exe = std::env::current_exe().unwrap_or_else(|_| PathBuf::from("uncharted-app"));
    let bin = format!("save-relay{}", std::env::consts::EXE_SUFFIX);
    let program = exe.with_file_name(&bin);
    let manifests = exe
        .parent()
        .unwrap_or_else(|| std::path::Path::new("."))
        .join("save-relay-manifests");
    uncharted_core::relay::DesktopRelay { program, manifests }
}

/// Starts `HubService` + mDNS `announce` on this device, publishes cross-target bundles for
/// `recipe::serves(hub_for(cx.os))`, emits `Event::HubServing` with the 6-digit pairing code,
/// and serves client connections (#856, #857).
fn serve_hub(cx: &Context, stop_after: Option<usize>, send: &dyn Fn(Event)) {
    use std::net::{IpAddr, Ipv4Addr, TcpListener};
    use uncharted_core::hub::{Announcement, HubService, MdnsDaemon, PairingServer, Served};

    let role = uncharted_core::recipe::hub_for(cx.os);
    let targets = uncharted_core::recipe::serves(role).to_vec();
    let published = setup::publish_hub_bundles_for_hub(&cx.dirs, role, 0);
    let local_build_id = published
        .iter()
        .find_map(|(t, r)| (*t == cx.os).then(|| r.as_ref().ok()).flatten())
        .map(|b| b.build_id.clone())
        .unwrap_or_else(|| "local".to_owned());
    let name = setup::device_name(cx.env);
    let _ = setup::record_local_fleet(&cx.dirs, &name, cx.os, &local_build_id, 0);

    let peers = cx.dirs.config.join(setup::PEERS_FILE);
    let builds = setup::builds_dir(&cx.dirs);
    let game_data = cx.dirs.data.join("installs");

    let bind_addr = if stop_after.is_some() {
        IpAddr::V4(Ipv4Addr::LOCALHOST)
    } else {
        IpAddr::V4(Ipv4Addr::UNSPECIFIED)
    };
    let listener = match TcpListener::bind((bind_addr, hub::PORT))
        .or_else(|_| TcpListener::bind((bind_addr, 0)))
    {
        Ok(l) => l,
        Err(err) => {
            send(Event::HubError(format!(
                "could not open the hub port: {err}"
            )));
            return;
        }
    };
    let local = match listener.local_addr() {
        Ok(addr) => addr,
        Err(err) => {
            send(Event::HubError(format!(
                "could not read the hub address: {err}"
            )));
            return;
        }
    };
    let pairing = match PairingServer::new(&name, &peers) {
        Ok(p) => p,
        Err(err) => {
            send(Event::HubError(message(&err)));
            return;
        }
    };
    let mut service = HubService::new(pairing, &peers, &builds, &targets);
    if game_data.is_dir() {
        service = service.with_game_data(&game_data);
    }

    let _mdns = if bind_addr.is_loopback() {
        None
    } else {
        let announcement = Announcement {
            hub: role,
            targets: targets.clone(),
            port: local.port(),
            addrs: Vec::new(),
        };
        MdnsDaemon::new()
            .and_then(|net| hub::announce(&net, &announcement).map(|()| net))
            .ok()
    };

    send(Event::HubServing {
        code: service.pairing_code(),
        addr: local.to_string(),
        targets: targets.clone(),
    });

    let mut handled = 0usize;
    while stop_after.is_none_or(|limit| handled < limit) {
        match service.accept(&listener) {
            Ok(Served::Paired(peer)) => {
                handled += 1;
                send(Event::HubServed(format!("Paired with {}.", peer.device)));
            }
            Ok(Served::Sent { device, bundle }) => {
                handled += 1;
                let _ = setup::record_local_fleet(
                    &cx.dirs,
                    &device,
                    bundle.target,
                    &bundle.build_id,
                    bundle.patch_level,
                );
                send(Event::HubServed(format!(
                    "Sent {} bundle ({}) to {device}.",
                    bundle.target.key(),
                    bundle.build_id.chars().take(12).collect::<String>()
                )));
            }
            Ok(Served::SentGame {
                device,
                target,
                bytes,
            }) => {
                handled += 1;
                let _ = setup::record_local_fleet(&cx.dirs, &device, target, &local_build_id, 0);
                send(Event::HubServed(format!(
                    "Sent {} prepared games ({}) to {device}.",
                    target.key(),
                    setup::bytes_text(bytes)
                )));
            }
            Err(err) => {
                send(Event::HubError(message(&err)));
                break;
            }
        }
    }
}

/// What a look for hubs (`hub::discover`, mDNS on the home network) came to: the hubs that
/// serve `os` as choices, or the error as a sentence.
fn hubs(found: uncharted_core::Result<Vec<hub::Found>>, os: Os) -> Event {
    Event::Hubs(
        found
            .map(|found| client::choices(&found, os))
            .map_err(|e| message(&e)),
    )
}

/// Ask Steam to quit and wait until it has.
fn close_steam(os: Os) -> Result<(), String> {
    let command = setup::steam_command(os, true).ok_or("This device has no Steam.")?;
    let mut cmd = std::process::Command::new(&command.program);
    cmd.args(&command.args);
    crate::no_console_window(&mut cmd);
    cmd.status()
        .map_err(|e| format!("Could not ask Steam to close: {e}"))?;
    let start = std::time::Instant::now();
    while setup::steam_running() {
        if start.elapsed() > STEAM_QUIT {
            return Err("Steam did not close; close it and try again.".into());
        }
        std::thread::sleep(Duration::from_secs(1));
    }
    Ok(())
}

/// Start Steam again after it was closed for the shortcut. Best effort.
pub fn start_steam(os: Os) {
    if let Some(command) = setup::steam_command(os, false) {
        let mut cmd = std::process::Command::new(&command.program);
        cmd.args(&command.args);
        crate::no_console_window(&mut cmd);
        let _ = cmd.spawn();
    }
}

/// The dump folder for the launcher's artwork: the first game's that has one.
fn dump(cx: &Context) -> Option<PathBuf> {
    Game::ALL
        .into_iter()
        .find_map(|game| setup::dump_folder(game, cx.env, Some(&cx.dirs)))
}

/// The program the Steam shortcut starts: inside a Linux AppImage the AppImage file itself
/// (`APPIMAGE`, set by its runtime; `current_exe()` is inside a mount that disappears when the
/// launcher exits), else `current_exe()`.
fn shortcut_target(cx: &Context) -> Result<PathBuf, String> {
    let appimage = (cx.env)("APPIMAGE");
    match std::env::current_exe() {
        Ok(exe) => Ok(setup::resolve_shortcut_target(
            cx.os,
            appimage.as_deref(),
            &exe,
        )),
        Err(e) => {
            let candidate = setup::resolve_shortcut_target(
                cx.os,
                appimage.as_deref(),
                std::path::Path::new(""),
            );
            if candidate.as_os_str().is_empty() {
                Err(format!("Cannot find this program: {e}"))
            } else {
                Ok(candidate)
            }
        }
    }
}

/// Add this program to Steam, in a sentence.
fn add_to_steam(cx: &Context) -> Result<String, String> {
    let userdata = setup::userdata(cx.os, &cx.vars)
        .ok_or("Steam is not installed for this user: there is no Steam userdata folder.")?;
    let exe = shortcut_target(cx)?;
    let images = setup::launcher_images(dump(cx).as_deref());
    let added = setup::add_to_steam(&userdata, &exe, &images, &setup::steam_running)
        .map_err(|e| message(&e))?;
    Ok(added_text(added.shortcuts.len(), added.images.len()))
}

/// "Added to Steam for 2 users, with 1 picture."
pub fn added_text(users: usize, images: usize) -> String {
    let plural =
        |n: usize, one: &str, many: &str| format!("{n} {}", if n == 1 { one } else { many });
    format!(
        "Added to Steam for {}, with {}. It shows in the library as {}.",
        plural(users, "user", "users"),
        plural(images, "picture", "pictures"),
        setup::SHORTCUT_NAME
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU32, Ordering};
    use std::sync::mpsc;
    use uncharted_core::recipe::Hub;

    /// A fresh temp folder under `std::env::temp_dir()`, removed on drop.
    struct Temp(PathBuf);

    impl Temp {
        fn new() -> Temp {
            static N: AtomicU32 = AtomicU32::new(0);
            let path = std::env::temp_dir().join(format!(
                "uncharted-app-work-test-{}-{}",
                std::process::id(),
                N.fetch_add(1, Ordering::Relaxed)
            ));
            let _ = std::fs::remove_dir_all(&path);
            std::fs::create_dir_all(&path).unwrap();
            Temp(path)
        }

        fn path(&self) -> &std::path::Path {
            &self.0
        }
    }

    impl Drop for Temp {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    fn context(root: &std::path::Path) -> Context {
        let vars = Vars {
            home: root.join("home"),
            data: root.join("data"),
            config: root.join("config"),
        };
        Context {
            os: Os::Linux,
            dirs: AppDirs::new(&vars),
            vars,
            env: |_| None,
        }
    }

    fn events(job: Job, cx: &Context) -> Vec<Event> {
        let (tx, rx) = mpsc::channel();
        run(job, cx, &tx);
        drop(tx);
        rx.into_iter().collect()
    }

    #[test]
    fn scan_finds_a_dump_under_games() {
        let root = Temp::new();
        let cx = context(root.path());
        let dump = cx.vars.home.join("Games").join("CUSA02320");
        std::fs::create_dir_all(dump.join("sce_sys")).unwrap();
        std::fs::write(dump.join("sce_sys").join("param.sfo"), b"x").unwrap();
        assert_eq!(events(Job::Scan, &cx), [Event::Candidates(vec![dump])]);
    }

    #[test]
    fn check_of_a_missing_folder_is_an_error_event() {
        let root = Temp::new();
        let cx = context(root.path());
        let folder = root.path().join("nothing");
        let got = events(Job::Check(folder.clone()), &cx);
        assert!(
            matches!(&got[..], [Event::Checked(f, Err(_))] if *f == folder),
            "{got:?}"
        );
    }

    #[test]
    fn prepare_reports_each_game_then_the_results() {
        let root = Temp::new();
        let cx = context(root.path());
        let plan = vec![(Game::U1, root.path().join("empty"))];
        let got = events(Job::Prepare(plan), &cx);
        assert_eq!(got.len(), 2);
        assert_eq!(
            got[0],
            Event::Preparing {
                index: 0,
                game: Game::U1
            }
        );
        assert!(matches!(&got[1], Event::Prepared(done) if done[0].result.is_err()));
    }

    #[test]
    fn discovery_lists_the_hubs_that_serve_this_device() {
        // The in-process mDNS fake: a hub for linux and one that only serves windows.
        let net = hub::MemoryMdns::new();
        let announce = |hub_kind, target, last| {
            let a = hub::Announcement {
                hub: hub_kind,
                targets: vec![target],
                port: 47_210,
                addrs: vec![std::net::IpAddr::from([192, 168, 1, last])],
            };
            hub::announce(&net, &a).unwrap();
        };
        announce(Hub::StrixHalo, Os::Linux, 20);
        announce(Hub::Desktop, Os::Windows, 21);
        let got = hubs(hub::discover_on(&net, 1), Os::Linux);
        let Event::Hubs(Ok(choices)) = got else {
            panic!("{got:?}");
        };
        assert_eq!(choices.len(), 1);
        assert_eq!(choices[0].addr.to_string(), "192.168.1.20:47210");
        assert_eq!(choices[0].name, Hub::StrixHalo.key());
    }

    #[test]
    fn a_discovery_error_is_a_message() {
        let got = hubs(
            Err(uncharted_core::Error::Hub("the mDNS daemon stopped".into())),
            Os::Linux,
        );
        assert!(
            matches!(&got, Event::Hubs(Err(m)) if m.contains("mDNS daemon stopped")),
            "{got:?}"
        );
    }

    #[test]
    fn a_hub_that_does_not_answer_is_an_error() {
        let root = Temp::new();
        // A port nothing listens on: bind one, then free it.
        let addr = std::net::TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap();
        let hub = client::HubChoice {
            label: addr.to_string(),
            name: addr.to_string(),
            addr,
        };
        let got = events(
            Job::PairPull {
                hub,
                code: "123456".into(),
            },
            &context(root.path()),
        );
        assert!(matches!(got.last(), Some(Event::Pulled(Err(_)))), "{got:?}");
    }

    #[test]
    fn ui_jobs_send_nothing() {
        let root = Temp::new();
        let cx = context(root.path());
        assert!(events(Job::EditField, &cx).is_empty());
        assert!(events(Job::Finish { start_steam: true }, &cx).is_empty());
    }

    #[test]
    fn the_added_sentence() {
        assert_eq!(
            added_text(1, 2),
            "Added to Steam for 1 user, with 2 pictures. It shows in the library as \
             Uncharted: The Nathan Drake Collection."
        );
        assert!(added_text(2, 1).starts_with("Added to Steam for 2 users, with 1 picture."));
    }

    struct FakeRelay {
        nextcloud: Result<uncharted_core::relay::RelayAccountStatus, String>,
        oauth: Result<uncharted_core::relay::RelayChallenge, String>,
    }

    impl uncharted_core::relay::RelaySetup for FakeRelay {
        fn status(&self) -> uncharted_core::Result<uncharted_core::relay::RelayAccountStatus> {
            Ok(uncharted_core::relay::RelayAccountStatus::default())
        }

        fn sign_in_nextcloud(
            &self,
            _url: &str,
            _account: &str,
            _app_password: &str,
        ) -> uncharted_core::Result<uncharted_core::relay::RelayAccountStatus> {
            self.nextcloud.clone().map_err(uncharted_core::Error::Saves)
        }

        fn start_oauth(
            &self,
            _service: uncharted_core::relay::CloudService,
        ) -> uncharted_core::Result<uncharted_core::relay::RelayChallenge> {
            self.oauth.clone().map_err(uncharted_core::Error::Saves)
        }

        fn sign_out(&self) -> uncharted_core::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn relay_jobs_forward_success_and_credential_errors() {
        use uncharted_core::relay::{CloudService, RelayAccountStatus, RelayChallenge};

        let root = Temp::new();
        let cx = context(root.path());
        let ok_relay = FakeRelay {
            nextcloud: Ok(RelayAccountStatus {
                service: Some(CloudService::Nextcloud),
                account: Some("nathan".into()),
                configured: true,
            }),
            oauth: Ok(RelayChallenge {
                service: CloudService::GoogleDrive,
                verification_url: "https://example.invalid/device".into(),
                user_code: Some("ABCD-1234".into()),
                qr: None,
            }),
        };

        let (tx, rx) = mpsc::channel();
        run_with_relay(
            Job::RelaySignInNextcloud {
                url: "https://nc.example.invalid".into(),
                account: "nathan".into(),
                password: "secret".into(),
            },
            &cx,
            &ok_relay,
            &tx,
        );
        assert_eq!(
            rx.try_recv().unwrap(),
            Event::RelaySignedIn(Ok(RelayAccountStatus {
                service: Some(CloudService::Nextcloud),
                account: Some("nathan".into()),
                configured: true,
            }))
        );

        run_with_relay(
            Job::RelayStartOAuth(CloudService::GoogleDrive),
            &cx,
            &ok_relay,
            &tx,
        );
        assert_eq!(
            rx.try_recv().unwrap(),
            Event::RelayChallenge(Ok(RelayChallenge {
                service: CloudService::GoogleDrive,
                verification_url: "https://example.invalid/device".into(),
                user_code: Some("ABCD-1234".into()),
                qr: None,
            }))
        );

        let locked_relay = FakeRelay {
            nextcloud: Err("Save Relay could not access the system credential store.".into()),
            oauth: Err("Could not start Google Drive sign-in.".into()),
        };
        run_with_relay(
            Job::RelaySignInNextcloud {
                url: "https://nc.example.invalid".into(),
                account: "nathan".into(),
                password: "secret".into(),
            },
            &cx,
            &locked_relay,
            &tx,
        );
        assert!(matches!(
            rx.try_recv().unwrap(),
            Event::RelaySignedIn(Err(msg)) if msg.contains("credential store")
        ));
        run_with_relay(
            Job::RelayStartOAuth(CloudService::GoogleDrive),
            &cx,
            &locked_relay,
            &tx,
        );
        assert!(matches!(
            rx.try_recv().unwrap(),
            Event::RelayChallenge(Err(msg)) if msg.contains("Google Drive")
        ));
    }

    #[test]
    fn prepare_job_wires_data_patches_and_trophies_when_key_set() {
        use uncharted_core::trophies::{TrophyKey, TRP_MAGIC};

        const KEY_HEX: &str = "6e6f7420746865207265616c206b6579";
        fn put(data: &mut [u8], at: usize, bytes: &[u8]) {
            data[at..at + bytes.len()].copy_from_slice(bytes);
        }
        fn tiny_elf(
            ids: &[(u64, u64, u64, &str)],
            symbols: &[(&str, u8, u8, u16, u64)],
            procparam: bool,
        ) -> Vec<u8> {
            let mut strings = vec![0u8];
            let mut intern = |s: &str| -> u64 {
                if s.is_empty() {
                    return 0;
                }
                let at = strings.len() as u64;
                strings.extend_from_slice(s.as_bytes());
                strings.push(0);
                at
            };
            let id_names: Vec<u64> = ids.iter().map(|id| intern(id.3)).collect();
            let sym_names: Vec<u64> = symbols.iter().map(|s| intern(s.0)).collect();
            while strings.len() % 8 != 0 {
                strings.push(0);
            }
            let mut blob = strings.clone();
            let symtab = blob.len() as u64;
            for (&(_, kind, binding, section, value), name) in symbols.iter().zip(&sym_names) {
                blob.extend_from_slice(&(*name as u32).to_le_bytes());
                blob.push((binding << 4) | kind);
                blob.push(0);
                blob.extend_from_slice(&section.to_le_bytes());
                blob.extend_from_slice(&value.to_le_bytes());
                blob.extend_from_slice(&u64::from(section != 0).to_le_bytes());
            }
            let rel = blob.len() as u64;
            let mut dynamic = vec![
                (12u64, 0u64),
                (0x6100_0035u64, 0u64),
                (0x6100_0037, strings.len() as u64),
                (0x6100_0039, symtab),
                (0x6100_003f, symbols.len() as u64 * 24),
                (0x6100_0029, rel),
                (0x6100_002d, 0),
                (0x6100_002f, rel),
                (0x6100_0031, 0),
            ];
            for (&(tag, id, ver, _), name) in ids.iter().zip(&id_names) {
                dynamic.push((tag, (id << 48) | (ver << 32) | name));
            }
            dynamic.push((0, 0));
            let mut code = vec![0u8; 0x40];
            code[0] = 0xc3;
            let mut headers = vec![
                (1u32, 5u32, 0x1000u64, 0u64, 0x40u64, 0x1000u64, 0x1000u64),
                (7u32, 4u32, 0x1000u64, 0u64, 8u64, 8u64, 8u64),
                (0x6100_0000, 4, 0x2000, 0, blob.len() as u64, 0, 16),
                (
                    2,
                    4,
                    0x3000,
                    0,
                    dynamic.len() as u64 * 16,
                    dynamic.len() as u64 * 16,
                    8,
                ),
            ];
            if procparam {
                headers.push((0x6100_0001, 4, 0x1100, 0x100, 0, 0x40, 8));
            }
            let mut data = vec![0u8; 0x3000 + dynamic.len() * 16];
            put(&mut data, 0, b"\x7fELF\x02\x01\x01");
            put(&mut data, 18, &62u16.to_le_bytes());
            put(&mut data, 32, &64u64.to_le_bytes());
            put(&mut data, 54, &56u16.to_le_bytes());
            put(&mut data, 56, &(headers.len() as u16).to_le_bytes());
            for (i, (k, f, off, va, fsz, msz, al)) in headers.iter().enumerate() {
                let at = 64 + i * 56;
                put(&mut data, at, &k.to_le_bytes());
                put(&mut data, at + 4, &f.to_le_bytes());
                for (field, val) in [(8, off), (16, va), (32, fsz), (40, msz), (48, al)] {
                    put(&mut data, at + field, &val.to_le_bytes());
                }
            }
            put(&mut data, 0x1000, &code);
            put(&mut data, 0x2000, &blob);
            for (i, (t, v)) in dynamic.iter().enumerate() {
                put(&mut data, 0x3000 + i * 16, &t.to_le_bytes());
                put(&mut data, 0x3000 + i * 16 + 8, &v.to_le_bytes());
            }
            data
        }
        fn sfo(title_id: &str, app_ver: &str) -> Vec<u8> {
            let pairs = [("TITLE_ID", title_id), ("APP_VER", app_ver)];
            let (mut keys, mut values, mut entries) = (Vec::new(), Vec::new(), Vec::new());
            for (k, v) in pairs {
                let ko = keys.len() as u16;
                keys.extend_from_slice(k.as_bytes());
                keys.push(0);
                let vo = values.len() as u32;
                values.extend_from_slice(v.as_bytes());
                values.push(0);
                let len = (v.len() + 1) as u32;
                entries.extend_from_slice(&ko.to_le_bytes());
                entries.extend_from_slice(&0x0204u16.to_le_bytes());
                entries.extend_from_slice(&len.to_le_bytes());
                entries.extend_from_slice(&len.to_le_bytes());
                entries.extend_from_slice(&vo.to_le_bytes());
            }
            let kb = 20 + entries.len();
            let vb = kb + keys.len();
            let mut out = b"\0PSF".to_vec();
            out.extend_from_slice(&0x0000_0101u32.to_le_bytes());
            out.extend_from_slice(&(kb as u32).to_le_bytes());
            out.extend_from_slice(&(vb as u32).to_le_bytes());
            out.extend_from_slice(&(pairs.len() as u32).to_le_bytes());
            out.extend(entries);
            out.extend(keys);
            out.extend(values);
            out
        }

        let root = Temp::new();
        let mut cx = context(root.path());
        fn key_env(k: &str) -> Option<String> {
            (k == "BB_TROPHY_KEY").then(|| KEY_HEX.to_owned())
        }
        cx.env = key_env;

        let dump = root.path().join("dump");
        std::fs::create_dir_all(dump.join("sce_sys/trophy")).unwrap();
        std::fs::create_dir_all(dump.join("sce_module")).unwrap();
        std::fs::create_dir_all(dump.join("u1data")).unwrap();
        std::fs::write(
            dump.join("eboot.bin"),
            tiny_elf(
                &[
                    (0x6100_0015, 0, 1, "libc"),
                    (0x6100_0015, 1, 1, "libSceFios2"),
                    (0x6100_000f, 0, 1, "libc"),
                    (0x6100_000f, 1, 1, "libSceFios2"),
                ],
                &[("", 3, 0, 0, 0)],
                true,
            ),
        )
        .unwrap();
        std::fs::write(
            dump.join("sce_module/libc.prx"),
            tiny_elf(
                &[(0x6100_0013, 0, 1, "libc"), (0x6100_000d, 0, 1, "libc")],
                &[("", 3, 0, 1, 0), ("bzQExy189ZI#A#A", 2, 1, 1, 0)],
                false,
            ),
        )
        .unwrap();
        std::fs::write(
            dump.join("sce_module/libSceFios2.prx"),
            tiny_elf(
                &[
                    (0x6100_0013, 0, 1, "libSceFios2"),
                    (0x6100_000d, 0, 1, "libSceFios2"),
                ],
                &[("", 3, 0, 1, 0)],
                false,
            ),
        )
        .unwrap();
        std::fs::write(dump.join("sce_sys/param.sfo"), sfo("CUSA02320", "01.00")).unwrap();

        let key = TrophyKey::from_hex(KEY_HEX).unwrap();
        let aes = key.title_key("NPWR09798_00").unwrap();
        let enc = |xml: &str| -> Vec<u8> {
            let mut body = vec![0u8; 16];
            body.extend_from_slice(xml.as_bytes());
            body.resize(body.len().div_ceil(16) * 16, 0);
            let (mut out, mut prev) = (Vec::new(), [0u8; 16]);
            for chunk in body.chunks(16) {
                let mut blk = [0u8; 16];
                for i in 0..16 {
                    blk[i] = chunk[i] ^ prev[i];
                }
                prev = aes.encrypt_block(&blk);
                out.extend_from_slice(&prev);
            }
            out
        };
        let conf = "<trophyconf version=\"1.1\"><npcommid>NPWR09798_00</npcommid><group id=\"001\"/><trophy id=\"000\" hidden=\"no\" ttype=\"P\" pid=\"-1\"/></trophyconf>";
        let es = "<trophyconf><npcommid>NPWR09798_00</npcommid><title-name>U1</title-name><title-detail>D</title-detail><group id=\"001\"><name>G</name></group><trophy id=\"000\" ttype=\"P\"><name>Platino</name><detail>Todo</detail></trophy></trophyconf>";
        let entries = [
            ("TROPCONF.ESFM", 3u32, enc(conf)),
            ("TROP_03.ESFM", 3u32, enc(es)),
        ];
        let (mut table, mut body) = (Vec::new(), Vec::new());
        let off0 = 0x60 + 64 * entries.len() as u64;
        for (name, flag, blob) in &entries {
            let mut row = name.as_bytes().to_vec();
            row.resize(32, 0);
            row.extend_from_slice(&(off0 + body.len() as u64).to_be_bytes());
            row.extend_from_slice(&(blob.len() as u64).to_be_bytes());
            row.extend_from_slice(&flag.to_be_bytes());
            row.resize(64, 0);
            table.extend(row);
            body.extend_from_slice(blob);
        }
        let mut trp = Vec::new();
        trp.extend_from_slice(&TRP_MAGIC.to_be_bytes());
        trp.extend_from_slice(&3u32.to_be_bytes());
        trp.extend_from_slice(&((0x60 + table.len() + body.len()) as u64).to_be_bytes());
        trp.extend_from_slice(&(entries.len() as u32).to_be_bytes());
        trp.extend_from_slice(&64u32.to_be_bytes());
        trp.extend_from_slice(&0u32.to_be_bytes());
        trp.resize(0x60, 0);
        trp.extend(table);
        trp.extend(body);
        std::fs::write(dump.join("sce_sys/trophy/trophy01.trp"), trp).unwrap();

        let patches_dir = cx.dirs.data.join("patches");
        std::fs::create_dir_all(&patches_dir).unwrap();
        std::fs::write(
            patches_dir.join("u1.xml"),
            r#"<?xml version="1.0"?><Patches><TitleID><ID>CUSA02320</ID></TitleID><Metadata Name="Nop" Author="t" AppVer="01.00" AppElf="eboot.bin" isEnabled="true"><PatchList><Line Type="bytes" Address="0x00400010" Value="90 90"/></PatchList></Metadata></Patches>"#,
        )
        .unwrap();
        uncharted_core::language::write_setting(&cx.dirs.settings(), "es").unwrap();

        let got = events(Job::Prepare(vec![(Game::U1, dump)]), &cx);
        assert!(matches!(got.last(), Some(Event::Prepared(done)) if done[0].result.is_ok()));
        let install = cx.dirs.install("u1");
        assert!(install.join("patches.bin").is_file());
        assert!(install
            .join(uncharted_core::prepare::SHADER_PRELOAD_FILE)
            .is_file());
        let cached = uncharted_core::trophies::read_cache(&install.join("trophy")).unwrap();
        assert_eq!(cached.trophies[0].name, "Platino");
        // M12 (#857): Prepare also publishes hub bundles and records this device in fleet.txt.
        let fleet_records =
            uncharted_core::fleet::read_records(&cx.dirs.config.join(setup::FLEET_FILE)).unwrap();
        assert_eq!(fleet_records.len(), 1);
    }

    #[test]
    fn serve_hub_job_publishes_bundles_and_emits_pairing_code_or_error() {
        let temp = Temp::new();
        let cx = context(&temp.0);
        let u2 = cx.dirs.install("u2");
        std::fs::create_dir_all(u2.join("shaders")).unwrap();
        std::fs::write(u2.join("install.json"), r#"{"game":"u2","files":[]}"#).unwrap();
        std::fs::write(
            u2.join("shaders/preload.manifest"),
            "uncharted-shader-preload 1\n",
        )
        .unwrap();

        let got = events(
            Job::ServeHub {
                stop_after: Some(0),
            },
            &cx,
        );
        assert!(!got.is_empty());
        match &got[0] {
            Event::HubServing {
                code,
                addr,
                targets,
            } => {
                assert_eq!(code.chars().filter(|c| c.is_ascii_digit()).count(), 6);
                assert!(!addr.is_empty());
                assert!(!targets.is_empty());
            }
            Event::HubError(msg) => {
                // On platforms without protected peer storage, HubError is returned cleanly.
                assert!(!msg.is_empty());
            }
            other => panic!("unexpected serve_hub event: {other:?}"),
        }
        assert!(cx.dirs.config.join(setup::FLEET_FILE).is_file());
    }

    #[test]
    fn shortcut_target_uses_appimage_on_linux_only() {
        let temp = Temp::new();
        let mut cx = context(temp.path());
        fn appimage_env(k: &str) -> Option<String> {
            (k == "APPIMAGE").then(|| "/opt/Uncharted-Universal.AppImage".to_owned())
        }
        fn empty_appimage_env(k: &str) -> Option<String> {
            (k == "APPIMAGE").then(String::new)
        }

        // Linux with non-empty APPIMAGE resolves to the AppImage file.
        cx.os = Os::Linux;
        cx.env = appimage_env;
        assert_eq!(
            shortcut_target(&cx).unwrap(),
            PathBuf::from("/opt/Uncharted-Universal.AppImage")
        );

        // Linux with empty APPIMAGE falls back to current_exe().
        cx.env = empty_appimage_env;
        assert_eq!(
            shortcut_target(&cx).unwrap(),
            std::env::current_exe().unwrap()
        );

        // Non-Linux ignores APPIMAGE even when set.
        cx.os = Os::Windows;
        cx.env = appimage_env;
        assert_eq!(
            shortcut_target(&cx).unwrap(),
            std::env::current_exe().unwrap()
        );
    }
}
