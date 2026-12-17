// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Unit tests for SlotVector multi-chunk VirtualAlloc/mmap commits, invalid/OOB SlotId guards, and double-erase protection (#885, #891).
// How it fits: Built as slot-vector-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/common/slot_vector.h and gpu/shim/common/slot_vector_pages.cpp.
// Unit tests for Common::SlotVector (#891):
// - Basic insert, operator[], is_allocated, erase, and LIFO free-list reuse.
// - Multi-chunk virtual/committed page growth past 2 MiB with pointer/address stability.
// - Non-trivial constructor/move/destructor tracking and zero double-destruct on double-erase.
// - Sparse Iterator (begin() / end()) traversal across interior, head, tail erasures and empty container.
// - Invalid SlotId{}, out-of-bounds SlotId{999999}, and double-erase(id) safety.

#include "common/slot_vector.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <unordered_set>
#include <utility>
#include <vector>

namespace {

int g_failures = 0;

void Check(bool cond, const char* expr, int line) {
    if (!cond) {
        std::fprintf(stderr, "FAIL [test_slot_vector:%d]: %s\n", line, expr);
        ++g_failures;
    }
}

#define CHECK(expr) Check(static_cast<bool>(expr), #expr, __LINE__)

void TestBasicOperationsAndLifoReuse() {
    Common::SlotVector<u64> vec;
    CHECK(vec.size() == 0);

    const Common::SlotId a = vec.insert(100ull);
    const Common::SlotId b = vec.insert(200ull);
    const Common::SlotId c = vec.insert(300ull);

    CHECK(static_cast<bool>(a));
    CHECK(static_cast<bool>(b));
    CHECK(static_cast<bool>(c));
    CHECK(a.index == 0u);
    CHECK(b.index == 1u);
    CHECK(c.index == 2u);
    CHECK(vec.size() == 3);

    CHECK(vec.is_allocated(a));
    CHECK(vec.is_allocated(b));
    CHECK(vec.is_allocated(c));

    CHECK(vec[a] == 100ull);
    CHECK(vec[b] == 200ull);
    CHECK(vec[c] == 300ull);

    const auto& cvec = vec;
    CHECK(cvec[b] == 200ull);

    vec[b] = 250ull;
    CHECK(vec[b] == 250ull);

    // std::hash<Common::SlotId> and comparisons
    std::unordered_set<Common::SlotId> id_set{a, b, c};
    CHECK(id_set.size() == 3);
    CHECK(a < b && b < c);

    // Erase a then b; LIFO free_list must hand back b first, then a.
    vec.erase(a);
    CHECK(!vec.is_allocated(a));
    CHECK(vec.size() == 2);

    vec.erase(b);
    CHECK(!vec.is_allocated(b));
    CHECK(vec.size() == 1);

    const Common::SlotId b_reused = vec.insert(2000ull);
    CHECK(b_reused == b);
    CHECK(vec.is_allocated(b_reused));
    CHECK(vec[b_reused] == 2000ull);
    CHECK(vec.size() == 2);

    const Common::SlotId a_reused = vec.insert(1000ull);
    CHECK(a_reused == a);
    CHECK(vec.is_allocated(a_reused));
    CHECK(vec[a_reused] == 1000ull);
    CHECK(vec.size() == 3);

    const Common::SlotId d = vec.insert(4000ull);
    CHECK(d.index == 3u);
    CHECK(vec.size() == 4);
}

struct alignas(64) PageSizedBlock {
    std::array<u32, 1024> words{};

    explicit PageSizedBlock(u32 seed = 0) noexcept {
        for (std::size_t i = 0; i < words.size(); ++i) {
            words[i] = seed ^ static_cast<u32>(i * 0x9E3779B9u);
        }
    }

    [[nodiscard]] bool Verify(u32 seed) const noexcept {
        for (std::size_t i = 0; i < words.size(); ++i) {
            if (words[i] != (seed ^ static_cast<u32>(i * 0x9E3779B9u))) {
                return false;
            }
        }
        return true;
    }
};
static_assert(sizeof(PageSizedBlock) == 4096);

void TestMultiChunkGrowthAndPointerStability() {
    // ChunkBytes in SlotVector is 2 MiB (512 * 4 KiB entries per chunk).
    // Inserting 1600 entries (6.25 MiB) forces 4 committed 2 MiB chunks.
    constexpr std::size_t kTotalEntries = 1600;
    Common::SlotVector<PageSizedBlock> vec;

    std::vector<Common::SlotId> ids;
    std::vector<PageSizedBlock*> addrs;
    ids.reserve(kTotalEntries);
    addrs.reserve(kTotalEntries);

    for (std::size_t i = 0; i < kTotalEntries; ++i) {
        const u32 seed = static_cast<u32>(0xA5000000u + i);
        const Common::SlotId id = vec.insert(seed);
        ids.push_back(id);
        addrs.push_back(&vec[id]);

        // At every 512-element chunk boundary (and just past it), verify earlier pointers never moved.
        if (i == 511 || i == 512 || i == 1023 || i == 1024 || i == 1535 || i == 1536) {
            CHECK(&vec[ids[0]] == addrs[0]);
            CHECK(&vec[ids[i / 2]] == addrs[i / 2]);
            CHECK(addrs[0]->Verify(0xA5000000u));
        }
    }

    CHECK(vec.size() == kTotalEntries);

    for (std::size_t i = 0; i < kTotalEntries; ++i) {
        const u32 seed = static_cast<u32>(0xA5000000u + i);
        CHECK(vec.is_allocated(ids[i]));
        CHECK(&vec[ids[i]] == addrs[i]);
        CHECK(vec[ids[i]].Verify(seed));
    }

    // Erase entries across all 4 chunks and re-insert, verifying slot & address reuse.
    const std::array<std::size_t, 4> cross_chunk_indices{7, 600, 1100, 1590};
    for (std::size_t idx : cross_chunk_indices) {
        vec.erase(ids[idx]);
        CHECK(!vec.is_allocated(ids[idx]));
    }
    CHECK(vec.size() == kTotalEntries - cross_chunk_indices.size());

    for (auto it = cross_chunk_indices.rbegin(); it != cross_chunk_indices.rend(); ++it) {
        const u32 new_seed = static_cast<u32>(0x5A000000u + *it);
        const Common::SlotId reused = vec.insert(new_seed);
        CHECK(reused == ids[*it]);
        CHECK(&vec[reused] == addrs[*it]);
        CHECK(vec[reused].Verify(new_seed));
    }
    CHECK(vec.size() == kTotalEntries);
}

struct LifecycleStats {
    int value_ctors = 0;
    int move_ctors = 0;
    int dtors = 0;
    int live = 0;
    int double_dtors = 0;
};

struct TrackedObject {
    static constexpr u32 kAliveMagic = 0xC0FFEE11u;
    static constexpr u32 kDeadMagic = 0xDEAD0000u;

    LifecycleStats* stats = nullptr;
    int payload = 0;
    bool moved_from = false;
    u32 magic = kAliveMagic;

    TrackedObject(LifecycleStats* s, int p) noexcept : stats(s), payload(p) {
        ++stats->value_ctors;
        ++stats->live;
    }

    TrackedObject(TrackedObject&& other) noexcept
        : stats(other.stats), payload(other.payload), moved_from(false), magic(kAliveMagic) {
        other.moved_from = true;
        other.payload = -1;
        ++stats->move_ctors;
        ++stats->live;
    }

    TrackedObject(const TrackedObject&) = delete;
    TrackedObject& operator=(const TrackedObject&) = delete;
    TrackedObject& operator=(TrackedObject&&) = delete;

    ~TrackedObject() noexcept {
        if (magic != kAliveMagic) {
            if (stats) {
                ++stats->double_dtors;
            }
            return;
        }
        magic = kDeadMagic;
        if (stats) {
            ++stats->dtors;
            --stats->live;
        }
    }
};

void TestNonTrivialDestructorsAndMoveSemantics() {
    LifecycleStats stats{};
    {
        Common::SlotVector<TrackedObject> vec;

        // Direct in-place construction
        const Common::SlotId id0 = vec.insert(&stats, 10);
        const Common::SlotId id1 = vec.insert(&stats, 20);
        CHECK(stats.value_ctors == 2);
        CHECK(stats.move_ctors == 0);
        CHECK(stats.dtors == 0);
        CHECK(stats.live == 2);

        // Move-construction into SlotVector
        {
            TrackedObject temp(&stats, 30);
            CHECK(stats.live == 3);
            const Common::SlotId id2 = vec.insert(std::move(temp));
            CHECK(temp.moved_from);
            CHECK(vec[id2].payload == 30);
            CHECK(!vec[id2].moved_from);
            CHECK(stats.move_ctors == 1);
            CHECK(stats.live == 4);
        }
        // temp destroyed at block exit
        CHECK(stats.dtors == 1);
        CHECK(stats.live == 3);

        // Erase id1 once, then double-erase id1: must NOT double-destruct or corrupt free_list!
        vec.erase(id1);
        CHECK(stats.dtors == 2);
        CHECK(stats.live == 2);
        CHECK(stats.double_dtors == 0);
        CHECK(vec.size() == 2);

        vec.erase(id1);
        CHECK(stats.dtors == 2);
        CHECK(stats.live == 2);
        CHECK(stats.double_dtors == 0);
        CHECK(vec.size() == 2);

        // Re-inserting two items must get distinct slots (id1, then a fresh slot 3).
        const Common::SlotId r1 = vec.insert(&stats, 40);
        const Common::SlotId r2 = vec.insert(&stats, 50);
        CHECK(r1 == id1);
        CHECK(r2 != r1);
        CHECK(r2 != id0);
        CHECK(vec[r1].payload == 40);
        CHECK(vec[r2].payload == 50);
        CHECK(vec.size() == 4);
        CHECK(stats.live == 4);
    }

    // SlotVector destructor must destroy exactly the 4 remaining live objects.
    CHECK(stats.live == 0);
    CHECK(stats.double_dtors == 0);
    CHECK(stats.dtors == stats.value_ctors + stats.move_ctors);
}

struct Item {
    int key;
};

void TestSparseIteratorTraversal() {
    Common::SlotVector<Item> vec;

    // 1. Empty container iteration
    CHECK(vec.begin() == vec.end());
    int count = 0;
    for (auto& item : vec) {
        (void)item;
        ++count;
    }
    CHECK(count == 0);

    // 2. Insert 140 elements (spanning 3 u64 words in stored_bitset), then erase head, interior
    // runs (including a full 64-bit word gap), and tail elements.
    std::vector<Common::SlotId> ids;
    for (int i = 0; i < 140; ++i) {
        ids.push_back(vec.insert(Item{i}));
    }

    std::vector<int> expected;
    for (int i = 0; i < 140; ++i) {
        const bool erase_head = (i < 5);
        const bool erase_tail = (i >= 133);
        const bool erase_word1 = (i >= 60 && i <= 129);
        const bool erase_odd = (i % 2 == 1);
        if (erase_head || erase_tail || erase_word1 || erase_odd) {
            vec.erase(ids[static_cast<std::size_t>(i)]);
        } else {
            expected.push_back(i);
        }
    }

    CHECK(vec.size() == expected.size());

    // Pre-increment & range-for traversal
    std::vector<int> visited;
    for (auto it = vec.begin(); it != vec.end(); ++it) {
        visited.push_back(it->key);
    }
    CHECK(visited == expected);

    // Post-increment & operator* traversal
    std::vector<int> visited_post;
    for (auto it = vec.begin(); it != vec.end();) {
        const Item& ref = *it++;
        visited_post.push_back(ref.key);
    }
    CHECK(visited_post == expected);

    // Const iteration (cbegin() / cend() and const SlotVector range-for)
    std::vector<int> visited_const;
    for (const Item& item : std::as_const(vec)) {
        visited_const.push_back(item.key);
    }
    CHECK(visited_const == expected);
    CHECK(vec.cbegin() != vec.cend());

    // Erase remaining elements -> empty again
    for (int k : expected) {
        vec.erase(ids[static_cast<std::size_t>(k)]);
    }
    CHECK(vec.size() == 0);
    CHECK(vec.begin() == vec.end());
}

void TestInvalidAndOutOfBoundsSlotSafety() {
    LifecycleStats stats{};
    Common::SlotVector<TrackedObject> vec;

    const Common::SlotId invalid{};
    const Common::SlotId huge_oob{999999u};
    const Common::SlotId max_oob{Common::SlotId::INVALID_INDEX - 1u};
    const Common::SlotId unallocated_in_chunk{42u};

    CHECK(!static_cast<bool>(invalid));
    CHECK(!vec.is_allocated(invalid));
    CHECK(!vec.is_allocated(huge_oob));
    CHECK(!vec.is_allocated(max_oob));
    CHECK(!vec.is_allocated(unallocated_in_chunk));

    // Erasing invalid, OOB, or unallocated SlotIds on an empty vector must be safe no-ops.
    vec.erase(invalid);
    vec.erase(huge_oob);
    vec.erase(max_oob);
    vec.erase(unallocated_in_chunk);
    CHECK(vec.size() == 0);
    CHECK(stats.dtors == 0);
    CHECK(stats.double_dtors == 0);

    // Insert one element, test OOB/invalid/double-erase around it, and verify free_list integrity.
    const Common::SlotId valid = vec.insert(&stats, 777);
    CHECK(valid.index == 0u);
    CHECK(vec.is_allocated(valid));
    CHECK(vec.size() == 1);

    // Exact capacity boundary: ChunkBytes (2 MiB) / sizeof(Entry)
    const u32 approx_chunk_cap = static_cast<u32>((std::size_t{2} << 20) / sizeof(TrackedObject));
    const Common::SlotId at_cap{approx_chunk_cap};
    const Common::SlotId past_cap{approx_chunk_cap + 64u};
    CHECK(!vec.is_allocated(at_cap));
    CHECK(!vec.is_allocated(past_cap));
    vec.erase(at_cap);
    vec.erase(past_cap);
    vec.erase(invalid);
    vec.erase(huge_oob);
    CHECK(vec.is_allocated(valid));
    CHECK(vec.size() == 1);
    CHECK(stats.live == 1);

    // Double-erase valid slot
    vec.erase(valid);
    CHECK(!vec.is_allocated(valid));
    CHECK(vec.size() == 0);
    CHECK(stats.live == 0);

    vec.erase(valid);
    CHECK(!vec.is_allocated(valid));
    CHECK(vec.size() == 0);
    CHECK(stats.live == 0);
    CHECK(stats.double_dtors == 0);
}

} // namespace

int main() {
    TestBasicOperationsAndLifoReuse();
    TestMultiChunkGrowthAndPointerStability();
    TestNonTrivialDestructorsAndMoveSemantics();
    TestSparseIteratorTraversal();
    TestInvalidAndOutOfBoundsSlotSafety();

    if (g_failures != 0) {
        std::fprintf(stderr, "test_slot_vector: %d failure(s)\n", g_failures);
        return 1;
    }
    std::puts("test_slot_vector: PASS");
    return 0;
}
