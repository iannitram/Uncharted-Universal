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
#if defined(_WIN32) && defined(__x86_64__)
__asm__(
    ".globl bb_setjmp\n"
    "bb_setjmp:\n"
    "movq %rbx, 0(%rcx)\n"
    "movq %rbp, 8(%rcx)\n"
    "movq %rdi, 16(%rcx)\n"
    "movq %rsi, 24(%rcx)\n"
    "movq %r12, 32(%rcx)\n"
    "movq %r13, 40(%rcx)\n"
    "movq %r14, 48(%rcx)\n"
    "movq %r15, 56(%rcx)\n"
    "leaq 8(%rsp), %rdx\n"
    "movq %rdx, 64(%rcx)\n"
    "movq (%rsp), %rdx\n"
    "movq %rdx, 72(%rcx)\n"
    "movups %xmm6, 80(%rcx)\n"
    "movups %xmm7, 96(%rcx)\n"
    "movups %xmm8, 112(%rcx)\n"
    "movups %xmm9, 128(%rcx)\n"
    "movups %xmm10, 144(%rcx)\n"
    "movups %xmm11, 160(%rcx)\n"
    "movups %xmm12, 176(%rcx)\n"
    "movups %xmm13, 192(%rcx)\n"
    "movups %xmm14, 208(%rcx)\n"
    "movups %xmm15, 224(%rcx)\n"
    "stmxcsr 240(%rcx)\n"
    "fnstcw 244(%rcx)\n"
    "xorl %eax, %eax\n"
    "retq\n"
    ".globl bb_longjmp\n"
    "bb_longjmp:\n"
    "movl %edx, %eax\n"
    "testl %eax, %eax\n"
    "jnz 1f\n"
    "movl $1, %eax\n"
    "1:\n"
    "movq 0(%rcx), %rbx\n"
    "movq 8(%rcx), %rbp\n"
    "movq 16(%rcx), %rdi\n"
    "movq 24(%rcx), %rsi\n"
    "movq 32(%rcx), %r12\n"
    "movq 40(%rcx), %r13\n"
    "movq 48(%rcx), %r14\n"
    "movq 56(%rcx), %r15\n"
    "movups 80(%rcx), %xmm6\n"
    "movups 96(%rcx), %xmm7\n"
    "movups 112(%rcx), %xmm8\n"
    "movups 128(%rcx), %xmm9\n"
    "movups 144(%rcx), %xmm10\n"
    "movups 160(%rcx), %xmm11\n"
    "movups 176(%rcx), %xmm12\n"
    "movups 192(%rcx), %xmm13\n"
    "movups 208(%rcx), %xmm14\n"
    "movups 224(%rcx), %xmm15\n"
    "ldmxcsr 240(%rcx)\n"
    "fldcw 244(%rcx)\n"
    "movq 64(%rcx), %rsp\n"
    "jmpq *72(%rcx)\n");
#elif defined(_WIN32)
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
