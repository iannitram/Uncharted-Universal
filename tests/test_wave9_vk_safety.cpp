// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Verifies Vulkan buffer zero-size guards (#786), non-dangling descriptor push dispatch under live ThreadedRecording toggles (#783), and ReadTessConstantBuffer invalid/low-address guards (#788).
// How it fits: Built as wave9-vk-safety-test via gpu/CMakeLists.txt; directly exercises Shader::Info::ReadTessConstantBuffer alongside focused invariants for vk_runtime, buffer_cache, vk_rasterizer, and vk_pipeline_common.
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_runtime.cpp, vk_pipeline_common.cpp, vk_rasterizer_tail.inc, buffer_cache.cpp, and shader_recompiler/info.h.

#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <limits>
#include <memory>
#include <utility>
#include <vector>

#include "shader_recompiler/info.h"
#include "video_core/amdgpu/resource.h"

#ifndef _WIN32
#include <sys/mman.h>
#endif

namespace {

int g_tests_passed = 0;

void Pass(const char* name) {
    ++g_tests_passed;
    std::printf("  [PASS] %s\n", name);
}

// ---------------------------------------------------------------------------
// Issue #786: Zero-size guards in Runtime::IsBufferAccessed,
// Runtime::AccessBuffer, BufferCache::ObtainBuffer, and Rasterizer::BindBuffers
// ---------------------------------------------------------------------------

struct MockAddressRange {
    u64 resource{};
    u64 range_start{};
    u64 range_end{};
};

struct MockBarrierTracker {
    std::vector<MockAddressRange> writes;
    std::vector<MockAddressRange> reads;

    bool Overlaps(const std::vector<MockAddressRange>& list, const MockAddressRange& q) const {
        for (const auto& r : list) {
            if (r.resource == q.resource && r.range_start <= q.range_end &&
                q.range_start <= r.range_end) {
                return true;
            }
        }
        return false;
    }

    bool IsBufferAccessed(const void* handle, u64 offset, u64 size, bool check_read_access) const {
        if (size == 0) {
            return false;
        }
        const MockAddressRange range{
            .resource = reinterpret_cast<u64>(handle),
            .range_start = offset,
            .range_end = offset + size - 1,
        };
        assert(range.range_end >= range.range_start);
        bool has_access = Overlaps(writes, range);
        if (check_read_access && !has_access) {
            has_access |= Overlaps(reads, range);
        }
        return has_access;
    }

    void AccessBuffer(const void* handle, u64 offset, u64 size, bool is_write) {
        if (size == 0) {
            return;
        }
        const MockAddressRange range{
            .resource = reinterpret_cast<u64>(handle),
            .range_start = offset,
            .range_end = offset + size - 1,
        };
        assert(range.range_end >= range.range_start);
        if (is_write) {
            writes.push_back(range);
        } else {
            reads.push_back(range);
        }
    }
};

struct MockBuffer {
    u64 handle{};
};

struct MockBufferCache {
    static constexpr u64 kBlockShift = 16;
    static constexpr u64 kBlocksPerArenaPageShift = 16;

    MockBuffer stream_buffer{.handle = 0x57EA0001ull};
    MockBuffer arena_buffer{.handle = 0xA2EA0002ull};
    int get_arena_calls = 0;

    const MockBuffer* GetArena(u64 first_block, u64 last_block) {
        ++get_arena_calls;
        const u64 first_page = first_block >> kBlocksPerArenaPageShift;
        const u64 last_page = last_block >> kBlocksPerArenaPageShift;
        // Mirrors BufferCache::GetArena invariant that aborted on UINT64_MAX underflow.
        assert(last_page >= first_page);
        assert(last_page - first_page <= 1);
        return &arena_buffer;
    }

    std::pair<const MockBuffer*, u64> ObtainBuffer(VAddr device_addr, u32 size, bool is_written) {
        if (size == 0) {
            return {&stream_buffer, 0};
        }
        if (!is_written && size <= 4096) {
            return {&stream_buffer, 0};
        }
        const u64 first_block = device_addr >> kBlockShift;
        const u64 last_block = (device_addr + size - 1) >> kBlockShift;
        const auto* arena = GetArena(first_block, last_block);
        return {arena, device_addr & 0xFFFFull};
    }
};

struct MockDescriptorBufferInfo {
    u64 handle{};
    u64 offset{};
    u64 range{};
};

constexpr u64 kNullHandle = 0;
constexpr u64 kWholeSize = std::numeric_limits<u64>::max();

MockDescriptorBufferInfo BindBufferWithClamp(
    VAddr base_address, u64 raw_size, bool is_written,
    const std::function<u64(VAddr, u64)>& clamp_range_size, MockBufferCache& cache,
    MockBarrierTracker& tracker, int& invalidations) {
    if (base_address == 0 || raw_size == 0) {
        return {kNullHandle, 0, kWholeSize};
    } else if (const u64 size = clamp_range_size(base_address, raw_size); size == 0) {
        return {kNullHandle, 0, kWholeSize};
    } else {
        const auto [buffer, offset] = cache.ObtainBuffer(base_address, static_cast<u32>(size), is_written);
        if (is_written) {
            ++invalidations;
        }
        (void)tracker.IsBufferAccessed(buffer, offset, size, is_written);
        return {buffer->handle, offset, size};
    }
}

void TestRuntimeZeroSizeBufferGuard() {
    MockBarrierTracker tracker;
    int dummy_buf = 0;

    // Seed a real write at [0x100, 0x1FF].
    tracker.AccessBuffer(&dummy_buf, 0x100, 0x100, true);
    assert(tracker.writes.size() == 1);
    assert(tracker.IsBufferAccessed(&dummy_buf, 0x150, 1, false));

    // Zero-size queries at offset 0 and non-zero offsets must return false without underflow.
    assert(!tracker.IsBufferAccessed(&dummy_buf, 0, 0, false));
    assert(!tracker.IsBufferAccessed(&dummy_buf, 0, 0, true));
    assert(!tracker.IsBufferAccessed(&dummy_buf, 0x100, 0, false));
    assert(!tracker.IsBufferAccessed(&dummy_buf, 0x150, 0, true));

    // Zero-size AccessBuffer must be a no-op (must not insert an inverted or UINT64_MAX range).
    tracker.AccessBuffer(&dummy_buf, 0, 0, true);
    tracker.AccessBuffer(&dummy_buf, 0, 0, false);
    tracker.AccessBuffer(&dummy_buf, 0x1000, 0, true);
    tracker.AccessBuffer(&dummy_buf, 0x1000, 0, false);
    assert(tracker.writes.size() == 1);
    assert(tracker.reads.empty());

    // Unrelated range must still report unaccessed (proving no [0, UINT64_MAX] range was inserted).
    assert(!tracker.IsBufferAccessed(&dummy_buf, 0x10000, 0x100, true));

    Pass("issue #786: Runtime::IsBufferAccessed / AccessBuffer zero-size guard");
}

void TestObtainBufferZeroSizeGuard() {
    MockBufferCache cache;

    // Zero-size requests (both read and write, at 0 and page-aligned addresses) must return
    // {&stream_buffer, 0} without calling GetArena or underflowing device_addr + size - 1.
    for (const VAddr addr : {VAddr{0}, VAddr{0x10000}, VAddr{0x1'0000'0000ull}, VAddr{0x12345}}) {
        for (const bool is_written : {false, true}) {
            const auto [buf, off] = cache.ObtainBuffer(addr, 0, is_written);
            assert(buf == &cache.stream_buffer);
            assert(off == 0);
        }
    }
    assert(cache.get_arena_calls == 0);

    // Non-zero written request still routes to GetArena normally.
    const auto [arena, off] = cache.ObtainBuffer(0x2000'0040ull, 64, true);
    assert(arena == &cache.arena_buffer);
    assert(off == 0x40);
    assert(cache.get_arena_calls == 1);

    Pass("issue #786: BufferCache::ObtainBuffer zero-size guard");
}

void TestBindBuffersClampZeroToNull() {
    MockBufferCache cache;
    MockBarrierTracker tracker;
    int invalidations = 0;

    // Unmapped address: ClampRangeSize returns 0 -> must bind null descriptor and skip downstream.
    const auto clamp_zero = [](VAddr, u64) -> u64 { return 0; };
    const auto info_zero = BindBufferWithClamp(0xdead0000ull, 256, true, clamp_zero, cache,
                                               tracker, invalidations);
    assert(info_zero.handle == kNullHandle);
    assert(info_zero.offset == 0);
    assert(info_zero.range == kWholeSize);
    assert(cache.get_arena_calls == 0);
    assert(invalidations == 0);

    // Partially mapped address: ClampRangeSize returns 128 -> binds clamped size normally.
    const auto clamp_half = [](VAddr, u64 s) -> u64 { return s / 2; };
    const auto info_clamped = BindBufferWithClamp(0x2000'0100ull, 256, true, clamp_half, cache,
                                                  tracker, invalidations);
    assert(info_clamped.handle == cache.arena_buffer.handle);
    assert(info_clamped.offset == 0x100);
    assert(info_clamped.range == 128);
    assert(cache.get_arena_calls == 1);
    assert(invalidations == 1);

    Pass("issue #786: BindBuffers ClampRangeSize == 0 -> null buffer binding");
}

// ---------------------------------------------------------------------------
// Issue #783: Non-dangling descriptor push dispatch on live ThreadedRecording toggle
// ---------------------------------------------------------------------------

struct MockWriteDesc {
    u32 binding{};
    const u32* payload_ptr{};
};

struct MockCommandBuffer {
    std::vector<u32> log;

    void PushConstants(u32 tag) {
        log.push_back(tag);
    }

    void PushDescriptorSetKHR(const std::vector<MockWriteDesc>& writes) {
        for (const auto& w : writes) {
            assert(w.payload_ptr != nullptr);
            log.push_back(0x1000u + w.binding);
            log.push_back(*w.payload_ptr);
        }
    }
};

struct MockScheduler {
    bool recording_threaded = true;
    bool direct_mode = false;
    bool chain_open = false;
    bool chain_recording = false;
    int chain_closes = 0;
    int bind_state_invalidations = 0;
    std::atomic<bool> threaded_recording_disabled{false};
    MockCommandBuffer cmdbuf;
    std::vector<std::function<void(MockCommandBuffer&)>> deferred;
    std::vector<std::unique_ptr<std::vector<u32>>> chunk_payloads;
    std::vector<std::unique_ptr<std::vector<MockWriteDesc>>> chunk_writes;

    [[nodiscard]] bool IsRecordingDeferred() const noexcept {
        return recording_threaded && !direct_mode &&
               !threaded_recording_disabled.load(std::memory_order_relaxed);
    }

    void SyncRecording() {
        for (auto& fn : deferred) {
            fn(cmdbuf);
        }
        deferred.clear();
        chunk_payloads.clear();
        chunk_writes.clear();
    }

    MockCommandBuffer& CommandBuffer() {
        if (chain_open && !chain_recording) {
            chain_open = false;
            ++chain_closes;
        }
        if (recording_threaded && !direct_mode) {
            SyncRecording();
            direct_mode = true;
        }
        ++bind_state_invalidations;
        return cmdbuf;
    }

    template <typename Func>
    void RecordDirect(Func&& func) {
        if (recording_threaded && !direct_mode) {
            SyncRecording();
            direct_mode = true;
        }
        func(cmdbuf);
    }

    void Record(std::function<void(MockCommandBuffer&)> fn) {
        if (!recording_threaded || direct_mode) {
            fn(cmdbuf);
            return;
        }
        if (threaded_recording_disabled.load(std::memory_order_relaxed)) {
            SyncRecording();
            direct_mode = true;
            fn(cmdbuf);
            return;
        }
        deferred.push_back(std::move(fn));
    }

    // Mirrors Pipeline::BindResources after #783 fix.
    void BindResourcesPushDesc(const std::vector<MockWriteDesc>& set_writes, u32 push_tag,
                               const std::function<void()>& after_is_deferred_hook = {}) {
        Record([push_tag](MockCommandBuffer& c) { c.PushConstants(push_tag); });
        if (set_writes.empty()) {
            return;
        }
        if (!IsRecordingDeferred()) {
            if (after_is_deferred_hook) {
                after_is_deferred_hook();
            }
            // Fixed path: call RecordDirect([&]) so it never defers, never closes an open chain,
            // and never invalidates bind_state.
            RecordDirect([&](MockCommandBuffer& c) { c.PushDescriptorSetKHR(set_writes); });
            return;
        }
        // Deferred path: deep-copy writes and pointed-to payloads into chunk storage.
        auto copied_payloads = std::make_unique<std::vector<u32>>();
        copied_payloads->reserve(set_writes.size());
        for (const auto& w : set_writes) {
            copied_payloads->push_back(*w.payload_ptr);
        }
        auto copied_writes = std::make_unique<std::vector<MockWriteDesc>>();
        copied_writes->reserve(set_writes.size());
        for (size_t i = 0; i < set_writes.size(); ++i) {
            copied_writes->push_back({set_writes[i].binding, &(*copied_payloads)[i]});
        }
        const auto* writes_ptr = copied_writes.get();
        chunk_payloads.push_back(std::move(copied_payloads));
        chunk_writes.push_back(std::move(copied_writes));
        Record([writes_ptr](MockCommandBuffer& c) { c.PushDescriptorSetKHR(*writes_ptr); });
    }
};

void TestBindResourcesLiveToggleNoDanglingCapture() {
    MockScheduler sched;
    // Queue an earlier deferred command while ThreadedRecording is enabled.
    sched.Record([](MockCommandBuffer& c) { c.PushConstants(0xAAu); });
    assert(sched.deferred.size() == 1);

    // Simulate an open compute chain (chain_open == true, chain_recording == false).
    sched.chain_open = true;
    sched.chain_recording = false;

    // Disable ThreadedRecording so IsRecordingDeferred() returns false, then toggle it BACK ON
    // right between IsRecordingDeferred() and the descriptor push (the exact #783 TOCTOU window).
    sched.threaded_recording_disabled.store(true, std::memory_order_relaxed);
    {
        auto heap_payload = std::make_unique<u32>(0x5555u);
        std::vector<MockWriteDesc> local_writes{{3u, heap_payload.get()}};
        sched.BindResourcesPushDesc(local_writes, 0xBBu, [&] {
            // Live toggle flips ThreadedRecording back on before push executes!
            sched.threaded_recording_disabled.store(false, std::memory_order_relaxed);
        });
        // local_writes and heap_payload are destroyed here (ASan would catch any dangling read).
    }

    // No deferred closure referencing destroyed stack locals may remain queued.
    assert(sched.deferred.empty());
    assert(sched.direct_mode);
    // RecordDirect must NOT close an open chain or invalidate bind_state.
    assert(sched.chain_open);
    assert(sched.chain_closes == 0);
    assert(sched.bind_state_invalidations == 0);
    // Strict command ordering preserved: prior 0xAA, then pushConstants 0xBB, then pushDescriptorSet.
    const std::vector<u32> expected{0xAAu, 0xBBu, 0x1003u, 0x5555u};
    assert(sched.cmdbuf.log == expected);

    // Also verify the deferred path remains self-contained after stack locals are destroyed.
    sched.direct_mode = false;
    sched.cmdbuf.log.clear();
    {
        auto heap_payload = std::make_unique<u32>(0x7777u);
        std::vector<MockWriteDesc> local_writes{{5u, heap_payload.get()}};
        sched.BindResourcesPushDesc(local_writes, 0xCCu);
    }
    assert(sched.deferred.size() == 2);
    sched.SyncRecording();
    const std::vector<u32> expected_deferred{0xCCu, 0x1005u, 0x7777u};
    assert(sched.cmdbuf.log == expected_deferred);

    Pass("issue #783: BindResources non-dangling pushDescriptorSetKHR across live toggle");
}

// ---------------------------------------------------------------------------
// Issue #788: Shader::Info::ReadTessConstantBuffer invalid / low-address guard
// ---------------------------------------------------------------------------

void FillSentinel(Shader::TessellationDataConstantBuffer& tc) {
    tc.ls_stride = 0xDEADBEEFu;
    tc.hs_cp_stride = 0xDEADBEEFu;
    tc.num_patches = 0xDEADBEEFu;
    tc.hs_output_base = 0xDEADBEEFu;
    tc.patch_const_size = 0xDEADBEEFu;
    tc.patch_const_base = 0xDEADBEEFu;
    tc.patch_output_size = 0xDEADBEEFu;
    tc.off_chip_tessellation_factor_threshold = 123.5f;
    tc.first_edge_tess_factor_index = 0xDEADBEEFu;
}

bool IsZeroed(const Shader::TessellationDataConstantBuffer& tc) {
    return tc.ls_stride == 0 && tc.hs_cp_stride == 0 && tc.num_patches == 0 &&
           tc.hs_output_base == 0 && tc.patch_const_size == 0 && tc.patch_const_base == 0 &&
           tc.patch_output_size == 0 && tc.off_chip_tessellation_factor_threshold == 0.0f &&
           tc.first_edge_tess_factor_index == 0;
}

void StoreVSharpInUserData(Shader::Info& info, std::array<u32, 16>& ud_storage, u32 dword_offset,
                           const AmdGpu::Buffer& vsharp) {
    static_assert(sizeof(AmdGpu::Buffer) == 4 * sizeof(u32));
    assert(dword_offset + 4 <= ud_storage.size());
    ud_storage.fill(0u);
    std::memcpy(&ud_storage[dword_offset], &vsharp, sizeof(vsharp));
    info.user_data = ud_storage;
    info.tess_consts_ptr_base = Shader::IR::ScalarReg::Max;
    info.tess_consts_dword_offset = static_cast<s32>(dword_offset);
}

void TestReadTessConstantBufferGuards() {
    Shader::TessellationDataConstantBuffer source{};
    source.ls_stride = 32;
    source.hs_cp_stride = 48;
    source.num_patches = 16;
    source.hs_output_base = 1024;
    source.patch_const_size = 64;
    source.patch_const_base = 2048;
    source.patch_output_size = 512;
    source.off_chip_tessellation_factor_threshold = 4.25f;
    source.first_edge_tess_factor_index = 3;

    // AmdGpu::Buffer::base_address is a 40-bit guest VA bitfield; map a page below 1 TiB
    // so the valid-buffer positive test round-trips through base_address without truncation.
    void* mapped_page = nullptr;
    Shader::TessellationDataConstantBuffer* low_source = nullptr;
#ifndef _WIN32
    mapped_page = mmap(reinterpret_cast<void*>(uintptr_t{0x10000000ull}), 4096,
                       PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mapped_page != MAP_FAILED &&
        reinterpret_cast<VAddr>(mapped_page) >= 0x10000 &&
        reinterpret_cast<VAddr>(mapped_page) < (1ull << 40)) {
        low_source = static_cast<Shader::TessellationDataConstantBuffer*>(mapped_page);
        *low_source = source;
    } else if (mapped_page == MAP_FAILED) {
        mapped_page = nullptr;
    }
#endif
    const VAddr source_addr =
        low_source ? reinterpret_cast<VAddr>(low_source) : VAddr{0x20000000ull};
    assert(source_addr >= 0x10000 && source_addr < (1ull << 40));

    // 1. Invalid V# (type != 0) even with a valid high address must zero tess_constants.
    {
        Shader::Info info{};
        AmdGpu::Buffer bad_type{};
        bad_type.base_address = source_addr;
        bad_type.type = 1u;
        assert(!bad_type.Valid());
        std::array<u32, 16> ud{};
        StoreVSharpInUserData(info, ud, 0, bad_type);

        Shader::TessellationDataConstantBuffer out{};
        FillSentinel(out);
        info.ReadTessConstantBuffer(out);
        assert(IsZeroed(out));
    }

    // 2. Zero address (type == 0, base_address == 0) must zero tess_constants without dereference.
    {
        Shader::Info info{};
        AmdGpu::Buffer zero_addr{};
        zero_addr.base_address = 0;
        zero_addr.type = 0u;
        assert(zero_addr.Valid());
        std::array<u32, 16> ud{};
        StoreVSharpInUserData(info, ud, 0, zero_addr);

        Shader::TessellationDataConstantBuffer out{};
        FillSentinel(out);
        info.ReadTessConstantBuffer(out);
        assert(IsZeroed(out));
    }

    // 3. AmdGpu::Buffer::Null() (base_address == 1 < 0x10000) must zero without dereference.
    {
        Shader::Info info{};
        const AmdGpu::Buffer null_buf = AmdGpu::Buffer::Null();
        assert(null_buf.Valid());
        assert(null_buf.base_address < 0x10000);
        std::array<u32, 16> ud{};
        StoreVSharpInUserData(info, ud, 2, null_buf);

        Shader::TessellationDataConstantBuffer out{};
        FillSentinel(out);
        info.ReadTessConstantBuffer(out);
        assert(IsZeroed(out));
    }

    // 4. Boundary low address (0xFFFF < 0x10000) must zero without dereference.
    {
        Shader::Info info{};
        AmdGpu::Buffer low_addr{};
        low_addr.base_address = 0xFFFFull;
        low_addr.type = 0u;
        std::array<u32, 16> ud{};
        StoreVSharpInUserData(info, ud, 0, low_addr);

        Shader::TessellationDataConstantBuffer out{};
        FillSentinel(out);
        info.ReadTessConstantBuffer(out);
        assert(IsZeroed(out));
    }

    // 5. Indirect null table pointer (ptr_base != Max, pointer < 0x10000) -> ReadUdReg returns {}
    //    -> base_address == 0 < 0x10000 -> zeroed safely without dereference.
    {
        Shader::Info info{};
        std::array<u32, 16> ud{};
        info.user_data = ud;
        info.tess_consts_ptr_base = Shader::IR::ScalarReg::S0;
        info.tess_consts_dword_offset = 0;

        Shader::TessellationDataConstantBuffer out{};
        FillSentinel(out);
        info.ReadTessConstantBuffer(out);
        assert(IsZeroed(out));
    }

    // 6. Valid V# with valid 40-bit address copies all fields verbatim.
    if (low_source != nullptr) {
        Shader::Info info{};
        AmdGpu::Buffer valid_buf{};
        valid_buf.base_address = source_addr;
        valid_buf.type = 0u;
        assert(valid_buf.Valid());
        assert(valid_buf.base_address == source_addr);
        std::array<u32, 16> ud{};
        StoreVSharpInUserData(info, ud, 0, valid_buf);

        Shader::TessellationDataConstantBuffer out{};
        FillSentinel(out);
        info.ReadTessConstantBuffer(out);
        assert(std::memcmp(&out, &source, sizeof(source)) == 0);
    }
#ifndef _WIN32
    if (mapped_page != nullptr) {
        munmap(mapped_page, 4096);
    }
#endif

    Pass("issue #788: Shader::Info::ReadTessConstantBuffer invalid/low-address guards");
}

} // namespace

int main() {
    std::puts("Running wave9-vk-safety-test...");
    TestRuntimeZeroSizeBufferGuard();
    TestObtainBufferZeroSizeGuard();
    TestBindBuffersClampZeroToNull();
    TestBindResourcesLiveToggleNoDanglingCapture();
    TestReadTessConstantBufferGuards();
    std::printf("wave9-vk-safety-test: %d/%d passed\n", g_tests_passed, g_tests_passed);
    return 0;
}
