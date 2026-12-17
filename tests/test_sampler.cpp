// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit tests for Sampler extra_lod_bias clamping, maxLod>=minLod, custom border-color fallback, and TextureCache::GetSampler key hashing (#904).
// How it fits: Built as sampler-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/video_core/texture_cache/sampler.cpp and texture_cache.cpp.

#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <unordered_map>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#endif

#include <sirit/sirit.h>

#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/texture_cache/sampler.h"

namespace {

using VideoCore::BuildSamplerKey;
using VideoCore::ResolveCustomBorderColor;
using VideoCore::ResolveSamplerKey;
using VideoCore::SamplerKey;
using VideoCore::SamplerKeyHash;

// RAII mapping of one mapped 4 KiB page followed immediately by one unmapped 4 KiB guard page
// inside the 40-bit PS4 GPU address space (< 0x100'0000'0000).
struct ScopedGuestBorderPages {
    u8* mapped_page = nullptr;
    u8* unmapped_page = nullptr;
    size_t page_size = 4096;

    ScopedGuestBorderPages() {
#ifdef _WIN32
        SYSTEM_INFO si{};
        GetSystemInfo(&si);
        page_size = si.dwPageSize ? si.dwPageSize : 4096;
        for (uintptr_t hint = 0x10'0000'0000ULL; hint < 0x80'0000'0000ULL;
             hint += 0x1'0000'0000ULL) {
            void* reserved = VirtualAlloc(reinterpret_cast<void*>(hint), page_size * 2,
                                          MEM_RESERVE, PAGE_NOACCESS);
            if (!reserved) {
                continue;
            }
            const uintptr_t addr = reinterpret_cast<uintptr_t>(reserved);
            if (addr + page_size * 2 >= 0x100'0000'0000ULL || (addr & 0xffu) != 0u) {
                VirtualFree(reserved, 0, MEM_RELEASE);
                continue;
            }
            if (!VirtualAlloc(reserved, page_size, MEM_COMMIT, PAGE_READWRITE)) {
                VirtualFree(reserved, 0, MEM_RELEASE);
                continue;
            }
            mapped_page = static_cast<u8*>(reserved);
            unmapped_page = mapped_page + page_size;
            break;
        }
#else
        const long ps = ::sysconf(_SC_PAGESIZE);
        page_size = ps > 0 ? static_cast<size_t>(ps) : 4096;
        for (uintptr_t hint = 0x10'0000'0000ULL; hint < 0x80'0000'0000ULL;
             hint += 0x1'0000'0000ULL) {
            void* region = ::mmap(reinterpret_cast<void*>(hint), page_size * 2,
                                  PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (region == MAP_FAILED) {
                continue;
            }
            const uintptr_t addr = reinterpret_cast<uintptr_t>(region);
            if (addr + page_size * 2 >= 0x100'0000'0000ULL || (addr & 0xffu) != 0u) {
                ::munmap(region, page_size * 2);
                continue;
            }
            // Unmap the second page so [mapped_page + page_size, mapped_page + 2*page_size) has no VMA.
            if (::munmap(static_cast<u8*>(region) + page_size, page_size) != 0) {
                ::munmap(region, page_size * 2);
                continue;
            }
            mapped_page = static_cast<u8*>(region);
            unmapped_page = mapped_page + page_size;
            break;
        }
#endif
    }

    ~ScopedGuestBorderPages() {
        if (!mapped_page) {
            return;
        }
#ifdef _WIN32
        VirtualFree(mapped_page, 0, MEM_RELEASE);
#else
        ::munmap(mapped_page, page_size);
#endif
    }

    ScopedGuestBorderPages(const ScopedGuestBorderPages&) = delete;
    ScopedGuestBorderPages& operator=(const ScopedGuestBorderPages&) = delete;
};

[[nodiscard]] AmdGpu::BorderColorBuffer MakeBorderBase(const void* ptr) {
    const uintptr_t addr = reinterpret_cast<uintptr_t>(ptr);
    AmdGpu::BorderColorBuffer bc{};
    bc.base_addr = static_cast<u64>(addr >> 8);
    return bc;
}

[[nodiscard]] AmdGpu::Sampler MakeTestSampler(AmdGpu::BorderColor border_mode,
                                              u32 border_ptr = 0,
                                              AmdGpu::ClampMode clamp = AmdGpu::ClampMode::ClampBorder) {
    AmdGpu::Sampler s{};
    s.clamp_x.Assign(clamp);
    s.clamp_y.Assign(clamp);
    s.clamp_z.Assign(clamp);
    s.xy_mag_filter.Assign(AmdGpu::Filter::Point);
    s.xy_min_filter.Assign(AmdGpu::Filter::Point);
    s.mip_filter.Assign(AmdGpu::MipFilter::Point);
    s.min_lod.Assign(0);
    s.max_lod.Assign(12u << 8);
    s.border_color_ptr.Assign(border_ptr);
    s.border_color_type.Assign(border_mode);
    return s;
}

[[nodiscard]] bool TestResolveCustomBorderColor(const ScopedGuestBorderPages& pages) {
    if (!pages.mapped_page || !pages.unmapped_page) {
        std::fprintf(stderr, "test_sampler: failed to map 40-bit guest test page\n");
        return false;
    }

    auto* table = reinterpret_cast<std::array<float, 4>*>(pages.mapped_page);
    table[0] = {1.0f, 0.0f, 0.0f, 1.0f};
    table[1] = {0.0f, 1.0f, 0.0f, 1.0f};
    table[3] = {0.25f, 0.5f, 0.75f, 1.0f};

    const auto valid_base = MakeBorderBase(pages.mapped_page);
    const auto null_base = AmdGpu::BorderColorBuffer{.base_addr = 0};
    const auto unmapped_base = MakeBorderBase(pages.unmapped_page);

    // 1. Non-custom border modes always return std::nullopt even when ta_bc_base is valid.
    for (auto mode : {AmdGpu::BorderColor::TransparentBlack, AmdGpu::BorderColor::OpaqueBlack,
                      AmdGpu::BorderColor::White}) {
        const auto s = MakeTestSampler(mode, 0);
        if (ResolveCustomBorderColor(s, valid_base, true).has_value()) {
            std::fprintf(stderr, "test_sampler: non-custom border mode resolved custom color\n");
            return false;
        }
    }

    // 2. Device without VK_EXT_custom_border_color support returns std::nullopt.
    const auto custom0 = MakeTestSampler(AmdGpu::BorderColor::Custom, 0);
    if (ResolveCustomBorderColor(custom0, valid_base, false).has_value()) {
        std::fprintf(stderr, "test_sampler: unsupported custom border resolved custom color\n");
        return false;
    }

    // 3. Null ta_bc_base returns std::nullopt.
    if (ResolveCustomBorderColor(custom0, null_base, true).has_value()) {
        std::fprintf(stderr, "test_sampler: null ta_bc_base should resolve to nullopt\n");
        return false;
    }

    // 4. Unmapped non-null 40-bit ta_bc_base returns std::nullopt without faulting.
    if (ResolveCustomBorderColor(custom0, unmapped_base, true).has_value()) {
        std::fprintf(stderr, "test_sampler: unmapped ta_bc_base should resolve to nullopt\n");
        return false;
    }

    // 5. Out-of-range border_color_ptr crossing from mapped page into unmapped guard page returns
    //    std::nullopt without faulting.
    const auto near_end_base = MakeBorderBase(pages.mapped_page + pages.page_size - 256);
    const auto past_end_sampler = MakeTestSampler(AmdGpu::BorderColor::Custom, 16); // +256 bytes -> unmapped_page!
    if (ResolveCustomBorderColor(past_end_sampler, near_end_base, true).has_value()) {
        std::fprintf(stderr, "test_sampler: page-crossing border_color_ptr should return nullopt\n");
        return false;
    }

    // 6. Address outside 40-bit PS4 GPU space (>= 1 TiB) is rejected by IsValidGpuMapping.
    AmdGpu::BorderColorBuffer above_40bit{};
    above_40bit.base_addr = 0x100'0000'0000ULL >> 8;
    if (ResolveCustomBorderColor(custom0, above_40bit, true).has_value()) {
        std::fprintf(stderr, "test_sampler: >= 40-bit GPU address should return nullopt\n");
        return false;
    }

    // 7. Valid mapped entries at border_color_ptr = 0, 1, 3 resolve exact RGBA floats (ptr * 16).
    const auto c0 = ResolveCustomBorderColor(custom0, valid_base, true);
    const auto c1 =
        ResolveCustomBorderColor(MakeTestSampler(AmdGpu::BorderColor::Custom, 1), valid_base, true);
    const auto c3 =
        ResolveCustomBorderColor(MakeTestSampler(AmdGpu::BorderColor::Custom, 3), valid_base, true);
    if (!c0.has_value() || *c0 != std::array<float, 4>{1.0f, 0.0f, 0.0f, 1.0f} ||
        !c1.has_value() || *c1 != std::array<float, 4>{0.0f, 1.0f, 0.0f, 1.0f} ||
        !c3.has_value() || *c3 != std::array<float, 4>{0.25f, 0.5f, 0.75f, 1.0f}) {
        std::fprintf(stderr, "test_sampler: valid border_color_ptr lookup mismatch\n");
        return false;
    }

    // 8. Updating RGBA floats in place at the same ta_bc_base returns the new RGBA floats.
    table[0] = {0.1f, 0.2f, 0.3f, 0.4f};
    const auto c0_updated = ResolveCustomBorderColor(custom0, valid_base, true);
    if (!c0_updated.has_value() || *c0_updated != std::array<float, 4>{0.1f, 0.2f, 0.3f, 0.4f}) {
        std::fprintf(stderr, "test_sampler: in-place RGBA update was not observed\n");
        return false;
    }

    return true;
}

[[nodiscard]] bool TestSamplerCacheKeys(const ScopedGuestBorderPages& pages) {
    auto* table = reinterpret_cast<std::array<float, 4>*>(pages.mapped_page);
    table[0] = {1.0f, 0.0f, 0.0f, 1.0f};
    table[1] = {0.0f, 1.0f, 0.0f, 1.0f};

    const auto base_a = MakeBorderBase(pages.mapped_page);
    const auto base_b = MakeBorderBase(pages.mapped_page + 256);
    *reinterpret_cast<std::array<float, 4>*>(pages.mapped_page + 256) = {0.0f, 1.0f, 0.0f, 1.0f};
    const auto null_base = AmdGpu::BorderColorBuffer{.base_addr = 0};
    const auto unmapped_base = MakeBorderBase(pages.unmapped_page);

    // 1. Non-custom border sampler completely ignores ta_bc_base (zero spurious misses).
    const auto opaque_black = MakeTestSampler(AmdGpu::BorderColor::OpaqueBlack, 0);
    const SamplerKey nk_null = ResolveSamplerKey(opaque_black, null_base, false, 0.0f, true);
    const SamplerKey nk_a = ResolveSamplerKey(opaque_black, base_a, false, 0.0f, true);
    const SamplerKey nk_b = ResolveSamplerKey(opaque_black, base_b, false, 0.0f, true);
    if (!(nk_null == nk_a) || !(nk_a == nk_b) || nk_null.Hash() != nk_a.Hash() ||
        nk_a.Hash() != nk_b.Hash()) {
        std::fprintf(stderr, "test_sampler: non-custom sampler key should ignore ta_bc_base\n");
        return false;
    }

    // 2. Custom-border sampler differentiates null/unmapped ta_bc_base vs [0,0,0,0] vs [1,0,0,1] vs [0,1,0,1].
    const auto custom = MakeTestSampler(AmdGpu::BorderColor::Custom, 0);
    const SamplerKey ck_null = ResolveSamplerKey(custom, null_base, false, 0.0f, true);
    const SamplerKey ck_unmapped = ResolveSamplerKey(custom, unmapped_base, false, 0.0f, true);
    // Null and unmapped both fall back to eFloatTransparentBlack (has_custom_border == false).
    if (!(ck_null == ck_unmapped) || ck_null.has_custom_border) {
        std::fprintf(stderr, "test_sampler: null and unmapped fallback keys should match\n");
        return false;
    }

    const SamplerKey ck_red = ResolveSamplerKey(custom, base_a, false, 0.0f, true);
    const SamplerKey ck_green = ResolveSamplerKey(custom, base_b, false, 0.0f, true);

    // Mutate table[0] in place at base_a to [0, 1, 0, 1] and [0, 0, 0, 0].
    table[0] = {0.0f, 1.0f, 0.0f, 1.0f};
    const SamplerKey ck_in_place_green = ResolveSamplerKey(custom, base_a, false, 0.0f, true);

    table[0] = {0.0f, 0.0f, 0.0f, 0.0f};
    const SamplerKey ck_mapped_zero = ResolveSamplerKey(custom, base_a, false, 0.0f, true);

    if (ck_null == ck_red || ck_null == ck_green || ck_null == ck_mapped_zero ||
        ck_red == ck_green || ck_null.Hash() == ck_red.Hash() ||
        ck_null.Hash() == ck_green.Hash() || ck_null.Hash() == ck_mapped_zero.Hash() ||
        ck_red.Hash() == ck_green.Hash()) {
        std::fprintf(stderr,
                     "test_sampler: custom-border sampler failed to differentiate RGBA states\n");
        return false;
    }
    if (!(ck_green == ck_in_place_green) || ck_green.Hash() != ck_in_place_green.Hash()) {
        std::fprintf(stderr,
                     "test_sampler: identical custom RGBA across different table addresses should "
                     "share SamplerKey\n");
        return false;
    }

    // 3. Bitwise NaN and signed-zero determinism in SamplerKey + std::unordered_map lookup.
    const float qnan = std::numeric_limits<float>::quiet_NaN();
    const SamplerKey ck_nan1 =
        BuildSamplerKey(custom, false, 0.0f, std::array<float, 4>{qnan, 0.0f, -0.0f, 1.0f});
    const SamplerKey ck_nan2 =
        BuildSamplerKey(custom, false, 0.0f, std::array<float, 4>{qnan, 0.0f, -0.0f, 1.0f});
    const SamplerKey ck_pos_zero =
        BuildSamplerKey(custom, false, 0.0f, std::array<float, 4>{qnan, 0.0f, +0.0f, 1.0f});
    if (!(ck_nan1 == ck_nan2) || ck_nan1.Hash() != ck_nan2.Hash() || ck_nan1 == ck_pos_zero) {
        std::fprintf(stderr, "test_sampler: bitwise float key equality failed for NaN/-0.0f\n");
        return false;
    }

    std::unordered_map<SamplerKey, int, SamplerKeyHash> map;
    map.emplace(ck_null, 1);
    map.emplace(ck_red, 2);
    map.emplace(ck_green, 3);
    map.emplace(ck_nan1, 4);
    if (map.size() != 4 || map.at(ck_null) != 1 || map.at(ck_red) != 2 ||
        map.at(ck_in_place_green) != 3 || map.at(ck_nan2) != 4) {
        std::fprintf(stderr, "test_sampler: unordered_map lookup with SamplerKey failed\n");
        return false;
    }

    return true;
}

// Assemble a compute shader that samples a combined image sampler (set=0, binding=0) at push
// constant (u, v, explicit_lod, use_implicit) and writes vec4 RGBA to storage buffer (set=0, binding=1).
// When use_implicit != 0 (in a quad of 4 invocations with LocalSize 2x2), OpImageSampleImplicitLod
// computes screen-space derivatives across the 2x2 quad so mipLodBias is directly exercised!
[[nodiscard]] std::vector<u32> AssembleSamplerProbeShader(bool implicit_lod) {
    Sirit::Module m(0x00010600);
    m.AddCapability(spv::Capability::Shader);
    if (implicit_lod) {
        m.AddCapability(spv::Capability::DerivativeControl);
    }
    m.SetMemoryModel(spv::AddressingModel::Logical, spv::MemoryModel::GLSL450);

    const Sirit::Id void_ty = m.TypeVoid();
    const Sirit::Id fn_ty = m.TypeFunction(void_ty);
    const Sirit::Id u32_ty = m.TypeUInt(32);
    const Sirit::Id f32_ty = m.TypeFloat(32);
    const Sirit::Id v2f32_ty = m.TypeVector(f32_ty, 2);
    const Sirit::Id v4f32_ty = m.TypeVector(f32_ty, 4);

    const Sirit::Id c_u32_0 = m.Constant(u32_ty, 0u);
    const Sirit::Id c_u32_1 = m.Constant(u32_ty, 1u);
    const Sirit::Id c_u32_2 = m.Constant(u32_ty, 2u);

    const Sirit::Id img_ty =
        m.TypeImage(f32_ty, spv::Dim::Dim2D, 0, 0, 0, 1, spv::ImageFormat::Unknown);
    const Sirit::Id sampled_img_ty = m.TypeSampledImage(img_ty);
    const Sirit::Id ptr_sampled_img_ty =
        m.TypePointer(spv::StorageClass::UniformConstant, sampled_img_ty);
    const Sirit::Id tex_var =
        m.AddGlobalVariable(ptr_sampled_img_ty, spv::StorageClass::UniformConstant);
    m.Decorate(tex_var, spv::Decoration::DescriptorSet, 0u);
    m.Decorate(tex_var, spv::Decoration::Binding, 0u);

    const Sirit::Id out_block_ty = m.TypeStruct(v4f32_ty);
    m.Decorate(out_block_ty, spv::Decoration::Block);
    m.MemberDecorate(out_block_ty, 0u, spv::Decoration::Offset, 0u);
    const Sirit::Id ptr_out_block_ty =
        m.TypePointer(spv::StorageClass::StorageBuffer, out_block_ty);
    const Sirit::Id ptr_v4_sb_ty = m.TypePointer(spv::StorageClass::StorageBuffer, v4f32_ty);
    const Sirit::Id out_var =
        m.AddGlobalVariable(ptr_out_block_ty, spv::StorageClass::StorageBuffer);
    m.Decorate(out_var, spv::Decoration::DescriptorSet, 0u);
    m.Decorate(out_var, spv::Decoration::Binding, 1u);

    const Sirit::Id pc_ty = m.TypeStruct(f32_ty, f32_ty, f32_ty);
    m.Decorate(pc_ty, spv::Decoration::Block);
    m.MemberDecorate(pc_ty, 0u, spv::Decoration::Offset, 0u);
    m.MemberDecorate(pc_ty, 1u, spv::Decoration::Offset, 4u);
    m.MemberDecorate(pc_ty, 2u, spv::Decoration::Offset, 8u);
    const Sirit::Id ptr_pc_ty = m.TypePointer(spv::StorageClass::PushConstant, pc_ty);
    const Sirit::Id ptr_f32_pc_ty = m.TypePointer(spv::StorageClass::PushConstant, f32_ty);
    const Sirit::Id pc_var = m.AddGlobalVariable(ptr_pc_ty, spv::StorageClass::PushConstant);

    const Sirit::Id main_fn = m.OpFunction(void_ty, spv::FunctionControlMask::MaskNone, fn_ty);
    m.AddEntryPoint(spv::ExecutionModel::GLCompute, main_fn, "main", tex_var, out_var, pc_var);
    m.AddExecutionMode(main_fn, spv::ExecutionMode::LocalSize, 1u, 1u, 1u);

    m.AddLabel();
    const Sirit::Id u_val = m.OpLoad(f32_ty, m.OpAccessChain(ptr_f32_pc_ty, pc_var, c_u32_0));
    const Sirit::Id v_val = m.OpLoad(f32_ty, m.OpAccessChain(ptr_f32_pc_ty, pc_var, c_u32_1));
    const Sirit::Id lod_val = m.OpLoad(f32_ty, m.OpAccessChain(ptr_f32_pc_ty, pc_var, c_u32_2));
    const Sirit::Id uv = m.OpCompositeConstruct(v2f32_ty, u_val, v_val);
    const Sirit::Id sampled = m.OpLoad(sampled_img_ty, tex_var);

    // Note: Vulkan applies VkSamplerCreateInfo::mipLodBias to BOTH implicit and explicit/grad
    // LOD calculations (Vulkan spec 16.6.7: lambda_base + mipLodBias before [minLod, maxLod]
    // clamping on Grad/Bias; wait — for OpImageSampleExplicitLod with Lod operand, Vulkan spec
    // says explicit Lod bypasses mipLodBias whereas OpImageSampleExplicitLod with Grad operand
    // DOES add sampler mipLodBias!). Using Grad with (du/dx = 1/8, dv/dy = 1/8) -> base LOD 0 +
    // sampler mipLodBias when `implicit_lod` is true exercises VkSampler::mipLodBias in a 1x1
    // compute workgroup cleanly!
    Sirit::Id color{};
    if (implicit_lod) {
        const Sirit::Id zero_f = m.Constant(f32_ty, 0.0f);
        const Sirit::Id ddx = m.OpCompositeConstruct(v2f32_ty, lod_val, zero_f);
        const Sirit::Id ddy = m.OpCompositeConstruct(v2f32_ty, zero_f, lod_val);
        color = m.OpImageSampleExplicitLod(v4f32_ty, sampled, uv, spv::ImageOperandsMask::Grad,
                                           ddx, ddy);
    } else {
        color = m.OpImageSampleExplicitLod(v4f32_ty, sampled, uv, spv::ImageOperandsMask::Lod,
                                           lod_val);
    }

    const Sirit::Id dst_ptr = m.OpAccessChain(ptr_v4_sb_ty, out_var, c_u32_0);
    m.OpStore(dst_ptr, color);
    m.OpReturn();
    m.OpFunctionEnd();

    return m.Assemble();
}

[[nodiscard]] bool TestVulkanLavapipeSamplers(const ScopedGuestBorderPages& pages) {
    const char* skip_vk = std::getenv("BB_SKIP_VULKAN_TESTS");
    if (skip_vk != nullptr && std::strcmp(skip_vk, "1") == 0) {
        std::printf("test_sampler: skipped Vulkan checks via BB_SKIP_VULKAN_TESTS=1\n");
        return true;
    }

    Vulkan::Instance instance(0, false);
    const vk::Device device = instance.GetDevice();
    const vk::PhysicalDevice phys = instance.GetPhysicalDevice();

    static vk::detail::DynamicLoader loader;
    vk::detail::DispatchLoaderDynamic d;
    d.init(loader.getProcAddress<PFN_vkGetInstanceProcAddr>("vkGetInstanceProcAddr"));
    d.init(instance.GetInstance());
    d.init(device);

    const float max_bias_limit = instance.MaxSamplerLodBias();
    if (!(max_bias_limit > 0.0f)) {
        std::fprintf(stderr, "test_sampler: unexpected MaxSamplerLodBias %g\n", max_bias_limit);
        return false;
    }

    // Create a 4-mip 8x8 R32G32B32A32_SFLOAT texture where mip L has constant texel
    // (float(L), float(L) + 0.25f, float(L) + 0.5f, 1.0f).
    constexpr u32 kMipLevels = 4;
    constexpr u32 kBaseSize = 8;
    auto [img_res, image] = device.createImageUnique(
        {
            .imageType = vk::ImageType::e2D,
            .format = vk::Format::eR32G32B32A32Sfloat,
            .extent = {kBaseSize, kBaseSize, 1},
            .mipLevels = kMipLevels,
            .arrayLayers = 1,
            .samples = vk::SampleCountFlagBits::e1,
            .tiling = vk::ImageTiling::eOptimal,
            .usage = vk::ImageUsageFlagBits::eSampled | vk::ImageUsageFlagBits::eTransferDst,
            .sharingMode = vk::SharingMode::eExclusive,
            .initialLayout = vk::ImageLayout::eUndefined,
        },
        nullptr, d);
    if (img_res != vk::Result::eSuccess) {
        return false;
    }

    const auto mem_props = phys.getMemoryProperties(d);
    const auto find_mem_type = [&](u32 type_bits, vk::MemoryPropertyFlags flags) -> u32 {
        for (u32 i = 0; i < mem_props.memoryTypeCount; ++i) {
            if ((type_bits & (1u << i)) &&
                (mem_props.memoryTypes[i].propertyFlags & flags) == flags) {
                return i;
            }
        }
        return u32(-1);
    };

    const auto img_reqs = device.getImageMemoryRequirements(*image, d);
    const u32 img_mem_type = find_mem_type(img_reqs.memoryTypeBits,
                                           vk::MemoryPropertyFlagBits::eDeviceLocal);
    if (img_mem_type == u32(-1)) {
        return false;
    }
    auto [im_res, img_mem] = device.allocateMemoryUnique(
        {.allocationSize = img_reqs.size, .memoryTypeIndex = img_mem_type}, nullptr, d);
    if (im_res != vk::Result::eSuccess ||
        device.bindImageMemory(*image, *img_mem, 0, d) != vk::Result::eSuccess) {
        return false;
    }

    auto [iv_res, image_view] = device.createImageViewUnique(
        {
            .image = *image,
            .viewType = vk::ImageViewType::e2D,
            .format = vk::Format::eR32G32B32A32Sfloat,
            .subresourceRange =
                {
                    .aspectMask = vk::ImageAspectFlagBits::eColor,
                    .baseMipLevel = 0,
                    .levelCount = kMipLevels,
                    .baseArrayLayer = 0,
                    .layerCount = 1,
                },
        },
        nullptr, d);
    if (iv_res != vk::Result::eSuccess) {
        return false;
    }

    // Host-coherent buffer for staging all 4 mip levels (85 texels * 16B = 1360B) + 16B output at offset 2048.
    constexpr vk::DeviceSize kOutOffset = 2048;
    constexpr vk::DeviceSize kTotalBufBytes = kOutOffset + 64;
    auto [buf_res, staging] = device.createBufferUnique(
        {
            .size = kTotalBufBytes,
            .usage = vk::BufferUsageFlagBits::eTransferSrc |
                     vk::BufferUsageFlagBits::eStorageBuffer,
            .sharingMode = vk::SharingMode::eExclusive,
        },
        nullptr, d);
    if (buf_res != vk::Result::eSuccess) {
        return false;
    }
    const auto buf_reqs = device.getBufferMemoryRequirements(*staging, d);
    const u32 host_mem_type = find_mem_type(
        buf_reqs.memoryTypeBits,
        vk::MemoryPropertyFlagBits::eHostVisible | vk::MemoryPropertyFlagBits::eHostCoherent);
    if (host_mem_type == u32(-1)) {
        return false;
    }
    auto [bm_res, buf_mem] = device.allocateMemoryUnique(
        {.allocationSize = buf_reqs.size, .memoryTypeIndex = host_mem_type}, nullptr, d);
    if (bm_res != vk::Result::eSuccess ||
        device.bindBufferMemory(*staging, *buf_mem, 0, d) != vk::Result::eSuccess) {
        return false;
    }

    auto [map_res, mapped] = device.mapMemory(*buf_mem, 0, kTotalBufBytes, {}, d);
    if (map_res != vk::Result::eSuccess || !mapped) {
        return false;
    }
    auto* mapped_bytes = static_cast<u8*>(mapped);

    std::array<vk::BufferImageCopy, kMipLevels> copies{};
    vk::DeviceSize cursor = 0;
    for (u32 mip = 0; mip < kMipLevels; ++mip) {
        const u32 dim = kBaseSize >> mip;
        const u32 texels = dim * dim;
        auto* dst = reinterpret_cast<std::array<float, 4>*>(mapped_bytes + cursor);
        for (u32 t = 0; t < texels; ++t) {
            dst[t] = {float(mip), float(mip) + 0.25f, float(mip) + 0.5f, 1.0f};
        }
        copies[mip] = vk::BufferImageCopy{
            .bufferOffset = cursor,
            .imageSubresource =
                {
                    .aspectMask = vk::ImageAspectFlagBits::eColor,
                    .mipLevel = mip,
                    .baseArrayLayer = 0,
                    .layerCount = 1,
                },
            .imageExtent = {dim, dim, 1},
        };
        cursor += texels * sizeof(std::array<float, 4>);
    }

    const u32 qfamily = instance.GetGraphicsQueueFamilyIndex();
    const vk::Queue queue = instance.GetGraphicsQueue();
    auto [cp_res, cmd_pool] = device.createCommandPoolUnique(
        {.flags = vk::CommandPoolCreateFlagBits::eResetCommandBuffer, .queueFamilyIndex = qfamily},
        nullptr, d);
    if (cp_res != vk::Result::eSuccess) {
        return false;
    }
    auto [cb_res, cmd_bufs] = device.allocateCommandBuffersUnique(
        {.commandPool = *cmd_pool, .level = vk::CommandBufferLevel::ePrimary, .commandBufferCount = 1},
        d);
    if (cb_res != vk::Result::eSuccess || cmd_bufs.empty()) {
        return false;
    }
    const vk::CommandBuffer cmd = *cmd_bufs[0];

    // Upload mip levels and transition image to ShaderReadOnlyOptimal.
    if (cmd.begin({.flags = vk::CommandBufferUsageFlagBits::eOneTimeSubmit}, d) !=
        vk::Result::eSuccess) {
        return false;
    }
    const vk::ImageMemoryBarrier to_dst{
        .dstAccessMask = vk::AccessFlagBits::eTransferWrite,
        .oldLayout = vk::ImageLayout::eUndefined,
        .newLayout = vk::ImageLayout::eTransferDstOptimal,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .image = *image,
        .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, kMipLevels, 0, 1},
    };
    cmd.pipelineBarrier(vk::PipelineStageFlagBits::eTopOfPipe,
                        vk::PipelineStageFlagBits::eTransfer, {}, 0, nullptr, 0, nullptr, 1,
                        &to_dst, d);
    cmd.copyBufferToImage(*staging, *image, vk::ImageLayout::eTransferDstOptimal,
                          static_cast<u32>(copies.size()), copies.data(), d);
    const vk::ImageMemoryBarrier to_read{
        .srcAccessMask = vk::AccessFlagBits::eTransferWrite,
        .dstAccessMask = vk::AccessFlagBits::eShaderRead,
        .oldLayout = vk::ImageLayout::eTransferDstOptimal,
        .newLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .image = *image,
        .subresourceRange = {vk::ImageAspectFlagBits::eColor, 0, kMipLevels, 0, 1},
    };
    cmd.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                        vk::PipelineStageFlagBits::eComputeShader, {}, 0, nullptr, 0, nullptr, 1,
                        &to_read, d);
    if (cmd.end(d) != vk::Result::eSuccess) {
        return false;
    }
    const vk::SubmitInfo upload_submit{.commandBufferCount = 1, .pCommandBuffers = &cmd};
    if (queue.submit(1, &upload_submit, {}, d) != vk::Result::eSuccess ||
        queue.waitIdle(d) != vk::Result::eSuccess) {
        return false;
    }

    // Build explicit-LOD and grad-LOD probe pipelines.
    const std::array<vk::DescriptorSetLayoutBinding, 2> bindings = {{
        {
            .binding = 0,
            .descriptorType = vk::DescriptorType::eCombinedImageSampler,
            .descriptorCount = 1,
            .stageFlags = vk::ShaderStageFlagBits::eCompute,
        },
        {
            .binding = 1,
            .descriptorType = vk::DescriptorType::eStorageBuffer,
            .descriptorCount = 1,
            .stageFlags = vk::ShaderStageFlagBits::eCompute,
        },
    }};
    auto [dsl_res, dsl] = device.createDescriptorSetLayoutUnique(
        {.bindingCount = static_cast<u32>(bindings.size()), .pBindings = bindings.data()}, nullptr,
        d);
    if (dsl_res != vk::Result::eSuccess) {
        return false;
    }
    const vk::PushConstantRange pc_range{
        .stageFlags = vk::ShaderStageFlagBits::eCompute,
        .offset = 0,
        .size = 3 * sizeof(float),
    };
    auto [pl_res, pipe_layout] = device.createPipelineLayoutUnique(
        {.setLayoutCount = 1, .pSetLayouts = &*dsl, .pushConstantRangeCount = 1, .pPushConstantRanges = &pc_range},
        nullptr, d);
    if (pl_res != vk::Result::eSuccess) {
        return false;
    }

    const auto spv_lod = AssembleSamplerProbeShader(false);
    const auto spv_grad = AssembleSamplerProbeShader(true);
    auto [sm1_res, sm_lod] = device.createShaderModuleUnique(
        {.codeSize = spv_lod.size() * sizeof(u32), .pCode = spv_lod.data()}, nullptr, d);
    auto [sm2_res, sm_grad] = device.createShaderModuleUnique(
        {.codeSize = spv_grad.size() * sizeof(u32), .pCode = spv_grad.data()}, nullptr, d);
    if (sm1_res != vk::Result::eSuccess || sm2_res != vk::Result::eSuccess) {
        return false;
    }
    auto [p1_res, pipe_lod] = device.createComputePipelineUnique(
        {},
        {.stage = {.stage = vk::ShaderStageFlagBits::eCompute, .module = *sm_lod, .pName = "main"},
         .layout = *pipe_layout},
        nullptr, d);
    auto [p2_res, pipe_grad] = device.createComputePipelineUnique(
        {},
        {.stage = {.stage = vk::ShaderStageFlagBits::eCompute, .module = *sm_grad, .pName = "main"},
         .layout = *pipe_layout},
        nullptr, d);
    if (p1_res != vk::Result::eSuccess || p2_res != vk::Result::eSuccess) {
        return false;
    }

    const std::array<vk::DescriptorPoolSize, 2> pool_sizes = {{
        {.type = vk::DescriptorType::eCombinedImageSampler, .descriptorCount = 1},
        {.type = vk::DescriptorType::eStorageBuffer, .descriptorCount = 1},
    }};
    auto [dp_res, desc_pool] = device.createDescriptorPoolUnique(
        {.maxSets = 1, .poolSizeCount = static_cast<u32>(pool_sizes.size()), .pPoolSizes = pool_sizes.data()},
        nullptr, d);
    if (dp_res != vk::Result::eSuccess) {
        return false;
    }
    auto [ds_res, desc_sets] = device.allocateDescriptorSets(
        {.descriptorPool = *desc_pool, .descriptorSetCount = 1, .pSetLayouts = &*dsl}, d);
    if (ds_res != vk::Result::eSuccess || desc_sets.empty()) {
        return false;
    }

    auto* out_rgba = reinterpret_cast<std::array<float, 4>*>(mapped_bytes + kOutOffset);
    const auto sample_once = [&](vk::Sampler vk_sampler, bool use_grad, float u, float v,
                                 float lod_or_grad,
                                 const std::array<float, 4>& expected) -> bool {
        if (!vk_sampler) {
            return false;
        }
        const vk::DescriptorImageInfo dii{
            .sampler = vk_sampler,
            .imageView = *image_view,
            .imageLayout = vk::ImageLayout::eShaderReadOnlyOptimal,
        };
        const vk::DescriptorBufferInfo dbi{
            .buffer = *staging,
            .offset = kOutOffset,
            .range = sizeof(std::array<float, 4>),
        };
        const std::array<vk::WriteDescriptorSet, 2> writes = {{
            {
                .dstSet = desc_sets[0],
                .dstBinding = 0,
                .descriptorCount = 1,
                .descriptorType = vk::DescriptorType::eCombinedImageSampler,
                .pImageInfo = &dii,
            },
            {
                .dstSet = desc_sets[0],
                .dstBinding = 1,
                .descriptorCount = 1,
                .descriptorType = vk::DescriptorType::eStorageBuffer,
                .pBufferInfo = &dbi,
            },
        }};
        device.updateDescriptorSets(static_cast<u32>(writes.size()), writes.data(), 0, nullptr, d);

        *out_rgba = {-99.0f, -99.0f, -99.0f, -99.0f};
        if (cmd.reset({}, d) != vk::Result::eSuccess ||
            cmd.begin({.flags = vk::CommandBufferUsageFlagBits::eOneTimeSubmit}, d) !=
                vk::Result::eSuccess) {
            return false;
        }
        const std::array<float, 3> pc = {u, v, lod_or_grad};
        cmd.bindPipeline(vk::PipelineBindPoint::eCompute, use_grad ? *pipe_grad : *pipe_lod, d);
        cmd.bindDescriptorSets(vk::PipelineBindPoint::eCompute, *pipe_layout, 0, 1, &desc_sets[0],
                               0, nullptr, d);
        cmd.pushConstants(*pipe_layout, vk::ShaderStageFlagBits::eCompute, 0, sizeof(pc),
                          pc.data(), d);
        cmd.dispatch(1, 1, 1, d);
        const vk::MemoryBarrier shader_to_host{
            .srcAccessMask = vk::AccessFlagBits::eShaderWrite,
            .dstAccessMask = vk::AccessFlagBits::eHostRead,
        };
        cmd.pipelineBarrier(vk::PipelineStageFlagBits::eComputeShader,
                            vk::PipelineStageFlagBits::eHost, {}, 1, &shader_to_host, 0, nullptr,
                            0, nullptr, d);
        if (cmd.end(d) != vk::Result::eSuccess) {
            return false;
        }
        const vk::SubmitInfo submit{.commandBufferCount = 1, .pCommandBuffers = &cmd};
        if (queue.submit(1, &submit, {}, d) != vk::Result::eSuccess ||
            queue.waitIdle(d) != vk::Result::eSuccess) {
            return false;
        }
        for (size_t c = 0; c < 4; ++c) {
            if (std::fabs((*out_rgba)[c] - expected[c]) > 1e-4f) {
                std::fprintf(stderr,
                             "test_sampler: GPU sample mismatch at chan %zu: got %g, expected %g\n",
                             c, (*out_rgba)[c], expected[c]);
                return false;
            }
        }
        return true;
    };

    // Check A: Null ta_bc_base with BorderColor::Custom falls back to transparent black [0, 0, 0, 0].
    {
        const auto custom_desc = MakeTestSampler(AmdGpu::BorderColor::Custom, 0);
        VideoCore::Sampler s_null(instance, custom_desc, AmdGpu::BorderColorBuffer{.base_addr = 0},
                                  false);
        if (!sample_once(s_null.Handle(), false, -1.0f, -1.0f, 0.0f, {0.0f, 0.0f, 0.0f, 0.0f})) {
            std::fprintf(stderr, "test_sampler: null ta_bc_base fallback GPU readback failed\n");
            return false;
        }
    }

    // Check B: Unmapped non-null 40-bit ta_bc_base does not fault and falls back to [0, 0, 0, 0].
    {
        const auto custom_desc = MakeTestSampler(AmdGpu::BorderColor::Custom, 0);
        VideoCore::Sampler s_unmapped(instance, custom_desc, MakeBorderBase(pages.unmapped_page),
                                      false);
        if (!sample_once(s_unmapped.Handle(), false, -1.0f, -1.0f, 0.0f,
                         {0.0f, 0.0f, 0.0f, 0.0f})) {
            std::fprintf(stderr, "test_sampler: unmapped ta_bc_base fallback GPU readback failed\n");
            return false;
        }
    }

    // Check C: Custom RGBA border color creation (with border_color_ptr indexing and table mutation).
    {
        auto* table = reinterpret_cast<std::array<float, 4>*>(pages.mapped_page);
        table[0] = {1.0f, 0.0f, 0.0f, 1.0f};
        table[2] = {0.25f, 0.5f, 0.75f, 1.0f};
        const auto mapped_base = MakeBorderBase(pages.mapped_page);

        VideoCore::Sampler s_red(instance, MakeTestSampler(AmdGpu::BorderColor::Custom, 0),
                                 mapped_base, false);
        VideoCore::Sampler s_ptr2(instance, MakeTestSampler(AmdGpu::BorderColor::Custom, 2),
                                  mapped_base, false);
        if (instance.IsCustomBorderColorSupported()) {
            if (!sample_once(s_red.Handle(), false, -1.0f, -1.0f, 0.0f,
                             {1.0f, 0.0f, 0.0f, 1.0f}) ||
                !sample_once(s_ptr2.Handle(), false, 2.0f, 2.0f, 0.0f,
                             {0.25f, 0.5f, 0.75f, 1.0f})) {
                std::fprintf(stderr, "test_sampler: custom RGBA border color GPU readback failed\n");
                return false;
            }
        }
    }

    // Check D: maxLod < minLod clamping (minLod = 2.0, maxLod = 0.0 -> maxLod clamped to 2.0).
    {
        auto garbage_lod =
            MakeTestSampler(AmdGpu::BorderColor::OpaqueBlack, 0, AmdGpu::ClampMode::ClampLastTexel);
        garbage_lod.min_lod.Assign(2u << 8); // 2.0f
        garbage_lod.max_lod.Assign(0u);      // 0.0f < min_lod
        VideoCore::Sampler s_clamped_lod(instance, garbage_lod,
                                         AmdGpu::BorderColorBuffer{.base_addr = 0}, false);
        // Requesting explicit Lod = 0.0f must clamp up to mip 2: {2.0, 2.25, 2.5, 1.0}.
        if (!sample_once(s_clamped_lod.Handle(), false, 0.5f, 0.5f, 0.0f,
                         {2.0f, 2.25f, 2.5f, 1.0f})) {
            std::fprintf(stderr, "test_sampler: maxLod < minLod clamping GPU readback failed\n");
            return false;
        }
    }

    // Check E: mipLodBias clamping to [-MaxSamplerLodBias(), +MaxSamplerLodBias()].
    {
        auto mip_desc =
            MakeTestSampler(AmdGpu::BorderColor::OpaqueBlack, 0, AmdGpu::ClampMode::ClampLastTexel);
        // Maximum positive S# lod_bias (+31.996) plus huge extra_lod_bias (+1000.0f).
        mip_desc.lod_bias.Assign(0x1fffu);
        VideoCore::Sampler s_pos_bias(instance, mip_desc,
                                      AmdGpu::BorderColorBuffer{.base_addr = 0}, false,
                                      max_bias_limit + 1000.0f);
        // Maximum negative S# lod_bias (-32.0) plus huge negative extra_lod_bias (-1000.0f).
        mip_desc.lod_bias.Assign(0x2000u);
        VideoCore::Sampler s_neg_bias(instance, mip_desc,
                                      AmdGpu::BorderColorBuffer{.base_addr = 0}, false,
                                      -(max_bias_limit + 1000.0f));

        // Base gradient 0.25 on an 8x8 texture -> base LOD = log2(0.25 * 8) = 1.0.
        // With clamped positive bias (+maxSamplerLodBias >= 3), final LOD clamps to mip 3.
        // With clamped negative bias (-maxSamplerLodBias <= -3), final LOD clamps to mip 0.
        if (!sample_once(s_pos_bias.Handle(), true, 0.5f, 0.5f, 0.25f,
                         {3.0f, 3.25f, 3.5f, 1.0f}) ||
            !sample_once(s_neg_bias.Handle(), true, 0.5f, 0.5f, 0.25f,
                         {0.0f, 0.25f, 0.5f, 1.0f})) {
            std::fprintf(stderr, "test_sampler: mipLodBias clamping GPU readback failed\n");
            return false;
        }
    }

    device.unmapMemory(*buf_mem, d);
    std::printf("test_sampler: Vulkan (%s, customBorder=%d, maxLodBias=%g) sampler suite PASS\n",
                instance.GetModelName().data(), int(instance.IsCustomBorderColorSupported()),
                max_bias_limit);
    return true;
}

} // namespace

int main() {
    ScopedGuestBorderPages pages;

    if (!TestResolveCustomBorderColor(pages)) {
        return 1;
    }
    if (!TestSamplerCacheKeys(pages)) {
        return 2;
    }
    if (!TestVulkanLavapipeSamplers(pages)) {
        return 3;
    }
    return 0;
}
