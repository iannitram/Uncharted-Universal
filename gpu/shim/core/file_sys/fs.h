// Teaching guide — What it does: bbport co-op: the part of shadPS4's file table that the network library uses.
// How it fits: Called by CLI/launcher/build entry points; coordinates with atomic, memory.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport co-op: the part of shadPS4's file table that the network library uses.
// The runtime keeps game files in its own table (runtime_file.c); this one only holds
// sockets, epolls and resolvers, which the game addresses through sceNet* calls only.
#pragma once
#include <atomic>
#include <memory>
#include <mutex>
#include <string>
#include <utility>
#include <vector>
#include "common/types.h"

namespace Libraries::Net {
struct Socket;
struct Epoll;
struct Resolver;
} // namespace Libraries::Net

namespace Core::FileSys {

enum class FileType { Regular, Directory, Device, Socket, Epoll, Resolver, Equeue };

struct File {
    std::atomic_bool is_opened{};
    std::atomic<FileType> type{FileType::Regular};
    std::string m_guest_name;
    std::mutex m_mutex;
    std::shared_ptr<Libraries::Net::Socket> socket;     // only valid for type == Socket
    std::shared_ptr<Libraries::Net::Epoll> epoll;       // only valid for type == Epoll
    std::shared_ptr<Libraries::Net::Resolver> resolver; // only valid for type == Resolver
};

class HandleTable {
public:
    // Ids 0-2 stay unused, as stdin/stdout/stderr do on the console.
    HandleTable() : m_files(3) {}

    // Publish a pre-populated File into the table under m_mutex so concurrent
    // readers never observe a half-initialized descriptor.
    int CreateHandle(std::shared_ptr<File> file) {
        if (!file) {
            file = std::make_shared<File>();
        }
        std::scoped_lock lock{m_mutex};
        for (size_t index = 3; index < m_files.size(); ++index) {
            if (!m_files[index]) {
                m_files[index] = std::move(file);
                return int(index);
            }
        }
        m_files.push_back(std::move(file));
        return int(m_files.size() - 1);
    }
    int CreateHandle() {
        return CreateHandle(std::make_shared<File>());
    }
    void DeleteHandle(int d) {
        std::shared_ptr<File> removed;
        {
            std::scoped_lock lock{m_mutex};
            if (d >= 3 && size_t(d) < m_files.size()) {
                removed = std::move(m_files[d]);
            }
        }
    }
    std::shared_ptr<File> GetFile(int d) {
        std::scoped_lock lock{m_mutex};
        return d >= 0 && size_t(d) < m_files.size() ? m_files[d] : nullptr;
    }
    std::shared_ptr<File> GetSocket(int d) { return Typed(d, FileType::Socket); }
    std::shared_ptr<File> GetEpoll(int d) { return Typed(d, FileType::Epoll); }
    std::shared_ptr<File> GetResolver(int d) { return Typed(d, FileType::Resolver); }

private:
    std::shared_ptr<File> Typed(int d, FileType type) {
        auto file = GetFile(d);
        return file && file->type == type ? std::move(file) : nullptr;
    }

    std::vector<std::shared_ptr<File>> m_files;
    std::mutex m_mutex;
};

} // namespace Core::FileSys
