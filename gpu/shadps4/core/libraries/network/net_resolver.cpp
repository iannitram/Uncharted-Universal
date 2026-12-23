// SPDX-FileCopyrightText: Copyright 2025 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/assert.h"
#include "common/singleton.h"
#include "common/types.h"
#include "core/emulator_settings.h"
#include "core/libraries/error_codes.h"
#include "net_error.h"
#include "net_resolver.h"
#include "net_util.h"

namespace Libraries::Net {

int Resolver::ResolveAsync(const char* hostname, OrbisNetInAddr* addr, int timeout, int retry,
                           int flags) {
    std::scoped_lock lock{m_mutex};

    if (async_resolution) {
        *sceNetErrnoLoc() = ORBIS_NET_RESOLVER_EBUSY;
        return ORBIS_NET_ERROR_RESOLVER_EBUSY;
    }

    async_resolution =
        AsyncResolution{hostname ? hostname : "", addr, nullptr, timeout, retry, flags};

    return ORBIS_OK;
}

int Resolver::ResolveAsync(const char* hostname, OrbisNetResolverInfo* info, int timeout,
                           int retry, int flags) {
    std::scoped_lock lock{m_mutex};

    if (async_resolution) {
        *sceNetErrnoLoc() = ORBIS_NET_RESOLVER_EBUSY;
        return ORBIS_NET_ERROR_RESOLVER_EBUSY;
    }

    async_resolution =
        AsyncResolution{hostname ? hostname : "", nullptr, info, timeout, retry, flags};

    return ORBIS_OK;
}

void Resolver::Resolve() {
    std::string hostname;
    OrbisNetInAddr* out_addr = nullptr;
    OrbisNetResolverInfo* out_info = nullptr;
    {
        std::scoped_lock lock{m_mutex};
        if (!EmulatorSettings.IsConnectedToNetwork()) {
            resolution_error = ORBIS_NET_ERROR_RESOLVER_ENODNS;
            async_resolution.reset();
            return;
        }
        if (!async_resolution) {
            LOG_ERROR(Lib_Net, "async resolution has not been set-up");
            return;
        }
        if (async_resolution->in_progress) {
            return;
        }
        async_resolution->in_progress = true;
        hostname = async_resolution->hostname;
        out_addr = async_resolution->addr;
        out_info = async_resolution->info;
    }

    auto* netinfo = Common::Singleton<NetUtil::NetUtilInternal>::Instance();
    OrbisNetInAddr resolved_addr{};
    OrbisNetInAddr* target_addr = out_addr ? out_addr : &resolved_addr;
    auto ret = netinfo->ResolveHostname(hostname.c_str(), target_addr);

    {
        std::scoped_lock lock{m_mutex};
        resolution_error = ret;
        if (ret != ORBIS_OK) {
            // Resolver errors are stored as ORBIS_NET_ERROR values.
            resolution_error = -ret | ORBIS_NET_ERROR_BASE;
        } else if (out_info != nullptr) {
            out_info->addrs[0] = {.u = {.addr = resolved_addr},
                                  .af = ORBIS_NET_AF_INET,
                                  .pad = {}};
            out_info->records = 1;
            out_info->recordsv4 = 1;
        }
        async_resolution.reset();
    }
}

} // namespace Libraries::Net
