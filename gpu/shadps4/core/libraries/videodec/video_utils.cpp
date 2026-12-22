// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "video_utils.h"

#include "common/assert.h"

#include <libavutil/frame.h>

namespace Libraries::Videodec {

void CopyNV12Data(u8* dst, u64 max_size, const AVFrame& src, u32 height_alignment,
                  u32 pitch_alignment) {
    const bool ok = CopyNV12Planes(dst, max_size, src.data[0], src.linesize[0], src.data[1],
                                   src.linesize[1], src.width, src.height, height_alignment,
                                   pitch_alignment);
    ASSERT(ok);
}

} // namespace Libraries::Videodec
