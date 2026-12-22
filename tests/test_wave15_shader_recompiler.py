# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 15 Track 2 shader recompiler fixes (#757, #754, #747, #739).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies resource_patching_pass.cpp, emit_spirv_image.cpp, resource.h, info.h, flatten_extended_userdata_pass.cpp, format.cpp, spirv_emit_context.cpp, emit_spirv.cpp, and emit_spirv_context_get_set.cpp with both source-level checks and compiled C++20 behavioral harnesses.
# What to read next: gpu/shadps4/shader_recompiler/ir/passes/resource_patching_pass.cpp, gpu/shadps4/shader_recompiler/ir/passes/flatten_extended_userdata_pass.cpp, gpu/shadps4/shader_recompiler/frontend/format.cpp, and gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp.
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECOMPILER_DIR = ROOT / "gpu" / "shadps4" / "shader_recompiler"
FRONTEND_DIR = RECOMPILER_DIR / "frontend"
PASSES_DIR = RECOMPILER_DIR / "ir" / "passes"
SPIRV_DIR = RECOMPILER_DIR / "backend" / "spirv"


def extract_function_body(source: str, signature: str) -> str:
    start = source.index(signature)
    brace_start = source.index("{", start)
    depth = 0
    for idx in range(brace_start, len(source)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace_start : idx + 1]
    raise AssertionError(f"Unmatched braces for {signature}")


def compile_and_run_cpp20(
    test_case: unittest.TestCase,
    code: str,
    name: str,
    extra_sources=None,
    extra_flags=None,
    extra_files=None,
):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = ["-std=c++20", "-Wall", "-Wextra", "-Werror", "-pthread"]
    if extra_flags:
        flags.extend(extra_flags)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if extra_files:
            for rel, content in extra_files.items():
                target = tmp_dir / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        cpp_path = tmp_dir / f"{name}.cpp"
        bin_path = tmp_dir / name
        cpp_path.write_text(code, encoding="utf-8")
        cmd = ["g++", f"-I{tmp_dir}", *flags, str(cpp_path)]
        if extra_sources:
            cmd.extend(str(s) for s in extra_sources)
        cmd.extend(["-o", str(bin_path)])
        compile_res = subprocess.run(cmd, capture_output=True, text=True)
        test_case.assertEqual(
            compile_res.returncode,
            0,
            f"C++20 compile failed for {name}:\nstdout={compile_res.stdout}\nstderr={compile_res.stderr}",
        )
        run_res = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=15)
        test_case.assertEqual(
            run_res.returncode,
            0,
            f"C++20 test binary failed for {name} (rc={run_res.returncode}):\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
        )


class TestUpstreamSpdxHeadersPreserved(unittest.TestCase):
    def test_modified_upstream_files_keep_gpl2_or_later(self):
        modified_files = [
            PASSES_DIR / "resource_patching_pass.cpp",
            SPIRV_DIR / "emit_spirv_image.cpp",
            RECOMPILER_DIR / "resource.h",
            RECOMPILER_DIR / "info.h",
            PASSES_DIR / "flatten_extended_userdata_pass.cpp",
            FRONTEND_DIR / "format.cpp",
            SPIRV_DIR / "spirv_emit_context.cpp",
            SPIRV_DIR / "emit_spirv.cpp",
            SPIRV_DIR / "emit_spirv_context_get_set.cpp",
        ]
        for path in modified_files:
            with self.subTest(file=str(path.relative_to(ROOT))):
                head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
                self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", head)


class TestResourcePatchingPass757(unittest.TestCase):
    def setUp(self):
        self.patch_src = (PASSES_DIR / "resource_patching_pass.cpp").read_text(encoding="utf-8")
        self.emit_img_src = (SPIRV_DIR / "emit_spirv_image.cpp").read_text(encoding="utf-8")
        self.resource_h = (RECOMPILER_DIR / "resource.h").read_text(encoding="utf-8")
        self.info_h = (RECOMPILER_DIR / "info.h").read_text(encoding="utf-8")

    def test_mixed_write_and_image_load_mip_handling(self):
        patch_sharp = extract_function_body(
            self.patch_src,
            "void PatchImageSharp(const ResourceDiscovery& resource, Info& info, Descriptors& descriptors,",
        )
        self.assertIn("is_lod_read", patch_sharp)
        self.assertIn("!profile.supports_image_load_store_lod", patch_sharp)
        self.assertIn("descriptors.Add(image_res, is_lod_read)", patch_sharp)

        emit_read = extract_function_body(
            self.emit_img_src,
            "Id EmitImageRead(EmitContext& ctx, IR::Inst* inst, u32 handle, Id coords, Id lod, Id ms)",
        )
        self.assertNotIn('UNREACHABLE_MSG("Unsupported ImageRead with Lod")', emit_read)
        self.assertIn("MipStorageFallbackMode::DynamicIndex", emit_read)
        self.assertIn("ctx.OpAccessChain(single_image_ptr_type, image_ptr, std::array{lod})", emit_read)

    def test_fmask_and_sampler_unknown_location_and_immediate_guards(self):
        patch_sharp = extract_function_body(
            self.patch_src,
            "void PatchImageSharp(const ResourceDiscovery& resource, Info& info, Descriptors& descriptors,",
        )
        self.assertIn("(dw0.IsEmpty() || dw0.IsImmediate())", patch_sharp)
        self.assertIn("SharpLocationFromSource(dw0.Inst())", patch_sharp)
        self.assertNotIn("SharpLocationFromSource(resource.sharps[0].dwords[0].Inst())", patch_sharp)
        self.assertIn("lod_prod.IsEmpty() || lod_prod.IsImmediate()", patch_sharp)

        self.assertIn("post_op_tsharp_dw3_off != UNKNOWN_LOCATION", self.resource_h)
        self.assertIn("post_op_tsharp_dw3_off < flat_ud.size()", self.resource_h)
        self.assertIn("sharp_idx == UNKNOWN_LOCATION", self.resource_h)
        self.assertIn("sharp_idx > flat_ud.size() - image_dwords", self.resource_h)
        self.assertIn("sharp_idx == UNKNOWN_LOCATION", self.info_h)
        self.assertIn("sharp_idx > flat.size() - num_dwords", self.info_h)

    def test_color1d_array_slice_not_scaled(self):
        sample_args = extract_function_body(
            self.patch_src,
            "void PatchImageSampleArgs(IR::Inst& inst, Info& info, const ImageResource& image_res,",
        )
        self.assertRegex(
            sample_args,
            r"case\s+AmdGpu::ImageType::Color1DArray:[^\n]*\n\s*addr_reg\s*=\s*addr_reg\s*\+\s*2;\s*\n\s*return\s+ir\.CompositeConstruct\(get_coord\(addr_reg\s*-\s*2,\s*0\),\s*get_addr_reg\(addr_reg\s*-\s*1\)\);",
        )

    def test_force_degamma_receives_converted_value(self):
        sample_args = extract_function_body(
            self.patch_src,
            "void PatchImageSampleArgs(IR::Inst& inst, Info& info, const ImageResource& image_res,",
        )
        self.assertIn("converted = ApplyForceDegamma(ir, converted);", sample_args)
        self.assertNotIn("converted = ApplyForceDegamma(ir, texel);", sample_args)

    def test_cpp20_fmask_and_sampler_get_sharp_bounds(self):
        code = r"""
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <span>
#include <vector>

using u8 = std::uint8_t;
using u16 = std::uint16_t;
using u32 = std::uint32_t;
using SharpLocation = u16;
constexpr SharpLocation UNKNOWN_LOCATION = std::numeric_limits<u16>::max();

struct MockImage {
    std::array<u32, 8> raw{};
    bool operator==(const MockImage&) const = default;
};

struct MockSampler {
    u32 max_aniso = 4;
};

struct MockInfo {
    std::vector<u32> flat;
    std::span<const u32> FlatUserData() const noexcept { return flat; }

    template <typename T>
    T ReadUdSharp(u32 sharp_idx) const noexcept {
        const auto f = FlatUserData();
        constexpr std::size_t num_dwords = sizeof(T) / sizeof(u32);
        if (sharp_idx == UNKNOWN_LOCATION || f.size() < num_dwords ||
            sharp_idx > f.size() - num_dwords) {
            return T{};
        }
        T data{};
        std::memcpy(static_cast<void*>(&data), &f[sharp_idx], sizeof(T));
        return data;
    }
};

struct MockFMaskResource {
    SharpLocation sharp_idx = UNKNOWN_LOCATION;
    MockImage GetSharp(const MockInfo& info) const noexcept {
        const auto flat_ud = info.FlatUserData();
        constexpr std::size_t image_dwords = sizeof(MockImage) / sizeof(u32);
        if (sharp_idx == UNKNOWN_LOCATION || flat_ud.size() < image_dwords ||
            sharp_idx > flat_ud.size() - image_dwords) {
            return MockImage{};
        }
        return info.ReadUdSharp<MockImage>(sharp_idx);
    }
};

struct MockSamplerResource {
    bool disable_aniso_if_single_lod = true;
    SharpLocation post_op_tsharp_dw3_off = UNKNOWN_LOCATION;

    MockSampler GetSharp(const MockInfo& info) const noexcept {
        MockSampler sampler{};
        if (disable_aniso_if_single_lod) {
            const auto flat_ud = info.FlatUserData();
            if (post_op_tsharp_dw3_off != UNKNOWN_LOCATION &&
                post_op_tsharp_dw3_off < flat_ud.size()) {
                const u32 tsharp_dw3 = flat_ud[post_op_tsharp_dw3_off];
                if (((tsharp_dw3 >> 12) & 0xff) == 0) {
                    sampler.max_aniso = 1;
                }
            }
        }
        return sampler;
    }
};

int main() {
    MockInfo info;
    info.flat.resize(12, 0u);
    for (u32 i = 0; i < 8; ++i) {
        info.flat[2 + i] = 0x100u + i;
    }
    info.flat[11] = 0u; // single LOD (bits [19:12] == 0)

    // FMask: UNKNOWN_LOCATION -> default zero image, no OOB
    MockFMaskResource fmask_unknown{UNKNOWN_LOCATION};
    assert((fmask_unknown.GetSharp(info) == MockImage{}));

    // FMask: partial OOB at end (idx 5 + 8 = 13 > 12) -> default zero image
    MockFMaskResource fmask_partial_oob{5};
    assert((fmask_partial_oob.GetSharp(info) == MockImage{}));

    // FMask: valid in-bounds (idx 2..9) -> reads exact dwords
    MockFMaskResource fmask_valid{2};
    MockImage got = fmask_valid.GetSharp(info);
    assert(got.raw[0] == 0x100u && got.raw[7] == 0x107u);

    // FMask: flat buffer smaller than 8 dwords -> no unsigned underflow
    MockInfo tiny_info;
    tiny_info.flat = {1u, 2u, 3u};
    MockFMaskResource fmask_zero{0};
    assert((fmask_zero.GetSharp(tiny_info) == MockImage{}));

    // Sampler: UNKNOWN_LOCATION skips DisableAnisoIfSingleLod
    MockSamplerResource samp_unknown{true, UNKNOWN_LOCATION};
    assert(samp_unknown.GetSharp(info).max_aniso == 4u);

    // Sampler: OOB skips DisableAnisoIfSingleLod
    MockSamplerResource samp_oob{true, 12};
    assert(samp_oob.GetSharp(info).max_aniso == 4u);

    // Sampler: valid single-LOD dword disables aniso to 1
    MockSamplerResource samp_single_lod{true, 11};
    assert(samp_single_lod.GetSharp(info).max_aniso == 1u);

    // Sampler: valid multi-LOD dword preserves aniso
    info.flat[11] = 3u << 12;
    assert(samp_single_lod.GetSharp(info).max_aniso == 4u);
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_757_fmask_sampler_bounds")

    def test_cpp20_mixed_write_and_lod_read_descriptor_partition_and_emit(self):
        code = r"""
#include <array>
#include <cassert>
#include <cstdint>
#include <vector>

using u32 = std::uint32_t;

enum class MipStorageFallbackMode { None, DynamicIndex, ConstantIndex };

struct ImageDesc {
    u32 sharp_id{};
    bool is_written{};
    bool is_atomic{};
    MipStorageFallbackMode mip_fallback_mode{MipStorageFallbackMode::None};
};

struct Descriptors {
    std::vector<ImageDesc> images;
    std::array<bool, 64> has_lod_read{};

    u32 Add(const ImageDesc& desc, bool is_lod_read) {
        u32 index = static_cast<u32>(images.size());
        for (u32 i = 0; i < images.size(); ++i) {
            const auto& existing = images[i];
            if (desc.sharp_id == existing.sharp_id &&
                desc.mip_fallback_mode == existing.mip_fallback_mode &&
                !(is_lod_read && existing.is_written) &&
                !(desc.is_written && has_lod_read[i])) {
                index = i;
                break;
            }
        }
        if (index == images.size()) {
            images.push_back(desc);
        }
        images[index].is_written |= desc.is_written;
        images[index].is_atomic |= desc.is_atomic;
        has_lod_read[index] |= is_lod_read;
        return index;
    }
};

enum class EmitKind { ImageFetchLod, ImageReadLodNative, ImageReadDynamicAccessChain, ImageReadPlain, Abort };

EmitKind SimulateEmitImageRead(const ImageDesc& tex, bool supports_lod, bool has_lod) {
    if (!tex.is_written) {
        return EmitKind::ImageFetchLod;
    }
    if (supports_lod) {
        return EmitKind::ImageReadLodNative;
    }
    if (has_lod) {
        if (tex.mip_fallback_mode != MipStorageFallbackMode::DynamicIndex) {
            return EmitKind::Abort;
        }
        return EmitKind::ImageReadDynamicAccessChain;
    }
    return EmitKind::ImageReadPlain;
}

int main() {
    // Order 1: non-mip ImageWrite then IMAGE_LOAD_MIP on !supports_image_load_store_lod
    {
        Descriptors d;
        const u32 b_write = d.Add(ImageDesc{42, true, false, MipStorageFallbackMode::None}, false);
        const u32 b_lod_read = d.Add(ImageDesc{42, false, false, MipStorageFallbackMode::None}, true);
        const u32 b_lod_read2 = d.Add(ImageDesc{42, false, false, MipStorageFallbackMode::None}, true);
        assert(b_write != b_lod_read);
        assert(b_lod_read == b_lod_read2);
        assert(d.images[b_write].is_written);
        assert(!d.images[b_lod_read].is_written);
    }

    // Order 2: IMAGE_LOAD_MIP then non-mip ImageAtomic on !supports_image_load_store_lod
    {
        Descriptors d;
        const u32 b_lod_read = d.Add(ImageDesc{7, false, false, MipStorageFallbackMode::None}, true);
        const u32 b_atomic = d.Add(ImageDesc{7, true, true, MipStorageFallbackMode::None}, false);
        assert(b_lod_read != b_atomic);
        assert(!d.images[b_lod_read].is_written);
        assert(d.images[b_atomic].is_written && d.images[b_atomic].is_atomic);
    }

    // Order 3: supports_image_load_store_lod == true -> is_lod_read == false -> still merges
    {
        Descriptors d;
        const u32 b_write = d.Add(ImageDesc{9, true, false, MipStorageFallbackMode::None}, false);
        const u32 b_lod_read = d.Add(ImageDesc{9, false, false, MipStorageFallbackMode::None}, false);
        assert(b_write == b_lod_read);
        assert(d.images[b_write].is_written);
    }
    // Order 4: plain ImageRead -> ImageWrite -> IMAGE_LOAD_MIP on !supports_image_load_store_lod
    {
        Descriptors d;
        const u32 b_read = d.Add(ImageDesc{11, false, false, MipStorageFallbackMode::None}, false);
        const u32 b_write = d.Add(ImageDesc{11, true, false, MipStorageFallbackMode::None}, false);
        const u32 b_lod = d.Add(ImageDesc{11, false, false, MipStorageFallbackMode::None}, true);
        assert(b_read == b_write);
        assert(b_lod != b_write);
        assert(d.images[b_write].is_written);
        assert(!d.images[b_lod].is_written);
    }

    // Order 5: plain ImageRead -> IMAGE_LOAD_MIP -> ImageWrite on !supports_image_load_store_lod
    {
        Descriptors d;
        const u32 b_read = d.Add(ImageDesc{12, false, false, MipStorageFallbackMode::None}, false);
        const u32 b_lod = d.Add(ImageDesc{12, false, false, MipStorageFallbackMode::None}, true);
        const u32 b_write = d.Add(ImageDesc{12, true, false, MipStorageFallbackMode::None}, false);
        assert(b_read == b_lod);
        assert(b_write != b_lod);
        assert(!d.images[b_lod].is_written);
        assert(d.images[b_write].is_written);
    }

    // Verify EmitImageRead does not abort for separated descriptor or DynamicIndex fallback
    ImageDesc sampled{42, false, false, MipStorageFallbackMode::None};
    assert(SimulateEmitImageRead(sampled, false, true) == EmitKind::ImageFetchLod);
    ImageDesc dyn_storage{42, true, false, MipStorageFallbackMode::DynamicIndex};
    assert(SimulateEmitImageRead(dyn_storage, false, true) == EmitKind::ImageReadDynamicAccessChain);
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_757_mixed_lod_read")


class TestFlattenExtendedUserdata754(unittest.TestCase):
    def setUp(self):
        self.src = (PASSES_DIR / "flatten_extended_userdata_pass.cpp").read_text(encoding="utf-8")

    def test_shift_left_logical_does_not_clobber_shift_count(self):
        body = extract_function_body(
            self.src,
            "static bool EmitComputeOffsetShiftLeftLogical32(Xbyak::CodeGenerator& c, Xbyak::Reg32 reg,",
        )
        self.assertNotIn("c.shl(reg, inst->Arg(0).U32());", body)
        self.assertRegex(
            body,
            r"if\s*\(inst->Arg\(0\)\.IsImmediate\(\)\)\s*\{\s*"
            r"ABORT_ON_FAILURE\(ComputeOffset\(c,\s*reg,\s*pass_info,\s*inst->Arg\(1\)\)\);\s*"
            r"c\.mov\(ecx,\s*reg\);\s*"
            r"c\.mov\(reg,\s*inst->Arg\(0\)\.U32\(\)\);\s*"
            r"c\.shl\(reg,\s*cl\);\s*\}",
        )

    def test_cpp20_shift_left_logical_imm_dynamic(self):
        code = r"""
#include <cassert>
#include <cstdint>
#include <initializer_list>

using u32 = std::uint32_t;

// Models fixed EmitComputeOffsetShiftLeftLogical32(imm, dynamic) register sequence:
//   reg = ComputeOffset(arg1)
//   ecx = reg
//   reg = imm
//   reg <<= (ecx & 31)
static u32 EvalFixedShlImmDyn(u32 imm, u32 dyn_shift) {
    u32 reg = dyn_shift;
    u32 ecx = reg;
    reg = imm;
    reg = reg << (ecx & 31u);
    return reg;
}

// Models old buggy sequence with stray `reg <<= (imm & 31)` before `ecx = reg`:
static u32 EvalBuggyShlImmDyn(u32 imm, u32 dyn_shift) {
    u32 reg = dyn_shift;
    reg = reg << (imm & 31u);
    u32 ecx = reg;
    reg = imm;
    reg = reg << (ecx & 31u);
    return reg;
}

int main() {
    for (u32 imm : {1u, 3u, 5u, 7u, 16u}) {
        for (u32 shift = 0; shift < 32; ++shift) {
            const u32 expected = imm << (shift & 31u);
            assert(EvalFixedShlImmDyn(imm, shift) == expected);
        }
    }
    // Sanity-check that the old sequence indeed produced wrong results (e.g. 1 << 3 = 8, buggy gave 1 << 6 = 64)
    assert(EvalFixedShlImmDyn(1u, 3u) == 8u);
    assert(EvalBuggyShlImmDyn(1u, 3u) == 64u);
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_754_shl_imm_dyn")


class TestFrontendFormatVop2AndBounds747(unittest.TestCase):
    def setUp(self):
        self.format_src = (FRONTEND_DIR / "format.cpp").read_text(encoding="utf-8")

    def test_vop2_table_size_and_ldexp_f16_entry(self):
        self.assertIn("constexpr std::array<InstFormat, 60> InstructionFormatVOP2 = {{", self.format_src)
        self.assertIn("// 59 = V_LDEXP_F16", self.format_src)
        self.assertIn(
            "static_assert(InstructionFormatVOP2.size() == static_cast<std::size_t>(OpcodeVOP2::OP_RANGE_VOP2));",
            self.format_src,
        )
        fn = extract_function_body(
            self.format_src, "InstFormat InstructionFormat(InstEncoding encoding, uint32_t opcode)"
        )
        self.assertIn("opcode < table.size() ? table[opcode] : InstFormat{}", fn)

    def test_cpp20_compile_real_format_cpp_and_verify_vop2_and_oob_bounds(self):
        stub_assert = r"""
#pragma once
#include <cstdlib>
#define UNREACHABLE() std::abort()
"""
        stub_decode = r"""
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include "shader_recompiler/frontend/opcodes.h"

namespace Shader::Gcn {
struct InstFormat {
    InstClass inst_class = InstClass::Undefined;
    InstCategory inst_category = InstCategory::Undefined;
    u32 src_count = 0;
    u32 dst_count = 0;
    ScalarType src_type = ScalarType::Undefined;
    ScalarType dst_type = ScalarType::Undefined;
};

InstFormat InstructionFormat(InstEncoding encoding, uint32_t opcode);
} // namespace Shader::Gcn
"""
        driver = r"""
#include <cassert>
#include "shader_recompiler/frontend/decode.h"

int main() {
    using namespace Shader::Gcn;

    // 1. VOP2 V_LDEXP_F16 (opcode 59) matches VOP3 V_LDEXP_F16 (opcode 315)
    const InstFormat vop2_ldexp =
        InstructionFormat(InstEncoding::VOP2, static_cast<uint32_t>(OpcodeVOP2::V_LDEXP_F16));
    const InstFormat vop3_ldexp =
        InstructionFormat(InstEncoding::VOP3, static_cast<uint32_t>(OpcodeVOP3::V_LDEXP_F16));
    assert(vop2_ldexp.inst_class == InstClass::VectorFpArith16);
    assert(vop2_ldexp.inst_category == InstCategory::VectorALU);
    assert(vop2_ldexp.src_count == 2 && vop2_ldexp.dst_count == 1);
    assert(vop2_ldexp.src_type == ScalarType::Float16 && vop2_ldexp.dst_type == ScalarType::Float16);
    assert(vop2_ldexp.inst_class == vop3_ldexp.inst_class);
    assert(vop2_ldexp.inst_category == vop3_ldexp.inst_category);
    assert(vop2_ldexp.src_count == vop3_ldexp.src_count);
    assert(vop2_ldexp.dst_count == vop3_ldexp.dst_count);
    assert(vop2_ldexp.src_type == vop3_ldexp.src_type);
    assert(vop2_ldexp.dst_type == vop3_ldexp.dst_type);

    // 2. OOB opcode checks across all encodings return safe default InstFormat{}
    const InstEncoding all_encodings[] = {
        InstEncoding::SOP1, InstEncoding::SOPP, InstEncoding::SOPC, InstEncoding::VOP1,
        InstEncoding::VOPC, InstEncoding::VOP3, InstEncoding::VOP3P, InstEncoding::EXP,
        InstEncoding::VINTRP, InstEncoding::DS, InstEncoding::MUBUF, InstEncoding::MTBUF,
        InstEncoding::MIMG, InstEncoding::SMRD, InstEncoding::SOPK, InstEncoding::SOP2,
        InstEncoding::VOP2,
    };
    for (const auto enc : all_encodings) {
        const InstFormat oob = InstructionFormat(enc, 9999u);
        assert(oob.inst_class == InstClass::Undefined);
        assert(oob.inst_category == InstCategory::Undefined);
        assert(oob.src_count == 0 && oob.dst_count == 0);
        assert(oob.src_type == ScalarType::Undefined && oob.dst_type == ScalarType::Undefined);
    }
    // Exact boundary OOB for VOP2 (opcode == 60 == OP_RANGE_VOP2)
    const InstFormat vop2_oob =
        InstructionFormat(InstEncoding::VOP2, static_cast<uint32_t>(OpcodeVOP2::OP_RANGE_VOP2));
    assert(vop2_oob.inst_class == InstClass::Undefined);
    return 0;
}
"""
        # Provide common/types.h shim for opcodes.h
        stub_types = r"""
#pragma once
#include <cstdint>
using u8 = std::uint8_t;
using u16 = std::uint16_t;
using u32 = std::uint32_t;
using u64 = std::uint64_t;
using s8 = std::int8_t;
using s16 = std::int16_t;
using s32 = std::int32_t;
using s64 = std::int64_t;
"""
        compile_and_run_cpp20(
            self,
            driver,
            "test_747_format_real",
            extra_sources=[FRONTEND_DIR / "format.cpp"],
            extra_flags=[f"-I{ROOT / 'gpu' / 'shadps4'}"],
            extra_files={
                "common/assert.h": stub_assert,
                "magic_enum/magic_enum.hpp": "#pragma once\nnamespace magic_enum::customize { template <typename E> struct enum_range {}; }\n",
                "common/types.h": stub_types,
                "shader_recompiler/frontend/decode.h": stub_decode,
            },
        )


class TestSpirvEmitContext739(unittest.TestCase):
    def setUp(self):
        self.ctx_src = (SPIRV_DIR / "spirv_emit_context.cpp").read_text(encoding="utf-8")
        self.emit_src = (SPIRV_DIR / "emit_spirv.cpp").read_text(encoding="utf-8")
        self.get_set_src = (SPIRV_DIR / "emit_spirv_context_get_set.cpp").read_text(encoding="utf-8")

    def test_define_inputs_shares_bary_coord_nopersp_and_defines_sample_id(self):
        define_inputs = extract_function_body(self.ctx_src, "void EmitContext::DefineInputs()")
        self.assertNotIn("bary_coord_nopersp_sample = DefineVariable(\n                    F32[3], spv::BuiltIn::BaryCoordNoPerspKHR", define_inputs)
        self.assertNotIn("// Decorate(bary_coord_nopersp_sample, spv::Decoration::Sample);", define_inputs)
        self.assertIn("!ValidId(bary_coord_nopersp)", define_inputs)
        # Ensure BaryCoordNoPerspSample branch defines sample_index if not already valid
        nopersp_sample_idx = define_inputs.index("IR::Attribute::BaryCoordNoPerspSample")
        nopersp_sample_slice = define_inputs[nopersp_sample_idx : nopersp_sample_idx + 900]
        self.assertIn("spv::BuiltIn::BaryCoordNoPerspKHR", nopersp_sample_slice)
        self.assertIn("spv::BuiltIn::SampleId", nopersp_sample_slice)
        self.assertIn("Decorate(sample_index, spv::Decoration::Flat);", nopersp_sample_slice)
        # Ensure BaryCoordSmoothSample also defines sample_index even when bary_coord is already valid
        smooth_sample_idx = define_inputs.index("IR::Attribute::BaryCoordSmoothSample")
        smooth_sample_slice = define_inputs[smooth_sample_idx : nopersp_sample_idx]
        self.assertNotIn(
            "else if (profile.supports_fragment_shader_barycentric && !ValidId(bary_coord))",
            smooth_sample_slice,
        )
        self.assertIn("if (!ValidId(bary_coord))", smooth_sample_slice)
        self.assertIn("if (!ValidId(sample_index))", smooth_sample_slice)

    def test_setup_capabilities_requests_sample_rate_shading_for_nopersp_sample(self):
        setup_caps = extract_function_body(
            self.emit_src,
            "void SetupCapabilities(const Info& info, const Profile& profile, const RuntimeInfo& runtime_info,",
        )
        self.assertIn("info.loads.GetAny(IR::Attribute::BaryCoordNoPerspSample)", setup_caps)
        self.assertIn("spv::Capability::SampleRateShading", setup_caps)

    def test_emit_get_attribute_uses_interpolate_at_sample_for_nopersp_sample(self):
        emit_get = extract_function_body(
            self.get_set_src,
            "Id EmitGetAttribute(EmitContext& ctx, IR::Attribute attr, u32 comp, u32 index)",
        )
        idx = emit_get.index("case IR::Attribute::BaryCoordNoPerspSample:")
        snippet = emit_get[idx : idx + 700]
        self.assertIn("ctx.OpInterpolateAtSample(ctx.F32[3], ctx.bary_coord_nopersp", snippet)
        self.assertIn("ctx.OpLoad(ctx.U32[1], ctx.sample_index)", snippet)

    def test_define_outputs_does_not_overwrite_output_params_with_clip_distances(self):
        define_outputs = extract_function_body(self.ctx_src, "void EmitContext::DefineOutputs()")
        self.assertNotIn("output_params[num_attrs]", define_outputs)
        self.assertIn("clip_distances = Id{DefineOutput(F32[MaxEmulatedClipDistances], 0)};", define_outputs)

    def test_cpp20_define_outputs_sparse_and_full_32_params_with_clip_emulation(self):
        code = r"""
#include <array>
#include <cassert>
#include <cstdint>

using u32 = std::uint32_t;
constexpr u32 NumParams = 32;

struct AttrInfo {
    u32 id = 0;
    u32 num_components = 0;
};

struct VertexOutputSim {
    std::array<AttrInfo, NumParams> output_params{};
    u32 clip_distances = 0;
    u32 next_id = 1;

    void DefineOutputs(const std::array<bool, NumParams>& stores_param, bool needs_clip_emulation) {
        for (u32 i = 0; i < NumParams; ++i) {
            if (!stores_param[i]) {
                continue;
            }
            const u32 id = next_id++;
            output_params[i] = AttrInfo{id, 4};
        }
        if (needs_clip_emulation) {
            clip_distances = next_id++;
        }
    }
};

int main() {
    // 1. Sparse export: only Param1 and Param5 + clip distance emulation
    {
        VertexOutputSim sim;
        std::array<bool, NumParams> stores{};
        stores[1] = true;
        stores[5] = true;
        sim.DefineOutputs(stores, true);
        assert(sim.output_params[1].id == 1 && sim.output_params[1].num_components == 4);
        assert(sim.output_params[5].id == 2 && sim.output_params[5].num_components == 4);
        assert(sim.output_params[2].id == 0); // Must not be overwritten by clip_distances
        assert(sim.clip_distances == 3);
    }

    // 2. Full 32-param export: Param0..Param31 + clip distance emulation (no OOB write)
    {
        VertexOutputSim sim;
        std::array<bool, NumParams> stores{};
        stores.fill(true);
        sim.DefineOutputs(stores, true);
        for (u32 i = 0; i < NumParams; ++i) {
            assert(sim.output_params[i].id == i + 1);
            assert(sim.output_params[i].num_components == 4);
        }
        assert(sim.clip_distances == 33);
    }
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_739_define_outputs")

    def test_cpp20_bary_coord_nopersp_shared_and_interpolate_at_sample(self):
        code = r"""
#include <cassert>
#include <cstdint>
#include <vector>

using u32 = std::uint32_t;

enum class BuiltIn {
    BaryCoordKHR,
    BaryCoordNoPerspKHR,
    SampleId,
    BaryCoordSmoothAMD,
    BaryCoordSmoothSampleAMD,
    BaryCoordNoPerspAMD,
    BaryCoordNoPerspSampleAMD,
};

struct BarySim {
    bool supports_amd = false;
    bool supports_khr = true;
    u32 bary_coord = 0;
    u32 bary_coord_smooth = 0;
    u32 bary_coord_smooth_sample = 0;
    u32 bary_coord_nopersp = 0;
    u32 bary_coord_nopersp_sample = 0;
    u32 sample_index = 0;
    bool cap_sample_rate_shading = false;
    std::vector<BuiltIn> defined_builtins;
    u32 next_id = 1;

    u32 DefineVar(BuiltIn b) {
        defined_builtins.push_back(b);
        return next_id++;
    }

    void DefineInputs(bool load_sample_idx, bool load_smooth, bool load_smooth_sample,
                      bool load_nopersp, bool load_nopersp_sample) {
        if (load_sample_idx) {
            sample_index = DefineVar(BuiltIn::SampleId);
        }
        if (load_smooth) {
            if (supports_amd) {
                bary_coord_smooth = DefineVar(BuiltIn::BaryCoordSmoothAMD);
            } else if (supports_khr && bary_coord == 0) {
                bary_coord = DefineVar(BuiltIn::BaryCoordKHR);
            }
        }
        if (load_smooth_sample) {
            if (supports_amd) {
                bary_coord_smooth_sample = DefineVar(BuiltIn::BaryCoordSmoothSampleAMD);
            } else if (supports_khr) {
                if (bary_coord == 0) {
                    bary_coord = DefineVar(BuiltIn::BaryCoordKHR);
                }
                if (sample_index == 0) {
                    sample_index = DefineVar(BuiltIn::SampleId);
                }
            }
        }
        if (load_nopersp) {
            if (supports_amd) {
                bary_coord_nopersp = DefineVar(BuiltIn::BaryCoordNoPerspAMD);
            } else if (supports_khr && bary_coord_nopersp == 0) {
                bary_coord_nopersp = DefineVar(BuiltIn::BaryCoordNoPerspKHR);
            }
        }
        if (load_nopersp_sample) {
            if (supports_amd) {
                bary_coord_nopersp_sample = DefineVar(BuiltIn::BaryCoordNoPerspSampleAMD);
            } else if (supports_khr) {
                if (bary_coord_nopersp == 0) {
                    bary_coord_nopersp = DefineVar(BuiltIn::BaryCoordNoPerspKHR);
                }
                if (sample_index == 0) {
                    sample_index = DefineVar(BuiltIn::SampleId);
                }
            }
        }
        if (load_sample_idx ||
            (!supports_amd && supports_khr && (load_smooth_sample || load_nopersp_sample))) {
            cap_sample_rate_shading = true;
        }
    }

    u32 CountBuiltIn(BuiltIn b) const {
        u32 n = 0;
        for (auto x : defined_builtins) {
            if (x == b) ++n;
        }
        return n;
    }
};

int main() {
    // 1. Both BaryCoordNoPersp and BaryCoordNoPerspSample on KHR path
    {
        BarySim sim;
        sim.DefineInputs(false, false, false, true, true);
        assert(sim.CountBuiltIn(BuiltIn::BaryCoordNoPerspKHR) == 1);
        assert(sim.CountBuiltIn(BuiltIn::SampleId) == 1);
        assert(sim.bary_coord_nopersp != 0 && sim.sample_index != 0);
        assert(sim.cap_sample_rate_shading);
    }

    // 2. Only BaryCoordNoPerspSample on KHR path
    {
        BarySim sim;
        sim.DefineInputs(false, false, false, false, true);
        assert(sim.CountBuiltIn(BuiltIn::BaryCoordNoPerspKHR) == 1);
        assert(sim.CountBuiltIn(BuiltIn::SampleId) == 1);
        assert(sim.bary_coord_nopersp != 0 && sim.sample_index != 0);
        assert(sim.cap_sample_rate_shading);
    }

    // 3. Only BaryCoordNoPersp on KHR path (no SampleId / no SampleRateShading)
    {
        BarySim sim;
        sim.DefineInputs(false, false, false, true, false);
        assert(sim.CountBuiltIn(BuiltIn::BaryCoordNoPerspKHR) == 1);
        assert(sim.CountBuiltIn(BuiltIn::SampleId) == 0);
        assert(sim.bary_coord_nopersp != 0 && sim.sample_index == 0);
        assert(!sim.cap_sample_rate_shading);
    }

    // 4. Both BaryCoordSmooth and BaryCoordSmoothSample on KHR path (regression: sample_index must still be defined!)
    {
        BarySim sim;
        sim.DefineInputs(false, true, true, false, false);
        assert(sim.CountBuiltIn(BuiltIn::BaryCoordKHR) == 1);
        assert(sim.CountBuiltIn(BuiltIn::SampleId) == 1);
        assert(sim.bary_coord != 0 && sim.sample_index != 0);
        assert(sim.cap_sample_rate_shading);
    }

    // 5. SampleIndex + BaryCoordSmoothSample + BaryCoordNoPerspSample: SampleId defined ONCE
    {
        BarySim sim;
        sim.DefineInputs(true, true, true, true, true);
        assert(sim.CountBuiltIn(BuiltIn::BaryCoordKHR) == 1);
        assert(sim.CountBuiltIn(BuiltIn::BaryCoordNoPerspKHR) == 1);
        assert(sim.CountBuiltIn(BuiltIn::SampleId) == 1);
        assert(sim.cap_sample_rate_shading);
    }

    // 6. AMD explicit vertex parameter path: only NoPersp, only NoPerspSample, and both
    for (bool a : {false, true}) {
        for (bool b : {false, true}) {
            if (!a && !b) continue;
            BarySim sim;
            sim.supports_amd = true;
            sim.supports_khr = false;
            sim.DefineInputs(false, false, false, a, b);
            assert(sim.CountBuiltIn(BuiltIn::BaryCoordNoPerspAMD) == (a ? 1u : 0u));
            assert(sim.CountBuiltIn(BuiltIn::BaryCoordNoPerspSampleAMD) == (b ? 1u : 0u));
            assert(sim.CountBuiltIn(BuiltIn::SampleId) == 0);
            assert(!sim.cap_sample_rate_shading);
        }
    }
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_739_bary_nopersp")


if __name__ == "__main__":
    unittest.main()
