// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit tests for PipelineCache::ScopedClaim RAII release, concurrent claim handoff, and driver-DLL VEH fault filtering (#667).
// How it fits: Built as pipeline-cache-claims-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp and gpu/shim/common/assert.cpp.

#include "core/signals.h"
#include "shader_recompiler/frontend/decode.h"
#include "shader_recompiler/frontend/fetch_shader.h"
#include "video_core/renderer_vulkan/vk_pipeline_cache.h"

#include <atomic>
#include <cassert>
#include <chrono>
#include <csetjmp>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <latch>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <vector>

#include "bbport_toggles.h"
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#endif

extern "C" int bbgpu_fault_recover(int sig_or_code, void* context);
extern "C" bool bbgpu_fault_module_allows_recover(const void* fault_module,
                                                  const void* exe_module,
                                                  const void* self_module) noexcept;

namespace {

constexpr u32 EncodeSmrdLoadDwordx4(u32 sdst, u32 sbase_pair, u8 imm_offset) {
    // SMRD: [31:27]=0x18, [26:22]=op(2=S_LOAD_DWORDX4), [21:15]=sdst, [14:9]=sbase, [8]=imm(1), [7:0]=offset
    return (0x18u << 27) | (2u << 22) | ((sdst & 0x7Fu) << 15) | ((sbase_pair & 0x3Fu) << 9) |
           (1u << 8) | imm_offset;
}

constexpr u64 EncodeMtbufLoadFormatXyzw(u32 vdata, u32 vaddr, u32 srsrc_quad, u32 soffset,
                                        u32 dfmt, u32 nfmt, u32 inst_offset, bool idxen = true) {
    // MTBUF low dword: [31:26]=0x3A, [25:23]=nfmt, [22:19]=dfmt, [18:16]=op(3=XYZW), [13]=idxen, [11:0]=offset
    const u64 lo = (0x3Au << 26) | ((nfmt & 0x7u) << 23) | ((dfmt & 0xFu) << 19) | (3u << 16) |
                   ((idxen ? 1u : 0u) << 13) | (inst_offset & 0xFFFu);
    // MTBUF high dword: [63:56]=soffset, [52:48]=srsrc, [47:40]=vdata, [39:32]=vaddr
    const u64 hi = (static_cast<u64>(soffset & 0xFFu) << 24) |
                   (static_cast<u64>(srsrc_quad & 0x1Fu) << 16) |
                   (static_cast<u64>(vdata & 0xFFu) << 8) | static_cast<u64>(vaddr & 0xFFu);
    return lo | (hi << 32);
}

constexpr u32 EncodeVop2AddI32(u32 vdst, u32 src0, u32 vsrc1) {
    // VOP2: [31]=0, [30:25]=op(37=V_ADD_I32), [24:17]=vdst, [16:9]=vsrc1, [8:0]=src0
    return (37u << 25) | ((vdst & 0xFFu) << 17) | ((vsrc1 & 0xFFu) << 9) | (src0 & 0x1FFu);
}

constexpr u32 EncodeSop1SetpcB64(u32 ssrc0 = 0) {
    // SOP1: [31:23]=0x17D, [22:16]=sdst(0), [15:8]=op(32=S_SETPC_B64), [7:0]=ssrc0
    return (0x17Du << 23) | (32u << 8) | (ssrc0 & 0xFFu);
}

constexpr u32 EncodeSoppNop() {
    // SOPP: [31:23]=0x17F, [22:16]=op(0=S_NOP), [15:0]=0
    return (0x17Fu << 23);
}

constexpr u32 EncodeSop1MovB32Literal(u32 sdst = 0) {
    // SOP1 S_MOV_B32 sdst, literal (ssrc0 = 0xFF)
    return (0x17Du << 23) | ((sdst & 0x7Fu) << 16) | (3u << 8) | 0xFFu;
}

struct GuardedBuffer {
    long page_size = 0;
    u8* base = nullptr;
    u8* guard = nullptr;

    GuardedBuffer() {
#ifdef _WIN32
        SYSTEM_INFO si{};
        GetSystemInfo(&si);
        page_size = static_cast<long>(si.dwPageSize ? si.dwPageSize : 4096);
        void* mem = VirtualAlloc(nullptr, static_cast<SIZE_T>(page_size) * 2, MEM_RESERVE,
                                 PAGE_NOACCESS);
        assert(mem != nullptr);
        base = static_cast<u8*>(mem);
        guard = base + page_size;
        void* committed =
            VirtualAlloc(base, static_cast<SIZE_T>(page_size), MEM_COMMIT, PAGE_READWRITE);
        assert(committed == base);
#else
        page_size = sysconf(_SC_PAGESIZE);
        assert(page_size >= 4096);
        void* mem = mmap(nullptr, static_cast<size_t>(page_size) * 2, PROT_READ | PROT_WRITE,
                         MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        assert(mem != MAP_FAILED);
        base = static_cast<u8*>(mem);
        guard = base + page_size;
        const int rc = mprotect(guard, static_cast<size_t>(page_size), PROT_NONE);
        assert(rc == 0);
#endif
    }

    ~GuardedBuffer() {
        if (base) {
#ifdef _WIN32
            VirtualFree(base, 0, MEM_RELEASE);
#else
            munmap(base, static_cast<size_t>(page_size) * 2);
#endif
        }
    }

    GuardedBuffer(const GuardedBuffer&) = delete;
    GuardedBuffer& operator=(const GuardedBuffer&) = delete;

    u32* EndWords() const {
        return reinterpret_cast<u32*>(guard);
    }
};

void TestGcnCodeSliceGuardPage() {
    GuardedBuffer guarded;
    u32* const end = guarded.EndWords();

    // 1a. Odd-tail direct 64-bit read right at the PROT_NONE guard boundary must not read past end.
    {
        end[-1] = 0xCAFEBABEu;
        Shader::Gcn::GcnCodeSlice slice(end - 1, end);
        assert(!slice.atEnd());
        assert(slice.at(0) == 0xCAFEBABEu);
        assert(slice.at(1) == 0u);
        const u64 val = slice.readu64();
        assert(val == 0u);
        assert(slice.atEnd());
        assert(slice.position() == end);
        // Subsequent reads at end remain clamped without touching the guard page.
        assert(slice.readu32() == 0u);
        assert(slice.readu64() == 0u);
        assert(slice.atEnd());
        assert(slice.position() == end);
    }

    // 1b. Decoding a truncated 64-bit MTBUF instruction at end - 1 terminates cleanly.
    {
        const u64 mtbuf = EncodeMtbufLoadFormatXyzw(4, 0, 2, 128, 14, 7, 0);
        end[-2] = EncodeSoppNop();
        end[-1] = static_cast<u32>(mtbuf & 0xFFFFFFFFu);
        Shader::Gcn::GcnCodeSlice slice(end - 2, end);
        Shader::Gcn::GcnDecodeContext decoder;
        u32 decoded = 0;
        while (!slice.atEnd()) {
            (void)decoder.decodeInstruction(slice);
            ++decoded;
            assert(decoded <= 2);
        }
        assert(decoded == 2);
        assert(slice.atEnd());
        assert(slice.position() == end);
    }

    // 1c. Decoding a 32-bit instruction with a missing trailing literal at end - 1 terminates cleanly.
    {
        end[-1] = EncodeSop1MovB32Literal(0);
        Shader::Gcn::GcnCodeSlice slice(end - 1, end);
        Shader::Gcn::GcnDecodeContext decoder;
        (void)decoder.decodeInstruction(slice);
        assert(slice.atEnd());
        assert(slice.position() == end);
    }
}

Shader::Info MakeFetchInfo(std::array<u32, 16>& ud, const void* code_ptr) {
    ud.fill(0);
    std::memcpy(&ud[0], &code_ptr, sizeof(code_ptr));
    Shader::Info info{};
    info.sw_stage = Shader::SwStage::Vertex;
    info.hw_stage = Shader::HwStage::Vertex;
    info.has_fetch_shader = true;
    info.fetch_shader_sgpr_base = 0;
    info.user_data = ud;
    return info;
}

void TestParseFetchShaderGuards() {
    std::array<u32, 16> ud{};

    // 2a. Null pointer -> std::nullopt.
    {
        const auto info = MakeFetchInfo(ud, nullptr);
        assert(!Shader::Gcn::ParseFetchShader(info).has_value());
    }

    // 2b. Misaligned pointers -> std::nullopt.
    {
        alignas(16) u32 dummy[8]{EncodeSop1SetpcB64()};
        for (uintptr_t misalign : {uintptr_t{1}, uintptr_t{2}, uintptr_t{3}}) {
            const auto* bad_ptr =
                reinterpret_cast<const void*>(reinterpret_cast<uintptr_t>(dummy) + misalign);
            const auto info = MakeFetchInfo(ud, bad_ptr);
            assert(!Shader::Gcn::ParseFetchShader(info).has_value());
        }
    }

    // 2c. Zeroed memory: 1024 zero dwords -> std::nullopt, AND 512 zero dwords placed directly
    // before a PROT_NONE guard page must return std::nullopt without reading dword 512!
    {
        std::vector<u32> zeroes(1024, 0u);
        const auto info = MakeFetchInfo(ud, zeroes.data());
        assert(!Shader::Gcn::ParseFetchShader(info).has_value());

        GuardedBuffer guarded;
        u32* const end = guarded.EndWords();
        u32* const start = end - 512;
        std::memset(start, 0, 512 * sizeof(u32));
        const auto guarded_info = MakeFetchInfo(ud, start);
        assert(!Shader::Gcn::ParseFetchShader(guarded_info).has_value());
    }

    // 2d. OOB ScalarMemRd dst SGPR (>= 104) -> std::nullopt without stack smash.
    for (u32 bad_sdst : {104u, 120u, 127u}) {
        const u32 program[] = {
            EncodeSmrdLoadDwordx4(bad_sdst, 1, 0),
            EncodeSop1SetpcB64(),
        };
        const auto info = MakeFetchInfo(ud, program);
        assert(!Shader::Gcn::ParseFetchShader(info).has_value());
    }

    // 2e. OOB VectorMemBufFmt src[2].code * 4 (>= 104, i.e. srsrc_quad >= 26) -> std::nullopt.
    for (u32 bad_srsrc_quad : {26u, 28u, 31u}) {
        const u64 mtbuf = EncodeMtbufLoadFormatXyzw(4, 0, bad_srsrc_quad, 128, 14, 7, 0);
        const u32 program[] = {
            EncodeSmrdLoadDwordx4(8, 1, 0),
            static_cast<u32>(mtbuf & 0xFFFFFFFFu),
            static_cast<u32>(mtbuf >> 32),
            EncodeSop1SetpcB64(),
        };
        const auto info = MakeFetchInfo(ud, program);
        assert(!Shader::Gcn::ParseFetchShader(info).has_value());
    }

    // 2f. Invalid V_ADD_I32 dst VGPR (not 0 or 3) -> std::nullopt instead of UNREACHABLE abort.
    for (u32 bad_vgpr : {1u, 2u, 4u, 17u}) {
        const u32 program[] = {
            EncodeVop2AddI32(bad_vgpr, 12, 0),
            EncodeSop1SetpcB64(),
        };
        const auto info = MakeFetchInfo(ud, program);
        assert(!Shader::Gcn::ParseFetchShader(info).has_value());
    }

    // 2g. Valid synthetic fetch shader: S_LOAD_DWORDX4 + V_ADD_I32 (v0, v3) +
    // TBUFFER_LOAD_FORMAT_XYZW + S_SETPC_B64 -> parses expected attribute & offsets.
    {
        const u64 mtbuf = EncodeMtbufLoadFormatXyzw(
            /*vdata=*/4, /*vaddr=*/0, /*srsrc_quad=*/2, /*soffset=*/128, /*dfmt=*/14, /*nfmt=*/7,
            /*inst_offset=*/16);
        const u32 program[] = {
            EncodeSmrdLoadDwordx4(/*sdst=*/8, /*sbase_pair=*/1, /*imm_offset=*/4),
            EncodeVop2AddI32(/*vdst=*/0, /*src0=*/12, /*vsrc1=*/0),
            EncodeVop2AddI32(/*vdst=*/3, /*src0=*/13, /*vsrc1=*/3),
            static_cast<u32>(mtbuf & 0xFFFFFFFFu),
            static_cast<u32>(mtbuf >> 32),
            EncodeSop1SetpcB64(),
        };
        const auto info = MakeFetchInfo(ud, program);
        const auto parsed = Shader::Gcn::ParseFetchShader(info);
        assert(parsed.has_value());
        assert(parsed->vertex_offset_sgpr == 12);
        assert(parsed->instance_offset_sgpr == 13);
        assert(parsed->attributes.size() == 1);
        const auto& attr = parsed->attributes[0];
        assert(attr.semantic == 0);
        assert(attr.dest_vgpr == 4);
        assert(attr.num_elements == 4);
        assert(attr.sgpr_base == 2);
        assert(attr.dword_offset == 4);
        assert(attr.inst_offset == 16);
        assert(attr.instance_data == 0);
        assert(attr.data_format == 14);
        assert(attr.num_format == 7);
    }
}

void TestScopedClaimAndFaultRecovery() {
    static_assert(std::is_same_v<decltype(Vulkan::Program::last_used), std::atomic<size_t>>);

    constexpr u64 kClaimId = 0x00000000d701fef2ull;
    Vulkan::ClaimTracker tracker;

    // 3a. Multi-threaded contention where the worker faults via siglongjmp:
    // runtime_fault_recover is restored to nullptr and the waiting GPU thread acquires the claim.
    {
        std::latch worker_claimed{1};
        std::atomic<bool> gpu_entering{false};
        std::atomic<bool> gpu_acquired{false};
        std::atomic<bool> worker_clean_after_fault{false};

        std::thread worker([&] {
            assert(runtime_fault_recover == nullptr);
            bool recovered = false;
            {
                Vulkan::ScopedClaim claim{tracker, kClaimId};
                assert(tracker.IsClaimed(kClaimId));
                worker_claimed.count_down();

                while (!gpu_entering.load(std::memory_order_acquire)) {
                    std::this_thread::yield();
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(15));

                sigjmp_buf recover;
                Vulkan::ScopedFaultRecovery fault_guard;
                if (sigsetjmp(recover, 0)) {
                    fault_guard.Disarm();
                    assert(runtime_fault_recover == nullptr);
                    recovered = true;
                } else {
                    fault_guard.Arm(&recover);
                    assert(runtime_fault_recover == &recover);
                    {
                        // SuspendFaultRecovery must temporarily disarm during mutex/driver work.
                        Vulkan::SuspendFaultRecovery suspended;
                        assert(runtime_fault_recover == nullptr);
                    }
                    assert(runtime_fault_recover == &recover);
                    // Simulate speculative fault recovery (longjmp out while claim is held).
#ifdef _WIN32
                    bb_longjmp(*runtime_fault_recover, 1);
#else
                    siglongjmp(*runtime_fault_recover, 1);
#endif
                }
            }
            worker_clean_after_fault.store(recovered && runtime_fault_recover == nullptr,
                                           std::memory_order_release);
        });

        std::thread gpu_thread([&] {
            worker_claimed.wait();
            gpu_entering.store(true, std::memory_order_release);
            const auto t0 = std::chrono::steady_clock::now();
            {
                Vulkan::ScopedClaim claim{tracker, kClaimId};
                const auto waited_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                                           std::chrono::steady_clock::now() - t0)
                                           .count();
                assert(waited_ms < 900);
                assert(tracker.IsClaimed(kClaimId));
                gpu_acquired.store(true, std::memory_order_release);
            }
        });

        worker.join();
        gpu_thread.join();
        assert(worker_clean_after_fault.load(std::memory_order_acquire));
        assert(gpu_acquired.load(std::memory_order_acquire));
        assert(!tracker.IsClaimed(kClaimId));
    }

    // 3b. Multi-threaded contention where the worker throws a C++ exception:
    // runtime_fault_recover is restored to nullptr and the waiting GPU thread acquires the claim.
    {
        std::latch worker_claimed{1};
        std::atomic<bool> gpu_entering{false};
        std::atomic<bool> gpu_acquired{false};
        std::atomic<bool> caught_cleanly{false};

        std::thread worker([&] {
            try {
                Vulkan::ScopedClaim claim{tracker, kClaimId};
                worker_claimed.count_down();
                while (!gpu_entering.load(std::memory_order_acquire)) {
                    std::this_thread::yield();
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(15));

                sigjmp_buf recover;
                Vulkan::ScopedFaultRecovery fault_guard{&recover};
                assert(runtime_fault_recover == &recover);
                throw std::runtime_error("synthetic worker failure");
            } catch (const std::runtime_error&) {
                caught_cleanly.store(runtime_fault_recover == nullptr, std::memory_order_release);
            }
        });

        std::thread gpu_thread([&] {
            worker_claimed.wait();
            gpu_entering.store(true, std::memory_order_release);
            Vulkan::ScopedClaim claim{tracker, kClaimId};
            assert(tracker.IsClaimed(kClaimId));
            gpu_acquired.store(true, std::memory_order_release);
        });

        worker.join();
        gpu_thread.join();
        assert(caught_cleanly.load(std::memory_order_acquire));
        assert(gpu_acquired.load(std::memory_order_acquire));
        assert(!tracker.IsClaimed(kClaimId));
    }

    // 3c. Move semantics and explicit Release() on ScopedClaim.
    {
        Vulkan::ScopedClaim c1{tracker, kClaimId};
        assert(tracker.IsClaimed(kClaimId));
        Vulkan::ScopedClaim c2{std::move(c1)};
        assert(tracker.IsClaimed(kClaimId));
        c2.Release();
        assert(!tracker.IsClaimed(kClaimId));
    }
}

void TestFaultModuleOwnershipPredicate() {
    const void* const exe_mod = reinterpret_cast<const void*>(uintptr_t{0x00007FF600100000ull});
    const void* const self_mod = reinterpret_cast<const void*>(uintptr_t{0x00007FF810000000ull});
    const void* const driver_dll = reinterpret_cast<const void*>(uintptr_t{0x00007FF920000000ull});

    // Unowned JIT code (e.g. Xbyak SRT walker) has no module handle -> allowed to recover.
    assert(bbgpu_fault_module_allows_recover(nullptr, exe_mod, self_mod));
    // Fault in the main executable -> allowed to recover.
    assert(bbgpu_fault_module_allows_recover(exe_mod, exe_mod, self_mod));
    // Fault in bbgpu's own module -> allowed to recover.
    assert(bbgpu_fault_module_allows_recover(self_mod, exe_mod, self_mod));
    // Static-link case where self_mod == exe_mod -> allowed for exe_mod, rejected for driver DLL.
    assert(bbgpu_fault_module_allows_recover(exe_mod, exe_mod, exe_mod));
    assert(!bbgpu_fault_module_allows_recover(driver_dll, exe_mod, exe_mod));
    // Fault inside an external driver DLL (e.g. nvoglv64.dll / vulkan-1.dll) -> MUST NOT hijack!
    assert(!bbgpu_fault_module_allows_recover(driver_dll, exe_mod, self_mod));
    assert(!bbgpu_fault_module_allows_recover(driver_dll, nullptr, nullptr));
}

thread_local std::vector<int> g_order_log;

bool AvHandlerPrio30(void*, void*) {
    g_order_log.push_back(30);
    return false;
}
bool AvHandlerPrio10(void*, void*) {
    g_order_log.push_back(10);
    return false;
}
bool AvHandlerPrio20Stop(void*, void*) {
    g_order_log.push_back(20);
    return true;
}
bool AvHandlerNoopA(void*, void*) {
    return false;
}
bool AvHandlerNoopB(void*, void*) {
    return false;
}
bool AvHandlerCatch(void*, void* addr) {
    return addr == reinterpret_cast<void*>(uintptr_t{0xABCD});
}

bool IllHandlerPrio50(void*) {
    g_order_log.push_back(50);
    return false;
}
bool IllHandlerPrio5Stop(void*) {
    g_order_log.push_back(5);
    return true;
}

void TestSignalDispatchPriorityAndConcurrency() {
    Core::SignalDispatch dispatch;

    // 5a. Priority ordering and short-circuiting on true return.
    dispatch.RegisterAccessViolationHandler(&AvHandlerPrio30, 30);
    dispatch.RegisterAccessViolationHandler(&AvHandlerPrio10, 10);
    dispatch.RegisterAccessViolationHandler(&AvHandlerPrio20Stop, 20);

    g_order_log.clear();
    assert(dispatch.DispatchAccessViolation(nullptr, nullptr));
    assert((g_order_log == std::vector<int>{10, 20}));

    dispatch.RegisterIllegalInstructionHandler(&IllHandlerPrio50, 50);
    dispatch.RegisterIllegalInstructionHandler(&IllHandlerPrio5Stop, 5);
    g_order_log.clear();
    assert(dispatch.DispatchIllegalInstruction(nullptr));
    assert((g_order_log == std::vector<int>{5}));

    dispatch.RemoveHandlers();
    g_order_log.clear();
    assert(!dispatch.DispatchAccessViolation(nullptr, nullptr));
    assert(!dispatch.DispatchIllegalInstruction(nullptr));
    assert(g_order_log.empty());

    // 5b. Concurrent registration, removal, and dispatch across threads without data races.
    std::atomic<bool> stop{false};
    std::vector<std::thread> readers;
    for (int t = 0; t < 4; ++t) {
        readers.emplace_back([&] {
            while (!stop.load(std::memory_order_relaxed)) {
                (void)dispatch.DispatchAccessViolation(
                    nullptr, reinterpret_cast<void*>(uintptr_t{0xABCD}));
                (void)dispatch.DispatchAccessViolation(nullptr, nullptr);
                (void)dispatch.DispatchIllegalInstruction(nullptr);
            }
        });
    }

    std::vector<std::thread> writers;
    for (int t = 0; t < 2; ++t) {
        writers.emplace_back([&, t] {
            for (int iter = 0; iter < 2000; ++iter) {
                dispatch.RegisterAccessViolationHandler(&AvHandlerNoopA, 20 + u32(t));
                dispatch.RegisterAccessViolationHandler(&AvHandlerCatch, 5);
                dispatch.RegisterAccessViolationHandler(&AvHandlerNoopB, 1);
                if ((iter & 31) == 0 && t == 0) {
                    dispatch.RemoveHandlers();
                }
            }
        });
    }

    for (auto& w : writers) {
        w.join();
    }
    stop.store(true, std::memory_order_relaxed);
    for (auto& r : readers) {
        r.join();
    }

    // 5c. Non-dropping concurrent insert check (BLOCKER-1 regression):
    // A persistent low-precedence catch handler (priority 50) must NEVER be dropped while writers
    // insert higher-precedence non-matching handlers ahead of it.
    dispatch.RemoveHandlers();
    dispatch.RegisterAccessViolationHandler(&AvHandlerCatch, 50);
    {
        std::atomic<bool> stop_insert{false};
        std::vector<std::thread> insert_readers;
        for (int t = 0; t < 4; ++t) {
            insert_readers.emplace_back([&] {
                while (!stop_insert.load(std::memory_order_relaxed)) {
                    const bool caught = dispatch.DispatchAccessViolation(
                        nullptr, reinterpret_cast<void*>(uintptr_t{0xABCD}));
                    assert(caught);
                }
            });
        }
        std::thread insert_writer([&] {
            for (u32 iter = 0; iter < 4000; ++iter) {
                const u32 prio = 1u + (iter % 14u);
                dispatch.RegisterAccessViolationHandler((iter & 1u) ? &AvHandlerNoopA : &AvHandlerNoopB, prio);
            }
        });
        insert_writer.join();
        stop_insert.store(true, std::memory_order_relaxed);
        for (auto& r : insert_readers) {
            r.join();
        }
    }

    // Final deterministic check after concurrent churn.
    dispatch.RemoveHandlers();
    dispatch.RegisterAccessViolationHandler(&AvHandlerPrio30, 30);
    dispatch.RegisterAccessViolationHandler(&AvHandlerPrio10, 10);
    g_order_log.clear();
    assert(!dispatch.DispatchAccessViolation(nullptr, nullptr));
    assert((g_order_log == std::vector<int>{10, 30}));
}

} // namespace

int main() {
    TestGcnCodeSliceGuardPage();
    TestParseFetchShaderGuards();
    TestScopedClaimAndFaultRecovery();
    TestFaultModuleOwnershipPredicate();
    TestSignalDispatchPriorityAndConcurrency();
    std::printf("test_pipeline_cache_claims: ALL TESTS PASSED\n");
    return 0;
}
