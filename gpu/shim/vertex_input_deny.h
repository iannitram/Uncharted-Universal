// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
// Teaching guide — What it does: Default workaround for Intel HD/UHD 6xx; the renderer owns the environment override.
// How it fits: Called by gpu/shim/bbport_core_boundary.h, gpu/shim/vertex_input_deny.cpp; coordinates with cstdint.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.

#include <cstdint>

namespace bbport {

// Default workaround for Intel HD/UHD 6xx; the renderer owns the environment override.
bool VertexInputDynamicDenied(uint32_t vendor_id, uint32_t device_id);

} // namespace bbport
