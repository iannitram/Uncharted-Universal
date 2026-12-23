// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <array>
#include <bit>
#include <cstring>
#include <optional>

#include "video_core/amdgpu/regs_texture.h"
#include "video_core/amdgpu/resource.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {
class Instance;
}

namespace VideoCore {

// bbport: custom border color helpers, deterministic SamplerKey, and extra_lod_bias support (Refs #843).
[[nodiscard]] inline bool UsesCustomBorderColor(const AmdGpu::Sampler& sampler) noexcept {
    return sampler.border_color_type == AmdGpu::BorderColor::Custom;
}

/// Safely resolves the 16-byte RGBA float custom border color entry referenced by `sampler` and
/// `border_color_base`. Returns `std::nullopt` when `sampler` does not request a custom border
/// color, `custom_border_supported` is false, `border_color_base` is null, or the target 16-byte
/// range lies outside valid/mapped guest GPU memory.
[[nodiscard]] std::optional<std::array<float, 4>> ResolveCustomBorderColor(
    const AmdGpu::Sampler& sampler, AmdGpu::BorderColorBuffer border_color_base,
    bool custom_border_supported = true) noexcept;

/// Deterministic cache/memo key for `TextureCache::GetSampler`.
/// Non-custom border samplers always leave `has_custom_border == false` and
/// `custom_border_rgba == {0, 0, 0, 0}` so `ta_bc_base` changes cause zero spurious cache misses.
/// Custom border samplers include `has_custom_border` and the bitwise `u32[4]` representation of
/// the resolved RGBA floats (`std::bit_cast`) so `+0.0f`/`-0.0f`/`NaN` equality and hashing are
/// deterministic.
struct SamplerKey {
    AmdGpu::Sampler sampler{};
    u32 bias_bits = 0;
    bool is_depth = false;
    bool has_custom_border = false;
    std::array<u32, 4> custom_border_rgba{};

    [[nodiscard]] bool operator==(const SamplerKey& other) const noexcept {
        return bias_bits == other.bias_bits && is_depth == other.is_depth &&
               has_custom_border == other.has_custom_border &&
               custom_border_rgba == other.custom_border_rgba &&
               std::memcmp(&sampler, &other.sampler, sizeof(sampler)) == 0;
    }

    [[nodiscard]] u64 Hash() const noexcept;
};

struct SamplerKeyHash {
    [[nodiscard]] size_t operator()(const SamplerKey& key) const noexcept {
        return static_cast<size_t>(key.Hash());
    }
};

[[nodiscard]] inline SamplerKey BuildSamplerKey(
    const AmdGpu::Sampler& sampler, bool is_depth, float extra_lod_bias,
    const std::optional<std::array<float, 4>>& custom_border_color) noexcept {
    SamplerKey key{};
    key.sampler = sampler;
    key.bias_bits = std::bit_cast<u32>(extra_lod_bias);
    key.is_depth = is_depth;
    if (custom_border_color.has_value()) {
        key.has_custom_border = true;
        key.custom_border_rgba = std::bit_cast<std::array<u32, 4>>(*custom_border_color);
    }
    return key;
}

[[nodiscard]] inline SamplerKey ResolveSamplerKey(const AmdGpu::Sampler& sampler,
                                                  AmdGpu::BorderColorBuffer border_color_base,
                                                  bool is_depth, float extra_lod_bias = 0.0f,
                                                  bool custom_border_supported = true) noexcept {
    return BuildSamplerKey(
        sampler, is_depth, extra_lod_bias,
        ResolveCustomBorderColor(sampler, border_color_base, custom_border_supported));
}

class Sampler {
public:
    explicit Sampler(const Vulkan::Instance& instance, const AmdGpu::Sampler& sampler,
                     const AmdGpu::BorderColorBuffer border_color_base, bool is_depth,
                     float extra_lod_bias = 0.0f);
    explicit Sampler(const Vulkan::Instance& instance, const AmdGpu::Sampler& sampler,
                     const AmdGpu::BorderColorBuffer border_color_base, bool is_depth,
                     float extra_lod_bias,
                     const std::optional<std::array<float, 4>>& resolved_custom_border);
    ~Sampler();

    Sampler(const Sampler&) = delete;
    Sampler& operator=(const Sampler&) = delete;

    Sampler(Sampler&&) = default;
    Sampler& operator=(Sampler&&) = default;

    vk::Sampler Handle() const noexcept {
        return *handle;
    }

    size_t lru_id{};

private:
    vk::UniqueSampler handle;
};

} // namespace VideoCore
