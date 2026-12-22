// Teaching guide — What it does: Small portability helpers shared by the C and C++ tests, so the same test sources build on Linux and on the MSYS2 CLANG64...
// How it fits: Included by C and C++ tests under tests/; coordinates with stdio.h, stdlib.h.
// What to read next: docs/code-map.md and build.sh.
/* Small portability helpers shared by the C and C++ tests, so the same test sources build
 * on Linux and on the MSYS2 CLANG64 toolchain (packaging/windows/README.md).
 *
 * Three things differ:
 *  - a scratch directory: "/tmp" is a POSIX path, and a native Windows build has
 *    no such root;
 *  - linking a file: POSIX uses symlink(), which Windows only allows with
 *    Developer Mode or Administrator. scripts/mods.py already falls back to hard
 *    links there, so the tests do the same and still exercise the read-only asset
 *    path in crates/runtime/src/file.rs;
 *  - environment variables: POSIX uses setenv()/unsetenv(), while native Windows
 *    uses _putenv_s(). */
#ifndef BB_TEST_PORTABLE_H
#define BB_TEST_PORTABLE_H
#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE) && !defined(_GNU_SOURCE) && \
    !defined(_XOPEN_SOURCE) && !defined(_DEFAULT_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
/* Longest path the helpers below build; also the scratch directory size. */
#define BB_TEST_PATH_MAX 512
#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <direct.h>
#include <io.h>
#include <process.h>
#define bb_mkdtemp(target) bb_test_mkdtemp(target)
#else
#include <unistd.h>
#include <sys/stat.h>
#define bb_mkdtemp mkdtemp
#endif

static inline int bb_mkdir(const char *path) {
#ifdef _WIN32
    return _mkdir(path);
#else
    return mkdir(path, 0755);
#endif
}

/* Portable environment variable helpers shared across C and C++ tests.
 * Passing value == NULL to bb_test_setenv unsets the variable.
 * Both return 0 on success and non-zero on failure. */
static inline int bb_test_setenv(const char *key, const char *value) {
    if (!key || !key[0] || strchr(key, '=')) return -1;
#ifdef _WIN32
    return _putenv_s(key, value ? value : "");
#else
    if (!value) return unsetenv(key);
    return setenv(key, value, 1);
#endif
}

static inline int bb_test_unsetenv(const char *key) {
    if (!key || !key[0] || strchr(key, '=')) return -1;
#ifdef _WIN32
    return _putenv_s(key, "");
#else
    return unsetenv(key);
#endif
}

#ifdef _WIN32
/* mkdtemp for native Windows, under the user's temp directory so the path never
 * needs admin rights. Returns target, or NULL. */
static inline char *bb_test_mkdtemp(char *target) {
    const char *base = getenv("TEMP");
    if (!base) base = getenv("TMP");
    if (!base) base = ".";
    for (unsigned attempt = 0; attempt < 256; ++attempt) {
        _snprintf(target, BB_TEST_PATH_MAX, "%s\\bbport-test-%u-%u", base,
                  (unsigned)_getpid(), attempt);
        /* The suffix makes the name unique, so an existing one is a real clash. */
        if (!_mkdir(target)) return target;
        if (errno != EEXIST) return NULL;
    }
    return NULL;
}
#endif

/* Links source to link. A symlink where one is available, otherwise a hard link
 * (files only). Returns 0 on success. */
static inline int bb_test_link(const char *source, const char *link) {
#ifdef _WIN32
    /* A directory symlink needs the privilege too; use a junction there. */
    DWORD attributes = GetFileAttributesA(source);
    if (attributes != INVALID_FILE_ATTRIBUTES && (attributes & FILE_ATTRIBUTE_DIRECTORY)) {
        char command[BB_TEST_PATH_MAX * 2 + 192];
        int n = snprintf(command, sizeof(command), "cmd /C mklink /J \"%s\" \"%s\"", link, source);
        if (n < 0 || (size_t)n >= sizeof(command)) return -1;
        return system(command);
    }
    return CreateHardLinkA(link, source, NULL) ? 0 : -1;
#else
    return symlink(source, link);
#endif
}

#endif
