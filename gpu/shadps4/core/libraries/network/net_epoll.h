// SPDX-FileCopyrightText: Copyright 2025 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "common/types.h"
#include "core/libraries/network/net.h"

#include <deque>
#include <mutex>
#include <vector>

#ifdef _WIN32
#include <wepoll.h>
#endif

#if defined(__linux__) || defined(__APPLE__) || defined(__FreeBSD__)
// ADD libepoll-shim if using freebsd!
#include <sys/epoll.h>
#include <unistd.h>
#endif

namespace Libraries::Net {

#ifdef _WIN32
using epoll_handle = HANDLE;
#else
using epoll_handle = int;
#endif

struct Epoll {
    std::vector<std::pair<u32 /*netId*/, OrbisNetEpollEvent>> events{};
    std::string name;
    epoll_handle epoll_fd;
    std::deque<u32> async_resolutions{};
    std::mutex m_mutex;

    explicit Epoll(const char* name_) : name(name_ ? name_ : "anon"), epoll_fd(epoll_create1(0)) {
#ifdef _WIN32
        ASSERT(epoll_fd != nullptr);
#else
        ASSERT(epoll_fd != -1);
#endif
    }

    Epoll(Epoll&& other) noexcept
        : events(std::move(other.events)), name(std::move(other.name)), epoll_fd(other.epoll_fd),
          async_resolutions(std::move(other.async_resolutions)), destroyed(other.destroyed) {
        other.destroyed = true;
#ifdef _WIN32
        other.epoll_fd = nullptr;
#else
        other.epoll_fd = -1;
#endif
    }

    Epoll& operator=(Epoll&& other) noexcept {
        if (this != &other) {
            events = std::move(other.events);
            name = std::move(other.name);
            epoll_fd = other.epoll_fd;
            async_resolutions = std::move(other.async_resolutions);
            destroyed = other.destroyed;
            other.destroyed = true;
#ifdef _WIN32
            other.epoll_fd = nullptr;
#else
            other.epoll_fd = -1;
#endif
        }
        return *this;
    }

    Epoll(const Epoll&) = delete;
    Epoll& operator=(const Epoll&) = delete;

    bool Destroyed() const noexcept {
        return destroyed;
    }

    void Destroy() noexcept {
        std::scoped_lock lock{m_mutex};
        events.clear();
        async_resolutions.clear();
#ifdef _WIN32
        epoll_close(epoll_fd);
        epoll_fd = nullptr;
#else
        close(epoll_fd);
        epoll_fd = -1;
#endif
        name = "";
        destroyed = true;
    }

private:
    bool destroyed{};
};

u32 ConvertEpollEventsIn(u32 orbis_events);
u32 ConvertEpollEventsOut(u32 epoll_events);

class EpollTable {
public:
    EpollTable() = default;
    virtual ~EpollTable() = default;

    int CreateHandle(const char* name);
    void DeleteHandle(int d);
    Epoll* GetEpoll(int d);

private:
    std::vector<Epoll> epolls;
    std::mutex m_mutex;
};

} // namespace Libraries::Net
