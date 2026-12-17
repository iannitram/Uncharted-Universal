// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Simulated multi-aspect (16:9, 16:10, 3:2, 21:9, 6:5, 17.4:9 portrait) Vulkan presenter & overlay layout test (#908).
// How it fits: Built as m21-simulated-windows-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shim/bbport_overlay_layout.h and gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp.
// SPEC M21 offscreen Vulkan simulated-window regression across all 5 target aspect classes
// (6:5, 3:2, 16:9, 16:10, 17.4:9) plus rotated portrait 9:17.4 (#908, #897, #899).
// Uses runtime-assembled SPIR-V shaders and Mesa Lavapipe / Vulkan host readback — zero game data.

#include <vulkan/vulkan.h>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#ifdef _WIN32
#include <process.h>
#else
#include <unistd.h>
#endif

#include "gpu/shadps4/video_core/renderer_vulkan/ui_composition.h"
#include "gpu/shim/bbport_overlay_layout.h"

#define VK_CHECK(call)                                                               \
    do {                                                                             \
        const VkResult vk_res_ = (call);                                             \
        if (vk_res_ != VK_SUCCESS) {                                                 \
            std::fprintf(stderr, "Vulkan error: %s -> %d\n", #call, int(vk_res_));   \
            std::exit(1);                                                            \
        }                                                                            \
    } while (0)

namespace {

// Minimal runtime SPIR-V 1.0 assembler (no external shader files or assets).
struct SpvBuilder {
    std::vector<uint32_t> words;

    void EmitOp(uint16_t opcode, std::initializer_list<uint32_t> operands) {
        const uint32_t word_count = uint32_t(1 + operands.size());
        words.push_back((word_count << 16) | uint32_t(opcode));
        for (uint32_t w : operands) {
            words.push_back(w);
        }
    }

    static std::vector<uint32_t> PackString(const char* s) {
        std::vector<uint32_t> out;
        uint32_t cur = 0;
        size_t shift = 0;
        for (const char* p = s;; ++p) {
            cur |= uint32_t(uint8_t(*p)) << shift;
            shift += 8;
            if (*p == '\0') {
                out.push_back(cur);
                break;
            }
            if (shift == 32) {
                out.push_back(cur);
                cur = 0;
                shift = 0;
            }
        }
        return out;
    }

    void EmitEntryPoint(uint32_t exec_model, uint32_t func_id, const char* name,
                        std::initializer_list<uint32_t> iface_ids) {
        const auto name_words = PackString(name);
        const uint32_t word_count = uint32_t(3 + name_words.size() + iface_ids.size());
        words.push_back((word_count << 16) | 15u); // OpEntryPoint
        words.push_back(exec_model);
        words.push_back(func_id);
        for (uint32_t w : name_words) {
            words.push_back(w);
        }
        for (uint32_t id : iface_ids) {
            words.push_back(id);
        }
    }

    std::vector<uint32_t> Finish(uint32_t bound) const {
        std::vector<uint32_t> bin;
        bin.reserve(5 + words.size());
        bin.push_back(0x07230203u); // SPIR-V magic
        bin.push_back(0x00010000u); // SPIR-V 1.0
        bin.push_back(0u);          // generator
        bin.push_back(bound);       // ID bound
        bin.push_back(0u);          // schema
        bin.insert(bin.end(), words.begin(), words.end());
        return bin;
    }
};

// Vertex shader:
//   layout(location = 0) in vec4 in_pos;
//   layout(push_constant) uniform PC { vec4 xform; vec4 color; } pc;
//   gl_Position = vec4(in_pos.x * pc.xform.x + pc.xform.z * in_pos.z,
//                      in_pos.y * pc.xform.y + pc.xform.w * in_pos.z,
//                      0.5 * in_pos.z,
//                      in_pos.z);
std::vector<uint32_t> BuildVertexSpirv() {
    SpvBuilder b;
    b.EmitOp(17, {1});       // OpCapability Shader
    b.EmitOp(14, {0, 1});    // OpMemoryModel Logical GLSL450
    b.EmitEntryPoint(0, 1, "main", {14, 16});

    // Decorations
    b.EmitOp(71, {14, 30, 0});     // OpDecorate %in_pos Location 0
    b.EmitOp(71, {16, 11, 0});     // OpDecorate %gl_pos BuiltIn Position
    b.EmitOp(71, {9, 2});          // OpDecorate %PC Block
    b.EmitOp(72, {9, 0, 35, 0});   // OpMemberDecorate %PC 0 Offset 0
    b.EmitOp(72, {9, 1, 35, 16});  // OpMemberDecorate %PC 1 Offset 16

    // Types, constants, variables
    b.EmitOp(19, {2});                 // %void = OpTypeVoid
    b.EmitOp(33, {3, 2});              // %fn_void = OpTypeFunction %void
    b.EmitOp(22, {4, 32});             // %f32 = OpTypeFloat 32
    b.EmitOp(23, {5, 4, 4});           // %v4f = OpTypeVector %f32 4
    b.EmitOp(21, {6, 32, 0});          // %u32 = OpTypeInt 32 0
    b.EmitOp(43, {6, 7, 0});           // %c_u0 = OpConstant %u32 0
    b.EmitOp(43, {4, 8, 0x3f000000u}); // %c_half = OpConstant %f32 0.5f
    b.EmitOp(30, {9, 5, 5});           // %PC = OpTypeStruct %v4f %v4f
    b.EmitOp(32, {10, 9, 9});          // %ptr_pc = OpTypePointer PushConstant %PC
    b.EmitOp(32, {11, 9, 5});          // %ptr_pc_v4f = OpTypePointer PushConstant %v4f
    b.EmitOp(59, {10, 12, 9});         // %pc = OpVariable %ptr_pc PushConstant
    b.EmitOp(32, {13, 1, 5});          // %ptr_in_v4f = OpTypePointer Input %v4f
    b.EmitOp(59, {13, 14, 1});         // %in_pos = OpVariable %ptr_in_v4f Input
    b.EmitOp(32, {15, 3, 5});          // %ptr_out_v4f = OpTypePointer Output %v4f
    b.EmitOp(59, {15, 16, 3});         // %gl_pos = OpVariable %ptr_out_v4f Output

    // Function main
    b.EmitOp(54, {2, 1, 0, 3});            // OpFunction %void None %fn_void
    b.EmitOp(248, {17});                   // OpLabel %entry
    b.EmitOp(61, {5, 18, 14});             // %pos = OpLoad %v4f %in_pos
    b.EmitOp(65, {11, 19, 12, 7});         // %xf_ptr = OpAccessChain %ptr_pc_v4f %pc %c_u0
    b.EmitOp(61, {5, 20, 19});             // %xf = OpLoad %v4f %xf_ptr
    b.EmitOp(81, {4, 21, 18, 0});          // %px = OpCompositeExtract %f32 %pos 0
    b.EmitOp(81, {4, 22, 18, 1});          // %py = OpCompositeExtract %f32 %pos 1
    b.EmitOp(81, {4, 23, 18, 2});          // %pz = OpCompositeExtract %f32 %pos 2
    b.EmitOp(81, {4, 24, 20, 0});          // %sx = OpCompositeExtract %f32 %xf 0
    b.EmitOp(81, {4, 25, 20, 1});          // %sy = OpCompositeExtract %f32 %xf 1
    b.EmitOp(81, {4, 26, 20, 2});          // %ox = OpCompositeExtract %f32 %xf 2
    b.EmitOp(81, {4, 27, 20, 3});          // %oy = OpCompositeExtract %f32 %xf 3
    b.EmitOp(133, {4, 28, 21, 24});        // %px_sx = OpFMul %f32 %px %sx
    b.EmitOp(133, {4, 29, 26, 23});        // %ox_pz = OpFMul %f32 %ox %pz
    b.EmitOp(129, {4, 30, 28, 29});        // %cx = OpFAdd %f32 %px_sx %ox_pz
    b.EmitOp(133, {4, 31, 22, 25});        // %py_sy = OpFMul %f32 %py %sy
    b.EmitOp(133, {4, 32, 27, 23});        // %oy_pz = OpFMul %f32 %oy %pz
    b.EmitOp(129, {4, 33, 31, 32});        // %cy = OpFAdd %f32 %py_sy %oy_pz
    b.EmitOp(133, {4, 34, 8, 23});         // %cz = OpFMul %f32 %c_half %pz
    b.EmitOp(80, {5, 35, 30, 33, 34, 23}); // %clip = OpCompositeConstruct %v4f %cx %cy %cz %pz
    b.EmitOp(62, {16, 35});                // OpStore %gl_pos %clip
    b.EmitOp(253, {});                     // OpReturn
    b.EmitOp(56, {});                      // OpFunctionEnd
    return b.Finish(36);
}

// Fragment shader:
//   layout(location = 0) out vec4 out_color;
//   layout(push_constant) uniform PC { vec4 xform; vec4 color; } pc;
//   void main() { out_color = pc.color; }
std::vector<uint32_t> BuildFragmentSpirv() {
    SpvBuilder b;
    b.EmitOp(17, {1});       // OpCapability Shader
    b.EmitOp(14, {0, 1});    // OpMemoryModel Logical GLSL450
    b.EmitEntryPoint(4, 1, "main", {13});
    b.EmitOp(16, {1, 7});    // OpExecutionMode %main OriginUpperLeft

    b.EmitOp(71, {13, 30, 0});    // OpDecorate %out_color Location 0
    b.EmitOp(71, {8, 2});         // OpDecorate %PC Block
    b.EmitOp(72, {8, 0, 35, 0});  // OpMemberDecorate %PC 0 Offset 0
    b.EmitOp(72, {8, 1, 35, 16}); // OpMemberDecorate %PC 1 Offset 16

    b.EmitOp(19, {2});            // %void = OpTypeVoid
    b.EmitOp(33, {3, 2});         // %fn_void = OpTypeFunction %void
    b.EmitOp(22, {4, 32});        // %f32 = OpTypeFloat 32
    b.EmitOp(23, {5, 4, 4});      // %v4f = OpTypeVector %f32 4
    b.EmitOp(21, {6, 32, 0});     // %u32 = OpTypeInt 32 0
    b.EmitOp(43, {6, 7, 1});      // %c_u1 = OpConstant %u32 1
    b.EmitOp(30, {8, 5, 5});      // %PC = OpTypeStruct %v4f %v4f
    b.EmitOp(32, {9, 9, 8});      // %ptr_pc = OpTypePointer PushConstant %PC
    b.EmitOp(32, {10, 9, 5});     // %ptr_pc_v4f = OpTypePointer PushConstant %v4f
    b.EmitOp(59, {9, 11, 9});     // %pc = OpVariable %ptr_pc PushConstant
    b.EmitOp(32, {12, 3, 5});     // %ptr_out_v4f = OpTypePointer Output %v4f
    b.EmitOp(59, {12, 13, 3});    // %out_color = OpVariable %ptr_out_v4f Output

    b.EmitOp(54, {2, 1, 0, 3});    // OpFunction %void None %fn_void
    b.EmitOp(248, {14});           // OpLabel %entry
    b.EmitOp(65, {10, 15, 11, 7}); // %col_ptr = OpAccessChain %ptr_pc_v4f %pc %c_u1
    b.EmitOp(61, {5, 16, 15});     // %col = OpLoad %v4f %col_ptr
    b.EmitOp(62, {13, 16});        // OpStore %out_color %col
    b.EmitOp(253, {});             // OpReturn
    b.EmitOp(56, {});              // OpFunctionEnd
    return b.Finish(17);
}

// Mirrors M21c (#897) FovProjectionScale in vk_camera_motion.cpp / vk_rasterizer.cpp:
// converts either a Hor- aspect-patched guest projection or an unpatched 16:9 guest projection
// into true Hor+ (aspect > 16:9) or Vert+ (aspect < 16:9).
std::array<float, 2> ComputeM21cProjectionScale(float proj_x, float proj_y, const BbFovScale& fov) {
    constexpr float kNativeAspect = 16.0f / 9.0f;
    const float proj_aspect = std::fabs(proj_y / proj_x);
    if (fov.mode == 2 && fov.vertical > 1.0f) {
        const float inv_v = 1.0f / fov.vertical;
        if (proj_aspect < kNativeAspect * 0.99f) {
            return {inv_v, inv_v};
        }
        return {1.0f, inv_v};
    }
    if (fov.mode == 1 && fov.horizontal > 1.0f) {
        if (std::fabs(proj_aspect - kNativeAspect) <= kNativeAspect * 0.015f) {
            return {1.0f / fov.horizontal, 1.0f};
        }
    }
    return {1.0f, 1.0f};
}

struct Rgb {
    uint8_t r, g, b;
};

constexpr Rgb kBlack{0, 0, 0};
constexpr Rgb kSceneBg{28, 64, 118};
constexpr Rgb kSceneSquare{230, 180, 40};
constexpr Rgb kHudMarker{40, 220, 210};
constexpr Rgb kMovieBg{56, 36, 72};
constexpr Rgb kMovieSquare{50, 220, 100};

bool ColorMatches(const uint8_t* px, Rgb expected, int tol = 2) {
    return std::abs(int(px[0]) - int(expected.r)) <= tol &&
           std::abs(int(px[1]) - int(expected.g)) <= tol &&
           std::abs(int(px[2]) - int(expected.b)) <= tol;
}

std::array<float, 4> ToFloatColor(Rgb c) {
    return {float(c.r) / 255.0f, float(c.g) / 255.0f, float(c.b) / 255.0f, 1.0f};
}

// Mirrors bbgpu_movie_fit_rect / aspect::fit_rect integer math.
BbMovieRect ComputeFitRect(uint32_t screen_w, uint32_t screen_h, uint32_t content_w,
                           uint32_t content_h) {
    if (!screen_w || !screen_h || !content_w || !content_h) {
        return {0, 0, 0, 0};
    }
    const uint64_t cw = screen_w, ch = screen_h, aw = content_w, ah = content_h;
    const uint32_t width = cw * ah >= ch * aw ? uint32_t(ch * aw / ah) : screen_w;
    const uint32_t height = cw * ah >= ch * aw ? screen_h : uint32_t(cw * ah / aw);
    return {(screen_w - width) / 2u, (screen_h - height) / 2u, width, height};
}

struct PushConstants {
    std::array<float, 4> xform;
    std::array<float, 4> color;
};

struct Vertex {
    float x, y, z, w;
};

struct BoundingBox {
    bool found = false;
    uint32_t min_x = 0, max_x = 0;
    uint32_t min_y = 0, max_y = 0;
    uint32_t Width() const { return found ? (max_x - min_x + 1u) : 0u; }
    uint32_t Height() const { return found ? (max_y - min_y + 1u) : 0u; }
};

BoundingBox MeasureColorBounds(const uint8_t* rgba, uint32_t width, uint32_t height, Rgb target) {
    BoundingBox box{};
    box.min_x = width;
    box.min_y = height;
    for (uint32_t y = 0; y < height; ++y) {
        const uint8_t* row = rgba + size_t(y) * size_t(width) * 4u;
        for (uint32_t x = 0; x < width; ++x) {
            if (ColorMatches(row + x * 4u, target)) {
                box.found = true;
                box.min_x = std::min(box.min_x, x);
                box.max_x = std::max(box.max_x, x);
                box.min_y = std::min(box.min_y, y);
                box.max_y = std::max(box.max_y, y);
            }
        }
    }
    return box;
}

void WritePpm(const std::filesystem::path& path, const uint8_t* rgba, uint32_t width,
              uint32_t height) {
    std::filesystem::create_directories(path.parent_path());
    std::ofstream out(path, std::ios::binary);
    assert(out.is_open());
    const std::string header =
        "P6\n" + std::to_string(width) + " " + std::to_string(height) + "\n255\n";
    out.write(header.data(), std::streamsize(header.size()));
    std::vector<uint8_t> row_rgb(size_t(width) * 3u);
    for (uint32_t y = 0; y < height; ++y) {
        const uint8_t* src = rgba + size_t(y) * size_t(width) * 4u;
        for (uint32_t x = 0; x < width; ++x) {
            row_rgb[x * 3u + 0u] = src[x * 4u + 0u];
            row_rgb[x * 3u + 1u] = src[x * 4u + 1u];
            row_rgb[x * 3u + 2u] = src[x * 4u + 2u];
        }
        out.write(reinterpret_cast<const char*>(row_rgb.data()), std::streamsize(row_rgb.size()));
    }
    out.flush();
    assert(out.good());
}

void VerifyPpmFile(const std::filesystem::path& path, uint32_t width, uint32_t height) {
    assert(std::filesystem::exists(path));
    const std::string expected_header =
        "P6\n" + std::to_string(width) + " " + std::to_string(height) + "\n255\n";
    const uintmax_t expected_bytes = expected_header.size() + uintmax_t(width) * height * 3u;
    assert(std::filesystem::file_size(path) == expected_bytes);
    std::ifstream in(path, std::ios::binary);
    std::string header(expected_header.size(), '\0');
    in.read(header.data(), std::streamsize(header.size()));
    assert(in.gcount() == std::streamsize(expected_header.size()));
    assert(header == expected_header);
}

struct OffscreenVulkan {
    VkInstance instance{};
    VkPhysicalDevice physical{};
    VkDevice device{};
    VkQueue queue{};
    uint32_t queue_family = 0;
    VkPhysicalDeviceMemoryProperties mem_props{};
    VkCommandPool cmd_pool{};
    VkCommandBuffer cmd{};
    VkRenderPass render_pass{};
    VkPipelineLayout pipeline_layout{};
    VkPipeline pipeline{};
    VkBuffer vertex_buf{};
    VkDeviceMemory vertex_mem{};
    VkBuffer readback_buf{};
    VkDeviceMemory readback_mem{};
    void* readback_mapped = nullptr;
    size_t readback_capacity = 0;

    uint32_t FindMemoryType(uint32_t type_bits, VkMemoryPropertyFlags wanted) const {
        for (uint32_t i = 0; i < mem_props.memoryTypeCount; ++i) {
            if ((type_bits & (1u << i)) &&
                (mem_props.memoryTypes[i].propertyFlags & wanted) == wanted) {
                return i;
            }
        }
        std::fprintf(stderr, "Vulkan: no matching memory type (mask=%#x, wanted=%#x)\n",
                     type_bits, wanted);
        std::exit(1);
    }

    void Init(size_t max_readback_bytes) {
        VkApplicationInfo app{};
        app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
        app.pApplicationName = "M21 simulated windows";
        app.apiVersion = VK_API_VERSION_1_0;

        VkInstanceCreateInfo ici{};
        ici.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
        ici.pApplicationInfo = &app;
        VK_CHECK(vkCreateInstance(&ici, nullptr, &instance));

        uint32_t dev_count = 0;
        VK_CHECK(vkEnumeratePhysicalDevices(instance, &dev_count, nullptr));
        assert(dev_count > 0);
        std::vector<VkPhysicalDevice> devs(dev_count);
        VK_CHECK(vkEnumeratePhysicalDevices(instance, &dev_count, devs.data()));
        physical = devs[0];

        VkPhysicalDeviceProperties props{};
        vkGetPhysicalDeviceProperties(physical, &props);
        vkGetPhysicalDeviceMemoryProperties(physical, &mem_props);
        std::printf("M21 simulated windows: Vulkan device '%s'\n", props.deviceName);

        uint32_t q_count = 0;
        vkGetPhysicalDeviceQueueFamilyProperties(physical, &q_count, nullptr);
        std::vector<VkQueueFamilyProperties> q_props(q_count);
        vkGetPhysicalDeviceQueueFamilyProperties(physical, &q_count, q_props.data());
        queue_family = q_count;
        for (uint32_t i = 0; i < q_count; ++i) {
            if (q_props[i].queueCount > 0 && (q_props[i].queueFlags & VK_QUEUE_GRAPHICS_BIT)) {
                queue_family = i;
                break;
            }
        }
        assert(queue_family < q_count);

        const float prio = 1.0f;
        VkDeviceQueueCreateInfo qci{};
        qci.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
        qci.queueFamilyIndex = queue_family;
        qci.queueCount = 1;
        qci.pQueuePriorities = &prio;

        VkDeviceCreateInfo dci{};
        dci.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
        dci.queueCreateInfoCount = 1;
        dci.pQueueCreateInfos = &qci;
        VK_CHECK(vkCreateDevice(physical, &dci, nullptr, &device));
        vkGetDeviceQueue(device, queue_family, 0, &queue);

        VkCommandPoolCreateInfo cpci{};
        cpci.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
        cpci.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
        cpci.queueFamilyIndex = queue_family;
        VK_CHECK(vkCreateCommandPool(device, &cpci, nullptr, &cmd_pool));

        VkCommandBufferAllocateInfo cbai{};
        cbai.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
        cbai.commandPool = cmd_pool;
        cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
        cbai.commandBufferCount = 1;
        VK_CHECK(vkAllocateCommandBuffers(device, &cbai, &cmd));

        // Render pass: clear RGBA8 target to black, store for host readback.
        VkAttachmentDescription color_att{};
        color_att.format = VK_FORMAT_R8G8B8A8_UNORM;
        color_att.samples = VK_SAMPLE_COUNT_1_BIT;
        color_att.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;
        color_att.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
        color_att.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE;
        color_att.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
        color_att.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        color_att.finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;

        VkAttachmentReference color_ref{};
        color_ref.attachment = 0;
        color_ref.layout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;

        VkSubpassDescription subpass{};
        subpass.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS;
        subpass.colorAttachmentCount = 1;
        subpass.pColorAttachments = &color_ref;

        VkSubpassDependency dep{};
        dep.srcSubpass = 0;
        dep.dstSubpass = VK_SUBPASS_EXTERNAL;
        dep.srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT;
        dep.dstStageMask = VK_PIPELINE_STAGE_TRANSFER_BIT;
        dep.srcAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT;
        dep.dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT;

        VkRenderPassCreateInfo rpci{};
        rpci.sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO;
        rpci.attachmentCount = 1;
        rpci.pAttachments = &color_att;
        rpci.subpassCount = 1;
        rpci.pSubpasses = &subpass;
        rpci.dependencyCount = 1;
        rpci.pDependencies = &dep;
        VK_CHECK(vkCreateRenderPass(device, &rpci, nullptr, &render_pass));

        // Runtime-assembled SPIR-V modules.
        const auto vert_spv = BuildVertexSpirv();
        const auto frag_spv = BuildFragmentSpirv();

        VkShaderModuleCreateInfo vs_ci{};
        vs_ci.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO;
        vs_ci.codeSize = vert_spv.size() * sizeof(uint32_t);
        vs_ci.pCode = vert_spv.data();
        VkShaderModule vs_mod{};
        VK_CHECK(vkCreateShaderModule(device, &vs_ci, nullptr, &vs_mod));

        VkShaderModuleCreateInfo fs_ci{};
        fs_ci.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO;
        fs_ci.codeSize = frag_spv.size() * sizeof(uint32_t);
        fs_ci.pCode = frag_spv.data();
        VkShaderModule fs_mod{};
        VK_CHECK(vkCreateShaderModule(device, &fs_ci, nullptr, &fs_mod));

        VkPushConstantRange pcr{};
        pcr.stageFlags = VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT;
        pcr.offset = 0;
        pcr.size = sizeof(PushConstants);

        VkPipelineLayoutCreateInfo plci{};
        plci.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO;
        plci.pushConstantRangeCount = 1;
        plci.pPushConstantRanges = &pcr;
        VK_CHECK(vkCreatePipelineLayout(device, &plci, nullptr, &pipeline_layout));

        VkPipelineShaderStageCreateInfo stages[2]{};
        stages[0].sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
        stages[0].stage = VK_SHADER_STAGE_VERTEX_BIT;
        stages[0].module = vs_mod;
        stages[0].pName = "main";
        stages[1].sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
        stages[1].stage = VK_SHADER_STAGE_FRAGMENT_BIT;
        stages[1].module = fs_mod;
        stages[1].pName = "main";

        VkVertexInputBindingDescription vib{};
        vib.binding = 0;
        vib.stride = sizeof(Vertex);
        vib.inputRate = VK_VERTEX_INPUT_RATE_VERTEX;

        VkVertexInputAttributeDescription via{};
        via.location = 0;
        via.binding = 0;
        via.format = VK_FORMAT_R32G32B32A32_SFLOAT;
        via.offset = 0;

        VkPipelineVertexInputStateCreateInfo vi{};
        vi.sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO;
        vi.vertexBindingDescriptionCount = 1;
        vi.pVertexBindingDescriptions = &vib;
        vi.vertexAttributeDescriptionCount = 1;
        vi.pVertexAttributeDescriptions = &via;

        VkPipelineInputAssemblyStateCreateInfo ia{};
        ia.sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO;
        ia.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;

        VkPipelineViewportStateCreateInfo vp{};
        vp.sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO;
        vp.viewportCount = 1;
        vp.scissorCount = 1;

        VkPipelineRasterizationStateCreateInfo rs{};
        rs.sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO;
        rs.polygonMode = VK_POLYGON_MODE_FILL;
        rs.cullMode = VK_CULL_MODE_NONE;
        rs.frontFace = VK_FRONT_FACE_COUNTER_CLOCKWISE;
        rs.lineWidth = 1.0f;

        VkPipelineMultisampleStateCreateInfo ms{};
        ms.sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO;
        ms.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;

        VkPipelineColorBlendAttachmentState cba{};
        cba.colorWriteMask = VK_COLOR_COMPONENT_R_BIT | VK_COLOR_COMPONENT_G_BIT |
                             VK_COLOR_COMPONENT_B_BIT | VK_COLOR_COMPONENT_A_BIT;

        VkPipelineColorBlendStateCreateInfo cb{};
        cb.sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO;
        cb.attachmentCount = 1;
        cb.pAttachments = &cba;

        const VkDynamicState dyn_states[2] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR};
        VkPipelineDynamicStateCreateInfo ds{};
        ds.sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO;
        ds.dynamicStateCount = 2;
        ds.pDynamicStates = dyn_states;

        VkGraphicsPipelineCreateInfo gpci{};
        gpci.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO;
        gpci.stageCount = 2;
        gpci.pStages = stages;
        gpci.pVertexInputState = &vi;
        gpci.pInputAssemblyState = &ia;
        gpci.pViewportState = &vp;
        gpci.pRasterizationState = &rs;
        gpci.pMultisampleState = &ms;
        gpci.pColorBlendState = &cb;
        gpci.pDynamicState = &ds;
        gpci.layout = pipeline_layout;
        gpci.renderPass = render_pass;
        gpci.subpass = 0;
        VK_CHECK(vkCreateGraphicsPipelines(device, VK_NULL_HANDLE, 1, &gpci, nullptr, &pipeline));

        vkDestroyShaderModule(device, fs_mod, nullptr);
        vkDestroyShaderModule(device, vs_mod, nullptr);

        // Vertex buffer with 3 quad templates:
        //   [0..5]   3D world-space backdrop plane [-16, +16] x [-16, +16] at Z = 4.0
        //   [6..11]  3D world-space 1:1 square calibration quad [-0.4, +0.4] x [-0.4, +0.4] at Z = 4.0
        //   [12..17] 2D unit quad [-1, +1] x [-1, +1] at Z = 1.0 (HUD safe-area & movie draws)
        const std::array<Vertex, 18> verts = {{
            {-16.0f, -16.0f, 4.0f, 1.0f}, {16.0f, -16.0f, 4.0f, 1.0f}, {16.0f, 16.0f, 4.0f, 1.0f},
            {-16.0f, -16.0f, 4.0f, 1.0f}, {16.0f, 16.0f, 4.0f, 1.0f},  {-16.0f, 16.0f, 4.0f, 1.0f},
            {-0.4f, -0.4f, 4.0f, 1.0f},   {0.4f, -0.4f, 4.0f, 1.0f},   {0.4f, 0.4f, 4.0f, 1.0f},
            {-0.4f, -0.4f, 4.0f, 1.0f},   {0.4f, 0.4f, 4.0f, 1.0f},    {-0.4f, 0.4f, 4.0f, 1.0f},
            {-1.0f, -1.0f, 1.0f, 1.0f},   {1.0f, -1.0f, 1.0f, 1.0f},   {1.0f, 1.0f, 1.0f, 1.0f},
            {-1.0f, -1.0f, 1.0f, 1.0f},   {1.0f, 1.0f, 1.0f, 1.0f},    {-1.0f, 1.0f, 1.0f, 1.0f},
        }};

        VkBufferCreateInfo vbci{};
        vbci.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
        vbci.size = sizeof(verts);
        vbci.usage = VK_BUFFER_USAGE_VERTEX_BUFFER_BIT;
        vbci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        VK_CHECK(vkCreateBuffer(device, &vbci, nullptr, &vertex_buf));

        VkMemoryRequirements vb_req{};
        vkGetBufferMemoryRequirements(device, vertex_buf, &vb_req);
        VkMemoryAllocateInfo vb_mai{};
        vb_mai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        vb_mai.allocationSize = vb_req.size;
        vb_mai.memoryTypeIndex = FindMemoryType(
            vb_req.memoryTypeBits,
            VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        VK_CHECK(vkAllocateMemory(device, &vb_mai, nullptr, &vertex_mem));
        VK_CHECK(vkBindBufferMemory(device, vertex_buf, vertex_mem, 0));
        void* vb_ptr = nullptr;
        VK_CHECK(vkMapMemory(device, vertex_mem, 0, sizeof(verts), 0, &vb_ptr));
        std::memcpy(vb_ptr, verts.data(), sizeof(verts));
        vkUnmapMemory(device, vertex_mem);

        // Shared host-visible readback buffer sized to the largest simulated window.
        readback_capacity = max_readback_bytes;
        VkBufferCreateInfo rbci{};
        rbci.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
        rbci.size = readback_capacity;
        rbci.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
        rbci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        VK_CHECK(vkCreateBuffer(device, &rbci, nullptr, &readback_buf));

        VkMemoryRequirements rb_req{};
        vkGetBufferMemoryRequirements(device, readback_buf, &rb_req);
        VkMemoryAllocateInfo rb_mai{};
        rb_mai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        rb_mai.allocationSize = rb_req.size;
        rb_mai.memoryTypeIndex = FindMemoryType(
            rb_req.memoryTypeBits,
            VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        VK_CHECK(vkAllocateMemory(device, &rb_mai, nullptr, &readback_mem));
        VK_CHECK(vkBindBufferMemory(device, readback_buf, readback_mem, 0));
        VK_CHECK(vkMapMemory(device, readback_mem, 0, readback_capacity, 0, &readback_mapped));
    }

    void Shutdown() {
        if (readback_mapped) {
            vkUnmapMemory(device, readback_mem);
            readback_mapped = nullptr;
        }
        vkDestroyBuffer(device, readback_buf, nullptr);
        vkFreeMemory(device, readback_mem, nullptr);
        vkDestroyBuffer(device, vertex_buf, nullptr);
        vkFreeMemory(device, vertex_mem, nullptr);
        vkDestroyPipeline(device, pipeline, nullptr);
        vkDestroyPipelineLayout(device, pipeline_layout, nullptr);
        vkDestroyRenderPass(device, render_pass, nullptr);
        vkDestroyCommandPool(device, cmd_pool, nullptr);
        vkDestroyDevice(device, nullptr);
        vkDestroyInstance(instance, nullptr);
    }
};

struct WindowTarget {
    VkImage image{};
    VkDeviceMemory memory{};
    VkImageView view{};
    VkFramebuffer fb{};

    void Create(const OffscreenVulkan& vk, uint32_t width, uint32_t height) {
        VkImageCreateInfo ici{};
        ici.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;
        ici.imageType = VK_IMAGE_TYPE_2D;
        ici.format = VK_FORMAT_R8G8B8A8_UNORM;
        ici.extent = {width, height, 1};
        ici.mipLevels = 1;
        ici.arrayLayers = 1;
        ici.samples = VK_SAMPLE_COUNT_1_BIT;
        ici.tiling = VK_IMAGE_TILING_OPTIMAL;
        ici.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
        ici.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        ici.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        VK_CHECK(vkCreateImage(vk.device, &ici, nullptr, &image));

        VkMemoryRequirements req{};
        vkGetImageMemoryRequirements(vk.device, image, &req);
        VkMemoryAllocateInfo mai{};
        mai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        mai.allocationSize = req.size;
        mai.memoryTypeIndex = vk.FindMemoryType(req.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
        VK_CHECK(vkAllocateMemory(vk.device, &mai, nullptr, &memory));
        VK_CHECK(vkBindImageMemory(vk.device, image, memory, 0));

        VkImageViewCreateInfo ivci{};
        ivci.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO;
        ivci.image = image;
        ivci.viewType = VK_IMAGE_VIEW_TYPE_2D;
        ivci.format = VK_FORMAT_R8G8B8A8_UNORM;
        ivci.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        VK_CHECK(vkCreateImageView(vk.device, &ivci, nullptr, &view));

        VkFramebufferCreateInfo fbci{};
        fbci.sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO;
        fbci.renderPass = vk.render_pass;
        fbci.attachmentCount = 1;
        fbci.pAttachments = &view;
        fbci.width = width;
        fbci.height = height;
        fbci.layers = 1;
        VK_CHECK(vkCreateFramebuffer(vk.device, &fbci, nullptr, &fb));
    }

    void Destroy(const OffscreenVulkan& vk) {
        vkDestroyFramebuffer(vk.device, fb, nullptr);
        vkDestroyImageView(vk.device, view, nullptr);
        vkDestroyImage(vk.device, image, nullptr);
        vkFreeMemory(vk.device, memory, nullptr);
    }
};

struct SimulatedWindow {
    const char* aspect_label;
    const char* file_tag;
    uint32_t width;
    uint32_t height;
    uint32_t expected_fov_mode;
};

constexpr std::array<SimulatedWindow, 6> kSimulatedWindows = {{
    {"6:5", "6x5_2208x1840", 2208, 1840, 2},           // Pixel Fold inner unfolded
    {"3:2", "3x2_2266x1488", 2266, 1488, 2},           // iPad mini
    {"16:9", "16x9_1920x1080", 1920, 1080, 0},         // 1080p reference baseline
    {"16:10", "16x10_1280x800", 1280, 800, 2},         // Steam Deck / handheld
    {"17.4:9", "17_4x9_2092x1080", 2092, 1080, 1},     // iPhone / Fold cover landscape
    {"9:17.4", "9x17_4_1080x2092", 1080, 2092, 2},     // Rotated portrait cover
}};

void SubmitAndReadback(OffscreenVulkan& vk, VkImage src_image, uint32_t width, uint32_t height) {
    VkBufferImageCopy copy{};
    copy.bufferOffset = 0;
    copy.bufferRowLength = 0;
    copy.bufferImageHeight = 0;
    copy.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
    copy.imageOffset = {0, 0, 0};
    copy.imageExtent = {width, height, 1};
    vkCmdCopyImageToBuffer(vk.cmd, src_image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                           vk.readback_buf, 1, &copy);

    VkMemoryBarrier host_bar{};
    host_bar.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER;
    host_bar.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
    host_bar.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
    vkCmdPipelineBarrier(vk.cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1,
                         &host_bar, 0, nullptr, 0, nullptr);
    VK_CHECK(vkEndCommandBuffer(vk.cmd));

    VkSubmitInfo si{};
    si.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    si.commandBufferCount = 1;
    si.pCommandBuffers = &vk.cmd;
    VK_CHECK(vkQueueSubmit(vk.queue, 1, &si, VK_NULL_HANDLE));
    VK_CHECK(vkQueueWaitIdle(vk.queue));
}

void RunSimulatedSuite(OffscreenVulkan& vk, const std::filesystem::path& dump_dir,
                       bool verify_written_ppms) {
    // 16:9 reference camera focal lengths: vertical cot(fov_y/2) = 2.5, horizontal = 2.5 / (16/9).
    constexpr float kBaseProjY = 2.5f;
    constexpr float kBaseProjX = kBaseProjY / (16.0f / 9.0f); // 1.40625
    // At Z = 4.0, the 0.8 x 0.8 world-space square spans 0.2 * proj in NDC -> 270x270 px at 1080p.
    constexpr float kRef1080pSquarePx = 270.0f;
    constexpr float kRef16x9WidthFraction = kRef1080pSquarePx / 1920.0f; // 0.140625

    for (const auto& win : kSimulatedWindows) {
        const uint32_t W = win.width;
        const uint32_t H = win.height;
        const BbFovScale fov = bbgpu_fov_scale_for(W, H);
        assert(fov.mode == win.expected_fov_mode);

        const BbMovieRect safe_rect = ComputeFitRect(W, H, 16, 9);
        const Vulkan::UiComposition::SafeRect ui_safe{
            safe_rect.x, safe_rect.y, safe_rect.width, safe_rect.height};
        const auto ui_xform =
            Vulkan::UiComposition::Anchor(1920, 1080, W, H, true, true, ui_safe);

        // Verify BbOverlay scale, Menu(), and ResizeBanner() bounds for this simulated window.
        {
            const float ov_scale = BbOverlay::ComputeOverlayBaseScale(W, H);
            const auto menu = BbOverlay::ComputeMenuPlacement(0.0f, 0.0f, float(W), float(H), ov_scale);
            const auto banner =
                BbOverlay::ComputeBannerPlacement(0.0f, 0.0f, float(W), float(H), ov_scale);
            assert(menu.pos_x >= 0.0f && menu.pos_y >= 0.0f);
            assert(menu.pos_x + menu.init_w <= float(W) + 1e-3f);
            assert(menu.pos_x + menu.max_w <= float(W) + 1e-3f);
            assert(menu.pos_y + menu.max_h <= float(H) + 1e-3f);
            assert(banner.center_x - banner.max_w * 0.5f >= -1e-3f);
            assert(banner.center_x + banner.max_w * 0.5f <= float(W) + 1e-3f);
            assert(banner.top_y >= -1e-3f && banner.bottom_y <= float(H) + 1e-3f);
        }

        // Verify M21c (#897) projection scale converts BOTH an aspect-patched guest projection
        // (which is Hor- on tall screens!) AND an unpatched 16:9 guest projection into the exact
        // target Hor+ / Vert+ projection (kBaseProjX / fov.horizontal, kBaseProjY / fov.vertical).
        const float expected_proj_x = kBaseProjX / fov.horizontal;
        const float expected_proj_y = kBaseProjY / fov.vertical;

        const float patched_guest_px = kBaseProjY / (float(W) / float(H));
        const float patched_guest_py = kBaseProjY;
        const auto [sx_patched, sy_patched] =
            ComputeM21cProjectionScale(patched_guest_px, patched_guest_py, fov);
        const float proj_x = patched_guest_px * sx_patched;
        const float proj_y = patched_guest_py * sy_patched;
        assert(std::fabs(proj_x - expected_proj_x) < 1e-4f);
        assert(std::fabs(proj_y - expected_proj_y) < 1e-4f);

        const auto [sx_unpatched, sy_unpatched] =
            ComputeM21cProjectionScale(kBaseProjX, kBaseProjY, fov);
        assert(std::fabs(kBaseProjX * sx_unpatched - expected_proj_x) < 1e-4f);
        assert(std::fabs(kBaseProjY * sy_unpatched - expected_proj_y) < 1e-4f);

        WindowTarget target;
        target.Create(vk, W, H);
        const auto* pixels = static_cast<const uint8_t*>(vk.readback_mapped);
        const auto px_at = [&](uint32_t x, uint32_t y) -> const uint8_t* {
            assert(x < W && y < H);
            return pixels + (size_t(y) * size_t(W) + size_t(x)) * 4u;
        };

        uint32_t scene_sq_w = 0;
        uint32_t scene_sq_h = 0;

        // =========================================================================
        // PASS A: 3D Hor+/Vert+ Perspective Scene + M21b Centered 16:9 HUD Safe Box
        // =========================================================================
        {
            VK_CHECK(vkResetCommandBuffer(vk.cmd, 0));
            VkCommandBufferBeginInfo cbbi{};
            cbbi.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
            VK_CHECK(vkBeginCommandBuffer(vk.cmd, &cbbi));

            VkClearValue clear_black{};
            clear_black.color = {{0.0f, 0.0f, 0.0f, 1.0f}};
            VkRenderPassBeginInfo rpbi{};
            rpbi.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO;
            rpbi.renderPass = vk.render_pass;
            rpbi.framebuffer = target.fb;
            rpbi.renderArea = {{0, 0}, {W, H}};
            rpbi.clearValueCount = 1;
            rpbi.pClearValues = &clear_black;
            vkCmdBeginRenderPass(vk.cmd, &rpbi, VK_SUBPASS_CONTENTS_INLINE);
            vkCmdBindPipeline(vk.cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, vk.pipeline);

            const VkDeviceSize vb_offset = 0;
            vkCmdBindVertexBuffers(vk.cmd, 0, 1, &vk.vertex_buf, &vb_offset);

            // 1. Full-window 3D perspective viewport (zero black bars in 3D gameplay).
            const VkViewport full_vp{0.0f, 0.0f, float(W), float(H), 0.0f, 1.0f};
            const VkRect2D full_sc{{0, 0}, {W, H}};
            vkCmdSetViewport(vk.cmd, 0, 1, &full_vp);
            vkCmdSetScissor(vk.cmd, 0, 1, &full_sc);

            const PushConstants bg_pc{{proj_x, proj_y, 0.0f, 0.0f}, ToFloatColor(kSceneBg)};
            vkCmdPushConstants(vk.cmd, vk.pipeline_layout,
                               VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                               sizeof(bg_pc), &bg_pc);
            vkCmdDraw(vk.cmd, 6, 1, 0, 0);

            const PushConstants sq_pc{{proj_x, proj_y, 0.0f, 0.0f}, ToFloatColor(kSceneSquare)};
            vkCmdPushConstants(vk.cmd, vk.pipeline_layout,
                               VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                               sizeof(sq_pc), &sq_pc);
            vkCmdDraw(vk.cmd, 6, 1, 6, 0);

            // 2. M21b HUD corner markers anchored inside the centered 16:9 HUD safe area.
            const VkViewport hud_vp{ui_xform.offset[0],
                                    ui_xform.offset[1],
                                    1920.0f * ui_xform.scale[0],
                                    1080.0f * ui_xform.scale[1],
                                    0.0f,
                                    1.0f};
            const VkRect2D hud_sc{{int32_t(safe_rect.x), int32_t(safe_rect.y)},
                                  {safe_rect.width, safe_rect.height}};
            vkCmdSetViewport(vk.cmd, 0, 1, &hud_vp);
            vkCmdSetScissor(vk.cmd, 0, 1, &hud_sc);

            constexpr float marker_hw = 96.0f / 1920.0f;
            constexpr float marker_hh = 96.0f / 1080.0f;
            constexpr float inset_x = (24.0f + 48.0f) / 960.0f;
            constexpr float inset_y = (24.0f + 48.0f) / 540.0f;
            const std::array<std::array<float, 2>, 4> corners = {{
                {-1.0f + inset_x, -1.0f + inset_y},
                {1.0f - inset_x, -1.0f + inset_y},
                {-1.0f + inset_x, 1.0f - inset_y},
                {1.0f - inset_x, 1.0f - inset_y},
            }};
            for (const auto& [cx, cy] : corners) {
                const PushConstants hud_pc{
                    {marker_hw, marker_hh, cx, cy}, ToFloatColor(kHudMarker)};
                vkCmdPushConstants(vk.cmd, vk.pipeline_layout,
                                   VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                                   sizeof(hud_pc), &hud_pc);
                vkCmdDraw(vk.cmd, 6, 1, 12, 0);
            }

            vkCmdEndRenderPass(vk.cmd);
            SubmitAndReadback(vk, target.image, W, H);

            if (!dump_dir.empty()) {
                const auto ppm_path =
                    dump_dir / (std::string("m21_") + win.file_tag + "_pass_a_scene_hud.ppm");
                WritePpm(ppm_path, pixels, W, H);
                if (verify_written_ppms) {
                    VerifyPpmFile(ppm_path, W, H);
                }
            }

            // Verify zero black bars in 3D gameplay: all 4 extreme window corners are 3D scene color.
            assert(ColorMatches(px_at(0, 0), kSceneBg));
            assert(ColorMatches(px_at(W - 1, 0), kSceneBg));
            assert(ColorMatches(px_at(0, H - 1), kSceneBg));
            assert(ColorMatches(px_at(W - 1, H - 1), kSceneBg));

            // Verify 3D world-space square projects to an exact 1:1 pixel square (zero stretching!).
            const BoundingBox sq_box = MeasureColorBounds(pixels, W, H, kSceneSquare);
            assert(sq_box.found);
            scene_sq_w = sq_box.Width();
            scene_sq_h = sq_box.Height();
            assert(std::abs(int(scene_sq_w) - int(scene_sq_h)) <= 2);

            if (fov.mode == 1) {
                // Hor+ (ultrawide 17.4:9): vertical FOV is preserved identically to 1080p.
                assert(std::abs(float(scene_sq_h) - kRef1080pSquarePx) <= 2.0f);
            } else if (fov.mode == 2) {
                // Vert+ (tall 16:10, 3:2, 6:5, portrait 9:17.4): horizontal 16:9 FOV is preserved!
                const float width_frac = float(scene_sq_w) / float(W);
                assert(std::fabs(width_frac - kRef16x9WidthFraction) <= 0.003f);
            } else {
                assert(std::abs(float(scene_sq_w) - kRef1080pSquarePx) <= 2.0f);
                assert(std::abs(float(scene_sq_h) - kRef1080pSquarePx) <= 2.0f);
            }

            // Verify M21b HUD corner markers appear inside all 4 corners of the 16:9 safe box...
            const uint32_t hud_off_x = uint32_t(std::lround(72.0f * ui_xform.scale[0]));
            const uint32_t hud_off_y = uint32_t(std::lround(72.0f * ui_xform.scale[1]));
            assert(ColorMatches(px_at(safe_rect.x + hud_off_x, safe_rect.y + hud_off_y), kHudMarker));
            assert(ColorMatches(
                px_at(safe_rect.x + safe_rect.width - 1 - hud_off_x, safe_rect.y + hud_off_y),
                kHudMarker));
            assert(ColorMatches(
                px_at(safe_rect.x + hud_off_x, safe_rect.y + safe_rect.height - 1 - hud_off_y),
                kHudMarker));
            assert(ColorMatches(px_at(safe_rect.x + safe_rect.width - 1 - hud_off_x,
                                      safe_rect.y + safe_rect.height - 1 - hud_off_y),
                                kHudMarker));

            // ...and outside the centered 16:9 safe box is pure 3D scene (HUD is never stretched!).
            if (safe_rect.x > 4) {
                assert(ColorMatches(px_at(safe_rect.x / 2, hud_off_y), kSceneBg));
                assert(ColorMatches(px_at(W - 1 - safe_rect.x / 2, hud_off_y), kSceneBg));
            }
            if (safe_rect.y > 4) {
                assert(ColorMatches(px_at(hud_off_x, safe_rect.y / 2), kSceneBg));
                assert(ColorMatches(px_at(hud_off_x, H - 1 - safe_rect.y / 2), kSceneBg));
            }
        }

        // =========================================================================
        // PASS B: M21d Pre-rendered 16:9 Movie Letterbox / Pillarbox & 1:1 Fidelity
        // =========================================================================
        {
            const BbMovieRect movie_rect = ComputeFitRect(W, H, 1920, 1080);

            VK_CHECK(vkResetCommandBuffer(vk.cmd, 0));
            VkCommandBufferBeginInfo cbbi{};
            cbbi.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
            VK_CHECK(vkBeginCommandBuffer(vk.cmd, &cbbi));

            VkClearValue clear_black{};
            clear_black.color = {{0.0f, 0.0f, 0.0f, 1.0f}};
            VkRenderPassBeginInfo rpbi{};
            rpbi.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO;
            rpbi.renderPass = vk.render_pass;
            rpbi.framebuffer = target.fb;
            rpbi.renderArea = {{0, 0}, {W, H}};
            rpbi.clearValueCount = 1;
            rpbi.pClearValues = &clear_black;
            vkCmdBeginRenderPass(vk.cmd, &rpbi, VK_SUBPASS_CONTENTS_INLINE);
            vkCmdBindPipeline(vk.cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, vk.pipeline);

            const VkDeviceSize vb_offset = 0;
            vkCmdBindVertexBuffers(vk.cmd, 0, 1, &vk.vertex_buf, &vb_offset);

            const VkViewport movie_vp{float(movie_rect.x),     float(movie_rect.y),
                                      float(movie_rect.width), float(movie_rect.height),
                                      0.0f,                    1.0f};
            const VkRect2D movie_sc{{int32_t(movie_rect.x), int32_t(movie_rect.y)},
                                    {movie_rect.width, movie_rect.height}};
            vkCmdSetViewport(vk.cmd, 0, 1, &movie_vp);
            vkCmdSetScissor(vk.cmd, 0, 1, &movie_sc);

            // Full 16:9 movie canvas inside fitted rect.
            const PushConstants movie_bg_pc{{1.0f, 1.0f, 0.0f, 0.0f}, ToFloatColor(kMovieBg)};
            vkCmdPushConstants(vk.cmd, vk.pipeline_layout,
                               VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                               sizeof(movie_bg_pc), &movie_bg_pc);
            vkCmdDraw(vk.cmd, 6, 1, 12, 0);

            // 1:1 square calibration marker (240x240 px in 1920x1080 movie space).
            const PushConstants movie_sq_pc{
                {240.0f / 1920.0f, 240.0f / 1080.0f, 0.0f, 0.0f}, ToFloatColor(kMovieSquare)};
            vkCmdPushConstants(vk.cmd, vk.pipeline_layout,
                               VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                               sizeof(movie_sq_pc), &movie_sq_pc);
            vkCmdDraw(vk.cmd, 6, 1, 12, 0);

            vkCmdEndRenderPass(vk.cmd);
            SubmitAndReadback(vk, target.image, W, H);

            if (!dump_dir.empty()) {
                const auto ppm_path =
                    dump_dir / (std::string("m21_") + win.file_tag + "_pass_b_movie.ppm");
                WritePpm(ppm_path, pixels, W, H);
                if (verify_written_ppms) {
                    VerifyPpmFile(ppm_path, W, H);
                }
            }

            // Verify pillarbox bars (ultrawide 17.4:9) or letterbox bars (16:10, 3:2, 6:5, 9:17.4).
            const uint32_t bar_left = movie_rect.x;
            const uint32_t bar_right = movie_rect.x + movie_rect.width;
            const uint32_t bar_top = movie_rect.y;
            const uint32_t bar_bottom = movie_rect.y + movie_rect.height;

            if (bar_left > 0) {
                for (uint32_t x : {0u, bar_left / 2u, bar_left - 1u}) {
                    assert(ColorMatches(px_at(x, H / 2u), kBlack, 0));
                }
                for (uint32_t x : {bar_right, bar_right + (W - bar_right) / 2u, W - 1u}) {
                    assert(ColorMatches(px_at(x, H / 2u), kBlack, 0));
                }
            }
            if (bar_top > 0) {
                for (uint32_t y : {0u, bar_top / 2u, bar_top - 1u}) {
                    assert(ColorMatches(px_at(W / 2u, y), kBlack, 0));
                }
                for (uint32_t y : {bar_bottom, bar_bottom + (H - bar_bottom) / 2u, H - 1u}) {
                    assert(ColorMatches(px_at(W / 2u, y), kBlack, 0));
                }
            }
            assert(ColorMatches(px_at(bar_left + 1u, bar_top + 1u), kMovieBg));
            assert(ColorMatches(px_at(bar_right - 2u, bar_bottom - 2u), kMovieBg));

            const BoundingBox movie_sq = MeasureColorBounds(pixels, W, H, kMovieSquare);
            assert(movie_sq.found);
            assert(std::abs(int(movie_sq.Width()) - int(movie_sq.Height())) <= 2);

            std::printf("  [%s %ux%u] fov(mode=%u, h=%.4f, v=%.4f) 3D_sq=%ux%u HUD_safe=(%u,%u %ux%u) "
                        "movie_fit=(%u,%u %ux%u) movie_sq=%ux%u PASS\n",
                        win.aspect_label, W, H, fov.mode, fov.horizontal, fov.vertical,
                        scene_sq_w, scene_sq_h, safe_rect.x, safe_rect.y, safe_rect.width,
                        safe_rect.height, movie_rect.x, movie_rect.y, movie_rect.width,
                        movie_rect.height, movie_sq.Width(), movie_sq.Height());
        }

        target.Destroy(vk);
    }
}

} // namespace

int main() {
    size_t max_bytes = 0;
    for (const auto& w : kSimulatedWindows) {
        max_bytes = std::max(max_bytes, size_t(w.width) * size_t(w.height) * 4u);
    }

    OffscreenVulkan vk;
    vk.Init(max_bytes);

    const char* env_dir = std::getenv("BB_M21_SCREENSHOT_DIR");
    if (env_dir && *env_dir) {
        const std::filesystem::path out_dir{env_dir};
        RunSimulatedSuite(vk, out_dir, true);
        std::printf("M21 simulated windows: wrote verified PPM screenshots to %s\n", env_dir);
    } else {
#ifdef _WIN32
        const int pid = _getpid();
#else
        const int pid = int(getpid());
#endif
        const std::filesystem::path temp_dir =
            std::filesystem::temp_directory_path() / ("bb_m21_sim_shots_" + std::to_string(pid));
        std::filesystem::remove_all(temp_dir);
        RunSimulatedSuite(vk, temp_dir, true);
        std::filesystem::remove_all(temp_dir);
        assert(!std::filesystem::exists(temp_dir));
    }

    vk.Shutdown();
    std::puts("m21-simulated-windows-test: PASS (6:5, 3:2, 16:9, 16:10, 17.4:9 + portrait 9:17.4)");
    return 0;
}
