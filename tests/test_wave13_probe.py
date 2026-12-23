"""Wave 13 regression tests for src/probe.c (#808, #809, #810)."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
PROBE_C = ROOT / "src" / "probe.c"


C_HARNESS = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

/* Pull in src/probe.c with main renamed so static helpers are directly testable. */
#define main probe_c_main_unused
#include "probe.c"
#undef main

/* Minimal stubs for external runtime / GPU symbols referenced by probe.c. */
static const char *g_marker_file = NULL;
static void append_marker(const char *tag) {
    if (!g_marker_file) return;
    int fd = open(g_marker_file, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        ssize_t n = write(fd, tag, strlen(tag));
        (void)n;
        close(fd);
    }
}

__thread sigjmp_buf *runtime_fault_recover = NULL;
int runtime_raw_mouse_hooks = 0;

uint32_t uncharted_runtime_version(void) { return UNCHARTED_RUNTIME_ABI_VERSION; }
void runtime_start(uint64_t capabilities) { (void)capabilities; }
uintptr_t runtime_resolve(const char *name, int is_data) { (void)name; (void)is_data; return 0; }
const char *runtime_symbol(const char *name) { (void)name; return NULL; }
const char *runtime_import_name(const char *name) { return name; }
void runtime_report(void) {}
void runtime_set_module_tls(uint64_t m, const void *d, uint64_t f, uint64_t z) { (void)m; (void)d; (void)f; (void)z; }
void runtime_set_main_tls(const void *d, uint64_t f, uint64_t m, uint64_t a) { (void)d; (void)f; (void)m; (void)a; }
void runtime_thread_attach_main(void) {}
void runtime_set_procparam(void *p) { (void)p; }
void runtime_set_guest_fpu(void) {}
void *runtime_low_map(size_t size, int prot) { (void)size; (void)prot; return NULL; }
void *runtime_image_map(size_t size, int prot) { (void)size; (void)prot; return NULL; }
int runtime_memory_set_dmem(uint32_t mb) { (void)mb; return 0; }
int runtime_pad_tool(int test, int strength) { (void)test; (void)strength; return 0; }
int runtime_pad_watch(int seconds) { (void)seconds; return 0; }
void runtime_content_configure(const uint32_t *values) { (void)values; }
void runtime_file_configure(const char *app0, const char *user_dir) { (void)app0; (void)user_dir; }
const char *runtime_file_user_dir(void) { return "user"; }
void runtime_savedata_configure(const char *title_id) { (void)title_id; }
void bbnet_configure(const char *a, const char *s, const char *t, const char *v) { (void)a; (void)s; (void)t; (void)v; }
void runtime_trophy_bind(const char *(*u)(void), void (*n)(int, const char *, const char *, const void *, uint64_t)) { (void)u; (void)n; }
void runtime_trophy_configure(const char *dir) { (void)dir; }
int runtime_benchmark_start(const char *saves_dir) { (void)saves_dir; return 0; }
void runtime_benchmark_crash(void) { append_marker("BENCH_CRASH\n"); }
void runtime_benchmark_require_gameplay(void) {}
int runtime_ndgi_is_open(void) { return 0; }
const RuntimeGuestCallback *runtime_guest_callbacks(size_t *count) { *count = 0; return NULL; }
RuntimeDisplaySize runtime_display_auto(uint8_t *img, uint64_t sz, uint32_t w, uint32_t h) {
    (void)img; (void)sz; (void)w; (void)h;
    RuntimeDisplaySize r = {0, 0, 0};
    return r;
}
void runtime_display_patch(uint8_t *img, uint64_t sz) { (void)img; (void)sz; }
void runtime_patch_u2_convoy_sink(uint8_t *img, uint64_t sz) { (void)img; (void)sz; }
int cpu_patch_breakpoint(uint64_t *rip, uint64_t at) { (void)rip; (void)at; return 0; }
int cpu_patch_illegal(uint64_t *rip) { (void)rip; return 0; }
void cpu_patch_image(uint8_t *img, uint64_t sz, const uint64_t (*code)[2], size_t n) { (void)img; (void)sz; (void)code; (void)n; }
void bbgpu_register_kernel(void) {}
int bbgpu_init(const BbGpuConfig *cfg) { (void)cfg; return 0; }
uint32_t bbgpu_symbol_count(void) { return 0; }
void bbgpu_prepare_exit(void) { append_marker("GPU_EXIT\n"); }
int bbgpu_handle_fault(void *ctx, void *addr) { (void)ctx; (void)addr; return 0; }
void bbgpu_dump_guest_writes(void *ctx) { (void)ctx; }
void bbgpu_trophy_notify(int g, const char *ga, const char *n, const void *p, uint64_t s) {
    (void)g; (void)ga; (void)n; (void)p; (void)s;
}

static void write_u16(unsigned char *p, uint16_t v) { memcpy(p, &v, 2); }
static void write_u32(unsigned char *p, uint32_t v) { memcpy(p, &v, 4); }

/* #808.4: sfo_value key-prefix, format-mismatch, and empty-string tests. */
static void test_sfo_value(const char *tmpdir) {
    char path[512];
    snprintf(path, sizeof(path), "%s/param.sfo", tmpdir);

    /* 1. Truncated key prefix at buffer tail ("TITL" vs "TITLE") must NOT match. */
    {
        unsigned char buf[64];
        memset(buf, 0, sizeof(buf));
        memcpy(buf, "\0PSF", 4);
        uint32_t key_table = 20 + 16; /* 36 */
        uint32_t val_table = 36 + 4;  /* 40 */
        write_u32(buf + 8, key_table);
        write_u32(buf + 12, val_table);
        write_u32(buf + 16, 1);
        /* Entry 0: key_offset=0, format=0x0204, len=4, max_len=4, val_offset=0 */
        write_u16(buf + 20, 0);
        write_u16(buf + 22, 0x0204);
        write_u32(buf + 24, 4);
        write_u32(buf + 28, 4);
        write_u32(buf + 32, 0);
        /* Place "TITL" at the very end (truncate file to 40 bytes so key_at = n - 4). */
        memcpy(buf + 36, "TITL", 4);
        FILE *f = fopen(path, "wb");
        assert(f);
        assert(fwrite(buf, 1, 40, f) == 40);
        fclose(f);

        char out[32] = "KEEP";
        assert(sfo_value(path, "TITLE", out, sizeof(out), NULL) == 0);
        assert(strcmp(out, "KEEP") == 0);
    }

    /* 2. Format mismatches & empty INSTALL_DIR_SAVEDATA -> TITLE_ID fallback. */
    {
        unsigned char buf[256];
        memset(buf, 0, sizeof(buf));
        memcpy(buf, "\0PSF", 4);
        uint32_t key_table = 20 + 4 * 16; /* 84 */
        const char keys[] = "ATTRIBUTE\0INSTALL_DIR_SAVEDATA\0TITLE\0TITLE_ID\0";
        uint32_t val_table = key_table + (uint32_t)sizeof(keys);
        write_u32(buf + 8, key_table);
        write_u32(buf + 12, val_table);
        write_u32(buf + 16, 4);
        memcpy(buf + key_table, keys, sizeof(keys));

        /* Entry 0: ATTRIBUTE as integer 0x0404 = 0x12345678 */
        write_u16(buf + 20 + 0, 0);
        write_u16(buf + 20 + 2, 0x0404);
        write_u32(buf + 20 + 4, 4);
        write_u32(buf + 20 + 8, 4);
        write_u32(buf + 20 + 12, 0);
        write_u32(buf + val_table + 0, 0x12345678u);

        /* Entry 1: INSTALL_DIR_SAVEDATA as empty string "" (0x0204) */
        write_u16(buf + 36 + 0, 10);
        write_u16(buf + 36 + 2, 0x0204);
        write_u32(buf + 36 + 4, 1);
        write_u32(buf + 36 + 8, 1);
        write_u32(buf + 36 + 12, 4);
        buf[val_table + 4] = '\0';

        /* Entry 2: TITLE as integer 0x0404 (wrong format for text query) */
        write_u16(buf + 52 + 0, 31);
        write_u16(buf + 52 + 2, 0x0404);
        write_u32(buf + 52 + 4, 4);
        write_u32(buf + 52 + 8, 4);
        write_u32(buf + 52 + 12, 8);
        write_u32(buf + val_table + 8, 0x41424344u);

        /* Entry 3: TITLE_ID as string "CUSA00001" (0x0204) */
        write_u16(buf + 68 + 0, 37);
        write_u16(buf + 68 + 2, 0x0204);
        write_u32(buf + 68 + 4, 10);
        write_u32(buf + 68 + 8, 10);
        write_u32(buf + 68 + 12, 12);
        memcpy(buf + val_table + 12, "CUSA00001", 10);

        FILE *f = fopen(path, "wb");
        assert(f);
        assert(fwrite(buf, 1, val_table + 24, f) == val_table + 24);
        fclose(f);

        /* Integer queried as integer succeeds */
        uint32_t attr = 0;
        assert(sfo_value(path, "ATTRIBUTE", NULL, 0, &attr) == 1);
        assert(attr == 0x12345678u);

        /* Integer queried as text fails without clobbering buffer */
        char title[32] = "DefaultTitle";
        assert(sfo_value(path, "TITLE", title, sizeof(title), NULL) == 0);
        assert(strcmp(title, "DefaultTitle") == 0);

        /* String queried as integer fails without clobbering output */
        uint32_t num = 0xdeadbeefu;
        assert(sfo_value(path, "TITLE_ID", NULL, 0, &num) == 0);
        assert(num == 0xdeadbeefu);

        /* Empty INSTALL_DIR_SAVEDATA falls back to TITLE_ID */
        char id[16] = "";
        int ok = (sfo_value(path, "INSTALL_DIR_SAVEDATA", id, sizeof(id), NULL) && id[0]) ||
                 (sfo_value(path, "TITLE_ID", id, sizeof(id), NULL) && id[0]);
        assert(ok == 1);
        assert(strcmp(id, "CUSA00001") == 0);
    }
}

/* #810.1 & #810.2: mapped_readable and protect(p, 0, flags). */
static void test_segments_and_protect(void) {
    Segment segs[3] = {
        {0x0000, 0x1000, 5}, /* R+X */
        {0x2000, 0x1000, 2}, /* W only (no PF_R) */
        {0x3000, 0x1000, 6}, /* R+W */
    };
    /* Unmapped gap [0x1000, 0x2000) */
    assert(mapped_readable(segs, 3, 0x1000, 64) == 0);
    /* Write-only segment [0x2000, 0x3000) */
    assert(mapped_readable(segs, 3, 0x2000, 64) == 0);
    /* Readable segments */
    assert(mapped_readable(segs, 3, 0x0000, 64) == 1);
    assert(mapped_readable(segs, 3, 0x3000, 64) == 1);

    /* protect() with size == 0 must be a clean no-op */
    void *p = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(p != MAP_FAILED);
    protect(p, 0, 5);
    munmap(p, 4096);
}

/* #809.2: near_image_reachable, rel32_checked, and near_image_memory on Linux. */
static void test_near_image_and_rel32(void) {
    const uint64_t img = 0x100000000ull;
    const uint64_t img_sz = 256ull << 20; /* 256 MiB */

    /* +2088 MiB exceeds signed 32-bit reach -> rejected */
    assert(near_image_reachable(img, img_sz, img + (2088ull << 20), 4096) == 0);
    /* +1792 MiB fits within 0x7ff00000 -> accepted */
    assert(near_image_reachable(img, img_sz, img + (1792ull << 20), 4096) == 1);
    /* Below image where img_end - at > 0x7ff00000 -> rejected */
    assert(near_image_reachable(img, img_sz, img - (1900ull << 20), 4096) == 0);
    /* Below image within reach -> accepted */
    assert(near_image_reachable(img, img_sz, img - (100ull << 20), 4096) == 1);
    /* Overlapping image -> rejected */
    assert(near_image_reachable(img, img_sz, img + 0x1000, 4096) == 0);

    int32_t rel = 0;
    assert(rel32_checked((const void *)0x100000000ull, (const void *)0x17fffffffull, &rel) == 1);
    assert(rel == INT32_MAX);
    assert(rel32_checked((const void *)0x100000000ull, (const void *)0x180000000ull, &rel) == 0);
    assert(rel32_checked((const void *)0x180000000ull, (const void *)0x100000000ull, &rel) == 1);
    assert(rel == INT32_MIN);
    assert(rel32_checked((const void *)0x180000001ull, (const void *)0x100000000ull, &rel) == 0);

    /* Allocate real near_image_memory on Linux */
    page_size = (size_t)sysconf(_SC_PAGESIZE);
    void *fake_img = mmap(NULL, 65536, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(fake_img != MAP_FAILED);
    image = fake_img;
    guest_image_size = 65536;
    unsigned char *thunk = near_image_memory(4096);
    assert(thunk != NULL);
    assert(near_image_reachable((uint64_t)(uintptr_t)image, guest_image_size,
                                (uint64_t)(uintptr_t)thunk, 4096) == 1);
    assert(rel32_checked(image + 5, thunk, &rel) == 1);
    assert(rel32_checked(image + guest_image_size, thunk + 4096, &rel) == 1);
    munmap(thunk, 4096);
    munmap(fake_img, 65536);
    image = NULL;
    guest_image_size = 0;
}

/* #809.1: safe_read_memory, print_hook_string underflow/PROT_NONE, dump_hook_object no leak. */
static void test_guest_hooks_safety(const char *tmpdir) {
    size_t ps = (size_t)sysconf(_SC_PAGESIZE);
    page_size = ps;
    unsigned char *buf = mmap(NULL, 2 * ps, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(buf != MAP_FAILED);
    memcpy(buf, "hello_world", 12);
    assert(mprotect(buf + ps, ps, PROT_NONE) == 0);

    /* safe_read_memory succeeds on readable page and fails safely on PROT_NONE */
    unsigned char out[16] = {0};
    assert(safe_read_memory((uint64_t)(uintptr_t)buf, out, 12) == 1);
    assert(memcmp(out, "hello_world", 12) == 0);
    assert(safe_read_memory((uint64_t)(uintptr_t)(buf + ps), out, 12) == 0);

    /* print_hook_string with guest_image_size < 64 must not underflow */
    image = buf;
    guest_image_size = 32;
    print_hook_string("underflow", (uint64_t)(uintptr_t)(buf + ps));

    /* print_hook_string targeting PROT_NONE gap inside image must not fault */
    guest_image_size = 2 * ps;
    print_hook_string("gap", (uint64_t)(uintptr_t)(buf + ps));

    /* dump_hook_object with bad hook offset must NOT create/truncate the file */
    char dump_path[512];
    snprintf(dump_path, sizeof(dump_path), "%s/should_not_exist.bin", tmpdir);
    unlink(dump_path);
    char spec[600];
    snprintf(spec, sizeof(spec), "0xdead:64:%s", dump_path);
    setenv("BB_HOOK_DUMP", spec, 1);
    guest_hook_count = 0;
    assert(dump_hook_object(NULL) == NULL);
    assert(access(dump_path, F_OK) == -1 && errno == ENOENT);
    unsetenv("BB_HOOK_DUMP");

    munmap(buf, 2 * ps);
    image = NULL;
    guest_image_size = 0;
}

/* #809.3: patch_eop_tick_wait backward scan with PROT_NONE guard page right after image. */
static void test_eop_oob_guard(void) {
    static const char msg[] = "GetRenderFrameParams(frameToFreeInstancesFor)->m_gfxEopTick";
    size_t ps = (size_t)sysconf(_SC_PAGESIZE);
    unsigned char *mem = mmap(NULL, 2 * ps, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(mem != MAP_FAILED);
    assert(mprotect(mem + ps, ps, PROT_NONE) == 0);
    image = mem;

    /* Case A: trap at image_size - 2, c = trap - 3 has 48 83 bc (length = 8) */
    memset(mem, 0x90, ps);
    memcpy(mem + 0x100, msg, sizeof(msg));
    size_t lea = ps - 16;
    mem[lea] = 0x48; mem[lea + 1] = 0x8d; mem[lea + 2] = 0x3d;
    int32_t rel = (int32_t)((int64_t)0x100 - (int64_t)(lea + 7));
    memcpy(mem + lea + 3, &rel, 4);
    mem[ps - 5] = 0x48; mem[ps - 4] = 0x83; mem[ps - 3] = 0xbc;
    mem[ps - 2] = 0xcd; mem[ps - 1] = 0x41;
    patch_eop_tick_wait(ps);

    /* Case B: trap at image_size - 4 (cd 41 00 00), c = trap - 5 has 48 83 bc (length = 8), c[8] == 0x00 */
    memset(mem, 0x90, ps);
    memcpy(mem + 0x100, msg, sizeof(msg));
    lea = ps - 20;
    mem[lea] = 0x48; mem[lea + 1] = 0x8d; mem[lea + 2] = 0x3d;
    rel = (int32_t)((int64_t)0x100 - (int64_t)(lea + 7));
    memcpy(mem + lea + 3, &rel, 4);
    mem[ps - 9] = 0x48; mem[ps - 8] = 0x83; mem[ps - 7] = 0xbc;
    mem[ps - 4] = 0xcd; mem[ps - 3] = 0x41; mem[ps - 2] = 0x00; mem[ps - 1] = 0x00;
    patch_eop_tick_wait(ps);

    munmap(mem, 2 * ps);
    image = NULL;
}

static void read_file_text(const char *path, char *out, size_t cap) {
    out[0] = '\0';
    FILE *f = fopen(path, "rb");
    if (!f) return;
    size_t n = fread(out, 1, cap - 1, f);
    out[n] = '\0';
    fclose(f);
}

/* #808.1 & #809.4: runtime_quit and runtime_restart flush benchmark & GPU exit cleanly. */
static void test_quit_and_restart(const char *tmpdir) {
    char marker[512];
    char buf[256];

    /* runtime_quit(20) calls runtime_benchmark_crash() and bbgpu_prepare_exit() */
    snprintf(marker, sizeof(marker), "%s/quit20.log", tmpdir);
    unlink(marker);
    pid_t pid = fork();
    assert(pid >= 0);
    if (pid == 0) {
        g_marker_file = marker;
        gpu_enabled = 1;
        gpu_exit_prepared = 0;
        runtime_quit(20);
    }
    int status = 0;
    assert(waitpid(pid, &status, 0) == pid);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == 20);
    read_file_text(marker, buf, sizeof(buf));
    assert(strstr(buf, "BENCH_CRASH\n") != NULL);
    assert(strstr(buf, "GPU_EXIT\n") != NULL);

    /* runtime_quit(0) skips runtime_benchmark_crash() but calls bbgpu_prepare_exit() */
    snprintf(marker, sizeof(marker), "%s/quit0.log", tmpdir);
    unlink(marker);
    pid = fork();
    assert(pid >= 0);
    if (pid == 0) {
        g_marker_file = marker;
        gpu_enabled = 1;
        gpu_exit_prepared = 0;
        runtime_quit(0);
    }
    assert(waitpid(pid, &status, 0) == pid);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    read_file_text(marker, buf, sizeof(buf));
    assert(strstr(buf, "BENCH_CRASH\n") == NULL);
    assert(strstr(buf, "GPU_EXIT\n") != NULL);

    /* runtime_restart() with unset BB_RESTART_COMMAND and g_argv==NULL flushes GPU and exits 1 */
    snprintf(marker, sizeof(marker), "%s/restart_unset.log", tmpdir);
    unlink(marker);
    pid = fork();
    assert(pid >= 0);
    if (pid == 0) {
        g_marker_file = marker;
        gpu_enabled = 1;
        gpu_exit_prepared = 0;
        g_argv = NULL;
        unsetenv("BB_RESTART_EXIT");
        unsetenv("BB_RESTART_COMMAND");
        runtime_restart();
    }
    assert(waitpid(pid, &status, 0) == pid);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == 1);
    read_file_text(marker, buf, sizeof(buf));
    assert(strstr(buf, "GPU_EXIT\n") != NULL);

    /* runtime_restart() with BB_RESTART_COMMAND="true" flushes GPU BEFORE close_range/execl */
    snprintf(marker, sizeof(marker), "%s/restart_cmd.log", tmpdir);
    unlink(marker);
    pid = fork();
    assert(pid >= 0);
    if (pid == 0) {
        g_marker_file = marker;
        gpu_enabled = 1;
        gpu_exit_prepared = 0;
        unsetenv("BB_RESTART_EXIT");
        setenv("BB_RESTART_COMMAND", "true", 1);
        runtime_restart();
    }
    assert(waitpid(pid, &status, 0) == pid);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    read_file_text(marker, buf, sizeof(buf));
    assert(strstr(buf, "GPU_EXIT\n") != NULL);
}

int main(int argc, char **argv) {
    assert(argc == 2);
    test_sfo_value(argv[1]);
    test_segments_and_protect();
    test_near_image_and_rel32();
    test_guest_hooks_safety(argv[1]);
    test_eop_oob_guard();
    test_quit_and_restart(argv[1]);
    puts("wave13 probe C tests passed");
    return 0;
}
"""


class Wave13ProbeTests(unittest.TestCase):
    def test_probe_c_compiles_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = Path(tmp) / "probe.o"
            r = subprocess.run(
                ["cc", "-c", "-Wall", "-Wextra", "-Werror", "-Isrc", "-I.", "src/probe.c", "-o", str(obj)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_probe_c_runtime_unit_harness(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_file = Path(tmp) / "harness.c"
            exe_file = Path(tmp) / "harness"
            src_file.write_text(C_HARNESS)
            build = subprocess.run(
                [
                    "cc",
                    "-O1",
                    "-Wall",
                    "-Wextra",
                    "-Wno-unused-function",
                    "-Isrc",
                    "-I.",
                    str(src_file),
                    "-lm",
                    "-lpthread",
                    "-ldl",
                    "-o",
                    str(exe_file),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run(
                [str(exe_file), tmp],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("wave13 probe C tests passed", run.stdout)

    def test_windows_crash_dump_path_and_truncation_guard(self):
        """#808.2: crash_dump_path uses PATH_MAX and rejects truncated snprintf output."""
        src = PROBE_C.read_text()
        self.assertIn("static char crash_dump_path[PATH_MAX];", src)
        self.assertNotIn("static char crash_dump_path[MAX_PATH];", src)
        m = re.search(r"static void crash_dump_configure\(const char \*user\)\s*\{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        self.assertIn("sizeof(crash_dump_path)", body)
        self.assertIn("crash_dump_path[0]='\\0'", body)
        self.assertIn("if (!crash_dump_write || !crash_dump_path[0]) return;", src)

    def test_windows_fatal_exception_reentrancy_and_benchmark_order(self):
        """#808.3: same-thread recursive fault terminates instead of Sleep(INFINITE)."""
        src = PROBE_C.read_text()
        self.assertIn("static DWORD fatal_reporter_tid;", src)
        self.assertNotIn("static int fatal_reported;", src)
        m = re.search(r"static LONG fatal_exception\(EXCEPTION_POINTERS \*info\)\s*\{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        self.assertIn("__atomic_compare_exchange_n(&fatal_reporter_tid", body)
        self.assertIn("if (expected==tid)", body)
        self.assertIn("TerminateProcess(GetCurrentProcess(),3);", body)
        # runtime_benchmark_crash() must run before bbgpu_dump_guest_writes(info)
        bench_pos = body.find("runtime_benchmark_crash();")
        dump_pos = body.find("bbgpu_dump_guest_writes(info);")
        self.assertGreater(bench_pos, 0)
        self.assertGreater(dump_pos, bench_pos)

    def test_windows_virtualprotect_zero_size_and_main_tls_validation(self):
        """#810.1 & #810.2: protect() skips size==0, zero-sized segments rejected, main_tls checked."""
        src = PROBE_C.read_text()
        m_prot = re.search(r"static void protect\(void \*p, size_t size, unsigned flags\)\s*\{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(m_prot)
        prot_body = m_prot.group(1)
        self.assertIn("if (!size) return;", prot_body)
        self.assertLess(prot_body.find("if (!size) return;"), prot_body.find("VirtualProtect("))

        self.assertIn("if (!segments[i].size || segments[i].address > size", src)
        self.assertIn("mapped_readable(segments,ns,main_tls[0],main_tls[1])", src)
        self.assertIn('fail("unmapped eboot TLS metadata")', src)

    def test_windows_runtime_restart_flushes_gpu_and_uses_runtime_quit(self):
        """#809.4: Windows runtime_restart flushes GPU before CreateProcessA and avoids _exit(1)."""
        src = PROBE_C.read_text()
        m = re.search(r"void runtime_restart\(void\)\s*\{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        win_part = body.split("#ifdef _WIN32", 1)[1].split("#else", 1)[0]
        self.assertNotIn("_exit(", win_part)
        self.assertIn("runtime_quit(1)", win_part)
        self.assertIn("prepare_gpu_exit_once();", win_part)
        self.assertLess(win_part.find("prepare_gpu_exit_once();"), win_part.find("CreateProcessA("))


if __name__ == "__main__":
    unittest.main()
