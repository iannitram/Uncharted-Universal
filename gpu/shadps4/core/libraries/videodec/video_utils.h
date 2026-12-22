// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstddef>
#include <cstring>

#include "common/alignment.h"
#include "common/types.h"

struct AVFrame;

namespace Libraries::Videodec {

/// Copies NV12 luma and interleaved chroma planes into `dst` with aligned pitch and height.
/// Returns false if `dst` is too small for the aligned output or parameters are invalid;
/// empty frames (`width <= 0` or `height <= 0`) are a safe no-op returning true.
inline bool CopyNV12Planes(u8* dst, u64 max_size, const u8* luma_src, int luma_linesize,
                           const u8* chroma_src, int chroma_linesize, int width, int height,
                           u32 height_alignment = 16, u32 pitch_alignment = 64) {
    if (width <= 0 || height <= 0) {
        return true;
    }
    if (!dst || !luma_src || !chroma_src || height_alignment == 0 || pitch_alignment == 0) {
        return false;
    }

    const s64 luma_abs = luma_linesize < 0 ? -static_cast<s64>(luma_linesize)
                                           : static_cast<s64>(luma_linesize);
    const s64 chroma_abs = chroma_linesize < 0 ? -static_cast<s64>(chroma_linesize)
                                               : static_cast<s64>(chroma_linesize);
    if (luma_abs < width || chroma_abs < width) {
        return false;
    }

    const u32 src_width = static_cast<u32>(width);
    const u32 src_height = static_cast<u32>(height);
    const u32 dst_pitch = Common::AlignUp<u32>(src_width, pitch_alignment);
    const u32 dst_height = Common::AlignUp<u32>(src_height, height_alignment);
    if (dst_pitch < src_width || dst_height < src_height) {
        return false;
    }

    const u32 src_chroma_height = src_height / 2;
    const u32 dst_chroma_height = dst_height / 2;

    const u64 luma_size = static_cast<u64>(dst_pitch) * dst_height;
    const u64 chroma_size = static_cast<u64>(dst_pitch) * dst_chroma_height;
    if (luma_size > max_size || chroma_size > max_size - luma_size) {
        return false;
    }

    u8* const luma_dst = dst;
    u8* const chroma_dst = dst + static_cast<std::size_t>(luma_size);

    const bool can_flat_copy = src_width == dst_pitch &&
                               luma_linesize == static_cast<int>(dst_pitch) &&
                               chroma_linesize == static_cast<int>(dst_pitch);
    if (can_flat_copy) {
        std::memcpy(luma_dst, luma_src, static_cast<std::size_t>(src_width) * src_height);
        std::memcpy(chroma_dst, chroma_src,
                    static_cast<std::size_t>(src_width) * src_chroma_height);
    } else {
        for (u32 y = 0; y < src_height; ++y) {
            std::memcpy(luma_dst + static_cast<std::size_t>(y) * dst_pitch,
                        luma_src + static_cast<std::ptrdiff_t>(y) * luma_linesize, src_width);
        }
        for (u32 y = 0; y < src_chroma_height; ++y) {
            std::memcpy(chroma_dst + static_cast<std::size_t>(y) * dst_pitch,
                        chroma_src + static_cast<std::ptrdiff_t>(y) * chroma_linesize, src_width);
        }
    }

    if (src_height != dst_height) {
        // Extend the data vertically to the crop space
        const u32 ly = src_height - 1;
        for (u32 y = src_height; y < dst_height; ++y) {
            std::memcpy(luma_dst + static_cast<std::size_t>(y) * dst_pitch,
                        luma_src + static_cast<std::ptrdiff_t>(ly) * luma_linesize, src_width);
        }
        if (src_chroma_height > 0) {
            const u32 cy = src_chroma_height - 1;
            for (u32 y = src_chroma_height; y < dst_chroma_height; ++y) {
                std::memcpy(chroma_dst + static_cast<std::size_t>(y) * dst_pitch,
                            chroma_src + static_cast<std::ptrdiff_t>(cy) * chroma_linesize,
                            src_width);
            }
        }
    }

    return true;
}

/// Converts planar YUV420P planes into semi-planar NV12 planes (copies Y and interleaves U/V).
/// Returns false if dimensions are negative or pointers/linesizes are invalid; empty frames
/// (`width == 0` or `height == 0`) are a safe no-op returning true.
inline bool ConvertYUV420PToNV12Planes(u8* dst_y, int dst_y_linesize, u8* dst_uv,
                                       int dst_uv_linesize, const u8* src_y, int src_y_linesize,
                                       const u8* src_u, int src_u_linesize, const u8* src_v,
                                       int src_v_linesize, int width, int height) {
    if (width < 0 || height < 0) {
        return false;
    }
    if (width == 0 || height == 0) {
        return true;
    }
    if (!dst_y || !dst_uv || !src_y || !src_u || !src_v) {
        return false;
    }
    const int chroma_w = (width / 2) + (width & 1);
    const int chroma_h = (height / 2) + (height & 1);
    const s64 uv_row_bytes = static_cast<s64>(chroma_w) * 2;
    const auto abs_stride = [](int s) -> s64 {
        return s < 0 ? -static_cast<s64>(s) : static_cast<s64>(s);
    };
    if (abs_stride(dst_y_linesize) < width || abs_stride(src_y_linesize) < width ||
        abs_stride(dst_uv_linesize) < uv_row_bytes || abs_stride(src_u_linesize) < chroma_w ||
        abs_stride(src_v_linesize) < chroma_w) {
        return false;
    }

    for (int y = 0; y < height; ++y) {
        std::memcpy(dst_y + static_cast<std::ptrdiff_t>(y) * dst_y_linesize,
                    src_y + static_cast<std::ptrdiff_t>(y) * src_y_linesize,
                    static_cast<std::size_t>(width));
    }
    for (int y = 0; y < chroma_h; ++y) {
        const u8* u = src_u + static_cast<std::ptrdiff_t>(y) * src_u_linesize;
        const u8* v = src_v + static_cast<std::ptrdiff_t>(y) * src_v_linesize;
        u8* uv = dst_uv + static_cast<std::ptrdiff_t>(y) * dst_uv_linesize;
        for (int x = 0; x < chroma_w; ++x) {
            const std::size_t dst_idx = static_cast<std::size_t>(x) * 2;
            uv[dst_idx] = u[x];
            uv[dst_idx + 1] = v[x];
        }
    }
    return true;
}

/// `height_alignment`: rows the luma plane is padded to (the chroma plane follows it).
void CopyNV12Data(u8* dst, u64 max_size, const AVFrame& src, u32 height_alignment = 16,
                  u32 pitch_alignment = 64);

} // namespace Libraries::Videodec

#ifdef VIDEODEC_ENABLE_FFMPEG_UTILS
#include <algorithm>
#include <thread>

namespace Libraries::Videodec {

/// Allocates and initializes a multi-threaded SwsContext, falling back to sws_getContext.
inline SwsContext* CreateSwsContext(int sw, int sh, int sfmt, int dw, int dh, int dfmt,
                                    int sflags) {
    SwsContext* ctx = sws_alloc_context();
    if (ctx) {
        const unsigned hw_threads = std::thread::hardware_concurrency();
        const int threads =
            static_cast<int>(std::clamp(hw_threads ? hw_threads : 4u, 1u, 4u));
        av_opt_set_int(ctx, "threads", threads, 0);
        av_opt_set_int(ctx, "srcw", sw, 0);
        av_opt_set_int(ctx, "srch", sh, 0);
        av_opt_set_int(ctx, "src_format", sfmt, 0);
        av_opt_set_int(ctx, "dstw", dw, 0);
        av_opt_set_int(ctx, "dsth", dh, 0);
        av_opt_set_int(ctx, "dst_format", dfmt, 0);
        av_opt_set_int(ctx, "sws_flags", sflags, 0);
        if (sws_init_context(ctx, nullptr, nullptr) < 0) {
            sws_freeContext(ctx);
            ctx = nullptr;
        }
    }
    if (!ctx) {
        ctx = sws_getContext(sw, sh, static_cast<AVPixelFormat>(sfmt), dw, dh,
                             static_cast<AVPixelFormat>(dfmt), sflags, nullptr, nullptr, nullptr);
    }
    return ctx;
}

/// Allocates an NV12 AVFrame with metadata copied from `src` and backs it with frame buffers.
inline AVFrame* AllocNV12FrameFrom(const AVFrame& src, int width, int height,
                                   bool clamp_negative_dts = true, bool copy_crop = true) {
    AVFrame* nv12_frame = av_frame_alloc();
    if (!nv12_frame) {
        return nullptr;
    }
    nv12_frame->best_effort_timestamp = src.best_effort_timestamp;
    nv12_frame->pts = src.pts;
    nv12_frame->pkt_dts = (clamp_negative_dts && src.pkt_dts < 0) ? 0 : src.pkt_dts;
    nv12_frame->format = AV_PIX_FMT_NV12;
    nv12_frame->width = width;
    nv12_frame->height = height;
    nv12_frame->sample_aspect_ratio = src.sample_aspect_ratio;
    nv12_frame->opaque = src.opaque;
    if (copy_crop) {
        nv12_frame->crop_top = src.crop_top;
        nv12_frame->crop_bottom = src.crop_bottom;
        nv12_frame->crop_left = src.crop_left;
        nv12_frame->crop_right = src.crop_right;
    }
    if (av_frame_get_buffer(nv12_frame, 0) < 0) {
        av_frame_free(&nv12_frame);
        return nullptr;
    }
    return nv12_frame;
}

/// Converts `frame` into a newly allocated NV12 AVFrame using a direct YUV420P->NV12 fast path
/// when possible and falling back to `get_sws` + `sws_scale` for other pixel formats.
template <class GetSwsFn>
inline AVFrame* ConvertFrameToNV12(const AVFrame& frame, GetSwsFn&& get_sws,
                                   int* out_err = nullptr) {
    if (out_err) {
        *out_err = 0;
    }
    AVFrame* nv12_frame = AllocNV12FrameFrom(frame, frame.width, frame.height);
    if (!nv12_frame) {
        if (out_err) {
            *out_err = -1;
        }
        return nullptr;
    }

    if (frame.format == AV_PIX_FMT_YUV420P) {
        if (ConvertYUV420PToNV12Planes(nv12_frame->data[0], nv12_frame->linesize[0],
                                       nv12_frame->data[1], nv12_frame->linesize[1], frame.data[0],
                                       frame.linesize[0], frame.data[1], frame.linesize[1],
                                       frame.data[2], frame.linesize[2], frame.width,
                                       frame.height)) {
            return nv12_frame;
        }
    }

    SwsContext* sws_ctx = get_sws(frame.width, frame.height, frame.format, nv12_frame->width,
                                  nv12_frame->height, AV_PIX_FMT_NV12, SWS_FAST_BILINEAR);
    const int res = sws_ctx ? sws_scale(sws_ctx, frame.data, frame.linesize, 0, frame.height,
                                        nv12_frame->data, nv12_frame->linesize)
                            : -1;
    if (res < 0) {
        if (out_err) {
            *out_err = res;
        }
        av_frame_free(&nv12_frame);
        return nullptr;
    }

    return nv12_frame;
}

} // namespace Libraries::Videodec
#endif // VIDEODEC_ENABLE_FFMPEG_UTILS
