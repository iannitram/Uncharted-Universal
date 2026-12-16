#pragma once
// Teaching guide — What it does: Keeps signals sent while io_context::run() is active pending for the next pass.
// How it fits: Called by gpu/shim/bbgpu.cpp, tests/test_equeue_request_gate.cpp; coordinates with condition_variable, mutex.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.

#include <condition_variable>
#include <mutex>
#include <stop_token>

namespace Libraries::Kernel {
// Keeps signals sent while io_context::run() is active pending for the next pass.
class EqueueRequestGate {
public:
    void Signal() {
        {
            std::lock_guard lock{mutex};
            ++requests;
        }
        condition.notify_one();
    }

    // Why: Consuming the pending flag under the mutex before `io_context.run()` prevents a producer
    // wakeup arriving mid-poll from being cleared unread on exit, eliminating lost flip/EOP waits (#35).
    bool Wait(std::stop_token stop) {
        std::unique_lock lock{mutex};
        condition.wait(lock, stop, [this] { return requests != 0; });
        if (stop.stop_requested()) return false;
        requests = 0;
        return true;
    }

private:
    std::mutex mutex;
    std::condition_variable_any condition;
    unsigned requests = 0;
};
} // namespace Libraries::Kernel
