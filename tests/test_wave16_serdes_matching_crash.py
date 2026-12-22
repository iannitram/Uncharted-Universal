#!/usr/bin/env python3
"""Wave 16 Track 2 regression and compiled C++20 behavioral tests:
- #744: gpu::common::serdes & vk_pipeline_serialization.cpp
- #772: np_matching2 ContextObject synchronization & shared_ptr ownership
- #795: bbgpu_dump_guest_writes safe RAX neighborhood reads
"""

from __future__ import annotations

import errno
import os
import pathlib
import subprocess
import tempfile
import textwrap
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _run_compiled_binary(exe_path: pathlib.Path, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """Run a compiled binary, falling back to memfd_create if the filesystem is noexec."""
    try:
        return subprocess.run(
            [str(exe_path)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except OSError as exc:
        if exc.errno != errno.EACCES or not hasattr(os, "memfd_create"):
            raise
        data = exe_path.read_bytes()
        fd = os.memfd_create("wave16_test_bin", 0)
        try:
            view = memoryview(data)
            written = 0
            while written < len(data):
                written += os.write(fd, view[written:])
            os.lseek(fd, 0, os.SEEK_SET)
            return subprocess.run(
                [f"/proc/self/fd/{fd}"],
                pass_fds=(fd,),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        finally:
            os.close(fd)


def compile_and_run_cpp20(
    source_code: str,
    *,
    extra_sources: list[pathlib.Path] | None = None,
    include_dirs: list[pathlib.Path] | None = None,
    extra_flags: list[str] | None = None,
    stub_files: dict[str, str] | None = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="wave16_cpp_") as tmpdir:
        tmp = pathlib.Path(tmpdir)
        if stub_files:
            for rel, content in stub_files.items():
                dest = tmp / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")

        main_cpp = tmp / "test_main.cpp"
        main_cpp.write_text(source_code, encoding="utf-8")
        out_bin = tmp / "test_bin"

        cmd = [
            "g++",
            "-std=c++20",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-pthread",
            f"-I{tmp}",
        ]
        for inc in include_dirs or []:
            cmd.append(f"-I{inc}")
        for flag in extra_flags or []:
            cmd.append(flag)
        cmd.append(str(main_cpp))
        for src in extra_sources or []:
            cmd.append(str(src))
        cmd.extend(["-o", str(out_bin)])

        comp = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        if comp.returncode != 0:
            raise AssertionError(
                f"C++ compilation failed (rc={comp.returncode}):\n"
                f"CMD: {' '.join(cmd)}\nSTDOUT:\n{comp.stdout}\nSTDERR:\n{comp.stderr}"
            )
        return _run_compiled_binary(out_bin, timeout=timeout)


class TestIssue744Serdes(unittest.TestCase):
    def test_serdes_header_source_invariants(self) -> None:
        serdes = (REPO_ROOT / "gpu/shadps4/common/serdes.h").read_text(encoding="utf-8")
        self.assertRegex(serdes, r"\bsize_t\s+offset\{\}\s*;")
        self.assertIn("const size_t remaining = ar.Remaining();", serdes)
        self.assertIn("if (size > remaining) {", serdes)
        self.assertIn("ar.Grow(size - remaining);", serdes)
        self.assertIn("ar.Remaining() / sizeof(size_t)", serdes)
        self.assertIn("ContainerType::static_capacity", serdes)
        self.assertIn("num_elements > tmp.max_size()", serdes)
        self.assertIn("v = std::move(tmp);", serdes)
        self.assertIn("length <= ar.Remaining() && length <= s.max_size()", serdes)

    def test_vk_pipeline_serialization_uses_try_read_and_accounts_for_count(self) -> None:
        vk_ser = (
            REPO_ROOT / "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_serialization.cpp"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "ar.Grow(6 + sizeof(size_t) + attributes.size() * sizeof(VertexAttribute));",
            vk_ser,
        )
        self.assertIn("if (!spec.Deserialize(ar) || !info.Deserialize(ar))", vk_ser)
        self.assertIn("if (!srt.CanRead(walker_func_size))", vk_ser)
        self.assertIn("if (!spec.TryRead(bits) || bits.size() != MaxStageResources)", vk_ser)
        self.assertIn("if (ch != '0' && ch != '1')", vk_ser)
        self.assertNotIn("info.Read(", vk_ser)
        self.assertNotIn("fetch.Read(", vk_ser)
        self.assertNotIn("srt.Read(", vk_ser)
        self.assertNotIn("spec.Read(", vk_ser)

    def test_serdes_cpp20_behavioral_suite(self) -> None:
        stubs = {
            "common/types.h": textwrap.dedent(
                """\
                #pragma once
                #include <cstddef>
                #include <cstdint>
                using u8 = std::uint8_t;
                using u16 = std::uint16_t;
                using u32 = std::uint32_t;
                using u64 = std::uint64_t;
                using s32 = std::int32_t;
                """
            ),
            "common/assert.h": textwrap.dedent(
                """\
                #pragma once
                #include <stdexcept>
                #include <string>
                struct SerdesAssertError : std::runtime_error {
                    explicit SerdesAssertError(const char* msg) : std::runtime_error(msg) {}
                };
                #define ASSERT_MSG(cond, ...)                                           \\
                    do {                                                                \\
                        if (!(cond)) {                                                  \\
                            throw SerdesAssertError("ASSERT_MSG failed: " #cond);       \\
                        }                                                               \\
                    } while (0)
                """
            ),
        }

        cpp = textwrap.dedent(
            """\
            #include <cassert>
            #include <cstdint>
            #include <cstring>
            #include <limits>
            #include <string>
            #include <type_traits>
            #include <vector>
            #include "common/serdes.h"

            template <typename T, size_t N>
            struct StaticVector {
                using value_type = T;
                using iterator = T*;
                static constexpr size_t static_capacity = N;

                T storage[N]{};
                size_t count = 0;

                size_t size() const { return count; }
                size_t max_size() const { return N; }
                const T* begin() const { return storage; }
                const T* end() const { return storage + count; }
                T* begin() { return storage; }
                T* end() { return storage + count; }
                T& back() { return storage[count - 1]; }
                void emplace_back() {
                    if (count >= N) {
                        throw std::out_of_range("StaticVector overflow");
                    }
                    storage[count++] = T{};
                }
            };

            struct VertexAttrStub {
                u32 a;
                u32 b;
                u32 c;
            };

            int main() {
                using Serialization::Archive;
                using Serialization::Reader;
                using Serialization::Writer;

                // Finding 1: Archive::Remaining/SizeBytes operate in size_t (64-bit)
                static_assert(std::is_same_v<decltype(std::declval<const Archive&>().Remaining()), size_t>);
                static_assert(std::is_same_v<decltype(std::declval<const Archive&>().SizeBytes()), size_t>);

                // Finding 2: Exact-fit and partial-slack Writer::Write without over-grow
                {
                    Archive ar;
                    ar.Grow(8);
                    Writer w{ar};
                    u64 v1 = 0x1122334455667788ULL;
                    w.Write(v1);
                    assert(ar.SizeBytes() == 8);
                    assert(ar.Remaining() == 0);

                    // Pre-grow with 3 bytes slack, write 5 bytes -> total size should be 13 (not 16)
                    ar.Grow(3);
                    assert(ar.SizeBytes() == 11);
                    const u8 payload[5] = {1, 2, 3, 4, 5};
                    w.Write(payload, sizeof(payload));
                    assert(ar.SizeBytes() == 13);
                    assert(ar.Remaining() == 0);

                    // FetchShaderData::Serialize pre-grow exact fit check
                    Archive fetch_ar;
                    std::vector<VertexAttrStub> attrs(3, VertexAttrStub{1, 2, 3});
                    fetch_ar.Grow(6 + sizeof(size_t) + attrs.size() * sizeof(VertexAttrStub));
                    const size_t initial_cap = fetch_ar.SizeBytes();
                    Writer fw{fetch_ar};
                    u8 hdr[6] = {1, 2, 3, 4, 5, 6};
                    fw.Write(hdr, sizeof(hdr));
                    fw.Write(attrs);
                    assert(fetch_ar.SizeBytes() == initial_cap);
                    assert(fetch_ar.IsEoS());
                }

                // Finding 3: Nested container bound (Remaining / sizeof(size_t)), rollback, static_capacity
                {
                    Archive ar;
                    Writer w{ar};
                    // Claim 2 nested vectors, but only provide 12 bytes (< 2 * sizeof(size_t))
                    const size_t bogus_outer = 2;
                    w.Write(bogus_outer);
                    const u8 trailing[12] = {};
                    w.Write(trailing, sizeof(trailing));

                    Archive read_ar{ar.TakeOff()};
                    const size_t initial_rem = read_ar.Remaining();
                    Reader r{read_ar};
                    std::vector<std::vector<u32>> nested = {{42}};
                    assert(!r.TryRead(nested));
                    assert(read_ar.Remaining() == initial_rem);
                    assert(nested.size() == 1 && nested[0].size() == 1 && nested[0][0] == 42);
                }

                {
                    // Mid-loop failure rollback leaves destination and offset untouched
                    Archive ar;
                    Writer w{ar};
                    const size_t outer_count = 2;
                    w.Write(outer_count);
                    std::vector<u32> good_inner = {7, 8};
                    w.Write(good_inner);
                    // Second inner vector claims 4 elements but has only 1 element
                    const size_t bad_inner_count = 4;
                    w.Write(bad_inner_count);
                    const u32 partial = 99;
                    w.Write(partial);

                    Archive read_ar{ar.TakeOff()};
                    const size_t initial_rem = read_ar.Remaining();
                    Reader r{read_ar};
                    std::vector<std::vector<u32>> nested = {{123}};
                    assert(!r.TryRead(nested));
                    assert(read_ar.Remaining() == initial_rem);
                    assert(nested.size() == 1 && nested[0][0] == 123);
                }

                {
                    // Fixed-capacity container limit enforced in TryRead and Read
                    Archive ar;
                    Writer w{ar};
                    std::vector<u32> five = {1, 2, 3, 4, 5};
                    w.Write(five);

                    Archive read_ar{ar.TakeOff()};
                    const size_t initial_rem = read_ar.Remaining();
                    Reader r{read_ar};
                    StaticVector<u32, 4> sv;
                    sv.emplace_back();
                    sv.back() = 77;
                    assert(!r.TryRead(sv));
                    assert(read_ar.Remaining() == initial_rem);
                    assert(sv.size() == 1 && sv.storage[0] == 77);

                    bool threw = false;
                    try {
                        r.Read(sv);
                    } catch (const SerdesAssertError&) {
                        threw = true;
                    }
                    assert(threw);

                    // Valid size <= static_capacity succeeds
                    Archive ok_ar;
                    Writer ok_w{ok_ar};
                    std::vector<u32> four = {10, 20, 30, 40};
                    ok_w.Write(four);
                    Archive ok_read_ar{ok_ar.TakeOff()};
                    Reader ok_r{ok_read_ar};
                    assert(ok_r.TryRead(sv));
                    assert(sv.size() == 4 && sv.storage[3] == 40);
                }

                // Finding 4: Read(std::string&) and TryRead(std::string&) bounds check before resize
                {
                    Archive ar;
                    Writer w{ar};
                    const size_t huge_len = (1ULL << 40);
                    w.Write(huge_len);

                    Archive read_ar{ar.TakeOff()};
                    const size_t initial_rem = read_ar.Remaining();
                    Reader r{read_ar};
                    std::string s = "untouched";
                    assert(!r.TryRead(s));
                    assert(read_ar.Remaining() == initial_rem);
                    assert(s == "untouched");

                    bool threw = false;
                    try {
                        r.Read(s);
                    } catch (const SerdesAssertError&) {
                        threw = true;
                    }
                    assert(threw);
                    assert(s == "untouched");
                }

                // Finding 4: Overflow-safe Advance / CanRead
                {
                    Archive ar;
                    ar.Grow(16);
                    ar.Advance(8);
                    Reader r{ar};
                    assert(!r.CanRead(std::numeric_limits<size_t>::max()));
                    assert(!r.CanRead(std::numeric_limits<size_t>::max() - 4));
                    bool threw = false;
                    try {
                        ar.Advance(std::numeric_limits<size_t>::max() - 2);
                    } catch (const SerdesAssertError&) {
                        threw = true;
                    }
                    assert(threw);
                }

                // Adversarial regression: Archive::Grow must not wrap unsigned size_t and shrink
                {
                    Archive ar;
                    ar.Grow(16);
                    bool threw = false;
                    try {
                        ar.Grow(std::numeric_limits<size_t>::max() - 4);
                    } catch (const SerdesAssertError&) {
                        threw = true;
                    }
                    assert(threw);
                    assert(ar.SizeBytes() == 16);
                }

                // Adversarial regression: std::vector<std::string> bounded by Remaining() / sizeof(size_t)
                {
                    Archive ar;
                    Writer w{ar};
                    const size_t bogus_strings = 3;
                    w.Write(bogus_strings);
                    const u8 trailing[16] = {}; // < 3 * sizeof(size_t)
                    w.Write(trailing, sizeof(trailing));

                    Archive read_ar{ar.TakeOff()};
                    const size_t initial_rem = read_ar.Remaining();
                    Reader r{read_ar};
                    std::vector<std::string> strs = {"keep"};
                    assert(!r.TryRead(strs));
                    assert(read_ar.Remaining() == initial_rem);
                    assert(strs.size() == 1 && strs[0] == "keep");
                }

                return 0;
            }
            """
        )

        res = compile_and_run_cpp20(
            cpp,
            include_dirs=[REPO_ROOT / "gpu/shadps4"],
            stub_files=stubs,
        )
        self.assertEqual(res.returncode, 0, msg=f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")


class TestIssue772NpMatching2(unittest.TestCase):
    def test_np_matching2_source_synchronization_invariants(self) -> None:
        base = REPO_ROOT / "gpu/shadps4/core/libraries/np/np_matching2"
        hdr = (base / "np_matching2_internal.h").read_text(encoding="utf-8")
        internal_cpp = (base / "np_matching2_internal.cpp").read_text(encoding="utf-8")
        mm_cpp = (base / "np_matching2_mm.cpp").read_text(encoding="utf-8")
        sig_cpp = (base / "np_matching2_signaling.cpp").read_text(encoding="utf-8")
        api_cpp = (base / "np_matching2.cpp").read_text(encoding="utf-8")

        # Per-context mutex and shared_ptr ownership; no request_payload_override or ContextObject::Reset
        self.assertIn("mutable std::mutex mutex;", hdr)
        self.assertIn("std::shared_ptr<ContextObject> Get(", hdr)
        self.assertIn("std::array<std::shared_ptr<ContextObject>, kMaxContexts + 1>", hdr)
        for name, text in [
            ("internal.h", hdr),
            ("internal.cpp", internal_cpp),
            ("mm.cpp", mm_cpp),
            ("signaling.cpp", sig_cpp),
            ("np_matching2.cpp", api_cpp),
        ]:
            self.assertNotIn("request_payload_override", text, f"stale override in {name}")
            self.assertNotIn("ContextObject*", text, f"raw ContextObject* in {name}")
            self.assertNotIn("room_event_payload", text, f"shared room_event_payload in {name}")

        # Detach via shared_ptr::reset() in ContextManager lifecycle
        self.assertIn("m_contexts[ctx_id].reset();", internal_cpp)
        # FireEvent snapshots callbacks under scoped ctx->mutex lock and invokes outside the lock
        self.assertIn("std::lock_guard lock(ctx->mutex);", internal_cpp)
        self.assertIn("cb = ctx->context_callback;", internal_cpp)
        self.assertIn("cb = ctx->room_event_callback;", internal_cpp)
        # Per-call payload attached to PendingEvent in GetRoomDataInternal
        self.assertIn("ev.request_payload_owner = std::move(payload_owner);", mm_cpp)
        # Signaling locks ctx.mutex when accessing room_cache/peers
        self.assertIn("std::lock_guard lock(ctx.mutex);", sig_cpp)
        # StopMatching2HandshakeThread detaches g_matching2_thread under g_matching2_thread_mutex before joining
        self.assertIn("thread_to_join = std::move(g_matching2_thread);", sig_cpp)

    def test_np_matching2_concurrent_lifecycle_and_reentrancy_cpp20(self) -> None:
        cpp = textwrap.dedent(
            """\
            #include <atomic>
            #include <cassert>
            #include <cstdint>
            #include <functional>
            #include <memory>
            #include <mutex>
            #include <thread>
            #include <unordered_map>
            #include <vector>

            struct CallbackPayload {
                std::unique_ptr<int> data;
                void* raw = nullptr;
                void Reset() {
                    data.reset();
                    raw = nullptr;
                }
            };

            struct ContextObject {
                mutable std::mutex mutex;
                uint16_t ctx_id = 0;
                bool active = true;
                bool started = true;
                std::unordered_map<uint64_t, uint32_t> room_cache;
                std::unordered_map<uint16_t, uint32_t> peers;
                std::function<void(uint16_t, void*)> callback;
            };

            class ContextManager {
            public:
                static constexpr size_t kMax = 8;

                uint16_t Create(std::function<void(uint16_t, void*)> cb) {
                    std::lock_guard lock(m_mutex);
                    for (uint16_t id = 1; id <= kMax; ++id) {
                        if (!m_contexts[id]) {
                            auto ctx = std::make_shared<ContextObject>();
                            ctx->ctx_id = id;
                            ctx->callback = std::move(cb);
                            m_contexts[id] = ctx;
                            return id;
                        }
                    }
                    return 0;
                }

                std::shared_ptr<ContextObject> Get(uint16_t id) {
                    std::lock_guard lock(m_mutex);
                    if (id == 0 || id > kMax) {
                        return nullptr;
                    }
                    return m_contexts[id];
                }

                void Destroy(uint16_t id) {
                    std::shared_ptr<ContextObject> detached;
                    {
                        std::lock_guard lock(m_mutex);
                        if (id > 0 && id <= kMax && m_contexts[id]) {
                            detached = m_contexts[id];
                            std::lock_guard ctx_lock(detached->mutex);
                            detached->active = false;
                            detached->started = false;
                            m_contexts[id].reset();
                        }
                    }
                }

            private:
                std::mutex m_mutex;
                std::shared_ptr<ContextObject> m_contexts[kMax + 1];
            };

            void FireEvent(ContextManager& mgr, uint16_t ctx_id,
                           std::shared_ptr<CallbackPayload> payload) {
                auto ctx = mgr.Get(ctx_id);
                if (!ctx) {
                    return;
                }
                std::function<void(uint16_t, void*)> cb;
                {
                    std::lock_guard lock(ctx->mutex);
                    if (!ctx->active || !ctx->started) {
                        return;
                    }
                    cb = ctx->callback;
                }
                // Callback runs with ctx->mutex released; re-entrant Destroy/Get must not deadlock.
                if (cb) {
                    cb(ctx_id, payload ? payload->raw : nullptr);
                }
            }

            int main() {
                ContextManager mgr;
                std::atomic<bool> stop{false};
                std::atomic<uint64_t> callbacks_invoked{0};
                std::atomic<uint64_t> payload_reads{0};

                auto make_cb = [&](bool reentrant_destroy) {
                    return [&, reentrant_destroy](uint16_t id, void* raw) {
                        callbacks_invoked.fetch_add(1, std::memory_order_relaxed);
                        if (raw) {
                            int v = *static_cast<int*>(raw);
                            assert(v == 1337);
                            payload_reads.fetch_add(1, std::memory_order_relaxed);
                        }
                        if (reentrant_destroy) {
                            mgr.Destroy(id);
                        } else {
                            auto again = mgr.Get(id);
                            if (again) {
                                std::lock_guard lock(again->mutex);
                                (void)again->peers.size();
                            }
                        }
                    };
                };

                // Re-entrant callback destroying its own context must not deadlock or UAF.
                {
                    uint16_t id = mgr.Create(make_cb(true));
                    auto p = std::make_shared<CallbackPayload>();
                    p->data = std::make_unique<int>(1337);
                    p->raw = p->data.get();
                    FireEvent(mgr, id, p);
                    assert(mgr.Get(id) == nullptr);
                }

                // 4-thread stress: reader, handshake, dispatch, guest lifecycle
                std::thread t_lifecycle([&]() {
                    for (int i = 0; i < 600; ++i) {
                        uint16_t id = mgr.Create(make_cb((i % 7) == 0));
                        if (id != 0) {
                            auto ctx = mgr.Get(id);
                            if (ctx) {
                                std::lock_guard lock(ctx->mutex);
                                ctx->room_cache[100 + (i % 4)] = static_cast<uint32_t>(i);
                            }
                            if ((i % 3) == 0) {
                                mgr.Destroy(id);
                            }
                        }
                    }
                    stop.store(true, std::memory_order_release);
                });

                std::thread t_reader([&]() {
                    uint32_t iter = 0;
                    while (!stop.load(std::memory_order_acquire)) {
                        for (uint16_t id = 1; id <= ContextManager::kMax; ++id) {
                            auto ctx = mgr.Get(id);
                            if (!ctx) continue;
                            std::lock_guard lock(ctx->mutex);
                            ctx->peers[static_cast<uint16_t>(iter & 7)] = iter;
                            ++iter;
                        }
                    }
                });

                std::thread t_handshake([&]() {
                    while (!stop.load(std::memory_order_acquire)) {
                        for (uint16_t id = 1; id <= ContextManager::kMax; ++id) {
                            auto ctx = mgr.Get(id);
                            if (!ctx) continue;
                            size_t peer_count = 0;
                            {
                                std::lock_guard lock(ctx->mutex);
                                peer_count = ctx->peers.size();
                            }
                            (void)peer_count;
                        }
                    }
                });

                std::thread t_dispatch([&]() {
                    while (!stop.load(std::memory_order_acquire)) {
                        for (uint16_t id = 1; id <= ContextManager::kMax; ++id) {
                            auto p = std::make_shared<CallbackPayload>();
                            p->data = std::make_unique<int>(1337);
                            p->raw = p->data.get();
                            FireEvent(mgr, id, p);
                        }
                    }
                });

                t_lifecycle.join();
                t_reader.join();
                t_handshake.join();
                t_dispatch.join();

                assert(callbacks_invoked.load() > 0);
                assert(payload_reads.load() == callbacks_invoked.load());
                return 0;
            }
            """
        )
        res = compile_and_run_cpp20(cpp)
        self.assertEqual(res.returncode, 0, msg=f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")


class TestIssue795CrashWriteLog(unittest.TestCase):
    def test_bbport_write_log_source_invariants(self) -> None:
        src = (REPO_ROOT / "gpu/shim/bbport_write_log.cpp").read_text(encoding="utf-8")
        self.assertIn("SafeReadQword(", src)
        self.assertIn("VirtualQuery(", src)
        self.assertIn("MEM_COMMIT", src)
        self.assertIn("PAGE_GUARD", src)
        self.assertIn("PAGE_NOACCESS", src)
        self.assertIn("ReadProcessMemory(", src)
        self.assertIn("process_vm_readv(", src)
        self.assertIn("mach_vm_read_overwrite(", src)
        self.assertIn("<unreadable>", src)
        self.assertIn("SaturatingAdd(", src)
        self.assertNotIn("std::memcpy(&value, reinterpret_cast<const void*>(at), 8)", src)

    def test_bbport_write_log_real_file_cpp20_behavioral(self) -> None:
        stubs = {
            "bbport_threads.h": textwrap.dedent(
                """\
                #pragma once
                #include <cstdint>
                inline std::uint64_t bbport_thread_id() { return 42; }
                """
            ),
        }

        cpp = textwrap.dedent(
            """\
            #include <cassert>
            #include <cstdint>
            #include <cstdio>
            #include <cstdlib>
            #include <cstring>
            #include <limits>
            #include <string>
            #include <sys/mman.h>
            #include <ucontext.h>
            #include <unistd.h>

            #include "bbport_write_log.h"

            static std::string capture_dump(void* uctx) {
                int pipefd[2];
                assert(pipe(pipefd) == 0);
                fflush(stderr);
                int saved_stderr = dup(STDERR_FILENO);
                assert(saved_stderr >= 0);
                assert(dup2(pipefd[1], STDERR_FILENO) >= 0);
                close(pipefd[1]);

                bbgpu_dump_guest_writes(uctx);
                fflush(stderr);

                assert(dup2(saved_stderr, STDERR_FILENO) >= 0);
                close(saved_stderr);

                std::string out;
                char buf[4096];
                for (;;) {
                    ssize_t n = read(pipefd[0], buf, sizeof(buf));
                    if (n <= 0) break;
                    out.append(buf, static_cast<size_t>(n));
                }
                close(pipefd[0]);
                return out;
            }

            static ucontext_t make_ctx_with_rax(std::uint64_t rax) {
                ucontext_t ctx{};
            #if defined(__x86_64__)
                ctx.uc_mcontext.gregs[REG_RAX] = static_cast<greg_t>(rax);
            #elif defined(__aarch64__)
                ctx.uc_mcontext.regs[0] = rax;
            #endif
                return ctx;
            }

            int main() {
                assert(setenv("BB_WRITE_LOG", "1", 1) == 0);
                assert(BbWriteLog::Enabled());

                const std::uint64_t sample = 0xdeadbeefcafebabeULL;
                BbWriteLog::Note(0x1000, &sample, sizeof(sample), BbWriteLog::WriteData);

                // 1. Null ucontext must not crash and must still dump ring buffer
                {
                    auto out = capture_dump(nullptr);
                    assert(out.find("Write log: rax=") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                // 2. RAX == 0 (underflow boundary)
                {
                    auto ctx = make_ctx_with_rax(0);
                    auto out = capture_dump(&ctx);
                    assert(out.find("Write log: rax=") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                // 3. RAX == 0x10 (partial underflow for negative deltas)
                {
                    auto ctx = make_ctx_with_rax(0x10);
                    auto out = capture_dump(&ctx);
                    assert(out.find("<unreadable>") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                // 4. RAX == UINT64_MAX - 0x10 (overflow for positive deltas)
                {
                    auto ctx = make_ctx_with_rax(std::numeric_limits<std::uint64_t>::max() - 0x10);
                    auto out = capture_dump(&ctx);
                    assert(out.find("<unreadable>") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                // 5. Two adjacent pages: first RW, second PROT_NONE guard page.
                const long page_size = sysconf(_SC_PAGESIZE);
                assert(page_size >= 4096);
                void* mem = mmap(nullptr, static_cast<size_t>(page_size * 2),
                                 PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
                assert(mem != MAP_FAILED);
                assert(mprotect(static_cast<char*>(mem) + page_size,
                                static_cast<size_t>(page_size), PROT_NONE) == 0);

                // 5a. RAX inside PROT_NONE page: all qwords unreadable, no SIGSEGV
                {
                    auto guard_addr = reinterpret_cast<std::uint64_t>(
                        static_cast<char*>(mem) + page_size + 0x100);
                    auto ctx = make_ctx_with_rax(guard_addr);
                    auto out = capture_dump(&ctx);
                    assert(out.find("<unreadable>") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                // 5b. RAX 0x10 bytes before PROT_NONE boundary: negative/zero readable, positive unreadable
                {
                    auto boundary = reinterpret_cast<std::uint64_t>(
                        static_cast<char*>(mem) + page_size);
                    auto rax_addr = boundary - 0x10;
                    const std::uint64_t sentinel = 0x1122334455667788ULL;
                    std::memcpy(reinterpret_cast<void*>(rax_addr), &sentinel, sizeof(sentinel));

                    auto ctx = make_ctx_with_rax(rax_addr);
                    auto out = capture_dump(&ctx);
                    assert(out.find("1122334455667788") != std::string::npos);
                    assert(out.find("<unreadable>") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                // 5c. Unaligned RAX straddling RW|PROT_NONE page boundary (boundary - 4): partial qword is <unreadable>, no SIGSEGV
                {
                    auto boundary = reinterpret_cast<std::uint64_t>(
                        static_cast<char*>(mem) + page_size);
                    auto straddle_addr = boundary - 4;
                    auto ctx = make_ctx_with_rax(straddle_addr);
                    auto out = capture_dump(&ctx);
                    assert(out.find("<unreadable>") != std::string::npos);
                    assert(out.find("Write log: 1 writes logged") != std::string::npos);
                }

                munmap(mem, static_cast<size_t>(page_size * 2));
                return 0;
            }
            """
        )

        res = compile_and_run_cpp20(
            cpp,
            extra_sources=[REPO_ROOT / "gpu/shim/bbport_write_log.cpp"],
            include_dirs=[REPO_ROOT / "gpu/shim"],
            stub_files=stubs,
        )
        self.assertEqual(res.returncode, 0, msg=f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
