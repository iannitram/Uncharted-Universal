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

/// `height_alignment`: rows the luma plane is padded to (the chroma plane follows it).
void CopyNV12Data(u8* dst, u64 max_size, const AVFrame& src, u32 height_alignment = 16,
                  u32 pitch_alignment = 64);

} // namespace Libraries::Videodec
