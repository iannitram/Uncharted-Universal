// Teaching guide — What it does: Unit test for ButtonPrompts (roadmap 3.23, #439; R3.01, #863):
// - Builds the ps4_sheet icon sheet for Keyboard, Xbox, and Nintendo styles and verifies distinct
//   output, and Original returns an empty patch list.
// - Exercises BB_PROMPT_ATLAS_DIR loading of setup-generated .bbpr atlases (Nintendo), corrupt
//   .bbpr fallback (Xbox), and confirms Style::Keyboard preserves live LoadBindings() rendering.
// - Verifies BB_BUTTON_PROMPTS=nintendo overrides SetDevice(1) (PlayStation).
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#include "video_core/texture_cache/button_prompts.h"

#ifndef TEST_LINK_BBGPU
#ifdef BB_FONT_PATH
asm(".section .rodata\n"
    ".balign 16\n"
    ".global bb_font_ttf\n"
    "bb_font_ttf:\n"
    ".incbin \"" BB_FONT_PATH "\"\n"
    ".previous\n");
#else
extern "C" const unsigned char bb_font_ttf[1] = {0};
#endif
#endif

using VideoCore::ButtonPrompts::Find;
using VideoCore::ButtonPrompts::Format;
using VideoCore::ButtonPrompts::Patch;
using VideoCore::ButtonPrompts::SetDevice;
using VideoCore::ButtonPrompts::Shown;
using VideoCore::ButtonPrompts::Style;

namespace {

void SetEnvVar(const char* name, const char* value) {
#ifdef _WIN32
    _putenv_s(name, value ? value : "");
#else
    if (value) {
        setenv(name, value, 1);
    } else {
        unsetenv(name);
    }
#endif
}

void WriteSolidBbpr(const std::filesystem::path& path, u32 width, u32 height, u8 r, u8 g, u8 b,
                    u8 a) {
    std::ofstream out(path, std::ios::binary);
    assert(out.is_open());
    const u8 header[16] = {
        'B',
        'B',
        'P',
        'R',
        1,
        0,
        0,
        0,
        static_cast<u8>(width & 0xFF),
        static_cast<u8>((width >> 8) & 0xFF),
        static_cast<u8>((width >> 16) & 0xFF),
        static_cast<u8>((width >> 24) & 0xFF),
        static_cast<u8>(height & 0xFF),
        static_cast<u8>((height >> 8) & 0xFF),
        static_cast<u8>((height >> 16) & 0xFF),
        static_cast<u8>((height >> 24) & 0xFF),
    };
    out.write(reinterpret_cast<const char*>(header), sizeof(header));
    std::vector<u8> pixels(size_t(width) * height * 4);
    for (size_t i = 0; i < pixels.size(); i += 4) {
        pixels[i + 0] = r;
        pixels[i + 1] = g;
        pixels[i + 2] = b;
        pixels[i + 3] = a;
    }
    out.write(reinterpret_cast<const char*>(pixels.data()), static_cast<std::streamsize>(pixels.size()));
    assert(out.good());
}

void TestPreparedAtlasLoading(u64 u2_sheet_hash) {
    namespace fs = std::filesystem;
    const fs::path dir = fs::temp_directory_path() / "uncharted-button-prompts-atlas-test";
    std::error_code ec;
    fs::remove_all(dir, ec);
    fs::create_directories(dir, ec);
    assert(!ec);

    // Valid 512x512 nintendo.bbpr filled with sentinel RGBA (0x12, 0x34, 0x56, 0xFF).
    WriteSolidBbpr(dir / "nintendo.bbpr", 512, 512, 0x12, 0x34, 0x56, 0xFF);
    // Corrupt xbox.bbpr must fall back cleanly to runtime drawing without crashing.
    {
        std::ofstream bad(dir / "xbox.bbpr", std::ios::binary);
        bad.write("CORRUPT", 7);
    }
    // Even if keyboard.bbpr exists with sentinel pixels, Style::Keyboard must ignore it so live
    // LoadBindings() / non-QWERTY layouts are preserved.
    WriteSolidBbpr(dir / "keyboard.bbpr", 512, 512, 0xAA, 0xBB, 0xCC, 0xFF);

    const std::string dir_str = dir.string();
    SetEnvVar("BB_PROMPT_ATLAS_DIR", dir_str.c_str());

    // Use levels=3 so we do not collide with the levels=1 memo entries tested above.
    SetDevice(3);
    assert(Shown() == Style::Nintendo);
    const auto* nintendo = Find(u2_sheet_hash, 512, 512, 3, Format::Rgba8);
    assert(nintendo != nullptr && !nintendo->empty());
    const auto& p0 = (*nintendo)[0];
    assert(p0.data.size() >= 4);
    assert(p0.data[0] == 0x12 && p0.data[1] == 0x34 && p0.data[2] == 0x56 && p0.data[3] == 0xFF);

    SetDevice(2);
    assert(Shown() == Style::Xbox);
    const auto* xbox = Find(u2_sheet_hash, 512, 512, 3, Format::Rgba8);
    assert(xbox != nullptr && xbox->size() == nintendo->size());
    assert(!((*xbox)[0].data[0] == 0x12 && (*xbox)[0].data[1] == 0x34 && (*xbox)[0].data[2] == 0x56));

    SetDevice(0);
    assert(Shown() == Style::Keyboard);
    const auto* kb = Find(u2_sheet_hash, 512, 512, 3, Format::Rgba8);
    assert(kb != nullptr && kb->size() == nintendo->size());
    assert(!((*kb)[0].data[0] == 0xAA && (*kb)[0].data[1] == 0xBB && (*kb)[0].data[2] == 0xCC));

    SetEnvVar("BB_PROMPT_ATLAS_DIR", nullptr);
    fs::remove_all(dir, ec);
}

} // namespace

int main(int argc, char** argv) {
    if (argc == 2 && std::strcmp(argv[1], "--forced-nintendo") == 0) {
        SetDevice(1); // PlayStation
        assert(Shown() == Style::Nintendo);
        const auto* patches = Find(0x97779d0906f16551ULL, 512, 512, 1, Format::Rgba8);
        assert(patches != nullptr && !patches->empty());
        return 0;
    }

    // U2 icon sheet (512x512 RGBA8, ps4_sheet layout).
    constexpr u64 u2_sheet_hash = 0x97779d0906f16551ULL;

    SetDevice(0);
    assert(Shown() == Style::Keyboard);
    const auto* kb = Find(u2_sheet_hash, 512, 512, 1, Format::Rgba8);
    assert(kb != nullptr && !kb->empty());

    SetDevice(1);
    assert(Shown() == Style::Original);
    const auto* ps = Find(u2_sheet_hash, 512, 512, 1, Format::Rgba8);
    assert(ps != nullptr && ps->empty());

    SetDevice(2);
    assert(Shown() == Style::Xbox);
    const auto* xbox = Find(u2_sheet_hash, 512, 512, 1, Format::Rgba8);
    assert(xbox != nullptr && xbox->size() == kb->size());

    SetDevice(3);
    assert(Shown() == Style::Nintendo);
    const auto* nintendo = Find(u2_sheet_hash, 512, 512, 1, Format::Rgba8);
    assert(nintendo != nullptr && nintendo->size() == kb->size());

    // Nintendo sheet patches must differ from both Xbox and Keyboard.
    bool differs_from_xbox = false;
    bool differs_from_kb = false;
    for (size_t i = 0; i < nintendo->size(); ++i) {
        if ((*nintendo)[i].data != (*xbox)[i].data) {
            differs_from_xbox = true;
        }
        if ((*nintendo)[i].data != (*kb)[i].data) {
            differs_from_kb = true;
        }
    }
    assert(differs_from_xbox);
    assert(differs_from_kb);

    TestPreparedAtlasLoading(u2_sheet_hash);
    return 0;
}
