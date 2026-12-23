# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 15 Hydrogen AMDGPU Liverpool/PM4 fixes (#733, #734, #735, #736).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies pm4_cmds.h, liverpool.h, liverpool.cpp, and driver.cpp with both source-level checks and compiled C++23 behavioral harnesses.
# What to read next: gpu/shadps4/video_core/amdgpu/pm4_cmds.h, liverpool.h, liverpool.cpp, and gpu/shadps4/core/libraries/videoout/driver.cpp.
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AMDGPU_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "amdgpu"
VIDEOOUT_DIR = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "videoout"
SHIM_DIR = ROOT / "gpu" / "shim"
SHADPS4_DIR = ROOT / "gpu" / "shadps4"


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    if m is None:
        raise AssertionError(f"Function not found for pattern: {signature_regex}")
    return m.group(0)


def compile_and_run_cpp(
    test_case: unittest.TestCase,
    code: str,
    name: str,
    std: str = "c++23",
    extra_flags=None,
    link_flags=None,
):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = [f"-std={std}", "-Wall", "-Wextra", "-Werror", "-pthread"]
    if extra_flags:
        flags.extend(extra_flags)
    lflags = list(link_flags) if link_flags else []
    compile_env = dict(os.environ)
    if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
        compile_env["TMPDIR"] = "/dev/shm"
    with tempfile.TemporaryDirectory() as tmp:
        cpp_path = Path(tmp) / f"{name}.cpp"
        bin_path = Path(tmp) / name
        cpp_path.write_text(code, encoding="utf-8")
        compile_res = subprocess.run(
            ["g++", *flags, str(cpp_path), "-o", str(bin_path), *lflags],
            capture_output=True,
            text=True,
            env=compile_env,
        )
        test_case.assertEqual(
            compile_res.returncode,
            0,
            f"C++ ({std}) compile failed for {name}:\nstdout={compile_res.stdout}\nstderr={compile_res.stderr}",
        )
        try:
            run_res = subprocess.run(
                [str(bin_path)],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except PermissionError:
            if not hasattr(os, "memfd_create"):
                raise
            fd = os.memfd_create(name, 0)
            try:
                os.write(fd, bin_path.read_bytes())
                run_res = subprocess.run(
                    [f"/proc/{os.getpid()}/fd/{fd}"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    pass_fds=(fd,),
                )
            finally:
                os.close(fd)
        test_case.assertEqual(
            run_res.returncode,
            0,
            f"C++ ({std}) test binary failed for {name} (rc={run_res.returncode}):\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
        )


class TestSpdxHeaders(unittest.TestCase):
    def test_upstream_spdx_headers_preserved(self):
        files = [
            AMDGPU_DIR / "pm4_cmds.h",
            AMDGPU_DIR / "liverpool.h",
            AMDGPU_DIR / "liverpool.cpp",
            VIDEOOUT_DIR / "driver.cpp",
        ]
        for path in files:
            head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
            self.assertIn(
                "SPDX-License-Identifier: GPL-2.0-or-later",
                head,
                f"Missing upstream SPDX header in {path}",
            )


class TestIssue736Pm4Cmds(unittest.TestCase):
    def setUp(self):
        self.pm4_src = (AMDGPU_DIR / "pm4_cmds.h").read_text(encoding="utf-8")
        self.lp_src = (AMDGPU_DIR / "liverpool.cpp").read_text(encoding="utf-8")
        self.drv_src = (VIDEOOUT_DIR / "driver.cpp").read_text(encoding="utf-8")

    def test_type3_num_words_does_not_mask_to_zero(self):
        self.assertNotIn("return (count + 1) & 0x3fff;", self.pm4_src)
        type3 = re.search(r"union PM4Type3Header\s*\{.*?\n\};", self.pm4_src, re.DOTALL)
        self.assertIsNotNone(type3)
        self.assertIn("return count + 1;", type3.group(0))

    def test_wait_reg_mem_atomic_and_bounds_checked(self):
        wait_struct = re.search(r"struct PM4CmdWaitRegMem\s*\{.*?\n\};", self.pm4_src, re.DOTALL)
        self.assertIsNotNone(wait_struct)
        body = wait_struct.group(0)
        self.assertIn("std::atomic_ref<u32>", body)
        self.assertIn("std::memory_order_acquire", body)
        self.assertIn("reg_index >= regs.size()", body)

        # Fence/label writers use atomic release stores
        self.assertIn("std::atomic_ref<u64>{port->buffer_labels[port->prev_index]}.store(", self.drv_src)
        self.assertIn("std::memory_order_release", self.drv_src)
        self.assertIn("void StoreFenceRelease(", self.lp_src)
        self.assertIn("StoreFenceRelease(address, data, num_bytes);", self.lp_src)
        self.assertIn("StoreFenceRelease(address, value, num_bytes);", self.lp_src)

    def test_release_mem_handles_data_none_and_irq_only(self):
        rel_struct = re.search(r"struct PM4CmdReleaseMem\s*\{.*?\n\};", self.pm4_src, re.DOTALL)
        self.assertIsNotNone(rel_struct)
        self.assertIn("case DataSelect::None:", rel_struct.group(0))
        self.assertIn("case InterruptSelect::IrqOnly:", rel_struct.group(0))

        run_asc_rel = extract_function(self.lp_src, r"void RunAscReleaseMem\(")
        self.assertIn("case DataSelect::None:", run_asc_rel)
        self.assertIn("case InterruptSelect::IrqOnly:", run_asc_rel)
        self.assertIn("case InterruptSelect::DataAfterWriteConfirm:", run_asc_rel)

    def test_pm4_header_real_cpp_behavior(self):
        code = r"""
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <span>
#include <cstdlib>
#include <thread>
#include "video_core/amdgpu/pm4_cmds.h"

void assert_fail_impl() { std::abort(); }
[[noreturn]] void unreachable_impl() { std::abort(); }
namespace Common::Log {
bool ShouldLog(spdlog::level) { return false; }
void Write(std::string_view, spdlog::level, const char*, int, const char*, std::string&&) {}
}
namespace Libraries::Kernel {
u64 PS4_SYSV_ABI sceKernelGetTscFrequency() { return 1000000000ull; }
u64 PS4_SYSV_ABI sceKernelReadTsc() { return 1000ull; }
}
namespace Libraries::GnmDriver {
u32 PS4_SYSV_ABI sceGnmGetGpuCoreClockFrequency() { return 800000000u; }
}

int main() {
    using namespace AmdGpu;

    // 1. PM4Type3Header::NumWords() for max 14-bit count = 0x3fff must be 16384, not 0.
    PM4Type3Header hdr{PM4ItOpcode::Nop, 0x3fff};
    assert(hdr.count.Value() == 0x3fff);
    assert(hdr.NumWords() == 16384u);

    PM4Type3Header hdr0{PM4ItOpcode::Nop, 0};
    assert(hdr0.NumWords() == 1u);

    // 2. PM4CmdWriteData::Size() must guard count < 2.
    PM4CmdWriteData wd{PM4Type3Header{PM4ItOpcode::WriteData, 0}, {}, {}, {}};
    assert(wd.Size() == 0u);
    wd.header = PM4Type3Header{PM4ItOpcode::WriteData, 1};
    assert(wd.Size() == 0u);
    wd.header = PM4Type3Header{PM4ItOpcode::WriteData, 2};
    assert(wd.Size() == 0u);
    wd.header = PM4Type3Header{PM4ItOpcode::WriteData, 3};
    assert(wd.Size() == 4u);

    // 3. PM4CmdWaitRegMem::Test() bounds check on Register space.
    std::array<u32, 8> regs{};
    regs[3] = 0xCAFEu;
    PM4CmdWaitRegMem wrm{PM4Type3Header{PM4ItOpcode::WaitRegMem, 5}, {}, {}, 0, 0, 0, 0};
    wrm.function.Assign(PM4CmdWaitRegMem::Function::Equal);
    wrm.mem_space.Assign(PM4CmdWaitRegMem::MemSpace::Register);
    wrm.mask = 0xFFFFFFFFu;
    wrm.ref = 0xCAFEu;
    wrm.reg.Assign(3);
    assert(wrm.Test(regs));
    wrm.reg.Assign(8);
    assert(!wrm.Test(regs));
    wrm.reg.Assign(0xFFFFu);
    assert(!wrm.Test(regs));

    // 4. PM4CmdWaitRegMem::Test() atomic acquire load synchronized with release store.
    alignas(8) u32 fence = 0;
    u32 payload = 0;
    const uintptr_t fence_addr = reinterpret_cast<uintptr_t>(&fence);
    PM4CmdWaitRegMem wrm_mem{PM4Type3Header{PM4ItOpcode::WaitRegMem, 5}, {}, {}, 0, 0, 0, 0};
    wrm_mem.function.Assign(PM4CmdWaitRegMem::Function::Equal);
    wrm_mem.mem_space.Assign(PM4CmdWaitRegMem::MemSpace::Memory);
    wrm_mem.poll_addr_lo.Assign(static_cast<u32>((fence_addr & 0xFFFFFFFFull) >> 2));
    wrm_mem.poll_addr_hi = static_cast<u32>(fence_addr >> 32);
    wrm_mem.mask = 0xFFFFFFFFu;
    wrm_mem.ref = 1u;

    std::thread producer([&] {
        payload = 0x12345678u;
        std::atomic_ref<u32>{fence}.store(1u, std::memory_order_release);
    });
    while (!wrm_mem.Test(regs)) {
        std::this_thread::yield();
    }
    assert(payload == 0x12345678u);
    producer.join();

    // 5. PM4CmdReleaseMem::SignalFence with DataSelect::None + InterruptSelect::IrqOnly.
    alignas(8) u32 rel_target = 0xAAAAAAAAu;
    const uintptr_t rel_addr = reinterpret_cast<uintptr_t>(&rel_target);
    PM4CmdReleaseMem rel{PM4Type3Header{PM4ItOpcode::ReleaseMem, 5}, {}, {}, 0, 0, {}, 0};
    rel.address_lo = static_cast<u32>(rel_addr & 0xFFFFFFFFull);
    rel.address_hi = static_cast<u32>(rel_addr >> 32);
    rel.data_sel.Assign(DataSelect::None);
    rel.int_sel.Assign(InterruptSelect::IrqOnly);
    int irqs = 0;
    rel.SignalFence([&] { ++irqs; }, [&](VAddr, u16, u16) {});
    assert(rel_target == 0xAAAAAAAAu);
    assert(irqs == 1);

    // 6. PM4CmdCondExec::Address() returns u32* (0x00000100 is non-zero, does NOT skip).
    alignas(4) u32 cond_word = 0x00000100u;
    const uintptr_t cond_addr = reinterpret_cast<uintptr_t>(&cond_word);
    PM4CmdCondExec ce{PM4Type3Header{PM4ItOpcode::CondExec, 3}, {}, {}, {}};
    ce.bool_addr_lo.Assign(static_cast<u32>((cond_addr & 0xFFFFFFFFull) >> 2));
    ce.bool_addr_hi.Assign(static_cast<u32>(cond_addr >> 32));
    u32* ptr = ce.Address();
    assert(ptr == &cond_word);
    assert((*ptr == 0) == false);
    cond_word = 0u;
    assert((std::atomic_ref<u32>{*ptr}.load(std::memory_order_acquire) == 0) == true);

    // Null address must evaluate to nullptr so CondExec safely skips without dereferencing.
    PM4CmdCondExec ce_null{PM4Type3Header{PM4ItOpcode::CondExec, 3}, {}, {}, {}};
    assert(ce_null.Address() == nullptr);

    return 0;
}
"""
        extra = [
            f"-I{SHIM_DIR}",
            f"-isystem{SHADPS4_DIR}",
            "-Wno-unknown-pragmas",
            "-Wno-unused-variable",
        ]
        compile_and_run_cpp(
            self, code, "test_pm4_cmds_real", std="c++23", extra_flags=extra, link_flags=["-lfmt"]
        )


class TestIssue735ComputeDmaAndDispatch(unittest.TestCase):
    def setUp(self):
        self.lp_src = (AMDGPU_DIR / "liverpool.cpp").read_text(encoding="utf-8")

    def test_dma_data_patch_check_bounds(self):
        self.assertIn("(dst_addr % alignof(PM4Header)) == 0", self.lp_src)
        self.assertIn("dst_addr >= base_addr + sizeof(PM4Header)", self.lp_src)
        self.assertIn("num_bytes <= (base_addr + acb_size) - dst_addr", self.lp_src)
        self.assertNotIn("if (dst_addr >= base_addr && dst_addr < base_addr + acb_size &&", self.lp_src)

    def test_compute_dispatch_direct_indirect_patch_path_complete(self):
        m = re.search(
            r"case PM4ItOpcode::DispatchDirect:\s*\{.*?case PM4ItOpcode::DispatchIndirect:",
            self.lp_src[self.lp_src.index("Liverpool::ProcessCompute"):],
            re.DOTALL,
        )
        self.assertIsNotNone(m)
        block = m.group(0)
        init_pos = block.index("cs_program.dispatch_initiator = dispatch_direct->dispatch_initiator;")
        dump_pos = block.index("DebugState.PushRegsDumpCompute(")
        guard_pos = block.index("if (!rasterizer || (cs_program.dispatch_initiator & 1) == 0)")
        patch_pos = block.index("std::ranges::find(indirect_patches, header, &IndirectPatch::header)")
        self.assertLess(init_pos, patch_pos)
        self.assertLess(dump_pos, patch_pos)
        self.assertLess(guard_pos, patch_pos)
        # Ensure indirect_patches branch wraps DispatchIndirect in ScopeMarker
        patch_tail = block[patch_pos:]
        self.assertIn("rasterizer->ScopeMarker(", patch_tail)
        self.assertIn("rasterizer->DispatchIndirect(it->indirect_addr, 0, size)", patch_tail)


class TestIssue734WriteDataWaitCondRing(unittest.TestCase):
    def setUp(self):
        self.lp_src = (AMDGPU_DIR / "liverpool.cpp").read_text(encoding="utf-8")
        self.lh_src = (AMDGPU_DIR / "liverpool.h").read_text(encoding="utf-8")
        self.pm4_src = (AMDGPU_DIR / "pm4_cmds.h").read_text(encoding="utf-8")

    def test_write_data_uses_count_minus_3_and_guards_underflow(self):
        gfx_fn = extract_function(self.lp_src, r"Liverpool::Task Liverpool::ProcessGraphics\(")
        wd_m = re.search(r"case PM4ItOpcode::WriteData:\s*\{.*?\n            \}", gfx_fn, re.DOTALL)
        self.assertIsNotNone(wd_m)
        wd_block = wd_m.group(0)
        self.assertIn("if (count < 3)", wd_block)
        self.assertIn("(count - 3) * sizeof(u32)", wd_block)
        self.assertNotIn("(count - 2)", wd_block)

        run_wd = extract_function(self.lp_src, r"void RunWriteData\(")
        self.assertIn("if (header->type3.count.Value() < 2)", run_wd)

        run_asc_wd = extract_function(self.lp_src, r"void RunAscWriteData\(")
        self.assertIn("if (header->type3.count.Value() < 2)", run_asc_wd)

    def test_wait_reg_mem_synchronizes_submits_size(self):
        gfx_fn = extract_function(self.lp_src, r"Liverpool::Task Liverpool::ProcessGraphics\(")
        self.assertIn("if (vo_port && vo_port->IsVoLabel(wait_addr))", gfx_fn)
        self.assertIn("std::scoped_lock lock{mapped_queues[GfxQueueId].m_access};", gfx_fn)

    def test_cond_exec_checks_32bit_word(self):
        self.assertNotIn("bool* Address() const", self.pm4_src)
        self.assertIn("u32* Address() const", self.pm4_src)
        self.assertIn("u32* cond_addr = cond_exec->Address();", self.lp_src)
        self.assertIn("std::atomic_ref<u32>{*cond_addr}.load(std::memory_order_acquire) == 0", self.lp_src)

    def test_process_compute_split_type2_and_ring_reassembly_behavior(self):
        self.assertIn("u32 skip_dwords{};", self.lh_src)
        comp_fn = self.lp_src[self.lp_src.index("Liverpool::ProcessCompute"):]
        self.assertIn("if (queue.skip_dwords > 0)", comp_fn)
        self.assertIn("if (next_dw_off > AscQueueInfo::Pm4BufferSize)", comp_fn)
        self.assertIn("Indirect compute PM4 packet truncated", comp_fn)

        code = r"""
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <span>
#include <vector>

using u32 = uint32_t;

struct RingSim {
    static constexpr size_t Pm4BufferSize = 16;
    std::array<u32, Pm4BufferSize> tmp_packet{};
    u32 tmp_dwords = 0;
    u32 skip_dwords = 0;
    u32 read_addr = 0;
    u32 ring_size_dw = 64;
    std::vector<std::vector<u32>> executed;
    u32 type2_seen = 0;
    u32 oversized_dropped = 0;

    static u32 pkt_type(u32 hdr) { return hdr >> 30; }
    static u32 type3_total_dw(u32 hdr) { return ((hdr >> 16) & 0x3fffu) + 2u; }

    template <bool is_indirect = false>
    void process(std::span<const u32> acb) {
        while (!acb.empty()) {
            if constexpr (!is_indirect) {
                if (skip_dwords > 0) {
                    const size_t consume_dw = std::min<size_t>(acb.size(), skip_dwords);
                    skip_dwords -= static_cast<u32>(consume_dw);
                    acb = acb.subspan(consume_dw);
                    read_addr = (read_addr + static_cast<u32>(consume_dw)) % ring_size_dw;
                    continue;
                }
            }
            const u32* header = nullptr;
            u32 next_dw_off = 0;
            if (!is_indirect && tmp_dwords > 0) {
                header = tmp_packet.data();
                const u32 total_dw = type3_total_dw(*header);
                if (total_dw <= tmp_dwords || total_dw > Pm4BufferSize) {
                    const u32 rem = total_dw > tmp_dwords ? total_dw - tmp_dwords : 0;
                    const size_t consume_dw = std::min<size_t>(acb.size(), rem);
                    tmp_dwords = 0;
                    skip_dwords = rem - static_cast<u32>(consume_dw);
                    acb = acb.subspan(consume_dw);
                    read_addr = (read_addr + static_cast<u32>(consume_dw)) % ring_size_dw;
                    ++oversized_dropped;
                    continue;
                }
                const u32 remaining_dw = total_dw - tmp_dwords;
                const size_t copy_dw = std::min<size_t>(acb.size(), remaining_dw);
                std::memcpy(tmp_packet.data() + tmp_dwords, acb.data(), copy_dw * sizeof(u32));
                tmp_dwords += static_cast<u32>(copy_dw);
                if (tmp_dwords < total_dw) {
                    read_addr = (read_addr + static_cast<u32>(copy_dw)) % ring_size_dw;
                    break;
                }
                tmp_dwords = 0;
                next_dw_off = static_cast<u32>(copy_dw);
            } else {
                header = acb.data();
                if (pkt_type(*header) == 2u) {
                    ++type2_seen;
                    acb = acb.subspan(1);
                    read_addr = (read_addr + 1u) % ring_size_dw;
                    continue;
                }
                assert(pkt_type(*header) == 3u);
                next_dw_off = type3_total_dw(*header);
                if (next_dw_off > acb.size()) {
                    if constexpr (is_indirect) {
                        break;
                    }
                    if (next_dw_off > Pm4BufferSize) {
                        ++oversized_dropped;
                        skip_dwords = next_dw_off - static_cast<u32>(acb.size());
                        read_addr = (read_addr + static_cast<u32>(acb.size())) % ring_size_dw;
                        break;
                    }
                    std::memcpy(tmp_packet.data(), acb.data(), acb.size_bytes());
                    tmp_dwords = static_cast<u32>(acb.size());
                    read_addr = (read_addr + static_cast<u32>(acb.size())) % ring_size_dw;
                    break;
                }
            }
            const u32 total_dw = type3_total_dw(*header);
            executed.emplace_back(header, header + total_dw);
            acb = acb.subspan(next_dw_off);
            read_addr = (read_addr + next_dw_off) % ring_size_dw;
        }
    }
};

static u32 make_type3_hdr(u32 body_words_minus_one, u32 opcode = 0x10u) {
    return (3u << 30) | ((body_words_minus_one & 0x3fffu) << 16) | ((opcode & 0xffu) << 8);
}

int main() {
    RingSim sim;

    // Case 1: Type-2 packet with non-zero bits[29:16] at end of 1-dword chunk must NOT buffer.
    const u32 type2_noisy = (2u << 30) | (0x1234u << 16);
    sim.process(std::span<const u32>(&type2_noisy, 1));
    assert(sim.type2_seen == 1u);
    assert(sim.tmp_dwords == 0u);
    assert(sim.read_addr == 1u);

    // Case 2: Type-3 packet (6 dwords total) split across 3 chunks (2 + 2 + 2) + trailing packet.
    std::vector<u32> pkt = {make_type3_hdr(4), 0xA1u, 0xA2u, 0xA3u, 0xA4u, 0xA5u};
    std::vector<u32> tail = {make_type3_hdr(1), 0xB1u, 0xB2u};
    sim.process(std::span<const u32>(pkt.data(), 2));
    assert(sim.tmp_dwords == 2u);
    assert(sim.executed.empty());
    sim.process(std::span<const u32>(pkt.data() + 2, 2));
    assert(sim.tmp_dwords == 4u);
    assert(sim.executed.empty());
    std::vector<u32> chunk3 = {pkt[4], pkt[5], tail[0], tail[1], tail[2]};
    sim.process(chunk3);
    assert(sim.tmp_dwords == 0u);
    assert(sim.executed.size() == 2u);
    assert(sim.executed[0] == pkt);
    assert(sim.executed[1] == tail);

    // Case 3: Oversized split Type-3 packet (20 dwords > Pm4BufferSize=16) across 3 chunks + next valid packet.
    std::vector<u32> big(20, 0xDEADu);
    big[0] = make_type3_hdr(18); // total = 20 dwords
    sim.process(std::span<const u32>(big.data(), 5));
    assert(sim.oversized_dropped == 1u);
    assert(sim.skip_dwords == 15u);
    assert(sim.tmp_dwords == 0u);
    sim.process(std::span<const u32>(big.data() + 5, 7));
    assert(sim.skip_dwords == 8u);
    std::vector<u32> big_end(big.begin() + 12, big.end());
    big_end.insert(big_end.end(), tail.begin(), tail.end());
    sim.process(big_end);
    assert(sim.skip_dwords == 0u);
    assert(sim.executed.size() == 3u);
    assert(sim.executed[2] == tail);

    // Case 4: Truncated indirect buffer must NOT corrupt outer ring tmp_dwords or skip_dwords.
    const u32 saved_read_addr = sim.read_addr;
    std::vector<u32> truncated_ib = {make_type3_hdr(10), 0x11u, 0x22u};
    sim.process<true>(truncated_ib);
    assert(sim.tmp_dwords == 0u);
    assert(sim.skip_dwords == 0u);
    assert(sim.read_addr == saved_read_addr);

    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_compute_ring_reassembly", std="c++23")


class TestIssue733SubmitCblockMarkersSetShReg(unittest.TestCase):
    def setUp(self):
        self.lp_src = (AMDGPU_DIR / "liverpool.cpp").read_text(encoding="utf-8")

    def test_submit_done_exchanged_before_flush(self):
        proc_fn = extract_function(self.lp_src, r"void Liverpool::Process\(")
        self.assertIn("if (submit_done.exchange(false, std::memory_order_acq_rel))", proc_fn)
        self.assertNotIn("submit_done = false;", proc_fn)

    def test_cblock_reset_gated_on_top_level_submission(self):
        gfx_fn = extract_function(self.lp_src, r"Liverpool::Task Liverpool::ProcessGraphics\(")
        self.assertRegex(gfx_fn, r"if\s*\(\s*seq\s*!=\s*NoSeq\s*\)\s*\{\s*cblock\.Reset\(\);\s*\}")
        submit_fn = extract_function(self.lp_src, r"void Liverpool::SubmitGfx\(")
        self.assertIn("if (gfx_submit_seq == NoSeq)", submit_fn)

    def test_debug_markers_check_rasterizer_and_bounds(self):
        gfx_fn = extract_function(self.lp_src, r"Liverpool::Task Liverpool::ProcessGraphics\(")
        self.assertNotIn("nop->header.count.Value() * 2", gfx_fn)
        self.assertGreaterEqual(gfx_fn.count("if (guest_markers_enabled && rasterizer)"), 3)
        self.assertIn("std::memchr(str, '\\0', payload_bytes)", gfx_fn)
        self.assertIn("const size_t max_payload_dw = dcb.size() > 2 ? dcb.size() - 2 : 0;", gfx_fn)
        self.assertIn("color_offset = label_len + 1 + 8", gfx_fn)
        self.assertIn("color_offset + sizeof(u32) <= payload_bytes", gfx_fn)

    def test_set_sh_reg_and_graphics_reg_bounds_and_clipping(self):
        comp_reg = extract_function(self.lp_src, r"void Liverpool::ApplyComputeRegisterPacket\(")
        self.assertIn("if (count <= 1)", comp_reg)
        self.assertIn("overlap_start = std::max(reg_offset, CsRegStart)", comp_reg)
        self.assertIn("overlap_end = std::min(reg_offset + num_words, CsRegEnd)", comp_reg)

        gfx_reg = extract_function(self.lp_src, r"void Liverpool::ApplyGraphicsRegisterPacket\(")
        self.assertIn("base_word >= Regs::NumRegs", gfx_reg)
        self.assertIn("std::min(num_words, Regs::NumRegs - base_word)", gfx_reg)
        self.assertIn("std::min(num_words, CsRegStart - reg_offset)", gfx_reg)

    def test_submit_done_concurrency_behavior(self):
        code = r"""
#include <atomic>
#include <cassert>
#include <condition_variable>
#include <mutex>
#include <thread>

int main() {
    std::atomic<bool> submit_done{false};
    std::atomic<bool> stop{false};
    std::mutex mtx;
    std::condition_variable cv;
    std::atomic<int> flush_count{0};
    std::atomic<bool> in_flush{false};
    std::atomic<bool> allow_flush_exit{false};

    std::thread worker([&] {
        while (!stop.load(std::memory_order_acquire)) {
            {
                std::unique_lock lk{mtx};
                cv.wait(lk, [&] { return submit_done.load(std::memory_order_acquire) || stop.load(std::memory_order_acquire); });
            }
            if (stop.load(std::memory_order_acquire) && !submit_done.load(std::memory_order_acquire)) {
                break;
            }
            if (submit_done.exchange(false, std::memory_order_acq_rel)) {
                in_flush.store(true, std::memory_order_release);
                while (!allow_flush_exit.load(std::memory_order_acquire)) {
                    std::this_thread::yield();
                }
                flush_count.fetch_add(1, std::memory_order_acq_rel);
            }
        }
    });

    // Trigger first SubmitDone.
    {
        std::scoped_lock lk{mtx};
        submit_done.store(true, std::memory_order_release);
        cv.notify_one();
    }
    while (!in_flush.load(std::memory_order_acquire)) {
        std::this_thread::yield();
    }

    // Trigger second SubmitDone CONCURRENTLY while first flush is running.
    {
        std::scoped_lock lk{mtx};
        submit_done.store(true, std::memory_order_release);
        cv.notify_one();
    }
    allow_flush_exit.store(true, std::memory_order_release);

    while (flush_count.load(std::memory_order_acquire) < 2) {
        std::this_thread::yield();
    }
    {
        std::scoped_lock lk{mtx};
        stop.store(true, std::memory_order_release);
        cv.notify_one();
    }
    worker.join();
    assert(flush_count.load() == 2);
    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_submit_done_concurrency", std="c++23")

    def test_set_sh_reg_clipping_and_bounds_behavior(self):
        code = r"""
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>

using u32 = uint32_t;

static constexpr u32 NumRegs = 0xD000;
static constexpr u32 ShRegWordOffset = 0x2C00;
static constexpr u32 CsRegStart = 0x200;
static constexpr u32 CsRegCount = 32;
static constexpr u32 CsRegEnd = CsRegStart + CsRegCount;

static void apply_sh_reg(std::array<u32, NumRegs>& regs, std::array<u32, CsRegCount>& cs,
                         u32 reg_offset, const std::vector<u32>& payload) {
    const u32 num_words = static_cast<u32>(payload.size());
    if (num_words == 0) {
        return;
    }
    // Compute overlap
    if (!(reg_offset >= CsRegEnd || reg_offset + num_words <= CsRegStart)) {
        const u32 overlap_start = std::max(reg_offset, CsRegStart);
        const u32 overlap_end = std::min(reg_offset + num_words, CsRegEnd);
        std::memcpy(cs.data() + (overlap_start - CsRegStart),
                    payload.data() + (overlap_start - reg_offset),
                    (overlap_end - overlap_start) * sizeof(u32));
    }
    // Graphics prefix (< 0x200)
    if (reg_offset < CsRegStart) {
        const u32 base_word = ShRegWordOffset + reg_offset;
        const u32 prefix_words = std::min(num_words, CsRegStart - reg_offset);
        if (base_word < NumRegs) {
            const u32 copy_words = std::min(prefix_words, NumRegs - base_word);
            std::memcpy(&regs[base_word], payload.data(), copy_words * sizeof(u32));
        }
    }
    // Graphics suffix (>= CsRegEnd)
    if (reg_offset + num_words > CsRegEnd) {
        const u32 suffix_start = std::max(reg_offset, CsRegEnd);
        const u32 suffix_skip = suffix_start - reg_offset;
        const u32 suffix_words = num_words - suffix_skip;
        const u32 base_word = ShRegWordOffset + suffix_start;
        if (base_word < NumRegs) {
            const u32 copy_words = std::min(suffix_words, NumRegs - base_word);
            std::memcpy(&regs[base_word], payload.data() + suffix_skip, copy_words * sizeof(u32));
        }
    }
}

int main() {
    std::array<u32, NumRegs> regs{};
    std::array<u32, CsRegCount> cs{};

    // 1. Write starting at 0x1FE crossing 0x200 (4 words: 0x1FE, 0x1FF, 0x200, 0x201).
    apply_sh_reg(regs, cs, 0x1FE, {0x11, 0x22, 0x33, 0x44});
    assert(regs[ShRegWordOffset + 0x1FE] == 0x11);
    assert(regs[ShRegWordOffset + 0x1FF] == 0x22);
    assert(regs[ShRegWordOffset + 0x200] == 0);
    assert(cs[0] == 0x33);
    assert(cs[1] == 0x44);

    // 2. Write starting near end of ComputeProgram extending past CsRegEnd.
    apply_sh_reg(regs, cs, CsRegEnd - 1, {0xAA, 0xBB, 0xCC});
    assert(cs[CsRegCount - 1] == 0xAA);
    assert(regs[ShRegWordOffset + CsRegEnd] == 0xBB);
    assert(regs[ShRegWordOffset + CsRegEnd + 1] == 0xCC);

    // 3. Write near end of Regs::NumRegs clamps without OOB.
    const u32 oob_sh_off = (NumRegs - ShRegWordOffset) - 2;
    apply_sh_reg(regs, cs, oob_sh_off, {0xD1, 0xD2, 0xD3, 0xD4});
    assert(regs[NumRegs - 2] == 0xD1);
    assert(regs[NumRegs - 1] == 0xD2);

    // 4. Write completely past Regs::NumRegs is safely ignored.
    apply_sh_reg(regs, cs, 0xFFFF, {0xE1, 0xE2});

    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_set_sh_reg_bounds", std="c++23")

    def test_debug_color_marker_parsing_behavior(self):
        code = r"""
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>

using u8 = uint8_t;
using u32 = uint32_t;

struct ParsedMarker {
    std::string label;
    u32 color;
};

static ParsedMarker parse_color_marker(const u32* data_block, u32 header_count) {
    const auto* str = reinterpret_cast<const char*>(&data_block[1]);
    const size_t payload_bytes = header_count * sizeof(u32);
    const auto* nul = static_cast<const char*>(std::memchr(str, '\0', payload_bytes));
    const size_t label_len = nul ? static_cast<size_t>(nul - str) : payload_bytes;
    u32 color = 0;
    const size_t color_offset = label_len + 1 + 8;
    if (nul && color_offset + sizeof(u32) <= payload_bytes) {
        std::memcpy(&color, reinterpret_cast<const u8*>(str) + color_offset, sizeof(color));
    }
    return {std::string(str, label_len), color};
}

// Matches gnmdriver.cpp::sceGnmInsertPushColorMarker layout exactly.
static std::pair<std::vector<u32>, u32> build_gnm_color_marker(const char* marker, u32 color) {
    const size_t len = std::strlen(marker);
    const u32 packet_size = static_cast<u32>(((len + 0xc) >> 2) + ((len + 0x10) >> 3) * 2);
    std::vector<u32> data_block(packet_size + 1, 0);
    data_block[0] = 0x6875000eu;
    const size_t marker_len = len + 1;
    std::memcpy(&data_block[1], marker, marker_len);
    std::memcpy(reinterpret_cast<u8*>(&data_block[1]) + marker_len + 8, &color, sizeof(color));
    return {data_block, packet_size};
}

int main() {
    // 1. Standard short marker
    {
        auto [blk, cnt] = build_gnm_color_marker("PassA", 0xFF112233u);
        auto res = parse_color_marker(blk.data(), cnt);
        assert(res.label == "PassA");
        assert(res.color == 0xFF112233u);
    }
    // 2. Empty marker
    {
        auto [blk, cnt] = build_gnm_color_marker("", 0xAABBCCDDu);
        auto res = parse_color_marker(blk.data(), cnt);
        assert(res.label.empty());
        assert(res.color == 0xAABBCCDDu);
    }
    // 3. Longer unaligned marker
    {
        auto [blk, cnt] = build_gnm_color_marker("ShadowCascade01", 0x12345678u);
        auto res = parse_color_marker(blk.data(), cnt);
        assert(res.label == "ShadowCascade01");
        assert(res.color == 0x12345678u);
    }
    // 4. Truncated count == 1 packet (4 payload bytes, no room for color) must not OOB.
    {
        std::vector<u32> blk = {0x6875000eu, 0x44434241u}; // "ABCD", no NUL
        auto res = parse_color_marker(blk.data(), 1);
        assert(res.label == "ABCD");
        assert(res.color == 0u);
    }
    return 0;
}
"""
        compile_and_run_cpp(self, code, "test_debug_color_marker", std="c++23")


if __name__ == "__main__":
    unittest.main()
