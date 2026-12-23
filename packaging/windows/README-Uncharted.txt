Uncharted: The Nathan Drake Collection for Windows (Uncharted-Universal)
========================================================================

A native port: the original PS4 game code runs directly on Windows. No game files are
included. You need your own decrypted v1.00 (01.00) base dump of the collection
(CUSA02320, CUSA02343, CUSA02344, or CUSA02826; the folder with eboot.bin,
big2-ps4_Shipping.elf, big3-ps4_Shipping.elf, sce_sys, u1data, u2data, u3data).

Requirements
- Windows 10 (1903 or later) or Windows 11, 64-bit.
- A Vulkan 1.3 graphics card with a current driver.
- About 8 GB of free memory (RAM + page file).
- No Python installation is needed: uncharted-app.exe and uncharted-universal.exe are
  self-contained native binaries.

Starting
- uncharted-app.exe opens the controller-first Slint launcher (keyboard and mouse work too).
- uncharted-universal.exe is the same launcher without a window, for Steam and shortcuts:
  "uncharted-universal.exe play u1" (u2, u3) syncs saves, starts the game, and syncs on exit;
  "uncharted-universal.exe steam-add" adds the collection to your Steam library with artwork;
  "uncharted-universal.exe setup" runs guided first-time setup in the console;
  "uncharted-universal.exe report" writes a redacted bug-report bundle;
  "uncharted-universal.exe help" lists all commands.

Launcher screens (uncharted-app.exe)
- Continue: opens on the latest save of the game you last played with one button to sync
  and play, plus quick switching between Uncharted 1, 2, and 3.
- First run: guided setup to point the launcher at your v1.00 dump (or pair with a home
  build hub), prepare games, add to Steam, and sign in to Save Relay.
- Saves: browse save slots per game and resolve Save Relay conflicts side by side.
- Settings: choose your device profile, render resolution (up to 4K) and frame-rate cap
  (30 or 60 FPS), anti-aliasing/upscaling (TAA, AMD FSR 3.1, AMD FSR 4, NVIDIA DLSS/DLAA,
  Intel XeSS) and frame generation (AMD FSR 3 or NVIDIA DLSS on RTX 40/50), controller
  button prompts (auto-detected or manual Xbox, PlayStation, Nintendo Switch Pro/Joy-Con,
  or keyboard/mouse), language, and Save Relay account sign-in.
- Fleet: view paired home devices, their build/patch level, last sync, and free space,
  with a warning when a device's build differs from the latest save.
- Trophies: view each game's trophy list and earned progress (read from
  sce_sys\trophy\trophy01-03.trp in your dump; earned trophies are stored alongside your
  saves, with an in-game unlock notice).
- About: version, build, and licence details.
- After-crash screen: opens automatically over Continue if a game crashes, letting you
  copy a redacted log or write a bug-report bundle for GitHub.

Controls
- Keyboard, mouse, and controllers (Xbox, PlayStation, Nintendo Switch Pro / Joy-Con, and
  generic gamepads) work together and are remappable via input.ini.
- Keyboard/mouse defaults: WASD move, mouse look, left click fire (R2), right click aim
  (L2), Space Cross, C Circle, F Square, E Triangle, Q/G L1/R1, Left Shift/V L3/R3,
  arrows and wheel d-pad, Escape/Enter Options, Tab touchpad. Hold Left Alt to free the
  cursor from the game window. Insert opens the in-game graphics menu.

Data and saves
- Saves and user data: %LOCALAPPDATA%\uncharted-universal\user\ by default (if a legacy
  user\ folder already exists next to an install, it is used in place).
- Prepared installs, backups, and logs (including last_run.log):
  %LOCALAPPDATA%\uncharted-universal\.
- Launcher settings and paired-device config: %APPDATA%\uncharted-universal\.
- Custom artwork: place u1.jpg, u2.jpg, and u3.jpg in your artwork folder or run
  "uncharted-universal.exe generate-art".

Shared saves (Save Relay)
Save Relay ships beside the launcher with its own Microsoft Visual C++ runtime
(vcruntime140.dll, see licenses\), so no separate Visual C++ Redistributable is needed.
Sign in to Save Relay directly from the launcher's first-run setup or Settings page
(credentials are stored in Windows Credential Manager, never in a plain-text file or log),
or run "uncharted-universal.exe setup relay". Once configured, Play pulls your selected
slot before starting each game and pushes after it quits. While offline, your saves stay
available locally and sync on the next connected play. If local and remote saves diverge,
the launcher shows both saves side by side so you can pick which one to keep.

Known problems
- Uncharted 3, Cartagena square (chapter 2): if you hit a GPU device-lost error, keep the
  frame rate at 60 FPS in Settings.
- Uncharted 3: green or black shapes can flash for one frame on some characters (also in
  shadPS4).

Licence and source offer
This project is licensed under the GNU General Public License, version 2 only
(GPL-2.0-only; see LICENSE). Third-party library licence texts are in licenses\. Complete
corresponding source code is available at https://github.com/iannitram/Uncharted-Universal
(and for any bundled GPL/LGPL components, from the upstream packages named in licenses\).
bin\ holds FFmpeg's avcodec, avformat, avutil, swresample and swscale DLLs, built from the
unmodified FFmpeg release source under the LGPL version 2.1 or later, without GPL, version
3 or nonfree parts. licenses\ffmpeg\ holds their licence, a notice, and where to get their
source.
