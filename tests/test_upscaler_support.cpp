// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Saved FSR 4 choices must be safe before the first rendered frame on older GPUs.
// How it fits: Called by gpu/CMakeLists.txt, build.sh; coordinates with cassert, chrono.
// What to read next: docs/code-map.md and build.sh.
// Saved FSR 4 choices must be safe before the first rendered frame on older GPUs.
#include <cassert>
#include <cstdint>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <initializer_list>
#include <string>
#include <string_view>
#include "bbport_settings.h"

static void SetEnv(const char* key, const char* value) {
#ifdef _WIN32
    if (_putenv_s(key, value) != 0) std::abort();
#else
    if (setenv(key, value, 1) != 0) std::abort();
#endif
}

static void UnsetEnv(const char* key) {
#ifdef _WIN32
    if (_putenv_s(key, "") != 0) std::abort();
#else
    if (unsetenv(key) != 0) std::abort();
#endif
}

int main() {
    using namespace BbSettings;
    // No driver is validated for FSR 3.1 yet (RADV = 3, NVIDIA proprietary = 4, none = 0).
    for (unsigned id : {0u, 1u, 3u, 4u, 27u}) assert(!FsrDriverValidated(id));
    const auto timestamp = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto name = "bbport-upscaler-test-" + std::to_string(timestamp);
    // An MSYS2 shell exports TMP=/tmp, which Windows cannot open: fall back to the working directory.
    auto path = (std::filesystem::temp_directory_path() / name).string();
    FILE* created = std::fopen(path.c_str(), "w");
    if (!created) {
        path = name;
        created = std::fopen(path.c_str(), "w");
    }
    assert(created);
    std::fclose(created);
    SetEnv("BB_CONFIG", path.c_str());
    UnsetEnv("BB_UPSCALER");
    UnsetEnv("BB_UPSCALE_PRESET");
    UnsetEnv("BB_RENDER_RES");
    auto& s = Get();
    s.upscaler = UpscalerTaa;
    s.preset = Performance;
    assert(RenderPreset() == NativeAA && s.preset == Performance);
    Save();
    s.upscaler = UpscalerOff;
    Load();
    assert(s.upscaler == UpscalerTaa && s.preset == Performance);
    assert(RenderPreset() == NativeAA && !ResolutionNeedsRestart());
    s.upscaler = UpscalerFsr3;
    assert(RenderPreset() == Performance);

    // The settings layer hides an unavailable DLSS provider and falls back from a saved DLSS
    // choice. This covers settings behavior; it does not exercise the NGX query or Vulkan device
    // creation path. A successful DLSS probe leaves the selected provider unchanged.
    s.upscaler = UpscalerDlss;
    ConfigureDlssSupport(true, nullptr);
    assert(s.dlss_supported && s.upscaler == UpscalerDlss);
    s.upscaler = UpscalerDlss;
    ConfigureDlssSupport(false, "feature requirement query failed");
    assert(!s.dlss_supported && s.upscaler == UpscalerFsr3);
    assert(s.dlss_problem && std::string_view{s.dlss_problem.load()} ==
                                 "feature requirement query failed");
    // If the player chose TAA, an unavailable optional DLSS provider must not override that
    // explicit choice.
    s.upscaler = UpscalerTaa;
    ConfigureDlssSupport(false, "feature requirement query failed");
    assert(!s.dlss_supported && s.upscaler == UpscalerTaa);

    // XeSS availability and fallback match DLSS.
    s.upscaler = UpscalerXess;
    ConfigureXessSupport(true, nullptr);
    assert(s.xess_supported && s.upscaler == UpscalerXess);
    ConfigureXessSupport(false, "libxess.dll missing");
    assert(!s.xess_supported && s.upscaler == UpscalerFsr3);
    assert(s.xess_problem && std::string_view{s.xess_problem.load()} == "libxess.dll missing");

    // FSR 4 assets missing on an otherwise capable GPU hides FSR 4 and falls back to FSR 3.1.
    s.upscaler = UpscalerFsr4;
    s.fsr4_problem = nullptr;
    ConfigureUpscalerSupport(true, false, false, true);
    assert(!s.fsr4_supported && s.fsr4_assets_missing && !s.fsr411_assets_missing);
    assert(s.upscaler == UpscalerFsr3);
    assert(s.fsr4_problem && std::string_view{s.fsr4_problem.load()}.find("assets not installed") !=
                                 std::string_view::npos);

    // FSR 4.1.1 assets missing on a capable GPU hides FSR 4.1.1 and falls back to FSR 3.1.
    s.upscaler = UpscalerFsr411;
    s.fsr4_problem = nullptr;
    ConfigureUpscalerSupport(true, true, true, false);
    assert(s.fsr4_supported && !s.fsr411_supported && !s.fsr4_assets_missing &&
           s.fsr411_assets_missing);
    assert(s.upscaler == UpscalerFsr3);
    assert(s.fsr4_problem && std::string_view{s.fsr4_problem.load()}.find("assets not installed") !=
                                 std::string_view::npos);

    // FSR 4.1.1 active without v07 assets must NOT set a spurious fsr4_problem banner.
    s.upscaler = UpscalerFsr411;
    s.fsr4_problem = nullptr;
    ConfigureUpscalerSupport(true, true, false, true);
    assert(!s.fsr4_supported && s.fsr411_supported && s.fsr4_assets_missing &&
           !s.fsr411_assets_missing);
    assert(s.upscaler == UpscalerFsr411);
    assert(!s.fsr4_problem.load());

    // Pure-filesystem FSR 4.1.1 asset presence checks (#900).
    {
        const auto fsr411_root = std::filesystem::path(path + "-fsr411");
        std::error_code ec;
        std::filesystem::remove_all(fsr411_root, ec);
        assert(!Fsr411AssetsPresent(fsr411_root.string()));
        static constexpr const char* kPasses[] = {
            "spd",         "prepass",     "pass0_post",  "pass1",       "pass1_post",  "pass2",
            "pass2_post",  "pass3",       "pass3_post",  "pass4",       "pass4_post",  "pass5",
            "pass5_post",  "pass6",       "pass6_post",  "pass7",       "pass7_post",  "pass8",
            "pass8_post",  "pass9",       "pass9_post",  "pass10",      "pass10_post", "pass11",
            "pass11_post", "pass12",      "pass12_post", "postpass",    "rcas",
        };
        const auto write_bytes = [](const std::filesystem::path& p, const void* data, size_t len) {
            FILE* f = std::fopen(p.string().c_str(), "wb");
            assert(f);
            assert(std::fwrite(data, 1, len, f) == len);
            assert(std::fclose(f) == 0);
        };
        const std::uint8_t valid_spv[20] = {
            0x03, 0x02, 0x23, 0x07, // little-endian SPIR-V magic 0x07230203
            0x00, 0x03, 0x01, 0x00, // version
            0x00, 0x00, 0x00, 0x00, // generator
            0x01, 0x00, 0x00, 0x00, // bound
            0x00, 0x00, 0x00, 0x00, // schema
        };
        const std::string valid_init(131072, '\0');
        const auto populate_tier = [&](const std::filesystem::path& tier_dir) {
            std::filesystem::create_directories(tier_dir, ec);
            assert(!ec);
            write_bytes(tier_dir / "initializer.bin", valid_init.data(), valid_init.size());
            for (const char* pass : kPasses) {
                write_bytes(tier_dir / (std::string{pass} + ".spv"), valid_spv, sizeof(valid_spv));
            }
        };

        const auto tier0 = fsr411_root / "t1080_m0";
        populate_tier(tier0);
        assert(Fsr411AssetsPresent(fsr411_root.string()));
        SetEnv("BB_FSR411_DIR", fsr411_root.string().c_str());
        assert(Fsr411AssetsPresent());

        // Corrupt SPIR-V magic.
        std::uint8_t bad_magic[20];
        for (size_t i = 0; i < sizeof(valid_spv); ++i) bad_magic[i] = valid_spv[i];
        bad_magic[0] = 0x00;
        write_bytes(tier0 / "spd.spv", bad_magic, sizeof(bad_magic));
        assert(!Fsr411AssetsPresent(fsr411_root.string()));

        // Truncated (<20 bytes) .spv.
        write_bytes(tier0 / "spd.spv", valid_spv, 16);
        assert(!Fsr411AssetsPresent(fsr411_root.string()));

        // Non-4-byte-aligned .spv.
        std::uint8_t unaligned_spv[22]{};
        for (size_t i = 0; i < sizeof(valid_spv); ++i) unaligned_spv[i] = valid_spv[i];
        write_bytes(tier0 / "spd.spv", unaligned_spv, sizeof(unaligned_spv));
        assert(!Fsr411AssetsPresent(fsr411_root.string()));
        write_bytes(tier0 / "spd.spv", valid_spv, sizeof(valid_spv));
        assert(Fsr411AssetsPresent(fsr411_root.string()));

        // Wrong-size initializer.bin.
        write_bytes(tier0 / "initializer.bin", valid_init.data(), valid_init.size() - 1);
        assert(!Fsr411AssetsPresent(fsr411_root.string()));

        // Missing initializer.bin.
        std::filesystem::remove(tier0 / "initializer.bin", ec);
        assert(!Fsr411AssetsPresent(fsr411_root.string()));
        write_bytes(tier0 / "initializer.bin", valid_init.data(), valid_init.size());
        assert(Fsr411AssetsPresent(fsr411_root.string()));

        // Missing one pass.
        std::filesystem::remove(tier0 / "rcas.spv", ec);
        assert(!Fsr411AssetsPresent(fsr411_root.string()));

        // Another valid tier satisfies Fsr411AssetsPresent.
        populate_tier(fsr411_root / "t2160_m1");
        assert(Fsr411AssetsPresent(fsr411_root.string()));

        UnsetEnv("BB_FSR411_DIR");
        std::filesystem::remove_all(fsr411_root, ec);
    }

    // RADV driver allow-list & default guard (issue #114): only devices measured clean after the
    // protected-memory fix keep FSR 3.1 on by default; other GPUs (including PHOENIX2, NAVI31,
    // or non-RADV drivers) turn the default off unless the player explicitly chose FSR 3.1.
    assert(FsrDeviceValidated("AMD Radeon 780M Graphics (RADV PHOENIX), driver 26.2.0"));
    assert(FsrDeviceValidated("AMD Radeon 8060S Graphics (RADV STRIX_HALO), driver 26.2.0"));
    assert(!FsrDeviceValidated("AMD Radeon 740M Graphics (RADV PHOENIX2), driver 26.2.0"));
    assert(!FsrDeviceValidated("AMD Radeon RX 7900 XTX (RADV NAVI31), driver 26.2.0"));
    assert(!FsrDeviceValidated("AMD Radeon(TM) 780M Graphics, driver 24.10.1"));
    assert(!FsrDeviceValidated(nullptr));
    assert(DriverDefaultUpscaler(UpscalerFsr3, false, false) == UpscalerOff);
    assert(DriverDefaultUpscaler(UpscalerFsr3, false, true) == UpscalerFsr3);
    assert(DriverDefaultUpscaler(UpscalerFsr3, true, false) == UpscalerFsr3);

    {
        FILE* config = std::fopen(path.c_str(), "w");
        assert(config);
        std::fprintf(config, "preset=0\n");
        std::fclose(config);
        s.upscaler = UpscalerFsr3;
        s.startup_upscaler = UpscalerFsr3;
        s.upscaler_chosen = false;
        Load();
        assert(!s.upscaler_chosen && s.upscaler == UpscalerFsr3);
        ConfigureDriverDefault(3 /* VK_DRIVER_ID_MESA_RADV */,
                               "AMD Radeon 780M Graphics (RADV PHOENIX), driver 26.2.0");
        assert(s.upscaler == UpscalerFsr3 && s.startup_upscaler == UpscalerFsr3);
        ConfigureDriverDefault(3, "AMD Radeon 740M Graphics (RADV PHOENIX2), driver 26.2.0");
        assert(s.upscaler == UpscalerOff && s.startup_upscaler == UpscalerOff);

        // Null driver_name must not crash and must treat the device as unvalidated.
        s.upscaler = UpscalerFsr3;
        s.startup_upscaler = UpscalerFsr3;
        ConfigureDriverDefault(3, nullptr);
        assert(s.upscaler == UpscalerOff && s.startup_upscaler == UpscalerOff);

        // Explicit player choice in ini survives on unvalidated drivers.
        config = std::fopen(path.c_str(), "w");
        assert(config);
        std::fprintf(config, "upscaler=fsr3\n");
        std::fclose(config);
        Load();
        assert(s.upscaler_chosen && s.upscaler == UpscalerFsr3);
        ConfigureDriverDefault(3, "AMD Radeon RX 7900 XTX (RADV NAVI31), driver 26.2.0");
        assert(s.upscaler == UpscalerFsr3);
    }

    for (bool fsr4 : {false, true}) {
        for (bool fsr411 : {false, true}) {
            for (int requested = 0; requested < UpscalerCount; ++requested) {
                FILE* config = std::fopen(path.c_str(), "w");
                assert(config);
                std::fprintf(config, "upscaler=%s\npreset=3\noutput_res=2560x1440\n",
                             UpscalerName(requested));
                std::fclose(config);
                s.fsr4_problem = nullptr;
                Load();
                assert(s.upscaler == requested);
                ConfigureUpscalerSupport(fsr4, fsr411);
                const bool unsupported = (requested == UpscalerFsr4 && !fsr4) ||
                    (requested == UpscalerFsr411 && !(fsr4 && fsr411));
                assert(s.upscaler == (unsupported ? UpscalerFsr3 : requested));
                assert(s.fsr4_supported == fsr4);
                assert(s.fsr411_supported == (fsr4 && fsr411));
                assert(bool(s.fsr4_problem.load()) == unsupported);
                assert(s.preset == Performance && s.output_res == 2);
                // Startup patch settings still describe the already applied guest patches.
                assert(s.startup_upscaler == requested);
                ConfigureUpscalerSupport(fsr4, fsr411);
                assert(s.upscaler == (unsupported ? UpscalerFsr3 : requested));
            }
        }
    }
    s.startup_preset = Quality;
    s.startup_upscaler = UpscalerFsr3;
    s.upscaler = UpscalerFsr3;
    s.preset = Performance;
    assert(RenderPreset() == Performance && !ResolutionNeedsRestart());
    SetEnv("BB_RENDER_RES", "1706x960");
    assert(RenderPreset() == Quality && ResolutionNeedsRestart());
    s.preset = Quality;
    assert(!ResolutionNeedsRestart());
    s.upscaler = UpscalerOff;
    assert(ResolutionNeedsRestart());
    s.upscaler = UpscalerFsr4;
    assert(!ResolutionNeedsRestart()); // provider change at the same patched size is live
    s.upscaler = UpscalerTaa;          // TAA needs native guest targets
    assert(ResolutionNeedsRestart());
    s.upscaler = UpscalerFsr4;
    const int output = s.startup_output_res;
    s.output_res = (output + 1) % OutputCount;
    assert(ResolutionNeedsRestart());
    s.output_res = output;
    SetEnv("BB_RENDER_RES", "");
    assert(!FixedRenderSession() && !ResolutionNeedsRestart());
    UnsetEnv("BB_RENDER_RES");
    std::remove(path.c_str());
    std::puts("Upscaler support: saved choices and FSR 3.1 fallback PASS");
}
