# Teaching guide — What it does: Verifies Wave 25 Neon cleanup fixes (#986, #984, #979).
# How it fits: Run by Python unittest alongside tests/test_check_no_game_data.py.
# What to read next: gpu/shadps4/video_core/renderer_vulkan/motion_history.h and gpu/shadps4/core/libraries/videodec/video_utils.h.
"""Regression tests for Wave 25 Neon cleanup (#986, #984, #979)."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHADPS4_DIR = ROOT / "gpu" / "shadps4"
VK_DIR = SHADPS4_DIR / "video_core" / "renderer_vulkan"
VIDEODEC_DIR = SHADPS4_DIR / "core" / "libraries" / "videodec"
AVPLAYER_DIR = SHADPS4_DIR / "core" / "libraries" / "avplayer"
GNMDRIVER_DIR = SHADPS4_DIR / "core" / "libraries" / "gnmdriver"


class Issue986MotionHistoryHeuristicsTests(unittest.TestCase):
    """Issue #986: replace Bloodborne G-buffer size heuristics with generic constant-buffer rules."""

    def test_no_bloodborne_heuristics_in_motion_history_or_callers(self):
        motion_h = (VK_DIR / "motion_history.h").read_text(encoding="utf-8")
        cache_cpp = (VK_DIR / "vk_pipeline_cache.cpp").read_text(encoding="utf-8")
        rast_cpp = (VK_DIR / "vk_rasterizer.cpp").read_text(encoding="utf-8")

        self.assertNotIn("Bloodborne", motion_h)
        self.assertIn("ClassifyConstantBuffer", motion_h)
        self.assertIn("kMinPaletteBytes", motion_h)
        self.assertIn("kLargePaletteBytes", motion_h)
        self.assertIn("kMaxPaletteBytes", motion_h)

        # Production callers use ClassifyConstantBuffer rather than legacy ClassifyBuffer.
        self.assertIn("Motion::ClassifyConstantBuffer(", cache_cpp)
        self.assertNotIn("Motion::ClassifyBuffer(", cache_cpp)
        self.assertIn("Motion::ClassifyConstantBuffer(", rast_cpp)
        self.assertNotIn("Motion::ClassifyBuffer(", rast_cpp)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_classify_constant_buffer_cpp23(self):
        code = r"""
#include <cassert>
#include <cstdint>
#include "gpu/shadps4/video_core/renderer_vulkan/motion_history.h"

using namespace Vulkan::Motion;

int main() {
    // Non-16 stride (0, non-power-of-two, other powers), tiny, unaligned, and > 64 KiB are ignored.
    assert(ClassifyConstantBuffer(640, 0) == BufferRole::Other);
    assert(ClassifyConstantBuffer(640, 4) == BufferRole::Other);
    assert(ClassifyConstantBuffer(640, 12) == BufferRole::Other);
    assert(ClassifyConstantBuffer(640, 24) == BufferRole::Other);
    assert(ClassifyConstantBuffer(640, 32) == BufferRole::Other);
    assert(ClassifyConstantBuffer(640, 48) == BufferRole::Other);
    assert(ClassifyConstantBuffer(0, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(64, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(80, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(97, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(100, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(641, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(65536 + 16, 16) == BufferRole::Other);
    assert(ClassifyConstantBuffer(UINT32_MAX, 16) == BufferRole::Other);
    // Default stride parameter is 16.
    assert(ClassifyConstantBuffer(640) == BufferRole::Skeleton);

    // Small palettes (96..639 bytes, 16-byte aligned, covering both 3x4 and 4x4 bone matrices).
    assert(ClassifyConstantBuffer(96, 16) == BufferRole::SmallSkeleton);
    assert(ClassifyConstantBuffer(128, 16) == BufferRole::SmallSkeleton);
    assert(ClassifyConstantBuffer(384, 16) == BufferRole::SmallSkeleton);
    assert(ClassifyConstantBuffer(416, 16) == BufferRole::SmallSkeleton);
    assert(ClassifyConstantBuffer(512, 16) == BufferRole::SmallSkeleton);
    assert(ClassifyConstantBuffer(624, 16) == BufferRole::SmallSkeleton);

    // Large palettes (>= 640 bytes up to 64 KiB), including 864 (no Bloodborne exclusion).
    assert(ClassifyConstantBuffer(640, 16) == BufferRole::Skeleton);
    assert(ClassifyConstantBuffer(656, 16) == BufferRole::Skeleton);
    assert(ClassifyConstantBuffer(864, 16) == BufferRole::Skeleton);
    assert(ClassifyConstantBuffer(16384, 16) == BufferRole::Skeleton);
    assert(ClassifyConstantBuffer(32768, 16) == BufferRole::Skeleton);
    assert(ClassifyConstantBuffer(65536, 16) == BufferRole::Skeleton);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "test_motion_cb.cpp"
            exe = Path(tmp) / "test_motion_cb"
            src.write_text(code, encoding="utf-8")
            comp = subprocess.run(
                [
                    "g++",
                    "-std=c++23",
                    "-UNDEBUG",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    f"-I{ROOT}",
                    str(src),
                    "-o",
                    str(exe),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)


class Issue984StaleLegacyReferencesTests(unittest.TestCase):
    """Issue #984: remove stale comments referencing deleted scripts/render_720p.py, runtime_file.c, probe.c."""

    def test_stale_references_removed_and_updated(self):
        vdec_cpp = (VIDEODEC_DIR / "videodec2_impl.cpp").read_text(encoding="utf-8")
        avp_cpp = (AVPLAYER_DIR / "avplayer_source.cpp").read_text(encoding="utf-8")
        gnm_cpp = (GNMDRIVER_DIR / "gnmdriver.cpp").read_text(encoding="utf-8")

        self.assertNotIn("scripts/render_720p.py", vdec_cpp)
        self.assertNotIn("render_720p.py", vdec_cpp)
        self.assertIn("crates/core", vdec_cpp)

        self.assertNotIn("runtime_file.c", avp_cpp)
        self.assertIn("crates/runtime/src/file.rs", avp_cpp)

        self.assertNotIn("probe.c", gnm_cpp)
        self.assertNotIn("patch_eop_tick_wait", gnm_cpp)
        self.assertIn("crates/runtime/src/loader/", gnm_cpp)


class Issue979VideoUtilsAndPictureInfoDedupTests(unittest.TestCase):
    """Issue #979: shared header-only NV12/sws helpers in video_utils.h and PictureInfo dedup."""

    def test_shared_helpers_used_and_picture_info_deduplicated(self):
        utils_h = (VIDEODEC_DIR / "video_utils.h").read_text(encoding="utf-8")
        vdec_cpp = (VIDEODEC_DIR / "videodec2_impl.cpp").read_text(encoding="utf-8")
        avp_cpp = (AVPLAYER_DIR / "avplayer_source.cpp").read_text(encoding="utf-8")

        for sym in (
            "ConvertYUV420PToNV12Planes",
            "CreateSwsContext",
            "AllocNV12FrameFrom",
            "ConvertFrameToNV12",
        ):
            self.assertIn(sym, utils_h)

        # Both callers enable and reuse the shared header-only FFmpeg utilities.
        for src_text in (vdec_cpp, avp_cpp):
            self.assertIn("VIDEODEC_ENABLE_FFMPEG_UTILS", src_text)
            self.assertIn("Videodec::ConvertFrameToNV12(", src_text)
            self.assertIn("Videodec::CreateSwsContext(", src_text)
            self.assertNotIn("sws_getContext(", src_text)
            self.assertNotIn("sws_alloc_context(", src_text)

        # AvPlayerSource invalidates m_sws_context when width/height/format/flags change.
        avp_h = (AVPLAYER_DIR / "avplayer_source.h").read_text(encoding="utf-8")
        self.assertIn("m_sws_params", avp_h)
        self.assertIn("m_sws_params != params", avp_cpp)

        # FitToMaxSize also reuses AllocNV12FrameFrom.
        self.assertIn("Videodec::AllocNV12FrameFrom(", vdec_cpp)

        # PictureInfo fields are populated once in a shared helper, not duplicated across AVC/HEVC.
        self.assertIn("populate_picture_info", vdec_cpp)
        self.assertEqual(vdec_cpp.count("picture_info.frame_crop_right_offset ="), 1)
        self.assertEqual(vdec_cpp.count("picture_info.frame_crop_bottom_offset ="), 1)
        self.assertEqual(vdec_cpp.count("picture_info.pts_data ="), 1)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_video_utils_nv12_and_sws_cpp23(self):
        code = r"""
#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>

// Minimal FFmpeg stubs to exercise header-only video_utils.h without linking libav*.
enum AVPixelFormat {
    AV_PIX_FMT_NONE = -1,
    AV_PIX_FMT_YUV420P = 0,
    AV_PIX_FMT_NV12 = 23,
    AV_PIX_FMT_YUV422P = 4,
};

constexpr int SWS_FAST_BILINEAR = 1;

struct AVRational {
    int num = 0;
    int den = 1;
};

struct AVFrame {
    uint8_t* data[4]{};
    int linesize[4]{};
    int width = 0;
    int height = 0;
    int format = AV_PIX_FMT_NONE;
    int64_t pts = 0;
    int64_t pkt_dts = 0;
    int64_t best_effort_timestamp = 0;
    AVRational sample_aspect_ratio{1, 1};
    size_t crop_top = 0;
    size_t crop_bottom = 0;
    size_t crop_left = 0;
    size_t crop_right = 0;
    void* opaque = nullptr;
    std::vector<uint8_t> storage_y;
    std::vector<uint8_t> storage_uv;
};

struct SwsContext {
    int sw = 0, sh = 0, sfmt = -1, dw = 0, dh = 0, dfmt = -1, flags = 0, threads = 0;
    bool via_fallback = false;
};

static bool g_fail_alloc_frame = false;
static bool g_fail_get_buffer = false;
static bool g_fail_sws_init = false;
static int g_sws_scale_ret = 0;
static int g_sws_scale_calls = 0;
static int g_live_frames = 0;
static int g_live_sws = 0;

static AVFrame* av_frame_alloc() {
    if (g_fail_alloc_frame) return nullptr;
    ++g_live_frames;
    return new AVFrame{};
}

static void av_frame_free(AVFrame** f) {
    if (f && *f) {
        delete *f;
        *f = nullptr;
        --g_live_frames;
    }
}

static int av_frame_get_buffer(AVFrame* f, int) {
    if (g_fail_get_buffer || !f || f->width <= 0 || f->height <= 0) return -12;
    const int stride = ((f->width + 1) & ~1) + 16; // test padded even linesize
    const int chroma_h = (f->height / 2) + (f->height & 1);
    f->linesize[0] = stride;
    f->linesize[1] = stride;
    f->storage_y.assign(static_cast<size_t>(stride) * f->height, 0xCC);
    f->storage_uv.assign(static_cast<size_t>(stride) * chroma_h, 0xDD);
    f->data[0] = f->storage_y.data();
    f->data[1] = f->storage_uv.data();
    return 0;
}

static SwsContext* sws_alloc_context() {
    ++g_live_sws;
    return new SwsContext{};
}

static void sws_freeContext(SwsContext* ctx) {
    if (ctx) {
        delete ctx;
        --g_live_sws;
    }
}

static int av_opt_set_int(void* obj, const char* name, int64_t val, int) {
    auto* ctx = static_cast<SwsContext*>(obj);
    if (std::strcmp(name, "threads") == 0) ctx->threads = static_cast<int>(val);
    else if (std::strcmp(name, "srcw") == 0) ctx->sw = static_cast<int>(val);
    else if (std::strcmp(name, "srch") == 0) ctx->sh = static_cast<int>(val);
    else if (std::strcmp(name, "src_format") == 0) ctx->sfmt = static_cast<int>(val);
    else if (std::strcmp(name, "dstw") == 0) ctx->dw = static_cast<int>(val);
    else if (std::strcmp(name, "dsth") == 0) ctx->dh = static_cast<int>(val);
    else if (std::strcmp(name, "dst_format") == 0) ctx->dfmt = static_cast<int>(val);
    else if (std::strcmp(name, "sws_flags") == 0) ctx->flags = static_cast<int>(val);
    return 0;
}

static int sws_init_context(SwsContext*, void*, void*) {
    return g_fail_sws_init ? -22 : 0;
}

static SwsContext* sws_getContext(int sw, int sh, AVPixelFormat sfmt, int dw, int dh,
                                  AVPixelFormat dfmt, int flags, void*, void*, void*) {
    ++g_live_sws;
    auto* ctx = new SwsContext{};
    ctx->sw = sw; ctx->sh = sh; ctx->sfmt = sfmt;
    ctx->dw = dw; ctx->dh = dh; ctx->dfmt = dfmt;
    ctx->flags = flags;
    ctx->via_fallback = true;
    return ctx;
}

static int sws_scale(SwsContext*, const uint8_t* const*, const int*, int, int h,
                     uint8_t* const*, const int*) {
    ++g_sws_scale_calls;
    return g_sws_scale_ret < 0 ? g_sws_scale_ret : h;
}

#define VIDEODEC_ENABLE_FFMPEG_UTILS 1
#include "core/libraries/videodec/video_utils.h"

using namespace Libraries::Videodec;

int main() {
    // 1. Direct YUV420P -> NV12 plane validation (empty, negative, invalid, odd dims, bottom-up).
    assert(ConvertYUV420PToNV12Planes(nullptr, 0, nullptr, 0, nullptr, 0, nullptr, 0, nullptr, 0, 0, 0));
    assert(!ConvertYUV420PToNV12Planes(nullptr, 0, nullptr, 0, nullptr, 0, nullptr, 0, nullptr, 0, -4, 4));
    assert(!ConvertYUV420PToNV12Planes(nullptr, 0, nullptr, 0, nullptr, 0, nullptr, 0, nullptr, 0, 4, -2));
    assert(!ConvertYUV420PToNV12Planes(nullptr, 8, nullptr, 8, nullptr, 8, nullptr, 4, nullptr, 4, 8, 4));

    // 1b. Odd dimensions (5x3 -> chroma 3x2) and negative linesizes (bottom-up FFmpeg frame).
    {
        constexpr int OW = 5, OH = 3, CW = 3, CH = 2;
        std::vector<uint8_t> sy(8 * OH, 0), su(4 * CH, 0), sv(4 * CH, 0);
        std::vector<uint8_t> dy(8 * OH, 0xFF), duv(8 * CH, 0xFF);
        for (int y = 0; y < OH; ++y) {
            for (int x = 0; x < OW; ++x) {
                sy[static_cast<size_t>(OH - 1 - y) * 8 + x] = static_cast<uint8_t>(10 + y * 10 + x);
            }
        }
        for (int y = 0; y < CH; ++y) {
            for (int x = 0; x < CW; ++x) {
                su[static_cast<size_t>(CH - 1 - y) * 4 + x] = static_cast<uint8_t>(0x20 + y * 4 + x);
                sv[static_cast<size_t>(CH - 1 - y) * 4 + x] = static_cast<uint8_t>(0x60 + y * 4 + x);
            }
        }
        // Bottom-up source pointers (point to last row, negative linesize).
        const uint8_t* sy_bot = sy.data() + static_cast<size_t>(OH - 1) * 8;
        const uint8_t* su_bot = su.data() + static_cast<size_t>(CH - 1) * 4;
        const uint8_t* sv_bot = sv.data() + static_cast<size_t>(CH - 1) * 4;
        assert(ConvertYUV420PToNV12Planes(dy.data(), 8, duv.data(), 8, sy_bot, -8, su_bot, -4,
                                          sv_bot, -4, OW, OH));
        for (int y = 0; y < OH; ++y) {
            for (int x = 0; x < OW; ++x) {
                assert(dy[static_cast<size_t>(y) * 8 + x] == static_cast<uint8_t>(10 + y * 10 + x));
            }
        }
        for (int y = 0; y < CH; ++y) {
            for (int x = 0; x < CW; ++x) {
                assert(duv[static_cast<size_t>(y) * 8 + x * 2] == static_cast<uint8_t>(0x20 + y * 4 + x));
                assert(duv[static_cast<size_t>(y) * 8 + x * 2 + 1] == static_cast<uint8_t>(0x60 + y * 4 + x));
            }
        }
        // Insufficient UV stride for odd width (needs CW*2 = 6, give 4) must fail.
        assert(!ConvertYUV420PToNV12Planes(dy.data(), 8, duv.data(), 4, sy_bot, -8, su_bot, -4,
                                           sv_bot, -4, OW, OH));
    }

    // 2. ConvertFrameToNV12 YUV420P fast path: skips sws_scale and interleaves U/V accurately.
    constexpr int W = 8, H = 4;
    std::vector<uint8_t> src_y(12 * H, 0xEE);
    std::vector<uint8_t> src_u(6 * (H / 2), 0xAA);
    std::vector<uint8_t> src_v(6 * (H / 2), 0xBB);
    for (int y = 0; y < H; ++y) {
        for (int x = 0; x < W; ++x) {
            src_y[static_cast<size_t>(y) * 12 + x] = static_cast<uint8_t>(y * 16 + x);
        }
    }
    for (int y = 0; y < H / 2; ++y) {
        for (int x = 0; x < W / 2; ++x) {
            src_u[static_cast<size_t>(y) * 6 + x] = static_cast<uint8_t>(0x40 + y * 8 + x);
            src_v[static_cast<size_t>(y) * 6 + x] = static_cast<uint8_t>(0x80 + y * 8 + x);
        }
    }

    int opaque_tag = 42;
    AVFrame src{};
    src.format = AV_PIX_FMT_YUV420P;
    src.width = W;
    src.height = H;
    src.pts = 1234;
    src.pkt_dts = -99;
    src.best_effort_timestamp = 1235;
    src.crop_top = 1;
    src.crop_bottom = 2;
    src.crop_left = 3;
    src.crop_right = 4;
    src.opaque = &opaque_tag;
    src.data[0] = src_y.data(); src.linesize[0] = 12;
    src.data[1] = src_u.data(); src.linesize[1] = 6;
    src.data[2] = src_v.data(); src.linesize[2] = 6;

    bool sws_called = false;
    int err = 99;
    AVFrame* nv12 = ConvertFrameToNV12(
        src,
        [&](int, int, int, int, int, int, int) -> SwsContext* {
            sws_called = true;
            return nullptr;
        },
        &err);
    assert(nv12 != nullptr && err == 0 && !sws_called && g_sws_scale_calls == 0);
    assert(nv12->format == AV_PIX_FMT_NV12);
    assert(nv12->pts == 1234 && nv12->pkt_dts == 0 && nv12->best_effort_timestamp == 1235);
    assert(nv12->crop_top == 1 && nv12->crop_bottom == 2 && nv12->crop_left == 3 && nv12->crop_right == 4);
    assert(nv12->opaque == &opaque_tag);
    for (int y = 0; y < H; ++y) {
        for (int x = 0; x < W; ++x) {
            assert(nv12->data[0][static_cast<size_t>(y) * nv12->linesize[0] + x] ==
                   static_cast<uint8_t>(y * 16 + x));
        }
    }
    for (int y = 0; y < H / 2; ++y) {
        for (int x = 0; x < W / 2; ++x) {
            const uint8_t* uv = nv12->data[1] + static_cast<size_t>(y) * nv12->linesize[1];
            assert(uv[x * 2] == static_cast<uint8_t>(0x40 + y * 8 + x));
            assert(uv[x * 2 + 1] == static_cast<uint8_t>(0x80 + y * 8 + x));
        }
    }
    av_frame_free(&nv12);

    // 3. Non-YUV420P path uses CreateSwsContext + sws_scale, and cleans up on error.
    src.format = AV_PIX_FMT_YUV422P;
    SwsContext* cached = nullptr;
    AVFrame* via_sws = ConvertFrameToNV12(
        src,
        [&](int sw, int sh, int sfmt, int dw, int dh, int dfmt, int sflags) {
            cached = CreateSwsContext(sw, sh, sfmt, dw, dh, dfmt, sflags);
            return cached;
        },
        &err);
    assert(via_sws != nullptr && cached != nullptr && !cached->via_fallback && g_sws_scale_calls == 1);
    assert(cached->threads >= 1 && cached->threads <= 4);
    av_frame_free(&via_sws);
    sws_freeContext(cached);
    cached = nullptr;

    // Fallback to sws_getContext when sws_init_context fails.
    g_fail_sws_init = true;
    cached = CreateSwsContext(W, H, AV_PIX_FMT_YUV422P, W, H, AV_PIX_FMT_NV12, SWS_FAST_BILINEAR);
    assert(cached != nullptr && cached->via_fallback);
    g_fail_sws_init = false;

    // sws_scale error frees allocated frame and reports error code.
    g_sws_scale_ret = -5;
    AVFrame* failed = ConvertFrameToNV12(
        src, [&](int, int, int, int, int, int, int) { return cached; }, &err);
    assert(failed == nullptr && err == -5);
    g_sws_scale_ret = 0;
    sws_freeContext(cached);

    // Null SwsContext frees allocated frame and reports -1 without leaking.
    AVFrame* null_sws = ConvertFrameToNV12(
        src, [&](int, int, int, int, int, int, int) -> SwsContext* { return nullptr; }, &err);
    assert(null_sws == nullptr && err == -1);

    // AllocNV12FrameFrom without clamping negative dts or copying crop (FitToMaxSize contract).
    AVFrame* fitted = AllocNV12FrameFrom(src, 16, 8, false, false);
    assert(fitted != nullptr && fitted->pkt_dts == -99 && fitted->crop_top == 0 && fitted->width == 16);
    av_frame_free(&fitted);

    // Allocation failure paths do not leak.
    g_fail_get_buffer = true;
    assert(AllocNV12FrameFrom(src, 16, 8) == nullptr);
    g_fail_get_buffer = false;
    g_fail_alloc_frame = true;
    assert(AllocNV12FrameFrom(src, 16, 8) == nullptr);
    g_fail_alloc_frame = false;

    assert(g_live_frames == 0 && g_live_sws == 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "test_video_utils.cpp"
            exe = Path(tmp) / "test_video_utils"
            src.write_text(code, encoding="utf-8")
            comp = subprocess.run(
                [
                    "g++",
                    "-std=c++23",
                    "-UNDEBUG",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    f"-I{SHADPS4_DIR}",
                    str(src),
                    "-o",
                    str(exe),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
