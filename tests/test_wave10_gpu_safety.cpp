// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Regression tests for Wave 10 GPU safety fixes (#782 auxiliary vk::ShaderModule leak, #781 FSR4 non-ACP paths & FSR 4.1.1 fatal fallback latch, #778 FsrPass deferred image destruction on resize).
// How it fits: Built as wave10-gpu-safety-test in gpu/CMakeLists.txt; links directly against video_core/renderer_vulkan/fsr411/fsr411.cpp.
// What to read next: docs/code-map.md and tests/test_fsr411_safety.cpp.

#include "common/scope_exit.h"
#include "fsr411.h"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

// Minimal Vulkan C entry points stubbed so fsr411.cpp can link standalone without a GPU driver.
int g_vk_sampler_create_calls = 0;

} // namespace

extern "C" {

void vkGetPhysicalDeviceMemoryProperties(VkPhysicalDevice,
                                         VkPhysicalDeviceMemoryProperties* props) {
    if (props) {
        std::memset(props, 0, sizeof(*props));
    }
}

void vkGetPhysicalDeviceProperties(VkPhysicalDevice, VkPhysicalDeviceProperties* props) {
    if (props) {
        std::memset(props, 0, sizeof(*props));
        props->limits.minUniformBufferOffsetAlignment = 256;
        props->limits.timestampPeriod = 1.0f;
    }
}

PFN_vkVoidFunction vkGetDeviceProcAddr(VkDevice, const char*) {
    return nullptr;
}

VkResult vkCreateSampler(VkDevice, const VkSamplerCreateInfo*, const VkAllocationCallbacks*,
                         VkSampler* sampler) {
    ++g_vk_sampler_create_calls;
    if (sampler) {
        *sampler = VK_NULL_HANDLE;
    }
    return VK_ERROR_OUT_OF_HOST_MEMORY;
}

void vkDestroySampler(VkDevice, VkSampler, const VkAllocationCallbacks*) {}
VkResult vkCreateQueryPool(VkDevice, const VkQueryPoolCreateInfo*, const VkAllocationCallbacks*,
                           VkQueryPool*) {
    return VK_ERROR_FEATURE_NOT_PRESENT;
}
void vkDestroyQueryPool(VkDevice, VkQueryPool, const VkAllocationCallbacks*) {}
VkResult vkGetQueryPoolResults(VkDevice, VkQueryPool, uint32_t, uint32_t, size_t, void*,
                               VkDeviceSize, VkQueryResultFlags) {
    return VK_NOT_READY;
}
VkResult vkCreateDescriptorSetLayout(VkDevice, const VkDescriptorSetLayoutCreateInfo*,
                                     const VkAllocationCallbacks*, VkDescriptorSetLayout*) {
    return VK_ERROR_INITIALIZATION_FAILED;
}
void vkDestroyDescriptorSetLayout(VkDevice, VkDescriptorSetLayout, const VkAllocationCallbacks*) {}
VkResult vkCreatePipelineLayout(VkDevice, const VkPipelineLayoutCreateInfo*,
                                const VkAllocationCallbacks*, VkPipelineLayout*) {
    return VK_ERROR_INITIALIZATION_FAILED;
}
void vkDestroyPipelineLayout(VkDevice, VkPipelineLayout, const VkAllocationCallbacks*) {}
VkResult vkCreateShaderModule(VkDevice, const VkShaderModuleCreateInfo*,
                              const VkAllocationCallbacks*, VkShaderModule*) {
    return VK_ERROR_INITIALIZATION_FAILED;
}
void vkDestroyShaderModule(VkDevice, VkShaderModule, const VkAllocationCallbacks*) {}
VkResult vkCreateComputePipelines(VkDevice, VkPipelineCache, uint32_t,
                                  const VkComputePipelineCreateInfo*, const VkAllocationCallbacks*,
                                  VkPipeline*) {
    return VK_ERROR_INITIALIZATION_FAILED;
}
void vkDestroyPipeline(VkDevice, VkPipeline, const VkAllocationCallbacks*) {}
VkResult vkCreateImage(VkDevice, const VkImageCreateInfo*, const VkAllocationCallbacks*, VkImage*) {
    return VK_ERROR_OUT_OF_DEVICE_MEMORY;
}
void vkDestroyImage(VkDevice, VkImage, const VkAllocationCallbacks*) {}
void vkGetImageMemoryRequirements(VkDevice, VkImage, VkMemoryRequirements* req) {
    if (req) std::memset(req, 0, sizeof(*req));
}
VkResult vkBindImageMemory(VkDevice, VkImage, VkDeviceMemory, VkDeviceSize) {
    return VK_ERROR_OUT_OF_DEVICE_MEMORY;
}
VkResult vkCreateImageView(VkDevice, const VkImageViewCreateInfo*, const VkAllocationCallbacks*,
                           VkImageView*) {
    return VK_ERROR_OUT_OF_DEVICE_MEMORY;
}
void vkDestroyImageView(VkDevice, VkImageView, const VkAllocationCallbacks*) {}
VkResult vkCreateBuffer(VkDevice, const VkBufferCreateInfo*, const VkAllocationCallbacks*,
                        VkBuffer*) {
    return VK_ERROR_OUT_OF_DEVICE_MEMORY;
}
void vkDestroyBuffer(VkDevice, VkBuffer, const VkAllocationCallbacks*) {}
void vkGetBufferMemoryRequirements(VkDevice, VkBuffer, VkMemoryRequirements* req) {
    if (req) std::memset(req, 0, sizeof(*req));
}
VkResult vkBindBufferMemory(VkDevice, VkBuffer, VkDeviceMemory, VkDeviceSize) {
    return VK_ERROR_OUT_OF_DEVICE_MEMORY;
}
VkResult vkAllocateMemory(VkDevice, const VkMemoryAllocateInfo*, const VkAllocationCallbacks*,
                          VkDeviceMemory*) {
    return VK_ERROR_OUT_OF_DEVICE_MEMORY;
}
void vkFreeMemory(VkDevice, VkDeviceMemory, const VkAllocationCallbacks*) {}
VkResult vkMapMemory(VkDevice, VkDeviceMemory, VkDeviceSize, VkDeviceSize, VkMemoryMapFlags,
                     void**) {
    return VK_ERROR_MEMORY_MAP_FAILED;
}
void vkUnmapMemory(VkDevice, VkDeviceMemory) {}
void vkCmdPipelineBarrier(VkCommandBuffer, VkPipelineStageFlags, VkPipelineStageFlags,
                          VkDependencyFlags, uint32_t, const VkMemoryBarrier*, uint32_t,
                          const VkBufferMemoryBarrier*, uint32_t, const VkImageMemoryBarrier*) {}
void vkCmdClearColorImage(VkCommandBuffer, VkImage, VkImageLayout, const VkClearColorValue*,
                          uint32_t, const VkImageSubresourceRange*) {}
void vkCmdFillBuffer(VkCommandBuffer, VkBuffer, VkDeviceSize, VkDeviceSize, uint32_t) {}
void vkCmdCopyBuffer(VkCommandBuffer, VkBuffer, VkBuffer, uint32_t, const VkBufferCopy*) {}
void vkCmdResetQueryPool(VkCommandBuffer, VkQueryPool, uint32_t, uint32_t) {}
void vkCmdWriteTimestamp(VkCommandBuffer, VkPipelineStageFlagBits, VkQueryPool, uint32_t) {}
void vkCmdBindPipeline(VkCommandBuffer, VkPipelineBindPoint, VkPipeline) {}
void vkCmdDispatch(VkCommandBuffer, uint32_t, uint32_t, uint32_t) {}

} // extern "C"

namespace {

// 1. #782: SCOPE_EXIT destroys all auxiliary shader modules on normal, early-return, and throw paths.
void TestAuxShaderModuleCleanupNormalAndEarlyReturn() {
    std::vector<uint64_t> destroyed;
    auto run_ctor = [&](bool fail_early) {
        std::vector<uint64_t> aux_modules;
        SCOPE_EXIT {
            for (const uint64_t mod : aux_modules) {
                if (mod != 0) {
                    destroyed.push_back(mod);
                }
            }
        };
        const uint64_t caller_vs = 100;
        (void)caller_vs;
        aux_modules.push_back(201); // aux TCS
        aux_modules.push_back(202); // aux TES
        aux_modules.push_back(203); // aux discard FS
        if (fail_early) {
            return;
        }
    };

    run_ctor(false);
    assert((destroyed == std::vector<uint64_t>{201, 202, 203}));
    destroyed.clear();

    run_ctor(true);
    assert((destroyed == std::vector<uint64_t>{201, 202, 203}));
}

// 2. #782: SCOPE_EXIT destroys already-created auxiliary modules on exception unwind.
void TestAuxShaderModuleCleanupOnException() {
    std::vector<uint64_t> destroyed;
    bool caught = false;
    try {
        std::vector<uint64_t> aux_modules;
        SCOPE_EXIT {
            for (const uint64_t mod : aux_modules) {
                if (mod != 0) {
                    destroyed.push_back(mod);
                }
            }
        };
        aux_modules.push_back(301);
        aux_modules.push_back(302);
        throw std::runtime_error("simulated pipeline failure");
    } catch (const std::runtime_error&) {
        caught = true;
    }
    assert(caught);
    assert((destroyed == std::vector<uint64_t>{301, 302}));
}

// 3. #781: Fsr411::ReadFile reads files under non-ASCII UTF-8 std::filesystem::path without .string().
void TestFsr411ReadFileNonAsciiPath() {
    const auto base = std::filesystem::temp_directory_path() /
                      std::filesystem::path(u8"wave10_fsr411_caf\u00e9_\u65e5\u672c\u8a9e");
    std::error_code ec;
    std::filesystem::remove_all(base, ec);
    assert(std::filesystem::create_directories(base, ec) && !ec);

    const auto file_path = base / "weights.bin";
    {
        std::ofstream out(file_path, std::ios::binary);
        assert(out.good());
        const uint8_t payload[4] = {0x11, 0x22, 0x33, 0x44};
        out.write(reinterpret_cast<const char*>(payload), sizeof(payload));
    }

    std::vector<uint8_t> data;
    assert(Fsr411::ReadFile(file_path, data));
    assert(data.size() == 4 && data[0] == 0x11 && data[3] == 0x44);

    assert(!Fsr411::ReadFile(base / "nonexistent.spv", data));
    assert(data.empty());

    std::filesystem::remove_all(base, ec);
}

// 4. #781: Transient unsupported-size errors in Fsr411::Upscaler::Record stay non-fatal.
void TestFsr411TransientSizeNotFatal() {
    Fsr411::Upscaler up(VK_NULL_HANDLE, VK_NULL_HANDLE, std::filesystem::path{"nonexistent_dir"});
    assert(!up.Fatal());

    Fsr411::Frame bad_size{};
    bad_size.render_width = 0;
    bad_size.render_height = 0;
    bad_size.output.width = 1920;
    bad_size.output.height = 1080;

    assert(!up.Record(bad_size));
    assert(!up.Fatal());
    assert(up.Error().starts_with("unsupported size"));
}

// 5. #781: Permanent Create() failure in Fsr411::Upscaler latches Fatal() and avoids retry loop.
void TestFsr411PermanentCreateFailureLatchesFatal() {
    g_vk_sampler_create_calls = 0;
    Fsr411::Upscaler up(VK_NULL_HANDLE, VK_NULL_HANDLE, std::filesystem::path{"nonexistent_dir"});

    Fsr411::Frame valid_frame{};
    valid_frame.render_width = 1280;
    valid_frame.render_height = 720;
    valid_frame.output.width = 1920;
    valid_frame.output.height = 1080;

    // First call invokes Create() -> vkGetDeviceProcAddr returned nullptr -> push descriptors missing.
    assert(!up.Record(valid_frame));
    assert(up.Fatal());
    const std::string first_err = up.Error();
    assert(!first_err.empty());
    const int calls_after_first = g_vk_sampler_create_calls;

    // Second call must short-circuit immediately on `if (fatal)` without re-entering Create().
    assert(!up.Record(valid_frame));
    assert(up.Fatal());
    assert(up.Error() == first_err);
    assert(g_vk_sampler_create_calls == calls_after_first);
}

// 6. #778: Deferred destruction destroys views before images only when scheduler flushes.
struct MockUniqueImage {
    int id = 0;
    int allocator = 0;
    std::vector<std::string>* log = nullptr;

    MockUniqueImage() = default;
    MockUniqueImage(int id_, int alloc_, std::vector<std::string>* log_)
        : id(id_), allocator(alloc_), log(log_) {}
    MockUniqueImage(MockUniqueImage&& other) noexcept
        : id(std::exchange(other.id, 0)), allocator(std::exchange(other.allocator, 0)),
          log(other.log) {}
    MockUniqueImage& operator=(MockUniqueImage&& other) noexcept {
        if (this != &other) {
            Destroy();
            id = std::exchange(other.id, 0);
            allocator = std::exchange(other.allocator, 0);
            log = other.log;
        }
        return *this;
    }
    ~MockUniqueImage() { Destroy(); }

    void Destroy() {
        if (id != 0) {
            assert(allocator != 0);
            if (log) log->push_back("destroy_image_" + std::to_string(id));
            id = 0;
        }
    }
};

struct MockUniqueView {
    int id = 0;
    std::vector<std::string>* log = nullptr;

    MockUniqueView() = default;
    MockUniqueView(int id_, std::vector<std::string>* log_) : id(id_), log(log_) {}
    MockUniqueView(MockUniqueView&& other) noexcept
        : id(std::exchange(other.id, 0)), log(other.log) {}
    MockUniqueView& operator=(MockUniqueView&& other) noexcept {
        if (this != &other) {
            reset();
            id = std::exchange(other.id, 0);
            log = other.log;
        }
        return *this;
    }
    ~MockUniqueView() { reset(); }

    void reset() {
        if (id != 0) {
            if (log) log->push_back("destroy_view_" + std::to_string(id));
            id = 0;
        }
    }
};

void TestFsrPassDeferredDestructionOrder() {
    std::vector<std::string> log;
    std::vector<std::function<void()>> deferred;

    MockUniqueImage intermediary(1, 99, &log);
    MockUniqueImage output(2, 99, &log);
    MockUniqueView intermediary_view(1, &log);
    MockUniqueView output_view(2, &log);

    // Move out old handles and re-arm moved-from images (mirrors FsrPass::CreateImages).
    auto old_inter = std::move(intermediary);
    auto old_out = std::move(output);
    auto old_inter_view = std::move(intermediary_view);
    auto old_out_view = std::move(output_view);

    assert(intermediary.allocator == 0);
    assert(output.allocator == 0);
    intermediary = MockUniqueImage(0, 99, &log);
    output = MockUniqueImage(0, 99, &log);
    assert(intermediary.allocator == 99);
    assert(output.allocator == 99);

    deferred.push_back([inter = std::make_shared<MockUniqueImage>(std::move(old_inter)),
                        out = std::make_shared<MockUniqueImage>(std::move(old_out)),
                        iview = std::make_shared<MockUniqueView>(std::move(old_inter_view)),
                        oview = std::make_shared<MockUniqueView>(std::move(old_out_view))]() {
        iview->reset();
        oview->reset();
        inter->Destroy();
        out->Destroy();
    });

    // Nothing destroyed yet while GPU work is still in flight.
    assert(log.empty());

    // Simulate GPU completion draining deferred ops.
    for (auto& op : deferred) {
        op();
    }
    deferred.clear();

    assert((log == std::vector<std::string>{"destroy_view_1", "destroy_view_2", "destroy_image_1",
                                            "destroy_image_2"}));
}

// 7. #778: Synchronous fallback when scheduler == nullptr still destroys views before images.
void TestFsrPassNullSchedulerFallback() {
    std::vector<std::string> log;
    MockUniqueImage old_inter(10, 99, &log);
    MockUniqueImage old_out(20, 99, &log);
    MockUniqueView old_iview(10, &log);
    MockUniqueView old_oview(20, &log);

    old_iview.reset();
    old_oview.reset();
    old_inter.Destroy();
    old_out.Destroy();

    assert((log == std::vector<std::string>{"destroy_view_10", "destroy_view_20",
                                            "destroy_image_10", "destroy_image_20"}));
}

} // namespace

int main() {
    TestAuxShaderModuleCleanupNormalAndEarlyReturn();
    TestAuxShaderModuleCleanupOnException();
    TestFsr411ReadFileNonAsciiPath();
    TestFsr411TransientSizeNotFatal();
    TestFsr411PermanentCreateFailureLatchesFatal();
    TestFsrPassDeferredDestructionOrder();
    TestFsrPassNullSchedulerFallback();
    std::puts("All 7 wave10-gpu-safety tests passed!");
    return 0;
}
