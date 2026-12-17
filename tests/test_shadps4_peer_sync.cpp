// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for back-ported shadPS4 fixes (#5742 PM4CmdReleaseMem::SignalFence, #5796 equal_range, #5769 BitwiseAndDw1WithImm).
// How it fits: Built as shadps4-peer-sync-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/video_core/amdgpu/pm4_cmds.h and gpu/shadps4/shader_recompiler/resource.h.
// Regression tests for shadps4-emu/shadPS4 peer back-ports (GPL-2.0-or-later):
// - #5742 (3ab91d2b1c): PM4CmdReleaseMem::SignalFence interrupt select handling
// - #5796 (676ea577a6): equal_range interval_set walk without copying the set
// - #5769 (340f078015): ImageResource::GetSharp BitwiseAndDw1WithImm post-op

#include <array>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <span>
#include <vector>

#include <boost/icl/interval_set.hpp>

#include "shader_recompiler/resource.h"
#include "video_core/amdgpu/pm4_cmds.h"

static AmdGpu::PM4CmdReleaseMem MakeReleaseMem(u64 addr) {
    AmdGpu::PM4CmdReleaseMem cmd{
        .header = AmdGpu::PM4Type3Header(AmdGpu::PM4ItOpcode::ReleaseMem, 5),
        .dw1 = 0,
        .dw2 = 0,
        .address_lo = static_cast<u32>(addr & 0xFFFFFFFFull),
        .address_hi = static_cast<u32>(addr >> 32),
        .data_lo = 0,
        .data_hi = 0,
    };
    return cmd;
}

static void TestReleaseMemInterruptSelect() {
    using namespace AmdGpu;

    u32 target = 0x11111111u;
    const u64 addr = reinterpret_cast<uintptr_t>(&target);

    // 1. DataAfterWriteConfirm writes data and does NOT fire an IRQ.
    {
        auto cmd = MakeReleaseMem(addr);
        cmd.data_sel.Assign(DataSelect::Data32Low);
        cmd.int_sel.Assign(InterruptSelect::DataAfterWriteConfirm);
        cmd.data_lo = 0x22222222u;
        int irqs = 0;
        cmd.SignalFence([&] { ++irqs; }, [&](u32, u32, u32) {});
        assert(target == 0x22222222u);
        assert(irqs == 0);
    }

    // 2. IrqOnly with DataSelect::None does not modify target and DOES fire an IRQ.
    {
        auto cmd = MakeReleaseMem(addr);
        cmd.data_sel.Assign(DataSelect::None);
        cmd.int_sel.Assign(InterruptSelect::IrqOnly);
        cmd.data_lo = 0x33333333u;
        int irqs = 0;
        cmd.SignalFence([&] { ++irqs; }, [&](u32, u32, u32) {});
        assert(target == 0x22222222u);
        assert(irqs == 1);
    }

    // 3. IrqWhenWriteConfirm writes data AND fires an IRQ.
    {
        auto cmd = MakeReleaseMem(addr);
        cmd.data_sel.Assign(DataSelect::Data32Low);
        cmd.int_sel.Assign(InterruptSelect::IrqWhenWriteConfirm);
        cmd.data_lo = 0x44444444u;
        int irqs = 0;
        cmd.SignalFence([&] { ++irqs; }, [&](u32, u32, u32) {});
        assert(target == 0x44444444u);
        assert(irqs == 1);
    }
}

static void TestEqualRangeIntervalWalk() {
    boost::icl::interval_set<VAddr> mapped_ranges;
    using Interval = decltype(mapped_ranges)::interval_type;
    mapped_ranges.insert(Interval::right_open(0x1000, 0x3000));
    mapped_ranges.insert(Interval::right_open(0x5000, 0x8000));
    mapped_ranges.insert(Interval::right_open(0xA000, 0xC000));

    const auto query = Interval::right_open(0x2000, 0x6000);
    std::vector<Interval> expected;
    for (const auto& r : (mapped_ranges & query)) {
        expected.push_back(r);
    }
    std::vector<Interval> actual;
    const auto [begin, end] = mapped_ranges.equal_range(query);
    for (auto it = begin; it != end; ++it) {
        actual.push_back(*it & query);
    }
    assert(actual == expected);
    assert(actual.size() == 2);
    assert(actual[0] == Interval::right_open(0x2000, 0x3000));
    assert(actual[1] == Interval::right_open(0x5000, 0x6000));
}

static void TestImageResourceBitwiseAndDw1() {
    struct FakeInfo {
        std::array<u32, 16> flat{};
        const std::array<u32, 16>& FlatUserData() const noexcept {
            return flat;
        }
    } info{};

    AmdGpu::Image src{};
    src.base_address = 0x100000u >> 8;
    src.type = u64(AmdGpu::ImageType::Color2D);
    src.data_format = u64(AmdGpu::DataFormat::Format8_8_8_8);
    src.num_format = u64(AmdGpu::NumberFormat::Srgb);
    src.width = 63;
    src.height = 63;
    std::memcpy(info.flat.data(), &src, sizeof(src));

    Shader::ImageResource res{};
    res.sharp_fetch.offsets = {0, 1, 2, 3, 4, 5, 6, 7};
    res.sharp_fetch.load_mask = 0xFFu;
    res.post_op = Shader::SharpFetchPostOp::BitwiseAndDw1WithImm;
    // Clear NUM_FORMAT (bits 26..29 of dword 1 -> 0xC3FFFFFF) so Srgb becomes Unorm (0).
    res.post_op_dw1_mask = 0xC3FFFFFFu;

    const AmdGpu::Image got = res.GetSharp(info);
    assert(got.Valid());
    assert(got.GetNumberFmt() == AmdGpu::NumberFormat::Unorm);
    assert(got.GetDataFmt() == AmdGpu::DataFormat::Format8_8_8_8);
}

int main() {
    TestReleaseMemInterruptSelect();
    TestEqualRangeIntervalWalk();
    TestImageResourceBitwiseAndDw1();
    std::puts("shadps4-peer-sync-test: ok");
    return 0;
}
