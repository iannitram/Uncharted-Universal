// Teaching guide — What it does: Implements `gpu/bbgpu.h` C ABI: SDL window thread, Liverpool/VideoOut startup, M21 display callbacks, and fault hooks.
// How it fits: Called by CLI/launcher/build entry points; coordinates with bbport_write_log.h, bbport_overlay.h.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
#include "bbport_write_log.h"
// bbport: glue between the C loader and the vendored shadPS4 video core.
#include "bbport_overlay.h"
#include "bbport_display_refresh.h"
#include "bbport_resize.h"
#include "bbport_render_size.h"
#include "bbport_overlay_layout.h"
#include "bbport_settings.h"
#include "bbport_copy.h"
#include "equeue_request_gate.h"
#ifndef _WIN32
#include <sys/resource.h>
#endif
#include "bbport_toggles.h"
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <atomic>
#include <condition_variable>
#include <boost/asio/io_context.hpp>
#include "common/polyfill_thread.h"
#include "video_core/renderdoc.h"
#include <cstring>
#include <mutex>
#include <string>
#include <chrono>
#include <thread>
#include <vector>
#include <SDL3/SDL.h>
#include "../bbgpu.h"
#include "common/elf_info.h"
#include "common/logging/log.h"
#include "common/rdtsc.h"
#include "core/libraries/kernel/orbis_error.h"
#include "core/libraries/libs.h"
#include "core/memory.h"
#include "core/signals.h"
#include "sdl_window.h"
#include "video_core/renderer_vulkan/vk_rasterizer.h"
#include "video_core/texture_cache/button_prompts.h"
#include "video_core/renderer_vulkan/vk_low_latency.h"
#include "video_core/renderer_vulkan/ui_composition.h"

extern "C" {
// crates/runtime memory (Linux, Android, Windows; src/runtime_memory.c was deleted in 3.17e)
int runtime_memory_is_mapped(uintptr_t address, uint64_t size);
int runtime_memory_write_backing(uintptr_t address, const void* data, uint64_t size);
int runtime_memory_read_backing(uintptr_t address, void* data, uint64_t size);
uint64_t runtime_memory_clamp(uintptr_t address, uint64_t size);
int runtime_memory_region(uintptr_t address, uintptr_t* start, uintptr_t* end, int* mapped);
void runtime_memory_gpu_protect(uintptr_t address, uint64_t size, int read, int write);
typedef void (*RuntimeGpuRange)(uintptr_t address, uint64_t size);
// runtime_kernel.c: one clock for guest and GPU timestamps
uint64_t runtime_process_time_us(void);
uint64_t runtime_process_time_counter(void);
uint64_t runtime_tsc_frequency(void);
int32_t* runtime_errno(void);
void runtime_memory_set_gpu_hooks(RuntimeGpuRange map, RuntimeGpuRange unmap, RuntimeGpuRange invalidate);
}

Frontend::WindowSDL* g_window = nullptr;

namespace Libraries::GnmDriver { void RegisterLib(Core::Loader::SymbolsResolver* sym); }
namespace Libraries::AvPlayer { void RegisterLib(Core::Loader::SymbolsResolver* sym); }
namespace Libraries::Videodec2 { void RegisterLib(Core::Loader::SymbolsResolver* sym); }
namespace Libraries::VideoOut { void RegisterLib(Core::Loader::SymbolsResolver* sym); }
namespace Libraries::Kernel { void RegisterEventQueue(Core::Loader::SymbolsResolver* sym); }

namespace {
struct Symbol {
    std::string nid, library, module;
    u64 address;
};
std::vector<Symbol> g_symbols;
u32 g_sdk_version;
} // namespace

namespace Core::Loader {
void SymbolsResolver::AddSymbol(const char* nid, const char* library, const char* module, SymbolType,
                                u64 address) {
    g_symbols.push_back({nid, library, module, address});
}
} // namespace Core::Loader

// ElfInfo's fields are private to Core::Emulator; the port fills them here.
namespace Core {
class Emulator {
public:
    static void FillElfInfo(const BbGpuConfig& config) {
        auto& info = Common::ElfInfo::Instance();
        info.initialized = true;
        info.game_serial = config.serial ? config.serial : "UNKNOWN";
        info.title = config.title ? config.title : "";
        info.sdk_ver = config.sdk_version;
        info.psf_attributes.raw = config.psf_attributes;
    }
};

void MemoryManager::SetRasterizer(Vulkan::Rasterizer* rasterizer_) {
    rasterizer = rasterizer_;
    // Existing guest mappings are replayed by the runtime when hooks are installed.
    runtime_memory_set_gpu_hooks(
        [](uintptr_t address, uint64_t size) {
            auto* r = Memory::Instance()->GetRasterizer();
            r->RegisterMemory(address, size);
            r->MapMemory(address, size);
        },
        [](uintptr_t address, uint64_t size) { Memory::Instance()->GetRasterizer()->UnmapMemory(address, size); },
        [](uintptr_t address, uint64_t size) {
            Memory::Instance()->GetRasterizer()->InvalidateMemory(address, size);
        });
}
void MemoryManager::InvalidateMemory(VAddr address, u64 size) {
    if (rasterizer) rasterizer->InvalidateMemory(address, size);
}
u64 MemoryManager::ClampRangeSize(VAddr virtual_addr, u64 size) {
    return runtime_memory_clamp(virtual_addr, size);
}
static void CopySparseSerial(VAddr source, u8* dest, u64 size) {
    while (size) {
        uintptr_t start = 0, end = 0;
        int mapped = 0;
        if (!runtime_memory_region(source, &start, &end, &mapped)) {
            end = source + size;
        }
        const u64 n = std::min<u64>(size, end - source);
        if (mapped) std::memcpy(dest, reinterpret_cast<const void*>(source), n);
        else std::memset(dest, 0, n);
        source += n; dest += n; size -= n;
    }
}
void MemoryManager::CopySparseMemory(VAddr source, u8* dest, u64 size) {
    // bbport: large uploads (streaming) are split across the copy threads.
    constexpr u64 Chunk = 512 * 1024;
    if (size < 4 * Chunk || !BbCopy::Enabled()) {
        return CopySparseSerial(source, dest, size);
    }
    BbCopy::ParallelFor((size + Chunk - 1) / Chunk, [&](std::size_t i) {
        const u64 offset = i * Chunk;
        CopySparseSerial(source + offset, dest + offset, std::min(Chunk, size - offset));
    });
}
bool MemoryManager::TryWriteBacking(void* address, const void* data, u64 size) {
    BbWriteLog::Note(reinterpret_cast<uintptr_t>(address), data, size, BbWriteLog::Backing);
    const bool written = runtime_memory_write_backing(reinterpret_cast<uintptr_t>(address), data, size) != 0;
    // The write skipped page tracking: textures over it must reload (GOW3 PC #138).
    // gow3: fence and label writes (<= 8 bytes) never hold texels, so they are left out;
    // every one would send all texture bindings through the locked path.
    if (written && rasterizer && size > 8) {
        rasterizer->GetTextureCache().NoteBackingWrite(reinterpret_cast<VAddr>(address), size);
    }
    return written;
}
bool MemoryManager::TryReadBacking(const void* address, void* data, u64 size) {
    return runtime_memory_read_backing(reinterpret_cast<uintptr_t>(address), data, size) != 0;
}
void AddressSpace::Protect(VAddr virtual_addr, u64 size, MemoryPermission perms) {
    BbStats::Timer timer{BbStats::t_protect};
    const u64 pages = (size + 4095) / 4096;
    BbStats::protect_calls.fetch_add(1, std::memory_order_relaxed);
    BbStats::protect_pages.fetch_add(pages, std::memory_order_relaxed);
    if (!True(perms & MemoryPermission::Write)) {
        BbStats::protect_revoke_calls.fetch_add(1, std::memory_order_relaxed);
        BbStats::protect_revoke_pages.fetch_add(pages, std::memory_order_relaxed);
    }
    runtime_memory_gpu_protect(virtual_addr, size, True(perms & MemoryPermission::Read),
                               True(perms & MemoryPermission::Write));
}
boost::icl::interval_set<VAddr> AddressSpace::GetUsableRegions() {
    boost::icl::interval_set<VAddr> set;
    set += boost::icl::interval<VAddr>::right_open(0x10'0000'0000ULL, 0xfc'0000'0000ULL);
    return set;
}
} // namespace Core

// Kernel services the vendored libraries call directly.
namespace Libraries::Kernel {
u64 PS4_SYSV_ABI sceKernelGetTscFrequency() { return runtime_tsc_frequency(); }
u64 PS4_SYSV_ABI sceKernelReadTsc() { return Common::FencedRDTSC(); }
u64 PS4_SYSV_ABI sceKernelGetProcessTime() { return runtime_process_time_us(); }
u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounter() { return runtime_process_time_counter(); }
u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounterFrequency() { return 1'000'000'000; }
s32 PS4_SYSV_ABI sceKernelIsNeoMode() { return 0; } // base PS4
s32 PS4_SYSV_ABI sceKernelGetCompiledSdkVersion(s32* ver) {
    if (!ver) return ORBIS_KERNEL_ERROR_EINVAL;
    *ver = s32(g_sdk_version);
    return ORBIS_OK;
}
s32 PS4_SYSV_ABI sceKernelUsleep(u32 microseconds) {
    std::this_thread::sleep_for(std::chrono::microseconds(microseconds));
    return ORBIS_OK;
}
} // namespace Libraries::Kernel

namespace {
// SDL video must be driven from one thread: the window lives on its own host thread.
std::thread g_window_thread;
std::mutex g_window_mutex;
std::condition_variable g_window_cv;
bool g_window_ready;
BbRenderSize g_startup_window_size{};
BbRenderSize g_auto_render_size{};
std::atomic<u32> g_live_extent_w{0};
std::atomic<u32> g_live_extent_h{0};
std::atomic<bool> g_extent_resized{false};
BbDisplayRefresh::Cache g_display_refresh_cache;

BbRenderSize ParseEnvExtent(const char* name) {
    if (const char* res = std::getenv(name)) {
        u32 w = 0, h = 0;
        if (BbRenderSizeParse::ParseResolution(res, BbRenderSizeParse::ParseMode::Extent, w, h)) {
            return {w, h};
        }
    }
    return {};
}

BbRenderSize ActiveRenderSize() {
    if (g_auto_render_size.width && g_auto_render_size.height) {
        return g_auto_render_size;
    }
    if (const char* res = std::getenv("BB_GAME_RES")) {
        u32 w = 0, h = 0;
        if (BbRenderSizeParse::ParseResolution(res, BbRenderSizeParse::ParseMode::RenderBounds, w,
                                               h)) {
            return {w & ~1u, h & ~1u};
        }
    }
    return g_startup_window_size;
}

BbRenderSize ActiveFovSize() {
    if (g_extent_resized.load(std::memory_order_relaxed)) {
        const u32 lw = g_live_extent_w.load(std::memory_order_relaxed);
        const u32 lh = g_live_extent_h.load(std::memory_order_relaxed);
        if (lw && lh) {
            return {lw, lh};
        }
    }
    const BbRenderSize render = ActiveRenderSize();
    if (render.width && render.height) {
        return render;
    }
    for (const char* var : {"BB_OUTPUT_RES", "BB_SCENE_SIZE", "BB_WINDOW_SIZE"}) {
        const BbRenderSize env_size = ParseEnvExtent(var);
        if (env_size.width && env_size.height) {
            return env_size;
        }
    }
    const u32 lw = g_live_extent_w.load(std::memory_order_relaxed);
    const u32 lh = g_live_extent_h.load(std::memory_order_relaxed);
    if (lw && lh) {
        return {lw, lh};
    }
    return g_startup_window_size;
}
} // namespace

extern "C" BbRenderSize bbgpu_auto_render_size() {
    return g_auto_render_size;
}

extern "C" BbFovScale bbgpu_fov_scale() {
    const BbRenderSize size = ActiveFovSize();
    return bbgpu_fov_scale_for(size.width, size.height);
}

extern "C" BbMovieRect bbgpu_movie_fit_rect(uint32_t screen_w, uint32_t screen_h,
                                            uint32_t movie_w, uint32_t movie_h) {
    const auto rect = Vulkan::UiComposition::FitRect(screen_w, screen_h, movie_w, movie_h);
    return {rect.x, rect.y, rect.width, rect.height};
}

extern "C" BbMovieRect bbgpu_safe_area(uint32_t screen_w, uint32_t screen_h) {
    const auto rect = Vulkan::UiComposition::SafeArea(screen_w, screen_h);
    return {rect.x, rect.y, rect.width, rect.height};
}

extern "C" int bbgpu_notify_resize(uint32_t width, uint32_t height) {
    static std::mutex resize_mutex;
    static BbResizeTracker tracker{kBbResizeDebounceMs};
    const u64 now_ms = u64(std::chrono::duration_cast<std::chrono::milliseconds>(
                              std::chrono::steady_clock::now().time_since_epoch())
                              .count());
    BbResizeState state{};
    bool notify_overlay = false;
    {
        std::scoped_lock lock{resize_mutex};
        const bool prev_restart = tracker.State().needs_restart;
        // Baseline is the startup swapchain extent, not ActiveRenderSize(): a render size that
        // differs from the window is presenter-scaled and is not a resize (#640).
        state = tracker.ObserveExtent(width, height, now_ms);
        if (width > 0 && height > 0) {
            g_live_extent_w.store(width, std::memory_order_relaxed);
            g_live_extent_h.store(height, std::memory_order_relaxed);
            const bool diverged =
                tracker.StartWidth() > 0 && tracker.StartHeight() > 0 &&
                (width != tracker.StartWidth() || height != tracker.StartHeight());
            g_extent_resized.store(diverged, std::memory_order_relaxed);
        }
        notify_overlay = state.just_settled || (prev_restart && !state.needs_restart);
    }
    if (state.just_settled) {
        std::printf("Display: window resized to %ux%u (presenter rescaled); restart for a full re-render\n",
                    state.settled_width, state.settled_height);
    }
    if (notify_overlay) {
        BbOverlay::NotifyResizeRestart(state.needs_restart, state.settled_width, state.settled_height);
    }
    return state.needs_restart ? 1 : 0;
}

u32 BbDisplayRefreshHz() {
    const u32 hz = g_display_refresh_cache.Load();
    static std::once_flag logged;
    std::call_once(logged, [hz] {
        std::printf("GPU: vblank follows the display refresh rate, %u Hz\n", hz);
    });
    return hz;
}

#if defined(BB_PGO_GENERATE) && defined(BB_PGO_CLANG)
extern "C" int __llvm_profile_write_file(void);
// Instrumented clang build (perf7, BB_PGO=generate): the counters only grow, so each write replaces the file
// (LLVM_PROFILE_FILE, a fixed name) with the totals so far; the game often ends without the exit-time write.
static void StartProfileWriter() {
    std::thread([] {
        Common::SetCurrentThreadName("bb:pgo");
        for (;;) {
            std::this_thread::sleep_for(std::chrono::seconds(30));
            const int result = __llvm_profile_write_file();
            std::printf("PGO: profile written (%d)\n", result);
            std::fflush(stdout);
        }
    }).detach();
}
#elif defined(BB_PGO_GENERATE)
extern "C" void __gcov_dump(void);
extern "C" void __gcov_reset(void);
// Instrumented build (BB_PGO=generate): the game often ends through _exit (watchdog, guest
// exit), which skips the profile write at exit. Write every 30 s and reset: the files sum the
// intervals.
static void StartProfileWriter() {
    std::thread([] {
        Common::SetCurrentThreadName("bb:pgo");
        for (;;) {
            std::this_thread::sleep_for(std::chrono::seconds(30));
            __gcov_dump();
            __gcov_reset();
            std::printf("PGO: profile written\n");
        }
    }).detach();
}
#endif

extern "C" int bbgpu_init(const BbGpuConfig* config) {
    BbSettings::Load();
    EmulatorSettings.SetFrameTiming(BbSettings::Get().vblank_hz.load(),
                                    BbSettings::Get().fps_limit.load());
#ifdef BB_PGO_GENERATE
    StartProfileWriter();
#endif
    g_sdk_version = config->sdk_version;
#ifdef _WIN32
    if (config->user_dir && !std::getenv("BB_GPU_USER_DIR")) _putenv_s("BB_GPU_USER_DIR", config->user_dir);
#else
    if (config->user_dir) setenv("BB_GPU_USER_DIR", config->user_dir, 0);
#endif
    Core::Emulator::FillElfInfo(*config);
    const std::string title = config->title ? config->title : "Uncharted";
    s32 width = config->width, height = config->height;
    bool follow_display = config->prepare_render != nullptr;
    // bbport: BB_WINDOW_SIZE=WxH: the window's size (the game's frame is scaled to it, with
    // FSR 1 when BB_FSR1=1). Fullscreen uses the desktop's size.
    if (const char* size = std::getenv("BB_WINDOW_SIZE")) {
        u32 w = 0, h = 0;
        if (BbRenderSizeParse::ParseResolution(size, BbRenderSizeParse::ParseMode::RenderBounds, w,
                                               h)) {
            width = static_cast<s32>(w);
            height = static_cast<s32>(h);
            follow_display = false;
        }
    }
    const bool external_surface =
        config->native_surface_type != BB_SURFACE_NONE || config->external_lifecycle != 0;
    if (external_surface) {
        Frontend::WindowSystemInfo ext{};
        ext.render_surface = config->native_surface;
        ext.display_connection = config->native_display;
        switch (config->native_surface_type) {
        case BB_SURFACE_METAL:
            ext.type = Frontend::WindowSystemType::Metal;
            break;
        case BB_SURFACE_ANDROID:
            ext.type = Frontend::WindowSystemType::Android;
            break;
        default:
            ext.type = Frontend::WindowSystemType::Headless;
            break;
        }
        auto* window = new Frontend::WindowSDL(width, height, ext);
        std::scoped_lock lock{g_window_mutex};
        g_window = window;
        if (window->GetWidth() > 0 && window->GetHeight() > 0) {
            g_startup_window_size = {u32(window->GetWidth()), u32(window->GetHeight())};
        }
        g_window_ready = true;
    } else {
        g_window_thread = std::thread([title, width, height, follow_display] {
            Common::SetCurrentThreadName("bb:window");
            auto* window = new Frontend::WindowSDL(width, height, title.c_str(), follow_display);
            // Query and cache primary display refresh rate on the SDL video thread (#792).
            const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(SDL_GetPrimaryDisplay());
            g_display_refresh_cache.StoreRaw(mode ? mode->refresh_rate : 0.0f);
            {
                std::scoped_lock lock{g_window_mutex};
                g_window = window;
                if (window->GetWidth() > 0 && window->GetHeight() > 0) {
                    g_startup_window_size = {u32(window->GetWidth()), u32(window->GetHeight())};
                }
                g_window_ready = true;
            }
            g_window_cv.notify_all();
            while (window->PollEvents()) {
                SDL_Delay(2);
            }
            std::printf("Window closed (close button, Alt+F4 or system quit request)\n");
            std::fflush(stdout);
            Vulkan::FlushPipelineCacheForExit();
            std::_Exit(0);
        });
        g_window_thread.detach();
        {
            std::unique_lock lock{g_window_mutex};
            g_window_cv.wait(lock, [] { return g_window_ready; });
        }
    }
    if (config->prepare_render && g_startup_window_size.width) {
        g_auto_render_size = config->prepare_render(g_startup_window_size.width,
                                                   g_startup_window_size.height,
                                                   config->render_context);
    }
    Core::Loader::SymbolsResolver resolver;
    // GnmDriver creates the presenter that the VideoOut present thread uses.
    Libraries::GnmDriver::RegisterLib(&resolver);
    Libraries::VideoOut::RegisterLib(&resolver);
    return 0;
}

namespace Libraries::Kernel { void StartKernelService(); }
#if defined(BB_ONLINE) && BB_ONLINE
extern "C" void bbnet_register(void); // bbnet/bbnet_glue.cpp: network and PSN (co-op)
#else
extern "C" void bbnet_configure(const char* app0, const char* serial, const char* title,
                                const char* app_ver) {
    (void)app0;
    (void)serial;
    (void)title;
    (void)app_ver;
}
#endif
extern "C" void bbgpu_register_kernel(void) {
    Libraries::Kernel::StartKernelService();
    Core::Loader::SymbolsResolver resolver;
    Libraries::Kernel::RegisterEventQueue(&resolver);
    Libraries::AvPlayer::RegisterLib(&resolver);
    Libraries::Videodec2::RegisterLib(&resolver);
#if defined(BB_ONLINE) && BB_ONLINE
    bbnet_register();
#endif
}

extern "C" uintptr_t bbgpu_resolve(const char* scoped_nid) {
    const char* hash = std::strchr(scoped_nid, '#');
    const size_t length = hash ? size_t(hash - scoped_nid) : std::strlen(scoped_nid);
    for (const auto& symbol : g_symbols) {
        if (symbol.nid.size() == length && !std::memcmp(symbol.nid.data(), scoped_nid, length)) {
            return uintptr_t(symbol.address);
        }
    }
    return 0;
}

extern "C" int bbgpu_handle_fault(void* ucontext, void* address) {
    // bbport diagnosis: BB_FAULT_TIMES=1 — how long handled faults stop the faulting thread,
    // as a histogram every 5 s.
    static const bool fault_times = [] {
        const char* env = std::getenv("BB_FAULT_TIMES");
        return env && env[0] == '1';
    }();
    if (!fault_times) {
        return Core::Signals::Instance()->DispatchAccessViolation(ucontext, address) ? 1 : 0;
    }
    const auto start = std::chrono::steady_clock::now();
    const bool handled = Core::Signals::Instance()->DispatchAccessViolation(ucontext, address);
    const auto us = std::chrono::duration_cast<std::chrono::microseconds>(
                        std::chrono::steady_clock::now() - start)
                        .count();
    static std::array<std::atomic<u32>, 6> buckets{};
    static std::atomic<s64> longest{0};
    static std::atomic<s64> window{start.time_since_epoch().count()};
    if (handled) {
        buckets[us < 10 ? 0 : us < 100 ? 1 : us < 1000 ? 2 : us < 5000 ? 3 : us < 20000 ? 4 : 5]
            .fetch_add(1, std::memory_order_relaxed);
        static std::atomic<u32> slow_reports{0};
        if (us >= 1000 && slow_reports.fetch_add(1, std::memory_order_relaxed) < 300) {
            std::printf("Slow fault: %lld us at %p\n", static_cast<long long>(us), address);
        }
        s64 seen = longest.load(std::memory_order_relaxed);
        while (us > seen && !longest.compare_exchange_weak(seen, us)) {
        }
    }
    const s64 now = std::chrono::steady_clock::now().time_since_epoch().count();
    s64 last = window.load(std::memory_order_relaxed);
    if (now - last >= 5'000'000'000 && window.compare_exchange_strong(last, now)) {
        std::printf("Fault times: <10 us %u, <100 us %u, <1 ms %u, <5 ms %u, <20 ms %u, 20+ ms %u; "
                    "longest %lld us\n",
                    buckets[0].exchange(0), buckets[1].exchange(0), buckets[2].exchange(0),
                    buckets[3].exchange(0), buckets[4].exchange(0), buckets[5].exchange(0),
                    static_cast<long long>(longest.exchange(0)));
    }
    return handled ? 1 : 0;
}

extern "C" unsigned bbgpu_symbol_count(void) {
    return unsigned(g_symbols.size());
}

// Kernel service thread: runs boost::asio timers for equeue timer events.
namespace Libraries::Kernel {
boost::asio::io_context io_context;
static EqueueRequestGate asio_requests;
static std::jthread service_thread;

void KernelSignalRequest() {
    asio_requests.Signal();
}

static void KernelServiceThread(std::stop_token stoken) {
    Common::SetCurrentThreadName("bb:kernel_service");
    while (!stoken.stop_requested()) {
        if (!asio_requests.Wait(stoken)) break;
        io_context.run();
        io_context.restart();
    }
}

void StartKernelService() {
    service_thread = std::jthread{KernelServiceThread};
}

int* PS4_SYSV_ABI __Error() {
    return runtime_errno();
}
} // namespace Libraries::Kernel

// RenderDoc capture hooks: not used by the port.
namespace VideoCore {
void LoadRenderDoc() {}
void StartCapture() {}
void EndCapture() {}
void TriggerCapture() {}
void SetOutputDir(const std::filesystem::path&, const std::string&) {}
bool IsRenderDocLoaded() { return false; }
void RequestScreenshot(ScreenshotRequest) {}
u32 ConsumeGameOnlyScreenshotRequests() { return 0; }
u32 ConsumeWithOverlaysScreenshotRequests() { return 0; }
ScreenshotRequests ConsumeScreenshotRequests() { return {}; }
} // namespace VideoCore

extern "C" void bbgpu_prompts_controller(int device) {
    VideoCore::ButtonPrompts::SetDevice(device);
}

extern "C" void bbgpu_trophy_notify(int grade, const char* game, const char* name, const void* png,
                                    uint64_t png_size) {
    const auto* bytes = static_cast<const unsigned char*>(png);
    BbOverlay::NotifyTrophy(grade, game ? game : "", name ? name : "",
                            bytes && png_size ? std::vector<unsigned char>(bytes, bytes + png_size)
                                              : std::vector<unsigned char>());
}

extern "C" int bbgpu_overlay_captures_input(void) {
    return BbOverlay::CapturesInput() ? 1 : 0;
}

extern "C" void bbgpu_input_sample(void) {
    Vulkan::LowLatency::InputSample();
}

extern "C" void bbgpu_prepare_exit(void) {
    Vulkan::FlushPipelineCacheForExit();
}

extern "C" void bbgpu_resize(uint32_t width, uint32_t height) {
    if (width == 0 || height == 0) {
        return;
    }
    {
        std::scoped_lock lock{g_window_mutex};
        if (g_window) {
            g_window->SetSize(static_cast<s32>(width), static_cast<s32>(height));
        }
    }
    bbgpu_notify_resize(width, height);
}

extern "C" void bbgpu_shutdown(void) {
    Vulkan::FlushPipelineCacheForExit();
    std::scoped_lock lock{g_window_mutex};
    if (g_window && !g_window->GetSDLWindow()) {
        delete g_window;
        g_window = nullptr;
        g_window_ready = false;
    }
}

extern "C" int bbgpu_text_input_begin(const char* initial, const char* prompt) {
    if (!g_window) return 0;
    g_window->BeginTextInput(initial ? initial : "", prompt ? prompt : "Text");
    return 1;
}

extern "C" int bbgpu_text_input_poll(char* out, uint64_t size) {
    if (!g_window) return 2;
    std::string text;
    const int state = g_window->PollTextInput(text);
    if (size) {
        const size_t n = std::min<size_t>(text.size(), size - 1);
        std::memcpy(out, text.data(), n);
        out[n] = 0;
    }
    return state;
}
