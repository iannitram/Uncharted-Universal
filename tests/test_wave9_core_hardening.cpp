// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: Standalone C++23 unit tests for Wave 9 core hardening (#799 cache_storage, #800 UffdImpl page_manager, #798 fsr4_bench SetEnv).
// How it fits: Called by gpu/CMakeLists.txt; mirrors invariants in gpu/shadps4/video_core/cache_storage.cpp, gpu/shadps4/video_core/page_manager.cpp, and gpu/tools/fsr4_bench.cpp.
// What to read next: gpu/shadps4/video_core/cache_storage.cpp, gpu/shadps4/video_core/page_manager.cpp, and gpu/tools/fsr4_bench.cpp.

#include <atomic>
#include <cassert>
#include <cerrno>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <future>
#include <mutex>
#include <queue>
#include <stop_token>
#include <string>
#include <thread>
#include <unordered_set>
#include <vector>

#ifndef _WIN32
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>
#endif

namespace {

int g_passed = 0;

void Pass(const char* name) {
    ++g_passed;
    std::printf("[PASS] %s\n", name);
}

// ============================================================================
// #799: Cache storage helpers & invariants
// ============================================================================

template <typename T>
bool LoadVectorChecked(const std::filesystem::path& path, std::vector<T>& out,
                       size_t simulated_short_read_limit = SIZE_MAX) {
    out.clear();
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file.is_open()) {
        return false;
    }
    const std::streampos end = file.tellg();
    if (end < 0) {
        return false;
    }
    const uint64_t byte_size = static_cast<uint64_t>(end);
    if (byte_size % sizeof(T) != 0) {
        return false;
    }
    const size_t count = static_cast<size_t>(byte_size / sizeof(T));
    out.resize(count);
    file.seekg(0, std::ios::beg);
    const size_t to_read = std::min(count, simulated_short_read_limit);
    if (to_read > 0) {
        file.read(reinterpret_cast<char*>(out.data()),
                  static_cast<std::streamsize>(to_read * sizeof(T)));
    }
    const size_t elems_read =
        static_cast<size_t>(file.gcount()) / sizeof(T);
    if (elems_read != out.size()) {
        out.clear();
        return false;
    }
    return true;
}

template <typename T>
bool WriteVectorAtomicChecked(const std::filesystem::path& path, const std::vector<T>& v,
                              bool force_short_write = false) {
    auto temp{path};
    temp += ".tmp";
    bool write_ok = false;
    {
        std::ofstream file(temp, std::ios::binary | std::ios::trunc);
        if (file.is_open()) {
            const size_t elems = (force_short_write && !v.empty()) ? (v.size() - 1) : v.size();
            if (elems > 0) {
                file.write(reinterpret_cast<const char*>(v.data()),
                           static_cast<std::streamsize>(elems * sizeof(T)));
            }
            write_ok = file.good() && elems == v.size();
        }
    }
    if (!write_ok) {
        std::error_code rm_error;
        std::filesystem::remove(temp, rm_error);
        return false;
    }
    std::error_code rename_error;
    std::filesystem::rename(temp, path, rename_error);
    if (rename_error) {
        std::error_code rm_error;
        std::filesystem::remove(temp, rm_error);
        return false;
    }
    return true;
}

void TestCacheLoadVectorChecks() {
    const auto dir = std::filesystem::temp_directory_path() / "wave9_test_load_vec";
    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
    std::filesystem::create_directories(dir, ec);
    assert(!ec);

    // 1. Missing file clears stale output and returns false.
    {
        std::vector<uint32_t> out{0xdeadbeefu};
        assert(!LoadVectorChecked(dir / "missing.spv", out));
        assert(out.empty());
    }

    // 2. Valid aligned u32 file.
    {
        const auto p = dir / "valid.spv";
        const std::vector<uint32_t> expected{0x07230203u, 1u, 2u, 3u};
        assert(WriteVectorAtomicChecked(p, expected));
        std::vector<uint32_t> out{99u};
        assert(LoadVectorChecked(p, out));
        assert(out == expected);
    }

    // 3. Misaligned / truncated u32 file (10 bytes, not divisible by 4).
    {
        const auto p = dir / "misaligned.spv";
        {
            std::ofstream f(p, std::ios::binary);
            const char bytes[10] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10};
            f.write(bytes, sizeof(bytes));
        }
        std::vector<uint32_t> out{0x1234u};
        assert(!LoadVectorChecked(p, out));
        assert(out.empty());
    }

    // 4. Empty file (0 bytes) is divisible by sizeof(u32) and reads 0 elements cleanly.
    {
        const auto p = dir / "empty.spv";
        {
            std::ofstream f(p, std::ios::binary);
        }
        std::vector<uint32_t> out{42u};
        assert(LoadVectorChecked(p, out));
        assert(out.empty());
    }

    // 5. Short read rejects partial payload and clears output.
    {
        const auto p = dir / "short.spv";
        const std::vector<uint32_t> data{10u, 20u, 30u, 40u};
        assert(WriteVectorAtomicChecked(p, data));
        std::vector<uint32_t> out{99u};
        assert(!LoadVectorChecked(p, out, /*simulated_short_read_limit=*/2));
        assert(out.empty());
    }

    std::filesystem::remove_all(dir, ec);
    Pass("799_load_vector_alignment_and_short_read");
}

void TestCacheWriteVectorTmpCleanup() {
    const auto dir = std::filesystem::temp_directory_path() / "wave9_test_write_vec";
    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
    std::filesystem::create_directories(dir, ec);
    assert(!ec);

    // 1. Successful write leaves final file and no .tmp file.
    {
        const auto p = dir / "ok.bin";
        auto tmp = p;
        tmp += ".tmp";
        const std::vector<uint8_t> data{1, 2, 3, 4, 5};
        assert(WriteVectorAtomicChecked(p, data));
        assert(std::filesystem::exists(p, ec));
        assert(!std::filesystem::exists(tmp, ec));
    }

    // 2. Short write removes orphaned .tmp file and does not create target.
    {
        const auto p = dir / "short_write.bin";
        auto tmp = p;
        tmp += ".tmp";
        const std::vector<uint8_t> data{1, 2, 3, 4};
        assert(!WriteVectorAtomicChecked(p, data, /*force_short_write=*/true));
        assert(!std::filesystem::exists(p, ec));
        assert(!std::filesystem::exists(tmp, ec));
    }

    // 3. Rename failure (target is a non-empty directory) removes orphaned .tmp file.
    {
        const auto p = dir / "dir_collision.bin";
        auto tmp = p;
        tmp += ".tmp";
        std::filesystem::create_directories(p / "child", ec);
        assert(!ec);
        const std::vector<uint8_t> data{7, 8, 9};
        assert(!WriteVectorAtomicChecked(p, data));
        assert(!std::filesystem::exists(tmp, ec));
    }

    // 4. Non-throwing directory_iterator on missing directory.
    {
        std::error_code iter_ec;
        auto it = std::filesystem::directory_iterator(dir / "does_not_exist", iter_ec);
        assert(iter_ec);
        assert(it == std::filesystem::directory_iterator{});
    }

    std::filesystem::remove_all(dir, ec);
    Pass("799_write_vector_tmp_cleanup_and_nonthrowing_fs");
}

void TestCacheProcessIOQueueDrain() {
    std::mutex submit_mutex;
    std::condition_variable_any request_cv;
    std::queue<std::packaged_task<void()>> req_queue;
    std::atomic<uint32_t> num_requests{0};
    std::atomic<uint32_t> completed{0};
    std::atomic<bool> gate_open{false};

    auto worker = std::jthread([&](std::stop_token stoken) {
        for (;;) {
            std::packaged_task<void()> request{};
            {
                std::unique_lock lk{submit_mutex};
                request_cv.wait(lk, stoken, [&] { return !req_queue.empty(); });
                if (req_queue.empty()) {
                    break;
                }
                request = std::move(req_queue.front());
                req_queue.pop();
            }
            if (request.valid()) {
                request();
                request.get_future().wait();
            }
            num_requests.fetch_sub(1, std::memory_order_release);
        }
    });

    constexpr uint32_t kTasks = 64;
    // First task blocks until all remaining tasks are enqueued and stop is requested.
    {
        std::scoped_lock lk{submit_mutex};
        req_queue.emplace(std::packaged_task<void()>{[&] {
            while (!gate_open.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
            completed.fetch_add(1, std::memory_order_relaxed);
        }});
        num_requests.fetch_add(1, std::memory_order_release);
        for (uint32_t i = 1; i < kTasks; ++i) {
            req_queue.emplace(std::packaged_task<void()>{[&] {
                completed.fetch_add(1, std::memory_order_relaxed);
            }});
            num_requests.fetch_add(1, std::memory_order_release);
        }
    }
    request_cv.notify_one();

    // Request stop BEFORE opening the gate so all 63 remaining tasks are queued when stop is set.
    worker.request_stop();
    gate_open.store(true, std::memory_order_release);
    worker.join();

    assert(completed.load() == kTasks);
    assert(num_requests.load() == 0);
    assert(req_queue.empty());

    // Also verify immediate stop on an empty queue exits cleanly.
    auto idle_worker = std::jthread([&](std::stop_token stoken) {
        for (;;) {
            std::unique_lock lk{submit_mutex};
            request_cv.wait(lk, stoken, [&] { return !req_queue.empty(); });
            if (req_queue.empty()) {
                break;
            }
        }
    });
    idle_worker.request_stop();
    idle_worker.join();

    Pass("799_process_io_drains_queue_on_shutdown");
}

struct MockZipArchive {
    enum class Mode { Closed, Reading, Writing };

    std::mutex mutex;
    Mode mode{Mode::Closed};
    int reader_ends{0};
    int writer_finalizes{0};
    int writer_ends{0};
    int reads{0};
    int writes{0};
    bool fail_init_from_reader{false};

    bool Open(bool existing_valid, bool writer_init_ok = true) {
        std::scoped_lock lk{mutex};
        mode = Mode::Closed;
        if (existing_valid) {
            mode = Mode::Reading;
            return true;
        }
        ++reader_ends;
        if (!writer_init_ok) {
            return false;
        }
        mode = Mode::Writing;
        return true;
    }

    bool Load() {
        std::scoped_lock lk{mutex};
        if (mode != Mode::Reading) {
            return false;
        }
        ++reads;
        return true;
    }

    bool FinishPreload() {
        std::scoped_lock lk{mutex};
        if (mode == Mode::Writing) {
            return true;
        }
        if (mode != Mode::Reading) {
            return false;
        }
        if (fail_init_from_reader) {
            ++reader_ends;
            mode = Mode::Closed;
            return false;
        }
        mode = Mode::Writing;
        return true;
    }

    bool Write() {
        std::scoped_lock lk{mutex};
        if (mode != Mode::Writing) {
            return false;
        }
        ++writes;
        return true;
    }

    void Close() {
        std::scoped_lock lk{mutex};
        if (mode == Mode::Writing) {
            ++writer_finalizes;
            ++writer_ends;
        } else if (mode == Mode::Reading) {
            ++reader_ends;
        }
        mode = Mode::Closed;
    }
};

void TestCacheZipModeTransitions() {
    // 1. Existing valid archive: Reading -> Load -> FinishPreload -> Writing -> Write -> Close.
    {
        MockZipArchive ar;
        assert(ar.Open(/*existing_valid=*/true));
        assert(ar.mode == MockZipArchive::Mode::Reading);
        assert(ar.Load());
        assert(!ar.Write()); // rejected while still Reading
        assert(ar.FinishPreload());
        assert(ar.mode == MockZipArchive::Mode::Writing);
        assert(!ar.Load()); // rejected once Writing
        assert(ar.Write());
        ar.Close();
        assert(ar.mode == MockZipArchive::Mode::Closed);
        assert(ar.writer_finalizes == 1 && ar.writer_ends == 1 && ar.reader_ends == 0);
    }

    // 2. Missing/corrupt archive: opens directly in Writing, Load returns false cleanly,
    //    FinishPreload is an idempotent no-op, Write succeeds, Close finalizes writer.
    {
        MockZipArchive ar;
        assert(ar.Open(/*existing_valid=*/false));
        assert(ar.mode == MockZipArchive::Mode::Writing);
        assert(!ar.Load());
        assert(ar.FinishPreload()); // idempotent
        assert(ar.Write());
        ar.Close();
        assert(ar.writer_finalizes == 1 && ar.writer_ends == 1 && ar.reader_ends == 1);
    }

    // 3. Valid archive closed before FinishPreload: calls reader_end, NOT writer_finalize.
    {
        MockZipArchive ar;
        assert(ar.Open(/*existing_valid=*/true));
        ar.Close();
        assert(ar.reader_ends == 1 && ar.writer_finalizes == 0 && ar.writer_ends == 0);
    }

    // 4. Failed writer_init_from_reader closes reader and leaves archive Closed.
    {
        MockZipArchive ar;
        ar.fail_init_from_reader = true;
        assert(ar.Open(/*existing_valid=*/true));
        assert(!ar.FinishPreload());
        assert(ar.mode == MockZipArchive::Mode::Closed);
        assert(!ar.Write());
        ar.Close();
        assert(ar.reader_ends == 1 && ar.writer_finalizes == 0 && ar.writer_ends == 0);
    }

    // 5. Concurrent FinishPreload + Load/Write stress under zip_mutex.
    {
        MockZipArchive ar;
        assert(ar.Open(/*existing_valid=*/true));
        std::thread t1([&] {
            for (int i = 0; i < 200; ++i) {
                (void)ar.Load();
            }
        });
        std::thread t2([&] {
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
            (void)ar.FinishPreload();
            for (int i = 0; i < 200; ++i) {
                (void)ar.Write();
            }
        });
        t1.join();
        t2.join();
        assert(ar.writes == 200);
        ar.Close();
        assert(ar.mode == MockZipArchive::Mode::Closed);
    }

    Pass("799_zip_mode_state_machine_and_mutex");
}

// ============================================================================
// #800: UffdImpl teardown & protection ordering invariants
// ============================================================================

#ifndef _WIN32
struct MockUffdLifecycle {
    std::jthread ufd_thread;
    int uffd{-1};
    std::atomic<bool> handler_running{false};
    std::atomic<bool> saw_ebadf_in_handler{false};

    explicit MockUffdLifecycle(int fd) : uffd(fd) {
        if (uffd != -1) {
            ufd_thread = std::jthread([this](std::stop_token token) {
                handler_running.store(true, std::memory_order_release);
                while (!token.stop_requested()) {
                    pollfd pfd{};
                    pfd.fd = uffd;
                    pfd.events = POLLIN;
                    const int res = poll(&pfd, 1, 10);
                    if (res > 0 && (pfd.revents & POLLNVAL)) {
                        saw_ebadf_in_handler.store(true, std::memory_order_release);
                    }
                }
                handler_running.store(false, std::memory_order_release);
            });
        }
    }

    ~MockUffdLifecycle() {
        if (ufd_thread.joinable()) {
            ufd_thread.request_stop();
            ufd_thread.join();
        }
        if (uffd != -1) {
            close(uffd);
            uffd = -1;
        }
    }
};

void TestUffdTeardownStopsThreadAndClosesFd() {
    int fds[2] = {-1, -1};
    assert(pipe(fds) == 0);
    const int read_fd = fds[0];
    const int write_fd = fds[1];

    bool saw_ebadf = false;
    {
        MockUffdLifecycle impl(read_fd);
        while (!impl.handler_running.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        // Let poll() run a couple iterations before teardown.
        std::this_thread::sleep_for(std::chrono::milliseconds(15));
        saw_ebadf = impl.saw_ebadf_in_handler.load(std::memory_order_acquire);
    }
    assert(!saw_ebadf);

    // read_fd must be closed after ~MockUffdLifecycle().
    errno = 0;
    assert(fcntl(read_fd, F_GETFD) == -1 && errno == EBADF);
    close(write_fd);

    // Invalid fd (-1) teardown is a safe no-op.
    {
        MockUffdLifecycle invalid(-1);
    }

    Pass("800_uffd_teardown_joins_thread_and_closes_fd");
}
#endif

enum class Perm : uint8_t {
    None = 0,
    Read = 1,
    Write = 2,
    ReadWrite = 3,
};

struct MockUffdProtectModel {
    static constexpr uint64_t kPageBits = 12;
    static constexpr uint64_t kPageSize = 1ULL << kPageBits;

    struct Op {
        enum class Kind { Mprotect, UffdWp, UffdDontWake } kind;
        uint64_t addr;
        size_t size;
        Perm perm;
    };

    std::mutex read_revoked_mutex;
    std::unordered_set<uint64_t> read_revoked_pages;
    std::atomic<size_t> num_read_revoked{0};
    std::vector<Op> ops;

    void OnUnmap(uint64_t address, size_t size) {
        if (num_read_revoked.load(std::memory_order_acquire) != 0) {
            const uint64_t first = address >> kPageBits;
            const uint64_t last = (address + size + kPageSize - 1) >> kPageBits;
            std::scoped_lock lk{read_revoked_mutex};
            for (uint64_t page = first; page < last; ++page) {
                read_revoked_pages.erase(page);
            }
            num_read_revoked.store(read_revoked_pages.size(), std::memory_order_release);
        }
    }

    void Protect(uint64_t address, size_t size, Perm perms) {
        const bool allow_read = (static_cast<uint8_t>(perms) & 1u) != 0;
        const bool allow_write = (static_cast<uint8_t>(perms) & 2u) != 0;
        const uint64_t first = address >> kPageBits;
        const uint64_t last = (address + size + kPageSize - 1) >> kPageBits;
        if (!allow_read) {
            std::scoped_lock lk{read_revoked_mutex};
            ops.push_back({Op::Kind::Mprotect, address, size, Perm::None});
            for (uint64_t page = first; page < last; ++page) {
                read_revoked_pages.insert(page);
            }
            num_read_revoked.store(read_revoked_pages.size(), std::memory_order_release);
            return;
        }
        if (num_read_revoked.load(std::memory_order_acquire) != 0) {
            std::scoped_lock lk{read_revoked_mutex};
            bool has_restricted = false;
            for (uint64_t page = first; page < last; ++page) {
                if (read_revoked_pages.contains(page)) {
                    has_restricted = true;
                    break;
                }
            }
            if (has_restricted) {
                if (!allow_write) {
                    ops.push_back({Op::Kind::Mprotect, address, size, Perm::Read});
                    for (uint64_t page = first; page < last; ++page) {
                        read_revoked_pages.insert(page);
                    }
                    num_read_revoked.store(read_revoked_pages.size(), std::memory_order_release);
                    return;
                }
                for (uint64_t page = first; page < last; ++page) {
                    read_revoked_pages.erase(page);
                }
                num_read_revoked.store(read_revoked_pages.size(), std::memory_order_release);
                ops.push_back({Op::Kind::Mprotect, address, size, Perm::ReadWrite});
            }
        }
        ops.push_back({allow_write ? Op::Kind::UffdDontWake : Op::Kind::UffdWp, address, size,
                       perms});
    }
};

void TestUffdProtectNoUnprotectedReadWriteWindow() {
    MockUffdProtectModel pm;
    constexpr uint64_t kBase = 0x100000ULL;
    constexpr size_t kPage = 4096;

    // 1. Read+write watchers active -> None.
    pm.Protect(kBase, kPage, Perm::None);
    assert(pm.ops.size() == 1);
    assert(pm.ops[0].kind == MockUffdProtectModel::Op::Kind::Mprotect);
    assert(pm.ops[0].perm == Perm::None);
    assert(pm.num_read_revoked.load() == 1);

    // 2. Lift read revocation while write watchers remain active -> MUST use mprotect(Read),
    //    NEVER mprotect(ReadWrite) before UFFDIO_WRITEPROTECT_MODE_WP!
    pm.ops.clear();
    pm.Protect(kBase, kPage, Perm::Read);
    assert(pm.ops.size() == 1);
    assert(pm.ops[0].kind == MockUffdProtectModel::Op::Kind::Mprotect);
    assert(pm.ops[0].perm == Perm::Read);
    assert(pm.num_read_revoked.load() == 1);

    // 3. Lift write watchers -> restores ReadWrite and clears UFFD WP with DONTWAKE.
    pm.ops.clear();
    pm.Protect(kBase, kPage, Perm::ReadWrite);
    assert(pm.ops.size() == 2);
    assert(pm.ops[0].kind == MockUffdProtectModel::Op::Kind::Mprotect);
    assert(pm.ops[0].perm == Perm::ReadWrite);
    assert(pm.ops[1].kind == MockUffdProtectModel::Op::Kind::UffdDontWake);
    assert(pm.num_read_revoked.load() == 0);

    // 4. Fast path (no read revocation): write-protect and unprotect use UFFD only, zero mprotect.
    pm.ops.clear();
    pm.Protect(kBase, kPage, Perm::Read);
    pm.Protect(kBase, kPage, Perm::ReadWrite);
    assert(pm.ops.size() == 2);
    assert(pm.ops[0].kind == MockUffdProtectModel::Op::Kind::UffdWp);
    assert(pm.ops[1].kind == MockUffdProtectModel::Op::Kind::UffdDontWake);

    // 5. Partial overlap: page 0 is None, page 1 is normal; lifting read on [0, 2) with
    //    write watcher active restricts both pages to Read (no ReadWrite window), then
    //    ReadWrite restores both and clears tracked set.
    pm.ops.clear();
    pm.Protect(kBase, kPage, Perm::None);
    pm.Protect(kBase, 2 * kPage, Perm::Read);
    assert(pm.ops.size() == 2);
    assert(pm.ops[1].kind == MockUffdProtectModel::Op::Kind::Mprotect);
    assert(pm.ops[1].perm == Perm::Read);
    assert(pm.num_read_revoked.load() == 2);

    pm.ops.clear();
    pm.Protect(kBase, 2 * kPage, Perm::ReadWrite);
    assert(pm.ops.size() == 2);
    assert(pm.ops[0].kind == MockUffdProtectModel::Op::Kind::Mprotect);
    assert(pm.ops[0].perm == Perm::ReadWrite);
    assert(pm.ops[1].kind == MockUffdProtectModel::Op::Kind::UffdDontWake);
    assert(pm.num_read_revoked.load() == 0);

    // 6. OnUnmap clears tracked restricted pages.
    pm.Protect(kBase, kPage, Perm::None);
    assert(pm.num_read_revoked.load() == 1);
    pm.OnUnmap(kBase, kPage);
    assert(pm.num_read_revoked.load() == 0);

    Pass("800_uffd_protect_no_unprotected_rw_window");
}

// ============================================================================
// #798: Portable SetEnv helper (POSIX & Windows _putenv_s semantics)
// ============================================================================

int PortableSetEnv(const char* name, const char* value, int overwrite) {
    if (!name || !value) {
        return -1;
    }
#ifdef _WIN32
    if (!overwrite && std::getenv(name)) {
        return 0;
    }
    return _putenv_s(name, value);
#else
    return setenv(name, value, overwrite);
#endif
}

// Parameterized mirror of the #ifdef _WIN32 branch so overwrite=0 / overwrite=1
// behavior is also verified directly on Linux hosts.
template <typename GetEnvFn, typename PutEnvSFn>
int Win32SetEnvLogic(const char* name, const char* value, int overwrite, GetEnvFn&& get_env,
                     PutEnvSFn&& put_env_s) {
    if (!name || !value) {
        return -1;
    }
    if (!overwrite && get_env(name)) {
        return 0;
    }
    return put_env_s(name, value);
}

void TestFsr4BenchSetEnvHelper() {
    constexpr const char* kVar = "BB_WAVE9_TEST_ENV_798";
#ifndef _WIN32
    unsetenv(kVar);
#endif
    // Null argument checks.
    assert(PortableSetEnv(nullptr, "1", 0) == -1);
    assert(PortableSetEnv(kVar, nullptr, 1) == -1);

    // overwrite=0 sets when unset.
    assert(PortableSetEnv(kVar, "first", 0) == 0);
    assert(std::getenv(kVar) && std::strcmp(std::getenv(kVar), "first") == 0);

    // overwrite=0 preserves existing value.
    assert(PortableSetEnv(kVar, "second", 0) == 0);
    assert(std::getenv(kVar) && std::strcmp(std::getenv(kVar), "first") == 0);

    // overwrite=1 replaces existing value.
    assert(PortableSetEnv(kVar, "second", 1) == 0);
    assert(std::getenv(kVar) && std::strcmp(std::getenv(kVar), "second") == 0);

#ifndef _WIN32
    unsetenv(kVar);
#endif

    // Verify _WIN32 _putenv_s branch logic explicitly.
    std::string fake_val;
    bool is_set = false;
    int put_calls = 0;
    auto fake_get = [&](const char*) -> const char* { return is_set ? fake_val.c_str() : nullptr; };
    auto fake_put = [&](const char*, const char* v) -> int {
        ++put_calls;
        fake_val = v;
        is_set = true;
        return 0;
    };

    assert(Win32SetEnvLogic(nullptr, "1", 0, fake_get, fake_put) == -1);
    assert(Win32SetEnvLogic("X", nullptr, 1, fake_get, fake_put) == -1);
    assert(Win32SetEnvLogic("X", "1", 0, fake_get, fake_put) == 0);
    assert(put_calls == 1 && fake_val == "1");
    assert(Win32SetEnvLogic("X", "2", 0, fake_get, fake_put) == 0);
    assert(put_calls == 1 && fake_val == "1"); // overwrite=0 did not call _putenv_s
    assert(Win32SetEnvLogic("X", "2", 1, fake_get, fake_put) == 0);
    assert(put_calls == 2 && fake_val == "2"); // overwrite=1 called _putenv_s

    Pass("798_portable_setenv_overwrite_semantics");
}

} // namespace

int main() {
    TestCacheLoadVectorChecks();
    TestCacheWriteVectorTmpCleanup();
    TestCacheProcessIOQueueDrain();
    TestCacheZipModeTransitions();
#ifndef _WIN32
    TestUffdTeardownStopsThreadAndClosesFd();
#endif
    TestUffdProtectNoUnprotectedReadWriteWindow();
    TestFsr4BenchSetEnvHelper();
    std::printf("All %d Wave 9 core hardening tests passed.\n", g_passed);
    return 0;
}
