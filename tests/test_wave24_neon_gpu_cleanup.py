# Teaching guide — What it does: Verifies Wave 24 Neon GPU cleanup fixes (#985, #978, #976, #1007).
# How it fits: Run by Python unittest alongside tests/test_check_no_game_data.py.
# What to read next: gpu/shim/bbport_shader_env.h and gpu/shadps4/video_core/renderer_vulkan/vk_fsr4_common.h.
"""Regression tests for Wave 24 Neon GPU cleanup (#985, #978, #976, #1007)."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VK_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "renderer_vulkan"
SHIM_DIR = ROOT / "gpu" / "shim"
PASSES_DIR = ROOT / "gpu" / "shadps4" / "shader_recompiler" / "ir" / "passes"
HOST_SHADERS_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "host_shaders"
FSR4_BENCH = ROOT / "gpu" / "tools" / "fsr4_bench.cpp"


class Issue985UnusedVulkanMembersTests(unittest.TestCase):
    """Issue #985: unused Vulkan RAII handle members and dead MakeImageBlitStretch removed."""

    def test_fsr_pass_unused_descriptor_sets_removed(self):
        fsr_h = (VK_DIR / "host_passes" / "fsr_pass.h").read_text(encoding="utf-8")
        fsr_cpp = (VK_DIR / "host_passes" / "fsr_pass.cpp").read_text(encoding="utf-8")
        self.assertNotIn("easu_descriptor_set", fsr_h)
        self.assertNotIn("rcas_descriptor_set", fsr_h)
        self.assertNotIn("easu_descriptor_set", fsr_cpp)
        self.assertNotIn("rcas_descriptor_set", fsr_cpp)

    def test_pipeline_cache_unused_pipeline_layout_removed(self):
        cache_h = (VK_DIR / "vk_pipeline_cache.h").read_text(encoding="utf-8")
        self.assertNotRegex(cache_h, r"\bvk::UniquePipelineLayout\s+pipeline_layout\b")

    def test_presenter_unused_command_pool_and_blit_stretch_removed(self):
        pres_h = (VK_DIR / "vk_presenter.h").read_text(encoding="utf-8")
        pres_cpp = (VK_DIR / "vk_presenter.cpp").read_text(encoding="utf-8")
        self.assertNotRegex(pres_h, r"\bvk::UniqueCommandPool\s+command_pool\b")
        self.assertNotIn("MakeImageBlitStretch", pres_h)
        self.assertNotIn("MakeImageBlitStretch", pres_cpp)


class Issue978ShaderEnvAndPreloadTests(unittest.TestCase):
    """Issue #978: deduplicated env-var hash list parsing & complete CacheIdentity feature flags."""

    def test_shared_env_header_and_preload_alignment(self):
        env_h = (SHIM_DIR / "bbport_shader_env.h").read_text(encoding="utf-8")
        preload_h = (SHIM_DIR / "bbport_shader_preload.h").read_text(encoding="utf-8")
        barrier_cpp = (PASSES_DIR / "shared_memory_barrier_pass.cpp").read_text(encoding="utf-8")

        # Shared env-var definitions exist once in bbport_shader_env.h
        for var in (
            "BB_LDS_BARRIERS_MULTIWAVE",
            "BB_LDS_BARRIER_REGIONS",
            "BB_WAVE_BUFFER_BARRIERS",
            "BB_LDS_BOUNDS",
        ):
            self.assertIn(f'"{var}"', env_h)

        # Mismatched BB_MULTIWAVE_LDS_BARRIERS is gone
        self.assertNotIn("BB_MULTIWAVE_LDS_BARRIERS", preload_h)
        self.assertIn('#include "bbport_shader_env.h"', preload_h)
        self.assertIn("FeatureFlag::LdsBarrierRegions", preload_h)
        self.assertIn("FeatureFlag::WaveBufferBarriers", preload_h)
        self.assertIn("FeatureFlag::LdsBounds", preload_h)
        self.assertIn("BbShaderEnv::LdsBarriersMultiwave", preload_h)
        self.assertIn("BbShaderEnv::LdsBarrierRegions", preload_h)
        self.assertIn("BbShaderEnv::WaveBufferBarriers", preload_h)
        self.assertIn("BbShaderEnv::LdsBounds", preload_h)

        # shared_memory_barrier_pass.cpp deduplicates hash list parsing via HasShaderHashInEnv
        self.assertIn('#include "bbport_shader_env.h"', barrier_cpp)
        self.assertIn("HasShaderHashInEnv", barrier_cpp)
        self.assertNotIn("std::strtoull", barrier_cpp)
        self.assertIn("BbShaderEnv::LdsBarriersMultiwave", barrier_cpp)
        self.assertIn("BbShaderEnv::LdsBarrierRegions", barrier_cpp)
        self.assertIn("BbShaderEnv::WaveBufferBarriers", barrier_cpp)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_shader_env_parser_cpp23(self):
        code = r"""
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdlib>
#include "bbport_shader_env.h"

template <const char* const& EnvName>
bool CheckTemplateLinkage(uint64_t h) {
    constexpr std::array<uint64_t, 2> defs{0x1c957b01ULL, 0x809864d3ULL};
    return BbShaderEnv::HasShaderHashInEnv(EnvName, h, defs);
}

int main() {
    constexpr std::array<uint64_t, 2> defs{0x1c957b01ULL, 0x809864d3ULL};

    // Null env_name & unset env -> defaults
    assert(BbShaderEnv::HasShaderHashInEnv(nullptr, 0x1c957b01ULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv(nullptr, 0x11112222ULL, defs));
    unsetenv("BB_UNIT_TEST_HASHES");
    assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x1c957b01ULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x11112222ULL, defs));

    // Empty, whitespace-only, and "0" -> matches nothing
    for (const char* empty_val : {"", "   \t\r\n ", "0", " 0 "}) {
        setenv("BB_UNIT_TEST_HASHES", empty_val, 1);
        assert(BbShaderEnv::ParseShaderHashEnv("BB_UNIT_TEST_HASHES", defs).empty());
        assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x1c957b01ULL, defs));
    }

    // "1" (with optional surrounding whitespace) -> matches all
    for (const char* all_val : {"1", " 1 ", "\t1\n"}) {
        setenv("BB_UNIT_TEST_HASHES", all_val, 1);
        assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x11112222ULL, defs));
        assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0ULL, defs));
    }

    // Comma, semicolon, whitespace, spaces around commas, trailing/repeated delimiters,
    // 0x/0X prefixes, uppercase/lowercase hex, leading zeros
    setenv("BB_UNIT_TEST_HASHES",
           " , 0x1c957b01 ; 0X809864D3 \t 0000AbCdEf , 0x0000123456 , 0, 1, ; ", 1);
    assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x1c957b01ULL, defs));
    assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x809864d3ULL, defs));
    assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0xabcdefULL, defs));
    assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x123456ULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0ULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 1ULL, defs));
    // Partial substring non-matches
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x1c957b0ULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x1c957b010ULL, defs));

    // Invalid tokens, signed tokens, uint64_t overflow, and sentinel (~0ULL) spoof rejection
    setenv("BB_UNIT_TEST_HASHES",
           "foo,0x,0X,-1,+1234,1c957b01xyz,10000000000000000,ffffffffffffffff,fffffffffffffffe", 1);
    const auto parsed = BbShaderEnv::ParseShaderHashEnv("BB_UNIT_TEST_HASHES", defs);
    assert(parsed.size() == 1 && parsed[0] == 0xfffffffffffffffeULL);
    assert(BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0xfffffffffffffffeULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0xdeadbeefULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0x1c957b01ULL, defs));
    assert(!BbShaderEnv::HasShaderHashInEnv("BB_UNIT_TEST_HASHES", 0xfULL, defs));

    // Non-type template parameter linkage check (as used in shared_memory_barrier_pass.cpp)
    unsetenv(BbShaderEnv::LdsBarriersMultiwave);
    assert(CheckTemplateLinkage<BbShaderEnv::LdsBarriersMultiwave>(0x1c957b01ULL));
    unsetenv("BB_UNIT_TEST_HASHES");
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "test_env.cpp"
            exe = Path(tmp) / "test_env"
            src.write_text(code, encoding="utf-8")
            comp = subprocess.run(
                ["g++", "-std=c++23", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
                 f"-I{SHIM_DIR}", str(src), "-o", str(exe)],
                capture_output=True, text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)


class Issue976CameraMotionGuardTests(unittest.TestCase):
    """Issue #976: Bloodborne matrix reprojection guarded inside if (mode <= 1u)."""

    def test_camera_motion_guards_reprojection_for_mode_gt_1(self):
        shader = (HOST_SHADERS_DIR / "camera_motion.comp").read_text(encoding="utf-8")
        # Split into #ifdef DEBUG_OVERLAY and #else production path
        self.assertIn("#ifdef DEBUG_OVERLAY", shader)
        self.assertIn("#else", shader)
        main_body = shader.split("void main()", 1)[1]
        prod_part = main_body.split("#else", 1)[1]
        self.assertIn("if (mode <= 1u)", prod_part)
        # ReprojectBloodborne must only be called inside the mode <= 1u block in production
        idx_guard = prod_part.index("if (mode <= 1u)")
        idx_call = prod_part.index("ReprojectBloodborne(")
        idx_mode2 = prod_part.index("else if (mode == 2u)")
        self.assertGreater(idx_call, idx_guard)
        self.assertLess(idx_call, idx_mode2)

    @unittest.skipUnless(shutil.which("glslangValidator"), "needs glslangValidator")
    def test_camera_motion_compiles_both_variants(self):
        shader_path = HOST_SHADERS_DIR / "camera_motion.comp"
        with tempfile.TemporaryDirectory() as tmp:
            out_prod = Path(tmp) / "cm_prod.spv"
            out_dbg = Path(tmp) / "cm_dbg.spv"
            r1 = subprocess.run(
                ["glslangValidator", "-V", str(shader_path), "-o", str(out_prod)],
                capture_output=True, text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            r2 = subprocess.run(
                ["glslangValidator", "-V", "-DDEBUG_OVERLAY", str(shader_path), "-o", str(out_dbg)],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)


class Issue1007Fsr4CommonHelpersTests(unittest.TestCase):
    """Issue #1007: shared MemoryType, FloatToHalf, and ModelPreset in vk_fsr4_common.h."""

    def test_three_consumers_use_vk_fsr4_common(self):
        common_h = (VK_DIR / "vk_fsr4_common.h").read_text(encoding="utf-8")
        vk_fsr4 = (VK_DIR / "vk_fsr4.cpp").read_text(encoding="utf-8")
        fsr411 = (VK_DIR / "fsr411" / "fsr411.cpp").read_text(encoding="utf-8")
        bench = FSR4_BENCH.read_text(encoding="utf-8")

        self.assertIn("VK_MEMORY_PROPERTY_PROTECTED_BIT", common_h)
        self.assertIn("VK_MEMORY_PROPERTY_DEVICE_COHERENT_BIT_AMD", common_h)
        self.assertIn("uint16_t FloatToHalf(float f)", common_h)
        self.assertIn("ModelPreset(int preset)", common_h)

        # Consumers include vk_fsr4_common.h and do not duplicate local helpers
        self.assertIn("vk_fsr4_common.h", vk_fsr4)
        self.assertIn("Fsr4Common::ModelPreset", vk_fsr4)
        self.assertNotIn("FfxFsr4ModelPreset ModelPreset(", vk_fsr4)

        self.assertIn("vk_fsr4_common.h", fsr411)
        self.assertIn("Fsr4Common::FloatToHalf", fsr411)
        self.assertIn("Fsr4Common::MemoryType", fsr411)
        self.assertNotIn("uint16_t FloatToHalf(", fsr411)

        self.assertIn("vk_fsr4_common.h", bench)
        self.assertIn("Fsr4Common::FloatToHalf", bench)
        self.assertIn("Fsr4Common::MemoryType", bench)
        self.assertIn("Fsr4Common::ModelPreset", bench)
        self.assertNotIn("uint16_t Half(", bench)
        self.assertNotIn("FfxFsr4ModelPreset ModelPreset(", bench)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_float_to_half_and_memory_type_cpp23(self):
        code = r"""
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include "video_core/renderer_vulkan/vk_fsr4_common.h"

int main() {
    using Fsr4Common::FloatToHalf;
    using Fsr4Common::MemoryType;

    // Zero, normals, round-to-nearest-even ties
    assert(FloatToHalf(0.0f) == 0x0000u);
    assert(FloatToHalf(-0.0f) == 0x8000u);
    assert(FloatToHalf(1.0f) == 0x3c00u);
    assert(FloatToHalf(1.0f + std::ldexp(1.0f, -11)) == 0x3c00u);
    assert(FloatToHalf(1.0f + std::ldexp(1.0f, -10) + std::ldexp(1.0f, -11)) == 0x3c02u);

    // Subnormals & overflow
    assert(FloatToHalf(std::ldexp(1.0f, -24)) == 0x0001u);
    assert(FloatToHalf(std::ldexp(1.0f, -25)) == 0x0000u);
    assert(FloatToHalf(1023.5f * std::ldexp(1.0f, -24)) == 0x0400u);
    assert(FloatToHalf(65504.0f) == 0x7bffu);
    assert(FloatToHalf(65520.0f) == 0x7c00u);
    assert(FloatToHalf(-65520.0f) == 0xfc00u);

    // Inf & NaN
    assert(FloatToHalf(std::numeric_limits<float>::infinity()) == 0x7c00u);
    assert(FloatToHalf(-std::numeric_limits<float>::infinity()) == 0xfc00u);
    uint32_t snan_bits = 0x7f800001u;
    float snan = 0.0f;
    std::memcpy(&snan, &snan_bits, sizeof(snan));
    const uint16_t hnan = FloatToHalf(snan);
    assert((hnan & 0x7c00u) == 0x7c00u && (hnan & 0x03ffu) != 0u);

    // MemoryType rejects protected and AMD device-coherent unless requested
    VkPhysicalDeviceMemoryProperties mem{};
    mem.memoryTypeCount = 3;
    mem.memoryTypes[0].propertyFlags = VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT | VK_MEMORY_PROPERTY_PROTECTED_BIT;
    mem.memoryTypes[1].propertyFlags = VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT | VK_MEMORY_PROPERTY_DEVICE_COHERENT_BIT_AMD;
    mem.memoryTypes[2].propertyFlags = VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT;
    assert(MemoryType(mem, 0b111u, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) == 2u);
    assert(MemoryType(mem, 0b011u, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) == UINT32_MAX);
    assert(MemoryType(mem, 0b111u, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT | VK_MEMORY_PROPERTY_PROTECTED_BIT) == 0u);
    assert(MemoryType(mem, 0b111u, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT | VK_MEMORY_PROPERTY_DEVICE_COHERENT_BIT_AMD) == 1u);
    // Out-of-range memoryTypeCount clamped to VK_MAX_MEMORY_TYPES without UB
    mem.memoryTypeCount = VK_MAX_MEMORY_TYPES + 10u;
    assert(MemoryType(mem, 0u, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) == UINT32_MAX);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "test_fsr4.cpp"
            exe = Path(tmp) / "test_fsr4"
            src.write_text(code, encoding="utf-8")
            comp = subprocess.run(
                ["g++", "-std=c++23", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
                 f"-I{ROOT / 'gpu' / 'shadps4'}", str(src), "-o", str(exe)],
                capture_output=True, text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
