// SPDX-FileCopyrightText: Copyright 2025 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "common/types.h"
#include "core/libraries/network/net.h"

#include <mutex>
#include <optional>
#include <string>
#include <vector>

namespace Libraries::Net {

struct Resolver {
public:
    Resolver(const char* name, int poolid, int flags)
        : name(name ? name : ""), poolid(poolid), flags(flags) {}

    int ResolveAsync(const char* hostname, OrbisNetInAddr* addr, int timeout, int retry, int flags);
    int ResolveAsync(const char* hostname, OrbisNetResolverInfo* info, int timeout, int retry,
                     int flags);
    void Resolve();

    int resolution_error = ORBIS_OK;

private:
    struct AsyncResolution {
        std::string hostname;
        OrbisNetInAddr* addr = nullptr;
        OrbisNetResolverInfo* info = nullptr;
        int timeout = 0;
        int retry = 0;
        int flags = 0;
        bool in_progress = false;
    };

    std::string name;
    int poolid;
    int flags;
    std::optional<AsyncResolution> async_resolution{};
    std::mutex m_mutex;
};

} // namespace Libraries::Net