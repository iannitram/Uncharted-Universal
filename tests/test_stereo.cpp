// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit/integration test suite in `tests/test_stereo.cpp` verifying stereo/presenter/anaglyph contracts.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with gpu/shim/bbport_dlss_policy.h, gpu/shim/bbport_settings.h, gpu/shim/bbport_stereo.h.
// What to read next: docs/code-map.md and build.sh.
#include "gpu/shim/bbport_dlss_policy.h"
#include "gpu/shim/bbport_settings.h"
#include "gpu/shim/bbport_stereo.h"
#include "gpu/shim/bbport_xreal.h"
#include "portable.h"

#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <string>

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

    assert(BbSettings::ParseStereoMode("full-sbs") == BbSettings::StereoFullSideBySide);
    assert(BbSettings::ParseStereoMode("full_sbs") == BbSettings::StereoFullSideBySide);
    assert(BbSettings::ParseStereoMode("fullsbs") == BbSettings::StereoFullSideBySide);
    assert(BbSettings::ParseStereoMode("FULL-SBS") == BbSettings::StereoFullSideBySide);
    assert(BbSettings::ParseStereoMode("5") == BbSettings::StereoFullSideBySide);

    assert(BbSettings::ParseStereoMode("xreal-auto") == BbSettings::StereoXrealAuto);
    assert(BbSettings::ParseStereoMode("xreal_auto") == BbSettings::StereoXrealAuto);
    assert(BbSettings::ParseStereoMode("xreal") == BbSettings::StereoXrealAuto);
    assert(BbSettings::ParseStereoMode("auto-xreal") == BbSettings::StereoXrealAuto);
    assert(BbSettings::ParseStereoMode("XREAL-AUTO") == BbSettings::StereoXrealAuto);
    assert(BbSettings::ParseStereoMode("6") == BbSettings::StereoXrealAuto);

    assert(BbSettings::ParseStereoMode("OFF") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("7") == BbSettings::StereoOff);
    assert(BbSettings::ParseStereoMode("-1") == BbSettings::StereoOff);
}

static void test_stereo_mode_names() {
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoOff), "off") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoPassthrough), "passthrough") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoSideBySide), "side-by-side") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoTopBottom), "top-bottom") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoAnaglyph), "anaglyph") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoFullSideBySide), "full-sbs") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(BbSettings::StereoXrealAuto), "xreal-auto") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(-1), "off") == 0);
    assert(std::strcmp(BbSettings::StereoModeName(999), "xreal-auto") == 0);

    assert(std::strcmp(BbSettings::StereoModeLabel(BbSettings::StereoFullSideBySide),
                       "Full Side-by-Side (3840x1080)") == 0);
    assert(std::strcmp(BbSettings::StereoModeLabel(BbSettings::StereoXrealAuto),
                       "XREAL Auto (2D/3D)") == 0);
}

static void test_stereo_env_and_ini_roundtrip() {
    const std::string ini_path = "test_stereo_settings.ini";
    std::remove(ini_path.c_str());

    bb_test_setenv("BB_CONFIG", ini_path.c_str());
    bb_test_setenv("BB_DEVICE_PROFILE", "desktop");
    bb_test_setenv("BB_STEREO_MODE", "side-by-side");
    BbSettings::Load();
    assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoSideBySide);
    BbSettings::Save();

    bb_test_setenv("BB_STEREO_MODE", nullptr);
    BbSettings::Get().stereo_mode = BbSettings::StereoOff;
    BbSettings::Load();
    assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoSideBySide);

    bb_test_setenv("BB_STEREO_MODE", "top-bottom");
    BbSettings::Load();
    assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoTopBottom);

    bb_test_setenv("BB_STEREO_MODE", nullptr);
    bb_test_setenv("BB_DEVICE_PROFILE", nullptr);
    bb_test_setenv("BB_CONFIG", nullptr);
    std::remove(ini_path.c_str());
}

static void test_stereo_set_ini_and_env_parsing() {
    // #794: INI and BB_STEREO_MODE go through Set("stereo_mode", ...) using the canonical
    // stereo parser (no off-by-one numbering, full alias/case support, and unrecognized values
    // ignored instead of clobbering stereo_mode with -1 or StereoOff).
    const std::string ini_path = "test_stereo_set_parsing.ini";
    std::remove(ini_path.c_str());

    bb_test_setenv("BB_CONFIG", ini_path.c_str());
    bb_test_setenv("BB_DEVICE_PROFILE", "desktop");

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
        {"5", BbSettings::StereoFullSideBySide},
        {"full-sbs", BbSettings::StereoFullSideBySide},
        {"full_sbs", BbSettings::StereoFullSideBySide},
        {"fullsbs", BbSettings::StereoFullSideBySide},
        {"FULL-SBS", BbSettings::StereoFullSideBySide},
        {"6", BbSettings::StereoXrealAuto},
        {"xreal-auto", BbSettings::StereoXrealAuto},
        {"xreal_auto", BbSettings::StereoXrealAuto},
        {"xreal", BbSettings::StereoXrealAuto},
        {"auto-xreal", BbSettings::StereoXrealAuto},
        {"XREAL-AUTO", BbSettings::StereoXrealAuto},
    };

    // 1. INI parsing for all valid numeric values, canonical names, aliases, and mixed case.
    bb_test_setenv("BB_STEREO_MODE", nullptr);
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
        bb_test_setenv("BB_STEREO_MODE", c.input);
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == c.expected);
    }

    // 3. Unrecognized INI values alone leave stereo_mode at StereoOff (never -1).
    const char* invalid_inputs[] = {"", "unknown", "bogus", "7", "-1", "3d"};
    bb_test_setenv("BB_STEREO_MODE", nullptr);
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
        bb_test_setenv("BB_STEREO_MODE", bad);
        BbSettings::Load();
        assert(BbSettings::Get().stereo_mode.load() == BbSettings::StereoAnaglyph);
    }

    bb_test_setenv("BB_STEREO_MODE", nullptr);
    bb_test_setenv("BB_DEVICE_PROFILE", nullptr);
    bb_test_setenv("BB_CONFIG", nullptr);
    std::remove(ini_path.c_str());
}

static void test_stereo_eye_rects() {
    assert(!BbStereo::IsComposed(BbSettings::StereoOff));
    assert(!BbStereo::IsComposed(BbSettings::StereoPassthrough));
    assert(BbStereo::IsComposed(BbSettings::StereoSideBySide));
    assert(BbStereo::IsComposed(BbSettings::StereoTopBottom));
    assert(BbStereo::IsComposed(BbSettings::StereoAnaglyph));
    assert(BbStereo::IsComposed(BbSettings::StereoFullSideBySide));
    assert(!BbStereo::IsComposed(BbSettings::StereoXrealAuto));

    assert(!BbStereo::IsSplitEye(BbSettings::StereoOff));
    assert(!BbStereo::IsSplitEye(BbSettings::StereoPassthrough));
    assert(BbStereo::IsSplitEye(BbSettings::StereoSideBySide));
    assert(BbStereo::IsSplitEye(BbSettings::StereoTopBottom));
    assert(!BbStereo::IsSplitEye(BbSettings::StereoAnaglyph));
    assert(BbStereo::IsSplitEye(BbSettings::StereoFullSideBySide));
    assert(!BbStereo::IsSplitEye(BbSettings::StereoXrealAuto));
    assert(!BbStereo::IsSplitEye(-1));
    assert(!BbStereo::IsSplitEye(999));

    assert(!BbStereo::IsFullSbs(BbSettings::StereoOff));
    assert(!BbStereo::IsFullSbs(BbSettings::StereoSideBySide));
    assert(BbStereo::IsFullSbs(BbSettings::StereoFullSideBySide));
    assert(!BbStereo::IsFullSbs(BbSettings::StereoXrealAuto));

    assert(!BbStereo::IsAnaglyph(BbSettings::StereoOff));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoPassthrough));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoSideBySide));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoTopBottom));
    assert(BbStereo::IsAnaglyph(BbSettings::StereoAnaglyph));
    assert(!BbStereo::IsAnaglyph(BbSettings::StereoFullSideBySide));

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

    // Full Side-by-Side (3840x1080): doubles target aspect ratio (32:9) so each eye is full 1920x1080.
    const float ratio_16_9 = 1920.0f / 1080.0f;
    assert(std::fabs(BbStereo::TargetAspectRatio(BbSettings::StereoOff, ratio_16_9) - ratio_16_9) <
           1e-5f);
    assert(std::fabs(BbStereo::TargetAspectRatio(BbSettings::StereoSideBySide, ratio_16_9) -
                     ratio_16_9) < 1e-5f);
    assert(std::fabs(BbStereo::TargetAspectRatio(BbSettings::StereoFullSideBySide, ratio_16_9) -
                     (ratio_16_9 * 2.0f)) < 1e-5f);

    const BbStereo::Rect fsbs_fit =
        BbStereo::FitStereoRect(BbSettings::StereoFullSideBySide, 1920, 1080, 3840, 1080);
    assert(fsbs_fit.x == 0 && fsbs_fit.y == 0 && fsbs_fit.width == 3840 && fsbs_fit.height == 1080);
    const BbStereo::Rect fsbs_l = BbStereo::EyeRect(
        BbSettings::StereoFullSideBySide, 0, fsbs_fit.x, fsbs_fit.y, fsbs_fit.width, fsbs_fit.height);
    const BbStereo::Rect fsbs_r = BbStereo::EyeRect(
        BbSettings::StereoFullSideBySide, 1, fsbs_fit.x, fsbs_fit.y, fsbs_fit.width, fsbs_fit.height);
    assert(fsbs_l.x == 0 && fsbs_l.y == 0 && fsbs_l.width == 1920 && fsbs_l.height == 1080);
    assert(fsbs_r.x == 1920 && fsbs_r.y == 0 && fsbs_r.width == 1920 && fsbs_r.height == 1080);

    // Full SBS on a 4K 16:9 display letterboxes cleanly to 3840x1080 (two 1920x1080 eyes).
    const BbStereo::Rect fsbs_4k =
        BbStereo::FitStereoRect(BbSettings::StereoFullSideBySide, 1920, 1080, 3840, 2160);
    assert(fsbs_4k.x == 0 && fsbs_4k.y == 540 && fsbs_4k.width == 3840 && fsbs_4k.height == 1080);

    // Per-eye frame extent for Full SBS is 1920x1080 on both 3840x1080 and 3840x2160.
    const auto eye_3840x1080 = BbStereo::ExpectedEyeExtent(
        BbSettings::StereoFullSideBySide, 3840, 1080, ratio_16_9, 1280, 720);
    assert(eye_3840x1080.width == 1920 && eye_3840x1080.height == 1080);
    const auto eye_4k = BbStereo::ExpectedEyeExtent(
        BbSettings::StereoFullSideBySide, 3840, 2160, ratio_16_9, 1280, 720);
    assert(eye_4k.width == 1920 && eye_4k.height == 1080);
    const auto eye_min = BbStereo::ExpectedEyeExtent(
        BbSettings::StereoFullSideBySide, 0, 0, ratio_16_9, 1920, 1080);
    assert(eye_min.width == 1920 && eye_min.height == 1080);

    // Single-eye parallax crop (U1/U2/U3 non-stereo frames with optional BB_STEREO_PARALLAX_PX).
    const auto crop_zero_l = BbStereo::EyeParallaxCrop(1920, 0, 0);
    const auto crop_zero_r = BbStereo::EyeParallaxCrop(1920, 0, 1);
    assert(crop_zero_l.x0 == 0 && crop_zero_l.x1 == 1920);
    assert(crop_zero_r.x0 == 0 && crop_zero_r.x1 == 1920);
    const auto crop_12_l = BbStereo::EyeParallaxCrop(1920, 12, 0);
    const auto crop_12_r = BbStereo::EyeParallaxCrop(1920, 12, 1);
    assert(crop_12_l.x0 == 12 && crop_12_l.x1 == 1920);
    assert(crop_12_r.x0 == 0 && crop_12_r.x1 == 1908);
    assert((crop_12_l.x1 - crop_12_l.x0) == (crop_12_r.x1 - crop_12_r.x0));
    const auto crop_clamped_l = BbStereo::EyeParallaxCrop(1920, 9999, 0);
    const auto crop_clamped_r = BbStereo::EyeParallaxCrop(1920, 9999, 1);
    assert(crop_clamped_l.x0 == 240 && crop_clamped_l.x1 == 1920);
    assert(crop_clamped_r.x0 == 0 && crop_clamped_r.x1 == 1680);

    // Pre-composed SBS movie source crop prevents [L|R | L|R] quad-splitting in Presenter.
    const auto sbs_movie_l = BbStereo::EyeSourceCrop(1920, 12, 0, true);
    const auto sbs_movie_r = BbStereo::EyeSourceCrop(1920, 12, 1, true);
    assert(sbs_movie_l.x0 == 0 && sbs_movie_l.x1 == 960);
    assert(sbs_movie_r.x0 == 960 && sbs_movie_r.x1 == 1920);
    const auto scene_crop_l = BbStereo::EyeSourceCrop(1920, 12, 0, false);
    const auto scene_crop_r = BbStereo::EyeSourceCrop(1920, 12, 1, false);
    assert(scene_crop_l.x0 == 12 && scene_crop_l.x1 == 1920);
    assert(scene_crop_r.x0 == 0 && scene_crop_r.x1 == 1908);
    const auto degenerate_crop = BbStereo::EyeSourceCrop(0, 12, 0, true);
    assert(degenerate_crop.x0 == 0 && degenerate_crop.x1 == 0);

    assert(BbStereo::UseSingleEyeComposition(false, false));
    assert(!BbStereo::UseSingleEyeComposition(true, false));
    assert(!BbStereo::UseSingleEyeComposition(false, true));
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

static void test_resolve_effective_stereo_mode() {
    using namespace BbSettings;

    // Explicit modes pass through unchanged regardless of XREAL state.
    for (int mode : {StereoOff, StereoPassthrough, StereoSideBySide, StereoTopBottom,
                     StereoAnaglyph, StereoFullSideBySide}) {
        assert(ResolveEffectiveStereoMode(mode, false, false) == mode);
        assert(ResolveEffectiveStereoMode(mode, true, false) == mode);
        assert(ResolveEffectiveStereoMode(mode, true, true) == mode);
    }

    // StereoXrealAuto resolves to StereoFullSideBySide only when XREAL is connected in 3D SBS;
    // never resolves to StereoXrealAuto itself.
    assert(ResolveEffectiveStereoMode(StereoXrealAuto, false, false) == StereoOff);
    assert(ResolveEffectiveStereoMode(StereoXrealAuto, true, false) == StereoOff);
    assert(ResolveEffectiveStereoMode(StereoXrealAuto, false, true) == StereoOff);
    assert(ResolveEffectiveStereoMode(StereoXrealAuto, true, true) == StereoFullSideBySide);

    // Out-of-range modes fail safe to StereoOff.
    assert(ResolveEffectiveStereoMode(-1, true, true) == StereoOff);
    assert(ResolveEffectiveStereoMode(999, true, true) == StereoOff);

    // ProfileAllowsStereo permits Full SBS and XREAL Auto across profiles (including Handheld).
    assert(ProfileAllowsStereo(ProfileDesktop, StereoFullSideBySide));
    assert(ProfileAllowsStereo(ProfileDesktop, StereoXrealAuto));
    assert(ProfileAllowsStereo(ProfileLaptop, StereoFullSideBySide));
    assert(ProfileAllowsStereo(ProfileLaptop, StereoXrealAuto));
    assert(ProfileAllowsStereo(ProfileStereo3D, StereoFullSideBySide));
    assert(ProfileAllowsStereo(ProfileStereo3D, StereoXrealAuto));
    assert(ProfileAllowsStereo(ProfileHandheld, StereoFullSideBySide));
    assert(ProfileAllowsStereo(ProfileHandheld, StereoXrealAuto));
}

static void test_xreal_detection_and_live_transitions() {
    using namespace BbXreal;

    // 1. Display name / EDID prefix matching (case-insensitive).
    assert(IsXrealDisplayName("XREAL Air"));
    assert(IsXrealDisplayName("XREAL Air 2 Pro"));
    assert(IsXrealDisplayName("XREAL One"));
    assert(IsXrealDisplayName("xreal one pro"));
    assert(IsXrealDisplayName("Nreal Air"));
    assert(IsXrealDisplayName("Air 2 Ultra"));
    assert(IsXrealDisplayName("XRL0001"));
    assert(IsXrealDisplayName("nrl-edid-display"));
    assert(!IsXrealDisplayName(""));
    assert(!IsXrealDisplayName("iPad Air 2"));
    assert(!IsXrealDisplayName("DELL U2723QE"));
    assert(!IsXrealDisplayName("LG ULTRAGEAR"));
    assert(!IsXrealDisplayName("Samsung Odyssey G9"));

    // 2. Display geometry classification.
    assert(ClassifyXrealDisplay("XREAL Air 2 Pro", 3840, 1080) == XrealMode::Mode3DFullSbs);
    assert(ClassifyXrealDisplay("XREAL One", 3840, 1200) == XrealMode::Mode3DFullSbs);
    assert(ClassifyXrealDisplay("XREAL Air 2 Pro", 1920, 1080) == XrealMode::Mode2D);
    assert(ClassifyXrealDisplay("Nreal Air", 1920, 1200) == XrealMode::Mode2D);
    assert(ClassifyXrealDisplay("XREAL Air", 640, 480) == XrealMode::Disconnected);
    assert(ClassifyXrealDisplay("XREAL Air", 0, 0) == XrealMode::Disconnected);
    assert(ClassifyXrealDisplay("DELL U3821DW", 3840, 1080) == XrealMode::Disconnected);

    // 3. BB_XREAL_SIMULATE parsing.
    assert(ParseXrealSimulateEnv("3d") == XrealMode::Mode3DFullSbs);
    assert(ParseXrealSimulateEnv("sbs") == XrealMode::Mode3DFullSbs);
    assert(ParseXrealSimulateEnv("full-sbs") == XrealMode::Mode3DFullSbs);
    assert(ParseXrealSimulateEnv("FULL-SBS") == XrealMode::Mode3DFullSbs);
    assert(ParseXrealSimulateEnv("2d") == XrealMode::Mode2D);
    assert(ParseXrealSimulateEnv("2D") == XrealMode::Mode2D);
    assert(ParseXrealSimulateEnv("off") == XrealMode::Disconnected);
    assert(ParseXrealSimulateEnv("0") == XrealMode::Disconnected);
    assert(ParseXrealSimulateEnv("") == XrealMode::Disconnected);
    assert(ParseXrealSimulateEnv(nullptr) == XrealMode::Disconnected);

    // 4. Live 2D <-> 3D transitions update effective_stereo_mode and stereo_mode_generation.
    auto& s = BbSettings::Get();
    s.stereo_mode = BbSettings::StereoXrealAuto;
    BbSettings::UpdateXrealStereoState(false, false);
    assert(s.effective_stereo_mode.load() == BbSettings::StereoOff);
    const std::uint64_t gen0 = s.stereo_mode_generation.load();

    XrealMonitor monitor;
    // Initial poll in 2D: effective stays Off, generation does not bump.
    assert(!monitor.ApplyMode(XrealMode::Mode2D, "XREAL Air 2", 1920, 1080));
    assert(s.effective_stereo_mode.load() == BbSettings::StereoOff);
    assert(s.stereo_mode_generation.load() == gen0);

    // Transition 2D -> 3D Full SBS: effective becomes StereoFullSideBySide, generation increments.
    assert(monitor.ApplyMode(XrealMode::Mode3DFullSbs, "XREAL Air 2", 3840, 1080));
    assert(s.effective_stereo_mode.load() == BbSettings::StereoFullSideBySide);
    assert(s.stereo_mode_generation.load() == gen0 + 1);

    // Steady-state 3D: no mode change, no generation bump.
    assert(!monitor.ApplyMode(XrealMode::Mode3DFullSbs, "XREAL Air 2", 3840, 1080));
    assert(s.effective_stereo_mode.load() == BbSettings::StereoFullSideBySide);
    assert(s.stereo_mode_generation.load() == gen0 + 1);

    // Transition 3D -> 2D: effective returns to StereoOff, generation increments again.
    assert(monitor.ApplyMode(XrealMode::Mode2D, "XREAL Air 2", 1920, 1080));
    assert(s.effective_stereo_mode.load() == BbSettings::StereoOff);
    assert(s.stereo_mode_generation.load() == gen0 + 2);

    // Poll() driven by BB_XREAL_SIMULATE transitions live.
    bb_test_setenv("BB_XREAL_SIMULATE", "full-sbs");
    assert(monitor.Poll(true));
    assert(s.effective_stereo_mode.load() == BbSettings::StereoFullSideBySide);
    assert(s.stereo_mode_generation.load() == gen0 + 3);

    bb_test_setenv("BB_XREAL_SIMULATE", "2d");
    assert(monitor.Poll(true));
    assert(s.effective_stereo_mode.load() == BbSettings::StereoOff);
    assert(s.stereo_mode_generation.load() == gen0 + 4);

    // Explicit Full SBS ignores XREAL 2D transitions (stays StereoFullSideBySide).
    s.stereo_mode = BbSettings::StereoFullSideBySide;
    BbSettings::SyncEffectiveStereoMode();
    assert(s.effective_stereo_mode.load() == BbSettings::StereoFullSideBySide);
    const std::uint64_t gen_fixed = s.stereo_mode_generation.load();
    BbSettings::UpdateXrealStereoState(true, false);
    assert(s.effective_stereo_mode.load() == BbSettings::StereoFullSideBySide);
    assert(s.stereo_mode_generation.load() == gen_fixed);

    bb_test_setenv("BB_XREAL_SIMULATE", nullptr);
    s.stereo_mode = BbSettings::StereoOff;
    BbSettings::UpdateXrealStereoState(false, false);
}

static void test_depth_linearization_and_stereo_disparity() {
    const float kNan = std::numeric_limits<float>::quiet_NaN();
    const float kInf = std::numeric_limits<float>::infinity();

    // Constants match documented defaults and safe bounds.
    assert(std::fabs(BbStereo::kDefaultStereoDepth - 0.018f) < 1e-6f);
    assert(std::fabs(BbStereo::kMaxStereoDepth - 0.05f) < 1e-6f);
    assert(std::fabs(BbStereo::kDefaultStereoConvergence - 3.5f) < 1e-6f);
    assert(std::fabs(BbStereo::kMinStereoConvergence - 0.5f) < 1e-6f);
    assert(std::fabs(BbStereo::kMaxStereoConvergence - 12.0f) < 1e-6f);

    // 1. Metric Uncharted depth_to_z linearization: z = clamp(|c9 / (depth - c8)|, 0.15, 250.0).
    // Typical reverse-Z projection with c8 = 0.0, c9 = 0.25 (near ~0.25m at depth=1, far at 0).
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.5f, 0.0f, 0.25f, true) - 0.5f) < 1e-5f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.05f, 0.0f, 0.25f, true) - 5.0f) < 1e-5f);
    // Negative c9 (e.g. standard Z where c8 = 1.0, c9 = -0.25) yields positive view-space Z.
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.95f, 1.0f, -0.25f, true) - 5.0f) < 1e-4f);
    // Tiny/zero denominator guard (sky / far plane) returns 250.0 without Inf/NaN.
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.0f, 0.0f, 0.25f, true) - 250.0f) < 1e-5f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(1e-6f, 0.0f, 0.25f, true) - 250.0f) < 1e-5f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(1.0f, 1.0f, -0.25f, true) - 250.0f) < 1e-5f);
    // Near clamp at 0.15m and far clamp at 250.0m.
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(1.0f, 0.0f, 0.05f, true) - 0.15f) < 1e-5f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.0005f, 0.0f, 0.25f, true) - 250.0f) <
           1e-5f);
    // NaN/Inf depth guards return safe far plane (250.0).
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(kNan, 0.0f, 0.25f, true) - 250.0f) < 1e-5f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(kInf, 0.0f, 0.25f, true) - 250.0f) < 1e-5f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(-kInf, 0.0f, 0.25f, true) - 250.0f) <
           1e-5f);

    // Invalid metric constants (c9 ~ 0, NaN, Inf) fall back to standard-Z [0 = near, 1 = sky] curve.
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.9f, 0.0f, 0.0f, true) - 2.5f) < 1e-4f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.9f, kNan, 0.25f, true) - 2.5f) < 1e-4f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(0.9f, 0.0f, kInf, true) - 2.5f) < 1e-4f);

    // 2. Standard-Z fallback (has_metric_depth_to_z == false): 0.0 = near (0.25m), 1.0 = sky/far (250m).
    const float z_near = BbStereo::LinearizeUnchartedDepth(0.0f, 0.0f, 0.0f, false);
    const float z_mid = BbStereo::LinearizeUnchartedDepth(0.9f, 0.0f, 0.0f, false);
    const float z_far = BbStereo::LinearizeUnchartedDepth(1.0f, 0.0f, 0.0f, false);
    assert(std::fabs(z_near - 0.25f) < 1e-4f);
    assert(std::fabs(z_mid - 2.5f) < 1e-4f);
    assert(std::fabs(z_far - 250.0f) < 1e-4f);
    assert(z_near < z_mid && z_mid < z_far);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(-10.0f, 0.0f, 0.0f, false) - 0.15f) < 1e-4f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(2.0f, 0.0f, 0.0f, false) - 250.0f) < 1e-4f);
    assert(std::fabs(BbStereo::LinearizeUnchartedDepth(kNan, 0.0f, 0.0f, false) - 250.0f) < 1e-4f);

    // 3. Orthoscopic stereo disparity:
    // Zero / negative strength -> 0.
    assert(BbStereo::ComputeStereoDisparity(1.0f, 0.0f, 3.5f) == 0.0f);
    assert(BbStereo::ComputeStereoDisparity(50.0f, -0.02f, 3.5f) == 0.0f);

    const float s_def = BbStereo::kDefaultStereoDepth;
    const float c_def = BbStereo::kDefaultStereoConvergence;

    // Convergence plane -> exact 0 disparity.
    assert(std::fabs(BbStereo::ComputeStereoDisparity(c_def, s_def, c_def)) < 1e-7f);

    // Near (< convergence) -> negative disparity (crossed pop-out).
    const float disp_half_conv = BbStereo::ComputeStereoDisparity(c_def * 0.5f, s_def, c_def);
    assert(disp_half_conv < 0.0f);
    assert(std::fabs(disp_half_conv - (-s_def)) < 1e-6f);

    // Far (> convergence) -> positive disparity (uncrossed depth behind screen), bounded by +s.
    const float disp_double_conv = BbStereo::ComputeStereoDisparity(c_def * 2.0f, s_def, c_def);
    const float disp_sky = BbStereo::ComputeStereoDisparity(250.0f, s_def, c_def);
    assert(disp_double_conv > 0.0f);
    assert(std::fabs(disp_double_conv - (s_def * 0.5f)) < 1e-6f);
    assert(disp_sky > disp_double_conv && disp_sky <= s_def);

    // Extreme near-plane pop-out smoothly clamped to -strength * 1.35.
    const float disp_very_near = BbStereo::ComputeStereoDisparity(0.15f, s_def, c_def);
    assert(std::fabs(disp_very_near - (-s_def * 1.35f)) < 1e-6f);
    const float disp_below_min_z = BbStereo::ComputeStereoDisparity(0.001f, s_def, c_def);
    assert(std::fabs(disp_below_min_z - (-s_def * 1.35f)) < 1e-6f);

    // Strength clamped to kMaxStereoDepth (0.05).
    const float disp_max_s = BbStereo::ComputeStereoDisparity(250.0f, 1.0f, c_def);
    const float disp_exact_max_s =
        BbStereo::ComputeStereoDisparity(250.0f, BbStereo::kMaxStereoDepth, c_def);
    assert(std::fabs(disp_max_s - disp_exact_max_s) < 1e-6f);
    assert(disp_max_s <= BbStereo::kMaxStereoDepth);

    // Convergence clamped to [kMinStereoConvergence, kMaxStereoConvergence].
    assert(std::fabs(BbStereo::ComputeStereoDisparity(BbStereo::kMinStereoConvergence, s_def,
                                                      0.01f)) < 1e-6f);
    assert(std::fabs(BbStereo::ComputeStereoDisparity(BbStereo::kMaxStereoConvergence, s_def,
                                                      99.0f)) < 1e-6f);

    // NaN / Inf guards never produce non-finite outputs.
    assert(BbStereo::ComputeStereoDisparity(5.0f, kNan, c_def) == 0.0f);
    assert(BbStereo::ComputeStereoDisparity(5.0f, kInf, c_def) == 0.0f);
    assert(BbStereo::ComputeStereoDisparity(5.0f, -kInf, c_def) == 0.0f);
    assert(std::fabs(BbStereo::ComputeStereoDisparity(kNan, s_def, c_def)) < 1e-7f);
    assert(std::fabs(BbStereo::ComputeStereoDisparity(kInf, s_def, c_def)) < 1e-7f);
    assert(std::fabs(BbStereo::ComputeStereoDisparity(-kInf, s_def, c_def)) < 1e-7f);
    assert(std::fabs(BbStereo::ComputeStereoDisparity(c_def, s_def, kNan)) < 1e-7f);
    assert(std::fabs(BbStereo::ComputeStereoDisparity(c_def, s_def, kInf)) < 1e-7f);
}

int main() {
    test_parse_stereo_mode();
    test_stereo_mode_names();
    test_stereo_env_and_ini_roundtrip();
    test_stereo_set_ini_and_env_parsing();
    test_stereo_eye_rects();
    test_resolve_effective_stereo_mode();
    test_xreal_detection_and_live_transitions();
    test_presenter_stereo_resize_and_extent_guards();
    test_stereo_anaglyph_composition();
    test_depth_linearization_and_stereo_disparity();
    test_packaged_bin_dlss_xess_lookup();
    std::printf("test_stereo: ok\n");
    return 0;
}
