// SPDX-FileCopyrightText: Copyright 2026 IFreemz, bbport contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <mutex>
#include <optional>
#include <string_view>

#include "bbport_dlss_policy.h"
#include "video_core/renderer_vulkan/vk_dlss.h"

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include "dlss_bridge/bbport_dlss_bridge.h"
#elif defined(__linux__)
// Linux: the same bridge built as libbbport_dlss.so against the DLSS SDK's Linux libraries
// (libnvsdk_ngx.a and libnvidia-ngx-dlss.so.<version>, github.com/NVIDIA/DLSS).
#include <dlfcn.h>
#include "dlss_bridge/bbport_dlss_bridge.h"
#define BB_DLSS_BRIDGE 1
#endif
#ifdef _WIN32
#define BB_DLSS_BRIDGE 1
#endif

namespace Vulkan {

const char* Dlss::MissingFilesText() {
#ifdef _WIN32
    return "bbport_dlss.dll and nvngx_dlss.dll are not installed next to uncharted-run, in bin/, "
           "or in BB_DLSS_DIR";
#else
    return "libbbport_dlss.so and libnvidia-ngx-dlss.so.* are not installed next to uncharted-run, "
           "in bin/, or in BB_DLSS_DIR";
#endif
}

int Dlss::QualityForScale(float scale) {
    return BbDlssPolicy::QualityForScale(scale);
}

int Dlss::QualityForSizes(u32 input_width, u32 input_height, u32 output_width, u32 output_height) {
    return BbDlssPolicy::QualityForSizes(input_width, input_height, output_width, output_height);
}

const char* Dlss::FeatureSizeProblem(u32 input_width, u32 input_height, u32 output_width,
                                     u32 output_height) {
    return BbDlssPolicy::FeatureSizeProblem(input_width, input_height, output_width, output_height);
}

#ifdef BB_DLSS_BRIDGE

namespace {
/// A resource the driver may be handed: real image and view, sizes that are not zero.
bool UsableResource(const Dlss::Resource& r) {
    return r.image && r.view && r.width && r.height;
}

#ifdef _WIN32
constexpr wchar_t BridgeName[] = L"bbport_dlss.dll";
constexpr wchar_t NgxName[] = L"nvngx_dlss.dll";
constexpr char BridgeLabel[] = "bbport_dlss.dll";
using ModuleHandle = HMODULE;

std::filesystem::path ExecutableDirectory() {
    std::error_code error;
    std::wstring path(32768, L'\0');
    const DWORD length = GetModuleFileNameW(nullptr, path.data(), DWORD(path.size()));
    if (length == 0 || length >= path.size()) {
        return std::filesystem::current_path(error);
    }
    path.resize(length);
    return std::filesystem::path{path}.parent_path();
}

bool HasNgxLibrary(const std::filesystem::path& directory) {
    std::error_code error;
    return std::filesystem::is_regular_file(directory / NgxName, error);
}

std::filesystem::path DlssDirectory() {
    return BbDlssPolicy::ResolveDlssDirectory(
        ExecutableDirectory(), std::getenv("BB_DLSS_DIR"),
        [](const std::filesystem::path& dir) {
            std::error_code error;
            return std::filesystem::is_regular_file(dir / BridgeName, error) && HasNgxLibrary(dir);
        });
}

ModuleHandle OpenModule(const std::filesystem::path& path) {
    std::error_code error;
    const auto abs = std::filesystem::absolute(path, error);
    if (!error && !abs.empty()) {
        if (ModuleHandle handle =
                LoadLibraryExW(abs.c_str(), nullptr, LOAD_WITH_ALTERED_SEARCH_PATH)) {
            return handle;
        }
    }
    return LoadLibraryW(path.c_str());
}

void* FindSymbol(ModuleHandle module, const char* name) {
    return reinterpret_cast<void*>(GetProcAddress(module, name));
}
#else
constexpr char BridgeName[] = "libbbport_dlss.so";
constexpr char BridgeLabel[] = "libbbport_dlss.so";
using ModuleHandle = void*;

std::filesystem::path ExecutableDirectory() {
    std::error_code error;
    const auto exe = std::filesystem::read_symlink("/proc/self/exe", error);
    return error ? std::filesystem::current_path(error) : exe.parent_path();
}

/// NGX looks for the DLSS snippet (libnvidia-ngx-dlss.so.<version>) in the bridge's folder.
bool HasNgxLibrary(const std::filesystem::path& directory) {
    std::error_code error;
    for (const auto& entry : std::filesystem::directory_iterator(directory, error)) {
        if (entry.path().filename().string().starts_with("libnvidia-ngx-dlss.so") &&
            entry.is_regular_file(error)) {
            return true;
        }
    }
    return false;
}

/// BB_DLSS_DIR: the folder with libbbport_dlss.so and libnvidia-ngx-dlss.so.*; default: probes
/// ExecutableDirectory() and packaged bin/ subdirectories (#780).
std::filesystem::path DlssDirectory() {
    return BbDlssPolicy::ResolveDlssDirectory(
        ExecutableDirectory(), std::getenv("BB_DLSS_DIR"),
        [](const std::filesystem::path& dir) {
            std::error_code error;
            return std::filesystem::is_regular_file(dir / BridgeName, error) && HasNgxLibrary(dir);
        });
}

ModuleHandle OpenModule(const std::filesystem::path& path) {
    ModuleHandle module = dlopen(path.c_str(), RTLD_NOW | RTLD_LOCAL);
    if (!module) {
        const char* error = dlerror();
        std::printf("DLSS: cannot load %s: %s\n", path.c_str(), error ? error : "unknown error");
    }
    return module;
}

void* FindSymbol(ModuleHandle module, const char* name) {
    return dlsym(module, name);
}
#endif

void BridgeLog(int warning, const char* message) {
    std::printf("DLSS: %s%s\n", warning ? "warning: " : "", message);
}

bool CollectExtensions(const VkExtensionProperties* required, u32 count,
                       const std::vector<vk::ExtensionProperties>& available,
                       std::vector<std::string>& storage, std::vector<const char*>& enabled) {
    storage.clear();
    for (u32 i = 0; i < count; ++i) {
        const auto& request = required[i];
        const auto match = std::ranges::find_if(available, [&](const auto& extension) {
            return std::strcmp(extension.extensionName.data(), request.extensionName) == 0 &&
                   extension.specVersion >= request.specVersion;
        });
        if (match == available.end()) {
            std::printf("DLSS: missing Vulkan extension %s\n", request.extensionName);
            return false;
        }
        storage.emplace_back(request.extensionName);
    }
    for (const auto& name : storage) {
        if (std::ranges::none_of(enabled, [&](const char* current) { return name == current; })) {
            enabled.push_back(name.c_str());
        }
    }
    return true;
}
} // namespace

struct Dlss::Impl {
    ModuleHandle module{};
    const BbDlssApi* api{};
    std::vector<std::string> instance_extensions, device_extensions;
    std::optional<FeatureDesc> feature;
    std::optional<FrameGenDesc> frame_gen;
    int frame_gen_max{};
    std::string problem;
    bool eligible{true}, instance_ready{}, device_ready{}, initialized{}, available{};

    void Disable(std::string_view reason) {
        eligible = available = false;
        problem = reason;
        std::printf("DLSS: unavailable (%.*s)\n", int(reason.size()), reason.data());
    }
};

Dlss* Dlss::Get() {
    static Dlss* const dlss = []() -> Dlss* {
        const char* setting = std::getenv("BB_DLSS");
        if (setting && setting[0] == '0') {
            return nullptr;
        }
        const auto directory = DlssDirectory();
        if (!std::filesystem::is_regular_file(directory / BridgeName) ||
            !HasNgxLibrary(directory)) {
            return nullptr;
        }
        auto* created = new Dlss;
        // The process may end through quick_exit/_exit paths: release NGX first when it can.
        std::atexit([] {
            if (Dlss* live = Get()) {
                live->Shutdown();
            }
        });
        return created;
    }();
    return dlss;
}

Dlss::Dlss() : impl{std::make_unique<Impl>()} {
    const auto directory = DlssDirectory();
    impl->module = OpenModule(directory / BridgeName);
    const auto get_api =
        impl->module ? reinterpret_cast<BbDlssGetApiFn>(FindSymbol(impl->module, "BbDlssGetApi"))
                     : nullptr;
    impl->api = get_api ? get_api() : nullptr;
    // ABI 1 bridges (DLSS only) still work; Frame Generation needs ABI 2.
    if (!impl->api || impl->api->abi < 1 || impl->api->abi > BBPORT_DLSS_BRIDGE_ABI) {
        impl->Disable(std::string{BridgeLabel} + " is missing or from another version");
        return;
    }
    // NGX writes its logs and model updates here: beside the saves and shader caches.
    std::filesystem::path data = directory / "dlss";
    if (const char* user = std::getenv("BB_GPU_USER_DIR"); user && user[0]) {
        data = std::filesystem::path{user} / "dlss";
    }
    std::error_code error;
    std::filesystem::create_directories(data, error);
    // The bridge takes wide-character paths on every platform (NGX's own interface).
    const std::wstring directory_w = directory.wstring();
    const std::wstring data_w = data.wstring();
    if (!impl->api->Configure(directory_w.c_str(), data_w.c_str(), BridgeLog)) {
        impl->Disable("bridge configuration failed");
    }
}

Dlss::~Dlss() {
    Shutdown();
}

void Dlss::AppendInstanceExtensions(std::vector<const char*>& enabled) {
    if (!impl->eligible) {
        return;
    }
    u32 count{};
    const VkExtensionProperties* required{};
    if (!impl->api->InstanceExtensions(&count, &required)) {
        return impl->Disable("instance extension query failed");
    }
    const auto [result, extensions] = vk::enumerateInstanceExtensionProperties();
    if (result != vk::Result::eSuccess ||
        !CollectExtensions(required, count, extensions, impl->instance_extensions, enabled)) {
        return impl->Disable("required Vulkan instance extensions are missing");
    }
    impl->instance_ready = true;
}

void Dlss::AppendDeviceExtensions(vk::Instance instance, vk::PhysicalDevice physical,
                                  std::vector<const char*>& enabled) {
    if (!impl->eligible || !impl->instance_ready) {
        return;
    }
    const auto properties = physical.getProperties();
    if (properties.vendorID != 0x10de) {
        return impl->Disable("not an NVIDIA GPU");
    }
    u32 count{};
    const VkExtensionProperties* required{};
    if (!impl->api->DeviceExtensions(instance, physical, &count, &required)) {
        return impl->Disable("this GPU or driver does not support DLSS (GeForce RTX needed)");
    }
    const auto [result, extensions] = physical.enumerateDeviceExtensionProperties();
    if (result != vk::Result::eSuccess ||
        !CollectExtensions(required, count, extensions, impl->device_extensions, enabled)) {
        return impl->Disable("required Vulkan device extensions are missing");
    }
    impl->device_ready = true;
}

void Dlss::Disable(const std::string& reason) {
    impl->Disable(reason);
}

void Dlss::Initialize(vk::Instance instance, vk::PhysicalDevice physical, vk::Device device) {
    if (!impl->eligible || !impl->device_ready || impl->initialized) {
        return;
    }
    impl->initialized = true;
    if (!impl->api->Initialize(instance, physical, device,
                               VULKAN_HPP_DEFAULT_DISPATCHER.vkGetInstanceProcAddr,
                               VULKAN_HPP_DEFAULT_DISPATCHER.vkGetDeviceProcAddr)) {
        return impl->Disable("NVIDIA NGX initialization failed (update the GPU driver)");
    }
    impl->available = true;
    std::printf("DLSS: ready\n");
    if (impl->api->abi >= 2) {
        impl->frame_gen_max = std::max(0, impl->api->FrameGenMaxCount());
    } else {
        std::printf("DLSS: bbport_dlss.dll predates Frame Generation (rebuild it with "
                    "packaging/windows/build_dlss.sh)\n");
    }
}

bool Dlss::Available() const {
    return impl->available;
}

std::string Dlss::Problem() const {
    return impl->problem;
}

bool Dlss::HasFeature(const FeatureDesc& desc) const {
    return impl->feature && *impl->feature == desc;
}

bool Dlss::CreateFeature(vk::CommandBuffer command, const FeatureDesc& desc) {
    if (!impl->available) {
        return false;
    }
    impl->feature.reset();
    if (const char* problem = FeatureSizeProblem(desc.input_width, desc.input_height,
                                                 desc.output_width, desc.output_height)) {
        // The NVIDIA driver faults on sizes it cannot take (#155): refuse, the caller falls
        // over to FSR 3.1.
        std::printf("DLSS: not creating a %ux%u -> %ux%u feature (%s)\n", desc.input_width,
                    desc.input_height, desc.output_width, desc.output_height, problem);
        return false;
    }
    // BB_DLSS_PRESET: the DLSS model, as a letter (J, K, L, M) or NVIDIA's number; unset or 0 is
    // the driver's default (K, the transformer model, for DLAA).
    static const u32 preset = [] {
        const char* env = std::getenv("BB_DLSS_PRESET");
        if (!env || !env[0]) {
            return 0u;
        }
        const char c = char(env[0] & ~0x20);
        const u32 value = c >= 'A' && c <= 'O' ? u32(c - 'A' + 1) : u32(std::atoi(env));
        std::printf("DLSS: preset %s (%u)\n", env, value);
        return value;
    }();
    const BbDlssFeature feature{desc.input_width,  desc.input_height, desc.output_width,
                                desc.output_height, desc.quality,      0,
                                preset,             desc.hdr ? 1 : 0};
    if (!impl->api->CreateFeature(command, &feature)) {
        return false;
    }
    impl->feature = desc;
    return true;
}

bool Dlss::Evaluate(vk::CommandBuffer command, const Frame& frame) {
    if (!impl->available || !impl->feature) {
        return false;
    }
    // Null views and images, or motion vectors and output of another size than the feature's,
    // could reach the driver as a null object deep inside it (nvoglv64.dll, #155): refuse them.
    if (!UsableResource(frame.color) || !UsableResource(frame.depth) ||
        !UsableResource(frame.motion) || !UsableResource(frame.output) ||
        frame.motion.width != impl->feature->input_width ||
        frame.motion.height != impl->feature->input_height ||
        frame.output.width != impl->feature->output_width ||
        frame.output.height != impl->feature->output_height) {
        std::printf("DLSS: not evaluating (a resource is missing or differs in size from the "
                    "%ux%u -> %ux%u feature)\n",
                    impl->feature->input_width, impl->feature->input_height,
                    impl->feature->output_width, impl->feature->output_height);
        return false;
    }
    const auto image = [](const Resource& r) {
        const vk::ImageSubresourceRange range{r.aspect, 0, 1, 0, 1};
        return BbDlssImage{r.image,
                           r.view,
                           static_cast<VkImageSubresourceRange>(range),
                           static_cast<VkFormat>(r.format),
                           r.width,
                           r.height};
    };
    const BbDlssEvaluate parameters{image(frame.color),  image(frame.depth), image(frame.motion),
                                    image(frame.output), frame.jitter_x,     frame.jitter_y,
                                    frame.reset ? 1 : 0, frame.frame_ms,     frame.sharpness};
    return impl->api->Evaluate(command, &parameters) != 0;
}

void Dlss::ReleaseFeature() {
    impl->feature.reset();
    if (impl->api) {
        impl->api->ReleaseFeature();
    }
}

int Dlss::FrameGenMaxCount() const {
    return impl->available ? impl->frame_gen_max : 0;
}

bool Dlss::HasFrameGen(const FrameGenDesc& desc) const {
    return impl->frame_gen && *impl->frame_gen == desc;
}

bool Dlss::CreateFrameGen(vk::CommandBuffer command, const FrameGenDesc& desc) {
    if (FrameGenMaxCount() < 1) {
        return false;
    }
    impl->frame_gen.reset();
    if (const char* problem = BbDlssPolicy::FrameGenSizeProblem(desc.width, desc.height,
                                                                desc.render_width,
                                                                desc.render_height)) {
        std::printf("DLSS Frame Generation: not creating %ux%u (depth and motion %ux%u): %s\n",
                    desc.width, desc.height, desc.render_width, desc.render_height, problem);
        return false;
    }
    const BbDlssgFeature feature{desc.width, desc.height, static_cast<VkFormat>(desc.format),
                                 desc.render_width, desc.render_height};
    if (!impl->api->FrameGenCreate(command, &feature)) {
        return false;
    }
    impl->frame_gen = desc;
    return true;
}

bool Dlss::EvaluateFrameGen(vk::CommandBuffer command, const FrameGenFrame& frame) {
    if (!impl->frame_gen) {
        return false;
    }
    const FrameGenDesc& created = *impl->frame_gen;
    const bool has_hudless = frame.hudless.image;
    if (!UsableResource(frame.backbuffer) || !UsableResource(frame.depth) ||
        !UsableResource(frame.motion) || !UsableResource(frame.output) ||
        (has_hudless && !UsableResource(frame.hudless)) ||
        frame.backbuffer.width != created.width || frame.backbuffer.height != created.height ||
        frame.output.width != created.width || frame.output.height != created.height ||
        frame.depth.width != created.render_width || frame.depth.height != created.render_height ||
        frame.motion.width != created.render_width ||
        frame.motion.height != created.render_height ||
        (has_hudless && (frame.hudless.width != created.width ||
                         frame.hudless.height != created.height))) {
        std::printf("DLSS Frame Generation: not evaluating (a resource is missing or differs in "
                    "size from the %ux%u feature)\n",
                    created.width, created.height);
        return false;
    }
    const auto image = [](const Resource& r) {
        const vk::ImageSubresourceRange range{r.aspect, 0, 1, 0, 1};
        return BbDlssImage{r.image,
                           r.view,
                           static_cast<VkImageSubresourceRange>(range),
                           static_cast<VkFormat>(r.format),
                           r.width,
                           r.height};
    };
    const BbDlssgEvaluate parameters{
        image(frame.backbuffer), image(frame.depth),  image(frame.motion), image(frame.output),
        frame.hudless.image ? image(frame.hudless) : BbDlssImage{},
        frame.jitter_x,          frame.jitter_y,      frame.camera_near,   frame.camera_far,
        frame.camera_fov,        frame.depth_inverted ? 1 : 0,             frame.reset ? 1 : 0,
        frame.count,             frame.index};
    return impl->api->FrameGenEvaluate(command, &parameters) != 0;
}

void Dlss::ReleaseFrameGen() {
    impl->frame_gen.reset();
    if (impl->api && impl->api->abi >= 2) {
        impl->api->FrameGenRelease();
    }
}

void Dlss::Shutdown() {
    impl->available = false;
    impl->feature.reset();
    impl->frame_gen.reset();
    if (impl->api && impl->initialized) {
        impl->api->Shutdown();
        impl->initialized = false;
    }
}

#else

struct Dlss::Impl {};
Dlss::Dlss() = default;
Dlss::~Dlss() = default;
Dlss* Dlss::Get() {
    return nullptr;
}
void Dlss::AppendInstanceExtensions(std::vector<const char*>&) {}
void Dlss::AppendDeviceExtensions(vk::Instance, vk::PhysicalDevice, std::vector<const char*>&) {}
void Dlss::Initialize(vk::Instance, vk::PhysicalDevice, vk::Device) {}
void Dlss::Disable(const std::string&) {}
void Dlss::Shutdown() {}
bool Dlss::Available() const {
    return false;
}
std::string Dlss::Problem() const {
    return {};
}
bool Dlss::HasFeature(const FeatureDesc&) const {
    return false;
}
bool Dlss::CreateFeature(vk::CommandBuffer, const FeatureDesc&) {
    return false;
}
bool Dlss::Evaluate(vk::CommandBuffer, const Frame&) {
    return false;
}
void Dlss::ReleaseFeature() {}
int Dlss::FrameGenMaxCount() const {
    return 0;
}
bool Dlss::HasFrameGen(const FrameGenDesc&) const {
    return false;
}
bool Dlss::CreateFrameGen(vk::CommandBuffer, const FrameGenDesc&) {
    return false;
}
bool Dlss::EvaluateFrameGen(vk::CommandBuffer, const FrameGenFrame&) {
    return false;
}
void Dlss::ReleaseFrameGen() {}

#endif

} // namespace Vulkan
