// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Declares `BbSettings` runtime toggles, upscaler choices, stereo modes, and per-device graphics profiles.
// How it fits: Called by gpu/shim/bbgpu.cpp, gpu/shim/bbport_core_boundary.h; coordinates with atomic, filesystem.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: user settings changed at run time from the in-game menu (bbport_overlay.h) and kept
// in bbport.ini (BB_CONFIG overrides the path). Environment variables override the file at
// start. Readers load the atomics every frame; writers are the menu and Load().

#pragma once

#include <atomic>
#include <filesystem>
#include <string>

namespace BbSettings {

enum Upscaler : int { UpscalerOff = 0, UpscalerFsr3 = 1, UpscalerFsr4 = 2, UpscalerFsr411 = 3,
                      UpscalerTaa = 4, UpscalerDlss = 5, UpscalerXess = 6, UpscalerCount };
/// FSR 4 v07 or FSR 4.1.1: the same inputs, settings and placement in the frame.
inline bool IsFsr4(int upscaler) {
    return upscaler == UpscalerFsr4 || upscaler == UpscalerFsr411;
}
enum Preset : int { NativeAA = 0, Quality, Balanced, Performance, UltraPerformance, PresetCount };
/// Frame generation (vk_frame_generation.h): frames generated between two of the game's.
enum FrameGen : int { FrameGenOff = 0, FrameGenFsr3 = 1, FrameGenDlss = 2, FrameGenCount };
/// Stereoscopic 3D presentation mode (Uncharted 3 stereo, Issues #10, #19).
enum StereoMode : int {
    StereoOff = 0,
    StereoPassthrough = 1,
    StereoSideBySide = 2,
    StereoTopBottom = 3,
    StereoAnaglyph = 4,
    StereoModeCount
};
enum DebugView : int { DebugNone = 0, DebugReactive = 1, DebugMotion = 2, DebugViewCount };
/// Per-device graphics profile (Issue #10).
enum DeviceProfile : int {
    ProfileAuto = 0,
    ProfileHandheld = 1,
    ProfileLaptop = 2,
    ProfileDesktop = 3,
    ProfileStereo3D = 4,
    ProfileCount
};

struct ProfilePreset {
    int vblank_hz;
    int fps_limit;
    int output_res;
    int upscaler;
    int preset;
    int frame_gen;
    int stereo_mode;
};

/// Game effects switched by the community patches at start (crates/core/src/patches.rs): ini key,
/// menu label, default (the game's own behaviour).
struct Effect {
    const char* key;
    const char* label;
    bool default_on;
};
inline constexpr Effect Effects[] = {
    {"effect_chromatic_aberration", "Chromatic aberration", true},
    {"effect_dof", "Depth of field (DoF)", true},
    {"effect_motion_blur", "Motion blur", true},
    {"effect_ssao", "Ambient occlusion (SSAO)", true},
    {"effect_game_aa", "Game's own anti-aliasing", true},
    {"effect_dynamic_shadows", "Dynamic light shadows", true},
    {"effect_ssr", "SSR reflections (not in the original)", false},
    {"skip_intro", "Skip intro videos", false},
    {"debug_camera", "Free camera (Cross + L3)", false},
    {"debug_menu", "Debug menu (needs font files)", false},
    {"cheat_no_death", "Cheat: no death (never below 1 HP)", false},
    {"cheat_stealth", "Cheat: enemies don't see you", false},
    {"cheat_silent", "Cheat: enemies don't hear you", false},
    {"cheat_rally_no_decay", "Cheat: Rally doesn't decay", false},
    {"cheat_enemy_control", "Cheat: control an enemy (R3 / L3)", false},
    {"tweak_no_rally", "No Rally (HP regain)", false},
    {"tweak_camera_distance", "Camera further away", false},
    {"tweak_no_camera_rotation", "No camera auto-rotation", false},
    {"tweak_easy_run", "Run with less stick tilt", false},
    {"tweak_ragdoll", "Dark Souls-style ragdolls", false},
};
inline constexpr int EffectCount = int(sizeof(Effects) / sizeof(Effects[0]));
/// Live output resolutions: the upscaler's output and the UI host targets.
inline constexpr int OutputWidths[] = {1280, 1920, 2560, 3840};
inline constexpr int OutputHeights[] = {720, 1080, 1440, 2160};
inline constexpr int OutputCount = 4;
inline constexpr int OutputDefault = 1; ///< 1920x1080, the game's own size

struct Values {
    std::atomic<int> upscaler{UpscalerFsr3};
    std::atomic<int> preset{NativeAA};
    std::atomic<bool> sharpen{true};
    std::atomic<float> sharpness{0.3f};
    std::atomic<bool> jitter{false}; ///< off by default: distant detail shimmers with it
    std::atomic<bool> reactive{false};
    std::atomic<bool> object_motion{true};
    std::atomic<float> reactive_scale{1.0f};
    std::atomic<float> reactive_threshold{0.2f};
    std::atomic<float> reactive_max{0.9f};
    std::atomic<int> debug_view{DebugNone};
    std::atomic<bool> show_fps{false};
    // FSR 4 checks (menu): the provider's auto exposure, the jitter sign it is given.
    std::atomic<bool> fsr4_auto_exposure{true};
    std::atomic<bool> fsr4_invert_jitter{false};
    std::atomic<int> active_render_width{1920}, active_render_height{1080};
    /// Applied at start (crates/core/src/patches.rs); the menu shows when a restart is needed.
    std::atomic<bool> effects[EffectCount]{};
    std::atomic<int> model_lod{0}; ///< -2 highest .. 2 lowest, 0 the game's
    std::atomic<int> output_res{OutputDefault}; ///< index into OutputWidths
    /// Live resolution and preset changes (crates/core/src/launch.rs): 0 off by default (startup patch, fastest
    /// on the Steam Deck and older GPUs), -1 auto (strong discrete GPUs), 1 on. On restart.
    std::atomic<int> live_resolution{0};
    /// Why FSR 4 cannot run (assets, device features), or null. Set by the renderer.
    std::atomic<const char*> fsr4_problem{nullptr};
    std::atomic<bool> fsr4_supported{false}, fsr411_supported{false};
    std::atomic<bool> fsr4_assets_missing{false}, fsr411_assets_missing{false};
    /// DLSS (bbport_dlss.dll, NVIDIA RTX) is ready, or why not (null before the device exists).
    std::atomic<bool> dlss_supported{false};
    std::atomic<const char*> dlss_problem{nullptr};
    /// Intel XeSS (libxess.dll) is ready, or why not (null before the device exists).
    std::atomic<bool> xess_supported{false};
    std::atomic<const char*> xess_problem{nullptr};
    /// Frame generation: provider and output frames per game frame (2 = one generated frame,
    /// up to 4 with DLSS on RTX 50). dlssg_max_multiplier: 1 without DLSS Frame Generation.
    std::atomic<int> frame_gen{FrameGenOff};
    std::atomic<int> frame_gen_multiplier{2};
    std::atomic<int> dlssg_max_multiplier{1};
    std::atomic<const char*> frame_gen_problem{nullptr};
    /// Per-device profile, frame rate, and Uncharted 3 stereo mode (Issues #10, #19).
    std::atomic<int> device_profile{ProfileAuto};
    std::atomic<int> detected_profile{ProfileDesktop};
    std::atomic<int> vblank_hz{60};   ///< 30, 45, 60, 120, or 0 (uncapped)
    std::atomic<int> fps_limit{-1};   ///< -1 auto, 0 no limit, or 30/45/60/90/120
    std::atomic<int> stereo_mode{StereoOff};

    /// The player's ini or BB_UPSCALER named the upscaler (else the default may change with the
    /// driver: ConfigureDriverDefault).
    bool upscaler_chosen = false;

    /// The settings file's version (settings_version): below 3 the jitter switch is turned off
    /// once (version 2 had switched it back on; distant objects still shimmer and shake with it).
    int settings_version = 0;

    /// Startup settings for the explicit BB_RENDER_RES compatibility patch only.
    int startup_preset = NativeAA;
    int startup_upscaler = UpscalerFsr3;
    bool startup_object_motion = true;
    bool startup_effects[EffectCount]{};
    int startup_model_lod = 0;
    int startup_output_res = OutputDefault;
    int startup_live_resolution = 0;
    int startup_vblank_hz = 60;
    int startup_fps_limit = -1;
    int startup_stereo_mode = StereoOff;
};

Values& Get();

/// Reads the file, then the environment overrides. Called once at start.
void Load();
/// Checks the loaded choice before the first frame; unsupported FSR 4 uses FSR 3.1.
/// fsr4_assets / fsr411_assets: the FSR 4 v07 / FSR 4.1.1 assets are installed; without
/// them the corresponding mode is not offered (it would only fall back to FSR 3.1 mid-game).
void ConfigureUpscalerSupport(bool fsr4, bool fsr411, bool fsr4_assets = true,
                              bool fsr411_assets = true);
/// Pure-filesystem check for at least one complete FSR 4.1.1 asset set (`t1080_m0`..`t2160_m1`)
/// with a 131,072-byte `initializer.bin` and all 29 valid SPIR-V passes.
bool Fsr411AssetsPresent(const std::string& dir);
/// Probes `BB_FSR411_DIR` or `fsr4_411` next to the working directory / executable.
bool Fsr411AssetsPresent();
/// The upscaler a start uses: FSR 3.1 is the default only on a driver it has been checked on;
/// elsewhere the default is Off (noise on RADV PHOENIX, 2026-10-19). A choice the player made
/// (ini or BB_UPSCALER) is kept.
int DriverDefaultUpscaler(int current, bool chosen, bool driver_validated);
/// After device creation: applies DriverDefaultUpscaler for this driver and logs the decision.
void ConfigureDriverDefault(unsigned driver_id, const char* driver_name);
/// After device creation: DLSS availability; a DLSS setting falls back to FSR 3.1 without it.
void ConfigureDlssSupport(bool available, const char* problem);
/// Same for Intel XeSS (libxess.dll).
void ConfigureXessSupport(bool available, const char* problem);
/// Startup-patched scene dimensions cannot change until the launcher prepares a new session.
bool FixedRenderSession();
int RenderPreset();
bool ResolutionNeedsRestart();
bool FrameRateNeedsRestart();
bool StereoNeedsRestart();
/// Writes the file (menu changes): to `<file>.tmp`, then renamed over it. False when it could
/// not be written (the old file is kept).
bool Save();
/// The settings file: BB_CONFIG (read as UTF-16 on Windows), else `bbport.ini` in the working folder.
std::filesystem::path ConfigPath();

/// Device profile detection, presets, and per-device constraints (Issue #10).
int DetectDeviceProfile(const char* gpu_name, const char* dmi_product, const char* cpu_model,
                        const char* os_release);
int EffectiveProfile();
ProfilePreset PresetForProfile(int effective_profile, bool fsr3_validated, bool fsr4_supported,
                               bool dlss_supported);
void ApplyProfile(int profile);
void EnforceProfileConstraints(int effective_profile);
void SyncFrameTiming();
bool ProfileAllowsUpscaler(int effective_profile, int upscaler);
bool ProfileAllowsFrameGen(int effective_profile, int frame_gen);
bool ProfileAllowsFrameRate(int effective_profile, int vblank_hz);
bool ProfileAllowsStereo(int effective_profile, int stereo_mode);

/// Render resolution divisor of a preset (1.0 native, 1.5 quality, ...).
float PresetScale(int preset);
/// Preset index for an effective render scale divisor (NaN defaults to NativeAA).
int PresetForScale(float scale);
const char* PresetName(int preset);
const char* UpscalerName(int upscaler);
const char* FrameGenName(int frame_gen);
const char* ProfileName(int profile);
const char* ProfileLabel(int profile);
int ParseStereoMode(const char* value);
const char* StereoModeName(int stereo_mode);
const char* StereoModeLabel(int mode);

/// Whether FSR 3.1 has been seen rendering correctly on this driver (a VkDriverId value).
/// By driver id: nothing is on this list (RADV is one id for every AMD GPU); see
/// FsrDeviceValidated for the devices measured clean. Add one once a play test on it has been
/// looked at.
bool FsrDriverValidated(unsigned driver_id);
/// Whether FSR 3.1 was measured clean on this device, by the name the driver reports.
bool FsrDeviceValidated(const char* device);

} // namespace BbSettings
