// Teaching guide — What it does: Verifies HwGeometryRuntimeInfo::operator== (#789) and StageSpecialization::operator== validity, symmetry, bitset, and binding-index checks (#790).
// How it fits: Called by gpu/CMakeLists.txt and build.sh; coordinates with shader_recompiler/runtime_info.h and shader_recompiler/specialization.h.
// What to read next: gpu/shadps4/shader_recompiler/runtime_info.h and gpu/shadps4/shader_recompiler/specialization.h.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal Contributors
// SPDX-License-Identifier: GPL-2.0-only

#include "shader_recompiler/runtime_info.h"
#include "shader_recompiler/specialization.h"

#include <cassert>
#include <cstdio>

namespace {

Shader::HwGeometryRuntimeInfo MakeGeometryInfo(u32 num_invocations) {
    Shader::HwGeometryRuntimeInfo gs{};
    gs.num_outputs = 2;
    gs.outputs[0] = {Shader::Output::PointSize, Shader::Output::None, Shader::Output::None,
                     Shader::Output::None};
    gs.num_invocations = num_invocations;
    gs.output_vertices = 3;
    gs.in_primitive = AmdGpu::PrimitiveType::TriangleList;
    gs.out_primitive = {
        AmdGpu::GsOutputPrimitiveType::TriangleStrip,
        AmdGpu::GsOutputPrimitiveType::PointList,
        AmdGpu::GsOutputPrimitiveType::PointList,
        AmdGpu::GsOutputPrimitiveType::PointList,
    };
    gs.vs_copy_hash = 0x123456789ABCDEF0ULL;
    return gs;
}

Shader::StageSpecialization MakeValidSpec(Shader::Info& info, u32 unified_start = 0) {
    Shader::StageSpecialization spec;
    spec.info = &info;
    spec.start.unified = unified_start;
    return spec;
}

Shader::BufferSpecialization MakeBufferSpec(u32 stride, bool is_formatted = false) {
    Shader::BufferSpecialization buf{};
    buf.stride = stride;
    buf.is_formatted = is_formatted ? 1u : 0u;
    return buf;
}

Shader::ImageSpecialization MakeImageSpec(AmdGpu::ImageType type, bool is_cube = false,
                                          bool is_srgb = false) {
    Shader::ImageSpecialization img{};
    img.type = type;
    img.is_cube = is_cube;
    img.is_srgb = is_srgb;
    return img;
}

void TestHwGeometryNumInvocations() {
    const auto gs0_a = MakeGeometryInfo(0);
    const auto gs0_b = MakeGeometryInfo(0);
    const auto gs1 = MakeGeometryInfo(1);
    const auto gs2_a = MakeGeometryInfo(2);
    const auto gs2_b = MakeGeometryInfo(2);
    const auto gs8 = MakeGeometryInfo(8);

    // Reflexivity and equality for zero and non-zero invocation counts.
    assert(gs0_a == gs0_a);
    assert(gs0_a == gs0_b);
    assert(gs0_b == gs0_a);
    assert(gs1 == gs1);
    assert(gs2_a == gs2_b);
    assert(gs2_b == gs2_a);

    // Distinct non-zero num_invocations must not compare equal (previously broken by `&&`).
    assert(!(gs1 == gs2_a));
    assert(!(gs2_a == gs1));
    assert(!(gs2_a == gs8));
    assert(!(gs8 == gs2_a));

    // Zero vs non-zero must not compare equal.
    assert(!(gs0_a == gs1));
    assert(!(gs1 == gs0_a));
}

void TestRuntimeInfoGeometryDispatch() {
    Shader::RuntimeInfo rt_a{};
    Shader::RuntimeInfo rt_b{};
    rt_a.Initialize(Shader::HwStage::Geometry, Shader::SwStage::Geometry);
    rt_b.Initialize(Shader::HwStage::Geometry, Shader::SwStage::Geometry);
    rt_a.hw.gs = MakeGeometryInfo(1);
    rt_b.hw.gs = MakeGeometryInfo(2);

    assert(rt_a == rt_a);
    assert(!(rt_a == rt_b));
    assert(!(rt_b == rt_a));

    rt_b.hw.gs.num_invocations = 1;
    assert(rt_a == rt_b);
    assert(rt_b == rt_a);
}

void TestStageSpecializationValidityAndSymmetry() {
    Shader::Info info{};
    const auto valid = MakeValidSpec(info, 0);
    const Shader::StageSpecialization invalid{};

    assert(valid.Valid());
    assert(!invalid.Valid());

    // Valid is reflexive; invalid must never match valid (in either operand order) or invalid.
    assert(valid == valid);
    assert(!(valid == invalid));
    assert(!(invalid == valid));
    assert((valid == invalid) == (invalid == valid));
    assert(!(invalid == invalid));
}

void TestStageSpecializationBitsetMismatchAliasing() {
    Shader::Info info{};

    // Buffer slot 0: active V# vs null V# must not alias, and comparison must be symmetric.
    {
        auto active = MakeValidSpec(info, 1);
        auto null_desc = MakeValidSpec(info, 1);
        active.buffers.push_back(MakeBufferSpec(16));
        active.bitset.set(0);
        null_desc.buffers.push_back(MakeBufferSpec(0));

        assert(!(active == null_desc));
        assert(!(null_desc == active));
        assert((active == null_desc) == (null_desc == active));
    }

    // Even when payload fields happen to be equal (default-initialized), differing bitset must fail.
    {
        auto active_zero = MakeValidSpec(info, 1);
        auto null_zero = MakeValidSpec(info, 1);
        active_zero.buffers.push_back(MakeBufferSpec(0));
        active_zero.bitset.set(0);
        null_zero.buffers.push_back(MakeBufferSpec(0));

        assert(!(active_zero == null_zero));
        assert(!(null_zero == active_zero));
    }

    // Image slot (bit index 1 after 1 buffer slot): active T# vs null T#.
    {
        auto active = MakeValidSpec(info, 2);
        auto null_desc = MakeValidSpec(info, 2);
        active.buffers.push_back(MakeBufferSpec(0));
        null_desc.buffers.push_back(MakeBufferSpec(0));
        active.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color3D, false, true));
        active.bitset.set(1);
        null_desc.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color2D));

        assert(!(active == null_desc));
        assert(!(null_desc == active));
    }

    // FMask slot (bit index 2 after 1 buffer + 1 image): active vs null bitset entry.
    {
        auto active = MakeValidSpec(info, 2);
        auto null_desc = MakeValidSpec(info, 2);
        active.buffers.push_back(MakeBufferSpec(0));
        null_desc.buffers.push_back(MakeBufferSpec(0));
        active.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color2D));
        null_desc.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color2D));
        active.fmasks.push_back(Shader::FMaskSpecialization{0, 0});
        null_desc.fmasks.push_back(Shader::FMaskSpecialization{0, 0});
        active.bitset.set(2);

        assert(!(active == null_desc));
        assert(!(null_desc == active));
    }
}

void TestStageSpecializationDescriptorsAndSizes() {
    Shader::Info info{};

    // Matching bitset with matching vs differing active buffer descriptors.
    {
        auto a = MakeValidSpec(info, 0);
        auto b = MakeValidSpec(info, 0);
        a.buffers.push_back(MakeBufferSpec(32));
        b.buffers.push_back(MakeBufferSpec(32));
        a.bitset.set(0);
        b.bitset.set(0);
        assert(a == b);
        assert(b == a);

        b.buffers[0].stride = 64;
        assert(!(a == b));
        assert(!(b == a));
    }

    // Differing vector sizes with matching empty bitsets must not compare equal or read OOB.
    {
        auto a = MakeValidSpec(info, 0);
        auto b = MakeValidSpec(info, 0);
        a.buffers.push_back(MakeBufferSpec(0));
        b.buffers.push_back(MakeBufferSpec(0));
        b.buffers.push_back(MakeBufferSpec(0));
        assert(!(a == b));
        assert(!(b == a));

        auto img_a = MakeValidSpec(info, 0);
        auto img_b = MakeValidSpec(info, 0);
        img_a.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color2D));
        assert(!(img_a == img_b));
        assert(!(img_b == img_a));

        auto smp_a = MakeValidSpec(info, 0);
        auto smp_b = MakeValidSpec(info, 0);
        smp_a.samplers.push_back(Shader::SamplerSpecialization{1, 0});
        assert(!(smp_a == smp_b));
        assert(!(smp_b == img_a));
    }

    // Sampler differences must be detected symmetrically.
    {
        auto a = MakeValidSpec(info, 0);
        auto b = MakeValidSpec(info, 0);
        a.samplers.push_back(Shader::SamplerSpecialization{1, 0});
        b.samplers.push_back(Shader::SamplerSpecialization{1, 0});
        assert(a == b);
        assert(b == a);

        b.samplers[0].force_degamma = 1;
        assert(!(a == b));
        assert(!(b == a));
    }
}

void TestStageSpecializationMultipleBindingsIndexing() {
    Shader::Info info{};

    // 3 buffers (bits 0..2) + 3 images (bits 3..5) with sparse active bindings:
    //   buf 0: null (bit 0 = 0)
    //   buf 1: active (bit 1 = 1)
    //   buf 2: null (bit 2 = 0)
    //   img 0: null (bit 3 = 0)
    //   img 1: active (bit 4 = 1)
    //   img 2: active (bit 5 = 1)
    auto make_multi = [&]() {
        auto s = MakeValidSpec(info, 4);
        s.buffers.push_back(MakeBufferSpec(0));
        s.buffers.push_back(MakeBufferSpec(48));
        s.buffers.push_back(MakeBufferSpec(0));
        s.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color2D));
        s.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color2D, true, false));
        s.images.push_back(MakeImageSpec(AmdGpu::ImageType::Color3D, false, true));
        s.bitset.set(1);
        s.bitset.set(4);
        s.bitset.set(5);
        return s;
    };

    const auto a = make_multi();
    auto b = make_multi();

    assert(a == a);
    assert(a == b);
    assert(b == a);

    // Mutate active buffer 1 (bit 1).
    b.buffers[1].stride = 96;
    assert(!(a == b));
    assert(!(b == a));
    b.buffers[1].stride = 48;
    assert(a == b);

    // Mutate active image 1 (bit 4) — catches off-by-one binding++ skips across null slots.
    b.images[1].is_cube = false;
    assert(!(a == b));
    assert(!(b == a));
    b.images[1].is_cube = true;
    assert(a == b);

    // Mutate active image 2 (bit 5).
    b.images[2].is_srgb = false;
    assert(!(a == b));
    assert(!(b == a));
    b.images[2].is_srgb = true;
    assert(a == b);

    // Inactive null slots (bit 0 and bit 3) are ignored when both sides have those bits unset.
    b.buffers[0].stride = 128;
    b.images[0].is_integer = true;
    assert(a == b);
    assert(b == a);

    // Flipping an inactive bit on one side breaks equality symmetrically.
    b.bitset.set(0);
    assert(!(a == b));
    assert(!(b == a));
}

void TestStageSpecializationSlotlessStartBehavior() {
    Shader::Info info{};
    const auto a = MakeValidSpec(info, 0);
    const auto b = MakeValidSpec(info, 5);
    assert(a == b);
    assert(b == a);

    auto c = MakeValidSpec(info, 0);
    auto d = MakeValidSpec(info, 5);
    c.buffers.push_back(MakeBufferSpec(0));
    d.buffers.push_back(MakeBufferSpec(0));
    assert(!(c == d));
    assert(!(d == c));
}

} // namespace

int main() {
    TestHwGeometryNumInvocations();
    TestRuntimeInfoGeometryDispatch();
    TestStageSpecializationValidityAndSymmetry();
    TestStageSpecializationBitsetMismatchAliasing();
    TestStageSpecializationDescriptorsAndSizes();
    TestStageSpecializationMultipleBindingsIndexing();
    TestStageSpecializationSlotlessStartBehavior();
    std::puts("shader-specialization-test: all checks passed");
    return 0;
}
