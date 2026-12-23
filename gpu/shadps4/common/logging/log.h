// SPDX-FileCopyrightText: Copyright 2025-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <array>
#include <cstddef>
#include <string>
#include <string_view>
#include <fmt/format.h>
#include <fmt/ranges.h>
#include <fmt/std.h>

#include "common/logging/classes.h"
#include "common/path_util.h"
#include "common/thread.h"

// bbport: gpu/shim/common/logging/log.h shadows this vendored header across all CMake targets (Refs #842).
// Keep the level enum and fmt sink ABI identical to gpu/shim/common/logging/log.h so standalone
// translation units compile cleanly without unconfigured external logger headers (#841, #842).
namespace spdlog {
enum class level : int { trace, debug, info, warn, err, critical, off };
} // namespace spdlog

namespace Common::Log {
using Level = spdlog::level;

bool ShouldLog(Level level);
void Write(std::string_view log_class, Level level, const char* file, int line, const char* function,
           std::string&& message);
inline void Flush() {}

static constexpr std::array level_string_views{"Trace", "Debug",    "Info", "Warning",
                                               "Error", "Critical", "Off"};

// bbport: local basename constexpr helper edit kept in sync for standalone compilation (Refs #841).
[[nodiscard]] static constexpr const char* basename(const char* path) noexcept {
    const char* name = path;
    for (const char* cursor = path; *cursor; ++cursor) {
        if (*cursor == '/' || *cursor == '\\') name = cursor + 1;
    }
    return name;
}
} // namespace Common::Log

// bbport: local LOG_GENERIC macro parameter edits (class_arg, level_arg, fmt_arg, Refs #841);
// shadowed by gpu/shim/common/logging/log.h across CMake targets (Refs #842).
#define LOG_GENERIC(class_arg, level_arg, fmt_arg, ...)                                            \
    do {                                                                                           \
        if (Common::Log::ShouldLog(level_arg)) {                                                   \
            Common::Log::Write(class_arg, level_arg, Common::Log::basename(__FILE__), __LINE__,    \
                               __func__, fmt::format(fmt_arg __VA_OPT__(, ) __VA_ARGS__));         \
        }                                                                                          \
    } while (false)

#ifdef NDEBUG
#define LOG_TRACE(log_class, ...) (void(0))
#else
#define LOG_TRACE(log_class, ...)                                                                  \
    LOG_GENERIC(Common::Log::Class::log_class, spdlog::level::trace, __VA_ARGS__)
#endif

#define LOG_DEBUG(log_class, ...)                                                                  \
    LOG_GENERIC(Common::Log::Class::log_class, spdlog::level::debug, __VA_ARGS__)
#define LOG_INFO(log_class, ...)                                                                   \
    LOG_GENERIC(Common::Log::Class::log_class, spdlog::level::info, __VA_ARGS__)
#define LOG_WARNING(log_class, ...)                                                                \
    LOG_GENERIC(Common::Log::Class::log_class, spdlog::level::warn, __VA_ARGS__)
#define LOG_ERROR(log_class, ...)                                                                  \
    LOG_GENERIC(Common::Log::Class::log_class, spdlog::level::err, __VA_ARGS__)
#define LOG_CRITICAL(log_class, ...)                                                               \
    LOG_GENERIC(Common::Log::Class::log_class, spdlog::level::critical, __VA_ARGS__)
