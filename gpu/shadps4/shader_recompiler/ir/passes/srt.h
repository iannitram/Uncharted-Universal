// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <boost/container/set.hpp>
#include <boost/container/small_vector.hpp>
#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <vector>
#include "common/types.h"

namespace Serialization {
struct Archive;
}

namespace Shader {

using PFN_SrtWalker = void PS4_SYSV_ABI (*)(const u32* /*user_data*/, u32* /*flat_dst*/);
PFN_SrtWalker RegisterWalkerCode(const u8* ptr, size_t size);

// bbport: a ReadConst whose offset varies per lane (a constant block's pointer plus a per-pixel
// offset, as addr64 buffer loads compute it) reads a window of the block's first dwords that the
// walker copies to the flat buffer; its flags are the window's start with this bit.
constexpr u32 ReadConstWindowFlag = 1u << 16;
/// bbport: a window of ReadConstSmallWindowDwords only (the flat buffer had no room for more).
constexpr u32 ReadConstSmallWindowFlag = 1u << 17;
constexpr u32 ReadConstSmallWindowDwords = 256;

/// bbport: dwords of a ReadConst window. 256 held ~4 lights of U2's tiled lighting compute
/// shader (56 dwords each, up to 128 lights): the others read the window's last dword, passed
/// culling everywhere and lit every pixel (too bright, and ~26 ms a frame at a lamp-heavy view
/// instead of ~2). 8192 dwords (32 KiB) hold them all; few shaders use windows (7 binds a frame
/// in U2). BB_READCONST_WINDOW_DWORDS=N sets it (256: as before); the shader cache is rebuilt
/// when it changes (ShaderBinaryVersion).
inline u32 ReadConstWindowDwords() {
    static const u32 dwords = [] {
        const char* env = std::getenv("BB_READCONST_WINDOW_DWORDS");
        const u32 n = env ? u32(std::strtoul(env, nullptr, 10)) : 8192u;
        return n < ReadConstSmallWindowDwords ? ReadConstSmallWindowDwords
                                              : std::min<u32>(n, 32768u);
    }();
    return dwords;
}

/// Portable no-JIT SRT walker instruction (#894) for ARM64 (Apple Silicon / Android) and host
/// testing. Reads a 64-bit guest pointer from `(flat_dst[src_ptr_lo_dw], flat_dst[src_ptr_hi_dw])`
/// (allowing non-adjacent nested ReadConst lo/hi slots) and copies `count_dw` dwords from
/// `ptr + src_off_dw * 4` into `flat_dst + dst_off_dw`. If the 64-bit pointer is null/low
/// (`< 0x10000`), zeroes the destination dwords cleanly without faulting or requiring W^X JIT.
struct SrtOp {
    u32 src_ptr_lo_dw{}; ///< flat_dst dword index holding pointer bits [31:0]
    u32 src_ptr_hi_dw{}; ///< flat_dst dword index holding pointer bits [63:32]
    u32 src_off_dw{};    ///< dword offset from that pointer
    u32 dst_off_dw{};    ///< destination dword index in flat_dst
    u32 count_dw{};      ///< number of dwords to copy (1 for scalar, or window size)
};

inline void ExecutePortableSrtWalker(const std::vector<SrtOp>& ops, const u32* user_data,
                                     u32* flat_dst, u32 flat_size_dw) noexcept {
    (void)user_data; // user_data[0..16) already copied into flat_dst[0..16) by RefreshFlatBuf
    for (const SrtOp& op : ops) {
        if (op.dst_off_dw >= flat_size_dw || op.count_dw == 0 ||
            op.count_dw > flat_size_dw - op.dst_off_dw) {
            continue;
        }
        if (op.src_ptr_lo_dw >= flat_size_dw || op.src_ptr_hi_dw >= flat_size_dw) {
            std::memset(flat_dst + op.dst_off_dw, 0, size_t(op.count_dw) * sizeof(u32));
            continue;
        }
        const u64 ptr =
            u64(flat_dst[op.src_ptr_lo_dw]) | (u64(flat_dst[op.src_ptr_hi_dw]) << 32);
        if (ptr < 0x10000ull) {
            std::memset(flat_dst + op.dst_off_dw, 0, size_t(op.count_dw) * sizeof(u32));
            continue;
        }
        const auto* src = reinterpret_cast<const u32*>(
            static_cast<uintptr_t>(ptr + u64(op.src_off_dw) * sizeof(u32)));
        std::memcpy(flat_dst + op.dst_off_dw, src, size_t(op.count_dw) * sizeof(u32));
    }
}

struct PersistentSrtInfo {
    // Special case when fetch shader uses step rates.
    struct SrtSharpReservation {
        u32 sgpr_base;
        u32 dword_offset;
        u32 num_dwords;
    };

    PFN_SrtWalker walker_func{};
    size_t walker_func_size{};
    u32 flattened_bufsize_dw = 16; // NumUserDataRegs
    std::vector<SrtOp> portable_ops{};

    void Serialize(Serialization::Archive& ar) const;
    bool Deserialize(Serialization::Archive& ar);
};

} // namespace Shader
