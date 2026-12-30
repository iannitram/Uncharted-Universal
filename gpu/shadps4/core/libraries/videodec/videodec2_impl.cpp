// SPDX-FileCopyrightText: Copyright 2024-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "videodec2_impl.h"

#include "common/alignment.h"
#include "common/assert.h"
#include "common/logging/log.h"
#include "videodec_error.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <unordered_map>

extern "C" {
#include <libavutil/opt.h>
}

#define VIDEODEC_ENABLE_FFMPEG_UTILS 1
#include "video_utils.h"

#include "common/support/avdec.h"
#include "core/memory.h"
#include "bbport_movie.h"
#include "bbport_settings.h"

namespace Libraries::Videodec2 {

namespace {

std::mutex g_stereo_switchers_mutex;
std::unordered_map<const VdecDecoder*, BbMovie::MovieStereoSwitcher> g_stereo_switchers;

BbMovie::MovieStereoMode UpdateDecoderStereoMode(const VdecDecoder* self) {
    auto& settings = BbSettings::Get();
    const int requested = settings.stereo_mode.load(std::memory_order_acquire);
    const bool xreal_conn = settings.xreal_connected.load(std::memory_order_acquire);
    const bool xreal_3d = settings.xreal_3d_mode.load(std::memory_order_acquire);
    const int expected = BbSettings::ResolveEffectiveStereoMode(requested, xreal_conn, xreal_3d);
    int raw_mode = settings.effective_stereo_mode.load(std::memory_order_acquire);
    if (raw_mode != expected) {
        BbSettings::SyncEffectiveStereoMode();
        raw_mode = settings.effective_stereo_mode.load(std::memory_order_acquire);
    }
    const std::uint64_t generation =
        settings.stereo_mode_generation.load(std::memory_order_acquire);
    const char* env_override = std::getenv("BB_MOVIE_STEREO_MODE");
    std::scoped_lock lock{g_stereo_switchers_mutex};
    auto& switcher = g_stereo_switchers[self];
    switcher.UpdateWithOverride(env_override, raw_mode, generation, true);
    return switcher.active_mode;
}

BbMovie::MovieStereoMode GetDecoderStereoMode(const VdecDecoder* self) {
    std::scoped_lock lock{g_stereo_switchers_mutex};
    if (const auto it = g_stereo_switchers.find(self); it != g_stereo_switchers.end()) {
        return it->second.active_mode;
    }
    return BbMovie::MovieStereoMode::Mono2D;
}

void EraseDecoderStereoMode(const VdecDecoder* self) {
    bool any_stereo_active = false;
    {
        std::scoped_lock lock{g_stereo_switchers_mutex};
        g_stereo_switchers.erase(self);
        for (const auto& [dec, sw] : g_stereo_switchers) {
            (void)dec;
            if (sw.active_mode != BbMovie::MovieStereoMode::Mono2D) {
                any_stereo_active = true;
                break;
            }
        }
    }
    if (!any_stereo_active) {
        BbMovie::NoteStereoMovieFrame(false);
    }
}

bool WriteHalfSbsToGuestBuffer(u8* dst, u64 luma_size, const AVFrame& frame, u32 src_w, u32 src_h,
                               u32 decoded_pitch, u32 decoded_height) {
    const BbMovie::MovieStereoOutput sbs =
        BbMovie::ComputeMovieStereoOutput(src_w, src_h, BbMovie::MovieStereoMode::HalfSbs);
    if (!sbs.IsValid() || sbs.width > decoded_pitch || sbs.height > decoded_height) {
        return false;
    }
    u8* const chroma_dst = dst + luma_size;
    if (!BbMovie::ConvertNv12ToSbs(frame.data[0], frame.linesize[0], frame.data[1],
                                   frame.linesize[1], src_w, src_h, dst,
                                   static_cast<int>(decoded_pitch), chroma_dst,
                                   static_cast<int>(decoded_pitch),
                                   BbMovie::MovieStereoMode::HalfSbs,
                                   BbMovie::MovieStereoDepth())) {
        return false;
    }
    // Pad right edge if source width was not divisible by 4 (e.g. 1922 -> 1920 active).
    if (sbs.width < src_w && sbs.width > 0u) {
        for (u32 y = 0; y < sbs.height; ++y) {
            u8* const row = dst + static_cast<std::size_t>(y) * decoded_pitch;
            std::memset(row + sbs.width, row[sbs.width - 1u], src_w - sbs.width);
        }
        if (sbs.width >= 2u) {
            const u32 active_ch = sbs.height / 2u;
            for (u32 cy = 0; cy < active_ch; ++cy) {
                u8* const row = chroma_dst + static_cast<std::size_t>(cy) * decoded_pitch;
                const u8 last_u = row[sbs.width - 2u];
                const u8 last_v = row[sbs.width - 1u];
                for (u32 x = sbs.width; x + 1u < src_w; x += 2u) {
                    row[x] = last_u;
                    row[x + 1u] = last_v;
                }
            }
        }
    }
    // Extend bottom padding rows up to aligned height (matching CopyNV12Planes).
    if (sbs.height > 0u && sbs.height < decoded_height) {
        const u8* const last_y = dst + static_cast<std::size_t>(sbs.height - 1u) * decoded_pitch;
        for (u32 y = sbs.height; y < decoded_height; ++y) {
            std::memcpy(dst + static_cast<std::size_t>(y) * decoded_pitch, last_y, src_w);
        }
        const u32 active_ch = sbs.height / 2u;
        const u32 dst_ch = decoded_height / 2u;
        if (active_ch > 0u && active_ch < dst_ch) {
            const u8* const last_uv =
                chroma_dst + static_cast<std::size_t>(active_ch - 1u) * decoded_pitch;
            for (u32 cy = active_ch; cy < dst_ch; ++cy) {
                std::memcpy(chroma_dst + static_cast<std::size_t>(cy) * decoded_pitch, last_uv,
                            src_w);
            }
        }
    }
    return true;
}

} // namespace

VdecDecoder::SwsCache::~SwsCache() {
    sws_freeContext(ctx);
}

SwsContext* VdecDecoder::SwsCache::Get(int sw, int sh, int sfmt, int dw, int dh, int dfmt,
                                       int sflags) {
    if (ctx && src_w == sw && src_h == sh && src_fmt == sfmt && dst_w == dw && dst_h == dh &&
        dst_fmt == dfmt && flags == sflags) {
        return ctx;
    }
    sws_freeContext(ctx);
    ctx = Videodec::CreateSwsContext(sw, sh, sfmt, dw, dh, dfmt, sflags);
    if (!ctx) {
        return nullptr;
    }
    src_w = sw;
    src_h = sh;
    src_fmt = sfmt;
    dst_w = dw;
    dst_h = dh;
    dst_fmt = dfmt;
    flags = sflags;
    return ctx;
}

VdecDecoder::VdecDecoder(const OrbisVideodec2DecoderConfigInfo& config_info,
                         [[maybe_unused]] const OrbisVideodec2DecoderMemoryInfo& memory_info) {
    const AVCodec* codec = avcodec_find_decoder(
        config_info.codec_type == OrbisVideodec2CodecType::Avc ? AV_CODEC_ID_H264
                                                               : AV_CODEC_ID_HEVC);
    ASSERT(codec);

    m_codec_context = avcodec_alloc_context3(codec);
    ASSERT(m_codec_context);
    m_codec_context->width = config_info.max_frame_width;
    m_codec_context->height = config_info.max_frame_height;
    m_max_width = config_info.max_frame_width;
    m_max_height = config_info.max_frame_height;
    std::printf("Videodec2: decoder for %ux%u frames\n", m_max_width, m_max_height);
    m_codec_context->flags |= AV_CODEC_FLAG_COPY_OPAQUE;
    const unsigned hw_threads = std::thread::hardware_concurrency();
    m_codec_context->thread_count =
        static_cast<int>(std::clamp(hw_threads ? hw_threads : 4u, 1u, 4u));
    m_codec_context->thread_type = FF_THREAD_FRAME | FF_THREAD_SLICE;

    avcodec_open2(m_codec_context, codec, nullptr);
}

VdecDecoder::~VdecDecoder() {
    EraseDecoderStereoMode(this);
    avcodec_free_context(&m_codec_context);
    av_frame_free(&m_scaled);
}

s32 VdecDecoder::Decode(const OrbisVideodec2InputData& input_data,
                        OrbisVideodec2FrameBuffer& frame_buffer,
                        OrbisVideodec2OutputInfo& output_info) {
    frame_buffer.is_accepted = false;
    output_info.is_valid = false;
    output_info.picture_count = 0;

    if (!input_data.au_data) {
        LOG_ERROR(Lib_Vdec2, "ORBIS_VIDEODEC2_ERROR_ACCESS_UNIT_POINTER");
        return ORBIS_VIDEODEC2_ERROR_ACCESS_UNIT_POINTER;
    }
    if (input_data.au_size == 0) {
        LOG_ERROR(Lib_Vdec2, "ORBIS_VIDEODEC2_ERROR_ACCESS_UNIT_SIZE");
        return ORBIS_VIDEODEC2_ERROR_ACCESS_UNIT_SIZE;
    }
    if (!frame_buffer.frame_buffer) {
        LOG_ERROR(Lib_Vdec2, "ORBIS_VIDEODEC2_ERROR_FRAME_BUFFER_POINTER");
        return ORBIS_VIDEODEC2_ERROR_FRAME_BUFFER_POINTER;
    }

    std::scoped_lock lock{m_decoder_mutex};

    AVPacket* packet = av_packet_alloc();
    if (!packet) {
        LOG_ERROR(Lib_Vdec2, "Failed to allocate packet");
        return ORBIS_VIDEODEC2_ERROR_API_FAIL;
    }

    packet->data = (u8*)input_data.au_data;
    packet->size = input_data.au_size;
    packet->pts = input_data.pts_data;
    packet->dts = input_data.dts_data;
    packet->opaque = reinterpret_cast<void*>(input_data.attached_data);

    AVFrame* frame = av_frame_alloc();
    if (frame == nullptr) {
        LOG_ERROR(Lib_Vdec2, "Failed to allocate frame");
        av_packet_free(&packet);
        return ORBIS_VIDEODEC2_ERROR_API_FAIL;
    }

    const DecodeStepResult step = RunDecodeStep(
        [&] { return avcodec_send_packet(m_codec_context, packet); },
        [&] { return avcodec_receive_frame(m_codec_context, frame); },
        [&] { avcodec_flush_buffers(m_codec_context); }, AVERROR(EAGAIN), AVERROR_EOF,
        AVERROR_INVALIDDATA, m_recovery_stats);

    if (step.drained_before_send &&
        DecodeRecoveryStats::ShouldLog(m_recovery_stats.send_eagain_drains)) {
        LOG_WARNING(Lib_Vdec2, "Drained pending frame after send_packet EAGAIN (count={})",
                    m_recovery_stats.send_eagain_drains);
    }
    if (step.skipped_corrupt &&
        DecodeRecoveryStats::ShouldLog(m_recovery_stats.corrupt_packets_skipped)) {
        LOG_WARNING(Lib_Vdec2, "Skipped corrupt/invalid AU after flush (err={}, count={})",
                    step.av_error, m_recovery_stats.corrupt_packets_skipped);
    }

    av_packet_free(&packet);

    if (step.status == DecodeStepStatus::NeedMoreInput) {
        LOG_TRACE(Lib_Vdec2, "AVERROR_EOF or AVERROR(EAGAIN)");
        av_frame_free(&frame);
        return ORBIS_OK;
    }
    if (step.status == DecodeStepStatus::FatalError) {
        LOG_ERROR(Lib_Vdec2, "Videodec2 decode step failed: {}", step.av_error);
        av_frame_free(&frame);
        return ORBIS_VIDEODEC2_ERROR_API_FAIL;
    }

    return EmitFrame(frame, frame_buffer, output_info);
}

s32 VdecDecoder::Flush(OrbisVideodec2FrameBuffer& frame_buffer,
                       OrbisVideodec2OutputInfo& output_info) {
    frame_buffer.is_accepted = false;
    output_info.is_valid = false;
    output_info.picture_count = 0;

    std::scoped_lock lock{m_decoder_mutex};

    AVFrame* frame = av_frame_alloc();
    if (!frame) {
        LOG_ERROR(Lib_Vdec2, "Failed to allocate frame");
        return ORBIS_VIDEODEC2_ERROR_API_FAIL;
    }

    avcodec_send_packet(m_codec_context, nullptr);
    int ret = avcodec_receive_frame(m_codec_context, frame);
    if (ret == AVERROR(EAGAIN)) {
        av_frame_free(&frame);
        return ORBIS_OK;
    } else if (ret == AVERROR_EOF || ret == AVERROR_INVALIDDATA) {
        if (ret == AVERROR_INVALIDDATA) {
            LOG_WARNING(Lib_Vdec2, "Flushing decoder after invalid buffered frame during drain");
        }
        avcodec_flush_buffers(m_codec_context);
        av_frame_free(&frame);
        return ORBIS_OK;
    } else if (ret < 0) {
        LOG_ERROR(Lib_Vdec2, "Error receiving frame from decoder: {}", ret);
        av_frame_free(&frame);
        return ORBIS_VIDEODEC2_ERROR_API_FAIL;
    }

    return EmitFrame(frame, frame_buffer, output_info);
}

s32 VdecDecoder::EmitFrame(AVFrame* frame, OrbisVideodec2FrameBuffer& frame_buffer,
                           OrbisVideodec2OutputInfo& output_info) {
    if (frame->flags & AV_FRAME_FLAG_INTERLACED) {
        LOG_ERROR(Lib_Vdec2, "Interlaced video output is not suported.");
    }

    if (frame->format != AV_PIX_FMT_NV12) {
        AVFrame* nv12_frame = ConvertNV12Frame(*frame);
        ASSERT(nv12_frame);
        av_frame_free(&frame);
        frame = nv12_frame;
    }
    // When running in a 720p/sub-1080p mode without BB_GAME_RES (crates/core render sizing),
    // the game requests 1280x720 decoders while the collection's movies are 1080p and would
    // overflow its 720p frame buffers. FitToMaxSize scales them down to fit.
    // The game's 720p movie textures put the chroma plane after 768 luma rows (rows aligned to
    // 64; 1080p frames come out at 1088 rows either way).
    u32 height_align = 16;
    // BB_GAME_RES uses the movie scratch canvas / GPU sampling instead of the Deck-specific fit.
    s32 display_w = 0, display_h = 0;
    GameResolution(display_w, display_h);
    if (!display_w && m_max_width && m_max_height &&
        (u32(frame->width) > m_max_width || u32(frame->height) > m_max_height)) {
        if (AVFrame* fitted = FitToMaxSize(*frame)) {
            av_frame_free(&frame);
            frame = fitted;
            height_align = 64;
        }
    }

    const s32 ret = Output(*frame, frame_buffer, output_info, height_align);
    av_frame_free(&frame);
    return ret;
}

s32 VdecDecoder::Output(AVFrame& frame, OrbisVideodec2FrameBuffer& frame_buffer,
                        OrbisVideodec2OutputInfo& output_info, u32 height_align) {
    const bool is_avc = m_codec_context->codec_id == AV_CODEC_ID_H264;
    const u64 info_size =
        is_avc ? sizeof(OrbisVideodec2AvcPictureInfo) : sizeof(OrbisVideodec2HevcPictureInfo);
    u64 payload_capacity = 0;
    if (!ComputeFramePayloadCapacity(frame_buffer.frame_buffer_size, info_size,
                                     payload_capacity)) {
        LOG_ERROR(Lib_Vdec2, "Frame buffer size ({}) smaller than picture info size ({})",
                  frame_buffer.frame_buffer_size, info_size);
        return ORBIS_VIDEODEC2_ERROR_FRAME_BUFFER_SIZE;
    }
    const u32 src_width = frame.width > 0 ? static_cast<u32>(frame.width) : 0u;
    const u32 src_height = frame.height > 0 ? static_cast<u32>(frame.height) : 0u;
    const auto decoded_pitch = Common::AlignUp<u32>(src_width, 64);
    const auto decoded_height = Common::AlignUp<u32>(src_height, height_align);
    const u64 luma_size = static_cast<u64>(decoded_pitch) * decoded_height;
    const u64 chroma_size = static_cast<u64>(decoded_pitch) * (decoded_height / 2);
    if (decoded_pitch < src_width || decoded_height < src_height ||
        luma_size > payload_capacity || chroma_size > payload_capacity - luma_size) {
        LOG_ERROR(Lib_Vdec2,
                  "Frame buffer payload capacity ({}) smaller than decoded NV12 frame size",
                  payload_capacity);
        return ORBIS_VIDEODEC2_ERROR_FRAME_BUFFER_SIZE;
    }
    const u64 decoded_frame_size = luma_size + chroma_size;
    // Track live 2D <-> Half-SBS <-> Full-SBS switches every frame with zero decoder reset.
    const BbMovie::MovieStereoMode stereo_mode = UpdateDecoderStereoMode(this);
    // In Half-SBS (and as the guest-buffer fallback for Full-SBS when no wider scratch frame is
    // mapped), convert directly into the game's NV12 buffer so frame capacity never overflows.
    bool wrote_stereo_guest = false;
    if (stereo_mode != BbMovie::MovieStereoMode::Mono2D) {
        wrote_stereo_guest =
            WriteHalfSbsToGuestBuffer(static_cast<u8*>(frame_buffer.frame_buffer), luma_size, frame,
                                      src_width, src_height, decoded_pitch, decoded_height);
    }
    if (!wrote_stereo_guest) {
        Videodec::CopyNV12Data((u8*)frame_buffer.frame_buffer, payload_capacity, frame,
                               height_align);
    }
    // Render resolution (bbport_movie.h): the decoded layout (chroma after the luma rows aligned
    // to 16), and with a copy scaled to the movie display size the frame is reported at that size:
    // the movie player's conversion shader spans the frame size it is given.
    const u64 base = (u64)frame_buffer.frame_buffer;
    BbMovie::RecordFrame(base, (u32)frame.width, (u32)frame.height, Common::AlignUp<u32>(frame.width, 64),
                         Common::AlignUp<u32>(frame.height, height_align));
    u32 shown_width = (u32)frame.width, shown_height = (u32)frame.height;
    u32 shown_align = height_align; // the Deck's 720p fit (FitToMaxSize) aligns rows to 64
    const bool wrote_movie_copy = WriteMovieCopy(frame, base);
    if (wrote_movie_copy) {
        BbMovie::DisplaySize(shown_width, shown_height);
        shown_align = 16;
    }
    BbMovie::NoteStereoMovieFrame(stereo_mode != BbMovie::MovieStereoMode::Mono2D &&
                                  (wrote_stereo_guest || wrote_movie_copy));
    frame_buffer.is_accepted = true;

    const auto width = Common::AlignUp<u32>(shown_width, 16);
    const auto pitch = Common::AlignUp<u32>(shown_width, 64);
    const auto height = Common::AlignUp<u32>(shown_height, shown_align);
    // The picture info follows the decoded frame (its own size, not the display size).
    output_info.is_valid = true;
    output_info.is_error_frame = false;
    output_info.picture_count = 1; // TODO: 2 pictures for interlaced video
    output_info.codec_type = is_avc ? OrbisVideodec2CodecType::Avc : OrbisVideodec2CodecType::Hevc;
    output_info.frame_width = width;
    output_info.frame_pitch = pitch;
    output_info.frame_height = height;
    output_info.frame_buffer = frame_buffer.frame_buffer;
    output_info.frame_buffer_size = decoded_frame_size;

    // Only set frameFormat and framePitchInBytes if the game uses the newer struct version.
    if (output_info.this_size == sizeof(OrbisVideodec2OutputInfo)) {
        output_info.frame_format = 0;
        output_info.frame_pitch_in_bytes = pitch;
    }

    const u64 pts_data = ResolveOutputPts(frame.pts, frame.best_effort_timestamp, AV_NOPTS_VALUE,
                                          m_last_valid_pts);
    const u64 dts_data = (frame.pkt_dts == AV_NOPTS_VALUE || frame.pkt_dts < 0)
                             ? 0ULL
                             : static_cast<u64>(frame.pkt_dts);

    const auto populate_picture_info = [&](auto& picture_info) {
        picture_info = {};
        picture_info.is_valid = true;
        picture_info.pts_data = pts_data;
        picture_info.dts_data = dts_data;
        picture_info.attached_data = reinterpret_cast<u64>(frame.opaque);
        picture_info.frame_crop_top_offset = 0;
        picture_info.frame_crop_left_offset = 0;
        picture_info.frame_crop_right_offset = BbMovie::FrameCropOffset(width, shown_width);
        picture_info.frame_crop_bottom_offset = BbMovie::FrameCropOffset(height, shown_height);
    };

    u8* const picture_info_ptr =
        static_cast<u8*>(output_info.frame_buffer) + output_info.frame_buffer_size;
    if (is_avc) {
        populate_picture_info(*reinterpret_cast<OrbisVideodec2AvcPictureInfo*>(picture_info_ptr));
    } else {
        populate_picture_info(*reinterpret_cast<OrbisVideodec2HevcPictureInfo*>(picture_info_ptr));
    }
    return ORBIS_OK;
}

// Render resolution (BB_MOVIE_SIZE, bbport_movie.h; after BilalReloaded's Uncharted PC port): the
// frame also scaled to the display size the movie player reads it with, into the scratch frame
// of the game's frame buffer at base. Also handles live 3D Half-SBS / Full-SBS conversion and
// overwrites any pre-existing scratch frame when switching back to Mono2D mid-movie. True when written.
bool VdecDecoder::WriteMovieCopy(const AVFrame& frame, u64 base) {
    u32 width = 0, height = 0;
    if (!BbMovie::DisplaySize(width, height)) {
        return false;
    }
    // bbport: reject non-positive signed AVFrame dimensions before unsigned cast (#675, #940).
    if (frame.width <= 0 || frame.height <= 0) {
        return false;
    }
    const u32 src_w = static_cast<u32>(frame.width);
    const u32 src_h = static_cast<u32>(frame.height);
    const BbMovie::MovieStereoMode stereo_mode = GetDecoderStereoMode(this);
    const bool has_existing_scratch = BbMovie::HasScratchFrame(base);

    const bool use_full_sbs = stereo_mode == BbMovie::MovieStereoMode::FullSbs;
    const bool needs_cpu_scale = BbMovie::NeedsCpuScale(width, height, src_w, src_h);
    const bool full_sbs_benefits_from_scratch = use_full_sbs && (width > src_w || needs_cpu_scale);
    const bool needs_mono_or_half_scratch =
        !use_full_sbs && (needs_cpu_scale || has_existing_scratch);
    if (!full_sbs_benefits_from_scratch && !(use_full_sbs && has_existing_scratch) &&
        !needs_mono_or_half_scratch) {
        return false;
    }
    u8* dst = BbMovie::ScratchFrame(base);
    if (!dst) {
        return false;
    }
    const u32 pitch = BbMovie::ScaledPitch(), rows = BbMovie::ScaledRows();
    const u32 chroma_pitch = BbMovie::ScaledChromaPitch();
    const u64 luma_bytes = (u64)pitch * rows;
    const u64 bytes = BbMovie::ScaledFrameBytes();
    // Black (video range) around the picture.
    m_movie_copy.resize(bytes);
    u8* copy = m_movie_copy.data();
    u8* chroma = copy + luma_bytes;
    std::memset(copy, 16, luma_bytes);
    std::memset(chroma, 128, bytes - luma_bytes);

    // The movie keeps its own shape inside the display size: black bars at the top and bottom
    // (16:10) or at the sides (ultrawide) instead of a stretched picture.
    // bbport: reuse shared NV12-even-aligned ComputeMovieFitRect and reject degenerate 0-extent fits (#675, #940).
    const BbMovie::MovieFitRect fit = BbMovie::ComputeMovieFitRect(width, height, src_w, src_h);
    if (fit.width == 0u || fit.height == 0u) {
        return false;
    }
    const u32 fit_width = fit.width, fit_height = fit.height;
    const u32 left = fit.left, top = fit.top;

    if (stereo_mode != BbMovie::MovieStereoMode::Mono2D) {
        const u32 half_canvas_w = BbMovie::AlignEvenExtent(width / 2u);
        const u32 eye_fit_w = BbMovie::AlignEvenExtent(fit_width / 2u);
        if (half_canvas_w == 0u || eye_fit_w == 0u || eye_fit_w > half_canvas_w ||
            half_canvas_w * 2u > width) {
            return false;
        }
        const u32 eye_left = BbMovie::AlignEvenExtent((half_canvas_w - eye_fit_w) / 2u);
        const u32 scale_dst_w =
            (stereo_mode == BbMovie::MovieStereoMode::FullSbs) ? eye_fit_w : (eye_fit_w * 2u);
        const std::uint8_t* src_y_ptr = frame.data[0];
        int src_y_stride = frame.linesize[0];
        const std::uint8_t* src_uv_ptr = frame.data[1];
        int src_uv_stride = frame.linesize[1];
        if (scale_dst_w != src_w || fit_height != src_h) {
            if (!m_scaled) {
                m_scaled = av_frame_alloc();
            }
            if (!m_scaled) {
                return false;
            }
            if (static_cast<u32>(m_scaled->width) != scale_dst_w ||
                static_cast<u32>(m_scaled->height) != fit_height) {
                av_frame_unref(m_scaled);
                m_scaled->format = AV_PIX_FMT_NV12;
                m_scaled->width = static_cast<int>(scale_dst_w);
                m_scaled->height = static_cast<int>(fit_height);
                if (av_frame_get_buffer(m_scaled, 0) < 0) {
                    av_frame_unref(m_scaled);
                    return false;
                }
            }
            SwsContext* scale_ctx =
                m_scale_cache.Get(frame.width, frame.height, AV_PIX_FMT_NV12,
                                  static_cast<int>(scale_dst_w), static_cast<int>(fit_height),
                                  AV_PIX_FMT_NV12, SWS_BICUBIC);
            if (!scale_ctx || sws_scale(scale_ctx, frame.data, frame.linesize, 0, frame.height,
                                        m_scaled->data, m_scaled->linesize) < 0) {
                return false;
            }
            src_y_ptr = m_scaled->data[0];
            src_y_stride = m_scaled->linesize[0];
            src_uv_ptr = m_scaled->data[1];
            src_uv_stride = m_scaled->linesize[1];
        }
        if (!BbMovie::ConvertNv12ToSbs(src_y_ptr, src_y_stride, src_uv_ptr, src_uv_stride,
                                       scale_dst_w, fit_height,
                                       copy + static_cast<u64>(top) * pitch + eye_left,
                                       static_cast<int>(pitch),
                                       chroma + static_cast<u64>(top / 2u) * chroma_pitch +
                                           eye_left,
                                       static_cast<int>(chroma_pitch), stereo_mode,
                                       BbMovie::MovieStereoDepth())) {
            return false;
        }
        if (half_canvas_w > eye_fit_w) {
            const u32 right_src_x = eye_left + eye_fit_w;
            const u32 right_dst_x = half_canvas_w + eye_left;
            const u32 gap_bytes = right_dst_x - right_src_x;
            for (u32 y = 0; y < fit_height; ++y) {
                u8* const row = copy + static_cast<u64>(top + y) * pitch;
                std::memmove(row + right_dst_x, row + right_src_x, eye_fit_w);
                std::memset(row + right_src_x, 16, gap_bytes);
            }
            for (u32 cy = 0; cy < fit_height / 2u; ++cy) {
                u8* const crow = chroma + static_cast<u64>(top / 2u + cy) * chroma_pitch;
                std::memmove(crow + right_dst_x, crow + right_src_x, eye_fit_w);
                std::memset(crow + right_src_x, 128, gap_bytes);
            }
        }
    } else {
        if (!m_scaled) {
            m_scaled = av_frame_alloc();
        }
        if (!m_scaled) {
            return false;
        }
        if ((u32)m_scaled->width != fit_width || (u32)m_scaled->height != fit_height) {
            av_frame_unref(m_scaled);
            m_scaled->format = AV_PIX_FMT_NV12;
            m_scaled->width = (int)fit_width;
            m_scaled->height = (int)fit_height;
            if (av_frame_get_buffer(m_scaled, 0) < 0) {
                av_frame_unref(m_scaled);
                return false;
            }
        }
        SwsContext* scale_ctx = m_scale_cache.Get(frame.width, frame.height, AV_PIX_FMT_NV12,
                                                  (int)fit_width, (int)fit_height, AV_PIX_FMT_NV12,
                                                  SWS_BICUBIC);
        if (!scale_ctx || sws_scale(scale_ctx, frame.data, frame.linesize, 0, frame.height,
                                    m_scaled->data, m_scaled->linesize) < 0) {
            return false;
        }
        for (u32 y = 0; y < fit_height; ++y) {
            std::memcpy(copy + (u64)(top + y) * pitch + left,
                        m_scaled->data[0] + (u64)y * m_scaled->linesize[0], fit_width);
            if (y < fit_height / 2) {
                std::memcpy(chroma + (u64)(top / 2 + y) * chroma_pitch + left,
                            m_scaled->data[1] + (u64)y * m_scaled->linesize[1], fit_width);
            }
        }
    }
    // The rows up to the aligned height repeat the last one (sampling at the bottom edge reads
    // them at heights that aren't a multiple of 16, e.g. 1620).
    for (u32 y = height; y < rows; ++y) {
        std::memcpy(copy + (u64)y * pitch, copy + (u64)(height - 1) * pitch, width);
    }
    for (u32 y = height / 2; y < rows / 2; ++y) {
        std::memcpy(chroma + (u64)y * chroma_pitch, chroma + (u64)(height / 2 - 1) * chroma_pitch,
                    width);
    }
    // The GPU caches learn of the new frame explicitly (one write through the backing view, no
    // page faults per row). Invalidated before (any GPU copy of these pages goes back first)
    // and after the write.
    auto* memory = Core::Memory::Instance();
    const VAddr address = reinterpret_cast<VAddr>(dst);
    memory->InvalidateMemory(address, bytes);
    if (!memory->TryWriteBacking(dst, copy, bytes)) {
        std::memcpy(dst, copy, bytes);
    }
    memory->InvalidateMemory(address, bytes);
    return true;
}

s32 VdecDecoder::Reset() {
    std::scoped_lock lock{m_decoder_mutex};
    avcodec_flush_buffers(m_codec_context);
    m_last_valid_pts = 0;
    BbMovie::NoteStereoMovieFrame(false);
    return ORBIS_OK;
}

AVFrame* VdecDecoder::FitToMaxSize(AVFrame& frame) {
    // The frame handed over has the decoder's maximum size. The collection's movie shader in its
    // 720p mode samples the picture at 720p/1080p of each screen position from the top left
    // (its 1080p movies were made for 1080p): the picture is scaled to that share of the frame,
    // top left, the rest black, and comes out full screen.
    const u32 width = m_max_width & ~1u;
    const u32 height = m_max_height & ~1u;
    if (width == 0 || height == 0 || frame.width <= 0 || frame.height <= 0) {
        return nullptr;
    }
    // Rounded up to even sizes: the shader reaches 1280 * 2/3 = 853.3 (852 left a bright line
    // at the right edge of the screen).
    const auto share = [](u32 size, int full) {
        const u64 span = u64(size) * size;
        return std::min<u32>(size, u32((span + u32(full) - 1) / u32(full) + 1) & ~1u);
    };
    const u32 pic_width = share(width, frame.width);
    const u32 pic_height = share(height, frame.height);
    if (pic_width == 0 || pic_height == 0) {
        return nullptr;
    }
    static bool logged = false;
    if (!logged) {
        logged = true;
        std::printf("Videodec2: %dx%d frames as %ux%u pictures in %ux%u frames\n", frame.width,
                    frame.height, pic_width, pic_height, width, height);
    }
    AVFrame* fitted = Videodec::AllocNV12FrameFrom(frame, int(width), int(height), false, false);
    if (!fitted) {
        return nullptr;
    }
    if (!fitted->data[0] || !fitted->data[1]) {
        av_frame_free(&fitted);
        return nullptr;
    }
    for (u32 y = 0; y < height; ++y) {
        std::memset(fitted->data[0] + static_cast<std::ptrdiff_t>(y) * fitted->linesize[0], 16,
                    width); // black
    }
    for (u32 y = 0; y < height / 2; ++y) {
        std::memset(fitted->data[1] + static_cast<std::ptrdiff_t>(y) * fitted->linesize[1], 128,
                    width);
    }
    SwsContext* fit_ctx = m_fit_cache.Get(frame.width, frame.height, AV_PIX_FMT_NV12,
                                          int(pic_width), int(pic_height), AV_PIX_FMT_NV12,
                                          SWS_BILINEAR);
    if (!fit_ctx || sws_scale(fit_ctx, frame.data, frame.linesize, 0, frame.height, fitted->data,
                              fitted->linesize) < 0) {
        av_frame_free(&fitted);
        return nullptr;
    }
    return fitted;
}

AVFrame* VdecDecoder::ConvertNV12Frame(AVFrame& frame) {
    int err = 0;
    AVFrame* nv12_frame = Videodec::ConvertFrameToNV12(
        frame,
        [&](int sw, int sh, int sfmt, int dw, int dh, int dfmt, int sflags) {
            return m_sws_cache.Get(sw, sh, sfmt, dw, dh, dfmt, sflags);
        },
        &err);
    if (!nv12_frame) {
        LOG_ERROR(Lib_Vdec2, "Could not convert to NV12: {}", av_err2str(err));
    }
    return nv12_frame;
}

void GameResolution(s32& width, s32& height) {
    u32 w = 0, h = 0;
    BbMovie::GameResolution(w, h);
    width = static_cast<s32>(w);
    height = static_cast<s32>(h);
}

} // namespace Libraries::Videodec2
