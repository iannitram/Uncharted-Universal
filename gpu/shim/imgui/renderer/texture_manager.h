// Teaching guide — What it does: bbport: no ImGui overlay in the port; hooks used by the renderer are no-ops.
// How it fits: Called by CLI/launcher/build entry points; coordinates with video_core/renderer_vulkan/vk_common.h.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: no ImGui overlay in the port; hooks used by the renderer are no-ops.
#pragma once
#include "video_core/renderer_vulkan/vk_common.h"
namespace Frontend { class WindowSDL; }
namespace Vulkan { class Instance; }
namespace ImGui::Core {
inline void Initialize(const Vulkan::Instance&, const Frontend::WindowSDL&, u32, vk::Format) {}
inline void OnSurfaceFormatChange(vk::Format) {}
inline void Shutdown(vk::Device) {}
inline bool MustKeepDrawing() { return false; }
struct TextureManager { static void Submit() {} };
} // namespace ImGui::Core
