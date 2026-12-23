// SPDX-FileCopyrightText: Copyright 2025-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <iostream>
#include <unordered_map>
#include <vector>
#include <spdlog/details/fmt_helper.h>
#include <spdlog/sinks/basic_file_sink.h>
#include <spdlog/sinks/stdout_color_sinks.h>

#ifdef _WIN32
#include <spdlog/sinks/msvc_sink.h>
#include <spdlog/sinks/wincolor_sink.h>
using spdlog_stdout = spdlog::sinks::sink;
#else
using spdlog_stdout = spdlog::sinks::stdout_color_sink_mt;
#endif
#include <spdlog/spdlog.h>

#include "common/logging/classes.h"
#include "common/path_util.h"
#include "common/thread.h"

namespace Common::Log {
extern bool g_should_append;
extern std::unordered_map<std::string_view, std::shared_ptr<spdlog::logger>> ALL_LOGGERS;

void Setup(std::string_view shadps4_filename);

void Switch(std::string_view game_filename);

void Shutdown();

void Flush();

void Terminate();

void UpdateSinks();

void UpdateLogLevels(std::string_view log_filter);
void UpdateLogFlushLevel(std::string_view log_flush_level);

static constexpr std::array level_string_views{"Trace", "Debug",    "Info", "Warning",
                                               "Error", "Critical", "Off"};

// bbport: gpu/shim/common/logging/log.h shadows this vendored header across all CMake targets (Refs #842).
// bbport: local basename constexpr helper edit kept in sync for standalone compilation (Refs #841).
[[nodiscard]] static constexpr const char* basename(const char* path) noexcept {
    const char* name = path;
    for (const char* cursor = path; *cursor; ++cursor) {
        if (*cursor == '/' || *cursor == '\\') name = cursor + 1;
    }
    return name;
}
} // namespace Common::Log

// Define the fmt lib macros
// bbport: local LOG_GENERIC macro parameter edits (class_arg, level_arg, fmt_arg, Refs #841);
// shadowed by gpu/shim/common/logging/log.h across CMake targets (Refs #842).
#define LOG_GENERIC(class_arg, level_arg, fmt_arg, ...)                                            \
    do {                                                                                           \
        if (auto logger = Common::Log::ALL_LOGGERS[class_arg];                                     \
            logger && logger->should_log(level_arg)) {                                             \
            logger->log(level_arg, "[{}] <{}> ({}) {}:{} {}: " fmt_arg, class_arg,                 \
                        Common::Log::level_string_views.at(static_cast<std::size_t>(level_arg)),    \
                        Common::GetCurrentThreadName(),                                             \
                        Common::Log::basename(__FILE__), __LINE__,                                 \
                        std::string_view(__func__) == "operator()" ? "lambda" : __func__,          \
                        ##__VA_ARGS__);                                                            \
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
