// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Unit tests for Common::LeastRecentlyUsedCache eviction order, capacity bounds, and touch semantics (#889).
// How it fits: Built as lru-cache-test via gpu/CMakeLists.txt and run by build.sh --test.
// What to read next: gpu/shadps4/common/lru_cache.h and gpu/CMakeLists.txt.
// Unit tests for Common::LeastRecentlyUsedCache (#889): early-stop callbacks, void callbacks,
// slot reuse, Free(0)/double-free/bounds/stale-Touch safety, and modular tick wraparound.

#include "common/lru_cache.h"

#include <cassert>
#include <cstdint>
#include <limits>
#include <vector>

namespace {

template <typename ObjectType, typename TickType>
std::vector<ObjectType> CollectUpTo(Common::LeastRecentlyUsedCache<ObjectType, TickType>& cache,
                                    TickType tick, std::size_t max_steps = 32) {
    std::vector<ObjectType> out;
    cache.ForEachItemBelow(tick, [&](ObjectType obj) {
        assert(out.size() < max_steps && "LRU list cycle or unbounded traversal detected");
        out.push_back(obj);
        return false;
    });
    return out;
}

void TestEarlyStopAndVoidCallbacks() {
    Common::LeastRecentlyUsedCache<int, u64> cache;
    cache.Insert(10, 1);
    cache.Insert(20, 2);
    cache.Insert(30, 3);
    cache.Insert(40, 10);

    // Void-returning callback visits all items with item.tick <= tick.
    std::vector<int> void_visited;
    cache.ForEachItemBelow(5, [&](int v) { void_visited.push_back(v); });
    assert((void_visited == std::vector<int>{10, 20, 30}));

    // Bool-returning callback returning true stops immediately after matching item.
    std::vector<int> early_visited;
    cache.ForEachItemBelow(5, [&](int v) {
        early_visited.push_back(v);
        return v == 20;
    });
    assert((early_visited == std::vector<int>{10, 20}));

    // Exact tick boundary (item.tick == tick) is included.
    std::vector<int> exact_visited;
    cache.ForEachItemBelow(3, [&](int v) {
        exact_visited.push_back(v);
        return false;
    });
    assert((exact_visited == std::vector<int>{10, 20, 30}));
}

void TestFreeAndReusePositions() {
    Common::LeastRecentlyUsedCache<int, u64> cache;

    // Single-item free and reuse.
    const size_t only = cache.Insert(100, 1);
    assert(only != 0);
    cache.Free(only);
    assert(CollectUpTo(cache, u64{10}).empty());

    // Head, middle, tail free and reuse.
    const size_t id1 = cache.Insert(1, 10);
    const size_t id2 = cache.Insert(2, 20);
    const size_t id3 = cache.Insert(3, 30);
    assert((CollectUpTo(cache, u64{50}) == std::vector<int>{1, 2, 3}));

    // Free middle, reinsert as newest.
    cache.Free(id2);
    assert((CollectUpTo(cache, u64{50}) == std::vector<int>{1, 3}));
    const size_t id4 = cache.Insert(4, 40);
    assert((CollectUpTo(cache, u64{50}) == std::vector<int>{1, 3, 4}));

    // Free head and tail, then reinsert two items.
    cache.Free(id1);
    cache.Free(id4);
    assert((CollectUpTo(cache, u64{50}) == std::vector<int>{3}));
    const size_t id5 = cache.Insert(5, 45);
    const size_t id6 = cache.Insert(6, 50);
    assert((CollectUpTo(cache, u64{60}) == std::vector<int>{3, 5, 6}));

    cache.Free(id3);
    cache.Free(id5);
    cache.Free(id6);
    assert(CollectUpTo(cache, u64{100}).empty());
}

void TestDoubleFreeUnregisteredAndStaleTouchSafety() {
    Common::LeastRecentlyUsedCache<int, u64> cache;

    // Default-initialized unregistered id (0, as in Image::lru_id{} / Sampler::lru_id{})
    // and out-of-range ids must be safe no-ops before and after insertions.
    cache.Free(0);
    cache.Touch(0, 10);
    cache.Free(999);
    cache.Touch(999, 10);

    const size_t id0 = cache.Insert(11, 1);
    const size_t id1 = cache.Insert(22, 2);
    assert(id0 != 0 && id1 != 0 && id0 != id1);

    // Free(0) must NOT free id0!
    cache.Free(0);
    assert((CollectUpTo(cache, u64{10}) == std::vector<int>{11, 22}));

    // Double-free of id0 and stale Touch on freed id0 must not duplicate free_items or relink id0.
    cache.Free(id0);
    cache.Free(id0);
    cache.Touch(id0, 5);
    cache.Free(9999);
    cache.Touch(9999, 5);

    assert((CollectUpTo(cache, u64{10}) == std::vector<int>{22}));

    // Subsequent insertions must allocate distinct slots without overwriting or self-looping.
    const size_t idx = cache.Insert(33, 3);
    const size_t idy = cache.Insert(44, 4);
    assert(idx != idy);
    assert((CollectUpTo(cache, u64{10}) == std::vector<int>{22, 33, 44}));

    cache.Free(id1);
    cache.Free(idx);
    cache.Free(idy);
    assert(CollectUpTo(cache, u64{10}).empty());
}

void TestTickWraparound64And32() {
    // 64-bit unsigned tick wraparound across UINT64_MAX -> small ticks.
    {
        Common::LeastRecentlyUsedCache<int, u64> cache;
        const u64 near_max = std::numeric_limits<u64>::max() - 5;
        const size_t a = cache.Insert(1, near_max);
        const size_t b = cache.Insert(2, near_max + 3);

        // Equal or older modular tick in Touch is a no-op.
        cache.Touch(b, near_max + 3);
        cache.Touch(b, near_max + 1);
        assert((CollectUpTo(cache, u64{10}) == std::vector<int>{1, 2}));

        // Wrapped tick (10) is newer than near_max: Touch must update tick and move 'a' after 'b'.
        cache.Touch(a, 10);
        // Threshold 5 is after near_max+3 but before 10: only '2' should be visited.
        assert((CollectUpTo(cache, u64{5}) == std::vector<int>{2}));
        // Threshold 15 is after both near_max+3 and 10: '2' then '1'.
        assert((CollectUpTo(cache, u64{15}) == std::vector<int>{2, 1}));
    }

    // 32-bit unsigned tick wraparound across UINT32_MAX -> small ticks.
    {
        Common::LeastRecentlyUsedCache<int, u32> cache;
        const u32 near_max = 0xFFFFFFFAu;
        const size_t a = cache.Insert(7, near_max);
        const size_t b = cache.Insert(8, near_max + 2u);

        // Wrapped threshold 10u is newer than 0xFFFFFFFAu and 0xFFFFFFFCu: both must be visited.
        assert((CollectUpTo(cache, u32{10u}) == std::vector<int>{7, 8}));

        // Touch 'a' across wraparound to 20u; threshold 10u must now visit only '8'.
        cache.Touch(a, 20u);
        assert((CollectUpTo(cache, u32{10u}) == std::vector<int>{8}));
        assert((CollectUpTo(cache, u32{25u}) == std::vector<int>{8, 7}));
        (void)b;
    }
}

} // namespace

int main() {
    TestEarlyStopAndVoidCallbacks();
    TestFreeAndReusePositions();
    TestDoubleFreeUnregisteredAndStaleTouchSafety();
    TestTickWraparound64And32();
    return 0;
}
