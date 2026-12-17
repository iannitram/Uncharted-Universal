// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Exercise the actual SPIR-V backend without opening a window or loading the game.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with cstdlib, filesystem.
// What to read next: docs/code-map.md and build.sh.
// Exercise the actual SPIR-V backend without opening a window or loading the game.
// Output is validated structurally and by spirv-val (see docs/upscaler.md, #887).
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <optional>
#include <setjmp.h>
#include <string>
#include <string_view>
#include <vector>

#ifdef _WIN32
#include <process.h>
#else
#include <sys/wait.h>
#include <unistd.h>
#endif

#include "shader_recompiler/backend/spirv/emit_spirv.h"
#include "shader_recompiler/ir/ir_emitter.h"

namespace {

constexpr u32 kSpirvMagic = 0x07230203u;
constexpr u16 kOpEntryPoint = 15;
constexpr u16 kOpFunction = 54;
constexpr u16 kOpFunctionEnd = 56;
constexpr u32 kExecModelVertex = 0;
constexpr u32 kExecModelFragment = 4;

[[nodiscard]] bool ValidateSpirvStructure(const std::vector<u32>& code, bool vertex) {
    if (code.size() <= 5 || code[0] != kSpirvMagic || code[3] == 0u || code[4] != 0u) {
        return false;
    }
    bool saw_entry = false;
    bool saw_func = false;
    bool saw_func_end = false;
    const u32 expected_model = vertex ? kExecModelVertex : kExecModelFragment;
    for (size_t i = 5; i < code.size();) {
        const u32 wc = code[i] >> 16;
        const u16 op = static_cast<u16>(code[i] & 0xffffu);
        if (wc == 0u || i + wc > code.size()) {
            return false;
        }
        if (op == kOpEntryPoint && wc >= 4u && code[i + 1] == expected_model) {
            saw_entry = true;
        } else if (op == kOpFunction) {
            saw_func = true;
        } else if (op == kOpFunctionEnd) {
            saw_func_end = true;
        }
        i += wc;
    }
    return saw_entry && saw_func && saw_func_end;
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

[[nodiscard]] bool RunSpirvVal(const std::filesystem::path& spv_path) {
    const auto spirv_val = FindSpirvVal();
    if (!spirv_val.has_value()) {
        const char* allow = std::getenv("BB_ALLOW_NO_SPIRV_VAL");
        if (allow != nullptr && std::strcmp(allow, "1") == 0) {
            return true;
        }
        std::fprintf(stderr, "test_motion_shaders: spirv-val not found for %s\n",
                     spv_path.string().c_str());
        return false;
    }
    const std::string exe_str = spirv_val->string();
    const std::string target_flag = "--target-env";
    const std::string target_env = "vulkan1.3";
    const std::string spv_str = spv_path.string();
#ifdef _WIN32
    const char* argv[] = {exe_str.c_str(), target_flag.c_str(), target_env.c_str(),
                          spv_str.c_str(), nullptr};
    const intptr_t rc = ::_spawnv(_P_WAIT, exe_str.c_str(), argv);
    return rc == 0;
#else
    const pid_t pid = ::fork();
    if (pid < 0) {
        return false;
    }
    if (pid == 0) {
        char* argv[] = {const_cast<char*>(exe_str.c_str()),
                        const_cast<char*>(target_flag.c_str()),
                        const_cast<char*>(target_env.c_str()),
                        const_cast<char*>(spv_str.c_str()), nullptr};
        ::execv(exe_str.c_str(), argv);
        ::_exit(127);
    }
    int status = 0;
    if (::waitpid(pid, &status, 0) < 0) {
        return false;
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
#endif
}

} // namespace

int main(int argc, char** argv) {
    using namespace Shader;
    const std::filesystem::path dir = argc > 1 ? argv[1] : ".";
    std::filesystem::create_directories(dir);
    MotionVectors::params_address = 0x10000;
    MotionVectors::positions_address = 0x20000;
    for (bool vertex : {true, false}) {
        std::vector<u32> plain_code;
        std::vector<u32> motion_code;
        for (bool motion : {false, true}) {
            Info info{};
            info.hw_stage = vertex ? HwStage::Vertex : HwStage::Fragment;
            info.sw_stage = vertex ? SwStage::Vertex : SwStage::Fragment;
            RuntimeInfo runtime{};
            runtime.Initialize(info.hw_stage, info.sw_stage);
            if (vertex) {
                runtime.hw.vs.motion_vectors = motion;
            } else {
                runtime.hw.fs.motion_vectors = motion;
                runtime.hw.fs.color_buffers[0].num_format = AmdGpu::NumberFormat::Float;
            }
            Common::ObjectPool<IR::Inst> pool;
            IR::Block block(pool);
            IR::IREmitter ir(block);
            const auto output = vertex ? IR::Attribute::Position0 : IR::Attribute::RenderTarget0;
            for (u32 component = 0; component < 4; ++component) {
                info.stores.Set(output, component);
                if (!vertex && component < 2) {
                    info.loads.Set(IR::Attribute::FragCoord, component);
                    ir.SetAttribute(output, ir.GetAttribute(IR::Attribute::FragCoord, component), component);
                } else {
                    ir.SetAttribute(output, ir.Imm32(component == 3 ? 1.0f : 0.0f), component);
                }
            }
            ir.Epilogue();
            IR::Program program(info);
            program.blocks.push_back(&block);
            program.syntax_list.push_back({.data = {.block = &block},
                                           .type = IR::AbstractSyntaxNode::Type::Block});
            program.syntax_list.push_back({.type = IR::AbstractSyntaxNode::Type::Return});
            Profile profile{};
            profile.supported_spirv = 0x00010600;
            profile.support_int64 = true;
            Backend::Bindings bindings{};
            const auto code = Backend::SPIRV::EmitSPIRV(profile, runtime, program, bindings);
            assert(ValidateSpirvStructure(code, vertex));
            if (motion) {
                motion_code = code;
            } else {
                plain_code = code;
            }
            const auto path = dir / (std::string(vertex ? "vertex" : "fragment") +
                                     (motion ? "-motion.spv" : "-plain.spv"));
            std::ofstream out(path, std::ios::binary);
            out.write(reinterpret_cast<const char*>(code.data()), code.size() * sizeof(u32));
            out.close();
            if (!out) {
                return 1;
            }
            if (!RunSpirvVal(path)) {
                return 1;
            }
        }
        // Motion-vector instrumentation must actually emit distinct SPIR-V from the plain variant.
        assert(motion_code != plain_code);
    }
    return 0;
}
