// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Host page size & mprotect range alignment helpers for 16 KiB Apple Silicon pages (#906).
// How it fits: Included by gpu/shadps4/video_core/page_manager.cpp and tests/test_route_a_metal.cpp.
// What to read next: gpu/shadps4/video_core/page_manager.cpp and gpu/shadps4/video_core/buffer_cache/region_definitions.h.
#pragma once

#include <cstddef>
#include <cstdint>
#include <utility>

#ifndef _WIN32
#include <unistd.h>
#endif

namespace BbPageAlign {

/// Returns the runtime OS page size in bytes (16384 on Apple Silicon macOS, 4096 on x86-64).
inline std::size_t HostPageSize() noexcept {
#ifdef _WIN32
    return 4096;
#else
    static const std::size_t size = []() -> std::size_t {
        const long v = ::sysconf(_SC_PAGESIZE);
        return (v > 0 && (static_cast<std::size_t>(v) & (static_cast<std::size_t>(v) - 1)) == 0)
                   ? static_cast<std::size_t>(v)
                   : 4096;
    }();
    return size;
#endif
}

/// Aligns `[address, address + size)` outward to `page_size` (a power of two) so `mprotect`
/// never fails with EINVAL on 16 KiB Apple Silicon hosts (#906).
inline std::pair<std::uint64_t, std::size_t> AlignProtectRange(std::uint64_t address,
                                                               std::size_t size,
                                                               std::size_t page_size) noexcept {
    if (size == 0 || page_size == 0 || (page_size & (page_size - 1)) != 0) {
        return {address, size};
    }
    const std::uint64_t mask = static_cast<std::uint64_t>(page_size - 1);
    const std::uint64_t start = address & ~mask;
    const std::uint64_t end_raw =
        (UINT64_MAX - address < size) ? UINT64_MAX : (address + static_cast<std::uint64_t>(size));
    const std::uint64_t end =
        (UINT64_MAX - end_raw < mask) ? (UINT64_MAX & ~mask) : ((end_raw + mask) & ~mask);
    return {start, static_cast<std::size_t>(end - start)};
}

} // namespace BbPageAlign
