// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: Renderer tests have no guest process.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with cstdlib, chrono.
// What to read next: docs/code-map.md and build.sh.
#include <cstdlib>
#include <chrono>
#include <cstdint>
#include <cstddef>
#include "bbport_toggles.h"
// Renderer tests have no guest process. Clock/host-thread services work; guest accesses abort.
// runtime_fault_recover is defined in gpu/shim/common/assert.cpp (linked via libbbgpu).
extern "C" {
std::uint64_t runtime_disabled_optimizations = 0;
std::uint64_t runtime_disabled_optimizations2 = 0;
void* runtime_map_guest_memory(std::uint64_t) { std::abort(); }
#ifdef _WIN32
int bb_setjmp(sigjmp_buf) { return 0; }
[[noreturn]] void bb_longjmp(sigjmp_buf, int) { std::abort(); }
#endif
uint64_t runtime_tsc_frequency() { return 1000000000; }
int runtime_file_translate(const char*, char*, size_t) { std::abort(); }
uint64_t runtime_memory_clamp(uintptr_t, uint64_t) { std::abort(); }
uint64_t runtime_process_time_us() { return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
int runtime_memory_region(uintptr_t, uintptr_t*, uintptr_t*, int*) { std::abort(); }
void runtime_memory_set_gpu_hooks(void (*)(uintptr_t, uint64_t),
    void (*)(uintptr_t, uint64_t), void (*)(uintptr_t, uint64_t)) { std::abort(); }
void runtime_thread_attach_host(const char*) {}
void runtime_memory_gpu_protect(uintptr_t, uint64_t, int, int) { std::abort(); }
void runtime_restart() { std::abort(); }
int runtime_savedata_wait_idle(unsigned) { std::abort(); }
uint64_t runtime_process_time_counter() { return runtime_process_time_us() * 1000; }
int32_t* runtime_errno() { std::abort(); }
int runtime_memory_write_backing(uintptr_t, const void*, uint64_t) { std::abort(); }
int runtime_memory_read_backing(uintptr_t, void*, uint64_t) { std::abort(); }
// Guest threads for the network glue (gpu/bbnet/bbnet_glue.cpp); the parameter types do not
// matter to the linker for extern "C" names, and no renderer test starts one.
int32_t runtime_thread_spawn(void**, void*, void*, uint64_t, const char*) { std::abort(); }
int32_t runtime_thread_join_spawned(void*, void**) { std::abort(); }
// BB_BENCHMARK (videoout driver): the renderer tests never run a benchmark.
int runtime_benchmark_active() { return 0; }
void runtime_benchmark_frame(std::uint64_t) {}
}
