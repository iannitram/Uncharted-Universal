// Teaching guide — What it does: bbport: fault-handler registry.
// How it fits: Called by gpu/shim/bbgpu.cpp; coordinates with compare, set.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: fault-handler registry. The C loader's SIGSEGV handler calls
// bbgpu_handle_fault() first; registered handlers run in priority order.
#pragma once
#include <algorithm>
#include <array>
#include <atomic>
#include <memory>
#include <mutex>
#include <signal.h>
#include <vector>
#include "common/singleton.h"
#include "common/types.h"

namespace Core {
using AccessViolationHandler = bool (*)(void* context, void* fault_address);
using IllegalInstructionHandler = bool (*)(void* context);

class SignalDispatch {
public:
    static constexpr u32 MaxHandlers = 16;

    void RemoveHandlers() {
        std::scoped_lock lock{registration_mutex};
        access_violation_handlers.Clear();
        illegal_instruction_handlers.Clear();
    }

    void RegisterAccessViolationHandler(const AccessViolationHandler& handler, u32 priority) {
        std::scoped_lock lock{registration_mutex};
        access_violation_handlers.Register(handler, priority);
    }

    void RegisterIllegalInstructionHandler(const IllegalInstructionHandler& handler, u32 priority) {
        std::scoped_lock lock{registration_mutex};
        illegal_instruction_handlers.Register(handler, priority);
    }

    bool DispatchAccessViolation(void* context, void* fault_address) const noexcept {
        return access_violation_handlers.Dispatch(context, fault_address);
    }

    bool DispatchIllegalInstruction(void* context) const noexcept {
        return illegal_instruction_handlers.Dispatch(context);
    }

private:
    template <typename T>
    class HandlerTable {
    public:
        static_assert(std::atomic<const void*>::is_always_lock_free);

        void Clear() {
            const Snapshot* cur = active.load(std::memory_order_relaxed);
            if (cur->count == 0) {
                return;
            }
            active.store(&empty_snapshot, std::memory_order_release);
        }

        void Register(T handler, u32 priority) {
            if (!handler) {
                return;
            }
            const Snapshot* cur = active.load(std::memory_order_relaxed);
            Snapshot next{};
            for (u32 i = 0; i < cur->count && i < MaxHandlers; ++i) {
                const auto& e = cur->entries[i];
                if (e.handler == handler && e.priority == priority) {
                    return;
                }
                if (e.handler && e.handler != handler) {
                    next.entries[next.count++] = e;
                }
            }
            if (next.count >= MaxHandlers) {
                return;
            }
            u32 insert_at = next.count;
            while (insert_at > 0 && priority < next.entries[insert_at - 1].priority) {
                next.entries[insert_at] = next.entries[insert_at - 1];
                --insert_at;
            }
            next.entries[insert_at] = {handler, priority};
            ++next.count;

            auto owned = std::make_unique<const Snapshot>(next);
            const Snapshot* published = owned.get();
            retired_snapshots.push_back(std::move(owned));
            active.store(published, std::memory_order_release);
        }

        template <typename... Args>
        bool Dispatch(Args... args) const noexcept {
            const Snapshot* snap = active.load(std::memory_order_acquire);
            const u32 n = std::min<u32>(snap->count, MaxHandlers);
            for (u32 i = 0; i < n; ++i) {
                const T fn = snap->entries[i].handler;
                if (fn && fn(args...)) {
                    return true;
                }
            }
            return false;
        }

    private:
        struct Entry {
            T handler{nullptr};
            u32 priority{0};
        };
        struct Snapshot {
            std::array<Entry, MaxHandlers> entries{};
            u32 count{0};
        };
        static inline constexpr Snapshot empty_snapshot{};
        std::atomic<const Snapshot*> active{&empty_snapshot};
        std::vector<std::unique_ptr<const Snapshot>> retired_snapshots;
    };

    std::mutex registration_mutex;
    HandlerTable<AccessViolationHandler> access_violation_handlers;
    HandlerTable<IllegalInstructionHandler> illegal_instruction_handlers;
};
using Signals = Common::Singleton<SignalDispatch>;
} // namespace Core
