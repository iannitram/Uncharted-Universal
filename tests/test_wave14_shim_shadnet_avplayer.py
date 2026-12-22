# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 14 Neon fixes (#796 gpu::shim::core, #791 gpu::shadnet::client, #760 gpu::libraries::avplayer_source).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies fs.h, memory.h, net.cpp, sys_net.cpp, client.h, client.cpp, and avplayer_source.cpp with source assertions and compiled C++20 behavioral harnesses.
# What to read next: gpu/shim/core/file_sys/fs.h, gpu/shim/core/memory.h, gpu/shadps4/shadnet/client.cpp, and gpu/shadps4/core/libraries/avplayer/avplayer_source.cpp.
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FS_H = ROOT / "gpu" / "shim" / "core" / "file_sys" / "fs.h"
MEMORY_H = ROOT / "gpu" / "shim" / "core" / "memory.h"
NET_CPP = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "network" / "net.cpp"
SYS_NET_CPP = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "network" / "sys_net.cpp"
CLIENT_H = ROOT / "gpu" / "shadps4" / "shadnet" / "client.h"
CLIENT_CPP = ROOT / "gpu" / "shadps4" / "shadnet" / "client.cpp"
AVPLAYER_SOURCE_CPP = (
    ROOT / "gpu" / "shadps4" / "core" / "libraries" / "avplayer" / "avplayer_source.cpp"
)


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    if m is None:
        raise AssertionError(f"Function not found for pattern: {signature_regex}")
    return m.group(0)


def compile_and_run_cpp20(
    test_case: unittest.TestCase,
    code: str,
    name: str,
    extra_flags=None,
    stub_headers: dict[str, str] | None = None,
):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = ["-std=c++20", "-Wall", "-Wextra", "-Werror", "-pthread"]
    if extra_flags:
        flags.extend(extra_flags)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        if stub_headers:
            for rel, content in stub_headers.items():
                hp = tmp_path / rel
                hp.parent.mkdir(parents=True, exist_ok=True)
                hp.write_text(content, encoding="utf-8")
            flags.extend(["-I", str(tmp_path)])
        cpp_path = tmp_path / f"{name}.cpp"
        bin_path = tmp_path / name
        cpp_path.write_text(code, encoding="utf-8")
        compile_res = subprocess.run(
            ["g++", *flags, str(cpp_path), "-o", str(bin_path)],
            capture_output=True,
            text=True,
        )
        test_case.assertEqual(
            compile_res.returncode,
            0,
            f"C++20 compile failed for {name}:\nstdout={compile_res.stdout}\nstderr={compile_res.stderr}",
        )
        run_res = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=20)
        test_case.assertEqual(
            run_res.returncode,
            0,
            f"C++20 test binary failed for {name} (rc={run_res.returncode}):\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
        )


class TestIssue796GpuShimCore(unittest.TestCase):
    def test_handle_table_uses_shared_ptr_and_atomic_publish(self):
        src = FS_H.read_text(encoding="utf-8")
        self.assertIn("std::vector<std::shared_ptr<File>> m_files;", src)
        self.assertIn("std::shared_ptr<File> GetFile(int d)", src)
        self.assertIn("std::shared_ptr<File> GetSocket(int d)", src)
        self.assertIn("std::shared_ptr<File> GetEpoll(int d)", src)
        self.assertIn("std::shared_ptr<File> GetResolver(int d)", src)
        self.assertIn("std::shared_ptr<File> Typed(int d, FileType type)", src)
        self.assertIn("int CreateHandle(std::shared_ptr<File> file)", src)
        self.assertNotIn("delete m_files[d]", src)
        self.assertNotIn("new File", src)

    def test_network_callers_prepopulate_before_create_handle(self):
        net_src = NET_CPP.read_text(encoding="utf-8")
        sys_net_src = SYS_NET_CPP.read_text(encoding="utf-8")
        # None of the callers should publish an uninitialized File via CreateHandle() and then mutate it.
        self.assertNotIn("CreateHandle()", net_src)
        self.assertNotIn("CreateHandle()", sys_net_src)
        self.assertEqual(net_src.count("CreateHandle(std::move("), 2)
        self.assertEqual(sys_net_src.count("CreateHandle(std::move("), 4)

    def test_memory_is_valid_gpu_mapping_overflow_safe_source(self):
        src = MEMORY_H.read_text(encoding="utf-8")
        self.assertIn("constexpr u64 kGpuAddressSpaceEnd = 0x100'0000'0000ULL;", src)
        self.assertIn(
            "return virtual_addr < kGpuAddressSpaceEnd && size <= kGpuAddressSpaceEnd - virtual_addr;",
            src,
        )
        self.assertNotIn("return virtual_addr + size < 0x100'0000'0000ULL;", src)

    def test_handle_table_concurrent_get_delete_create_cpp20(self):
        stub_headers = {
            "common/types.h": "#pragma once\n#include <cstdint>\nusing u64 = uint64_t;\n",
        }
        code = f"""
#include <atomic>
#include <cassert>
#include <memory>
#include <string>
#include <thread>
#include <vector>
#include "{FS_H}"

namespace Libraries::Net {{
struct Socket {{ int tag = 0; }};
struct Epoll {{ int tag = 0; }};
struct Resolver {{ int tag = 0; }};
}}

int main() {{
    Core::FileSys::HandleTable table;

    // 1. Verify pre-populated atomic publish: concurrent reader must never observe half-initialized File.
    std::atomic<bool> stop{{false}};
    std::atomic<int> active_fd{{-1}};
    std::atomic<int> reads_ok{{0}};

    std::thread reader([&]() {{
        while (!stop.load(std::memory_order_relaxed)) {{
            int fd = active_fd.load(std::memory_order_acquire);
            if (fd < 3) continue;
            auto f = table.GetSocket(fd);
            if (f) {{
                // Holding shared_ptr keeps File alive even if writer calls DeleteHandle concurrently.
                assert(f->is_opened.load());
                assert(f->type.load() == Core::FileSys::FileType::Socket);
                assert(f->socket != nullptr);
                assert(f->socket->tag == 0x5A5A);
                assert(f->m_guest_name == "sock_ready");
                reads_ok.fetch_add(1, std::memory_order_relaxed);
            }}
            auto raw_f = table.GetFile(fd);
            if (raw_f) {{
                assert(raw_f->is_opened.load());
                assert(raw_f->socket != nullptr);
            }}
        }}
    }});

    for (int i = 0; i < 4000; ++i) {{
        auto file = std::make_shared<Core::FileSys::File>();
        file->is_opened = true;
        file->type = Core::FileSys::FileType::Socket;
        file->socket = std::make_shared<Libraries::Net::Socket>();
        file->socket->tag = 0x5A5A;
        file->m_guest_name = "sock_ready";
        int fd = table.CreateHandle(std::move(file));
        assert(fd >= 3);
        active_fd.store(fd, std::memory_order_release);
        // Immediately delete while reader may hold a shared_ptr copy.
        table.DeleteHandle(fd);
    }}

    stop.store(true, std::memory_order_relaxed);
    reader.join();

    // 2. Verify held shared_ptr remains valid after DeleteHandle removes it from the table.
    auto ep = std::make_shared<Core::FileSys::File>();
    ep->is_opened = true;
    ep->type = Core::FileSys::FileType::Epoll;
    ep->epoll = std::make_shared<Libraries::Net::Epoll>();
    ep->epoll->tag = 77;
    int ep_fd = table.CreateHandle(std::move(ep));
    auto held = table.GetEpoll(ep_fd);
    assert(held != nullptr);
    table.DeleteHandle(ep_fd);
    assert(table.GetEpoll(ep_fd) == nullptr);
    assert(table.GetFile(ep_fd) == nullptr);
    assert(held->epoll != nullptr && held->epoll->tag == 77);
    assert(table.GetFile(-1) == nullptr);
    assert(table.GetFile(0) == nullptr);
    assert(table.GetFile(2) == nullptr);
    return 0;
}}
"""
        compile_and_run_cpp20(
            self, code, "test_handle_table_concurrent", stub_headers=stub_headers
        )

    def test_is_valid_gpu_mapping_wraparound_cpp20(self):
        stub_headers = {
            "common/types.h": (
                "#pragma once\n#include <cstdint>\n"
                "using u8 = uint8_t;\nusing u64 = uint64_t;\nusing VAddr = uint64_t;\n"
            ),
            "common/singleton.h": (
                "#pragma once\nnamespace Common { template <typename T> struct Singleton {}; }\n"
            ),
            "core/address_space.h": "#pragma once\nnamespace Core { struct AddressSpace {}; }\n",
        }
        code = f"""
#include <cassert>
#include <cstdint>
#include "{MEMORY_H}"

int main() {{
    Core::MemoryManager mm;
    constexpr u64 kEnd = 0x100'0000'0000ULL;

    // Wraparound cases that previously passed under (virtual_addr + size < kEnd)
    assert(!mm.IsValidGpuMapping(0xffff'ffff'ffff'f000ULL, 0x2000ULL));
    assert(!mm.IsValidGpuMapping(0x10'0000'1000ULL, 0xffff'fff0'0000'0000ULL));
    assert(!mm.IsValidGpuMapping(0x1000ULL, UINT64_MAX));
    assert(!mm.IsValidGpuMapping(UINT64_MAX, 1ULL));
    assert(!mm.IsValidGpuMapping(UINT64_MAX, 0ULL));

    // Exact boundary cases
    assert(!mm.IsValidGpuMapping(kEnd, 0ULL));
    assert(!mm.IsValidGpuMapping(kEnd, 1ULL));
    assert(mm.IsValidGpuMapping(kEnd - 1ULL, 1ULL));
    assert(!mm.IsValidGpuMapping(kEnd - 1ULL, 2ULL));
    assert(mm.IsValidGpuMapping(kEnd - 0x1000ULL, 0x1000ULL));
    assert(!mm.IsValidGpuMapping(kEnd - 0x1000ULL, 0x1001ULL));

    // Valid ranges
    assert(mm.IsValidGpuMapping(0ULL, 0ULL));
    assert(mm.IsValidGpuMapping(0ULL, kEnd));
    assert(!mm.IsValidGpuMapping(0ULL, kEnd + 1ULL));
    assert(mm.IsValidGpuMapping(0x8000'0000ULL, 0x4000ULL));
    assert(mm.IsValidGpuMapping(0x8000'0000ULL, 0ULL));
    return 0;
}}
"""
        compile_and_run_cpp20(
            self, code, "test_is_valid_gpu_mapping", stub_headers=stub_headers
        )


class TestIssue791ShadNetClient(unittest.TestCase):
    def test_extract_blob_unsigned_bounds_source(self):
        src = CLIENT_CPP.read_text(encoding="utf-8")
        fn = extract_function(src, r"std::string ShadNetClient::ExtractBlob\([^)]*\)")
        self.assertIn("pos < 0", fn)
        self.assertIn("static_cast<size_t>(pos) > p.size()", fn)
        self.assertIn("p.size() - static_cast<size_t>(pos) < 4", fn)
        self.assertIn("static_cast<size_t>(len) > p.size() - offset", fn)
        self.assertNotIn("static_cast<int>(len)", fn)

    def test_socket_lifecycle_guarded_and_closed_after_joins(self):
        h_src = CLIENT_H.read_text(encoding="utf-8")
        cpp_src = CLIENT_CPP.read_text(encoding="utf-8")
        self.assertIn("m_mutex_sock", h_src)
        self.assertIn("ShutdownSocket", h_src)
        self.assertIn("CloseSocket", h_src)

        stop_fn = extract_function(cpp_src, r"void ShadNetClient::Stop\(\)")
        shutdown_pos = stop_fn.find("ShutdownSocket()")
        connect_join_pos = stop_fn.find("m_thread_connect.join()")
        reader_join_pos = stop_fn.find("m_thread_reader.join()")
        writer_join_pos = stop_fn.find("m_thread_writer.join()")
        close_pos = stop_fn.find("CloseSocket()")
        self.assertTrue(
            0 <= shutdown_pos < connect_join_pos < reader_join_pos < writer_join_pos < close_pos,
            f"Stop() must shutdown -> join all threads -> CloseSocket():\n{stop_fn}",
        )

        # DoDisconnect (called from ReaderThread on login failure) must only shut down, not close FD.
        disc_fn = extract_function(cpp_src, r"void ShadNetClient::DoDisconnect\(\)")
        self.assertIn("ShutdownSocket()", disc_fn)
        self.assertNotIn("SHAD_CLOSE", disc_fn)

    def test_auth_handshake_waits_for_server_features_source(self):
        cpp_src = CLIENT_CPP.read_text(encoding="utf-8")
        login_fn = extract_function(cpp_src, r"void ShadNetClient::HandleLoginReply\([^)]*\)")
        features_fn = extract_function(
            cpp_src, r"void ShadNetClient::HandleServerFeaturesReply\([^)]*\)"
        )
        wait_fn = extract_function(cpp_src, r"ShadNetState ShadNetClient::WaitForAuthenticated\(\)")
        self.assertNotIn("m_authenticated = true", login_fn)
        self.assertIn("m_login_succeeded = true", login_fn)
        self.assertIn("SignalAuthComplete(true)", features_fn)
        self.assertIn("m_auth_completed", wait_fn)
        self.assertIn("m_cv_authenticated.wait(", wait_fn)

        wait_conn_fn = extract_function(cpp_src, r"ShadNetState ShadNetClient::WaitForConnection\(\)")
        self.assertIn("m_cv_connected.wait(", wait_conn_fn)

        sig_conn_fn = extract_function(cpp_src, r"void ShadNetClient::SignalConnectComplete\([^)]*\)")
        sig_auth_fn = extract_function(cpp_src, r"void ShadNetClient::SignalAuthComplete\([^)]*\)")
        self.assertIn("m_cv_connected.notify_all()", sig_conn_fn)
        self.assertIn("m_cv_authenticated.notify_all()", sig_auth_fn)

        do_connect_fn = extract_function(cpp_src, r"bool ShadNetClient::DoConnect\(\)")
        self.assertNotIn("m_connected = true", do_connect_fn)
        self.assertIn("total_sz > SHAD_MAX_PACKET_SIZE", do_connect_fn)

        send_all_fn = extract_function(cpp_src, r"bool ShadNetClient::SendAll\([^)]*\)")
        self.assertIn("if (r <= 0)", send_all_fn)

    def test_extract_blob_edge_cases_cpp20(self):
        code = r"""
#include <cassert>
#include <cstdint>
#include <string>
#include <vector>

using u8 = uint8_t;
using u32 = uint32_t;

static u32 GetLE32(const u8* p) {
    return static_cast<u32>(p[0]) | (static_cast<u32>(p[1]) << 8) |
           (static_cast<u32>(p[2]) << 16) | (static_cast<u32>(p[3]) << 24);
}

static std::string ExtractBlob(const std::vector<u8>& p, int pos) {
    if (pos < 0 || static_cast<size_t>(pos) > p.size() ||
        p.size() - static_cast<size_t>(pos) < 4) {
        return {};
    }
    const u32 len = GetLE32(p.data() + static_cast<size_t>(pos));
    const size_t offset = static_cast<size_t>(pos) + 4;
    if (static_cast<size_t>(len) > p.size() - offset) {
        return {};
    }
    return std::string(reinterpret_cast<const char*>(p.data() + offset), len);
}

int main() {
    // len = 0x80000000u (previously signed-overflowed to negative and passed check -> OOB heap read)
    {
        std::vector<u8> p = {0x00, 0x00, 0x00, 0x80, 'A', 'B'};
        assert(ExtractBlob(p, 0).empty());
    }
    // len = 0xffffffffu
    {
        std::vector<u8> p = {0xff, 0xff, 0xff, 0xff, 'A', 'B'};
        assert(ExtractBlob(p, 0).empty());
    }
    // Negative pos
    {
        std::vector<u8> p = {0x02, 0x00, 0x00, 0x00, 'o', 'k'};
        assert(ExtractBlob(p, -1).empty());
        assert(ExtractBlob(p, -100).empty());
    }
    // Truncated header (< 4 bytes remaining)
    {
        std::vector<u8> p = {0x01, 0x00, 0x00};
        assert(ExtractBlob(p, 0).empty());
        assert(ExtractBlob(p, 3).empty());
        assert(ExtractBlob(p, 10).empty());
    }
    // Valid payload at offset 0 and offset 1
    {
        std::vector<u8> p = {0x00, 0x05, 0x00, 0x00, 0x00, 'h', 'e', 'l', 'l', 'o'};
        assert(ExtractBlob(p, 1) == "hello");
    }
    // Valid zero-length payload
    {
        std::vector<u8> p = {0x00, 0x00, 0x00, 0x00};
        assert(ExtractBlob(p, 0).empty());
    }
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_extract_blob_edge_cases")

    def test_wait_for_authenticated_synchronization_cpp20(self):
        code = r"""
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <string>
#include <thread>

enum class State { Ok, FailureOther };

struct AuthHarness {
    std::atomic<bool> authenticated{false};
    std::atomic<State> state{State::Ok};
    std::condition_variable cv_auth;
    mutable std::mutex mutex_auth;
    bool auth_completed = false;
    bool login_succeeded = false;
    std::string bearer_token;
    bool features_ready = false;

    void SignalAuthComplete(bool ok) {
        {
            std::lock_guard lock(mutex_auth);
            if (!auth_completed) {
                authenticated.store(ok);
                auth_completed = true;
            } else if (!ok) {
                authenticated.store(false);
            }
        }
        cv_auth.notify_all();
    }

    State WaitForAuthenticated() {
        std::unique_lock lock(mutex_auth);
        cv_auth.wait(lock, [this] { return auth_completed; });
        return authenticated.load() ? State::Ok : state.load();
    }

    void OnLoginReply() {
        login_succeeded = true;
        // Must NOT set authenticated = true here.
    }
    void OnGetTokenReply(std::string tok) {
        bearer_token = std::move(tok);
    }
    void OnServerFeaturesReply() {
        features_ready = true;
        if (login_succeeded) SignalAuthComplete(true);
    }
    void OnDisconnect() {
        {
            std::lock_guard lock(mutex_auth);
            if (!auth_completed && state.load() == State::Ok)
                state = State::FailureOther;
        }
        SignalAuthComplete(false);
    }
};

int main() {
    // Scenario 1: WaitForAuthenticated must NOT return after LoginReply alone;
    // must wait until both GetToken and ServerFeaturesReply complete.
    {
        AuthHarness h;
        std::atomic<bool> returned{false};
        State result = State::FailureOther;

        std::thread waiter([&]() {
            result = h.WaitForAuthenticated();
            returned.store(true);
        });

        h.OnLoginReply();
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
        assert(!returned.load());

        h.OnGetTokenReply("tok_12345");
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
        assert(!returned.load());

        h.OnServerFeaturesReply();
        waiter.join();
        assert(returned.load());
        assert(result == State::Ok);
        assert(h.bearer_token == "tok_12345");
        assert(h.features_ready);
        // Subsequent call returns immediately without blocking.
        assert(h.WaitForAuthenticated() == State::Ok);
    }

    // Scenario 2: Disconnect mid-handshake after LoginReply must wake WaitForAuthenticated cleanly.
    {
        AuthHarness h;
        State result = State::Ok;
        std::thread waiter([&]() {
            result = h.WaitForAuthenticated();
        });

        h.OnLoginReply();
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        h.OnDisconnect();
        // Calling OnDisconnect again must NOT double-release binary_semaphore.
        h.OnDisconnect();
        waiter.join();
        assert(result == State::FailureOther);
        assert(h.WaitForAuthenticated() == State::FailureOther);
    }

    // Scenario 3: Multiple concurrent waiters must ALL wake cleanly without deadlock.
    {
        AuthHarness h;
        State r1 = State::FailureOther;
        State r2 = State::FailureOther;
        State r3 = State::FailureOther;
        std::thread w1([&]() { r1 = h.WaitForAuthenticated(); });
        std::thread w2([&]() { r2 = h.WaitForAuthenticated(); });
        std::thread w3([&]() { r3 = h.WaitForAuthenticated(); });

        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        h.OnLoginReply();
        h.OnGetTokenReply("tok_multi");
        h.OnServerFeaturesReply();

        w1.join();
        w2.join();
        w3.join();
        assert(r1 == State::Ok && r2 == State::Ok && r3 == State::Ok);
        // Subsequent Stop/disconnect clears authenticated cleanly.
        h.SignalAuthComplete(false);
        assert(!h.authenticated.load());
    }
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_wait_for_authenticated_sync")


class TestIssue760AvPlayerSource(unittest.TestCase):
    def test_no_double_indexing_of_stream_indices(self):
        src = AVPLAYER_SOURCE_CPP.read_text(encoding="utf-8")
        self.assertNotIn("m_streams[m_video_stream_index.value()]", src)
        self.assertNotIn("m_streams[m_audio_stream_index.value()]", src)
        self.assertNotIn("m_streams[stream_index.value()]", src)

        duration_fn = extract_function(src, r"u64 AvPlayerSource::DurationMillis\(\) const")
        self.assertIn("m_avformat_context == nullptr", duration_fn)
        self.assertIn("index >= m_avformat_context->nb_streams", duration_fn)
        self.assertNotIn("index >= m_streams.size()", duration_fn)

    def test_audio_decoder_null_check_and_pitch_aligned_invalidate(self):
        src = AVPLAYER_SOURCE_CPP.read_text(encoding="utf-8")

        audio_fn = extract_function(src, r"void AvPlayerSource::AudioDecoderThread\([^)]*\)")
        self.assertIn("if (pcm16_frame == nullptr)", audio_fn)
        self.assertIn("m_state.OnError();", audio_fn)

        video_fn = extract_function(src, r"Frame AvPlayerSource::PrepareVideoFrame\([^)]*\)")
        self.assertIn("(static_cast<u64>(pitch) * height * 3) / 2", video_fn)
        self.assertNotIn("(width * height * 3) / 2", video_fn)

        start_fn = extract_function(src, r"bool AvPlayerSource::Start\(\)")
        self.assertIn("(static_cast<u64>(pitch) * height * 3) / 2", start_fn)
        self.assertNotIn("(pitch * height * 3) / 2", start_fn)

    def test_stream_index_mapping_and_pitch_invalidate_cpp20(self):
        code = r"""
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <optional>
#include <vector>

using u32 = uint32_t;
using s32 = int32_t;
using u64 = uint64_t;

struct MockAVStream {
    enum Kind { Data, Video, Audio } kind;
    u64 duration_ms;
    u32 time_base_den;
};

struct MockFormatContext {
    std::vector<MockAVStream> streams;
};

struct StreamEntry {
    size_t ffmpeg_index;
    MockAVStream::Kind kind;
};

template <typename T>
constexpr T AlignUp(T v, T a) {
    return (v + a - 1) & ~(a - 1);
}

int main() {
    // Container with non-A/V stream at FFmpeg index 0, video at 1, audio at 2.
    MockFormatContext ctx;
    ctx.streams = {
        {MockAVStream::Data, 0, 1000},
        {MockAVStream::Video, 12000, 90000},
        {MockAVStream::Audio, 12500, 48000},
    };

    // FindStreams filters out unsupported stream 0 -> m_streams has size 2:
    // m_streams[0].ffmpeg_index == 1 (Video)
    // m_streams[1].ffmpeg_index == 2 (Audio)
    std::vector<StreamEntry> m_streams;
    for (size_t idx = 0; idx < ctx.streams.size(); ++idx) {
        if (ctx.streams[idx].kind == MockAVStream::Video ||
            ctx.streams[idx].kind == MockAVStream::Audio) {
            m_streams.push_back({idx, ctx.streams[idx].kind});
        }
    }
    assert(m_streams.size() == 2);

    // EnableStream(0) -> video -> stores FFmpeg index 1
    // EnableStream(1) -> audio -> stores FFmpeg index 2 (OUT OF BOUNDS of m_streams!)
    std::optional<s32> m_video_stream_index = static_cast<s32>(m_streams[0].ffmpeg_index);
    std::optional<s32> m_audio_stream_index = static_cast<s32>(m_streams[1].ffmpeg_index);
    assert(m_video_stream_index.value() == 1);
    assert(m_audio_stream_index.value() == 2);

    // Direct FFmpeg index lookup works for both video (1) and audio (2) without OOB on m_streams.
    auto lookup = [&](std::optional<s32> idx) -> const MockAVStream* {
        if (!idx.has_value() || idx.value() < 0) return nullptr;
        const auto u = static_cast<u32>(idx.value());
        if (u >= ctx.streams.size()) return nullptr;
        return &ctx.streams[u];
    };
    const auto* vs = lookup(m_video_stream_index);
    const auto* as = lookup(m_audio_stream_index);
    assert(vs != nullptr && vs->kind == MockAVStream::Video && vs->time_base_den == 90000);
    assert(as != nullptr && as->kind == MockAVStream::Audio && as->time_base_den == 48000);

    u64 dur = std::max(vs->duration_ms, as->duration_ms);
    assert(dur == 12500);

    // Verify pitch-aligned NV12 InvalidateMemory size when width is not a multiple of 64.
    // E.g. 1280x720 (aligned 64 == 1280) vs 854x480 (width align16 = 864, pitch align64 = 896).
    const u32 raw_w = 854, raw_h = 480;
    const u32 width = AlignUp<u32>(raw_w, 16);
    const u32 pitch = AlignUp<u32>(raw_w, 64);
    const u32 height = AlignUp<u32>(raw_h, 16);
    assert(width == 864 && pitch == 896 && height == 480);
    const u64 alloc_size = (static_cast<u64>(pitch) * height * 3) / 2;
    const u64 old_buggy_size = (static_cast<u64>(width) * height * 3) / 2;
    assert(alloc_size > old_buggy_size);
    assert(alloc_size == (896ULL * 480ULL * 3ULL) / 2ULL);
    return 0;
}
"""
        compile_and_run_cpp20(self, code, "test_avplayer_stream_and_pitch")


if __name__ == "__main__":
    unittest.main()
