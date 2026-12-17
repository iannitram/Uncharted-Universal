// Teaching guide — What it does: Verifies NV12 linesize padding copy (#775) and Videodec2 unsigned size underflow guards (#776).
// How it fits: Called by gpu/CMakeLists.txt and build.sh; coordinates with video_utils.h, videodec2.h, videodec2_recovery.h.
// What to read next: gpu/shadps4/core/libraries/videodec/video_utils.h and videodec2_recovery.h.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal Contributors
// SPDX-License-Identifier: GPL-2.0-only

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <vector>

#include "core/libraries/videodec/video_utils.h"
#include "core/libraries/videodec/videodec2.h"
#include "core/libraries/videodec/videodec2_recovery.h"

namespace {

void TestCopyNV12PaddedLinesizeWhenWidthEqualsPitch() {
    using Libraries::Videodec::CopyNV12Planes;

    // src.width == dst_pitch (64), but FFmpeg linesize has 32 bytes of row padding (96).
    constexpr int kWidth = 64;
    constexpr int kHeight = 16;
    constexpr int kLumaStride = 96;
    constexpr int kChromaStride = 96;
    constexpr u8 kPoisonLuma = 0xEE;
    constexpr u8 kPoisonChroma = 0xDD;

    std::vector<u8> luma_src(static_cast<std::size_t>(kLumaStride) * kHeight, kPoisonLuma);
    std::vector<u8> chroma_src(static_cast<std::size_t>(kChromaStride) * (kHeight / 2),
                               kPoisonChroma);

    for (int y = 0; y < kHeight; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            luma_src[static_cast<std::size_t>(y) * kLumaStride + x] =
                static_cast<u8>((y * 7 + x) & 0x7F);
        }
    }
    for (int y = 0; y < kHeight / 2; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            chroma_src[static_cast<std::size_t>(y) * kChromaStride + x] =
                static_cast<u8>(0x80 | ((y * 5 + x) & 0x3F));
        }
    }

    std::vector<u8> dst(static_cast<std::size_t>(kWidth) * kHeight * 3 / 2, 0xAA);
    const bool ok = CopyNV12Planes(dst.data(), dst.size(), luma_src.data(), kLumaStride,
                                   chroma_src.data(), kChromaStride, kWidth, kHeight, 16, 64);
    assert(ok);

    // Every luma row must match src without any kPoisonLuma bytes leaking in.
    for (int y = 0; y < kHeight; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            const u8 expected = static_cast<u8>((y * 7 + x) & 0x7F);
            const u8 actual = dst[static_cast<std::size_t>(y) * kWidth + x];
            assert(actual == expected);
            assert(actual != kPoisonLuma);
        }
    }

    // Every chroma row must match src without any kPoisonChroma bytes leaking in.
    const std::size_t chroma_offset = static_cast<std::size_t>(kWidth) * kHeight;
    for (int y = 0; y < kHeight / 2; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            const u8 expected = static_cast<u8>(0x80 | ((y * 5 + x) & 0x3F));
            const u8 actual = dst[chroma_offset + static_cast<std::size_t>(y) * kWidth + x];
            assert(actual == expected);
            assert(actual != kPoisonChroma);
        }
    }
}

void TestCopyNV12ChromaOnlyPadding() {
    using Libraries::Videodec::CopyNV12Planes;

    // Luma linesize matches dst_pitch, but chroma linesize is padded: must still copy row-by-row.
    constexpr int kWidth = 64;
    constexpr int kHeight = 16;
    constexpr int kLumaStride = 64;
    constexpr int kChromaStride = 128;

    std::vector<u8> luma_src(static_cast<std::size_t>(kLumaStride) * kHeight, 0x11);
    std::vector<u8> chroma_src(static_cast<std::size_t>(kChromaStride) * (kHeight / 2), 0xFF);
    for (int y = 0; y < kHeight / 2; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            chroma_src[static_cast<std::size_t>(y) * kChromaStride + x] =
                static_cast<u8>(0x20 + y);
        }
    }

    std::vector<u8> dst(static_cast<std::size_t>(kWidth) * kHeight * 3 / 2, 0);
    const bool ok = CopyNV12Planes(dst.data(), dst.size(), luma_src.data(), kLumaStride,
                                   chroma_src.data(), kChromaStride, kWidth, kHeight, 16, 64);
    assert(ok);

    const std::size_t chroma_offset = static_cast<std::size_t>(kWidth) * kHeight;
    for (int y = 0; y < kHeight / 2; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            assert(dst[chroma_offset + static_cast<std::size_t>(y) * kWidth + x] ==
                   static_cast<u8>(0x20 + y));
        }
    }
}

void TestCopyNV12FlatFastPath() {
    using Libraries::Videodec::CopyNV12Planes;

    constexpr int kWidth = 64;
    constexpr int kHeight = 16;
    std::vector<u8> luma_src(static_cast<std::size_t>(kWidth) * kHeight);
    std::vector<u8> chroma_src(static_cast<std::size_t>(kWidth) * (kHeight / 2));

    for (std::size_t i = 0; i < luma_src.size(); ++i) {
        luma_src[i] = static_cast<u8>(i & 0xFF);
    }
    for (std::size_t i = 0; i < chroma_src.size(); ++i) {
        chroma_src[i] = static_cast<u8>((i * 3 + 17) & 0xFF);
    }

    std::vector<u8> dst(luma_src.size() + chroma_src.size(), 0);
    const bool ok = CopyNV12Planes(dst.data(), dst.size(), luma_src.data(), kWidth,
                                   chroma_src.data(), kWidth, kWidth, kHeight, 16, 64);
    assert(ok);

    for (std::size_t i = 0; i < luma_src.size(); ++i) {
        assert(dst[i] == luma_src[i]);
    }
    for (std::size_t i = 0; i < chroma_src.size(); ++i) {
        assert(dst[luma_src.size() + i] == chroma_src[i]);
    }
}

void TestCopyNV12VerticalExtensionAndEdgeHeights() {
    using Libraries::Videodec::CopyNV12Planes;

    // 1. Vertical crop extension with padded linesize (height 6 -> aligned 16).
    {
        constexpr int kWidth = 64;
        constexpr int kHeight = 6;
        constexpr int kAlignedHeight = 16;
        constexpr int kStride = 96;

        std::vector<u8> luma_src(static_cast<std::size_t>(kStride) * kHeight, 0xEE);
        std::vector<u8> chroma_src(static_cast<std::size_t>(kStride) * (kHeight / 2), 0xDD);
        for (int y = 0; y < kHeight; ++y) {
            for (int x = 0; x < kWidth; ++x) {
                luma_src[static_cast<std::size_t>(y) * kStride + x] = static_cast<u8>(10 + y);
            }
        }
        for (int y = 0; y < kHeight / 2; ++y) {
            for (int x = 0; x < kWidth; ++x) {
                chroma_src[static_cast<std::size_t>(y) * kStride + x] = static_cast<u8>(50 + y);
            }
        }

        std::vector<u8> dst(static_cast<std::size_t>(kWidth) * kAlignedHeight * 3 / 2, 0);
        const bool ok = CopyNV12Planes(dst.data(), dst.size(), luma_src.data(), kStride,
                                       chroma_src.data(), kStride, kWidth, kHeight, 16, 64);
        assert(ok);

        for (int y = kHeight; y < kAlignedHeight; ++y) {
            for (int x = 0; x < kWidth; ++x) {
                assert(dst[static_cast<std::size_t>(y) * kWidth + x] ==
                       static_cast<u8>(10 + kHeight - 1));
            }
        }
        const std::size_t chroma_offset = static_cast<std::size_t>(kWidth) * kAlignedHeight;
        for (int y = kHeight / 2; y < kAlignedHeight / 2; ++y) {
            for (int x = 0; x < kWidth; ++x) {
                assert(dst[chroma_offset + static_cast<std::size_t>(y) * kWidth + x] ==
                       static_cast<u8>(50 + (kHeight / 2) - 1));
            }
        }
    }

    // 2. src.height == 0 (and src.width == 0): safe no-op without underflow or null deref.
    {
        assert(CopyNV12Planes(nullptr, 0, nullptr, 64, nullptr, 64, 64, 0, 16, 64));
        assert(CopyNV12Planes(nullptr, 0, nullptr, 64, nullptr, 64, 0, 16, 16, 64));
        assert(CopyNV12Planes(nullptr, 0, nullptr, 64, nullptr, 64, 0, 0, 16, 64));
    }

    // 3. src.height == 1 (src_chroma_height == 0): must not underflow (src_chroma_height - 1).
    {
        constexpr int kWidth = 64;
        constexpr int kAlignedHeight = 16;
        std::vector<u8> luma_src(kWidth, 0x42);
        std::vector<u8> chroma_src(kWidth, 0x99);
        std::vector<u8> dst(static_cast<std::size_t>(kWidth) * kAlignedHeight * 3 / 2, 0);
        const bool ok = CopyNV12Planes(dst.data(), dst.size(), luma_src.data(), kWidth,
                                       chroma_src.data(), kWidth, kWidth, 1, 16, 64);
        assert(ok);
        for (int y = 0; y < kAlignedHeight; ++y) {
            assert(dst[static_cast<std::size_t>(y) * kWidth] == 0x42);
        }
    }

    // 4. Destination buffer too small: returns false instead of overflowing.
    {
        std::vector<u8> luma_src(64 * 16, 1);
        std::vector<u8> chroma_src(64 * 8, 2);
        std::vector<u8> tiny_dst(128, 0);
        assert(!CopyNV12Planes(tiny_dst.data(), tiny_dst.size(), luma_src.data(), 64,
                               chroma_src.data(), 64, 64, 16, 16, 64));
    }
}

void TestCopyNV12OverflowAndWrapGuards() {
    using Libraries::Videodec::CopyNV12Planes;

    u8 dummy_src[64] = {};
    u8 dummy_dst[1024] = {};

    // 1. u64 multiplication overflow regression:
    //    dst_pitch = 0xFFFFFFFF, dst_height = 0x55555556 => dst_pitch * dst_height * 3 would wrap u64.
    assert(!CopyNV12Planes(dummy_dst, sizeof(dummy_dst), dummy_src, 64, dummy_src, 64, 1, 1,
                           0x55555556u, 0xFFFFFFFFu));

    // 2. AlignUp<u32> wrap-around regression: dst_pitch < src_width or dst_height < src_height.
    //    INT_MAX = 0x7FFFFFFF; aligning to 0x80000001u wraps u32 to 0x00000000 < src_width.
    constexpr int kMaxInt = std::numeric_limits<int>::max();
    assert(!CopyNV12Planes(dummy_dst, sizeof(dummy_dst), dummy_src, kMaxInt, dummy_src, kMaxInt,
                           kMaxInt, 1, 16, 0x80000002u));
    assert(!CopyNV12Planes(dummy_dst, sizeof(dummy_dst), dummy_src, 64, dummy_src, 64, 1, kMaxInt,
                           0x80000002u, 64));
}

void TestCopyNV12NegativeAndUndersizedLinesize() {
    using Libraries::Videodec::CopyNV12Planes;

    // 1. Bottom-up negative linesize (FFmpeg vertical flip convention):
    //    luma_src / chroma_src point to the last row and step backwards by `stride`.
    {
        constexpr int kWidth = 64;
        constexpr int kHeight = 16;
        constexpr int kStride = 96;
        constexpr u8 kPoisonLuma = 0xEE;
        constexpr u8 kPoisonChroma = 0xDD;

        std::vector<u8> luma_buf(static_cast<std::size_t>(kStride) * kHeight, kPoisonLuma);
        std::vector<u8> chroma_buf(static_cast<std::size_t>(kStride) * (kHeight / 2),
                                   kPoisonChroma);

        // Logical row y lives at physical row (kHeight - 1 - y) in luma_buf.
        for (int y = 0; y < kHeight; ++y) {
            const int phys_row = kHeight - 1 - y;
            for (int x = 0; x < kWidth; ++x) {
                luma_buf[static_cast<std::size_t>(phys_row) * kStride + x] =
                    static_cast<u8>((y * 3 + x) & 0x7F);
            }
        }
        for (int y = 0; y < kHeight / 2; ++y) {
            const int phys_row = (kHeight / 2) - 1 - y;
            for (int x = 0; x < kWidth; ++x) {
                chroma_buf[static_cast<std::size_t>(phys_row) * kStride + x] =
                    static_cast<u8>(0x80 | ((y * 5 + x) & 0x3F));
            }
        }

        const u8* luma_last_row = luma_buf.data() + static_cast<std::size_t>(kHeight - 1) * kStride;
        const u8* chroma_last_row =
            chroma_buf.data() + static_cast<std::size_t>((kHeight / 2) - 1) * kStride;

        std::vector<u8> dst(static_cast<std::size_t>(kWidth) * kHeight * 3 / 2, 0xAA);
        const bool ok = CopyNV12Planes(dst.data(), dst.size(), luma_last_row, -kStride,
                                       chroma_last_row, -kStride, kWidth, kHeight, 16, 64);
        assert(ok);

        for (int y = 0; y < kHeight; ++y) {
            for (int x = 0; x < kWidth; ++x) {
                const u8 expected = static_cast<u8>((y * 3 + x) & 0x7F);
                assert(dst[static_cast<std::size_t>(y) * kWidth + x] == expected);
            }
        }
        const std::size_t chroma_offset = static_cast<std::size_t>(kWidth) * kHeight;
        for (int y = 0; y < kHeight / 2; ++y) {
            for (int x = 0; x < kWidth; ++x) {
                const u8 expected = static_cast<u8>(0x80 | ((y * 5 + x) & 0x3F));
                assert(dst[chroma_offset + static_cast<std::size_t>(y) * kWidth + x] == expected);
            }
        }
    }

    // 2. Zero and undersized positive/negative linesizes must be rejected.
    {
        std::vector<u8> src(64 * 16, 1);
        std::vector<u8> dst(64 * 16 * 3 / 2, 0);
        assert(!CopyNV12Planes(dst.data(), dst.size(), src.data(), 0, src.data(), 64, 64, 16, 16,
                               64));
        assert(!CopyNV12Planes(dst.data(), dst.size(), src.data(), 64, src.data(), 0, 64, 16, 16,
                               64));
        assert(!CopyNV12Planes(dst.data(), dst.size(), src.data(), 63, src.data(), 64, 64, 16, 16,
                               64));
        assert(!CopyNV12Planes(dst.data(), dst.size(), src.data(), -63, src.data(), 64, 64, 16, 16,
                               64));
        assert(!CopyNV12Planes(dst.data(), dst.size(), src.data(), 64, src.data(), 63, 64, 16, 16,
                               64));
        assert(!CopyNV12Planes(dst.data(), dst.size(), src.data(), 64, src.data(), -63, 64, 16, 16,
                               64));
    }
}

void TestVideodec2PictureInfoSizeValidation() {
    using namespace Libraries::Videodec2;

    constexpr u64 kAvcMax = sizeof(OrbisVideodec2AvcPictureInfo);
    constexpr u64 kHevcMax = sizeof(OrbisVideodec2HevcPictureInfo);
    static_assert(kAvcMax == 0x78);
    static_assert(kHevcMax == 0xB8);

    // Sizes < sizeof(u64) would underflow `size - sizeof(u64)` and must be rejected.
    assert(!IsValidPictureInfoSize(0, kAvcMax));
    assert(!IsValidPictureInfoSize(1, kAvcMax));
    assert(!IsValidPictureInfoSize(sizeof(u64) - 1, kAvcMax));
    assert(!IsValidPictureInfoSize(0, kHevcMax));
    assert(!IsValidPictureInfoSize(sizeof(u64) - 1, kHevcMax));

    // Boundary and valid sizes.
    assert(IsValidPictureInfoSize(sizeof(u64), kAvcMax));
    assert(IsValidPictureInfoSize(sizeof(u64) + 1, kAvcMax));
    assert(IsValidPictureInfoSize(kAvcMax, kAvcMax));
    assert(IsValidPictureInfoSize(kAvcMax, kHevcMax));
    assert(IsValidPictureInfoSize(kHevcMax, kHevcMax));

    // Sizes > max would over-read past the trailing picture info struct and must be rejected.
    assert(!IsValidPictureInfoSize(kAvcMax + 1, kAvcMax));
    assert(!IsValidPictureInfoSize(kHevcMax, kAvcMax));
    assert(!IsValidPictureInfoSize(kHevcMax + 1, kHevcMax));
    assert(!IsValidPictureInfoSize(std::numeric_limits<u64>::max(), kHevcMax));
}

void TestVideodec2FrameBufferSizeUnderflowGuard() {
    using namespace Libraries::Videodec2;

    constexpr u64 kAvcInfo = sizeof(OrbisVideodec2AvcPictureInfo);
    constexpr u64 kHevcInfo = sizeof(OrbisVideodec2HevcPictureInfo);

    u64 cap = 0xDEAD;
    // frame_buffer_size < info_size must be rejected instead of underflowing u64.
    assert(!ComputeFramePayloadCapacity(0, kAvcInfo, cap));
    assert(cap == 0);

    cap = 0xDEAD;
    assert(!ComputeFramePayloadCapacity(1, kAvcInfo, cap));
    assert(cap == 0);

    cap = 0xDEAD;
    assert(!ComputeFramePayloadCapacity(kAvcInfo - 1, kAvcInfo, cap));
    assert(cap == 0);

    cap = 0xDEAD;
    assert(!ComputeFramePayloadCapacity(kHevcInfo - 1, kHevcInfo, cap));
    assert(cap == 0);

    // Exact info_size leaves 0 payload bytes (no underflow).
    assert(ComputeFramePayloadCapacity(kAvcInfo, kAvcInfo, cap));
    assert(cap == 0);

    assert(ComputeFramePayloadCapacity(kHevcInfo, kHevcInfo, cap));
    assert(cap == 0);

    // Normal buffer sizes return exact remaining payload capacity.
    assert(ComputeFramePayloadCapacity(kAvcInfo + 4096, kAvcInfo, cap));
    assert(cap == 4096);

    assert(ComputeFramePayloadCapacity(kHevcInfo + 1920 * 1088 * 3 / 2, kHevcInfo, cap));
    assert(cap == 1920 * 1088 * 3 / 2);
}

} // namespace

int main() {
    TestCopyNV12PaddedLinesizeWhenWidthEqualsPitch();
    TestCopyNV12ChromaOnlyPadding();
    TestCopyNV12FlatFastPath();
    TestCopyNV12VerticalExtensionAndEdgeHeights();
    TestCopyNV12OverflowAndWrapGuards();
    TestCopyNV12NegativeAndUndersizedLinesize();
    TestVideodec2PictureInfoSizeValidation();
    TestVideodec2FrameBufferSizeUnderflowGuard();
    std::puts("videodec bounds tests passed");
    return 0;
}
