// Teaching guide — What it does: Minimal standalone stubs for Common::Log / assert_fail_impl referenced by common/serdes.h.
// How it fits: Called by gpu/CMakeLists.txt; coordinates with cassert, cstdlib.
// What to read next: docs/code-map.md and build.sh.
// SPDX-FileCopyrightText: Copyright 2026 Uncharted-Universal contributors
// SPDX-License-Identifier: GPL-2.0-or-later

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "bbport_focus_fix.h"
#include "bbport_nan_guard.h"
#include "bbport_shader_preload.h"

// Minimal standalone stubs for Common::Log / assert_fail_impl referenced by common/serdes.h.
void assert_fail_impl() {
    std::abort();
}
[[noreturn]] void unreachable_impl() {
    std::abort();
}
void assert_fail_debug_msg(const char*) {
    std::abort();
}
namespace Common::Log {
bool ShouldLog(spdlog::level) {
    return false;
}
void Write(std::string_view, spdlog::level, const char*, int, const char*, std::string&&) {}
} // namespace Common::Log

namespace {

void SetEnvVar(const char* name, const char* val) {
#if defined(_WIN32)
    _putenv_s(name, val);
#else
    setenv(name, val, 1);
#endif
}

void UnsetEnvVar(const char* name) {
#if defined(_WIN32)
    _putenv_s(name, "");
#else
    unsetenv(name);
#endif
}

BbShaderPreload::CacheIdentity SampleIdentity() {
    BbShaderPreload::CacheIdentity id{};
    id.meta_version = 9;
    id.binary_version = 16;
    id.pipeline_key_version = 6;
    id.vendor_id = 0x1002;
    id.device_id = 0x1586;
    id.driver_id = 3;
    id.driver_version = 240200;
    id.pipeline_cache_uuid = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16};
    id.feature_flags =
        BbShaderPreload::FeatureFlag::NanGuard | BbShaderPreload::FeatureFlag::EffectLoopClamp;
    id.game_serial = "CUSA02320";
    id.app_ver = "01.02";
    return id;
}

void TestIdentityRoundTripAndMismatch() {
    const auto base = SampleIdentity();
    auto bytes = base.Serialize();
    assert(!bytes.empty());

    BbShaderPreload::CacheIdentity decoded{};
    assert(decoded.Deserialize(bytes));
    assert(decoded == base);

    std::string reason;
    assert(decoded.Matches(base, reason));
    assert(reason.empty());

    auto wrong_rev = base;
    wrong_rev.app_ver = "01.00";
    assert(!wrong_rev.Matches(base, reason));
    assert(!reason.empty());

    auto wrong_driver = base;
    wrong_driver.driver_version += 1;
    assert(!wrong_driver.Matches(base, reason));
    assert(!reason.empty());

    auto wrong_flags = base;
    wrong_flags.feature_flags |= BbShaderPreload::FeatureFlag::SafeShaders;
    assert(!wrong_flags.Matches(base, reason));
    assert(!reason.empty());

    auto wrong_shader_ver = base;
    wrong_shader_ver.binary_version += 1;
    assert(!wrong_shader_ver.Matches(base, reason));
    assert(!reason.empty());
}

void TestCorruptBlobRejection() {
    const auto base = SampleIdentity();
    auto bytes = base.Serialize();

    // Truncated at every possible prefix length must fail cleanly without crashing.
    for (size_t len = 0; len < bytes.size(); ++len) {
        std::vector<u8> truncated(bytes.begin(), bytes.begin() + static_cast<ptrdiff_t>(len));
        BbShaderPreload::CacheIdentity out{};
        assert(!out.Deserialize(std::move(truncated)));
    }

    // Wrong magic must fail.
    auto bad_magic = bytes;
    bad_magic[0] ^= 0xff;
    BbShaderPreload::CacheIdentity out{};
    assert(!out.Deserialize(std::move(bad_magic)));

    // Serialization::Reader::TryRead bounds check on raw archive.
    std::vector<u8> small_buf{0x01, 0x02};
    Serialization::Archive ar{std::move(small_buf)};
    Serialization::Reader reader{ar};
    u64 too_big{};
    assert(!reader.CanRead(sizeof(u64)));
    assert(!reader.TryRead(too_big));
    u16 ok_val{};
    assert(reader.CanRead(sizeof(u16)));
    assert(reader.TryRead(ok_val));
    assert(ar.IsEoS());
}

void TestWarmUpProgressAndCancellation() {
    BbShaderPreload::WarmUpProgress progress;
    assert(progress.GetSnapshot().done);

    progress.Reset(10);
    auto snap = progress.GetSnapshot();
    assert(snap.total_entries == 10);
    assert(snap.completed_entries == 0);
    assert(!snap.cancelled);
    assert(!snap.done);

    progress.warmed_pipelines.fetch_add(3);
    progress.completed_entries.fetch_add(3);
    progress.RequestCancel();
    assert(progress.IsCancelled());

    progress.done.store(true);
    snap = progress.GetSnapshot();
    assert(snap.warmed_pipelines == 3);
    assert(snap.completed_entries == 3);
    assert(snap.cancelled);
    assert(snap.done);
}

void TestPortableIdentityAndPreloadImport() {
    auto hub_id = SampleIdentity();
    hub_id.vendor_id = 0;
    hub_id.device_id = 0;
    hub_id.driver_id = 0;
    hub_id.driver_version = 0;
    hub_id.pipeline_cache_uuid = {};
    assert(hub_id.IsPortable());

    auto client_id = SampleIdentity();
    client_id.vendor_id = 0x10DE;
    client_id.device_id = 0x2208;
    client_id.driver_version = 999999;
    client_id.pipeline_cache_uuid[0] ^= 0xFF;
    assert(!client_id.IsPortable());

    std::string reason;
    assert(hub_id.MatchesPortable(client_id, reason));
    assert(reason.empty());

    auto wrong_ver = client_id;
    wrong_ver.binary_version += 1;
    assert(!hub_id.MatchesPortable(wrong_ver, reason));
    assert(!reason.empty());

    auto wrong_app = client_id;
    wrong_app.app_ver = "01.00";
    assert(!hub_id.MatchesPortable(wrong_app, reason));
    assert(!reason.empty());

    const auto tmp = std::filesystem::temp_directory_path() / "uu_test_portable_preload";
    std::error_code ec;
    std::filesystem::remove_all(tmp, ec);
    std::filesystem::create_directories(tmp, ec);

    auto write_bin = [&](const char* name, const std::vector<u8>& bytes) {
        std::ofstream out(tmp / name, std::ios::binary);
        out.write(reinterpret_cast<const char*>(bytes.data()),
                  static_cast<std::streamsize>(bytes.size()));
    };
    write_bin("identity.bin", hub_id.Serialize());
    write_bin("shader_a.spv", {0x03, 0x02, 0x23, 0x07});
    write_bin("shader_a.meta", {0x01, 0x02, 0x03});
    write_bin("pipe_a.key", {0x04, 0x05});
    write_bin("vulkan_driver.vkc", {0xDE, 0xAD, 0xBE, 0xEF});

    size_t spv = 0, meta = 0, key = 0;
    const size_t count = BbShaderPreload::ImportPortableBlobs(
        tmp, client_id,
        [&](std::string_view ext, const std::string&, std::vector<u8>&&) {
            if (ext == ".spv") {
                ++spv;
            } else if (ext == ".meta") {
                ++meta;
            } else if (ext == ".key") {
                ++key;
            } else {
                assert(false && "unexpected extension imported");
            }
        });
    assert(count == 3);
    assert(spv == 1 && meta == 1 && key == 1);

    // Mismatched app_ver in identity.bin must reject import cleanly.
    std::string skip_reason;
    const size_t rejected = BbShaderPreload::ImportPortableBlobs(
        tmp, wrong_app, [&](std::string_view, const std::string&, std::vector<u8>&&) {},
        &skip_reason);
    assert(rejected == 0);
    assert(!skip_reason.empty());

    std::filesystem::remove_all(tmp, ec);
}

void TestShaderEnvToggleAndPreloadFlagParity() {
    static_assert(BbShaderEnv::ParseBoolToggle("", true));
    static_assert(!BbShaderEnv::ParseBoolToggle("", false));
    static_assert(BbShaderEnv::ParseBoolToggle("  \t\n ", true));
    static_assert(!BbShaderEnv::ParseBoolToggle("0", true));
    static_assert(!BbShaderEnv::ParseBoolToggle(" 0 \n", true));
    static_assert(BbShaderEnv::ParseBoolToggle("00", false));
    static_assert(BbShaderEnv::ParseBoolToggle("1", false));
    static_assert(BbShaderEnv::ParseExactOneToggle("1"));
    static_assert(BbShaderEnv::ParseExactOneToggle(" \t1\r\n "));
    static_assert(!BbShaderEnv::ParseExactOneToggle(""));
    static_assert(!BbShaderEnv::ParseExactOneToggle("0"));
    static_assert(!BbShaderEnv::ParseExactOneToggle("10"));
    static_assert(!BbShaderEnv::ParseExactOneToggle("1_debug"));

    // CurrentFeatureFlags() agrees 1-for-1 with BbShaderEnv::ParseEnvBoolToggle / ParseEnvExactOneToggle
    SetEnvVar(BbShaderEnv::EffectLoopClamp, " 0 ");
    SetEnvVar(BbShaderEnv::LdsBounds, "   ");
    SetEnvVar(BbShaderEnv::ScopeSplitBarrier, "\t0\n");
    SetEnvVar(BbShaderEnv::WaveBufferBarriers, "10");
    const u64 flags_a = BbShaderPreload::CurrentFeatureFlags();
    assert((flags_a & BbShaderPreload::FeatureFlag::EffectLoopClamp) == 0);
    assert((flags_a & BbShaderPreload::FeatureFlag::LdsBounds) != 0);
    assert((flags_a & BbShaderPreload::FeatureFlag::ScopeSplitBarrier) == 0);
    assert((flags_a & BbShaderPreload::FeatureFlag::WaveBufferBarriers) == 0);
    assert(!BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::EffectLoopClamp, true));
    assert(BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::LdsBounds, true));
    assert(!BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::ScopeSplitBarrier, true));
    assert(!BbShaderEnv::ParseEnvExactOneToggle(BbShaderEnv::WaveBufferBarriers));

    SetEnvVar(BbShaderEnv::WaveBufferBarriers, " 1 ");
    const u64 flags_b = BbShaderPreload::CurrentFeatureFlags();
    assert((flags_b & BbShaderPreload::FeatureFlag::WaveBufferBarriers) != 0);
    assert(BbShaderEnv::ParseEnvExactOneToggle(BbShaderEnv::WaveBufferBarriers));

    UnsetEnvVar(BbShaderEnv::EffectLoopClamp);
    UnsetEnvVar(BbShaderEnv::LdsBounds);
    UnsetEnvVar(BbShaderEnv::ScopeSplitBarrier);
    UnsetEnvVar(BbShaderEnv::WaveBufferBarriers);
}

void TestNanGuardAndFocusFixFlagParity() {
    static_assert(BbShaderEnv::ParseNanGuardMode(nullptr) == 1);
    static_assert(BbShaderEnv::ParseNanGuardMode("") == 1);
    static_assert(BbShaderEnv::ParseNanGuardMode(" \t\n ") == 1);
    static_assert(BbShaderEnv::ParseNanGuardMode("0") == 0);
    static_assert(BbShaderEnv::ParseNanGuardMode(" 0 \n") == 0);
    static_assert(BbShaderEnv::ParseNanGuardMode("1") == 1);
    static_assert(BbShaderEnv::ParseNanGuardMode(" 1 ") == 1);
    static_assert(BbShaderEnv::ParseNanGuardMode("2") == 2);
    static_assert(BbShaderEnv::ParseNanGuardMode(" \t2\r\n ") == 2);
    static_assert(BbShaderEnv::ParseNanGuardMode("00") == 1);
    static_assert(BbShaderEnv::ParseNanGuardMode("20") == 1);
    static_assert(BbNanGuard::ParseNanGuardMode("0") == 0);
    static_assert(BbNanGuard::ParseNanGuardMode(" 2 ") == 2);
    static_assert(BbNanGuard::ParseNanGuardMode("20") == 1);

    // BB_NAN_GUARD=0 clears both NanGuard and NanGuardClampInf.
    SetEnvVar(BbShaderEnv::NanGuard, " 0 ");
    u64 flags = BbShaderPreload::CurrentFeatureFlags();
    assert((flags & BbShaderPreload::FeatureFlag::NanGuard) == 0);
    assert((flags & BbShaderPreload::FeatureFlag::NanGuardClampInf) == 0);

    // BB_NAN_GUARD=1 sets NanGuard only.
    SetEnvVar(BbShaderEnv::NanGuard, "1");
    flags = BbShaderPreload::CurrentFeatureFlags();
    assert((flags & BbShaderPreload::FeatureFlag::NanGuard) != 0);
    assert((flags & BbShaderPreload::FeatureFlag::NanGuardClampInf) == 0);

    // BB_NAN_GUARD=2 sets both NanGuard and NanGuardClampInf.
    SetEnvVar(BbShaderEnv::NanGuard, " 2 \n");
    flags = BbShaderPreload::CurrentFeatureFlags();
    assert((flags & BbShaderPreload::FeatureFlag::NanGuard) != 0);
    assert((flags & BbShaderPreload::FeatureFlag::NanGuardClampInf) != 0);

    // Invalid prefixes ("00", "20") fall back to mode 1 (NanGuard only).
    SetEnvVar(BbShaderEnv::NanGuard, "00");
    flags = BbShaderPreload::CurrentFeatureFlags();
    assert((flags & BbShaderPreload::FeatureFlag::NanGuard) != 0);
    assert((flags & BbShaderPreload::FeatureFlag::NanGuardClampInf) == 0);

    SetEnvVar(BbShaderEnv::NanGuard, "20");
    flags = BbShaderPreload::CurrentFeatureFlags();
    assert((flags & BbShaderPreload::FeatureFlag::NanGuard) != 0);
    assert((flags & BbShaderPreload::FeatureFlag::NanGuardClampInf) == 0);

    // BB_FOCUS_FIX toggles FeatureFlag::FocusFix.
    SetEnvVar(BbShaderEnv::FocusFix, " 0 ");
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::FocusFix) == 0);
    SetEnvVar(BbShaderEnv::FocusFix, "1");
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::FocusFix) != 0);
    UnsetEnvVar(BbShaderEnv::FocusFix);
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::FocusFix) != 0);
    assert(BbFocusFix::FocusFixEnabled());
    assert(BbFocusFix::FocusCentreShader(0x9f801363u));
    assert(!BbFocusFix::FocusCentreShader(0x12345678u));

    // BB_INTERP_INT_FIX parity across trimmed/non-zero/empty values.
    SetEnvVar(BbShaderEnv::InterpIntFix, " 1 ");
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::InterpIntFix) != 0);
    SetEnvVar(BbShaderEnv::InterpIntFix, "true");
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::InterpIntFix) != 0);
    SetEnvVar(BbShaderEnv::InterpIntFix, " 0 ");
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::InterpIntFix) == 0);
    SetEnvVar(BbShaderEnv::InterpIntFix, "   ");
    assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::InterpIntFix) == 0);

    UnsetEnvVar(BbShaderEnv::NanGuard);
    UnsetEnvVar(BbShaderEnv::FocusFix);
    UnsetEnvVar(BbShaderEnv::InterpIntFix);
}

} // namespace

int main() {
    TestIdentityRoundTripAndMismatch();
    TestCorruptBlobRejection();
    TestWarmUpProgressAndCancellation();
    TestPortableIdentityAndPreloadImport();
    TestShaderEnvToggleAndPreloadFlagParity();
    TestNanGuardAndFocusFixFlagParity();
    return 0;
}
