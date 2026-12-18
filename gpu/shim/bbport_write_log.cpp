// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Records recent guest writes and dumps neighborhood memory around `RAX` on fatal faults.
// How it fits: Called by CLI/launcher/build entry points; coordinates with bbport_write_log.h, array.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
#include "bbport_write_log.h"
#include "bbport_threads.h"

#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <new>
#ifdef _WIN32
#include <windows.h>
#undef near
#elif defined(__linux__)
#include <sys/syscall.h>
#include <sys/uio.h>
#include <ucontext.h>
#include <unistd.h>
#elif defined(__APPLE__)
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <pthread.h>
#include <unistd.h>
#else
#include <unistd.h>
#endif

namespace BbWriteLog {
namespace {
struct Entry {
    std::uint64_t address, size, first, tsc;
    std::uint32_t source, tid;
};
constexpr std::size_t Size = 1 << 20;
// Lazily allocated (~40 MiB) only when BB_WRITE_LOG != 0; stays null with zero heap/BSS cost when disabled.
std::atomic<Entry*> ring_ptr{nullptr};
std::atomic<std::uint64_t> head{0};
// Writes that contained the suspicious qword (see Note), with the exact address.
std::array<Entry, 256> hits;
std::atomic<std::uint64_t> hits_head{0};
constexpr std::uint64_t Pattern = 0x0000005300000000ull;

Entry* EnsureRing() noexcept {
    if (Entry* p = ring_ptr.load(std::memory_order_acquire)) {
        return p;
    }
    // Intentionally immortal (matches the previous .bss array lifetime) so late faults
    // or concurrent writers during teardown never see a dangling ring_ptr.
    static Entry* const storage = []() noexcept -> Entry* {
        Entry* buf = new (std::nothrow) Entry[Size]();
        if (buf != nullptr) {
            ring_ptr.store(buf, std::memory_order_release);
        }
        return buf;
    }();
    return storage;
}

void Push(Entry* r, std::atomic<std::uint64_t>& h, const Entry& e) {
    if (r == nullptr) {
        return;
    }
    r[h.fetch_add(1, std::memory_order_relaxed) % Size] = e;
}

#ifdef _WIN32
bool IsReadableWin32Region(const MEMORY_BASIC_INFORMATION& mbi) {
    if (mbi.State != MEM_COMMIT) {
        return false;
    }
    if ((mbi.Protect & (PAGE_GUARD | PAGE_NOACCESS)) != 0) {
        return false;
    }
    const DWORD base = mbi.Protect & 0xFFu;
    return base == PAGE_READONLY || base == PAGE_READWRITE || base == PAGE_WRITECOPY ||
           base == PAGE_EXECUTE_READ || base == PAGE_EXECUTE_READWRITE ||
           base == PAGE_EXECUTE_WRITECOPY;
}
#endif

bool SafeReadQword(std::uint64_t addr, std::uint64_t* out) {
    if (!out || addr == 0 ||
        addr > std::numeric_limits<std::uint64_t>::max() - sizeof(std::uint64_t)) {
        return false;
    }
#ifdef _WIN32
    std::size_t checked = 0;
    while (checked < sizeof(std::uint64_t)) {
        const std::uintptr_t cur = static_cast<std::uintptr_t>(addr + checked);
        MEMORY_BASIC_INFORMATION mbi{};
        if (VirtualQuery(reinterpret_cast<LPCVOID>(cur), &mbi, sizeof(mbi)) == 0) {
            return false;
        }
        if (!IsReadableWin32Region(mbi)) {
            return false;
        }
        const std::uintptr_t base = reinterpret_cast<std::uintptr_t>(mbi.BaseAddress);
        if (cur < base || mbi.RegionSize == 0) {
            return false;
        }
        const std::size_t offset_in_region = static_cast<std::size_t>(cur - base);
        if (offset_in_region >= mbi.RegionSize) {
            return false;
        }
        const std::size_t avail = mbi.RegionSize - offset_in_region;
        checked += avail < (sizeof(std::uint64_t) - checked) ? avail
                                                             : (sizeof(std::uint64_t) - checked);
    }
    SIZE_T bytes_read = 0;
    return ReadProcessMemory(GetCurrentProcess(),
                             reinterpret_cast<LPCVOID>(static_cast<std::uintptr_t>(addr)), out,
                             sizeof(std::uint64_t), &bytes_read) != 0 &&
           bytes_read == sizeof(std::uint64_t);
#elif defined(__linux__)
    struct iovec local {
        out, sizeof(std::uint64_t)
    };
    struct iovec remote {
        reinterpret_cast<void*>(static_cast<std::uintptr_t>(addr)), sizeof(std::uint64_t)
    };
    const ssize_t n = process_vm_readv(getpid(), &local, 1, &remote, 1, 0);
    return n == static_cast<ssize_t>(sizeof(std::uint64_t));
#elif defined(__APPLE__)
    mach_vm_size_t out_size = 0;
    const kern_return_t kr = mach_vm_read_overwrite(
        mach_task_self(), static_cast<mach_vm_address_t>(addr), sizeof(std::uint64_t),
        reinterpret_cast<mach_vm_address_t>(out), &out_size);
    return kr == KERN_SUCCESS && out_size == sizeof(std::uint64_t);
#else
    (void)addr;
    return false;
#endif
}

std::uint64_t SaturatingAdd(std::uint64_t a, std::uint64_t b) {
    return a <= std::numeric_limits<std::uint64_t>::max() - b
               ? a + b
               : std::numeric_limits<std::uint64_t>::max();
}
} // namespace

void Record(std::uint64_t address, const void* data, std::uint64_t size, Source source);

int Mode() {
    static const int mode = [] {
        const char* env = std::getenv("BB_WRITE_LOG");
        return env ? std::atoi(env) : 0;
    }();
    return mode;
}

bool Enabled() {
    return Mode() == 1;
}

void NoteIntent(std::uint64_t address, const void* data, std::uint64_t size, Source source) {
    if (Mode() == 2) {
        Record(address, data, size, source);
    }
}

void Note(std::uint64_t address, const void* data, std::uint64_t size, Source source) {
    if (Enabled()) {
        Record(address, data, size, source);
    }
}

void Record(std::uint64_t address, const void* data, std::uint64_t size, Source source) {
    if (Mode() == 0) {
        return;
    }
    static thread_local const std::uint32_t tid = []() -> std::uint32_t {
#ifdef _WIN32
        return static_cast<std::uint32_t>(GetCurrentThreadId());
#elif defined(__APPLE__)
        std::uint64_t id = 0;
        pthread_threadid_np(nullptr, &id);
        return static_cast<std::uint32_t>(id);
#elif defined(__linux__)
#if defined(__ANDROID__) || \
    (defined(__GLIBC__) && (__GLIBC__ > 2 || (__GLIBC__ == 2 && __GLIBC_MINOR__ >= 30)))
        return static_cast<std::uint32_t>(gettid());
#else
        return static_cast<std::uint32_t>(::syscall(SYS_gettid));
#endif
#else
        return 0;
#endif
    }();
    Entry e{address, size, 0, BbThreads::ReadTickCounter(), source, tid};
    std::memcpy(&e.first, data, size < 8 ? size : 8);
    Push(EnsureRing(), head, e);
    // Only small writes are scanned: scanning downloads of megabytes delays them enough to hide
    // the race this log is for.
    if (size > 64) {
        return;
    }
    const auto* bytes = static_cast<const unsigned char*>(data);
    for (std::uint64_t at = (8 - (address & 7)) & 7; at + 8 <= size; at += 8) {
        std::uint64_t v;
        std::memcpy(&v, bytes + at, 8);
        if (v == Pattern) {
            Entry hit = e;
            hit.address = address + at;
            hit.first = v;
            hits[hits_head.fetch_add(1, std::memory_order_relaxed) % hits.size()] = hit;
        }
    }
}
} // namespace BbWriteLog

extern "C" void bbgpu_dump_guest_writes(void* ucontext) {
    using namespace BbWriteLog;
    if (Mode() == 0) {
        return;
    }
    std::uint64_t regs[8] = {};
#if defined(_WIN32) && (defined(__x86_64__) || defined(_M_X64))
    // The loader passes EXCEPTION_POINTERS (see signal_context.cpp).
    if (ucontext != nullptr) {
        const auto* ep = static_cast<const EXCEPTION_POINTERS*>(ucontext);
        if (ep->ContextRecord != nullptr) {
            const CONTEXT* c = ep->ContextRecord;
            regs[0] = c->Rax;
            regs[1] = c->Rbx;
            regs[2] = c->Rcx;
            regs[3] = c->Rdx;
            regs[4] = c->Rsi;
            regs[5] = c->Rdi;
            regs[6] = c->R14;
            regs[7] = c->R15;
        }
    }
#elif defined(__linux__) && defined(__x86_64__)
    if (ucontext != nullptr) {
        const auto* uc = static_cast<const ucontext_t*>(ucontext);
        const auto* g = uc->uc_mcontext.gregs;
        regs[0] = std::uint64_t(g[REG_RAX]);
        regs[1] = std::uint64_t(g[REG_RBX]);
        regs[2] = std::uint64_t(g[REG_RCX]);
        regs[3] = std::uint64_t(g[REG_RDX]);
        regs[4] = std::uint64_t(g[REG_RSI]);
        regs[5] = std::uint64_t(g[REG_RDI]);
        regs[6] = std::uint64_t(g[REG_R14]);
        regs[7] = std::uint64_t(g[REG_R15]);
    }
#else
    (void)ucontext;
#endif
    const char* names[] = {"rax", "rbx", "rcx", "rdx", "rsi", "rdi", "r14", "r15"};
    for (int i = 0; i < 8; ++i) {
        std::fprintf(stderr, "Write log: %s=%#llx\n", names[i], (unsigned long long)regs[i]);
    }
    const char* sources[] = {"backing",      "WriteData",           "fence",
                             "EOP (decoded)", "WriteData (decoded)", "EOS (decoded)"};
    const std::uint64_t now = BbThreads::ReadTickCounter();
    const auto print = [&](const Entry& e, const char* what) {
        std::fprintf(stderr,
                     "Write log: %s %s %#llx +%llu first %#llx tid %u, %.3f s before the fault\n",
                     what, e.source < 6 ? sources[e.source] : "?", (unsigned long long)e.address,
                     (unsigned long long)e.size, (unsigned long long)e.first, e.tid,
                     double(now - e.tsc) / 3.0e9);
    };
    const std::uint64_t nh = hits_head.load();
    for (std::uint64_t i = nh > hits.size() ? nh - hits.size() : 0; i < nh; ++i) {
        print(hits[i % hits.size()], "pattern");
    }
    // The block the guest read (rax) and all logged writes into it or its neighbours.
    const std::uint64_t block = regs[0];
    const std::uint64_t block_lo = block >= 0x30 ? block - 0x30 : 0;
    const std::uint64_t block_hi = SaturatingAdd(block, 0x60);
    if (block != 0) {
        for (std::int64_t delta = -0x30; delta < 0x60; delta += 8) {
            std::uint64_t at = 0;
            if (delta < 0) {
                const std::uint64_t back = static_cast<std::uint64_t>(-delta);
                if (block < back) {
                    continue;
                }
                at = block - back;
            } else {
                const std::uint64_t fwd = static_cast<std::uint64_t>(delta);
                if (block > std::numeric_limits<std::uint64_t>::max() - fwd) {
                    continue;
                }
                at = block + fwd;
            }
            std::uint64_t value = 0;
            if (SafeReadQword(at, &value)) {
                std::fprintf(stderr, "Write log: [%#llx] = %#llx\n", (unsigned long long)at,
                             (unsigned long long)value);
            } else {
                std::fprintf(stderr, "Write log: [%#llx] = <unreadable>\n",
                             (unsigned long long)at);
            }
        }
    }
    const Entry* const ring = ring_ptr.load(std::memory_order_acquire);
    const std::uint64_t n = head.load();
    if (ring != nullptr) {
        int shown = 0;
        for (std::uint64_t i = n; i-- > (n > Size ? n - Size : 0) && shown < 200;) {
            const Entry& e = ring[i % Size];
            const std::uint64_t e_end = SaturatingAdd(e.address, e.size);
            if (block != 0 && e_end > block_lo && e.address < block_hi) {
                print(e, "in block");
                ++shown;
            }
        }
        shown = 0;
        for (std::uint64_t i = n; i-- > (n > Size ? n - Size : 0) && shown < 40;) {
            const Entry& e = ring[i % Size];
            if ((e.first & 0xffffffffull) == 0x53 || (e.first >> 32) == 0x53) {
                print(e, "value 0x53");
                ++shown;
            }
        }
        // Writes that cover the chunk header the guest read (rax..rax+0x40) or the registers.
        shown = 0;
        constexpr std::uint64_t kNearWindow = 0x1000;
        for (std::uint64_t i = n; i-- > (n > Size ? n - Size : 0) && shown < 64;) {
            const Entry& e = ring[i % Size];
            const std::uint64_t e_end_near =
                SaturatingAdd(SaturatingAdd(e.address, e.size), kNearWindow);
            bool near = false;
            for (const auto r : regs) {
                if (r == 0) {
                    continue;
                }
                near |= SaturatingAdd(r, kNearWindow) > e.address && r < e_end_near;
            }
            if (near) {
                print(e, "near");
                ++shown;
            }
        }
    }
    std::fprintf(stderr, "Write log: %llu writes logged\n", (unsigned long long)n);
}
