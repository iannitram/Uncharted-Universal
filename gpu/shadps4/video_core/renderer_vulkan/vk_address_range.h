// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <algorithm>
#include <cstddef>

#include "common/types.h"

namespace Vulkan {

/// Inclusive-exclusive guest address interval `[base, end)`.
struct AddressRange {
    VAddr base = 0;
    VAddr end = 0;

    [[nodiscard]] constexpr u64 Size() const noexcept {
        return end - base;
    }

    constexpr bool operator==(const AddressRange&) const noexcept = default;
};

/// Sorts `ranges` by `base` and merges overlapping or contiguous intervals into `merged`.
/// Existing contents of `merged` are cleared before populating.
template <typename RangeVec, typename OutVec>
void MergeAddressRanges(RangeVec& ranges, OutVec& merged) {
    merged.clear();
    if (ranges.empty()) {
        return;
    }
    std::ranges::sort(ranges, [](const auto& lhs, const auto& rhs) {
        return lhs.base < rhs.base;
    });
    for (const auto& range : ranges) {
        if (merged.empty() || merged.back().end < range.base) {
            merged.emplace_back(range.base, range.end);
        } else {
            merged.back().end = std::max(merged.back().end, range.end);
        }
    }
}

/// Returns the index in a sorted, merged `AddressRange` list covering `base`, or `merged.size()`
/// if none matches.
template <typename RangeVec>
[[nodiscard]] std::size_t FindAddressRangeIndex(const RangeVec& merged, VAddr base) {
    const auto it = std::ranges::find_if(merged, [base](const auto& range) {
        return base >= range.base && base < range.end;
    });
    return static_cast<std::size_t>(it - merged.begin());
}

} // namespace Vulkan
