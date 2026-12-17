// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for shader pipeline serialization/deserialization version checks and bounds validation (#890, #894).
// How it fits: Built as serdes-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_serialization.cpp and gpu/CMakeLists.txt.
// Unit tests for Serialization::Archive, Writer, and Reader (#890): exact-fit sizing,
// move construction, bounds checks, and zero partial mutation on failed TryRead.

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <string>
#include <type_traits>
#include <vector>

#include "common/serdes.h"

// Minimal standalone stubs for Common::Log / assert_fail_impl referenced by common/serdes.h.
void assert_fail_impl() {
    std::abort();
}
[[noreturn]] void unreachable_impl() {
    std::abort();
}
void assert_fail_debug_msg(const char*) {
    std::abort();
}
namespace Common::Log {
bool ShouldLog(spdlog::level) {
    return false;
}
void Write(std::string_view, spdlog::level, const char*, int, const char*, std::string&&) {}
} // namespace Common::Log

namespace {

struct NonTrivial {
    std::string label{"hello"};
    NonTrivial() = default;
    NonTrivial(const NonTrivial& other) : label(other.label) {}
    NonTrivial& operator=(const NonTrivial& other) {
        label = other.label;
        return *this;
    }
    ~NonTrivial() {}
};
static_assert(!std::is_trivially_copyable_v<NonTrivial>);

template <typename T>
concept CanTryRead = requires(Serialization::Reader& r, T& v) { r.TryRead(v); };

void TestExactFitAllocAndPreallocatedGrow() {
    // 1. Exact-fit pre-allocated Archive::Alloc(8) + 8-byte write must not append trailing zeros.
    {
        Serialization::Archive ar;
        ar.Alloc(sizeof(u64));
        Serialization::Writer w{ar};
        const u64 val = 0x1122334455667788ull;
        w.Write(val);
        assert(ar.SizeBytes() == sizeof(u64));
        assert(ar.Remaining() == 0);
        assert(ar.IsEoS());

        auto bytes = ar.TakeOff();
        assert(bytes.size() == sizeof(u64));

        Serialization::Archive rd_ar{std::move(bytes)};
        Serialization::Reader r{rd_ar};
        u64 out = 0;
        assert(r.TryRead(out));
        assert(out == val);
        assert(rd_ar.IsEoS());
    }

    // 2. FetchShaderData::Serialize pattern: Grow(6) then write u32 (4) + u8 (1) + u8 (1) + empty vector (sizeof(size_t)).
    {
        Serialization::Archive ar;
        ar.Grow(6);
        Serialization::Writer w{ar};
        const u32 sz = 24;
        const u8 v_sgpr = 2;
        const u8 i_sgpr = 3;
        const std::vector<u64> empty_attrs{};
        w.Write(sz);
        w.Write(v_sgpr);
        w.Write(i_sgpr);
        w.Write(empty_attrs);
        assert(ar.SizeBytes() == 6 + sizeof(size_t));
        assert(ar.Remaining() == 0);
        assert(ar.IsEoS());
    }
}

void TestMoveConstructorAndMergeAndZeroSize() {
    std::vector<u8> raw{10, 20, 30, 40};
    const u8* orig_ptr = raw.data();
    Serialization::Archive moved{std::move(raw)};
    assert(raw.empty());
    assert(moved.CurrPtr() == orig_ptr);
    assert(moved.SizeBytes() == 4);
    assert(moved.Remaining() == 4);

    // Empty string and zero-byte Write/TryRead must not invoke UB or leave trailing bytes.
    Serialization::Archive str_ar;
    {
        Serialization::Writer w{str_ar};
        const std::string empty_s{};
        w.Write(empty_s);
        w.Write(static_cast<const u8*>(nullptr), 0);
    }
    assert(str_ar.SizeBytes() == sizeof(size_t));
    {
        auto bytes = str_ar.TakeOff();
        Serialization::Archive rd_ar{std::move(bytes)};
        Serialization::Reader r{rd_ar};
        std::string out = "non-empty";
        assert(r.TryRead(out));
        assert(out.empty());
        u8 dummy = 0x7f;
        assert(r.TryRead(&dummy, 0));
        assert(dummy == 0x7f);
        assert(rd_ar.IsEoS());
    }

    // Empty archive zero-length raw TryRead.
    {
        Serialization::Archive empty_ar;
        Serialization::Reader r{empty_ar};
        u8 dummy = 0x5a;
        assert(r.TryRead(&dummy, 0));
        assert(dummy == 0x5a);
    }

    // Merge test.
    Serialization::Archive a1;
    Serialization::Writer{a1}.Write(u32{0xAABBCCDDu});
    Serialization::Archive a2;
    Serialization::Writer{a2}.Write(u32{0x11223344u});
    a1.Merge(a2);
    assert(a1.SizeBytes() == 8);
    assert(a1.IsEoS());
}

void TestTryReadBoundsAndNoPartialMutation() {
    // 1. TryRead(T&) must reject non-trivially-copyable non-container types.
    assert(!CanTryRead<NonTrivial>);
    assert(CanTryRead<u64>);

    // 2. Truncated std::string must leave target string AND archive offset untouched.
    {
        Serialization::Archive ar;
        Serialization::Writer w{ar};
        w.Write(size_t{50}); // claims 50 bytes
        w.Write(u16{0x1234}); // only 2 bytes follow
        auto bytes = ar.TakeOff();

        Serialization::Archive rd_ar{std::move(bytes)};
        Serialization::Reader r{rd_ar};
        const size_t before_rem = rd_ar.Remaining();
        std::string target = "keep-me";
        assert(!r.TryRead(target));
        assert(target == "keep-me");
        assert(rd_ar.Remaining() == before_rem);
    }

    // 3. Malformed nested container (num_elements = 8 in an 8-byte archive) must not clear v or advance offset.
    {
        Serialization::Archive ar;
        Serialization::Writer{ar}.Write(size_t{8});
        auto bytes = ar.TakeOff();
        assert(bytes.size() == sizeof(size_t));

        Serialization::Archive rd_ar{std::move(bytes)};
        Serialization::Reader r{rd_ar};
        std::vector<std::string> vec{"prev"};
        assert(!r.TryRead(vec));
        assert((vec == std::vector<std::string>{"prev"}));
        assert(rd_ar.Remaining() == sizeof(size_t));
    }

    // 4. Nested container failing on element 1 after element 0 succeeds must restore vec and offset.
    {
        Serialization::Archive ar;
        {
            Serialization::Writer w{ar};
            w.Write(size_t{2});
            w.Write(std::string{"first"});
            w.Write(size_t{99}); // element 1 claims 99 bytes, 0 present
        }
        auto bytes = ar.TakeOff();

        Serialization::Archive rd_ar{std::move(bytes)};
        Serialization::Reader r{rd_ar};
        const size_t full_rem = rd_ar.Remaining();
        std::vector<std::string> vec{"original"};
        assert(!r.TryRead(vec));
        assert((vec == std::vector<std::string>{"original"}));
        assert(rd_ar.Remaining() == full_rem);
    }

    // 5. Valid nested containers round-trip cleanly through both TryRead and Read.
    {
        const std::vector<std::string> expected_strings{"alpha", "", "gamma"};
        const std::vector<std::vector<u32>> expected_matrix{{1, 2, 3}, {}, {42}};

        Serialization::Archive ar;
        {
            Serialization::Writer w{ar};
            w.Write(expected_strings);
            w.Write(expected_matrix);
        }
        auto bytes = ar.TakeOff();

        {
            auto copy = bytes;
            Serialization::Archive rd_ar{std::move(copy)};
            Serialization::Reader r{rd_ar};
            std::vector<std::string> got_strings{"stale"};
            std::vector<std::vector<u32>> got_matrix{{999}};
            assert(r.TryRead(got_strings));
            assert(r.TryRead(got_matrix));
            assert(got_strings == expected_strings);
            assert(got_matrix == expected_matrix);
            assert(rd_ar.IsEoS());
        }

        {
            Serialization::Archive rd_ar{std::move(bytes)};
            Serialization::Reader r{rd_ar};
            std::vector<std::string> got_strings;
            std::vector<std::vector<u32>> got_matrix;
            r.Read(got_strings);
            r.Read(got_matrix);
            assert(got_strings == expected_strings);
            assert(got_matrix == expected_matrix);
            assert(rd_ar.IsEoS());
        }
    }
}

} // namespace

int main() {
    TestExactFitAllocAndPreallocatedGrow();
    TestMoveConstructorAndMergeAndZeroSize();
    TestTryReadBoundsAndNoPartialMutation();
    return 0;
}
