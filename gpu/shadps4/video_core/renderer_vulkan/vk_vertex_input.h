// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <span>
#include <type_traits>

#include "common/types.h"
#include "shader_recompiler/frontend/fetch_shader.h"
#include "video_core/amdgpu/resource.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {

/// Builds Vulkan vertex attribute/binding descriptions (and optional divisor entries and raw
/// guest V# descriptors) from a fetch shader and vertex stage info.
///
/// `resolve_format(data_fmt, num_fmt)` maps an AMD buffer format pair to `vk::Format`.
/// When `abort_on_unknown` is false, an `eUndefined` result for a non-invalid data format stops
/// immediately and returns false so speculative workers can defer to the GPU thread.
template <typename Attribute, typename Binding, typename AttrVec, typename BindVec,
          typename DivisorVec, typename BufferVec, typename FormatResolver>
bool BuildVertexInputDescriptors(std::span<const Shader::Gcn::VertexAttribute> fetch_attribs,
                                 const Shader::Info& vs_info, u32 step_rate_0, u32 step_rate_1,
                                 AttrVec& attributes, BindVec& bindings, DivisorVec* divisors,
                                 BufferVec& guest_buffers, FormatResolver&& resolve_format,
                                 bool abort_on_unknown = true) {
    using InstanceIdType = Shader::Gcn::VertexAttribute::InstanceIdType;
    for (const auto& attrib : fetch_attribs) {
        const auto step_rate = attrib.GetStepRate();
        const auto buffer = attrib.GetSharp(vs_info);
        const vk::Format format = resolve_format(buffer.GetDataFmt(), buffer.GetNumberFmt());
        if (!abort_on_unknown && format == vk::Format::eUndefined &&
            buffer.GetDataFmt() != AmdGpu::DataFormat::FormatInvalid) {
            return false;
        }
        attributes.push_back(Attribute{
            .location = attrib.semantic,
            .binding = attrib.semantic,
            .format = format,
            .offset = 0,
        });
        bindings.push_back(Binding{
            .binding = attrib.semantic,
            .stride = buffer.GetStride(),
            .inputRate = step_rate == InstanceIdType::None ? vk::VertexInputRate::eVertex
                                                           : vk::VertexInputRate::eInstance,
        });
        const u32 divisor = step_rate == InstanceIdType::OverStepRate0
                                ? step_rate_0
                                : (step_rate == InstanceIdType::OverStepRate1 ? step_rate_1 : 1u);
        if constexpr (std::is_same_v<Binding, vk::VertexInputBindingDescription2EXT>) {
            bindings.back().divisor = divisor;
        } else if (divisors && step_rate != InstanceIdType::None) {
            divisors->push_back(vk::VertexInputBindingDivisorDescriptionEXT{
                .binding = attrib.semantic,
                .divisor = divisor,
            });
        }
        guest_buffers.push_back(buffer);
    }
    return true;
}

} // namespace Vulkan
