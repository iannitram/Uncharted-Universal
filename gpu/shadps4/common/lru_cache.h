// SPDX-FileCopyrightText: Copyright 2021 yuzu Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstddef>
#include <deque>
#include <type_traits>

#include "common/types.h"

namespace Common {

template <typename ObjectType, typename TickType>
class LeastRecentlyUsedCache {
    struct Item {
        ObjectType obj;
        TickType tick;
        Item* next{};
        Item* prev{};
        bool active{};
    };

    static constexpr bool IsTickAtOrAfter(TickType lhs, TickType rhs) noexcept {
        using UnsignedTick = std::make_unsigned_t<TickType>;
        using SignedTick = std::make_signed_t<TickType>;
        const UnsignedTick diff = static_cast<UnsignedTick>(lhs) - static_cast<UnsignedTick>(rhs);
        return static_cast<SignedTick>(diff) >= 0;
    }

public:
    LeastRecentlyUsedCache() : first_item{}, last_item{} {}
    ~LeastRecentlyUsedCache() = default;

    size_t Insert(ObjectType obj, TickType tick) {
        const auto pool_idx = Build();
        auto& item = item_pool[pool_idx];
        item.obj = obj;
        item.tick = tick;
        item.active = true;
        Attach(item);
        return pool_idx + 1;
    }

    void Touch(size_t id, TickType tick) {
        if (id == 0 || id > item_pool.size()) {
            return;
        }
        auto& item = item_pool[id - 1];
        if (!item.active || IsTickAtOrAfter(item.tick, tick)) {
            return;
        }
        item.tick = tick;
        if (&item == last_item) {
            return;
        }
        Detach(item);
        Attach(item);
    }

    void Free(size_t id) {
        if (id == 0 || id > item_pool.size()) {
            return;
        }
        const size_t pool_idx = id - 1;
        auto& item = item_pool[pool_idx];
        if (!item.active) {
            return;
        }
        item.active = false;
        Detach(item);
        free_items.push_back(pool_idx);
    }

    // bbport: std::invoke_result_t fix in ForEachItemBelow so early-stop predicates compile (Refs #841).
    template <typename Func>
    void ForEachItemBelow(TickType tick, Func&& func) {
        static constexpr bool RETURNS_BOOL =
            std::is_same_v<std::invoke_result_t<Func, ObjectType>, bool>;
        Item* iterator = first_item;
        while (iterator) {
            if (!IsTickAtOrAfter(tick, iterator->tick)) {
                return;
            }
            Item* next = iterator->next;
            if constexpr (RETURNS_BOOL) {
                if (func(iterator->obj)) {
                    return;
                }
            } else {
                func(iterator->obj);
            }
            iterator = next;
        }
    }

private:
    size_t Build() {
        if (free_items.empty()) {
            const size_t pool_idx = item_pool.size();
            auto& item = item_pool.emplace_back();
            item.next = nullptr;
            item.prev = nullptr;
            item.active = false;
            return pool_idx;
        }
        const size_t pool_idx = free_items.front();
        free_items.pop_front();
        auto& item = item_pool[pool_idx];
        item.next = nullptr;
        item.prev = nullptr;
        item.active = false;
        return pool_idx;
    }

    void Attach(Item& item) {
        item.next = nullptr;
        if (!first_item) {
            first_item = &item;
        }
        if (!last_item) {
            item.prev = nullptr;
            last_item = &item;
        } else {
            item.prev = last_item;
            last_item->next = &item;
            last_item = &item;
        }
    }

    void Detach(Item& item) {
        if (item.prev) {
            item.prev->next = item.next;
        }
        if (item.next) {
            item.next->prev = item.prev;
        }
        if (&item == first_item) {
            first_item = item.next;
            if (first_item) {
                first_item->prev = nullptr;
            }
        }
        if (&item == last_item) {
            last_item = item.prev;
            if (last_item) {
                last_item->next = nullptr;
            }
        }
        item.prev = nullptr;
        item.next = nullptr;
    }

    std::deque<Item> item_pool;
    std::deque<size_t> free_items;
    Item* first_item{};
    Item* last_item{};
};

} // namespace Common
