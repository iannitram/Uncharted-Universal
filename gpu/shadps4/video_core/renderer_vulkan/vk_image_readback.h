// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <functional>

#include "common/types.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {

class Instance;
class Scheduler;

/// Copies mip 0 (`width` x `height`, `size` bytes) of `image` in `src_layout` into a mapped host
/// VMA buffer, emits a Copy -> Host memory barrier, and invokes `on_complete(data, size)` on a
/// deferred priority operation once the GPU finishes before destroying the buffer.
///
/// If `cmdbuf` is non-null, commands are recorded directly into `cmdbuf`; otherwise they are
/// recorded via `scheduler.Record(...)`.
/// Returns false without allocating when `size == 0 || width == 0 || height == 0 || !on_complete`,
/// or when buffer allocation fails.
bool ReadbackImageToHost(const Instance& instance, Scheduler& scheduler, vk::CommandBuffer cmdbuf,
                         vk::Image image, vk::ImageLayout src_layout, u32 width, u32 height,
                         u64 size, std::function<void(const void* data, u64 size)> on_complete);

} // namespace Vulkan
