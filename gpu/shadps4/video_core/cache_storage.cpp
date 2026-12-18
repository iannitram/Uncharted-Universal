// SPDX-FileCopyrightText: Copyright 2025-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/elf_info.h"
#include "common/io_file.h"
#include "common/polyfill_thread.h"
#include "common/thread.h"
#include "bbport_nan_guard.h"

#include "video_core/cache_storage.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_pipeline_cache.h"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <future>
#include <mutex>
#include <queue>
#include <string>
#include <thread>
#include <type_traits>

namespace {

std::mutex submit_mutex{};
std::atomic<u32> num_requests{};
std::condition_variable_any request_cv{};
std::queue<std::packaged_task<void()>> req_queue{};

std::string device_tag{};

std::string DeviceSuffix() {
    return device_tag.empty() ? std::string{} : "-" + device_tag;
}

/// A cache from before the per-GPU names cannot be told from a mixed one (it belongs to whichever
/// GPU wrote last, and the loader only compares the shader profile), and a build that reads it
/// would rebuild it anyway: it is removed, on a thread of its own (it can hold tens of thousands
/// of files).
void RemoveUntaggedCache(const std::filesystem::path& untagged, const std::filesystem::path& tagged) {
    if (device_tag.empty() || untagged == tagged) {
        return;
    }
    std::error_code ec;
    if (!std::filesystem::exists(untagged, ec)) {
        return;
    }
    LOG_INFO(Render, "Removing the shader cache {} from before per-GPU caches", untagged.string());
    std::thread{[untagged] {
        std::error_code error;
        std::filesystem::remove_all(untagged, error);
    }}.detach();
}

} // namespace

namespace Storage {

void ProcessIO(const std::stop_token& stoken) {
    Common::SetCurrentThreadName("shadPS4:PipelineCacheIO");

    for (;;) {
        std::packaged_task<void()> request{};
        {
            std::unique_lock lk{submit_mutex};
            Common::CondvarWait(request_cv, lk, stoken, [&] { return !req_queue.empty(); });
            if (req_queue.empty()) {
                // Stop was requested and all queued writes have been drained.
                break;
            }
            request = std::move(req_queue.front());
            req_queue.pop();
        }

        if (request.valid()) {
            request();
            request.get_future().wait();
        }

        num_requests.fetch_sub(1, std::memory_order_release);
    }
}

constexpr std::string GetBlobFileExtension(BlobType type) {
    switch (type) {
    case BlobType::ShaderMeta: {
        return "meta";
    }
    case BlobType::ShaderBinary: {
        return "spv";
    }
    case BlobType::PipelineKey: {
        return "key";
    }
    case BlobType::ShaderProfile: {
        return "bin";
    }
    default:
        UNREACHABLE();
    }
}

void DataBase::SetDeviceTag(std::string tag) {
    device_tag = std::move(tag);
}

const std::string& DataBase::DeviceTag() const {
    return device_tag;
}

void DataBase::Open() {
    if (IsOpened()) {
        return;
    }

    const auto& game_info = Common::ElfInfo::Instance();

    using namespace Common::FS;
    const auto base_name = std::string{game_info.GameSerial()} + BbNanGuard::ShaderCacheSuffix();
    cache_path = GetUserPath(PathType::CacheDir) / (base_name + DeviceSuffix());
    RemoveUntaggedCache(GetUserPath(PathType::CacheDir) / base_name, cache_path);
    std::error_code ec;
    const bool dir_exists = std::filesystem::exists(cache_path, ec);
    if (ec) {
        LOG_ERROR(Render, "Failed to inspect cache directory {}: {}", cache_path.string(),
                  ec.message());
        return;
    }
    if (!dir_exists) {
        std::filesystem::create_directories(cache_path, ec);
        if (ec) {
            LOG_ERROR(Render, "Failed to create cache directory {}: {}", cache_path.string(),
                      ec.message());
            return;
        }
    }
    directory = cache_path;

    io_worker = std::jthread{ProcessIO};
    opened.store(true, std::memory_order_release);
}

void DataBase::Close() {
    if (!opened.exchange(false, std::memory_order_acq_rel)) {
        return;
    }

    if (io_worker.joinable()) {
        io_worker.request_stop();
        io_worker.join();
    }

    LOG_INFO(Render, "Cache dumped");
}

template <typename T>
bool DataBase::Save(BlobType type, const std::string& name, std::vector<T>&& data) {
    static_assert(std::is_trivially_copyable_v<T>, "Blob element type must be trivially copyable");
    if (!IsOpened()) {
        return false;
    }

    auto request = std::packaged_task<void()>{
        [type, path_ = cache_path / name, v = std::move(data)]() {
            auto path{path_};
            path.replace_extension(GetBlobFileExtension(type));
            // bbport: write beside and rename into place so an interrupted write never leaves a
            // truncated blob that the next start would load.
            using namespace Common::FS;
            auto temp{path};
            temp += ".tmp";
            bool write_ok = false;
            {
                const auto file = IOFile{temp, FileAccessMode::Create};
                write_ok = file.IsOpen() && file.Write(v) == v.size();
            }
            if (!write_ok) {
                LOG_ERROR(Render, "Failed to write temporary cache blob {}", temp.string());
                std::error_code rm_error;
                std::filesystem::remove(temp, rm_error);
                return;
            }
            std::error_code rename_error;
            std::filesystem::rename(temp, path, rename_error);
            if (rename_error) {
                LOG_ERROR(Render, "Failed to rename cache blob {} to {}: {}", temp.string(),
                          path.string(), rename_error.message());
                std::error_code rm_error;
                std::filesystem::remove(temp, rm_error);
            }
        }};

    {
        std::scoped_lock lk{submit_mutex};
        req_queue.emplace(std::move(request));
        num_requests.fetch_add(1, std::memory_order_release);
    }
    request_cv.notify_one();
    return true;
}

template <typename T>
void DataBase::Load(BlobType type, const std::string& name, std::vector<T>& data) {
    static_assert(std::is_trivially_copyable_v<T>, "Blob element type must be trivially copyable");
    if (!IsOpened()) {
        return;
    }

    using namespace Common::FS;
    data.clear();
    auto path = cache_path / name;
    path.replace_extension(GetBlobFileExtension(type));
    const auto file = IOFile{path, FileAccessMode::Read};
    if (!file.IsOpen()) {
        return;
    }
    const u64 byte_size = file.GetSize();
    if (byte_size % sizeof(T) != 0) {
        LOG_WARNING(Render, "Cache blob {} has misaligned size {} (not divisible by {})",
                    path.string(), byte_size, sizeof(T));
        return;
    }
    data.resize(static_cast<size_t>(byte_size / sizeof(T)));
    if (file.Read(data) != data.size()) {
        LOG_WARNING(Render, "Short read on cache blob {} (expected {} elements)", path.string(),
                    data.size());
        data.clear();
    }
}

template bool DataBase::Save<u8>(BlobType, const std::string&, std::vector<u8>&&);
template bool DataBase::Save<u32>(BlobType, const std::string&, std::vector<u32>&&);
template void DataBase::Load<u8>(BlobType, const std::string&, std::vector<u8>&);
template void DataBase::Load<u32>(BlobType, const std::string&, std::vector<u32>&);

std::vector<std::string> DataBase::ListBlobNames(BlobType type) {
    std::vector<std::string> names;
    if (!IsOpened()) {
        return names;
    }
    const auto ext = "." + GetBlobFileExtension(type);
    std::error_code ec;
    auto it = std::filesystem::directory_iterator{cache_path, ec};
    if (ec) {
        LOG_ERROR(Render, "Failed to list cache directory {}: {}", cache_path.string(),
                  ec.message());
        return names;
    }
    for (const auto end = std::filesystem::directory_iterator{}; it != end;) {
        const auto& entry = *it;
        if (entry.path().extension().string() == ext) {
            names.push_back(entry.path().stem().string());
        }
        it.increment(ec);
        if (ec) {
            LOG_ERROR(Render, "Failed while listing cache directory {}: {}", cache_path.string(),
                      ec.message());
            break;
        }
    }
    return names;
}

void DataBase::Flush(u32 max_ms) {
    const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(max_ms);
    while (IsOpened() && num_requests.load(std::memory_order_acquire) != 0 &&
           std::chrono::steady_clock::now() < end) {
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
}

void DataBase::Clear() {
    if (!IsOpened()) {
        return;
    }
    std::error_code ec;
    u64 removed = 0;
    auto it = std::filesystem::directory_iterator{cache_path, ec};
    if (ec) {
        LOG_ERROR(Render, "Failed to clear cache directory {}: {}", cache_path.string(),
                  ec.message());
        return;
    }
    for (const auto end = std::filesystem::directory_iterator{}; it != end;) {
        const auto& entry = *it;
        if (entry.is_regular_file(ec) && std::filesystem::remove(entry.path(), ec)) {
            ++removed;
        }
        ec.clear();
        it.increment(ec);
        if (ec) {
            LOG_ERROR(Render, "Failed while clearing cache directory {}: {}", cache_path.string(),
                      ec.message());
            break;
        }
    }
    LOG_WARNING(Render, "Pipeline cache cleared ({} files): it is rebuilt for this build", removed);
}

} // namespace Storage
