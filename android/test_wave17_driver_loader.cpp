// SPDX-License-Identifier: BSD-2-Clause
// Teaching guide — What it does: Wave 17 Issue #683 regression tests for android/driver_loader.cpp.
// How it fits: Compiled standalone with g++ -std=c++20 -fsanitize=address,undefined against android/driver_loader.cpp.
// What to read next: android/driver_loader.cpp and android/apk/src/driver.rs.
#include "android/driver_loader.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>

namespace {

struct MockState {
    bool allow_system = true;
    bool allow_custom = true;
    const char* reported_driver = "turnip";
    int open_system_calls = 0;
    int open_custom_calls = 0;
    int close_calls = 0;
    int fake_system_handle = 1;
    int fake_custom_handle = 2;
    bool allow_caps = true;
    BbAndroidVulkanCaps caps = {};
    std::string last_tmp_dir;
    std::string last_driver_dir;
    std::string last_driver_name;
};

MockState g_state;

void* MockOpenSystem(const char*) {
    ++g_state.open_system_calls;
    return g_state.allow_system ? &g_state.fake_system_handle : nullptr;
}

void* MockOpenCustom(const char*, const char* tmp_dir, const char*, const char* driver_dir,
                     const char* driver_name) {
    ++g_state.open_custom_calls;
    g_state.last_tmp_dir = tmp_dir ? tmp_dir : "";
    g_state.last_driver_dir = driver_dir ? driver_dir : "";
    g_state.last_driver_name = driver_name ? driver_name : "";
    return g_state.allow_custom ? &g_state.fake_custom_handle : nullptr;
}

int MockQueryDriver(void*, char* out_name, size_t out_cap) {
    if (!g_state.reported_driver || g_state.reported_driver[0] == '\0') {
        return -1;
    }
    std::snprintf(out_name, out_cap, "%s", g_state.reported_driver);
    return 0;
}

void MockClose(void*) {
    ++g_state.close_calls;
}

int MockQueryCaps(void*, BbAndroidVulkanCaps* out_caps) {
    if (!g_state.allow_caps || !out_caps) {
        return -1;
    }
    *out_caps = g_state.caps;
    return 0;
}

const BbAndroidDriverProbe kProbe = {
    MockOpenSystem,
    MockOpenCustom,
    MockQueryDriver,
    MockClose,
    nullptr,
};

const BbAndroidDriverProbe kCapsProbe = {
    MockOpenSystem,
    MockOpenCustom,
    MockQueryDriver,
    MockClose,
    MockQueryCaps,
};

BbAndroidVulkanCaps MakeValidMaliCaps(uint32_t vendor_id, const char* name) {
    BbAndroidVulkanCaps caps = {};
    caps.vendor_id = vendor_id;
    caps.api_version = BB_ANDROID_VK_API_VERSION_1_3;
    caps.has_dynamic_rendering = 1;
    caps.has_synchronization2 = 1;
    caps.has_timeline_semaphore = 1;
    caps.has_buffer_device_address = 1;
    caps.has_swapchain_ext = 1;
    if (name) {
        std::snprintf(caps.driver_name, sizeof(caps.driver_name), "%s", name);
    }
    return caps;
}

void TestStrictStorageBoundaryAndDotDotSegments() {
    char err[256] = {};
    void* handle = nullptr;

    // 1. Trailing slashes on app_storage_dir are stripped cleanly.
    g_state = MockState{};
    BbAndroidDriverConfig trailing_ok = {
        BB_ANDROID_DRIVER_BUNDLED,
        1,
        "/data/app/lib/arm64",
        "/data/user/0/org.uncharted.universal/files///",
        "/data/user/0/org.uncharted.universal/files/drivers/libvulkan_freedreno.so",
        "turnip",
    };
    assert(bb_android_open_vulkan_driver(&trailing_ok, &kProbe, &handle, err, sizeof(err)) == 0);
    assert(handle == &g_state.fake_custom_handle);
    assert(g_state.last_tmp_dir == "/data/user/0/org.uncharted.universal/files/adrenotools_tmp");
    assert(g_state.last_driver_dir == "/data/user/0/org.uncharted.universal/files/drivers/");
    assert(g_state.last_driver_name == "libvulkan_freedreno.so");

    // 2. Filename containing ".." (not a parent directory segment) is allowed.
    g_state = MockState{};
    BbAndroidDriverConfig dotdot_filename = {
        BB_ANDROID_DRIVER_BUNDLED,
        1,
        "/data/app/lib/arm64",
        "/data/user/0/org.uncharted.universal/files",
        "/data/user/0/org.uncharted.universal/files/drivers/lib..so",
        "turnip",
    };
    assert(bb_android_open_vulkan_driver(&dotdot_filename, &kProbe, &handle, err, sizeof(err)) ==
           0);
    assert(handle == &g_state.fake_custom_handle);
    assert(g_state.last_driver_name == "lib..so");

    // 3. Sibling-prefix escape, empty/root-only storage, and ".." path segments are rejected.
    struct BadPathCase {
        const char* storage_dir;
        const char* driver_so;
    };
    const BadPathCase bad_cases[] = {
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files_evil/libvulkan_freedreno.so"},
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files"},
        {"", "/data/user/0/org.uncharted.universal/files/libvulkan.so"},
        {"/", "/libvulkan.so"},
        {"///", "/libvulkan.so"},
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files/../libvulkan_freedreno.so"},
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files/drivers/../libvulkan_freedreno.so"},
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files/.."},
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files/."},
        {"/data/user/0/org.uncharted.universal/files",
         "/data/user/0/org.uncharted.universal/files/drivers/"},
    };
    for (const auto& c : bad_cases) {
        g_state = MockState{};
        BbAndroidDriverConfig cfg = {
            BB_ANDROID_DRIVER_BUNDLED,
            1,
            "/data/app/lib/arm64",
            c.storage_dir,
            c.driver_so,
            "turnip",
        };
        assert(bb_android_open_vulkan_driver(&cfg, &kProbe, &handle, err, sizeof(err)) == -1);
        assert(handle == nullptr);
        assert(g_state.open_custom_calls == 0);
    }
}

void TestWordBoundaryArmClassification() {
    assert(bb_android_classify_gpu(0, "ARM") == BB_ANDROID_GPU_MALI);
    assert(bb_android_classify_gpu(0, "arm") == BB_ANDROID_GPU_MALI);
    assert(bb_android_classify_gpu(0, "ARM Mali-G710") == BB_ANDROID_GPU_MALI);
    assert(bb_android_classify_gpu(0, "ARM-G715") == BB_ANDROID_GPU_MALI);
    assert(bb_android_classify_gpu(0, "Immortalis-G715") == BB_ANDROID_GPU_MALI);
    assert(bb_android_classify_gpu(BB_ANDROID_VENDOR_ARM, "Vendor Driver") == BB_ANDROID_GPU_MALI);

    const char* non_arm[] = {"farm", "alarm", "FarmGPU", "AlarmRender", "armor", "warm"};
    for (const char* name : non_arm) {
        assert(bb_android_classify_gpu(0, name) == BB_ANDROID_GPU_UNKNOWN);
    }
}

void TestSystemMaliIdentityAndAdrenoRejection() {
    char err[256] = {};
    void* handle = nullptr;

    BbAndroidDriverConfig mali_cfg = {};
    assert(bb_android_select_driver_for_gpu(BB_ANDROID_VENDOR_ARM, "Mali-G710", nullptr, &mali_cfg,
                                            err, sizeof(err)) == 0);
    assert(mali_cfg.mode == BB_ANDROID_DRIVER_SYSTEM);
    assert(std::strcmp(mali_cfg.expected_driver_name, "mali") == 0);

    // 1. Reported "ARM" (without literal "mali") succeeds with valid Mali caps.
    g_state = MockState{};
    g_state.reported_driver = "ARM";
    g_state.caps = MakeValidMaliCaps(BB_ANDROID_VENDOR_ARM, "ARM");
    assert(bb_android_open_vulkan_driver(&mali_cfg, &kCapsProbe, &handle, err, sizeof(err)) == 0);
    assert(handle == &g_state.fake_system_handle);

    // 2. Reported "Immortalis-G715" succeeds with valid Mali caps.
    g_state = MockState{};
    g_state.reported_driver = "Immortalis-G715";
    g_state.caps = MakeValidMaliCaps(BB_ANDROID_VENDOR_ARM, "Immortalis-G715");
    assert(bb_android_open_vulkan_driver(&mali_cfg, &kCapsProbe, &handle, err, sizeof(err)) == 0);
    assert(handle == &g_state.fake_system_handle);

    // 3. Generic driverName backed by ARM vendor ID 0x13B5 succeeds.
    g_state = MockState{};
    g_state.reported_driver = "Proprietary Vulkan Driver";
    g_state.caps = MakeValidMaliCaps(BB_ANDROID_VENDOR_ARM, "Proprietary Vulkan Driver");
    assert(bb_android_open_vulkan_driver(&mali_cfg, &kCapsProbe, &handle, err, sizeof(err)) == 0);
    assert(handle == &g_state.fake_system_handle);

    // 4. Stock Adreno fallback is rejected even if vendor_id is spoofed or Qualcomm.
    g_state = MockState{};
    g_state.reported_driver = "Qualcomm Adreno 750";
    g_state.caps = MakeValidMaliCaps(BB_ANDROID_VENDOR_ARM, "Mali-G710");
    assert(bb_android_open_vulkan_driver(&mali_cfg, &kCapsProbe, &handle, err, sizeof(err)) == -3);
    assert(handle == nullptr);
    assert(g_state.close_calls == 1);

    g_state = MockState{};
    g_state.reported_driver = "Generic Vulkan";
    g_state.caps = MakeValidMaliCaps(BB_ANDROID_VENDOR_QUALCOMM, "Adreno 750");
    assert(bb_android_open_vulkan_driver(&mali_cfg, &kCapsProbe, &handle, err, sizeof(err)) == -3);
    assert(handle == nullptr);
    assert(g_state.close_calls == 1);

    // 5. Non-Mali expected_driver_name in system mode still rejects Adreno caps.
    BbAndroidDriverConfig sys_vulkan = {
        BB_ANDROID_DRIVER_SYSTEM, 1, nullptr, nullptr, nullptr, "vulkan",
    };
    g_state = MockState{};
    g_state.reported_driver = "Qualcomm Adreno Vulkan";
    g_state.caps = MakeValidMaliCaps(BB_ANDROID_VENDOR_QUALCOMM, "Qualcomm Adreno Vulkan");
    assert(bb_android_open_vulkan_driver(&sys_vulkan, &kCapsProbe, &handle, err, sizeof(err)) ==
           -3);
    assert(handle == nullptr);
    assert(g_state.close_calls == 1);

    // 6. "farm" / "alarm" must not pass system_mali validation.
    for (const char* bogus : {"farm", "alarm"}) {
        g_state = MockState{};
        g_state.reported_driver = bogus;
        assert(bb_android_open_vulkan_driver(&mali_cfg, &kProbe, &handle, err, sizeof(err)) == -3);
        assert(handle == nullptr);
        assert(g_state.close_calls == 1);
    }
}

} // namespace

int main() {
    TestStrictStorageBoundaryAndDotDotSegments();
    TestWordBoundaryArmClassification();
    TestSystemMaliIdentityAndAdrenoRejection();
    std::printf("test_wave17_driver_loader: all 3 test groups passed\n");
    return 0;
}
