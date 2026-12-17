// SPDX-FileCopyrightText: Copyright 2025-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/elf_info.h"
#include "common/io_file.h"
#include "common/polyfill_thread.h"
#include "common/thread.h"
#include "core/emulator_settings.h"
#include "bbport_nan_guard.h"

#include "video_core/cache_storage.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_pipeline_cache.h"

#include <miniz.h>

#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <functional>
#include <future>
#include <mutex>
#include <queue>
#include <string>
#include <string_view>
#include <thread>

namespace {

enum class ZipMode {
    Closed,
    Reading,
    Writing,
};

std::mutex submit_mutex{};
std::atomic<u32> num_requests{};
std::condition_variable_any request_cv{};
std::queue<std::packaged_task<void()>> req_queue{};

std::mutex zip_mutex{};
mz_zip_archive zip_ar{};
ZipMode zip_mode{ZipMode::Closed};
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
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        const auto base_name = std::string{game_info.GameSerial()} + BbNanGuard::ShaderCacheSuffix();
        cache_path = GetUserPath(PathType::CacheDir) /
                     std::filesystem::path{base_name + DeviceSuffix()}.replace_extension(".zip");
        RemoveUntaggedCache(GetUserPath(PathType::CacheDir) /
                                std::filesystem::path{base_name}.replace_extension(".zip"),
                            cache_path);

        if (const auto parent = cache_path.parent_path(); !parent.empty()) {
            std::error_code ec;
            std::filesystem::create_directories(parent, ec);
            if (ec) {
                LOG_ERROR(Render, "Failed to create cache archive directory {}: {}",
                          parent.string(), ec.message());
                return;
            }
        }

        std::scoped_lock lk{zip_mutex};
        mz_zip_zero_struct(&zip_ar);
        zip_mode = ZipMode::Closed;

        if (mz_zip_reader_init_file(&zip_ar, cache_path.string().c_str(),
                                    MZ_ZIP_FLAG_READ_ALLOW_WRITING) &&
            mz_zip_validate_archive(&zip_ar, 0)) {
            zip_mode = ZipMode::Reading;
        } else {
            LOG_INFO(Render, "Cache archive {} is not found or archive is corrupted",
                     cache_path.string());
            mz_zip_reader_end(&zip_ar);
            mz_zip_zero_struct(&zip_ar);
            if (!mz_zip_writer_init_file(&zip_ar, cache_path.string().c_str(), 0)) {
                LOG_ERROR(Render, "Failed to initialize cache archive {} for writing",
                          cache_path.string());
                return;
            }
            zip_mode = ZipMode::Writing;
        }
    } else {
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
    }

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

    if (EmulatorSettings.IsPipelineCacheArchived()) {
        std::scoped_lock lk{zip_mutex};
        if (zip_mode == ZipMode::Writing) {
            if (!mz_zip_writer_finalize_archive(&zip_ar)) {
                LOG_ERROR(Render, "Failed to finalize cache archive {}", cache_path.string());
            }
            mz_zip_writer_end(&zip_ar);
        } else if (zip_mode == ZipMode::Reading) {
            mz_zip_reader_end(&zip_ar);
        }
        mz_zip_zero_struct(&zip_ar);
        zip_mode = ZipMode::Closed;
    }

    LOG_INFO(Render, "Cache dumped");
}

template <typename T>
bool WriteVector(const BlobType type, std::filesystem::path&& path_, std::vector<T>&& v) {
    auto request = std::packaged_task<void()>{[type, path_ = std::move(path_), v = std::move(v)]() {
        auto path{path_};
        path.replace_extension(GetBlobFileExtension(type));
        if (EmulatorSettings.IsPipelineCacheArchived()) {
            std::scoped_lock lk{zip_mutex};
            if (zip_mode != ZipMode::Writing) {
                LOG_ERROR(Render,
                          "Cannot add {} to cache archive: archive is not open for writing",
                          path.string());
                return;
            }
            if (!mz_zip_writer_add_mem(&zip_ar, path.string().c_str(), v.data(),
                                       v.size() * sizeof(T), MZ_BEST_COMPRESSION)) {
                LOG_ERROR(Render, "Failed to add {} to the archive", path.string());
            }
        } else {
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
void LoadVector(BlobType type, std::filesystem::path& path, std::vector<T>& v) {
    using namespace Common::FS;
    v.clear();
    path.replace_extension(GetBlobFileExtension(type));
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        std::scoped_lock lk{zip_mutex};
        if (zip_mode != ZipMode::Reading) {
            return;
        }
        const int index = mz_zip_reader_locate_file(&zip_ar, path.string().c_str(), nullptr, 0);
        if (index < 0) {
            LOG_WARNING(Render, "File {} is not found in the archive", path.string());
            return;
        }
        mz_zip_archive_file_stat stat{};
        if (!mz_zip_reader_file_stat(&zip_ar, index, &stat)) {
            LOG_WARNING(Render, "Failed to stat {} in the archive", path.string());
            return;
        }
        if (stat.m_uncomp_size % sizeof(T) != 0) {
            LOG_WARNING(Render,
                        "Archived cache blob {} has misaligned size {} (not divisible by {})",
                        path.string(), stat.m_uncomp_size, sizeof(T));
            return;
        }
        v.resize(static_cast<size_t>(stat.m_uncomp_size / sizeof(T)));
        if (!v.empty() &&
            !mz_zip_reader_extract_to_mem(&zip_ar, index, v.data(), stat.m_uncomp_size, 0)) {
            LOG_WARNING(Render, "Failed to extract {} from the archive", path.string());
            v.clear();
        }
    } else {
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
        v.resize(static_cast<size_t>(byte_size / sizeof(T)));
        if (file.Read(v) != v.size()) {
            LOG_WARNING(Render, "Short read on cache blob {} (expected {} elements)", path.string(),
                        v.size());
            v.clear();
        }
    }
}

bool DataBase::Save(BlobType type, const std::string& name, std::vector<u8>&& data) {
    if (!IsOpened()) {
        return false;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return WriteVector(type, std::move(path), std::move(data));
}

bool DataBase::Save(BlobType type, const std::string& name, std::vector<u32>&& data) {
    if (!IsOpened()) {
        return false;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return WriteVector(type, std::move(path), std::move(data));
}

void DataBase::Load(BlobType type, const std::string& name, std::vector<u8>& data) {
    if (!IsOpened()) {
        return;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return LoadVector(type, path, data);
}

void DataBase::Load(BlobType type, const std::string& name, std::vector<u32>& data) {
    if (!IsOpened()) {
        return;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return LoadVector(type, path, data);
}

void DataBase::ForEachBlob(BlobType type, const std::function<void(std::vector<u8>&& data)>& func) {
    if (!IsOpened()) {
        return;
    }

    const auto ext = GetBlobFileExtension(type);
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        mz_uint num_files = 0;
        {
            std::scoped_lock lk{zip_mutex};
            if (zip_mode != ZipMode::Reading) {
                return;
            }
            num_files = mz_zip_reader_get_num_files(&zip_ar);
        }
        for (mz_uint index = 0; index < num_files; ++index) {
            std::vector<u8> data;
            bool extracted = false;
            {
                std::scoped_lock lk{zip_mutex};
                if (zip_mode != ZipMode::Reading) {
                    break;
                }
                std::array<char, MZ_ZIP_MAX_ARCHIVE_FILENAME_SIZE> file_name{};
                mz_zip_reader_get_filename(&zip_ar, index, file_name.data(), file_name.size());
                if (std::string_view{file_name.data()}.ends_with(ext)) {
                    mz_zip_archive_file_stat stat{};
                    if (mz_zip_reader_file_stat(&zip_ar, index, &stat)) {
                        data.resize(static_cast<size_t>(stat.m_uncomp_size));
                        if (data.empty() || mz_zip_reader_extract_to_mem(
                                                &zip_ar, index, data.data(), data.size(), 0)) {
                            extracted = true;
                        } else {
                            LOG_WARNING(Render, "Failed to extract {} from the archive",
                                        file_name.data());
                        }
                    }
                }
            }
            if (extracted) {
                func(std::move(data));
            }
        }
    } else {
        std::error_code ec;
        auto it = std::filesystem::directory_iterator{cache_path, ec};
        if (ec) {
            LOG_ERROR(Render, "Failed to open cache directory {}: {}", cache_path.string(),
                      ec.message());
            return;
        }
        for (const auto end = std::filesystem::directory_iterator{}; it != end;) {
            const auto& file_name = *it;
            if (file_name.path().extension().string().ends_with(ext)) {
                using namespace Common::FS;
                const auto file = IOFile{file_name, FileAccessMode::Read};
                if (file.IsOpen()) {
                    std::vector<u8> data(static_cast<size_t>(file.GetSize()));
                    if (file.Read(data) == data.size()) {
                        func(std::move(data));
                    } else {
                        LOG_WARNING(Render, "Short read on cache blob {}",
                                    file_name.path().string());
                    }
                }
            }
            it.increment(ec);
            if (ec) {
                LOG_ERROR(Render, "Failed while iterating cache directory {}: {}",
                          cache_path.string(), ec.message());
                break;
            }
        }
    }
}

std::vector<std::string> DataBase::ListBlobNames(BlobType type) {
    std::vector<std::string> names;
    if (!IsOpened()) {
        return names;
    }
    const auto ext = "." + GetBlobFileExtension(type);
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        std::scoped_lock lk{zip_mutex};
        if (zip_mode != ZipMode::Reading) {
            return names;
        }
        const mz_uint num_files = mz_zip_reader_get_num_files(&zip_ar);
        for (mz_uint index = 0; index < num_files; ++index) {
            std::array<char, MZ_ZIP_MAX_ARCHIVE_FILENAME_SIZE> file_name{};
            mz_zip_reader_get_filename(&zip_ar, index, file_name.data(), file_name.size());
            const std::string entry{file_name.data()};
            if (entry.ends_with(ext)) {
                names.push_back(entry.substr(0, entry.size() - ext.size()));
            }
        }
        return names;
    }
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
    if (!IsOpened() || EmulatorSettings.IsPipelineCacheArchived()) {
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

void DataBase::FinishPreload() {
    if (!IsOpened() || !EmulatorSettings.IsPipelineCacheArchived()) {
        return;
    }
    std::scoped_lock lk{zip_mutex};
    if (zip_mode == ZipMode::Writing) {
        return;
    }
    if (zip_mode != ZipMode::Reading) {
        LOG_ERROR(Render, "Cannot finish preload for {}: archive is not open for reading",
                  cache_path.string());
        return;
    }
    if (!mz_zip_writer_init_from_reader(&zip_ar, cache_path.string().c_str())) {
        LOG_ERROR(Render, "Failed to switch cache archive {} from reader to writer",
                  cache_path.string());
        mz_zip_reader_end(&zip_ar);
        mz_zip_zero_struct(&zip_ar);
        zip_mode = ZipMode::Closed;
        return;
    }
    zip_mode = ZipMode::Writing;
}

} // namespace Storage
