// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: #155 & #780: DLSS/FG policy gate, ultrawide checks, and packaged bin/ library discovery.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with cassert, cstdio, filesystem.
// What to read next: docs/code-map.md and build.sh.
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include "bbport_dlss_policy.h"

using namespace BbDlssPolicy;

static void touch_file(const std::filesystem::path& p) {
    std::filesystem::create_directories(p.parent_path());
    std::ofstream out(p, std::ios::binary);
    out << "stub";
}

static void test_library_discovery() {
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto root = std::filesystem::temp_directory_path() /
                      ("bbport-dlss-policy-paths-" + std::to_string(stamp));
    std::filesystem::remove_all(root);
    const auto bin_dir = root / "bin";
    const auto build_dir = root / "build";
    const auto override_dir = root / "override";

    touch_file(bin_dir / "bbport_dlss.dll");
    touch_file(bin_dir / "nvngx_dlss.dll");
    touch_file(bin_dir / "libxess.dll");
    std::filesystem::create_directories(build_dir);
    std::filesystem::create_directories(override_dir);

    const auto has_win_dlss = [](const std::filesystem::path& dir) {
        std::error_code ec;
        return std::filesystem::is_regular_file(dir / "bbport_dlss.dll", ec) &&
               std::filesystem::is_regular_file(dir / "nvngx_dlss.dll", ec);
    };

    // Package-root launcher ($dest/uncharted-run.exe) finds $dest/bin/.
    assert(ResolveDlssDirectory(root, nullptr, has_win_dlss) == bin_dir);
    assert(ResolveDlssDirectory(root, "", has_win_dlss) == bin_dir);
    assert(ResolveLibraryFile(root, nullptr, "libxess.dll") == bin_dir / "libxess.dll");

    // Sibling subdir ($dest/build/) finds $dest/bin/ via parent_path() / "bin".
    assert(ResolveDlssDirectory(build_dir, nullptr, has_win_dlss) == bin_dir);
    assert(ResolveLibraryFile(build_dir, nullptr, "libxess.dll") == bin_dir / "libxess.dll");

    // Direct bin launch ($dest/bin/bb-probe.exe) finds $dest/bin/ immediately.
    assert(ResolveDlssDirectory(bin_dir, nullptr, has_win_dlss) == bin_dir);
    assert(ResolveLibraryFile(bin_dir, nullptr, "libxess.dll") == bin_dir / "libxess.dll");

    // Explicit BB_DLSS_DIR / BB_XESS_DLL takes precedence on both Windows and Linux.
    assert(ResolveDlssDirectory(root, override_dir.string().c_str(), has_win_dlss) == override_dir);
    const auto override_xess = override_dir / "custom_xess.dll";
    assert(ResolveLibraryFile(root, override_xess.string().c_str(), "libxess.dll") ==
           override_xess);

    std::filesystem::remove_all(root);
}

int main() {
    // The override: only "1", default off.
    assert(!ForceFrameGen(nullptr));
    assert(!ForceFrameGen(""));
    assert(!ForceFrameGen("0"));
    assert(!ForceFrameGen("10"));
    assert(ForceFrameGen("1"));

    // The gate: an RTX 40 (supported, available) gets what NGX reports, 1..3.
    assert(FrameGenMaxCount(true, true, 1, false) == 1);
    assert(FrameGenMaxCount(true, true, 3, false) == 3);
    assert(FrameGenMaxCount(true, true, 0, false) == 1);
    assert(FrameGenMaxCount(true, true, 9, true) == 3);
    // An RTX 30 (3090 Ti): gated off by default, 2x only when forced.
    assert(FrameGenMaxCount(false, false, 0, false) == 0);
    assert(FrameGenMaxCount(false, true, 3, false) == 0);
    assert(FrameGenMaxCount(true, false, 3, false) == 0);
    assert(FrameGenMaxCount(false, false, 0, true) == 1);
    assert(FrameGenMaxCount(false, false, 3, true) == 1);

    // Quality modes: DLAA for equal sizes, never for an upscale.
    assert(QualityForSizes(3440, 1440, 3440, 1440) == 0);
    assert(QualityForSizes(2560, 1440, 3440, 1440) == 1); // 16:9 scene on the ultrawide output
    assert(QualityForSizes(2293, 960, 3440, 1440) == 1);  // 1.5x: Quality
    assert(QualityForSizes(1720, 720, 3440, 1440) == 3);  // 2x
    assert(QualityForSizes(1147, 480, 3440, 1440) == 4);  // 3x
    assert(QualityForSizes(0, 0, 3440, 1440) == 0);
    // The axis with the smaller ratio decides (1.0 tall here), the mode stays an upscale one.
    assert(QualityForSizes(1720, 1440, 3440, 1440) == 1);

    // Feature sizes: the ultrawide cases.
    assert(!FeatureSizeProblem(3440, 1440, 3440, 1440));
    assert(!FeatureSizeProblem(1720, 720, 3440, 1440));
    assert(!FeatureSizeProblem(2560, 1440, 3440, 1440));
    assert(FeatureSizeProblem(3440, 1440, 2560, 1440)); // scene wider than a 16:9 output
    assert(FeatureSizeProblem(2560, 1600, 3440, 1440)); // taller on one side only
    assert(FeatureSizeProblem(0, 1440, 3440, 1440));
    assert(FeatureSizeProblem(1720, 720, 0, 0));
    assert(FeatureSizeProblem(1720, 720, 40000, 1440));

    // Frame generation sizes: depth and motion never larger than the frame, and the HUD-less
    // copy the frame's size or absent.
    assert(!FrameGenSizeProblem(3440, 1440, 3440, 1440));
    assert(!FrameGenSizeProblem(3440, 1440, 1720, 720));
    assert(!FrameGenSizeProblem(3440, 1440, 1720, 720, 3440, 1440));
    assert(FrameGenSizeProblem(2560, 1440, 3440, 1440)); // the first wide scene at a 16:9 frame
    assert(FrameGenSizeProblem(3440, 1440, 1720, 720, 2560, 1440));
    assert(FrameGenSizeProblem(3440, 1440, 1720, 720, 3440, 0));
    assert(FrameGenSizeProblem(0, 0, 0, 0));
    assert(FrameGenSizeProblem(20000, 1440, 100, 100));

    // #780: packaged bin/ DLSS and XeSS discovery.
    test_library_discovery();

    std::puts("dlss-policy-test: PASS");
    return 0;
}
