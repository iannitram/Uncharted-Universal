# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 13 Neon GPU network/HTTP/UPnP fixes (#768, #767, #766, #765, #764).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies net_upnp.cpp, net_epoll.h, net.h, net.cpp, net_resolver.h, net_resolver.cpp, http2.cpp, and http.cpp with both source-level checks and compiled C++20 behavioral harnesses.
# What to read next: gpu/shadps4/core/libraries/network/net_upnp.cpp, net_epoll.h, net.cpp, net_resolver.cpp, http2.cpp, and http.cpp.
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NET_DIR = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "network"


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    if m is None:
        raise AssertionError(f"Function not found for pattern: {signature_regex}")
    return m.group(0)


def compile_and_run_cpp20(test_case: unittest.TestCase, code: str, name: str, extra_flags=None):
    if shutil.which("g++") is None:
        test_case.skipTest("g++ not available")
    flags = ["-std=c++20", "-Wall", "-Wextra", "-Werror", "-pthread"]
    if extra_flags:
        flags.extend(extra_flags)
    with tempfile.TemporaryDirectory() as tmp:
        cpp_path = Path(tmp) / f"{name}.cpp"
        bin_path = Path(tmp) / name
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
        run_res = subprocess.run([str(bin_path)], capture_output=True, text=True)
        test_case.assertEqual(
            run_res.returncode,
            0,
            f"C++20 test binary failed for {name} (rc={run_res.returncode}):\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
        )


class TestSpdxHeaders(unittest.TestCase):
    def test_upstream_spdx_headers_preserved(self):
        files = [
            NET_DIR / "net_upnp.cpp",
            NET_DIR / "net_epoll.h",
            NET_DIR / "net.h",
            NET_DIR / "net.cpp",
            NET_DIR / "net_resolver.h",
            NET_DIR / "net_resolver.cpp",
            NET_DIR / "http2.cpp",
            NET_DIR / "http.cpp",
        ]
        for path in files:
            head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
            self.assertIn(
                "SPDX-License-Identifier: GPL-2.0-or-later",
                head,
                f"Missing upstream SPDX header in {path}",
            )


class TestNetUpnpFixes768(unittest.TestCase):
    def setUp(self):
        self.src = (NET_DIR / "net_upnp.cpp").read_text(encoding="utf-8")

    def test_discover_thread_frees_urls_on_non_1_non_0_and_locks_m_done(self):
        body = extract_function(self.src, r"void UPnPClient::DiscoverThread\(")
        self.assertRegex(
            body,
            r"if\s*\(\s*ret\s*!=\s*1\s*\)\s*\{[^}]*if\s*\(\s*ret\s*!=\s*0\s*\)\s*\{\s*FreeUPNPUrls\(&m_urls\);\s*\}",
            "DiscoverThread must call FreeUPNPUrls(&m_urls) when ret != 1 and ret != 0",
        )
        self.assertIn("std::lock_guard lock(m_mutex);", body)
        # Ensure m_done = true only appears once, inside the locked signal_done helper.
        self.assertEqual(
            len(re.findall(r"\bm_done\s*=\s*true\s*;", body)),
            1,
            "m_done = true should only be set via the mutex-guarded helper",
        )

    def test_discover_thread_cpp20_behavior(self):
        fn_src = extract_function(self.src, r"void UPnPClient::DiscoverThread\(")
        harness = f"""
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <mutex>
#include <thread>
#include <arpa/inet.h>

using u32 = unsigned int;
using u16 = unsigned short;

#define LOG_INFO(...) ((void)0)
#define LOG_WARNING(...) ((void)0)
#define UPNP_LOCAL_PORT_ANY 0
#define UPNPCOMMAND_SUCCESS 0
#define MINIUPNPC_API_VERSION 18

struct UPNPDev {{ int dummy; }};
struct UPNPUrls {{ char* controlURL = nullptr; }};
struct IGDdatas {{ struct {{ char servicetype[32]; }} first; }};

static UPNPDev g_dev{{1}};
static int g_mock_devlist_nonnull = 1;
static int g_mock_igd_ret = 0;
static int g_mock_ext_ip_ret = UPNPCOMMAND_SUCCESS;
static int g_free_urls_count = 0;
static int g_free_devlist_count = 0;

static UPNPDev* upnpDiscover(int, const char*, const char*, int, int, unsigned char, int* err) {{
    if (err) *err = 0;
    return g_mock_devlist_nonnull ? &g_dev : nullptr;
}}
static void freeUPNPDevlist(UPNPDev*) {{ g_free_devlist_count++; }}
static int UPNP_GetValidIGD(UPNPDev*, UPNPUrls* urls, IGDdatas*, char*, int, char*, int) {{
    if (g_mock_igd_ret != 0) {{
        urls->controlURL = const_cast<char*>("http://mock/ctrl");
    }}
    return g_mock_igd_ret;
}}
static void FreeUPNPUrls(UPNPUrls* urls) {{
    g_free_urls_count++;
    urls->controlURL = nullptr;
}}
static int UPNP_GetExternalIPAddress(const char*, const char*, char* ip) {{
    if (g_mock_ext_ip_ret == UPNPCOMMAND_SUCCESS) {{
        std::strcpy(ip, "203.0.113.5");
    }}
    return g_mock_ext_ip_ret;
}}

class UPnPClient {{
public:
    bool WaitReady(int timeout_ms) {{
        std::unique_lock lock(m_mutex);
        m_cv.wait_for(lock, std::chrono::milliseconds(timeout_ms), [this] {{ return m_done.load(); }});
        return m_available.load();
    }}
    void DiscoverThread();

    std::atomic<bool> m_done{{false}};
    std::atomic<bool> m_available{{false}};
    std::atomic<u32> m_external_ip_nbo{{0}};
    char m_external_ip_str[16]{{}};
    char m_lan_addr[64]{{}};
    UPNPUrls m_urls{{}};
    IGDdatas m_data{{}};
    std::mutex m_mutex;
    std::condition_variable m_cv;
}};

{fn_src}

int main() {{
    // ret == 0: no URLs allocated, FreeUPNPUrls must not be called
    {{
        g_mock_devlist_nonnull = 1;
        g_mock_igd_ret = 0;
        g_free_urls_count = 0;
        UPnPClient c;
        c.DiscoverThread();
        assert(c.m_done.load());
        assert(!c.m_available.load());
        assert(g_free_urls_count == 0);
    }}
    // ret == 2 and ret == 3: FreeUPNPUrls MUST be called to avoid leak
    for (int ret : {{2, 3}}) {{
        g_mock_devlist_nonnull = 1;
        g_mock_igd_ret = ret;
        g_free_urls_count = 0;
        UPnPClient c;
        c.DiscoverThread();
        assert(c.m_done.load());
        assert(!c.m_available.load());
        assert(g_free_urls_count == 1);
    }}
    // ret == 1 with ext IP failure: FreeUPNPUrls called
    {{
        g_mock_devlist_nonnull = 1;
        g_mock_igd_ret = 1;
        g_mock_ext_ip_ret = -1;
        g_free_urls_count = 0;
        UPnPClient c;
        c.DiscoverThread();
        assert(c.m_done.load());
        assert(!c.m_available.load());
        assert(g_free_urls_count == 1);
    }}
    // Multi-threaded WaitReady + DiscoverThread wakeup stress test
    for (int iter = 0; iter < 50; ++iter) {{
        g_mock_devlist_nonnull = 1;
        g_mock_igd_ret = 1;
        g_mock_ext_ip_ret = UPNPCOMMAND_SUCCESS;
        UPnPClient c;
        std::thread t(&UPnPClient::DiscoverThread, &c);
        auto start = std::chrono::steady_clock::now();
        bool ok = c.WaitReady(2000);
        auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - start).count();
        t.join();
        assert(ok);
        assert(elapsed < 1000);
    }}
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_upnp_768")


class TestNetEpollNullNameFixes767(unittest.TestCase):
    def setUp(self):
        self.epoll_h = (NET_DIR / "net_epoll.h").read_text(encoding="utf-8")
        self.net_cpp = (NET_DIR / "net.cpp").read_text(encoding="utf-8")

    def test_epoll_ctor_and_net_create_guard_null_name(self):
        self.assertIn('explicit Epoll(const char* name_) : name(name_ ? name_ : "anon")', self.epoll_h)
        create_body = extract_function(self.net_cpp, r"int PS4_SYSV_ABI sceNetEpollCreate\(")
        self.assertIn('name ? name : "(null)"', create_body)
        self.assertIn('epoll->m_guest_name = name ? name : "";', create_body)

        pool_body = extract_function(self.net_cpp, r"int PS4_SYSV_ABI sceNetPoolCreate\(")
        self.assertNotIn("std::string(name)", pool_body)
        self.assertIn('name ? name : "(null)"', pool_body)

    def test_epoll_null_name_and_vector_move_cpp20(self):
        m = re.search(r"struct Epoll \{.*?\n\};", self.epoll_h, re.DOTALL)
        self.assertIsNotNone(m, "struct Epoll not found in net_epoll.h")
        epoll_struct = m.group(0)
        harness = f"""
#include <cassert>
#include <cstdint>
#include <deque>
#include <mutex>
#include <string>
#include <utility>
#include <vector>
#include <sys/epoll.h>
#include <unistd.h>

using u32 = uint32_t;
using u64 = uint64_t;
#define ASSERT(x) assert(x)

struct OrbisNetEpollEvent {{
    u32 events;
    u64 ident;
    u64 data;
}};
using epoll_handle = int;

{epoll_struct}

int main() {{
    Epoll anon(nullptr);
    assert(anon.name == "anon");
    assert(anon.epoll_fd != -1);
    anon.Destroy();
    assert(anon.Destroyed());

    Epoll named("game_epoll");
    assert(named.name == "game_epoll");
    named.Destroy();

    // Verify std::vector<Epoll> move construction/assignment still compiles and works
    std::vector<Epoll> vec;
    vec.emplace_back(nullptr);
    assert(vec[0].name == "anon");
    vec[0].Destroy();
    vec[0] = Epoll("reused");
    assert(vec[0].name == "reused");
    assert(!vec[0].Destroyed());
    vec[0].Destroy();
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_epoll_767")


class TestNetModuleFixes766(unittest.TestCase):
    def setUp(self):
        self.net_h = (NET_DIR / "net.h").read_text(encoding="utf-8")
        self.net_cpp = (NET_DIR / "net.cpp").read_text(encoding="utf-8")
        self.resolver_h = (NET_DIR / "net_resolver.h").read_text(encoding="utf-8")
        self.resolver_cpp = (NET_DIR / "net_resolver.cpp").read_text(encoding="utf-8")

    def test_finding1_epoll_wait_validation_locking_and_error_delivery(self):
        ctl_body = extract_function(self.net_cpp, r"int PS4_SYSV_ABI sceNetEpollControl\(")
        self.assertIn("std::scoped_lock lock{epoll->m_mutex};", ctl_body)

        wait_body = extract_function(self.net_cpp, r"int PS4_SYSV_ABI sceNetEpollWait\(")
        self.assertIn("if (maxevents <= 0)", wait_body)
        self.assertIn("ORBIS_NET_ERROR_EINVAL", wait_body)
        self.assertIn("if (events == nullptr)", wait_body)
        self.assertIn("ORBIS_NET_ERROR_EFAULT", wait_body)
        self.assertLess(
            wait_body.index("if (maxevents <= 0)"),
            wait_body.index("std::vector<epoll_event> native_events"),
            "maxevents validation must precede native_events allocation",
        )
        self.assertLess(
            wait_body.index("if (events == nullptr)"),
            wait_body.index("std::vector<epoll_event> native_events"),
            "events nullptr validation must precede native_events allocation",
        )
        self.assertIn("std::scoped_lock lock{epoll->m_mutex};", wait_body)
        self.assertNotIn("Resolution failed, shouldn't appear.", wait_body)

    def test_finding1_epoll_wait_cpp20_behavior(self):
        wait_fn = extract_function(self.net_cpp, r"int PS4_SYSV_ABI sceNetEpollWait\(")
        harness = f"""
#include <algorithm>
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <deque>
#include <memory>
#include <mutex>
#include <ranges>
#include <string>
#include <utility>
#include <vector>
#include <sys/epoll.h>
#include <unistd.h>

using u32 = uint32_t;
using u64 = uint64_t;
using OrbisNetId = int;

constexpr int ORBIS_OK = 0;
constexpr int ORBIS_NET_EBADF = 9;
constexpr int ORBIS_NET_EFAULT = 14;
constexpr int ORBIS_NET_EINVAL = 22;
constexpr int ORBIS_NET_EINTR = 4;
constexpr int ORBIS_NET_EINTERNAL = 204;
constexpr int ORBIS_NET_ERROR_EBADF = static_cast<int>(0x80410109);
constexpr int ORBIS_NET_ERROR_EFAULT = static_cast<int>(0x8041010e);
constexpr int ORBIS_NET_ERROR_EINVAL = static_cast<int>(0x80410116);
constexpr int ORBIS_NET_ERROR_EINTR = static_cast<int>(0x80410104);
constexpr int ORBIS_NET_ERROR_EINTERNAL = static_cast<int>(0x804101cc);
constexpr int ORBIS_NET_ERROR_RESOLVER_ENOHOST = static_cast<int>(0x804101e6);
constexpr u32 ORBIS_NET_EPOLLDESCID = 0x00010000;

#define PS4_SYSV_ABI
#define LOG_DEBUG(...) ((void)0)
#define LOG_TRACE(...) ((void)0)
#define LOG_ERROR(...) ((void)0)



static int g_net_errno = 0;
static int* sceNetErrnoLoc() {{ return &g_net_errno; }}
static u32 ConvertEpollEventsOut(u32 e) {{ return e; }}

union OrbisNetEpollData {{
    void* ptr;
    u32 u32_val;
    u64 data_u64;
}};
struct OrbisNetEpollEvent {{
    u32 events;
    u64 ident;
    OrbisNetEpollData data;
}};

struct Epoll {{
    std::vector<std::pair<u32, OrbisNetEpollEvent>> events{{}};
    std::string name = "test";
    int epoll_fd = -1;
    std::deque<u32> async_resolutions{{}};
    std::mutex m_mutex;
}};

struct Resolver {{
    int resolution_error = ORBIS_OK;
    bool fail_next = false;
    void Resolve() {{
        resolution_error = fail_next ? ORBIS_NET_ERROR_RESOLVER_ENOHOST : ORBIS_OK;
    }}
}};

struct MockFile {{
    std::shared_ptr<Epoll> epoll;
    std::shared_ptr<Resolver> resolver;
}};

struct FDTable {{
    std::shared_ptr<MockFile> epoll_file;
    std::shared_ptr<MockFile> resolver_file;
    static FDTable* Instance() {{
        static FDTable inst;
        return &inst;
    }}
    MockFile* GetEpoll(OrbisNetId id) {{ return id == 1 ? epoll_file.get() : nullptr; }}
    MockFile* GetResolver(OrbisNetId id) {{ return id == 2 ? resolver_file.get() : nullptr; }}
}};

{wait_fn}

int main() {{
    auto* fdt = FDTable::Instance();
    fdt->epoll_file = std::make_shared<MockFile>();
    fdt->epoll_file->epoll = std::make_shared<Epoll>();
    fdt->resolver_file = std::make_shared<MockFile>();
    fdt->resolver_file->resolver = std::make_shared<Resolver>();

    OrbisNetEpollEvent evs[4]{{}};

    // Invalid maxevents <= 0
    assert(sceNetEpollWait(1, evs, 0, 0) == ORBIS_NET_ERROR_EINVAL);
    assert(g_net_errno == ORBIS_NET_EINVAL);
    assert(sceNetEpollWait(1, evs, -5, 0) == ORBIS_NET_ERROR_EINVAL);
    assert(g_net_errno == ORBIS_NET_EINVAL);

    // Null events pointer
    assert(sceNetEpollWait(1, nullptr, 1, 0) == ORBIS_NET_ERROR_EFAULT);
    assert(g_net_errno == ORBIS_NET_EFAULT);

    // Async DNS resolution that FAILS must still deliver ORBIS_NET_EPOLLDESCID
    fdt->resolver_file->resolver->fail_next = true;
    OrbisNetEpollEvent reg_ev{{}};
    reg_ev.data.data_u64 = 0xDEADBEEFCAFEBABEULL;
    fdt->epoll_file->epoll->events.emplace_back(2, reg_ev);
    fdt->epoll_file->epoll->async_resolutions.push_back(2);

    int n = sceNetEpollWait(1, evs, 4, 0);
    assert(n == 1);
    assert(evs[0].events == ORBIS_NET_EPOLLDESCID);
    assert(evs[0].ident == 2);
    assert(evs[0].data.data_u64 == 0xDEADBEEFCAFEBABEULL);
    assert(fdt->resolver_file->resolver->resolution_error == ORBIS_NET_ERROR_RESOLVER_ENOHOST);
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_epoll_wait_766")

    def test_finding2_sce_net_ntohll_cpp20(self):
        self.assertIn("u64 PS4_SYSV_ABI sceNetNtohll(u64 net64);", self.net_h)
        htonll_fn = extract_function(self.net_cpp, r"u64 PS4_SYSV_ABI sceNetHtonll\(")
        ntohll_fn = extract_function(self.net_cpp, r"u64 PS4_SYSV_ABI sceNetNtohll\(")
        self.assertIn("NTOHLL(net64)", ntohll_fn)

        macros_m = re.search(r"#ifndef HTONLL.*?#endif\s*#ifndef NTOHLL.*?#endif", self.net_h, re.DOTALL)
        self.assertIsNotNone(macros_m)
        harness = f"""
#include <arpa/inet.h>
#include <cassert>
#include <cstdint>

using u64 = uint64_t;
#define PS4_SYSV_ABI
{macros_m.group(0)}
{htonll_fn}
{ntohll_fn}

int main() {{
    const u64 sample = 0x0102030405060708ULL;
    const u64 swapped = 0x0807060504030201ULL;
    assert(sceNetNtohll(sceNetHtonll(sample)) == sample);
    assert(sceNetNtohll(0ULL) == 0ULL);
    assert(sceNetNtohll(0xFFFFFFFFFFFFFFFFULL) == 0xFFFFFFFFFFFFFFFFULL);
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    assert(sceNetNtohll(sample) == swapped);
    assert(sceNetHtonll(sample) == swapped);
#else
    assert(sceNetNtohll(sample) == sample);
#endif
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_ntohll_766")

    def test_finding3_async_multiple_records_no_uaf_cpp20(self):
        multi_fn = extract_function(
            self.net_cpp, r"int PS4_SYSV_ABI sceNetResolverStartNtoaMultipleRecords\("
        )
        self.assertIn("if (info == nullptr)", multi_fn)
        self.assertIn("flags & ORBIS_NET_RESOLVER_ASYNC", multi_fn)
        self.assertIn("OrbisNetResolverInfo* info", self.resolver_h)

        # Extract Resolver methods from net_resolver.cpp
        resolve_async_1 = extract_function(
            self.resolver_cpp, r"int Resolver::ResolveAsync\(const char\* hostname, OrbisNetInAddr\* addr,"
        )
        resolve_async_2 = extract_function(
            self.resolver_cpp, r"int Resolver::ResolveAsync\(const char\* hostname, OrbisNetResolverInfo\* info,"
        )
        resolve_fn = extract_function(self.resolver_cpp, r"void Resolver::Resolve\(\)")

        harness = f"""
#include <atomic>
#include <cassert>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <thread>

using u8 = uint8_t;
using u32 = uint32_t;
using OrbisNetId = int;

constexpr int ORBIS_OK = 0;
constexpr int ORBIS_NET_AF_INET = 2;
constexpr int ORBIS_NET_RESOLVER_ASYNC = 1;
constexpr int ORBIS_NET_EINVAL = 22;
constexpr int ORBIS_NET_EBADF = 9;
constexpr int ORBIS_NET_RESOLVER_EBUSY = 221;
constexpr int ORBIS_NET_RESOLVER_ENODNS = 225;
constexpr int ORBIS_NET_ERROR_BASE = static_cast<int>(0x80410100);
constexpr int ORBIS_NET_ERROR_EBADF = static_cast<int>(0x80410109);
constexpr int ORBIS_NET_ERROR_EINVAL = static_cast<int>(0x80410116);
constexpr int ORBIS_NET_ERROR_RESOLVER_EBUSY = static_cast<int>(0x804101dd);
constexpr int ORBIS_NET_ERROR_RESOLVER_ENODNS = static_cast<int>(0x804101e1);

#define PS4_SYSV_ABI
#define LOG_WARNING(...) ((void)0)
#define LOG_ERROR(...) ((void)0)

struct OrbisNetInAddr {{ u32 s_addr; }};
union OrbisNetAddrUnion {{
    OrbisNetInAddr addr;
    u8 addr6[16];
}};
struct OrbisNetResolverAddr {{
    OrbisNetAddrUnion u;
    u32 af;
    u32 pad[3];
}};
struct OrbisNetResolverInfo {{
    OrbisNetResolverAddr addrs[10];
    u32 records;
    u32 recordsv4;
    u32 pad[14];
}};

static int g_net_errno = 0;
static int* sceNetErrnoLoc() {{ return &g_net_errno; }}

struct {{ bool IsConnectedToNetwork() const {{ return true; }} }} EmulatorSettings;

static std::mutex g_dns_mtx;
static std::condition_variable g_dns_cv;
static bool g_dns_block = false;
static bool g_dns_entered = false;
static bool g_dns_release = false;

namespace NetUtil {{
struct NetUtilInternal {{
    int ResolveHostname(const char* host, OrbisNetInAddr* addr) {{
        if (g_dns_block) {{
            std::unique_lock lk(g_dns_mtx);
            g_dns_entered = true;
            g_dns_cv.notify_all();
            g_dns_cv.wait(lk, [] {{ return g_dns_release; }});
        }}
        assert(std::strcmp(host, "example.test") == 0);
        addr->s_addr = 0x01020304U;
        return ORBIS_OK;
    }}
}};
}}
namespace Common {{
template <typename T>
struct Singleton {{
    static T* Instance() {{
        static T inst;
        return &inst;
    }}
}};
}}

struct Resolver {{
    int ResolveAsync(const char* hostname, OrbisNetInAddr* addr, int timeout, int retry, int flags);
    int ResolveAsync(const char* hostname, OrbisNetResolverInfo* info, int timeout, int retry, int flags);
    void Resolve();
    int resolution_error = ORBIS_OK;
private:
    struct AsyncResolution {{
        std::string hostname;
        OrbisNetInAddr* addr = nullptr;
        OrbisNetResolverInfo* info = nullptr;
        int timeout = 0;
        int retry = 0;
        int flags = 0;
        bool in_progress = false;
    }};
    std::optional<AsyncResolution> async_resolution{{}};
    std::mutex m_mutex;
}};

{resolve_async_1}
{resolve_async_2}
{resolve_fn}

struct MockFile {{ std::shared_ptr<Resolver> resolver; }};
struct FDTable {{
    std::shared_ptr<MockFile> resolver_file;
    static FDTable* Instance() {{ static FDTable inst; return &inst; }}
    MockFile* GetResolver(OrbisNetId id) {{ return id == 7 ? resolver_file.get() : nullptr; }}
}};

static int sceNetResolverStartNtoa(OrbisNetId, const char* host, OrbisNetInAddr* addr, int, int, int flags) {{
    assert((flags & ORBIS_NET_RESOLVER_ASYNC) == 0);
    return Common::Singleton<NetUtil::NetUtilInternal>::Instance()->ResolveHostname(host, addr);
}}

{multi_fn}

__attribute__((noinline))
static void clobber_stack() {{
    volatile char buf[512];
    for (int i = 0; i < 512; ++i) buf[i] = static_cast<char>(0xAA);
    (void)buf[0];
}}

int main() {{
    auto* fdt = FDTable::Instance();
    fdt->resolver_file = std::make_shared<MockFile>();
    fdt->resolver_file->resolver = std::make_shared<Resolver>();

    // Null info or null hostname must return EINVAL
    assert(sceNetResolverStartNtoaMultipleRecords(7, "example.test", nullptr, 0, 0, 0) == ORBIS_NET_ERROR_EINVAL);
    OrbisNetResolverInfo dummy_info{{}};
    assert(sceNetResolverStartNtoaMultipleRecords(7, nullptr, &dummy_info, 0, 0, 0) == ORBIS_NET_ERROR_EINVAL);

    // Async resolution must NOT write info synchronously and must populate info on Resolve() without stack UAF
    OrbisNetResolverInfo info{{}};
    {{
        std::string tmp_host = "example.test";
        int rc = sceNetResolverStartNtoaMultipleRecords(7, tmp_host.c_str(), &info, 1000, 1, ORBIS_NET_RESOLVER_ASYNC);
        assert(rc == ORBIS_OK);
        assert(info.records == 0);
        assert(info.recordsv4 == 0);
    }}
    clobber_stack();
    fdt->resolver_file->resolver->Resolve();
    assert(fdt->resolver_file->resolver->resolution_error == ORBIS_OK);
    assert(info.records == 1);
    assert(info.recordsv4 == 1);
    assert(info.addrs[0].af == ORBIS_NET_AF_INET);
    assert(info.addrs[0].u.addr.s_addr == 0x01020304U);

    // Sync resolution populates info immediately
    OrbisNetResolverInfo sync_info{{}};
    int rc = sceNetResolverStartNtoaMultipleRecords(7, "example.test", &sync_info, 1000, 1, 0);
    assert(rc == ORBIS_OK);
    assert(sync_info.records == 1);
    assert(sync_info.recordsv4 == 1);
    assert(sync_info.addrs[0].u.addr.s_addr == 0x01020304U);

    // Concurrent ResolveAsync during blocking ResolveHostname must return EBUSY immediately (no mutex held across DNS)
    OrbisNetResolverInfo conc_info{{}};
    assert(sceNetResolverStartNtoaMultipleRecords(7, "example.test", &conc_info, 1000, 1, ORBIS_NET_RESOLVER_ASYNC) == ORBIS_OK);
    g_dns_block = true;
    g_dns_entered = false;
    g_dns_release = false;
    std::thread resolver_thread([&] {{ fdt->resolver_file->resolver->Resolve(); }});
    {{
        std::unique_lock lk(g_dns_mtx);
        g_dns_cv.wait(lk, [] {{ return g_dns_entered; }});
    }}
    OrbisNetResolverInfo busy_info{{}};
    int busy_rc = sceNetResolverStartNtoaMultipleRecords(7, "example.test", &busy_info, 1000, 1, ORBIS_NET_RESOLVER_ASYNC);
    assert(busy_rc == ORBIS_NET_ERROR_RESOLVER_EBUSY);
    {{
        std::lock_guard lk(g_dns_mtx);
        g_dns_release = true;
    }}
    g_dns_cv.notify_all();
    resolver_thread.join();
    g_dns_block = false;
    assert(conc_info.records == 1);
    assert(conc_info.addrs[0].u.addr.s_addr == 0x01020304U);
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_resolver_multi_766")


class TestHttp2Fixes765(unittest.TestCase):
    def setUp(self):
        self.src = (NET_DIR / "http2.cpp").read_text(encoding="utf-8")

    def test_http2_mutex_cleanup_and_find_erase(self):
        self.assertIn("std::mutex requests_to_connections_mutex", self.src)
        create_body = extract_function(self.src, r"s32 PS4_SYSV_ABI sceHttp2CreateRequestWithURL\(")
        self.assertIn("Libraries::Http::sceHttpDeleteConnection(conn_id);", create_body)
        self.assertIn("std::scoped_lock lock{requests_to_connections_mutex};", create_body)

        del_body = extract_function(self.src, r"s32 PS4_SYSV_ABI sceHttp2DeleteRequest\(")
        self.assertIn("std::scoped_lock lock{requests_to_connections_mutex};", del_body)
        self.assertIn("requests_to_connections.find(req_id)", del_body)
        self.assertIn("requests_to_connections.erase(it)", del_body)
        self.assertNotIn("requests_to_connections[req_id]", del_body)

    def test_http2_cpp20_behavior_and_concurrency(self):
        create_fn = extract_function(self.src, r"s32 PS4_SYSV_ABI sceHttp2CreateRequestWithURL\(")
        del_fn = extract_function(self.src, r"s32 PS4_SYSV_ABI sceHttp2DeleteRequest\(")
        harness = f"""
#include <atomic>
#include <cassert>
#include <cstdint>
#include <map>
#include <mutex>
#include <set>
#include <thread>
#include <vector>

using s32 = int32_t;
using u64 = uint64_t;
#define PS4_SYSV_ABI
#define LOG_ERROR(...) ((void)0)

namespace Libraries::Http {{
static std::mutex g_mock_mtx;
static s32 g_next_conn = 100;
static s32 g_next_req = 1000;
static std::set<s32> g_live_conns;
static std::atomic<bool> g_fail_req{{false}};
static std::atomic<int> g_del_zero_calls{{0}};

s32 sceHttpCreateConnectionWithURL(s32, const char*, bool) {{
    std::scoped_lock lk(g_mock_mtx);
    s32 id = g_next_conn++;
    g_live_conns.insert(id);
    return id;
}}
s32 sceHttpCreateRequestWithURL2(s32, const char*, const char*, u64) {{
    if (g_fail_req.load()) return -1;
    std::scoped_lock lk(g_mock_mtx);
    return g_next_req++;
}}
s32 sceHttpDeleteRequest(s32) {{ return 0; }}
s32 sceHttpDeleteConnection(s32 conn_id) {{
    if (conn_id == 0) g_del_zero_calls++;
    std::scoped_lock lk(g_mock_mtx);
    g_live_conns.erase(conn_id);
    return 0;
}}
}}

namespace Libraries::Http2 {{
std::mutex requests_to_connections_mutex{{}};
std::map<s32, s32> requests_to_connections{{}};
{create_fn}
{del_fn}
}}

int main() {{
    using namespace Libraries::Http2;

    // 1. Request creation failure must delete connection (no leak)
    Libraries::Http::g_fail_req = true;
    assert(sceHttp2CreateRequestWithURL(1, "BAD", "https://example.test", 0) < 0);
    assert(Libraries::Http::g_live_conns.empty());
    assert(requests_to_connections.empty());

    // 2. Unknown/already-deleted req_id must NOT insert 0 or delete conn_id 0
    assert(sceHttp2DeleteRequest(999999) == 0);
    assert(Libraries::Http::g_del_zero_calls.load() == 0);
    assert(requests_to_connections.empty());

    // 3. Normal create + delete + double delete
    Libraries::Http::g_fail_req = false;
    s32 req = sceHttp2CreateRequestWithURL(1, "GET", "https://example.test", 0);
    assert(req >= 1000);
    assert(Libraries::Http::g_live_conns.size() == 1);
    assert(sceHttp2DeleteRequest(req) == 0);
    assert(Libraries::Http::g_live_conns.empty());
    assert(requests_to_connections.empty());
    assert(sceHttp2DeleteRequest(req) == 0);
    assert(Libraries::Http::g_del_zero_calls.load() == 0);

    // 4. Multi-threaded create/delete stress
    std::vector<std::thread> threads;
    for (int t = 0; t < 4; ++t) {{
        threads.emplace_back([] {{
            for (int i = 0; i < 100; ++i) {{
                s32 r = sceHttp2CreateRequestWithURL(1, "GET", "https://example.test", 0);
                assert(r >= 0);
                assert(sceHttp2DeleteRequest(r) == 0);
            }}
        }});
    }}
    for (auto& th : threads) th.join();
    assert(Libraries::Http::g_live_conns.empty());
    assert(requests_to_connections.empty());
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_http2_765")


class TestHttpParseStatusLineFixes764(unittest.TestCase):
    def setUp(self):
        self.src = (NET_DIR / "http.cpp").read_text(encoding="utf-8")

    def test_parse_status_line_bounds_checks(self):
        body = extract_function(self.src, r"int PS4_SYSV_ABI sceHttpParseStatusLine\(")
        self.assertIn("while (index < lineLen && isAsciiDigit(statusLine[index]))", body)
        self.assertIn("if (index >= lineLen || statusLine[index] != '.')", body)
        self.assertIn("if (index >= lineLen || statusLine[index] != ' ')", body)
        self.assertIn("for (u64 scanLen = 0; scanLen < maxScan; ++scanLen)", body)
        self.assertNotIn("scanLen <= maxScan", body)

    def test_parse_status_line_guard_page_oob_cpp20(self):
        fn_src = extract_function(self.src, r"int PS4_SYSV_ABI sceHttpParseStatusLine\(")
        harness = f"""
#include <cassert>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <limits>
#include <sys/mman.h>
#include <unistd.h>

using u64 = uint64_t;
#define PS4_SYSV_ABI
#define LOG_TRACE(...) ((void)0)
#define LOG_INFO(...) ((void)0)
#define LOG_ERROR(...) ((void)0)

constexpr int ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_RESPONSE = static_cast<int>(0x80431060);
constexpr int ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_VALUE = static_cast<int>(0x80431061);

{fn_src}

// Places `len` bytes flush against a PROT_NONE guard page so any 1-byte OOB read segfaults.
static int run_guarded(const char* data, u64 len, int* maj, int* min, int* code,
                       const char** phrase, u64* plen) {{
    const long page = sysconf(_SC_PAGESIZE);
    void* mem = mmap(nullptr, static_cast<size_t>(page * 2), PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(mem != MAP_FAILED);
    assert(mprotect(static_cast<char*>(mem) + page, static_cast<size_t>(page), PROT_NONE) == 0);
    char* buf = static_cast<char*>(mem) + page - len;
    std::memcpy(buf, data, len);
    int rc = sceHttpParseStatusLine(buf, len, maj, min, code, phrase, plen);
    munmap(mem, static_cast<size_t>(page * 2));
    return rc;
}}

int main() {{
    int maj = 0, min = 0, code = 0;
    const char* phrase = nullptr;
    u64 plen = 0;

    // Truncated / non-NUL-terminated inputs flush against guard page (must NOT OOB read)
    const char* bad_inputs[] = {{
        "HTTP/123",
        "HTTP/12.",
        "HTTP/1.23",
        "HTTP/1.1 ",
        "HTTP/1.1 200",
        "HTTP/1.1 200 OK",
    }};
    for (const char* s : bad_inputs) {{
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_RESPONSE);
    }}

    // Valid inputs flush against guard page
    {{
        const char* s = "HTTP/1.1 200\\n";
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == static_cast<int>(std::strlen(s)));
        assert(maj == 1 && min == 1 && code == 200 && plen == 0);
    }}
    {{
        const char* s = "HTTP/1.1 200 OK\\r\\n";
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == static_cast<int>(std::strlen(s)));
        assert(maj == 1 && min == 1 && code == 200 && plen == 3);
    }}
    {{
        const char* s = "HTTP/1.1 200\\r\\n";
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == static_cast<int>(std::strlen(s)));
        assert(maj == 1 && min == 1 && code == 200 && plen == 0);
    }}
    {{
        const char* s = "HTTP/1.1 200 OK\\n";
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == static_cast<int>(std::strlen(s)));
        assert(maj == 1 && min == 1 && code == 200 && plen == 3);
    }}
    {{
        const char* s = "HTTP/10.20 404 Not Found\\n";
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == static_cast<int>(std::strlen(s)));
        assert(maj == 10 && min == 20 && code == 404 && plen == 10);
    }}

    // Null pointers, non-digit status code, remaining < 3, and signed version overflow
    assert(sceHttpParseStatusLine(nullptr, 16, &maj, &min, &code, &phrase, &plen) ==
           ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_RESPONSE);
    assert(sceHttpParseStatusLine("HTTP/1.1 200 OK\\r\\n", 17, nullptr, &min, &code, &phrase, &plen) ==
           ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_VALUE);
    assert(sceHttpParseStatusLine("HTTP/1.1 200 OK\\r\\n", 17, &maj, nullptr, &code, &phrase, &plen) ==
           ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_VALUE);
    assert(sceHttpParseStatusLine("HTTP/1.1 200 OK\\r\\n", 17, &maj, &min, nullptr, &phrase, &plen) ==
           ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_VALUE);
    assert(sceHttpParseStatusLine("HTTP/1.1 200 OK\\r\\n", 17, &maj, &min, &code, nullptr, &plen) ==
           ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_VALUE);
    assert(sceHttpParseStatusLine("HTTP/1.1 200 OK\\r\\n", 17, &maj, &min, &code, &phrase, nullptr) ==
           ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_VALUE);
    const char* extra_bad[] = {{
        "HTTP/1.1 20",
        "HTTP/1.1 20A OK\\r\\n",
        "HTTP/99999999999999.1 200 OK\\r\\n",
        "HTTP/1.99999999999999 200 OK\\r\\n",
    }};
    for (const char* s : extra_bad) {{
        int rc = run_guarded(s, std::strlen(s), &maj, &min, &code, &phrase, &plen);
        assert(rc == ORBIS_HTTP_ERROR_PARSE_HTTP_INVALID_RESPONSE);
    }}
    return 0;
}}
"""
        compile_and_run_cpp20(self, harness, "test_http_parse_764")


if __name__ == "__main__":
    unittest.main()
