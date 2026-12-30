// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit/integration test suite in `tests/test_movie_scaling.cpp` verifying `tests` contracts.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with bbport_movie.h, core/libraries/videodec/video_utils.h.
// What to read next: docs/code-map.md and build.sh.
#include "bbport_movie.h"
#include "bbport_render_size.h"
#include "portable.h"
#if __has_include(<libavcodec/avcodec.h>) && __has_include(<fmt/ranges.h>) && \
    __has_include("core/libraries/videodec/videodec2_impl.h")
#define BB_MOVIE_TEST_HAVE_FFMPEG 1
#include "core/libraries/videodec/video_utils.h"
#include "core/libraries/videodec/videodec2_impl.h"
#include "video_core/texture_cache/tile.h"
#else
#define BB_MOVIE_TEST_HAVE_FFMPEG 0
#include "../bbgpu.h"
#endif

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <system_error>
#include <tuple>
#include <vector>

#if !BB_MOVIE_TEST_HAVE_FFMPEG
extern "C" BbRenderSize bbgpu_auto_render_size(void) {
    return {0, 0};
}

namespace VideoCore {
constexpr std::tuple<std::uint32_t, std::uint32_t, std::size_t> ImageSizeLinearAligned(
    std::uint32_t pitch, std::uint32_t height, std::uint32_t bpp, std::uint32_t num_samples) {
    const auto pitch_align = std::max(8u, 64u / ((bpp + 7) / 8));
    auto pitch_aligned = (pitch + pitch_align - 1) & ~(pitch_align - 1);
    const auto height_aligned = height;
    std::size_t log_sz = static_cast<std::size_t>(pitch_aligned) * height_aligned * num_samples;
    const auto slice_align = std::max(64u, 256u / ((bpp + 7) / 8));
    while (log_sz % slice_align) {
        pitch_aligned += pitch_align;
        log_sz = static_cast<std::size_t>(pitch_aligned) * height_aligned * num_samples;
    }
    return {pitch_aligned, height_aligned, (log_sz * bpp + 7) / 8};
}
} // namespace VideoCore
#endif

namespace {

constexpr std::uint32_t Align16(std::uint32_t v) {
    return (v + 15) & ~15u;
}

constexpr std::uint32_t Align64(std::uint32_t v) {
    return (v + 63) & ~63u;
}

#if BB_MOVIE_TEST_HAVE_FFMPEG
void TestDecoder1620pNativePath() {
    // Verify CopyNV12Data layout matches Remap native layout.
    AVFrame* src = av_frame_alloc();
    assert(src != nullptr);
    src->format = AV_PIX_FMT_NV12;
    src->width = 1920;
    src->height = 1080;
    assert(av_frame_get_buffer(src, 0) >= 0);
    for (int y = 0; y < src->height; ++y) {
        std::memset(src->data[0] + static_cast<size_t>(y) * src->linesize[0], 110, 1920);
        if (y < src->height / 2) {
            u8* uv = src->data[1] + static_cast<size_t>(y) * src->linesize[1];
            for (int x = 0; x < 960; ++x) {
                uv[x * 2] = 64;
                uv[x * 2 + 1] = 192;
            }
        }
    }
    std::vector<u8> direct_buf(4ull << 20, 0);
    Libraries::Videodec::CopyNV12Data(direct_buf.data(), direct_buf.size(), *src, 16);
    assert(direct_buf[0] == 110);
    assert(direct_buf[1920ull * 1088ull] == 64);
    assert(direct_buf[1920ull * 1088ull + 1] == 192);
    av_frame_free(&src);

    // If FFmpeg has an H.264 encoder available, encode a 1920x1080 YUV420P frame and run it
    // through VdecDecoder at BB_MOVIE_SIZE=2880x1620. This exercises multi-threaded H.264 decode,
    // YUV420P->NV12 conversion, and confirms 16:9 1620p skips CPU scaling / ScratchFrame
    // (runtime_map_guest_memory in test_gpu_runtime_stubs.cpp aborts if called).
    const AVCodec* enc_codec = avcodec_find_encoder(AV_CODEC_ID_H264);
    if (!enc_codec) {
        return;
    }
    AVCodecContext* enc = avcodec_alloc_context3(enc_codec);
    assert(enc != nullptr);
    enc->width = 1920;
    enc->height = 1080;
    enc->time_base = {1, 60};
    enc->framerate = {60, 1};
    enc->pix_fmt = AV_PIX_FMT_YUV420P;
    enc->gop_size = 1;
    enc->max_b_frames = 0;
    if (avcodec_open2(enc, enc_codec, nullptr) < 0) {
        avcodec_free_context(&enc);
        return;
    }

    AVFrame* yuv = av_frame_alloc();
    assert(yuv != nullptr);
    yuv->format = AV_PIX_FMT_YUV420P;
    yuv->width = 1920;
    yuv->height = 1080;
    yuv->pts = 0;
    assert(av_frame_get_buffer(yuv, 0) >= 0);
    for (int y = 0; y < 1080; ++y) {
        std::memset(yuv->data[0] + static_cast<size_t>(y) * yuv->linesize[0], 100, 1920);
        if (y < 540) {
            std::memset(yuv->data[1] + static_cast<size_t>(y) * yuv->linesize[1], 64, 960);
            std::memset(yuv->data[2] + static_cast<size_t>(y) * yuv->linesize[2], 192, 960);
        }
    }

    assert(avcodec_send_frame(enc, yuv) >= 0);
    assert(avcodec_send_frame(enc, nullptr) >= 0);
    AVPacket* pkt = av_packet_alloc();
    assert(pkt != nullptr);
    assert(avcodec_receive_packet(enc, pkt) >= 0);
    assert(pkt->size > 0);

    Libraries::Videodec2::OrbisVideodec2DecoderConfigInfo cfg{};
    cfg.this_size = sizeof(cfg);
    cfg.codec_type = Libraries::Videodec2::OrbisVideodec2CodecType::Avc;
    cfg.max_frame_width = 1920;
    cfg.max_frame_height = 1080;
    Libraries::Videodec2::OrbisVideodec2DecoderMemoryInfo mem{};
    mem.this_size = sizeof(mem);
    Libraries::Videodec2::VdecDecoder decoder(cfg, mem);

    std::vector<u8> guest_fb(4ull << 20, 0);
    Libraries::Videodec2::OrbisVideodec2InputData in{};
    in.this_size = sizeof(in);
    in.au_data = pkt->data;
    in.au_size = static_cast<u64>(pkt->size);
    Libraries::Videodec2::OrbisVideodec2FrameBuffer fb{};
    fb.this_size = sizeof(fb);
    fb.frame_buffer = guest_fb.data();
    fb.frame_buffer_size = guest_fb.size();
    Libraries::Videodec2::OrbisVideodec2OutputInfo out{};
    out.this_size = sizeof(out);

    assert(decoder.Decode(in, fb, out) == 0);
    if (!out.is_valid) {
        assert(decoder.Flush(fb, out) == 0);
    }
    assert(out.is_valid);
    assert(fb.is_accepted);
    assert(out.frame_width == 1920);
    assert(out.frame_pitch == 1920);
    assert(out.frame_height == 1088);

    // Check decoded Y and interleaved NV12 UV values (tolerant of lossy H.264 quantization).
    const u8 y_sample = guest_fb[1920 * 540 + 960];
    const u8 u_sample = guest_fb[1920ull * 1088ull + 1920 * 270 + 960];
    const u8 v_sample = guest_fb[1920ull * 1088ull + 1920 * 270 + 961];
    assert(y_sample >= 90 && y_sample <= 110);
    assert(u_sample >= 54 && u_sample <= 74);
    assert(v_sample >= 182 && v_sample <= 202);

    // Verify BbMovie::Remap maps 2880x1620 / 1440x810 T# descriptors to this native buffer.
    const std::uint64_t fb_addr = reinterpret_cast<std::uint64_t>(guest_fb.data());
    std::uint64_t luma_addr = fb_addr;
    std::uint32_t lw = 2880, lh = 1620, lp = 2880;
    assert(BbMovie::Remap(luma_addr, lw, lh, lp, 8));
    assert(luma_addr == fb_addr && lw == 1920 && lh == 1080 && lp == 1920);

    const std::uint64_t player_chroma_offset = std::uint32_t(2880u * Align64(1620u)) & ~63u;
    std::uint64_t chroma_addr = fb_addr + player_chroma_offset;
    std::uint32_t cw = 1440, ch = 810, cp = 1440;
    assert(BbMovie::Remap(chroma_addr, cw, ch, cp, 16));
    assert(chroma_addr == fb_addr + 1920ull * 1088ull && cw == 960 && ch == 540 && cp == 960);

    av_packet_free(&pkt);
    av_frame_free(&yuv);
    avcodec_free_context(&enc);
}
#endif

void TestRenderSizeParsing() {
    std::uint32_t w = 0;
    std::uint32_t h = 0;

    // Valid MovieBounds cases (64x64..=7680x4320), separators, and surrounding ASCII whitespace.
    assert(BbRenderSizeParse::ParseResolution("64x64", BbRenderSizeParse::ParseMode::MovieBounds, w, h));
    assert(w == 64 && h == 64);
    assert(BbRenderSizeParse::ParseResolution("7680x4320", BbRenderSizeParse::ParseMode::MovieBounds, w, h));
    assert(w == 7680 && h == 4320);
    assert(BbRenderSizeParse::ParseResolution("2880X1620", BbRenderSizeParse::ParseMode::MovieBounds, w, h));
    assert(w == 2880 && h == 1620);
    assert(BbRenderSizeParse::ParseResolution("1920\xC3\x97" "1080", BbRenderSizeParse::ParseMode::MovieBounds, w, h));
    assert(w == 1920 && h == 1080);
    assert(BbRenderSizeParse::ParseResolution(" 2560 x 1440 ", BbRenderSizeParse::ParseMode::MovieBounds, w, h));
    assert(w == 2560 && h == 1440);

    // Invalid MovieBounds cases: bounds, trailing junk, extra separator, negative, 32-bit overflow.
    const char* const invalid_movie[] = {
        "63x64", "64x63", "7681x4320", "7680x4321",
        "2560x1440junk", "1920x1080x60", "-1920x1080",
        "4294969216x1080", "", "1920", "1920x", "x1080",
    };
    for (const char* input : invalid_movie) {
        w = 0xDEADu;
        h = 0xBEEFu;
        assert(!BbRenderSizeParse::ParseResolution(input, BbRenderSizeParse::ParseMode::MovieBounds, w, h));
        assert(w == 0xDEADu && h == 0xBEEFu);
    }

    // Valid RenderBounds cases (640x360..=7680x4320).
    assert(BbRenderSizeParse::ParseResolution("640x360", BbRenderSizeParse::ParseMode::RenderBounds, w, h));
    assert(w == 640 && h == 360);
    assert(BbRenderSizeParse::ParseResolution("7680x4320", BbRenderSizeParse::ParseMode::RenderBounds, w, h));
    assert(w == 7680 && h == 4320);
    assert(BbRenderSizeParse::ParseResolution("2560X1440", BbRenderSizeParse::ParseMode::RenderBounds, w, h));
    assert(w == 2560 && h == 1440);
    assert(BbRenderSizeParse::ParseResolution("1920\xC3\x97" "1080", BbRenderSizeParse::ParseMode::RenderBounds, w, h));
    assert(w == 1920 && h == 1080);
    assert(BbRenderSizeParse::ParseResolution(" 2560 x 1440 ", BbRenderSizeParse::ParseMode::RenderBounds, w, h));
    assert(w == 2560 && h == 1440);

    // Invalid RenderBounds cases: below 640x360, above 8K, junk, extra separator, negative, overflow.
    const char* const invalid_render[] = {
        "639x360", "640x359", "64x64", "7681x4320", "7680x4321",
        "2560x1440junk", "1920x1080x60", "-1920x1080",
        "4294969216x1080", "", "1920x1080x",
    };
    for (const char* input : invalid_render) {
        w = 0xDEADu;
        h = 0xBEEFu;
        assert(!BbRenderSizeParse::ParseResolution(input, BbRenderSizeParse::ParseMode::RenderBounds, w, h));
        assert(w == 0xDEADu && h == 0xBEEFu);
    }
}

void TestStereoMovieHelpers() {
    using BbMovie::MovieStereoMode;

    // 1. MovieStereoFromSetting mapping (Off=0, Passthrough=1, Half-SBS=2, Top-Bottom=3,
    //    Anaglyph=4, Full-SBS=5, XrealAuto=6, unknown/negative).
    static_assert(BbMovie::MovieStereoFromSetting(0) == MovieStereoMode::Mono2D);
    static_assert(BbMovie::MovieStereoFromSetting(1) == MovieStereoMode::Mono2D);
    static_assert(BbMovie::MovieStereoFromSetting(2) == MovieStereoMode::HalfSbs);
    static_assert(BbMovie::MovieStereoFromSetting(3) == MovieStereoMode::Mono2D);
    static_assert(BbMovie::MovieStereoFromSetting(4) == MovieStereoMode::Mono2D);
    static_assert(BbMovie::MovieStereoFromSetting(5) == MovieStereoMode::FullSbs);
    static_assert(BbMovie::MovieStereoFromSetting(6) == MovieStereoMode::Mono2D);
    static_assert(BbMovie::MovieStereoFromSetting(-1) == MovieStereoMode::Mono2D);
    static_assert(BbMovie::MovieStereoFromSetting(99) == MovieStereoMode::Mono2D);
    assert(std::strcmp(BbMovie::MovieStereoModeName(MovieStereoMode::Mono2D), "2D") == 0);
    assert(std::strcmp(BbMovie::MovieStereoModeName(MovieStereoMode::HalfSbs), "Half SBS") == 0);
    assert(std::strcmp(BbMovie::MovieStereoModeName(MovieStereoMode::FullSbs), "Full SBS") == 0);

    // 2. Output geometry & NV12 even-per-eye alignment.
    constexpr auto kMono = BbMovie::ComputeMovieStereoOutput(1920, 1080, MovieStereoMode::Mono2D);
    static_assert(kMono.IsValid() && kMono.width == 1920u && kMono.height == 1080u &&
                  kMono.half_width == 1920u);
    constexpr auto kMonoOdd = BbMovie::ComputeMovieStereoOutput(1921, 1081, MovieStereoMode::Mono2D);
    static_assert(kMonoOdd.width == 1921u && kMonoOdd.height == 1081u && kMonoOdd.half_width == 1921u);

    constexpr auto kHalf = BbMovie::ComputeMovieStereoOutput(1920, 1080, MovieStereoMode::HalfSbs);
    static_assert(kHalf.IsValid() && kHalf.width == 1920u && kHalf.height == 1080u &&
                  kHalf.half_width == 960u);
    constexpr auto kHalfOdd = BbMovie::ComputeMovieStereoOutput(1922, 1081, MovieStereoMode::HalfSbs);
    static_assert(kHalfOdd.IsValid() && kHalfOdd.width == 1920u && kHalfOdd.height == 1080u &&
                  kHalfOdd.half_width == 960u);
    static_assert((kHalfOdd.half_width & 1u) == 0u);

    constexpr auto kFull = BbMovie::ComputeMovieStereoOutput(1920, 1080, MovieStereoMode::FullSbs);
    static_assert(kFull.IsValid() && kFull.width == 3840u && kFull.height == 1080u &&
                  kFull.half_width == 1920u);
    constexpr auto kFullClamped =
        BbMovie::ComputeMovieStereoOutput(1920, 1080, MovieStereoMode::FullSbs, 2560u);
    static_assert(kFullClamped.IsValid() && kFullClamped.width == 2560u &&
                  kFullClamped.height == 1080u && kFullClamped.half_width == 1280u);
    constexpr auto kFullOddClamp =
        BbMovie::ComputeMovieStereoOutput(1920, 1080, MovieStereoMode::FullSbs, 2563u);
    static_assert(kFullOddClamp.IsValid() && kFullOddClamp.width == 2560u &&
                  kFullOddClamp.half_width == 1280u);
    static_assert(!BbMovie::ComputeMovieStereoOutput(0, 1080, MovieStereoMode::HalfSbs).IsValid());
    static_assert(!BbMovie::ComputeMovieStereoOutput(1920, 0, MovieStereoMode::FullSbs).IsValid());
    static_assert(!BbMovie::ComputeMovieStereoOutput(3, 1080, MovieStereoMode::HalfSbs).IsValid());
    static_assert(!BbMovie::ComputeMovieStereoOutput(1920, 1080, MovieStereoMode::FullSbs, 3u).IsValid());
    static_assert(BbMovie::ComputeMovieStereoOutput(0xFFFFFFFFu, 1080, MovieStereoMode::FullSbs)
                      .IsValid());

    // 3. Depth & override string parsing.
    assert(std::fabs(BbMovie::ParseMovieStereoDepth(nullptr) - BbMovie::kDefaultMovieStereoDepth) <
           1e-6f);
    assert(std::fabs(BbMovie::ParseMovieStereoDepth("") - BbMovie::kDefaultMovieStereoDepth) < 1e-6f);
    assert(std::fabs(BbMovie::ParseMovieStereoDepth("bogus") - BbMovie::kDefaultMovieStereoDepth) <
           1e-6f);
    assert(std::fabs(BbMovie::ParseMovieStereoDepth("0.015junk") -
                     BbMovie::kDefaultMovieStereoDepth) < 1e-6f);
    assert(std::fabs(BbMovie::ParseMovieStereoDepth("0.02") - 0.02f) < 1e-6f);
    assert(std::fabs(BbMovie::ParseMovieStereoDepth("0.9") - 0.05f) < 1e-6f);
    assert(std::fabs(BbMovie::ParseMovieStereoDepth("-0.1") - 0.0f) < 1e-6f);

    MovieStereoMode parsed = MovieStereoMode::Mono2D;
    assert(BbMovie::ParseMovieStereoModeOverride("0", parsed) && parsed == MovieStereoMode::Mono2D);
    assert(BbMovie::ParseMovieStereoModeOverride(" 2D ", parsed) &&
           parsed == MovieStereoMode::Mono2D);
    assert(BbMovie::ParseMovieStereoModeOverride("2", parsed) && parsed == MovieStereoMode::HalfSbs);
    assert(BbMovie::ParseMovieStereoModeOverride("Half-SBS", parsed) &&
           parsed == MovieStereoMode::HalfSbs);
    assert(BbMovie::ParseMovieStereoModeOverride("5", parsed) && parsed == MovieStereoMode::FullSbs);
    assert(BbMovie::ParseMovieStereoModeOverride("FULL_SBS", parsed) &&
           parsed == MovieStereoMode::FullSbs);
    assert(!BbMovie::ParseMovieStereoModeOverride("", parsed));
    assert(!BbMovie::ParseMovieStereoModeOverride(nullptr, parsed));
    assert(!BbMovie::ParseMovieStereoModeOverride("anaglyph", parsed));

    // 4. Real-time NV12 2D -> 3D SBS conversion checks.
    constexpr std::uint32_t kSrcW = 160u;
    constexpr std::uint32_t kSrcH = 80u;
    constexpr int kSrcYStride = 192; // Padded stride verifies no out-of-bounds/stride mismatch.
    constexpr int kSrcUvStride = 192;
    std::vector<std::uint8_t> src_y(static_cast<std::size_t>(kSrcYStride) * kSrcH, 60u);
    std::vector<std::uint8_t> src_uv(static_cast<std::size_t>(kSrcUvStride) * (kSrcH / 2u), 128u);
    // Bright vertical foreground bar with distinct chroma on a non-black mid-gray background
    // so both parallax direction and zero-black-border edge clamping are verified strictly.
    for (std::uint32_t y = 0; y < kSrcH; ++y) {
        std::uint8_t* row = src_y.data() + static_cast<std::size_t>(y) * kSrcYStride;
        for (std::uint32_t x = 0; x < kSrcW; ++x) {
            const bool in_bar = (x >= 72u && x < 88u);
            row[x] = in_bar ? 235u : 60u;
        }
    }
    for (std::uint32_t cy = 0; cy < kSrcH / 2u; ++cy) {
        std::uint8_t* row = src_uv.data() + static_cast<std::size_t>(cy) * kSrcUvStride;
        for (std::uint32_t cx = 0; cx < kSrcW / 2u; ++cx) {
            const bool in_bar = (cx >= 36u && cx < 44u);
            row[cx * 2u] = in_bar ? 64u : 128u;
            row[cx * 2u + 1u] = in_bar ? 200u : 128u;
        }
    }

    // Mono2D must preserve Y and UV bit-for-bit.
    std::vector<std::uint8_t> mono_y(static_cast<std::size_t>(kSrcW) * kSrcH, 0u);
    std::vector<std::uint8_t> mono_uv(static_cast<std::size_t>(kSrcW) * (kSrcH / 2u), 0u);
    assert(BbMovie::ConvertNv12ToSbs(src_y.data(), kSrcYStride, src_uv.data(), kSrcUvStride, kSrcW,
                                     kSrcH, mono_y.data(), static_cast<int>(kSrcW), mono_uv.data(),
                                     static_cast<int>(kSrcW), MovieStereoMode::Mono2D, 0.05f));
    for (std::uint32_t y = 0; y < kSrcH; ++y) {
        assert(std::memcmp(mono_y.data() + static_cast<std::size_t>(y) * kSrcW,
                           src_y.data() + static_cast<std::size_t>(y) * kSrcYStride, kSrcW) == 0);
    }
    for (std::uint32_t cy = 0; cy < kSrcH / 2u; ++cy) {
        assert(std::memcmp(mono_uv.data() + static_cast<std::size_t>(cy) * kSrcW,
                           src_uv.data() + static_cast<std::size_t>(cy) * kSrcUvStride,
                           kSrcW) == 0);
    }

    auto eye_luma_centroid = [](const std::uint8_t* plane, int stride, std::uint32_t x_off,
                                std::uint32_t eye_w, std::uint32_t y_row) -> double {
        double sum_w = 0.0;
        double sum_xw = 0.0;
        const std::uint8_t* row = plane + static_cast<std::size_t>(y_row) * stride + x_off;
        for (std::uint32_t x = 0; x < eye_w; ++x) {
            const double w = static_cast<double>(row[x]) - 60.0;
            if (w > 0.0) {
                sum_w += w;
                sum_xw += w * static_cast<double>(x);
            }
        }
        return sum_w > 0.0 ? (sum_xw / sum_w) : -1.0;
    };

    // Half-SBS: 160x80 -> left [0, 80), right [80, 160), distinct opposite parallax & no black edges.
    std::vector<std::uint8_t> hsbs_y(static_cast<std::size_t>(kSrcW) * kSrcH, 0u);
    std::vector<std::uint8_t> hsbs_uv(static_cast<std::size_t>(kSrcW) * (kSrcH / 2u), 0u);
    assert(BbMovie::ConvertNv12ToSbs(src_y.data(), kSrcYStride, src_uv.data(), kSrcUvStride, kSrcW,
                                     kSrcH, hsbs_y.data(), static_cast<int>(kSrcW), hsbs_uv.data(),
                                     static_cast<int>(kSrcW), MovieStereoMode::HalfSbs, 0.04f));
    const double hl_near = eye_luma_centroid(hsbs_y.data(), static_cast<int>(kSrcW), 0u, 80u, 70u);
    const double hr_near = eye_luma_centroid(hsbs_y.data(), static_cast<int>(kSrcW), 80u, 80u, 70u);
    assert(hl_near > 0.0 && hr_near > 0.0 && std::fabs(hl_near - hr_near) > 0.25);
    assert(hl_near > hr_near); // Orthoscopic crossed parallax: near foreground shifts right in left eye.
    for (std::uint32_t y = 0; y < kSrcH; ++y) {
        const std::uint8_t* row = hsbs_y.data() + static_cast<std::size_t>(y) * kSrcW;
        // Source min luma is 60; edge clamping must prevent any black (0 or 16) border strips.
        assert(row[0] >= 58u && row[79] >= 58u && row[80] >= 58u && row[159] >= 58u);
    }
    // Check chroma plane also exhibits left/right stereo difference on the foreground row.
    bool chroma_differs = false;
    const std::uint8_t* hsbs_uv_row = hsbs_uv.data() + static_cast<std::size_t>(35u) * kSrcW;
    for (std::uint32_t i = 0; i < 80u; ++i) {
        if (hsbs_uv_row[i] != hsbs_uv_row[80u + i]) {
            chroma_differs = true;
            break;
        }
    }
    assert(chroma_differs);

    // Zero depth produces identical left and right eyes.
    assert(BbMovie::ConvertNv12ToSbs(src_y.data(), kSrcYStride, src_uv.data(), kSrcUvStride, kSrcW,
                                     kSrcH, hsbs_y.data(), static_cast<int>(kSrcW), hsbs_uv.data(),
                                     static_cast<int>(kSrcW), MovieStereoMode::HalfSbs, 0.0f));
    for (std::uint32_t y = 0; y < kSrcH; ++y) {
        const std::uint8_t* row = hsbs_y.data() + static_cast<std::size_t>(y) * kSrcW;
        assert(std::memcmp(row, row + 80u, 80u) == 0);
    }

    // Full-SBS: 320x80 -> left [0, 160), right [160, 320), distinct parallax & no black edges.
    constexpr std::uint32_t kFullW = kSrcW * 2u;
    std::vector<std::uint8_t> fsbs_y(static_cast<std::size_t>(kFullW) * kSrcH, 0u);
    std::vector<std::uint8_t> fsbs_uv(static_cast<std::size_t>(kFullW) * (kSrcH / 2u), 0u);
    assert(BbMovie::ConvertNv12ToSbs(src_y.data(), kSrcYStride, src_uv.data(), kSrcUvStride, kSrcW,
                                     kSrcH, fsbs_y.data(), static_cast<int>(kFullW), fsbs_uv.data(),
                                     static_cast<int>(kFullW), MovieStereoMode::FullSbs, 0.04f));
    const double fl_near =
        eye_luma_centroid(fsbs_y.data(), static_cast<int>(kFullW), 0u, kSrcW, 70u);
    const double fr_near =
        eye_luma_centroid(fsbs_y.data(), static_cast<int>(kFullW), kSrcW, kSrcW, 70u);
    assert(fl_near > 0.0 && fr_near > 0.0 && std::fabs(fl_near - fr_near) > 0.5);
    assert(fl_near > fr_near);
    for (std::uint32_t y = 0; y < kSrcH; ++y) {
        const std::uint8_t* row = fsbs_y.data() + static_cast<std::size_t>(y) * kFullW;
        assert(row[0] >= 58u && row[kSrcW - 1u] >= 58u && row[kSrcW] >= 58u &&
               row[kFullW - 1u] >= 58u);
    }

    // Invalid inputs rejected cleanly.
    assert(!BbMovie::ConvertNv12ToSbs(nullptr, kSrcYStride, src_uv.data(), kSrcUvStride, kSrcW,
                                      kSrcH, fsbs_y.data(), static_cast<int>(kFullW),
                                      fsbs_uv.data(), static_cast<int>(kFullW),
                                      MovieStereoMode::FullSbs, 0.02f));
    assert(!BbMovie::ConvertNv12ToSbs(src_y.data(), kSrcYStride, src_uv.data(), kSrcUvStride, kSrcW,
                                      kSrcH, fsbs_y.data(), static_cast<int>(kSrcW),
                                      fsbs_uv.data(), static_cast<int>(kFullW),
                                      MovieStereoMode::FullSbs, 0.02f));
    assert(!BbMovie::ConvertNv12ToSbs(src_y.data(), 70000, src_uv.data(), 70000, 65536u, kSrcH,
                                      fsbs_y.data(), 140000, fsbs_uv.data(), 140000,
                                      MovieStereoMode::FullSbs, 0.02f));

    // Odd-width Mono2D copies full luma width and even-aligned UV pairs cleanly.
    std::vector<std::uint8_t> odd_y(161u * 81u, 77u);
    std::vector<std::uint8_t> odd_uv(160u * 40u, 140u);
    std::vector<std::uint8_t> odd_dst_y(161u * 81u, 0u);
    std::vector<std::uint8_t> odd_dst_uv(160u * 40u, 0u);
    assert(BbMovie::ConvertNv12ToSbs(odd_y.data(), 161, odd_uv.data(), 160, 161u, 81u,
                                     odd_dst_y.data(), 161, odd_dst_uv.data(), 160,
                                     MovieStereoMode::Mono2D, 0.0f));
    assert(odd_dst_y.back() == 77u && odd_dst_uv.back() == 140u);

    // Active stereo movie frame signal for Presenter eye-half cropping.
    assert(!BbMovie::IsStereoMovieFrameActive());
    BbMovie::NoteStereoMovieFrame(true);
    assert(BbMovie::IsStereoMovieFrameActive());
    BbMovie::NoteStereoMovieFrame(false);
    assert(!BbMovie::IsStereoMovieFrameActive());

    // 5. MovieStereoSwitcher live mid-movie transitions.
    BbMovie::MovieStereoSwitcher switcher;
    assert(!switcher.Update(0, 0, false));
    assert(switcher.active_mode == MovieStereoMode::Mono2D);
    assert(switcher.Update(5, 1, false));
    assert(switcher.active_mode == MovieStereoMode::FullSbs && switcher.last_generation == 1u);
    assert(!switcher.Update(5, 1, false));
    assert(switcher.Update(0, 2, false));
    assert(switcher.active_mode == MovieStereoMode::Mono2D && switcher.last_generation == 2u);
    assert(!switcher.Update(4, 3, false)); // Anaglyph maps to Mono2D: no spurious switch.
    assert(switcher.active_mode == MovieStereoMode::Mono2D && switcher.last_generation == 3u);
    assert(switcher.Update(2, 4, false));
    assert(switcher.active_mode == MovieStereoMode::HalfSbs && switcher.last_generation == 4u);
    assert(switcher.UpdateWithOverride("full-sbs", 0, 5, false));
    assert(switcher.active_mode == MovieStereoMode::FullSbs);
    assert(switcher.UpdateWithOverride("invalid", 0, 6, false));
    assert(switcher.active_mode == MovieStereoMode::Mono2D);

    // 6. Sidecar path resolution helper (pure path logic + temporary disk check, zero game data).
    assert(BbMovie::BuildStereoMovieSidecarPath("", MovieStereoMode::HalfSbs).empty());
    assert(BbMovie::BuildStereoMovieSidecarPath("/movies/intro.mp4", MovieStereoMode::Mono2D)
               .empty());
    assert(BbMovie::BuildStereoMovieSidecarPath("/movies/intro.mp4", MovieStereoMode::HalfSbs) ==
           "/movies/intro_sbs.mp4");
    assert(BbMovie::BuildStereoMovieSidecarPath("/movies/intro.mp4", MovieStereoMode::FullSbs) ==
           "/movies/intro_fullsbs.mp4");
    assert(BbMovie::BuildStereoMovieSidecarPath("C:\\movies\\cut.scene.mp4",
                                                MovieStereoMode::HalfSbs) ==
           "C:\\movies\\cut.scene_sbs.mp4");
    assert(BbMovie::BuildStereoMovieSidecarPath("/movies/dir.v1/intro", MovieStereoMode::HalfSbs) ==
           "/movies/dir.v1/intro_sbs");
    assert(BbMovie::BuildStereoMovieSidecarPath("/movies/intro_sbs.mp4",
                                                MovieStereoMode::HalfSbs) ==
           "/movies/intro_sbs.mp4");

    std::error_code ec;
    const std::filesystem::path tmp_dir =
        std::filesystem::temp_directory_path(ec) / "bb_movie_sidecar_test";
    if (!ec) {
        std::filesystem::remove_all(tmp_dir, ec);
        std::filesystem::create_directories(tmp_dir, ec);
        const std::filesystem::path base_movie = tmp_dir / "sample.mp4";
        const std::filesystem::path half_sidecar = tmp_dir / "sample_sbs.mp4";
        {
            std::ofstream ofs(half_sidecar);
            ofs << "x";
        }
        assert(BbMovie::ResolveStereoMovieSidecarPath(base_movie.string(),
                                                      MovieStereoMode::HalfSbs) ==
               half_sidecar.string());
        assert(BbMovie::ResolveStereoMovieSidecarPath(base_movie.string(),
                                                      MovieStereoMode::FullSbs)
                   .empty());
        assert(BbMovie::ResolveStereoMovieSidecarPath(base_movie.string(),
                                                      MovieStereoMode::Mono2D)
                   .empty());
        std::filesystem::remove_all(tmp_dir, ec);
    }
}

} // namespace

int main() {
    // 0. Canonical resolution parser tests (#952, #675).
    TestRenderSizeParsing();

    // Set BB_MOVIE_SIZE=2880x1620 before any BbMovie call caches Display().
    if (bb_test_setenv("BB_MOVIE_SIZE", "2880x1620") != 0) std::abort();

    std::uint32_t disp_w = 0, disp_h = 0;
    assert(BbMovie::DisplaySize(disp_w, disp_h));
    assert(disp_w == 2880 && disp_h == 1620);

    // 1. LinearAlignedPitch must match VideoCore::ImageSizeLinearAligned across standard 16:9,
    // ultrawide, 16:10, handheld, and non-multiple-of-4-height resolutions.
    struct ResCase {
        std::uint32_t w, h;
    };
    const ResCase cases[] = {
        {1920, 1080}, {2560, 1440}, {2880, 1620}, {3200, 1800}, {3840, 2160},
        {3440, 1440}, {2560, 1600}, {2266, 1488}, {2208, 1840}, {2092, 1080},
        {1920, 1082}, {1840, 1032},
    };
    for (const auto& c : cases) {
        const auto expected_y = std::get<0>(VideoCore::ImageSizeLinearAligned(c.w, c.h, 8, 1));
        const auto got_y = BbMovie::LinearAlignedPitch(c.w, c.h, 8);
        assert(got_y == expected_y);

        const auto expected_uv =
            std::get<0>(VideoCore::ImageSizeLinearAligned(c.w / 2, c.h / 2, 16, 1));
        const auto got_uv = BbMovie::LinearAlignedPitch(c.w / 2, c.h / 2, 16);
        assert(got_uv == expected_uv);
    }

    // 1620p specifically: 1440 * 810 % 128 == 64 != 0, so chroma texel pitch must pad to 1472
    // (2944 bytes), matching ScaledPitch()/ScaledChromaPitch().
    assert(BbMovie::ScaledPitch() == 2880);
    assert(BbMovie::ScaledRows() == 1664);
    assert(BbMovie::ScaledChromaPitch() == 1472 * 2);

    // #675: At 1840x1032 (from a 1835x1032 window), macroblock-aligned frame_width is 1840 while
    // 64-byte-aligned frame_pitch is 1856. FrameCropOffset must crop relative to coded frame_width
    // (0 right-crop), never frame_pitch (which falsely cropped 16 right-edge pixels).
    assert(Align16(1840) == 1840 && Align64(1840) == 1856);
    assert(BbMovie::MacroblockAlignedExtent(0) == 0);
    assert(BbMovie::MacroblockAlignedExtent(1920) == 1920);
    assert(BbMovie::MacroblockAlignedExtent(1080) == 1088);
    assert(BbMovie::MacroblockAlignedExtent(1835) == 1840);
    assert(BbMovie::MacroblockAlignedExtent(1032) == 1040);
    assert(BbMovie::MacroblockAlignedExtent(2560) == 2560);
    assert(BbMovie::MacroblockAlignedExtent(1440) == 1440);
    assert(BbMovie::MacroblockAlignedExtent(3440) == 3440);
    assert(BbMovie::MacroblockAlignedExtent(0xFFFFFFF0u) == 0xFFFFFFF0u);
    assert(BbMovie::MacroblockAlignedExtent(0xFFFFFFF8u) == 0xFFFFFFF0u);
    assert(BbMovie::MacroblockAlignedExtent(0xFFFFFFFFu) == 0xFFFFFFF0u);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(1840), 1840) == 0);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(1835), 1835) == 5);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(1032), 1032) == 8);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(1080), 1080) == 8);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(1366), 1366) == 10);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(2560), 2560) == 0);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(1440), 1440) == 0);
    assert(BbMovie::FrameCropOffset(BbMovie::MacroblockAlignedExtent(3440), 3440) == 0);
    assert(BbMovie::FrameCropOffset(0, 0) == 0);
    assert(BbMovie::ActiveUvSpan(0, 1920) == 0.0f);
    assert(BbMovie::ActiveUvSpan(1920, 0) == 0.0f);
    assert(BbMovie::ActiveUvSpan(1920, BbMovie::MacroblockAlignedExtent(1920)) == 1.0f);
    assert(std::fabs(BbMovie::ActiveUvSpan(1080, BbMovie::MacroblockAlignedExtent(1080)) -
                     (1080.0f / 1088.0f)) < 1e-6f);
    assert(std::fabs(BbMovie::ActiveUvSpan(1835, BbMovie::MacroblockAlignedExtent(1835)) -
                     (1835.0f / 1840.0f)) < 1e-6f);
    assert(std::fabs(BbMovie::ActiveUvSpan(1032, BbMovie::MacroblockAlignedExtent(1032)) -
                     (1032.0f / 1040.0f)) < 1e-6f);
    assert(BbMovie::ActiveUvSpan(2560, BbMovie::MacroblockAlignedExtent(2560)) == 1.0f);
    assert(BbMovie::ActiveUvSpan(1440, BbMovie::MacroblockAlignedExtent(1440)) == 1.0f);
    assert(BbMovie::ActiveUvSpan(3440, BbMovie::MacroblockAlignedExtent(3440)) == 1.0f);
    assert(BbMovie::ActiveUvSpan(2000, 1920) == 1.0f);

    // 2. NeedsCpuScale skips CPU scaling when 16:9 movie fills the display canvas natively on GPU,
    // and enables it only for mismatched aspect ratios needing letterbox/pillarbox bars.
    assert(!BbMovie::NeedsCpuScale(1920, 1080, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(2560, 1440, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(2880, 1620, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(3200, 1800, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(3840, 2160, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(1280, 720, 1920, 1080));
    // #675: 16:9 windows rounded to 16px render tiles (1835x1032 -> 1840x1032, 1366x768 -> 1360x768)
    // stay within the 1% native-aspect tolerance and use the direct GPU movie path.
    assert(!BbMovie::NeedsCpuScale(1840, 1032, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(1360, 768, 1920, 1080));
    assert(!BbMovie::NeedsCpuScale(1920, 1082, 1920, 1080));
    assert(BbMovie::NeedsCpuScale(1860, 1032, 1920, 1080));
    assert(BbMovie::NeedsCpuScale(3440, 1440, 1920, 1080));
    assert(BbMovie::NeedsCpuScale(2560, 1600, 1920, 1080));
    assert(BbMovie::NeedsCpuScale(2266, 1488, 1920, 1080));
    assert(BbMovie::NeedsCpuScale(2208, 1840, 1920, 1080));
    assert(BbMovie::NeedsCpuScale(2092, 1080, 1920, 1080));

    // 3. Remap at 1620p without ScratchFrame points directly to native 1920x1080 / 960x540 planes.
    const std::uint64_t base = 0x100000000ull;
    BbMovie::RecordFrame(base, 1920, 1080, 1920, 1088);

    std::uint64_t luma_addr = base;
    std::uint32_t luma_w = 2880, luma_h = 1620, luma_pitch = 2880;
    assert(BbMovie::Remap(luma_addr, luma_w, luma_h, luma_pitch, 8));
    assert(luma_addr == base);
    assert(luma_w == 1920 && luma_h == 1080 && luma_pitch == 1920);
    assert(std::get<0>(VideoCore::ImageSizeLinearAligned(luma_w, luma_h, 8, 1)) == luma_pitch);

    const std::uint64_t player_chroma_offset = std::uint32_t(2880u * Align64(1620u)) & ~63u;
    std::uint64_t chroma_addr = base + player_chroma_offset;
    std::uint32_t chroma_w = 1440, chroma_h = 810, chroma_pitch = 1440;
    assert(BbMovie::Remap(chroma_addr, chroma_w, chroma_h, chroma_pitch, 16));
    assert(chroma_addr == base + 1920ull * 1088ull);
    assert(chroma_w == 960 && chroma_h == 540 && chroma_pitch == 960);
    assert(std::get<0>(VideoCore::ImageSizeLinearAligned(chroma_w, chroma_h, 16, 1)) ==
           chroma_pitch);

    // 4. Movie shader detection and 1620p UV scale constants.
    const std::uint32_t shader_words[4] = {0x3a088889u, 0x39888889u, 0x3a70f0f1u, 0x39f0f0f1u};
    assert(BbMovie::IsMovieShader(shader_words, 4));
    assert(BbMovie::ShaderKey(0x123456789abcdef0ull, shader_words, 4) != 0x123456789abcdef0ull);

    float patched = 0.0f;
    assert(BbMovie::MovieShaderConstant(0x3a088889u, patched));
    assert(std::fabs(patched - 1.0f / 2880.0f) < 1e-8f);
    assert(BbMovie::MovieShaderConstant(0x39888889u, patched));
    assert(std::fabs(patched - 0.5f / 2880.0f) < 1e-8f);
    assert(BbMovie::MovieShaderConstant(0x3a70f0f1u, patched));
    assert(std::fabs(patched - 1.0f / (1620.0f * 1088.0f / 1080.0f)) < 1e-8f);
    assert(BbMovie::MovieShaderConstant(0x39f0f0f1u, patched));
    assert(std::fabs(patched - 0.5f / (1620.0f * 1088.0f / 1080.0f)) < 1e-8f);

#if BB_MOVIE_TEST_HAVE_FFMPEG
    // 5. End-to-end VdecDecoder + YUV420P->NV12 + CopyNV12Data + Remap at 1620p.
    TestDecoder1620pNativePath();
#endif

    // 6. Wave 134 constexpr ComputeMovieFitRect & AlignEvenExtent parity (#675, #940).
    static_assert(BbMovie::AlignEvenExtent(1921u) == 1920u);
    static_assert(BbMovie::AlignEvenExtent(1920u) == 1920u);
    static_assert(BbMovie::ComputeMovieFitRect(0, 1080, 1920, 1080).width == 0u);
    static_assert(BbMovie::ComputeMovieFitRect(1920, 0, 1920, 1080).height == 0u);
    static_assert(BbMovie::ComputeMovieFitRect(1920, 1080, 0, 1080).width == 0u);
    static_assert(BbMovie::ComputeMovieFitRect(1920, 1080, 1920, 0).height == 0u);
    static_assert(BbMovie::ComputeMovieFitRect(1, 1080, 1920, 1080).width == 0u);
    constexpr auto kFit16x9 = BbMovie::ComputeMovieFitRect(2880, 1620, 1920, 1080);
    static_assert(kFit16x9.width == 2880u && kFit16x9.height == 1620u && kFit16x9.left == 0u && kFit16x9.top == 0u);
    constexpr auto kFit16x10 = BbMovie::ComputeMovieFitRect(1280, 800, 1920, 1080);
    static_assert(kFit16x10.width == 1280u && kFit16x10.height == 720u && kFit16x10.left == 0u && kFit16x10.top == 40u);
    constexpr auto kFit21x9 = BbMovie::ComputeMovieFitRect(3440, 1440, 1920, 1080);
    static_assert(kFit21x9.width == 2560u && kFit21x9.height == 1440u && kFit21x9.left == 440u && kFit21x9.top == 0u);
    const auto odd_fit = BbMovie::ComputeMovieFitRect(2561, 1441, 1920, 1080);
    assert((odd_fit.width & 1u) == 0u && (odd_fit.height & 1u) == 0u);
    assert((odd_fit.left & 1u) == 0u && (odd_fit.top & 1u) == 0u);
    assert(!BbMovie::NeedsCpuScale(1, 1080, 1920, 1080));

    // 7. Track 4 R4.06: 3D Half-SBS / Full-SBS geometry, live switcher, NV12 conversion, sidecars.
    TestStereoMovieHelpers();

    std::printf("test_movie_scaling: ok\n");
    return 0;
}
