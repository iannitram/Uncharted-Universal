// SPDX-FileCopyrightText: Copyright 2025-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "common/assert.h"
#include "common/types.h"

#include <concepts>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

namespace Serialization {

template <typename T>
concept Container = requires(T t) {
    typename T::iterator;
    { t.begin() } -> std::same_as<typename T::iterator>;
    { t.end() } -> std::same_as<typename T::iterator>;
    { t.size() } -> std::convertible_to<std::size_t>;
};

struct Archive {
    void Alloc(size_t size) {
        container.resize(size);
    }

    void Grow(size_t size) {
        ASSERT_MSG(size <= SIZE_MAX - container.size(),
                   "Invalid or corrupted serialization archive growth size");
        container.resize(container.size() + size);
    }

    void Merge(const Archive& ar) {
        ASSERT_MSG(ar.container.size() <= SIZE_MAX - container.size(),
                   "Invalid or corrupted serialization archive merge size");
        container.insert(container.end(), ar.container.cbegin(), ar.container.cend());
        offset = container.size();
    }

    [[nodiscard]] size_t SizeBytes() const {
        return container.size();
    }

    u8* CurrPtr() {
        return container.data() + offset;
    }

    void Advance(size_t size) {
        ASSERT_MSG(size <= Remaining(),
                   "Invalid or corrupted deserialization container/shader cache");
        offset += size;
    }

    std::vector<u8>&& TakeOff() {
        offset = 0;
        return std::move(container);
    }

    [[nodiscard]] bool IsEoS() const {
        return offset >= container.size();
    }

    // bbport: Archive::Remaining(), Reader::CanRead(), and Reader::TryRead() bounds-checked overloads for CacheIdentity::Deserialize (Refs #841).
    [[nodiscard]] size_t Remaining() const {
        return offset <= container.size() ? container.size() - offset : 0;
    }

    Archive() = default;
    explicit Archive(std::vector<u8>&& v) : container{std::move(v)} {}

private:
    size_t offset{};
    std::vector<u8> container{};

    friend struct Writer;
    friend struct Reader;
};

struct Writer {
    template <typename T>
    void Write(const T* ptr, size_t size) {
        if (size == 0) {
            return;
        }
        ASSERT_MSG(size <= SIZE_MAX - ar.offset,
                   "Invalid or corrupted serialization write size");
        const size_t remaining = ar.Remaining();
        if (size > remaining) {
            ar.Grow(size - remaining);
        }
        std::memcpy(ar.CurrPtr(), reinterpret_cast<const void*>(ptr), size);
        ar.Advance(size);
    }

    template <typename T>
        requires(!Container<T>)
    void Write(const T& value) {
        const auto size = sizeof(value);
        Write(&value, size);
    }

    void Write(const auto& v) {
        Write(v.size());
        for (const auto& elem : v) {
            Write(elem);
        }
    }

    void Write(const std::string& s) {
        Write(s.size());
        Write(s.c_str(), s.size());
    }

    Writer() = delete;
    explicit Writer(Archive& ar_) : ar{ar_} {}

    Archive& ar;
};

// bbport: Archive::Remaining(), Reader::CanRead(), and Reader::TryRead() bounds-checked overloads for CacheIdentity::Deserialize (Refs #841).
struct Reader {
    [[nodiscard]] bool CanRead(size_t size) const {
        return ar.Remaining() >= size;
    }

    template <typename T>
    [[nodiscard]] bool TryRead(T* ptr, size_t size) {
        if (!CanRead(size)) {
            return false;
        }
        if (size > 0) {
            std::memcpy(reinterpret_cast<void*>(ptr), ar.CurrPtr(), size);
            ar.Advance(size);
        }
        return true;
    }

    template <typename T>
        requires(!Container<T> && std::is_trivially_copyable_v<T>)
    [[nodiscard]] bool TryRead(T& value) {
        return TryRead(&value, sizeof(value));
    }

    [[nodiscard]] bool TryRead(Container auto& v) {
        const size_t saved_offset = ar.offset;
        size_t num_elements{};
        if (!TryRead(num_elements)) {
            return false;
        }
        using ContainerType = std::remove_reference_t<decltype(v)>;
        using ValueType = typename ContainerType::value_type;
        if constexpr (!Container<ValueType>) {
            constexpr size_t min_elem_bytes = sizeof(ValueType) ? sizeof(ValueType) : 1;
            if (num_elements > ar.Remaining() / min_elem_bytes) {
                ar.offset = saved_offset;
                return false;
            }
        } else if (num_elements > ar.Remaining() / sizeof(size_t)) {
            ar.offset = saved_offset;
            return false;
        }
        ContainerType tmp{};
        if constexpr (requires(const ContainerType& c) { c.max_size(); }) {
            if (num_elements > tmp.max_size()) {
                ar.offset = saved_offset;
                return false;
            }
        }
        if constexpr (requires { ContainerType::static_capacity; }) {
            if (num_elements > ContainerType::static_capacity) {
                ar.offset = saved_offset;
                return false;
            }
        }
        for (size_t i = 0; i < num_elements; ++i) {
            tmp.emplace_back();
            if (!TryRead(tmp.back())) {
                ar.offset = saved_offset;
                return false;
            }
        }
        v = std::move(tmp);
        return true;
    }

    [[nodiscard]] bool TryRead(std::string& s,
                               size_t max_len = std::numeric_limits<size_t>::max()) {
        const size_t saved_offset = ar.offset;
        size_t length{};
        if (!TryRead(length) || length > max_len ||
            !(length <= ar.Remaining() && length <= s.max_size())) {
            ar.offset = saved_offset;
            return false;
        }
        std::string tmp{};
        if (length > 0) {
            tmp.resize(length);
            if (!TryRead(tmp.data(), length)) {
                ar.offset = saved_offset;
                return false;
            }
        }
        s = std::move(tmp);
        return true;
    }

    template <typename T>
    void Read(T* ptr, size_t size) {
        ASSERT_MSG(TryRead(ptr, size),
                   "Invalid or corrupted deserialization container/shader cache");
    }

    template <typename T>
        requires(!Container<T>)
    void Read(T& value) {
        ASSERT_MSG(TryRead(&value, sizeof(value)),
                   "Invalid or corrupted deserialization container/shader cache");
    }

    void Read(Container auto& v) {
        ASSERT_MSG(TryRead(v), "Invalid or corrupted deserialization container/shader cache");
    }

    void Read(std::string& s) {
        ASSERT_MSG(TryRead(s), "Invalid or corrupted deserialization container/shader cache");
    }

    Reader() = delete;
    explicit Reader(Archive& ar_) : ar{ar_} {}

    Archive& ar;
};

} // namespace Serialization
