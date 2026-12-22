// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <cstdlib>
#include <unordered_map>
#include "common/logging/log.h"
#include "common/path_util.h"

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <Shlobj.h>
#include <windows.h>
#ifndef MAX_PATH
// This is the maximum number of UTF-16 code units permissible in Windows file paths
#define MAX_PATH 260
#endif
#else
#ifndef MAX_PATH
// This is the maximum number of UTF-8 code units permissible in all other OSes' file paths
#define MAX_PATH 1024
#endif
#endif

namespace Common::FS {

namespace fs = std::filesystem;

// bbport: built on first use, not before main: bbgpu_init sets BB_GPU_USER_DIR from bb-probe's
// --user just before the first path is asked for. A static built before main read the variable
// too early, so the cache, shader and log folders landed in ./user beside the exe (#646).
static std::unordered_map<PathType, fs::path> BuildUserPaths() {
    // bbport: the port keeps GPU caches where BB_GPU_USER_DIR points.
    const char* port_dir = std::getenv("BB_GPU_USER_DIR");
    const bool has_port_dir = port_dir != nullptr && port_dir[0] != '\0';
    fs::path user_dir =
        has_port_dir ? fs::path(port_dir) : std::filesystem::current_path() / PORTABLE_DIR;
    std::error_code exists_ec;
    if (!has_port_dir && !std::filesystem::exists(user_dir, exists_ec)) {
        // If it doesn't exist, use the standard path for the platform instead.
        // NOTE: On Windows we currently just create the portable directory instead.
#ifdef __APPLE__
        const char* home = std::getenv("HOME");
        if (home != nullptr && home[0] != '\0') {
            user_dir = fs::path(home) / "Library" / "Application Support" / "shadPS4";
        }
#elif defined(__linux__)
        const char* xdg_data_home = std::getenv("XDG_DATA_HOME");
        if (xdg_data_home != nullptr && xdg_data_home[0] != '\0') {
            user_dir = fs::path(xdg_data_home) / "shadPS4";
        } else {
            const char* home = std::getenv("HOME");
            if (home != nullptr && home[0] != '\0') {
                user_dir = fs::path(home) / ".local" / "share" / "shadPS4";
            }
        }
#elif defined(_WIN32)
        // bbport: never shadPS4's %APPDATA% folder (an installed shadPS4 owns it); fall back to
        // the portable folder when BB_GPU_USER_DIR is not set (the Rust runner bb-probe sets it
        // via bbgpu_init --user).
#endif
    }

    std::unordered_map<PathType, fs::path> paths;

    const auto create_path = [&](PathType shad_path, const fs::path& new_path) {
        std::error_code ec;
        std::filesystem::create_directories(new_path, ec);
        paths.insert_or_assign(shad_path, new_path);
    };

    create_path(PathType::UserDir, user_dir);
    create_path(PathType::LogDir, user_dir / LOG_DIR);
    create_path(PathType::ShaderDir, user_dir / SHADER_DIR);
    create_path(PathType::PatchesDir, user_dir / PATCHES_DIR);
    create_path(PathType::CacheDir, user_dir / CACHE_DIR);

    return paths;
}

static std::unordered_map<PathType, fs::path>& UserPaths() {
    static std::unordered_map<PathType, fs::path> paths = BuildUserPaths();
    return paths;
}

bool ValidatePath(const fs::path& path) {
    if (path.empty()) {
        LOG_ERROR(Common_Filesystem, "Input path is empty, path={}", PathToUTF8String(path));
        return false;
    }

#ifdef _WIN32
    if (path.u16string().size() >= MAX_PATH) {
        LOG_ERROR(Common_Filesystem, "Input path is too long, path={}", PathToUTF8String(path));
        return false;
    }
#else
    if (path.u8string().size() >= MAX_PATH) {
        LOG_ERROR(Common_Filesystem, "Input path is too long, path={}", PathToUTF8String(path));
        return false;
    }
#endif

    return true;
}

std::string PathToUTF8String(const std::filesystem::path& path) {
    const auto u8_string = path.u8string();
    return std::string{u8_string.begin(), u8_string.end()};
}

std::filesystem::path ExecutableDirectory() {
    std::error_code error;
#ifdef _WIN32
    std::wstring path(32768, L'\0');
    const DWORD length = GetModuleFileNameW(nullptr, path.data(), DWORD(path.size()));
    if (length == 0 || length >= path.size()) {
        return std::filesystem::current_path(error);
    }
    path.resize(length);
    return std::filesystem::path{path}.parent_path();
#else
    const auto exe = std::filesystem::read_symlink("/proc/self/exe", error);
    return error ? std::filesystem::current_path(error) : exe.parent_path();
#endif
}

const fs::path& GetUserPath(PathType shad_path) {
    return UserPaths().at(shad_path);
}

std::string GetUserPathString(PathType shad_path) {
    return PathToUTF8String(GetUserPath(shad_path));
}

void SetUserPath(PathType shad_path, const fs::path& new_path) {
    if (!std::filesystem::is_directory(new_path)) {
        LOG_ERROR(Common_Filesystem, "Filesystem object at new_path={} is not a directory",
                  PathToUTF8String(new_path));
        return;
    }

    UserPaths().insert_or_assign(shad_path, new_path);
}

} // namespace Common::FS
