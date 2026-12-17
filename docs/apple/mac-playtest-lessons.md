# Mac Build and Play-Test Lessons (ACNH-Universal, 2026-12-03)

Lessons carried over from the 2026-12-03 Mac mini group run for every `-universal` macOS build and automated play-test:

1. **The game window is out of reach of background tools.** The game runs as a second process inside the launcher bundle, and per-app tools only see the launcher. Automated play needs full-screen control, which prompts the owner on every player session or turn and times out when they are away.
2. **macOS native fullscreen hides the game.** It moves to its own Space, and screenshots show only the launcher. For automated runs, use a screen-sized window instead.
3. **Hands-off key input needs Accessibility.** Synthetic keys are dropped without it. The owner grants it once to a key helper.
4. **The Haiku player is its own session.** Sub-agents cannot take full-screen control.
5. **Quit with `SIGTERM`.** SDL turns `SIGTERM` into a normal quit, so the launcher pushes the save. Read FPS from the log's per-frame lines. Do not run `cargo` builds during a play-test run on an 8 GB machine.
6. **Keychain Always Allow is per program.** The app and the CLI each prompt once.
7. **A big app's first open is slow.** An 11 GB app takes minutes with no window.
8. **A shared test save causes save conflicts between devices.** Coordinate a "save free" handover with sync off elsewhere. Keep a CLI path that resolves a conflict (`--keep server` / `--keep local`) when the launcher UI cannot.
9. **A mod with code and data has two parts.** The data can be bundled; a code patch applied at recompile/prepare must be in each Prepare machine's game folder. Prove the frame rate on a fresh prepared folder, because a stage skip can hide a missing variant.
10. **Public repos:** third-party mod files never go in a release. Scripts must run with no `python3`.

## Play-Test Brief Template

When launching a macOS play-test session, include items 3, 4, 5, and 8:

- **Accessibility (item 3):** Confirm the key helper already has Accessibility permission before starting synthetic input.
- **Session isolation (item 4):** Run the Haiku player in its own dedicated session (not a background sub-agent).
- **Clean exit & telemetry (item 5):** Stop the game with `SIGTERM` so SDL exits cleanly and the launcher pushes saves; read FPS from the log's per-frame lines; do not run `cargo` builds concurrently on an 8 GB Mac.
- **Save conflict handover (item 8):** Confirm the shared test save slot is free with sync off elsewhere, and use `uncharted-universal play <u1|u2|u3> --keep server|local` if a save conflict occurs.
