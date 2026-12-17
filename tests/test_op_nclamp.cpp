// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Regression test verifying GLSLstd450NClamp vs OpFClamp emission under dx10_clamp, spirv-val validation, and Vulkan NaN->0.0 execution (#903).
// How it fits: Built as op-nclamp-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv_floating_point.cpp and gpu/third_party/sirit/include/sirit/sirit.h.

#include <array>
#include <cassert>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <optional>
#include <string>
#include <vector>

#ifdef _WIN32
#include <process.h>
#else
#include <sys/wait.h>
#include <unistd.h>
#endif

#include <sirit/sirit.h>
#include <spirv/unified1/GLSL.std.450.h>

#include "shader_recompiler/backend/bindings.h"
#include "shader_recompiler/backend/spirv/emit_spirv.h"
#include "shader_recompiler/frontend/instruction.h"
#include "shader_recompiler/frontend/opcodes.h"
#include "shader_recompiler/ir/basic_block.h"
#include "shader_recompiler/ir/ir_emitter.h"
#include "shader_recompiler/ir/passes/ir_passes.h"
#include "shader_recompiler/ir/program.h"
#include "shader_recompiler/profile.h"
#include "shader_recompiler/recompiler.h"
#include "shader_recompiler/runtime_info.h"
#include "video_core/amdgpu/regs_shader.h"
#include "video_core/amdgpu/resource.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace {

constexpr u32 kSpirvMagic = 0x07230203u;
constexpr u16 kOpExtInstImport = 11;
constexpr u16 kOpExtInst = 12;

struct ExtInstCounts {
    u32 glsl_set_id = 0;
    u32 nclamp_count = 0;
    u32 fclamp_count = 0;
    bool valid = false;
};

[[nodiscard]] ExtInstCounts InspectGlslClampExtInsts(const std::vector<u32>& spv) {
    ExtInstCounts res{};
    if (spv.size() <= 5 || spv[0] != kSpirvMagic || spv[3] == 0u || spv[4] != 0u) {
        return res;
    }
    for (size_t i = 5; i < spv.size();) {
        const u32 wc = spv[i] >> 16;
        const u16 op = static_cast<u16>(spv[i] & 0xffffu);
        if (wc == 0u || i + wc > spv.size()) {
            return {};
        }
        if (op == kOpExtInstImport && wc >= 3u) {
            const u32 set_id = spv[i + 1];
            const char* name = reinterpret_cast<const char*>(&spv[i + 2]);
            const size_t max_bytes = (wc - 2u) * sizeof(u32);
            if (::strnlen(name, max_bytes) < max_bytes && std::strcmp(name, "GLSL.std.450") == 0) {
                res.glsl_set_id = set_id;
            }
        } else if (op == kOpExtInst && wc >= 5u && res.glsl_set_id != 0u &&
                   spv[i + 3] == res.glsl_set_id) {
            const u32 ext_op = spv[i + 4];
            if (ext_op == static_cast<u32>(GLSLstd450NClamp)) {
                ++res.nclamp_count;
            } else if (ext_op == static_cast<u32>(GLSLstd450FClamp)) {
                ++res.fclamp_count;
            }
        }
        i += wc;
    }
    res.valid = true;
    return res;
}

[[nodiscard]] bool IsExecutableFile(const std::filesystem::path& candidate) {
    std::error_code ec;
    if (!std::filesystem::is_regular_file(candidate, ec)) {
        return false;
    }
#ifdef _WIN32
    return true;
#else
    return ::access(candidate.c_str(), X_OK) == 0;
#endif
}

[[nodiscard]] std::optional<std::filesystem::path> FindSpirvVal() {
    if (const char* override_path = std::getenv("BB_SPIRV_VAL");
        override_path != nullptr && override_path[0] != '\0') {
        const std::filesystem::path p{override_path};
        return IsExecutableFile(p) ? std::optional{p} : std::nullopt;
    }
#ifdef _WIN32
    constexpr const char* kExeName = "spirv-val.exe";
    constexpr char kPathSep = ';';
#else
    constexpr const char* kExeName = "spirv-val";
    constexpr char kPathSep = ':';
    for (const char* fixed : {"/usr/bin/spirv-val", "/usr/local/bin/spirv-val"}) {
        const std::filesystem::path p{fixed};
        if (IsExecutableFile(p)) {
            return p;
        }
    }
#endif
    if (const char* path_env = std::getenv("PATH"); path_env != nullptr) {
        std::string_view rem{path_env};
        while (!rem.empty()) {
            const size_t pos = rem.find(kPathSep);
            const std::string_view dir_part =
                pos == std::string_view::npos ? rem : rem.substr(0, pos);
            if (!dir_part.empty()) {
                const std::filesystem::path candidate = std::filesystem::path{dir_part} / kExeName;
                if (IsExecutableFile(candidate)) {
                    return candidate;
                }
            }
            if (pos == std::string_view::npos) {
                break;
            }
            rem.remove_prefix(pos + 1);
        }
    }
    return std::nullopt;
}

[[nodiscard]] bool ValidateWithSpirvVal(const std::vector<u32>& spv, const char* tag) {
    const auto spirv_val = FindSpirvVal();
    if (!spirv_val.has_value()) {
        const char* allow = std::getenv("BB_ALLOW_NO_SPIRV_VAL");
        if (allow != nullptr && std::strcmp(allow, "1") == 0) {
            return true;
        }
        std::fprintf(stderr, "test_op_nclamp: spirv-val not found for %s\n", tag);
        return false;
    }

    const auto tmp_dir = std::filesystem::temp_directory_path();
#ifdef _WIN32
    const int pid_num = ::_getpid();
#else
    const int pid_num = static_cast<int>(::getpid());
#endif
    const auto spv_path =
        tmp_dir / ("bb_op_nclamp_" + std::to_string(pid_num) + "_" + std::string(tag) + ".spv");
    {
        std::ofstream out(spv_path, std::ios::binary | std::ios::trunc);
        out.write(reinterpret_cast<const char*>(spv.data()),
                  static_cast<std::streamsize>(spv.size() * sizeof(u32)));
        out.flush();
        if (!out) {
            return false;
        }
    }

    bool ok = false;
#ifdef _WIN32
    const std::wstring exe = spirv_val->wstring();
    const std::wstring quoted_spv = L"\"" + spv_path.wstring() + L"\"";
    const wchar_t* args[] = {L"spirv-val", L"--target-env", L"vulkan1.3", quoted_spv.c_str(),
                             nullptr};
    ok = ::_wspawnv(_P_WAIT, exe.c_str(), args) == 0;
#else
    const std::string exe = spirv_val->string();
    const std::string spv_str = spv_path.string();
    const pid_t pid = ::fork();
    if (pid == 0) {
        char arg0[] = "spirv-val";
        char arg1[] = "--target-env";
        char arg2[] = "vulkan1.3";
        std::vector<char> arg3(spv_str.begin(), spv_str.end());
        arg3.push_back('\0');
        char* argv_exec[] = {arg0, arg1, arg2, arg3.data(), nullptr};
        ::execv(exe.c_str(), argv_exec);
        std::_Exit(127);
    }
    if (pid > 0) {
        int status = 0;
        pid_t wrc = -1;
        do {
            wrc = ::waitpid(pid, &status, 0);
        } while (wrc < 0 && errno == EINTR);
        if (wrc > 0) {
            ok = WIFEXITED(status) && WEXITSTATUS(status) == 0;
        }
    }
#endif
    std::error_code ec;
    std::filesystem::remove(spv_path, ec);
    return ok;
}

// Assemble a standalone Vulkan 1.3 compute shader via Sirit that reads 4 floats from storage
// buffer (set=0, binding=0), clamps each element to [0.0, 1.0] via OpNClamp or OpFClamp, and
// stores back to the storage buffer.
[[nodiscard]] std::vector<u32> AssembleSiritClampShader(bool use_nclamp) {
    Sirit::Module m(0x00010600);
    m.AddCapability(spv::Capability::Shader);
    m.SetMemoryModel(spv::AddressingModel::Logical, spv::MemoryModel::GLSL450);

    const Sirit::Id void_ty = m.TypeVoid();
    const Sirit::Id fn_ty = m.TypeFunction(void_ty);
    const Sirit::Id u32_ty = m.TypeUInt(32);
    const Sirit::Id v3u32_ty = m.TypeVector(u32_ty, 3);
    const Sirit::Id f32_ty = m.TypeFloat(32);

    const Sirit::Id c_u32_0 = m.Constant(u32_ty, 0u);
    const Sirit::Id c_u32_4 = m.Constant(u32_ty, 4u);
    const Sirit::Id c_f32_0 = m.Constant(f32_ty, 0.0f);
    const Sirit::Id c_f32_1 = m.Constant(f32_ty, 1.0f);

    const Sirit::Id arr_ty = m.TypeArray(f32_ty, c_u32_4);
    m.Decorate(arr_ty, spv::Decoration::ArrayStride, 4u);

    const Sirit::Id block_ty = m.TypeStruct(arr_ty);
    m.Decorate(block_ty, spv::Decoration::Block);
    m.MemberDecorate(block_ty, 0u, spv::Decoration::Offset, 0u);

    const Sirit::Id ptr_block_ty = m.TypePointer(spv::StorageClass::StorageBuffer, block_ty);
    const Sirit::Id ptr_f32_sb_ty = m.TypePointer(spv::StorageClass::StorageBuffer, f32_ty);
    const Sirit::Id buf_var = m.AddGlobalVariable(ptr_block_ty, spv::StorageClass::StorageBuffer);
    m.Decorate(buf_var, spv::Decoration::DescriptorSet, 0u);
    m.Decorate(buf_var, spv::Decoration::Binding, 0u);

    const Sirit::Id ptr_v3u32_in_ty = m.TypePointer(spv::StorageClass::Input, v3u32_ty);
    const Sirit::Id ptr_u32_in_ty = m.TypePointer(spv::StorageClass::Input, u32_ty);
    const Sirit::Id gid_var = m.AddGlobalVariable(ptr_v3u32_in_ty, spv::StorageClass::Input);
    m.Decorate(gid_var, spv::Decoration::BuiltIn, spv::BuiltIn::GlobalInvocationId);

    const Sirit::Id main_fn = m.OpFunction(void_ty, spv::FunctionControlMask::MaskNone, fn_ty);
    m.AddEntryPoint(spv::ExecutionModel::GLCompute, main_fn, "main", buf_var, gid_var);
    m.AddExecutionMode(main_fn, spv::ExecutionMode::LocalSize, 4u, 1u, 1u);

    m.AddLabel();
    const Sirit::Id gid_x_ptr = m.OpAccessChain(ptr_u32_in_ty, gid_var, c_u32_0);
    const Sirit::Id idx = m.OpLoad(u32_ty, gid_x_ptr);
    const Sirit::Id elem_ptr = m.OpAccessChain(ptr_f32_sb_ty, buf_var, c_u32_0, idx);
    const Sirit::Id in_val = m.OpLoad(f32_ty, elem_ptr);
    const Sirit::Id clamped = use_nclamp ? m.OpNClamp(f32_ty, in_val, c_f32_0, c_f32_1)
                                         : m.OpFClamp(f32_ty, in_val, c_f32_0, c_f32_1);
    m.OpStore(elem_ptr, clamped);
    m.OpReturn();
    m.OpFunctionEnd();

    return m.Assemble();
}

// Translate a synthetic GCN compute shader with a VOP3 clamped FP32 instruction (`v_add_f32_e64`
// or `v_mul_f32_e64` with `omod` and `clmp=1`) through `Shader::TranslateProgram` + `EmitSPIRV`.
[[nodiscard]] std::vector<u32> TranslateGcnClampedComputeShader(bool dx10_clamp, bool with_omod) {
    using namespace Shader;
    using namespace Shader::Gcn;

    // Encode:
    //   0: s_mov_b32 vcc_hi, 0
    //   1: buffer_load_dword v1, v0, s[0:3], 0 idxen
    //   2: v_add_f32_e64 v2, v1, v1 clamp        (or v_mul_f32_e64 v2, v1, v1 mul:2 clamp)
    //   3: buffer_store_dword v2, v0, s[0:3], 0 idxen
    //   4: s_endpgm
    const u32 mubuf_load_lo =
        static_cast<u32>(InstEncoding::MUBUF) |
        (static_cast<u32>(OpcodeMUBUF::BUFFER_LOAD_DWORD) << 18) | (1u << 13); // idxen=1
    const u32 mubuf_load_hi = (0u << 0) | (1u << 8) | (0u << 16) | (128u << 24);

    const u32 vop3_op = static_cast<u32>(with_omod ? OpcodeVOP3::V_MUL_F32 : OpcodeVOP3::V_ADD_F32);
    const u32 vop3_lo = static_cast<u32>(InstEncoding::VOP3) | ((vop3_op & 0x1ffu) << 17) |
                        (1u << 11) | 2u; // vdst=v2, clmp=1
    const u32 omod_bits = with_omod ? (1u << 27) : 0u; // omod=1 (* 2.0f) lives at bits [59:58]
    const u32 vop3_hi = 257u | (257u << 9) | omod_bits; // src0=v1, src1=v1

    const u32 mubuf_store_lo =
        static_cast<u32>(InstEncoding::MUBUF) |
        (static_cast<u32>(OpcodeMUBUF::BUFFER_STORE_DWORD) << 18) | (1u << 13); // idxen=1
    const u32 mubuf_store_hi = (0u << 0) | (2u << 8) | (0u << 16) | (128u << 24);

    const u32 s_endpgm =
        static_cast<u32>(InstEncoding::SOPP) | (static_cast<u32>(OpcodeSOPP::S_ENDPGM) << 16);

    const std::array<u32, 9> gcn_code = {
        0xBEEB03FFu,    0x00000000u,
        mubuf_load_lo,  mubuf_load_hi,
        vop3_lo,        vop3_hi,
        mubuf_store_lo, mubuf_store_hi,
        s_endpgm,
    };

    AmdGpu::Buffer vsharp{};
    vsharp.base_address = 0x100000u;
    vsharp.stride = sizeof(float);
    vsharp.num_records = 16u;
    vsharp.dst_sel_x = static_cast<u32>(AmdGpu::CompSwizzle::Red);
    vsharp.dst_sel_y = static_cast<u32>(AmdGpu::CompSwizzle::Green);
    vsharp.dst_sel_z = static_cast<u32>(AmdGpu::CompSwizzle::Blue);
    vsharp.dst_sel_w = static_cast<u32>(AmdGpu::CompSwizzle::Alpha);
    vsharp.num_format = static_cast<u32>(AmdGpu::NumberFormat::Float);
    vsharp.data_format = static_cast<u32>(AmdGpu::DataFormat::Format32);

    std::array<u32, 16> user_data{};
    std::memcpy(user_data.data(), &vsharp, sizeof(vsharp));

    AmdGpu::ComputeProgram cs_pgm{};
    cs_pgm.settings.dx10_clamp = dx10_clamp ? 1u : 0u;
    cs_pgm.settings.num_vgprs = 1u;
    cs_pgm.settings.num_user_regs = 4u;

    ShaderParams params{
        .user_data = user_data,
        .code = gcn_code,
        .hash = dx10_clamp ? 0x9031u : 0x9030u,
    };

    Info info{HwStage::Compute, SwStage::Compute, params};
    RuntimeInfo runtime{};
    runtime.Initialize(HwStage::Compute, SwStage::Compute);
    runtime.props.num_user_data = cs_pgm.settings.num_user_regs;
    runtime.props.num_allocated_vgprs = 8u;
    runtime.props.dx10_clamp = cs_pgm.settings.dx10_clamp;
    runtime.hw.cs.workgroup_size = {4, 1, 1};

    Profile profile{};
    profile.supported_spirv = 0x00010600;
    profile.support_int64 = true;
    profile.subgroup_size = 64;

    Pools pools;
    IR::Program program = TranslateProgram(gcn_code, pools, info, runtime, profile);
    Backend::Bindings bindings{};
    return Backend::SPIRV::EmitSPIRV(profile, runtime, program, bindings);
}

[[nodiscard]] bool TestLowerFp64ClampToFp32() {
    using namespace Shader;

    for (bool saturate : {true, false}) {
        Info info{};
        info.hw_stage = HwStage::Compute;
        info.sw_stage = SwStage::Compute;

        BufferResource buf{};
        buf.used_types = IR::Type::U32 | IR::Type::F32;
        info.loads.Set(IR::Attribute::LocalInvocationId, 0);
        buf.buffer_type = BufferType::Guest;
        buf.is_written = true;
        info.buffers.push_back(buf);

        RuntimeInfo runtime{};
        runtime.Initialize(HwStage::Compute, SwStage::Compute);
        runtime.hw.cs.workgroup_size = {4, 1, 1};

        Profile profile{};
        profile.supported_spirv = 0x00010600;
        profile.support_int64 = true;
        profile.support_float64 = false;

        Common::ObjectPool<IR::Inst> inst_pool;
        IR::Block entry(inst_pool);
        IR::IREmitter ir(entry, entry.end());
        const IR::U32 tid = ir.GetAttributeU32(IR::Attribute::LocalInvocationId, 0);
        const IR::U32 byte_off = ir.ShiftLeftLogical(tid, ir.Imm32(2u));
        const IR::F32 loaded =
            ir.BitCast<IR::F32>(IR::U32{ir.LoadBufferU32(1, ir.Imm32(0u), byte_off, {})});
        const IR::F64 widened = ir.FPConvert(64, loaded);
        const IR::F64 zero64 =
            ir.PackDouble2x32(ir.CompositeConstruct(ir.Imm32(0u), ir.Imm32(0u)));
        const IR::F64 one64 =
            ir.PackDouble2x32(ir.CompositeConstruct(ir.Imm32(0u), ir.Imm32(0x3ff00000u)));
        const IR::F64 clamped64 =
            saturate ? ir.FPSaturate(widened) : ir.FPClamp(widened, zero64, one64);
        const IR::F32 narrowed = ir.FPConvert(32, clamped64);
        ir.StoreBufferU32(1, ir.Imm32(0u), byte_off, ir.BitCast<IR::U32>(narrowed), {});

        IR::Program program{info};
        program.blocks = {&entry};
        program.post_order_blocks = {&entry};
        program.syntax_list = {
            {.data = {.block = &entry}, .type = IR::AbstractSyntaxNode::Type::Block},
            {.type = IR::AbstractSyntaxNode::Type::Return},
        };

        Optimization::LowerFp64ToFp32(program);
        Optimization::CollectShaderInfoPass(program, profile);
        Backend::Bindings bindings{};
        const auto spv = Backend::SPIRV::EmitSPIRV(profile, runtime, program, bindings);
        const auto counts = InspectGlslClampExtInsts(spv);
        if (!counts.valid || !ValidateWithSpirvVal(spv, saturate ? "fp64_sat" : "fp64_clamp")) {
            return false;
        }
        if (saturate) {
            if (counts.nclamp_count != 1u || counts.fclamp_count != 0u) {
                return false;
            }
        } else {
            if (counts.fclamp_count != 1u || counts.nclamp_count != 0u) {
                return false;
            }
        }
    }
    return true;
}

[[nodiscard]] bool RunVulkanLavapipeNClampDispatch(const std::vector<u32>& nclamp_spv) {
    const char* skip_vk = std::getenv("BB_SKIP_VULKAN_TESTS");
    const bool allow_skip = skip_vk != nullptr && std::strcmp(skip_vk, "1") == 0;

    vk::detail::DynamicLoader loader;
    if (!loader.success()) {
        if (allow_skip) {
            std::printf("test_op_nclamp: Vulkan loader unavailable, skipped via BB_SKIP_VULKAN_TESTS=1\n");
            return true;
        }
        std::fprintf(stderr, "test_op_nclamp: failed to load Vulkan loader\n");
        return false;
    }

    const auto get_inst_proc =
        loader.getProcAddress<PFN_vkGetInstanceProcAddr>("vkGetInstanceProcAddr");
    if (!get_inst_proc) {
        return allow_skip;
    }

    vk::detail::DispatchLoaderDynamic d;
    d.init(get_inst_proc);

    const vk::ApplicationInfo app_info{
        .pApplicationName = "test_op_nclamp",
        .applicationVersion = 1,
        .pEngineName = "Uncharted-Universal",
        .engineVersion = 1,
        .apiVersion = VK_API_VERSION_1_3,
    };
    auto [inst_res, instance] = vk::createInstanceUnique({.pApplicationInfo = &app_info}, nullptr, d);
    if (inst_res != vk::Result::eSuccess) {
        if (allow_skip) {
            return true;
        }
        std::fprintf(stderr, "test_op_nclamp: vkCreateInstance failed: %s\n",
                     vk::to_string(inst_res).c_str());
        return false;
    }
    d.init(*instance);

    auto [pd_res, phys_devs] = instance->enumeratePhysicalDevices(d);
    if (pd_res != vk::Result::eSuccess || phys_devs.empty()) {
        if (allow_skip) {
            return true;
        }
        std::fprintf(stderr, "test_op_nclamp: no Vulkan physical devices found\n");
        return false;
    }

    // Prefer a CPU/Lavapipe device if multiple ICDs are visible, otherwise pick device 0.
    vk::PhysicalDevice phys = phys_devs[0];
    for (const auto& candidate : phys_devs) {
        const auto props = candidate.getProperties(d);
        if (props.deviceType == vk::PhysicalDeviceType::eCpu) {
            phys = candidate;
            break;
        }
    }
    const auto props = phys.getProperties(d);

    const auto qfamilies = phys.getQueueFamilyProperties(d);
    u32 qfamily = u32(-1);
    for (u32 i = 0; i < qfamilies.size(); ++i) {
        if (qfamilies[i].queueCount > 0 &&
            (qfamilies[i].queueFlags & vk::QueueFlagBits::eCompute)) {
            qfamily = i;
            break;
        }
    }
    if (qfamily == u32(-1)) {
        std::fprintf(stderr, "test_op_nclamp: no compute queue family\n");
        return false;
    }

    const float qprio = 1.0f;
    const vk::DeviceQueueCreateInfo qci{
        .queueFamilyIndex = qfamily,
        .queueCount = 1,
        .pQueuePriorities = &qprio,
    };
    auto [dev_res, device] =
        phys.createDeviceUnique({.queueCreateInfoCount = 1, .pQueueCreateInfos = &qci}, nullptr, d);
    if (dev_res != vk::Result::eSuccess) {
        std::fprintf(stderr, "test_op_nclamp: vkCreateDevice failed: %s\n",
                     vk::to_string(dev_res).c_str());
        return false;
    }
    d.init(*device);
    const vk::Queue queue = device->getQueue(qfamily, 0, d);

    constexpr vk::DeviceSize kBufBytes = 4 * sizeof(float);
    auto [buf_res, buffer] = device->createBufferUnique(
        {
            .size = kBufBytes,
            .usage = vk::BufferUsageFlagBits::eStorageBuffer,
            .sharingMode = vk::SharingMode::eExclusive,
        },
        nullptr, d);
    if (buf_res != vk::Result::eSuccess) {
        return false;
    }

    const auto mem_reqs = device->getBufferMemoryRequirements(*buffer, d);
    const auto mem_props = phys.getMemoryProperties(d);
    const auto wanted =
        vk::MemoryPropertyFlagBits::eHostVisible | vk::MemoryPropertyFlagBits::eHostCoherent;
    u32 mem_type = u32(-1);
    for (u32 i = 0; i < mem_props.memoryTypeCount; ++i) {
        if ((mem_reqs.memoryTypeBits & (1u << i)) &&
            (mem_props.memoryTypes[i].propertyFlags & wanted) == wanted) {
            mem_type = i;
            break;
        }
    }
    if (mem_type == u32(-1)) {
        return false;
    }

    auto [alloc_res, memory] = device->allocateMemoryUnique(
        {.allocationSize = mem_reqs.size, .memoryTypeIndex = mem_type}, nullptr, d);
    if (alloc_res != vk::Result::eSuccess) {
        return false;
    }
    if (device->bindBufferMemory(*buffer, *memory, 0, d) != vk::Result::eSuccess) {
        return false;
    }

    const vk::DescriptorSetLayoutBinding binding{
        .binding = 0,
        .descriptorType = vk::DescriptorType::eStorageBuffer,
        .descriptorCount = 1,
        .stageFlags = vk::ShaderStageFlagBits::eCompute,
    };
    auto [dsl_res, dsl] = device->createDescriptorSetLayoutUnique(
        {.bindingCount = 1, .pBindings = &binding}, nullptr, d);
    if (dsl_res != vk::Result::eSuccess) {
        return false;
    }
    auto [pl_res, pipe_layout] = device->createPipelineLayoutUnique(
        {.setLayoutCount = 1, .pSetLayouts = &*dsl}, nullptr, d);
    if (pl_res != vk::Result::eSuccess) {
        return false;
    }
    auto [sm_res, shader_mod] = device->createShaderModuleUnique(
        {.codeSize = nclamp_spv.size() * sizeof(u32), .pCode = nclamp_spv.data()}, nullptr, d);
    if (sm_res != vk::Result::eSuccess) {
        return false;
    }
    auto [cp_res, pipeline] = device->createComputePipelineUnique(
        {},
        {
            .stage =
                {
                    .stage = vk::ShaderStageFlagBits::eCompute,
                    .module = *shader_mod,
                    .pName = "main",
                },
            .layout = *pipe_layout,
        },
        nullptr, d);
    if (cp_res != vk::Result::eSuccess) {
        return false;
    }

    const vk::DescriptorPoolSize pool_size{
        .type = vk::DescriptorType::eStorageBuffer,
        .descriptorCount = 1,
    };
    auto [dp_res, desc_pool] = device->createDescriptorPoolUnique(
        {.maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &pool_size}, nullptr, d);
    if (dp_res != vk::Result::eSuccess) {
        return false;
    }
    auto [ds_res, desc_sets] = device->allocateDescriptorSets(
        {.descriptorPool = *desc_pool, .descriptorSetCount = 1, .pSetLayouts = &*dsl}, d);
    if (ds_res != vk::Result::eSuccess || desc_sets.empty()) {
        return false;
    }
    const vk::DescriptorBufferInfo dbi{.buffer = *buffer, .offset = 0, .range = kBufBytes};
    const vk::WriteDescriptorSet write_ds{
        .dstSet = desc_sets[0],
        .dstBinding = 0,
        .descriptorCount = 1,
        .descriptorType = vk::DescriptorType::eStorageBuffer,
        .pBufferInfo = &dbi,
    };
    device->updateDescriptorSets(1, &write_ds, 0, nullptr, d);

    auto [pool_res, cmd_pool] = device->createCommandPoolUnique(
        {.flags = vk::CommandPoolCreateFlagBits::eResetCommandBuffer, .queueFamilyIndex = qfamily},
        nullptr, d);
    if (pool_res != vk::Result::eSuccess) {
        return false;
    }
    auto [cb_res, cmd_bufs] = device->allocateCommandBuffersUnique(
        {.commandPool = *cmd_pool, .level = vk::CommandBufferLevel::ePrimary, .commandBufferCount = 1},
        d);
    if (cb_res != vk::Result::eSuccess || cmd_bufs.empty()) {
        return false;
    }
    const vk::CommandBuffer cmd = *cmd_bufs[0];

    auto [map_res, mapped_ptr] = device->mapMemory(*memory, 0, kBufBytes, {}, d);
    if (map_res != vk::Result::eSuccess || !mapped_ptr) {
        return false;
    }
    auto* data = static_cast<float*>(mapped_ptr);

    const auto dispatch_and_check = [&](const std::array<float, 4>& input,
                                        const std::array<float, 4>& expected) -> bool {
        std::memcpy(data, input.data(), kBufBytes);
        if (cmd.reset({}, d) != vk::Result::eSuccess) {
            return false;
        }
        if (cmd.begin({.flags = vk::CommandBufferUsageFlagBits::eOneTimeSubmit}, d) !=
            vk::Result::eSuccess) {
            return false;
        }
        const vk::MemoryBarrier host_to_shader{
            .srcAccessMask = vk::AccessFlagBits::eHostWrite,
            .dstAccessMask = vk::AccessFlagBits::eShaderRead | vk::AccessFlagBits::eShaderWrite,
        };
        cmd.pipelineBarrier(vk::PipelineStageFlagBits::eHost,
                            vk::PipelineStageFlagBits::eComputeShader, {}, 1, &host_to_shader, 0,
                            nullptr, 0, nullptr, d);
        cmd.bindPipeline(vk::PipelineBindPoint::eCompute, *pipeline, d);
        cmd.bindDescriptorSets(vk::PipelineBindPoint::eCompute, *pipe_layout, 0, 1,
                               &desc_sets[0], 0, nullptr, d);
        cmd.dispatch(1, 1, 1, d);
        const vk::MemoryBarrier shader_to_host{
            .srcAccessMask = vk::AccessFlagBits::eShaderWrite,
            .dstAccessMask = vk::AccessFlagBits::eHostRead,
        };
        cmd.pipelineBarrier(vk::PipelineStageFlagBits::eComputeShader,
                            vk::PipelineStageFlagBits::eHost, {}, 1, &shader_to_host, 0, nullptr, 0,
                            nullptr, d);
        if (cmd.end(d) != vk::Result::eSuccess) {
            return false;
        }
        const vk::SubmitInfo submit{.commandBufferCount = 1, .pCommandBuffers = &cmd};
        if (queue.submit(1, &submit, {}, d) != vk::Result::eSuccess) {
            return false;
        }
        if (queue.waitIdle(d) != vk::Result::eSuccess) {
            return false;
        }
        for (size_t i = 0; i < 4; ++i) {
            if (std::isnan(data[i]) || data[i] != expected[i]) {
                std::fprintf(stderr,
                             "test_op_nclamp: mismatch at [%zu]: got %g (isnan=%d), expected %g\n",
                             i, data[i], int(std::isnan(data[i])), expected[i]);
                return false;
            }
        }
        return true;
    };

    // Primary test vector required by #903: [NaN, -0.5f, 0.25f, 2.5f] -> [0.0f, 0.0f, 0.25f, 1.0f]
    // Notice GLSL.std.450 NClamp(NaN, 0.0, 1.0): NClamp(x, minVal, maxVal) =
    // NMin(NMax(x, minVal), maxVal) = NMin(0.0, 1.0) = 0.0!
    const float qnan = std::numeric_limits<float>::quiet_NaN();
    const float inf = std::numeric_limits<float>::infinity();
    const bool ok1 =
        dispatch_and_check({qnan, -0.5f, 0.25f, 2.5f}, {0.0f, 0.0f, 0.25f, 1.0f});
    const bool ok2 =
        dispatch_and_check({-qnan, -inf, inf, -0.0f}, {0.0f, 0.0f, 1.0f, 0.0f});

    device->unmapMemory(*memory, d);
    if (!ok1 || !ok2) {
        return false;
    }
    std::printf("test_op_nclamp: Vulkan (%s) OpNClamp [NaN, -0.5, 0.25, 2.5] -> [0, 0, 0.25, 1] PASS\n",
                props.deviceName.data());
    return true;
}

} // namespace

int main() {
    // 1. Sirit level: OpNClamp emits GLSL.std.450 NClamp (81), OpFClamp emits FClamp (43), and
    //    spirv-val --target-env vulkan1.3 validates both modules cleanly.
    static_assert(static_cast<u32>(GLSLstd450NClamp) == 81u);
    static_assert(static_cast<u32>(GLSLstd450FClamp) == 43u);

    const auto sirit_nclamp_spv = AssembleSiritClampShader(true);
    const auto sirit_fclamp_spv = AssembleSiritClampShader(false);

    const auto sirit_nclamp_info = InspectGlslClampExtInsts(sirit_nclamp_spv);
    if (!sirit_nclamp_info.valid || sirit_nclamp_info.glsl_set_id == 0u ||
        sirit_nclamp_info.nclamp_count != 1u || sirit_nclamp_info.fclamp_count != 0u) {
        std::fprintf(stderr, "test_op_nclamp: Sirit OpNClamp opcode check failed\n");
        return 1;
    }
    if (!ValidateWithSpirvVal(sirit_nclamp_spv, "sirit_nclamp")) {
        std::fprintf(stderr, "test_op_nclamp: spirv-val failed on Sirit OpNClamp module\n");
        return 2;
    }

    const auto sirit_fclamp_info = InspectGlslClampExtInsts(sirit_fclamp_spv);
    if (!sirit_fclamp_info.valid || sirit_fclamp_info.glsl_set_id == 0u ||
        sirit_fclamp_info.fclamp_count != 1u || sirit_fclamp_info.nclamp_count != 0u) {
        std::fprintf(stderr, "test_op_nclamp: Sirit OpFClamp opcode check failed\n");
        return 3;
    }
    if (!ValidateWithSpirvVal(sirit_fclamp_spv, "sirit_fclamp")) {
        std::fprintf(stderr, "test_op_nclamp: spirv-val failed on Sirit OpFClamp module\n");
        return 4;
    }

    // 2. Shader recompiler level: TranslateProgram + EmitSPIRV emits NClamp (81) when
    //    dx10_clamp is active (true) vs FClamp (43) when dx10_clamp is false, both with plain
    //    VOP3 clamp and with VOP3 omod + clamp.
    for (bool with_omod : {false, true}) {
        const auto gcn_dx10_spv = TranslateGcnClampedComputeShader(true, with_omod);
        const auto dx10_info = InspectGlslClampExtInsts(gcn_dx10_spv);
        if (!dx10_info.valid || dx10_info.nclamp_count != 1u || dx10_info.fclamp_count != 0u) {
            std::fprintf(stderr,
                         "test_op_nclamp: GCN dx10_clamp=1 check failed (omod=%d, nclamp=%u, "
                         "fclamp=%u)\n",
                         int(with_omod), dx10_info.nclamp_count, dx10_info.fclamp_count);
            return 5;
        }
        if (!ValidateWithSpirvVal(gcn_dx10_spv, with_omod ? "gcn_dx10_omod" : "gcn_dx10")) {
            std::fprintf(stderr, "test_op_nclamp: spirv-val failed on GCN dx10_clamp=1 shader\n");
            return 6;
        }

        const auto gcn_no_dx10_spv = TranslateGcnClampedComputeShader(false, with_omod);
        const auto no_dx10_info = InspectGlslClampExtInsts(gcn_no_dx10_spv);
        if (!no_dx10_info.valid || no_dx10_info.fclamp_count != 1u ||
            no_dx10_info.nclamp_count != 0u) {
            std::fprintf(stderr,
                         "test_op_nclamp: GCN dx10_clamp=0 check failed (omod=%d, nclamp=%u, "
                         "fclamp=%u)\n",
                         int(with_omod), no_dx10_info.nclamp_count, no_dx10_info.fclamp_count);
            return 7;
        }
        if (!ValidateWithSpirvVal(gcn_no_dx10_spv,
                                  with_omod ? "gcn_nodx10_omod" : "gcn_nodx10")) {
            std::fprintf(stderr, "test_op_nclamp: spirv-val failed on GCN dx10_clamp=0 shader\n");
            return 8;
        }
    }

    if (!TestLowerFp64ClampToFp32()) {
        std::fprintf(stderr, "test_op_nclamp: LowerFp64ToFp32 clamp lowering check failed\n");
        return 9;
    }

    // 3. Mesa Lavapipe Vulkan execution level: run compute dispatch on [NaN, -0.5, 0.25, 2.5].
    if (!RunVulkanLavapipeNClampDispatch(sirit_nclamp_spv)) {
        return 10;
    }

    return 0;
}
