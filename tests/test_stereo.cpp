// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit/integration test suite in `tests/test_stereo.cpp` verifying stereo/presenter/anaglyph contracts.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with gpu/shim/bbport_dlss_policy.h, gpu/shim/bbport_settings.h, gpu/shim/bbport_stereo.h.
// What to read next: docs/code-map.md and build.sh.
#include "gpu/shim/bbport_dlss_policy.h"
#include "gpu/shim/bbport_settings.h"
#include "gpu/shim/bbport_stereo.h"

#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>

#ifdef _WIN32
static void set_env(const char* name, const char* value) {
    _putenv_s(name, value ? value : "");
}
#else
static void set_env(const char* name, const char* value) {
    if (value) {
        setenv(name, value, 1);
    } else {
        unsetenv(name);
    }
}
#endif

static void test_parse_stereo_mode() {
    assert(BbSettings::ParseStereoMode(nullptr) == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("off") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("0") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("unknown") == BbSettings::StereoOff);

    assert(BbSettings::ParseStereoMode("passthrough") == BbSettings::StereoPassthrough);
    assert(BbSettings::ParseStereoMode("sequential") == BbSettings::StereoPassthrough);
    assert(BbSettings::ParseStereoMode("frame-sequential") == BbSettings::StereoPassthrough);
    assert(BbSettings::ParseStereoMode("alternate") == BbSettings::StereoPassthrough);
    assert(BbSettings::ParseStereoMode("1") == BbSettings::StereoPassthrough);
    assert(BbSettings::ParseStereoMode("PASSTHROUGH") == BbSettings::StereoPassthrough);

    assert(BbSettings::ParseStereoMode("side-by-side") == BbSettings::StereoSideBySide);
    assert(BbSettings::ParseStereoMode("sbs") == BbSettings::StereoSideBySide);
    assert(BbSettings::ParseStereoMode("left-right") == BbSettings::StereoSideBySide);
    assert(BbSettings::ParseStereoMode("lr") == BbSettings::StereoSideBySide);
    assert(BbSettings::ParseStereoMode("2") == BbSettings::StereoSideBySide);
    assert(BbSettings::ParseStereoMode("SBS") == BbSettings::StereoSideBySide);

    assert(BbSettings::ParseStereoMode("top-bottom") == BbSettings::StereoTopBottom);
    assert(BbSettings::ParseStereoMode("tb") == BbSettings::StereoTopBottom);
    assert(BbSettings::ParseStereoMode("over-under") == BbSettings::StereoTopBottom);
    assert(BbSettings::ParseStereoMode("ou") == BbSettings::StereoTopBottom);
    assert(BbSettings::ParseStereoMode("3") == BbSettings::StereoTopBottom);
    assert(BbSettings::ParseStereoMode("Top-Bottom") == BbSettings::StereoTopBottom);

    assert(BbSettings::ParseStereoMode("anaglyph") == BbSettings::StereoAnaglyph);
    assert(BbSettings::ParseStereoMode("red-cyan") == BbSettings::StereoAnaglyph);
    assert(BbSettings::ParseStereoMode("4") == BbSettings::StereoAnaglyph);
    assert(BbSettings::ParseStereoMode("Anaglyph") == BbSettings::StereoAnaglyph);
    assert(BbSettings::ParseStereoMode("RED-CYAN") == BbSettings::StereoAnaglyph);
    assert(BbSettings::ParseStereoMode("OFF") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("5") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("-1") == BbSettings::StereoOff);
}

static void test_stereo_mode_names() {
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoOff), "off") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoPassthrough), "passthrough") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoSideBySide), "side-by-side") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoTopBottom), "top-bottom") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoAnaglyph), "anaglyph") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(-1), "off") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(999), "anaglyph") == 0);
}

static void test_stereo_env_and_ini_roundtrip() {
    const std::string ini_path = "test_stereo_settings.ini";
    std::remove(ini_path.c_str());

    set_env("BB_CONFIG", ini_path.c_str());
    set_env("BB_STEREO_MODE", "side-by-side");
    BbSettings::Load();
    assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoSideBySide);
    BbSettings::Save();

    set_env("BB_STEREO_MODE", nullptr);
    BbSettings::Get().stereo_mode = BbSettings::StereoOff;
    BbSettings::Load();
    assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoSideBySide);

    set_env("BB_STEREO_MODE", "top-bottom");
    BbSettings::Load();
    assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoTopBottom);

    set_env("BB_STEREO_MODE", nullptr);
    set_env("BB_CONFIG", nullptr);
    std::remove(ini_path.c_str());
}

static void test_stereo_set_ini_and_env_parsing() {
    // #794: INI and BB_STEREO_MODE go through Set("stereo_mode", ...) using the canonical
    // stereo parser (no off-by-one numbering, full alias/case support, and unrecognized values
    // ignored instead of clobbering stereo_mode with -1 or StereoOff).
    const std::string ini_path = "test_stereo_set_parsing.ini";
    std::remove(ini_path.c_str());

    set_env("BB_CONFIG", ini_path.c_str());
    set_env("BB_DEVICE_PROFILE", "desktop");

    struct Case {
        const char* input;
        int expected;
    };
    const Case valid_cases[] = {
        {"0", BbSettings::StereoOff},
        {"off", BbSettings::StereoOff},
        {"OFF", BbSettings::StereoOff},
        {"Off", BbSettings::StereoOff},
        {"1", BbSettings::StereoPassthrough},
        {"passthrough", BbSettings::StereoPassthrough},
        {"PASSTHROUGH", BbSettings::StereoPassthrough},
        {"sequential", BbSettings::StereoPassthrough},
        {"frame-sequential", BbSettings::StereoPassthrough},
        {"Frame-Sequential", BbSettings::StereoPassthrough},
        {"alternate", BbSettings::StereoPassthrough},
        {"2", BbSettings::StereoSideBySide},
        {"side-by-side", BbSettings::StereoSideBySide},
        {"Side-By-Side", BbSettings::StereoSideBySide},
        {"sbs", BbSettings::StereoSideBySide},
        {"SBS", BbSettings::StereoSideBySide},
        {"left-right", BbSettings::StereoSideBySide},
        {"Left-Right", BbSettings::StereoSideBySide},
        {"lr", BbSettings::StereoSideBySide},
        {"LR", BbSettings::StereoSideBySide},
        {"3", BbSettings::StereoTopBottom},
        {"top-bottom", BbSettings::StereoTopBottom},
        {"Top-Bottom", BbSettings::StereoTopBottom},
        {"tb", BbSettings::StereoTopBottom},
        {"TB", BbSettings::StereoTopBottom},
        {"over-under", BbSettings::StereoTopBottom},
        {"ou", BbSettings::StereoTopBottom},
        {"OU", BbSettings::StereoTopBottom},
        {"4", BbSettings::StereoAnaglyph},
        {"anaglyph", BbSettings::StereoAnaglyph},
        {"Anaglyph", BbSettings::StereoAnaglyph},
        {"red-cyan", BbSettings::StereoAnaglyph},
        {"RED-CYAN", BbSettings::StereoAnaglyph},
    };

    // 1. INI parsing for all valid numeric values, canonical names, aliases, and mixed case.
    set_env("BB_STEREO_MODE", nullptr);
    for (const auto& c : valid_cases) {
        {
            std::ofstream out(ini_path, std::ios::trunc);
            out << "stereo_mode=" << c.input << "\n";
        }
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == c.expected);
    }

    // 2. Environment variable (BB_STEREO_MODE) parsing for all valid inputs, overriding INI.
    {
        std::ofstream out(ini_path, std::ios::trunc);
        out << "stereo_mode=anaglyph\n";
    }
    for (const auto& c : valid_cases) {
        set_env("BB_STEREO_MODE", c.input);
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == c.expected);
    }

    // 3. Unrecognized INI values alone leave stereo_mode at StereoOff (never -1).
    const char* invalid_inputs[] = {"", "unknown", "bogus", "5", "-1", "3d"};
    set_env("BB_STEREO_MODE", nullptr);
    for (const char* bad : invalid_inputs) {
        {
            std::ofstream out(ini_path, std::ios::trunc);
            out << "stereo_mode=" << bad << "\n";
        }
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoOff);
    }

    // 4. Unrecognized INI values after a valid INI value do not clobber the valid stereo_mode.
    for (const char* bad : invalid_inputs) {
        {
            std::ofstream out(ini_path, std::ios::trunc);
            out << "stereo_mode=side-by-side\n";
            out << "stereo_mode=" << bad << "\n";
        }
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoSideBySide);
    }

    // 5. Unrecognized BB_STEREO_MODE env values do not clobber a valid INI stereo_mode.
    {
        std::ofstream out(ini_path, std::ios::trunc);
        out << "stereo_mode=anaglyph\n";
    }
    for (const char* bad : invalid_inputs) {
        set_env("BB_STEREO_MODE", bad);
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoAnaglyph);
    }

    set_env("BB_STEREO_MODE", nullptr);
    set_env("BB_DEVICE_PROFILE", nullptr);
    set_env("BB_CONFIG", nullptr);
    std::remove(ini_path.c_str());
}

static void test_stereo_eye_rects() {
    assert(!BbStereo::IsComposed(BbSettings::StereoOff));
    assert(!BbStereo::IsComposed(BbSettings::StereoPassthrough));
    assert(BbStereo::IsComposed(BbSettings::StereoSideBySide));
    assert(BbStereo::IsComposed(BbSettings::StereoTopBottom));
    assert(BbStereo::IsComposed(BbSettings::StereoAnaglyph));

    assert(!BbStereo::IsAnaglyph(BbSettings::StereoOff));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoPassthrough));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoSideBySide));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoTopBottom));
    assert(BbStereo::IsAnaglyph(BbSettings::StereoAnaglyph));

    // Off, Passthrough, and Anaglyph keep full fitted rect for both eyes.
    const BbStereo::Rect full = BbStereo::EyeRect(BbSettings::StereoPassthrough, 1, 10, 20, 1920, 1080);
    assert(full.x == 10 && full.y == 20 && full.width == 1920 && full.height == 1080);
    const BbStereo::Rect ana_l = BbStereo::EyeRect(BbSettings::StereoAnaglyph, 0, 10, 20, 1835, 1032);
    const BbStereo::Rect ana_r = BbStereo::EyeRect(BbSettings::StereoAnaglyph, 1, 10, 20, 1835, 1032);
    assert(ana_l.x == 10 && ana_l.y == 20 && ana_l.width == 1835 && ana_l.height == 1032);
    assert(ana_r.x == 10 && ana_r.y == 20 && ana_r.width == 1835 && ana_r.height == 1032);

    // Side-by-side splits horizontally, preserving letterbox offset and odd widths.
    const BbStereo::Rect sbs_l = BbStereo::EyeRect(BbSettings::StereoSideBySide, 0, 0, 80, 1921, 1080);
    const BbStereo::Rect sbs_r = BbStereo::EyeRect(BbSettings::StereoSideBySide, 1, 0, 80, 1921, 1080);
    assert(sbs_l.x == 0 && sbs_l.y == 80 && sbs_l.width == 960 && sbs_l.height == 1080);
    assert(sbs_r.x == 960 && sbs_r.y == 80 && sbs_r.width == 961 && sbs_r.height == 1080);

    // Top-bottom splits vertically, preserving pillarbox offset and odd heights.
    const BbStereo::Rect tb_l = BbStereo::EyeRect(BbSettings::StereoTopBottom, 0, 160, 0, 1600, 1081);
    const BbStereo::Rect tb_r = BbStereo::EyeRect(BbSettings::StereoTopBottom, 1, 160, 0, 1600, 1081);
    assert(tb_l.x == 160 && tb_l.y == 0 && tb_l.width == 1600 && tb_l.height == 540);
    assert(tb_r.x == 160 && tb_r.y == 540 && tb_r.width == 1600 && tb_r.height == 541);
}

static void test_presenter_stereo_resize_and_extent_guards() {
    // #784 finding 1: resizing composed stereo history must wait for submitted GPU commands
    // before destroying stereo_prev.
    assert(BbStereo::PlanStereoPrev(false, 0, 0, 1920, 1080) ==
           BbStereo::PrevImageAction::CreateFirst);
    assert(BbStereo::PlanStereoPrev(true, 1920, 1080, 1920, 1080) ==
           BbStereo::PrevImageAction::Keep);
    assert(BbStereo::PlanStereoPrev(true, 1920, 1080, 1835, 1032) ==
           BbStereo::PrevImageAction::WaitAndRecreate);
    assert(BbStereo::PlanStereoPrev(true, 1920, 1080, 0, 0) ==
           BbStereo::PrevImageAction::WaitAndRecreate);
    assert(BbStereo::PlanStereoPrev(false, 0, 0, 0, 0) ==
           BbStereo::PrevImageAction::ResetEmpty);

    // #784 finding 2: minimized 0x0 swapchain/window extent guard.
    assert(!BbStereo::CanPresentExtent(0, 0));
    assert(!BbStereo::CanPresentExtent(1920, 0));
    assert(!BbStereo::CanPresentExtent(0, 1080));
    assert(BbStereo::CanPresentExtent(1835, 1032));

    // #784 finding 3 & #675: SetExpectedGameSize rounding at 1835x1032 (1032 * 16 / 9 = 1834.67 -> 1835).
    const float ratio_16_9 = 1920.0f / 1080.0f;
    const auto fit_1835 = BbStereo::ExpectedGameExtent(1835, 1032, ratio_16_9, 1920, 1080);
    assert(fit_1835.width == 1835 && fit_1835.height == 1032);

    const auto fit_1080p = BbStereo::ExpectedGameExtent(1920, 1080, ratio_16_9, 1280, 720);
    assert(fit_1080p.width == 1920 && fit_1080p.height == 1080);

    const auto fit_16_10 = BbStereo::ExpectedGameExtent(2560, 1600, ratio_16_9, 1920, 1080);
    assert(fit_16_10.width == 2560 && fit_16_10.height == 1440);

    const auto fit_21_9 = BbStereo::ExpectedGameExtent(3440, 1440, ratio_16_9, 1920, 1080);
    assert(fit_21_9.width == 2560 && fit_21_9.height == 1440);

    // Minimized window preserves previous expected frame size.
    const auto minimized = BbStereo::ExpectedGameExtent(0, 0, ratio_16_9, 1835, 1032);
    assert(minimized.width == 1835 && minimized.height == 1032);
}

static void test_stereo_anaglyph_composition() {
    // #1031: Left eye writes Red (R), right eye writes Cyan (G | B) + Alpha (A).
    assert(BbStereo::EyeChannelMask(BbSettings::StereoAnaglyph, 0) == BbStereo::ChannelR);
    assert(BbStereo::EyeChannelMask(BbSettings::StereoAnaglyph, 1) ==
           (BbStereo::ChannelG | BbStereo::ChannelB | BbStereo::ChannelA));
    assert(BbStereo::EyeChannelMask(BbSettings::StereoSideBySide, 0) == BbStereo::ChannelAll);
    assert(BbStereo::EyeChannelMask(BbSettings::StereoTopBottom, 1) == BbStereo::ChannelAll);

    // Flip 0 (left eye arrives first, no previous eye yet): only left eye present.
    const auto flip0 = BbStereo::ResolveAnaglyphEyes(0, false);
    assert(flip0.has_left && flip0.left_is_current);
    assert(!flip0.has_right);

    // Flip 1 (right eye arrives, previous eye is left): left=prev, right=current.
    const auto flip1 = BbStereo::ResolveAnaglyphEyes(1, true);
    assert(flip1.has_left && !flip1.left_is_current);
    assert(flip1.has_right && flip1.right_is_current);

    // Flip 2 (left eye arrives, previous eye is right): left=current, right=prev.
    const auto flip2 = BbStereo::ResolveAnaglyphEyes(0, true);
    assert(flip2.has_left && flip2.left_is_current);
    assert(flip2.has_right && !flip2.right_is_current);

    // Packed RGBA8 composition (R in low byte, G, B, A in bytes 1..3):
    // left = (R=0xD4, G=0x11, B=0x22, A=0x80) -> 0x802211D4
    // right = (R=0x33, G=0xA5, B=0x7E, A=0xFF) -> 0xFF7EA533
    const std::uint32_t left_px = 0x802211D4u;
    const std::uint32_t right_px = 0xFF7EA533u;
    assert(BbStereo::ComposeAnaglyphRgba8(left_px, right_px) == 0xFF7EA5D4u);

    // Consecutive eye flips keep left=Red and right=Cyan without flashing raw full-color frames.
    assert(BbStereo::ComposeAnaglyphPair(0, false, left_px, 0u) == 0xFF0000D4u);
    assert(BbStereo::ComposeAnaglyphPair(1, true, right_px, left_px) == 0xFF7EA5D4u);
    assert(BbStereo::ComposeAnaglyphPair(0, true, left_px, right_px) == 0xFF7EA5D4u);
}

static void touch_file(const std::filesystem::path& p) {
    std::filesystem::create_directories(p.parent_path());
    std::ofstream out(p, std::ios::binary);
    out << "stub";
}

static void test_packaged_bin_dlss_xess_lookup() {
    // #780: packaged uncharted-run sits at $dest/ while DLSS/XeSS libraries live in $dest/bin/.
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto root = std::filesystem::temp_directory_path() /
                      ("bbport-dlss-xess-test-" + std::to_string(stamp));
    std::filesystem::remove_all(root);
    const auto bin_dir = root / "bin";
    const auto custom_dir = root / "custom_dlss";

    touch_file(bin_dir / "libbbport_dlss.so");
    touch_file(bin_dir / "libnvidia-ngx-dlss.so.310.2.1");
    touch_file(bin_dir / "libxess.dll");

    const auto has_linux_dlss = [](const std::filesystem::path& dir) {
        std::error_code ec;
        if (!std::filesystem::is_regular_file(dir / "libbbport_dlss.so", ec)) {
            return false;
        }
        for (const auto& entry : std::filesystem::directory_iterator(dir, ec)) {
            if (entry.path().filename().string().starts_with("libnvidia-ngx-dlss.so") &&
                entry.is_regular_file(ec)) {
                return true;
            }
        }
        return false;
    };

    // Root executable ($dest/uncharted-run) discovers $dest/bin.
    assert(BbDlssPolicy::ResolveDlssDirectory(root, nullptr, has_linux_dlss) == bin_dir);
    assert(BbDlssPolicy::ResolveLibraryFile(root, nullptr, "libxess.dll") ==
           bin_dir / "libxess.dll");

    // Direct bin executable ($dest/bin/bb-probe) discovers $dest/bin.
    assert(BbDlssPolicy::ResolveDlssDirectory(bin_dir, nullptr, has_linux_dlss) == bin_dir);
    assert(BbDlssPolicy::ResolveLibraryFile(bin_dir, nullptr, "libxess.dll") ==
           bin_dir / "libxess.dll");

    // Explicit env override wins on every platform.
    std::filesystem::create_directories(custom_dir);
    assert(BbDlssPolicy::ResolveDlssDirectory(root, custom_dir.string().c_str(), has_linux_dlss) ==
           custom_dir);
    const auto custom_xess = custom_dir / "libxess.dll";
    assert(BbDlssPolicy::ResolveLibraryFile(root, custom_xess.string().c_str(), "libxess.dll") ==
           custom_xess);

    std::filesystem::remove_all(root);
}

int main() {
    test_parse_stereo_mode();
    test_stereo_mode_names();
    test_stereo_env_and_ini_roundtrip();
    test_stereo_set_ini_and_env_parsing();
    test_stereo_eye_rects();
    test_presenter_stereo_resize_and_extent_guards();
    test_stereo_anaglyph_composition();
    test_packaged_bin_dlss_xess_lookup();
    std::printf("test_stereo: ok\n");
    return 0;
}
