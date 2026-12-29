//! Teaching guide — What it does: `uncharted-universal setup`: the guided first run of the app (roadmap 2.05) without the window, step for step with...
//! How it fits: Called by crates/cli/src/commands.rs, crates/cli/src/main.rs; coordinates with super::Outcome, uncharted_core.
//! What to read next: crates/cli/src/commands.rs and crates/core/src/lib.rs.
//!
//! `uncharted-universal setup`: the guided first run of the app (roadmap 2.05) without the
//! window, step for step with the same `uncharted_core::setup` calls.
//!
//! ```text
//! uncharted-universal setup [status]
//! uncharted-universal setup hub    [<dump folder>] [u1|u2|u3]
//! uncharted-universal setup client <address:port> <six-digit code>
//! uncharted-universal setup steam  [--close-steam]
//! ```
//!
//! `hub` checks the dump (the folder given, else `BB_GAME_DIR*` or the noted folder, else the
//! first dump found nearby) and prepares its games, or only the one named. `client` pairs with
//! the hub and pulls the prepared games. `steam` adds the launcher to Steam; while Steam is open
//! it stops, unless `--close-steam` lets it close Steam and start it again afterwards.

use super::Outcome;
use std::fmt::Write as _;
use std::path::PathBuf;
use std::time::Duration;
use uncharted_core::games::Game;
use uncharted_core::platform::{AppDirs, Os, Vars};
use uncharted_core::prepare::PrepareOptions;
use uncharted_core::setup::{self, client};
use uncharted_core::{dump, Error};

pub const USAGE: &str = "usage: uncharted-universal setup [status]
       uncharted-universal setup hub [<dump folder>] [u1|u2|u3]
       uncharted-universal setup client <address:port> <six-digit code>
       uncharted-universal setup steam [--close-steam]
       uncharted-universal setup relay [status|nextcloud <url> <user> <password>|oauth <gdrive|dropbox>|sign-out]
";

/// How long Steam gets to quit.
const STEAM_QUIT: Duration = Duration::from_secs(60);

/// Where setup works: this device, or temp folders in the tests.
pub struct Cx<'a> {
    pub os: Os,
    pub vars: Vars,
    pub dirs: AppDirs,
    pub env: &'a dyn Fn(&str) -> Option<String>,
    pub steam_running: &'a dyn Fn() -> bool,
    /// The launcher the Steam shortcut starts.
    pub app_exe: PathBuf,
}

/// `uncharted-app` beside `exe`.
fn app_exe(exe: &std::path::Path, os: Os) -> PathBuf {
    uncharted_core::launch::beside_exe_for_os(exe, "uncharted-app", os)
}

/// Run `setup` using `ctx`, capturing progress lines into `Outcome::stderr` instead of reading
/// real host environment/Steam state or writing directly to process stderr.
pub fn run_with_ctx(args: &[String], ctx: &crate::Ctx) -> Outcome {
    let env = |k: &str| ctx.var(k);
    let vars = match Vars::from_lookup(ctx.os, env) {
        Ok(vars) => vars,
        Err(err) => return fail(format!("cannot find this device's folders: {err}")),
    };
    let cx = Cx {
        os: ctx.os,
        dirs: AppDirs::new(&vars),
        vars,
        env: &env,
        steam_running: &*ctx.steam_running,
        app_exe: app_exe(&ctx.exe, ctx.os),
    };
    let mut notes = Vec::new();
    let mut out = run(args, &cx, &mut |line| notes.push(line.to_owned()));
    if !notes.is_empty() {
        let mut prefix = String::new();
        for note in notes {
            prefix.push_str(&note);
            prefix.push('\n');
        }
        prefix.push_str(&out.stderr);
        out.stderr = prefix;
    }
    out
}

fn fail(message: String) -> Outcome {
    Outcome {
        stdout: String::new(),
        stderr: format!("uncharted-universal setup: {message}\n"),
        code: 1,
    }
}

fn usage(problem: &str) -> Outcome {
    Outcome {
        stdout: String::new(),
        stderr: format!("uncharted-universal setup: {problem}\n\n{USAGE}"),
        code: 2,
    }
}

fn done(stdout: String) -> Outcome {
    Outcome {
        stdout,
        stderr: String::new(),
        code: 0,
    }
}

/// Run `setup` with `args` (after `setup`); `progress` gets a line as each long step starts.
pub fn run(args: &[String], cx: &Cx, progress: &mut dyn FnMut(&str)) -> Outcome {
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    if args.contains(&"--") {
        return usage("unexpected argument '--'");
    }
    match args.as_slice() {
        [] | ["status"] => done(status(cx)),
        ["-h" | "--help" | "help"] => done(USAGE.to_owned()),
        ["hub", rest @ ..] => hub(rest, cx, progress),
        ["client", addr, code] => client(addr, code, cx, progress),
        ["client", ..] => usage("client takes the hub's address:port and the six-digit code"),
        ["steam"] => steam(cx, false, progress),
        ["steam", "--close-steam"] => steam(cx, true, progress),
        ["relay", rest @ ..] => relay_cmd(rest, cx),
        [other, ..] => usage(&format!("unknown step '{other}'")),
    }
}

/// What is set up on this device.
fn status(cx: &Cx) -> String {
    let installed = setup::installed_games(&cx.dirs);
    let mut out = String::new();
    let names: Vec<&str> = installed.iter().map(|g| g.key()).collect();
    let _ = writeln!(
        out,
        "installed: {}",
        if names.is_empty() {
            "none".to_owned()
        } else {
            names.join(" ")
        }
    );
    let _ = writeln!(
        out,
        "paired hub: {}",
        if setup::has_peers(&cx.dirs) {
            "yes"
        } else {
            "no"
        }
    );
    let dump = Game::ALL
        .into_iter()
        .find_map(|game| setup::dump_folder(game, cx.env, Some(&cx.dirs)));
    let _ = writeln!(
        out,
        "dump folder: {}",
        dump.map_or("not known".to_owned(), |d| d.display().to_string())
    );
    let _ = writeln!(
        out,
        "first run: {}",
        if setup::is_first_run(&cx.dirs) {
            "needed (setup hub or setup client)"
        } else {
            "done"
        }
    );
    out
}

/// The hub path: check the dump, prepare its games.
fn hub(args: &[&str], cx: &Cx, progress: &mut dyn FnMut(&str)) -> Outcome {
    let (folder, only) = match args {
        [] => (None, None),
        [one] => match Game::from_key(one) {
            Some(game) => (None, Some(game)),
            None => (Some(PathBuf::from(one)), None),
        },
        [folder, game] => match Game::from_key(game) {
            Some(game) => (Some(PathBuf::from(folder)), Some(game)),
            None => return usage(&format!("unknown game '{game}' (u1, u2 or u3)")),
        },
        _ => return usage("hub takes a dump folder and a game, both optional"),
    };
    let Some(folder) = folder.or_else(|| find_dump(cx, only)) else {
        return fail(
            "no dump found: give its folder, as setup hub /home/deck/Games/<TITLE_ID>".into(),
        );
    };
    progress(&format!("checking {}", folder.display()));
    let report = match dump::check(&folder) {
        Ok(report) => report,
        Err(err) => return fail(message(&err)),
    };
    let mut out = String::new();
    for found in &report.games {
        let _ = writeln!(
            out,
            "found {} {}",
            found.game.key(),
            found.app_ver.as_deref().unwrap_or("(version unknown)")
        );
    }
    for problem in &report.problems {
        let _ = writeln!(out, "problem: {problem}");
    }
    let plan = if setup::can_prepare(&report) {
        setup::prepare_plan(&report, only)
    } else {
        Vec::new()
    };
    if plan.is_empty() {
        return Outcome {
            stdout: out,
            stderr: "uncharted-universal setup: nothing in this dump can be prepared\n".into(),
            code: 1,
        };
    }
    let total = plan.len();
    let bundled_root = cx.app_exe.parent().filter(|p| !p.as_os_str().is_empty());
    let patches = setup::resolve_patch_source(&cx.dirs, cx.env, bundled_root).unwrap_or(None);
    let options = PrepareOptions {
        patches,
        ..PrepareOptions::default()
    };
    let results = setup::prepare_all(&plan, &cx.dirs, &options, |index, game| {
        progress(&format!(
            "preparing {} ({} of {total})",
            game.name(),
            index + 1
        ))
    });
    setup::prepare_trophies_for_results(&plan, &results, &cx.dirs, cx.env);
    let mut failed = false;
    for prepared in &results {
        match &prepared.result {
            Ok(_) => {
                let _ = writeln!(out, "prepared {}", prepared.game.key());
            }
            Err(err) => {
                failed = true;
                let _ = writeln!(out, "failed {}: {err}", prepared.game.key());
            }
        }
    }
    Outcome {
        stdout: out,
        stderr: String::new(),
        code: u8::from(failed),
    }
}

/// The dump the hub path uses when no folder is given: the configured or noted one, else the
/// first found nearby.
fn find_dump(cx: &Cx, only: Option<Game>) -> Option<PathBuf> {
    let games = only.map_or(Game::ALL.to_vec(), |g| vec![g]);
    games
        .into_iter()
        .find_map(|game| setup::dump_folder(game, cx.env, Some(&cx.dirs)))
        .or_else(|| {
            let roots = setup::search_roots(&cx.vars, cx.env, Some(&cx.dirs));
            setup::dump_candidates(&roots).into_iter().next()
        })
}

/// The client path: pair with the hub and pull its prepared games.
fn client(addr: &str, code: &str, cx: &Cx, progress: &mut dyn FnMut(&str)) -> Outcome {
    let hub = match client::hub_address(addr) {
        Ok(hub) => hub,
        Err(err) => return fail(message(&err)),
    };
    progress(&format!("pairing with {} and pulling the games", hub.label));
    let pulled = client::pair_and_pull_service(
        hub.addr,
        code,
        &uncharted_core::setup::device_name(cx.env),
        &cx.dirs,
        cx.os,
    );
    match pulled {
        Ok(pulled) => {
            let mut out = String::new();
            for game in &pulled.games {
                let _ = writeln!(out, "installed {}", game.key());
            }
            let _ = writeln!(out, "received {}", setup::bytes_text(pulled.bytes));
            if let Some(note) = pulled.peer_note {
                let _ = writeln!(out, "hub not remembered: {note}");
            }
            done(out)
        }
        Err(err) => fail(message(&err)),
    }
}

/// Add the launcher to Steam.
fn steam(cx: &Cx, close: bool, progress: &mut dyn FnMut(&str)) -> Outcome {
    let Some(userdata) = setup::userdata(cx.os, &cx.vars) else {
        return fail("Steam is not installed for this user: no Steam userdata folder".into());
    };
    let closed = if (cx.steam_running)() {
        if !close {
            return fail("Steam is open; close it first, or run setup steam --close-steam".into());
        }
        progress("closing Steam");
        if let Err(err) = close_steam(cx) {
            return fail(err);
        }
        true
    } else {
        false
    };
    let dump = Game::ALL
        .into_iter()
        .find_map(|game| setup::dump_folder(game, cx.env, Some(&cx.dirs)));
    let images = setup::launcher_images(dump.as_deref());
    let target = steam_shortcut_target(cx);
    let result = setup::add_to_steam(&userdata, &target, &images, cx.steam_running);
    if closed {
        if let Some(command) = setup::steam_command(cx.os, false) {
            progress("starting Steam again");
            let _ = std::process::Command::new(&command.program)
                .args(&command.args)
                .spawn();
        }
    }
    match result {
        Ok(added) => {
            let mut out = String::new();
            for path in added.shortcuts.iter().chain(&added.images) {
                let _ = writeln!(out, "wrote {}", path.display());
            }
            let _ = writeln!(
                out,
                "added {} (app id {})",
                setup::SHORTCUT_NAME,
                added.app_id
            );
            done(out)
        }
        Err(err) => fail(message(&err)),
    }
}

/// The launcher path written into Steam's `shortcuts.vdf`: inside a Linux AppImage the AppImage
/// file itself (`APPIMAGE`), else `cx.app_exe`. Keeping `cx.app_exe` untouched preserves
/// `current_exe().parent()` resolution for bundled `save-relay` and `save-relay-manifests`.
fn steam_shortcut_target(cx: &Cx) -> PathBuf {
    setup::resolve_shortcut_target(cx.os, (cx.env)("APPIMAGE").as_deref(), &cx.app_exe)
}

fn close_steam(cx: &Cx) -> Result<(), String> {
    let command = setup::steam_command(cx.os, true).ok_or("this device has no Steam")?;
    std::process::Command::new(&command.program)
        .args(&command.args)
        .status()
        .map_err(|e| format!("could not ask Steam to close: {e}"))?;
    let start = std::time::Instant::now();
    while (cx.steam_running)() {
        if start.elapsed() > STEAM_QUIT {
            return Err("Steam did not close; close it and try again".into());
        }
        std::thread::sleep(Duration::from_secs(1));
    }
    Ok(())
}

/// A core error in plain words: a hub's own message without the "Build hub:" prefix.
fn message(err: &Error) -> String {
    match err {
        Error::Hub(m) => m.clone(),
        other => other.to_string(),
    }
}

fn relay_cmd(args: &[&str], cx: &Cx) -> Outcome {
    use uncharted_core::relay::{CloudService, DesktopRelay, RelaySetup};
    let relay = DesktopRelay {
        program: cx
            .app_exe
            .with_file_name(format!("save-relay{}", std::env::consts::EXE_SUFFIX)),
        manifests: cx
            .app_exe
            .parent()
            .unwrap_or_else(|| std::path::Path::new("."))
            .join("save-relay-manifests"),
    };
    match args {
        [] | ["status"] => match relay.status() {
            Ok(s) => done(format!(
                "configured: {}\nservice: {}\naccount: {}\n",
                if s.configured { "yes" } else { "no" },
                s.service.map(|sv| sv.name()).unwrap_or("none"),
                s.account.as_deref().unwrap_or("none"),
            )),
            Err(e) => fail(e.to_string()),
        },
        ["nextcloud", url, user, password] => match relay.sign_in_nextcloud(url, user, password) {
            Ok(s) => done(format!(
                "signed in to Nextcloud as {}\n",
                s.account.as_deref().unwrap_or(user)
            )),
            Err(e) => fail(e.to_string()),
        },
        ["oauth", svc] => {
            let Some(service) = CloudService::from_id(svc).filter(|s| *s != CloudService::Nextcloud)
            else {
                return usage("oauth takes gdrive or dropbox");
            };
            match relay.start_oauth(service) {
                Ok(ch) => {
                    let mut out = format!("open: {}\n", ch.verification_url);
                    if let Some(code) = ch.user_code {
                        let _ = writeln!(out, "code: {code}");
                    }
                    done(out)
                }
                Err(e) => fail(e.to_string()),
            }
        }
        ["sign-out"] => match relay.sign_out() {
            Ok(()) => done("signed out of Save Relay\n".to_owned()),
            Err(e) => fail(e.to_string()),
        },
        _ => usage("relay takes status, nextcloud <url> <user> <password>, oauth <gdrive|dropbox>, or sign-out"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fixtures::TempDir;
    use std::path::Path;

    fn no_env(_: &str) -> Option<String> {
        None
    }

    fn cx<'a>(root: &Path, running: &'a dyn Fn() -> bool) -> Cx<'a> {
        let vars = Vars {
            home: root.join("home"),
            data: root.join("data"),
            config: root.join("config"),
        };
        Cx {
            os: Os::Linux,
            dirs: AppDirs::new(&vars),
            vars,
            env: &no_env,
            steam_running: running,
            app_exe: root.join("uncharted-app"),
        }
    }

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| (*s).to_owned()).collect()
    }

    fn run_quiet(list: &[&str], cx: &Cx) -> Outcome {
        run(&args(list), cx, &mut |_| {})
    }

    #[test]
    fn status_of_a_new_device_says_first_run() {
        let temp = TempDir::new("setup-status-new");
        let out = run_quiet(&[], &cx(temp.path(), &|| false));
        assert_eq!(out.code, 0);
        assert_eq!(
            out.stdout,
            "installed: none\npaired hub: no\ndump folder: not known\n\
             first run: needed (setup hub or setup client)\n"
        );
        assert_eq!(
            run_quiet(&["status"], &cx(temp.path(), &|| false)).stdout,
            out.stdout
        );
    }

    #[test]
    fn status_lists_the_installs() {
        let temp = TempDir::new("setup-status-installs");
        let cx = cx(temp.path(), &|| false);
        let install = cx.dirs.install("u2");
        std::fs::create_dir_all(&install).unwrap();
        std::fs::write(install.join(uncharted_core::prepare::MANIFEST_FILE), "{}").unwrap();
        let out = run_quiet(&["status"], &cx);
        assert!(out.stdout.starts_with("installed: u2\n"), "{}", out.stdout);
        assert!(out.stdout.ends_with("first run: done\n"));
    }

    #[test]
    fn hub_without_a_dump_says_where_to_point_it() {
        let temp = TempDir::new("setup-hub-no-dump");
        let out = run_quiet(&["hub"], &cx(temp.path(), &|| false));
        assert_eq!(out.code, 1);
        assert!(out.stderr.contains("no dump found"), "{}", out.stderr);
        let out = run_quiet(&["hub", "/x", "u9"], &cx(temp.path(), &|| false));
        assert_eq!(out.code, 2);
        assert!(out.stderr.contains("unknown game 'u9'"));
    }

    #[test]
    fn hub_reports_a_folder_that_is_not_a_dump() {
        let temp = TempDir::new("setup-hub-not-dump");
        let folder = temp.path().join("empty");
        std::fs::create_dir_all(&folder).unwrap();
        let mut lines = Vec::new();
        let out = run(
            &args(&["hub", folder.to_str().unwrap()]),
            &cx(temp.path(), &|| false),
            &mut |l| lines.push(l.to_owned()),
        );
        assert_eq!(out.code, 1);
        assert!(lines[0].starts_with("checking "));
    }

    #[test]
    fn client_refuses_a_bad_address_and_needs_both_arguments() {
        let temp = TempDir::new("setup-client-bad-addr");
        let cx = cx(temp.path(), &|| false);
        let out = run_quiet(&["client", "192.168.1.20", "123456"], &cx);
        assert_eq!(out.code, 1);
        assert_eq!(
            out.stderr,
            "uncharted-universal setup: add the hub's port after its address, as \
             192.168.1.20:47210\n"
        );
        let out = run_quiet(&["client", "192.168.1.20:47210"], &cx);
        assert_eq!(out.code, 2);
        assert!(out.stderr.contains("usage:"));
    }

    #[test]
    fn steam_needs_its_userdata_and_stops_while_it_is_open() {
        let temp = TempDir::new("setup-steam");
        let out = run_quiet(&["steam"], &cx(temp.path(), &|| false));
        assert_eq!(out.code, 1);
        assert!(out.stderr.contains("no Steam userdata folder"));

        let userdata = temp.path().join("home/.local/share/Steam/userdata");
        std::fs::create_dir_all(userdata.join("1234/config")).unwrap();
        let out = run_quiet(&["steam"], &cx(temp.path(), &|| true));
        assert_eq!(out.code, 1, "{}", out.stderr);
        assert!(out.stderr.contains("--close-steam"), "{}", out.stderr);

        let out = run_quiet(&["steam"], &cx(temp.path(), &|| false));
        assert_eq!(out.code, 0, "{}", out.stderr);
        assert!(out.stdout.contains("shortcuts.vdf"), "{}", out.stdout);
        assert!(out
            .stdout
            .contains("added Uncharted: The Nathan Drake Collection (app id "));
    }

    #[test]
    fn unknown_steps_show_the_usage() {
        let temp = TempDir::new("setup-unknown");
        let out = run_quiet(&["frob"], &cx(temp.path(), &|| false));
        assert_eq!(out.code, 2);
        assert!(out.stderr.contains("unknown step 'frob'"));
        assert_eq!(
            run_quiet(&["--help"], &cx(temp.path(), &|| false)).stdout,
            USAGE
        );
    }

    #[test]
    fn relay_setup_reports_usage_and_never_writes_passwords() {
        let temp = TempDir::new("setup-relay");
        let c = cx(temp.path(), &|| false);
        assert_eq!(run_quiet(&["relay", "unknown"], &c).code, 2);
        assert_eq!(run_quiet(&["relay", "oauth", "box"], &c).code, 2);
        let out = run_quiet(
            &["relay", "nextcloud", "https://nc.example", "u", "secret-pw"],
            &c,
        );
        // Without a save-relay binary in temp, it fails cleanly without leaking the password.
        assert_eq!(out.code, 1);
        assert!(!out.stdout.contains("secret-pw"));
        assert!(!out.stderr.contains("secret-pw"));
    }

    #[test]
    fn setup_client_pairs_and_pulls_from_uuhub1_hub_service() {
        use std::net::TcpListener;
        use uncharted_core::hub::{HubService, PairingServer, SystemClock};

        let temp = TempDir::new("setup-client-uuhub1");
        let hub_root = temp.path().join("hub");
        let prepared = hub_root.join("installs");
        std::fs::create_dir_all(prepared.join("u3")).unwrap();
        std::fs::write(
            prepared.join("u3").join("install.json"),
            b"{\"game\":\"u3\"}\n",
        )
        .unwrap();
        std::fs::write(prepared.join("u3").join("boot.bin"), b"BBPROBE2 u3").unwrap();
        let hub_peers = hub_root.join("peers.json");
        let builds = hub_root.join("builds");
        let pairing =
            PairingServer::with_code("357913", "test-hub", &hub_peers, SystemClock).unwrap();
        let mut service =
            HubService::new(pairing, &hub_peers, &builds, &[Os::Linux]).with_game_data(&prepared);
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let hub = std::thread::spawn(move || {
            let _ = service.accept(&listener);
            let _ = service.accept(&listener);
        });

        let client_cx = cx(temp.path(), &|| false);
        let out = run_quiet(&["client", &addr.to_string(), "357 913"], &client_cx);
        // If legacy client only opened 1 connection and failed, wake listener so thread joins cleanly.
        let _ = std::net::TcpStream::connect(addr);
        hub.join().unwrap();

        assert_eq!(out.code, 0, "stderr: {}", out.stderr);
        assert!(out.stdout.contains("installed u3"), "{}", out.stdout);
        assert_eq!(
            std::fs::read(client_cx.dirs.install("u3").join("boot.bin")).unwrap(),
            b"BBPROBE2 u3"
        );
        assert!(setup::has_peers(&client_cx.dirs));
    }

    #[test]
    fn hub_compiles_patches_and_prepares_trophy_cache_in_saved_language() {
        let temp = TempDir::new("setup-hub-patches-trophies");
        let dump = crate::fixtures::preparable_dump("hub-patches-trophies", "01.00");
        crate::fixtures::write_synthetic_trp(dump.path(), "trophy01.trp", "NPWR09798_00");

        let env_fn = |name: &str| -> Option<String> {
            (name == "BB_TROPHY_KEY").then(|| crate::fixtures::TEST_TROPHY_KEY_HEX.to_owned())
        };
        let mut c = cx(temp.path(), &|| false);
        c.env = &env_fn;

        let patches_dir = c.dirs.data.join("patches");
        std::fs::create_dir_all(&patches_dir).unwrap();
        std::fs::write(patches_dir.join("u1.xml"), crate::fixtures::PATCH_XML_U1).unwrap();
        uncharted_core::language::write_setting(&c.dirs.settings(), "es").unwrap();

        let out = run_quiet(&["hub", dump.path().to_str().unwrap(), "u1"], &c);
        assert_eq!(
            out.code, 0,
            "stdout: {}\nstderr: {}",
            out.stdout, out.stderr
        );

        let install = c.dirs.install("u1");
        assert!(
            install.join("patches.bin").is_file(),
            "setup hub should compile patches.bin when <data>/patches holds patch XMLs"
        );
        let cached = uncharted_core::trophies::read_cache(&install.join("trophy")).expect(
            "setup hub should prepare <install>/trophy/trophies.txt when BB_TROPHY_KEY is set",
        );
        assert!(
            cached.trophies.iter().any(|t| t.name == "Primer Paso"),
            "setup hub should prepare trophies in saved Spanish ui_language"
        );
    }

    #[test]
    fn steam_shortcut_target_uses_appimage_on_linux_and_preserves_app_exe() {
        let temp = TempDir::new("setup-steam-appimage");
        let userdata = temp.path().join("home/.local/share/Steam/userdata");
        std::fs::create_dir_all(userdata.join("1234/config")).unwrap();

        let appimage_path = "/opt/Uncharted-Universal.AppImage";
        let env_fn = |k: &str| (k == "APPIMAGE").then(|| appimage_path.to_owned());
        let mut c = cx(temp.path(), &|| false);
        c.env = &env_fn;

        assert_eq!(steam_shortcut_target(&c), PathBuf::from(appimage_path));
        // Bundled helper resolution still points beside cx.app_exe, not APPIMAGE.
        assert_eq!(c.app_exe, temp.path().join("uncharted-app"));

        let out = run_quiet(&["steam"], &c);
        assert_eq!(out.code, 0, "{}", out.stderr);
        let vdf_bytes = std::fs::read(userdata.join("1234/config/shortcuts.vdf")).unwrap();
        let vdf_text = String::from_utf8_lossy(&vdf_bytes);
        assert!(
            vdf_text.contains(appimage_path),
            "shortcuts.vdf missing APPIMAGE path"
        );

        // Empty APPIMAGE or non-Linux falls back to cx.app_exe.
        let empty_env = |k: &str| (k == "APPIMAGE").then(String::new);
        c.env = &empty_env;
        assert_eq!(steam_shortcut_target(&c), c.app_exe);
        c.os = Os::Windows;
        c.env = &env_fn;
        assert_eq!(steam_shortcut_target(&c), c.app_exe);
    }

    #[test]
    fn app_exe_uses_target_os_suffix_and_parent_dir() {
        assert_eq!(
            app_exe(
                std::path::Path::new("/opt/uu/uncharted-universal"),
                Os::Linux
            ),
            PathBuf::from("/opt/uu/uncharted-app")
        );
        assert_eq!(
            app_exe(
                std::path::Path::new("/opt/uu/uncharted-universal.exe"),
                Os::Windows
            ),
            PathBuf::from("/opt/uu/uncharted-app.exe")
        );
        assert_eq!(
            app_exe(std::path::Path::new("uncharted-universal"), Os::Windows),
            PathBuf::from("uncharted-app.exe")
        );
    }
}
