// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Exercises Fsr411::Reflect() bounds/NUL validation on malformed SPIR-V and Fsr411::ReadFile() error paths.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with video_core/renderer_vulkan/fsr411/fsr411.h.
// What to read next: docs/code-map.md and build.sh.

#include "fsr411.h"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#ifndef _WIN32
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace {

constexpr uint32_t kSpirvMagic = 0x07230203u;

uint32_t MakeOp(uint32_t op, uint32_t count) {
    return (count << 16) | (op & 0xffffu);
}

std::vector<uint32_t> MakeHeader() {
    return {kSpirvMagic, 0x00010500u, 0u, 64u, 0u};
}

void AppendStringWords(std::vector<uint32_t>& words, const std::string& s) {
    const size_t total = s.size() + 1; // include NUL
    const size_t nwords = (total + 3) / 4;
    for (size_t w = 0; w < nwords; ++w) {
        uint32_t word = 0;
        for (size_t b = 0; b < 4; ++b) {
            const size_t idx = w * 4 + b;
            if (idx < s.size()) {
                word |= uint32_t(static_cast<unsigned char>(s[idx])) << (8 * b);
            }
        }
        words.push_back(word);
    }
}

void ExpectMalformed(const std::vector<uint32_t>& words, const char* label) {
    Fsr411::Reflection refl;
    std::string error;
    const bool ok = Fsr411::Reflect(words, refl, error);
    if (ok || error.empty()) {
        std::fprintf(stderr, "FAIL: expected failure for %s (ok=%d, error='%s')\n", label, int(ok),
                     error.c_str());
        assert(false);
    }
}

void TestReflectHeaderAndWordCount() {
    // Empty and short streams.
    ExpectMalformed({}, "empty");
    ExpectMalformed({kSpirvMagic, 0, 0, 0}, "4-word header");
    ExpectMalformed({0xdeadbeefu, 0, 0, 0, 0}, "bad magic");

    // Zero word count.
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(26, 0));
        ExpectMalformed(w, "zero word count");
    }

    // Instruction count exceeds stream length.
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(26, 2)); // claims 2 words, only 1 left
        ExpectMalformed(w, "truncated instruction (count=2, avail=1)");
    }
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(5, 0xffffu)); // max 16-bit count
        ExpectMalformed(w, "huge instruction count");
    }
}

void TestReflectTruncatedOpcodes() {
    const auto make_short = [](uint32_t op, uint32_t count) {
        auto w = MakeHeader();
        w.push_back(MakeOp(op, count));
        for (uint32_t k = 1; k < count; ++k) {
            w.push_back(k);
        }
        return w;
    };

    // OpName (5): requires count >= 3 and NUL-terminated string.
    ExpectMalformed(make_short(5, 1), "OpName count=1");
    ExpectMalformed(make_short(5, 2), "OpName count=2");
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(5, 3));
        w.push_back(10u);
        w.push_back(0x41424344u); // "DCBA", no NUL byte
        ExpectMalformed(w, "OpName missing NUL");
    }

    // OpEntryPoint (15): requires count >= 4 and NUL-terminated string.
    ExpectMalformed(make_short(15, 1), "OpEntryPoint count=1");
    ExpectMalformed(make_short(15, 2), "OpEntryPoint count=2");
    ExpectMalformed(make_short(15, 3), "OpEntryPoint count=3");
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(15, 4));
        w.push_back(5u);          // GLCompute
        w.push_back(1u);          // id
        w.push_back(0x6e69616du); // "main", no NUL byte
        ExpectMalformed(w, "OpEntryPoint missing NUL");
    }

    // OpExecutionMode (16): requires count >= 3; LocalSize (17) requires count >= 6 and non-zero dims.
    ExpectMalformed(make_short(16, 1), "OpExecutionMode count=1");
    ExpectMalformed(make_short(16, 2), "OpExecutionMode count=2");
    for (uint32_t c = 3; c <= 5; ++c) {
        auto w = MakeHeader();
        w.push_back(MakeOp(16, c));
        w.push_back(1u);  // entry point
        w.push_back(17u); // LocalSize
        for (uint32_t k = 3; k < c; ++k) {
            w.push_back(8u);
        }
        ExpectMalformed(w, "OpExecutionMode LocalSize truncated");
    }
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(16, 6));
        w.push_back(1u);
        w.push_back(17u);
        w.push_back(0u); // zero local_size[0]
        w.push_back(8u);
        w.push_back(1u);
        ExpectMalformed(w, "OpExecutionMode LocalSize zero dim");
    }

    // OpTypeImage (25): requires count >= 8.
    for (uint32_t c = 1; c <= 7; ++c) {
        ExpectMalformed(make_short(25, c), "OpTypeImage truncated");
    }

    // OpTypeSampler (26): requires count >= 2.
    ExpectMalformed(make_short(26, 1), "OpTypeSampler count=1");

    // OpTypeStruct (30): requires count >= 2.
    ExpectMalformed(make_short(30, 1), "OpTypeStruct count=1");

    // OpTypePointer (32): requires count >= 4.
    for (uint32_t c = 1; c <= 3; ++c) {
        ExpectMalformed(make_short(32, c), "OpTypePointer truncated");
    }

    // OpVariable (59): requires count >= 4.
    for (uint32_t c = 1; c <= 3; ++c) {
        ExpectMalformed(make_short(59, c), "OpVariable truncated");
    }

    // OpDecorate (71): requires count >= 3; Binding (33) requires count >= 4.
    ExpectMalformed(make_short(71, 1), "OpDecorate count=1");
    ExpectMalformed(make_short(71, 2), "OpDecorate count=2");
    {
        auto w = MakeHeader();
        w.push_back(MakeOp(71, 3));
        w.push_back(10u); // target
        w.push_back(33u); // Binding
        ExpectMalformed(w, "OpDecorate Binding count=3");
    }
}

void TestReflectValidStream() {
    auto w = MakeHeader();

    // OpEntryPoint GLCompute %1 "cs_main" %20
    {
        std::vector<uint32_t> name_words;
        AppendStringWords(name_words, "cs_main");
        const uint32_t count = uint32_t(3 + name_words.size() + 1);
        w.push_back(MakeOp(15, count));
        w.push_back(5u); // GLCompute
        w.push_back(1u);
        w.insert(w.end(), name_words.begin(), name_words.end());
        w.push_back(20u); // interface id after NUL-terminated string
    }

    // OpExecutionMode %1 LocalSize 8 4 1
    w.push_back(MakeOp(16, 6));
    w.push_back(1u);
    w.push_back(17u);
    w.push_back(8u);
    w.push_back(4u);
    w.push_back(1u);

    // Non-LocalSize OpExecutionMode with count == 3 (valid)
    w.push_back(MakeOp(16, 3));
    w.push_back(1u);
    w.push_back(7u); // OriginUpperLeft

    // Non-Binding OpDecorate with count == 3 (valid)
    w.push_back(MakeOp(71, 3));
    w.push_back(30u);
    w.push_back(2u); // Block

    // OpName %20 "r_input_color_1" (verifies "_1" suffix stripping)
    {
        std::vector<uint32_t> name_words;
        AppendStringWords(name_words, "r_input_color_1");
        w.push_back(MakeOp(5, uint32_t(2 + name_words.size())));
        w.push_back(20u);
        w.insert(w.end(), name_words.begin(), name_words.end());
    }
    // OpName %21 "s_linear"
    {
        std::vector<uint32_t> name_words;
        AppendStringWords(name_words, "s_linear");
        w.push_back(MakeOp(5, uint32_t(2 + name_words.size())));
        w.push_back(21u);
        w.insert(w.end(), name_words.begin(), name_words.end());
    }
    // OpName %22 "ScratchBuffer"
    {
        std::vector<uint32_t> name_words;
        AppendStringWords(name_words, "ScratchBuffer");
        w.push_back(MakeOp(5, uint32_t(2 + name_words.size())));
        w.push_back(22u);
        w.insert(w.end(), name_words.begin(), name_words.end());
    }

    // OpDecorate Binding
    w.push_back(MakeOp(71, 4));
    w.push_back(20u);
    w.push_back(33u);
    w.push_back(0u);

    w.push_back(MakeOp(71, 4));
    w.push_back(21u);
    w.push_back(33u);
    w.push_back(1u);

    w.push_back(MakeOp(71, 4));
    w.push_back(22u);
    w.push_back(33u);
    w.push_back(2u);

    // OpTypeImage %10 (sampled 2D image, count == 8)
    w.push_back(MakeOp(25, 8));
    w.push_back(10u); // result
    w.push_back(2u);  // sampled type
    w.push_back(1u);  // Dim2D
    w.push_back(0u);  // depth
    w.push_back(0u);  // arrayed
    w.push_back(0u);  // ms
    w.push_back(1u);  // sampled (1 = sampled image)

    // OpTypeSampler %11
    w.push_back(MakeOp(26, 2));
    w.push_back(11u);

    // OpTypeStruct %12
    w.push_back(MakeOp(30, 2));
    w.push_back(12u);

    // OpTypePointer %15 UniformConstant %10
    w.push_back(MakeOp(32, 4));
    w.push_back(15u);
    w.push_back(0u);
    w.push_back(10u);

    // OpTypePointer %16 UniformConstant %11
    w.push_back(MakeOp(32, 4));
    w.push_back(16u);
    w.push_back(0u);
    w.push_back(11u);

    // OpTypePointer %17 StorageBuffer %12
    w.push_back(MakeOp(32, 4));
    w.push_back(17u);
    w.push_back(12u);
    w.push_back(12u);

    // OpVariable %15 %20 UniformConstant
    w.push_back(MakeOp(59, 4));
    w.push_back(15u);
    w.push_back(20u);
    w.push_back(0u);

    // OpVariable %16 %21 UniformConstant
    w.push_back(MakeOp(59, 4));
    w.push_back(16u);
    w.push_back(21u);
    w.push_back(0u);

    // OpVariable %17 %22 StorageBuffer
    w.push_back(MakeOp(59, 4));
    w.push_back(17u);
    w.push_back(22u);
    w.push_back(12u);

    Fsr411::Reflection refl;
    std::string error;
    assert(Fsr411::Reflect(w, refl, error));
    assert(error.empty());
    assert(refl.entry == "cs_main");
    assert(refl.local_size[0] == 8u && refl.local_size[1] == 4u && refl.local_size[2] == 1u);
    assert(refl.bindings.size() == 3);
    assert(refl.bindings[0].binding == 0u);
    assert(refl.bindings[0].type == VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE);
    assert(refl.bindings[0].name == "r_input_color");
    assert(refl.bindings[1].binding == 1u);
    assert(refl.bindings[1].type == VK_DESCRIPTOR_TYPE_SAMPLER);
    assert(refl.bindings[1].name == "s_linear");
    assert(refl.bindings[2].binding == 2u);
    assert(refl.bindings[2].type == VK_DESCRIPTOR_TYPE_STORAGE_BUFFER);
    assert(refl.bindings[2].name == "ScratchBuffer");
}

void TestReadFile() {
    namespace fs = std::filesystem;
    const fs::path base = fs::temp_directory_path() / "wave8_fsr411_readfile_test";
    std::error_code ec;
    fs::remove_all(base, ec);
    fs::create_directories(base, ec);
    assert(!ec);

    // 1. Missing file clears destination and returns false.
    {
        std::vector<uint8_t> data = {1, 2, 3};
        assert(!Fsr411::ReadFile((base / "does_not_exist.bin").string(), data));
        assert(data.empty());
    }

    // 2. Directory path returns false cleanly (no SIZE_MAX resize / bad_alloc).
    {
        std::vector<uint8_t> data = {4, 5, 6};
        assert(!Fsr411::ReadFile(base.string(), data));
        assert(data.empty());
    }

    // 3. Empty regular file returns true with empty vector.
    const fs::path empty_file = base / "empty.bin";
    {
        std::ofstream out(empty_file, std::ios::binary);
        assert(out.good());
    }
    {
        std::vector<uint8_t> data = {7, 8};
        assert(Fsr411::ReadFile(empty_file.string(), data));
        assert(data.empty());
    }

    // 4. Regular binary file returns exact bytes.
    const fs::path valid_file = base / "valid.bin";
    const std::vector<uint8_t> expected = {0x03, 0x02, 0x23, 0x07, 0x00, 0xff, 0x42};
    {
        std::ofstream out(valid_file, std::ios::binary);
        out.write(reinterpret_cast<const char*>(expected.data()),
                  static_cast<std::streamsize>(expected.size()));
        assert(out.good());
    }
    {
        std::vector<uint8_t> data;
        assert(Fsr411::ReadFile(valid_file.string(), data));
        assert(data == expected);
    }

#ifndef _WIN32
    // 5. Unreadable file returns false cleanly (skip when running as root).
    if (geteuid() != 0) {
        const fs::path unreadable = base / "unreadable.bin";
        {
            std::ofstream out(unreadable, std::ios::binary);
            out << "secret";
        }
        assert(chmod(unreadable.c_str(), 0) == 0);
        std::vector<uint8_t> data = {9, 9};
        assert(!Fsr411::ReadFile(unreadable.string(), data));
        assert(data.empty());
        (void)chmod(unreadable.c_str(), 0600);
    }
#endif

    fs::remove_all(base, ec);
}

} // namespace

int main() {
    TestReflectHeaderAndWordCount();
    TestReflectTruncatedOpcodes();
    TestReflectValidStream();
    TestReadFile();
    std::printf("fsr411-safety-test: all checks passed\n");
    return 0;
}
