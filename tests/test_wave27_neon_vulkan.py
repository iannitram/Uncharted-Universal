# Teaching guide — What it does: Verifies Wave 27 Neon Vulkan tech-debt cleanup (#997, #996, #995, #989).
# How it fits: Run by Python unittest alongside tests/test_check_no_game_data.py.
# What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.h, vk_vram.h, vk_vram_image.h, vk_upscaler_common.h.
"""Regression tests for Wave 27 Neon Vulkan cleanup (#997, #996, #995, #989)."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHADPS4_DIR = ROOT / "gpu" / "shadps4"
VK_DIR = SHADPS4_DIR / "video_core" / "renderer_vulkan"
TEX_DIR = SHADPS4_DIR / "video_core" / "texture_cache"
COMMON_DIR = SHADPS4_DIR / "common"


def _extract_function_body(src: str, signature: str) -> str:
    start = src.index(signature)
    brace = src.index("{", start)
    depth = 0
    for i in range(brace, len(src)):
        ch = src[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start : i + 1]
    raise AssertionError(f"Unbalanced braces for {signature}")


class Issue997ScalarCopyEnvAndRangeTests(unittest.TestCase):
    """Issue #997: centralize BB_SCALAR_COPY* env parsing and reuse RaycasterCopyRange."""

    def test_scalar_copy_env_centralized_and_note_copy64_reuses_helper(self):
        hle_h = (VK_DIR / "vk_shader_hle.h").read_text(encoding="utf-8")
        hle_cpp = (VK_DIR / "vk_shader_hle.cpp").read_text(encoding="utf-8")
        rast_cpp = (VK_DIR / "vk_rasterizer.cpp").read_text(encoding="utf-8")

        self.assertIn("struct ScalarCopyConfig", hle_h)
        self.assertIn("ParseScalarCopyConfig(", hle_h)
        self.assertIn("ScalarCopySwitches()", hle_h)
        self.assertIn("RaycasterCopyLeavesGuestMemory(unsigned long long size, const ScalarCopyConfig& cfg)", hle_h)

        # No duplicated BB_SCALAR_COPY* getenv calls in vk_shader_hle.cpp.
        self.assertNotIn('std::getenv("BB_SCALAR_COPY', hle_cpp)
        self.assertGreaterEqual(hle_cpp.count("ScalarCopySwitches()"), 2)

        # Rasterizer::NoteCopy64Readback reuses RaycasterCopyRange instead of duplicating sharp math.
        body = _extract_function_body(rast_cpp, "bool Rasterizer::NoteCopy64Readback(const Shader::Info& stage)")
        self.assertIn("RaycasterCopyRange(stage, CsRegs())", body)
        self.assertNotIn("stage.buffers[1].GetSharp(stage)", body)
        self.assertNotIn("CsRegs().dim_x", body)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_scalar_copy_config_and_predicate_cpp20(self):
        code = r"""
#include <cassert>
#include <string>
#include <unordered_map>
#include "video_core/renderer_vulkan/vk_shader_hle.h"

using namespace Vulkan;

static ScalarCopyConfig ParseMap(const std::unordered_map<std::string, std::string>& env) {
    return ParseScalarCopyConfig([&](const char* name) -> const char* {
        auto it = env.find(name);
        return it == env.end() ? nullptr : it->second.c_str();
    });
}

int main() {
    // Defaults: both=true, sync_all=false, small_sync=false, sync_64=0, defer=false.
    const auto def = ParseMap({});
    assert(def.both && !def.sync_all && !def.small_sync && def.sync_64 == 0 && !def.defer);
    assert(RaycasterCopyLeavesGuestMemory(4096, def));
    assert(RaycasterCopyLeavesGuestMemory(1ull << 20, def));

    // BB_SCALAR_COPY_BOTH=0 -> GPU only, leaves guest memory alone.
    const auto gpu_only = ParseMap({{"BB_SCALAR_COPY_BOTH", "0"}, {"BB_SCALAR_COPY64_SYNC", "1"}});
    assert(!gpu_only.both && gpu_only.sync_64 == 1);
    assert(RaycasterCopyLeavesGuestMemory(4096, gpu_only));

    // BB_SCALAR_COPY_SMALL_SYNC=1 -> forces guest sync for < 1 MiB, still GPU-only for >= 1 MiB.
    const auto small_sync = ParseMap({{"BB_SCALAR_COPY_SMALL_SYNC", "1"}});
    assert(small_sync.small_sync);
    assert(!RaycasterCopyLeavesGuestMemory(4096, small_sync));
    assert(RaycasterCopyLeavesGuestMemory(1ull << 20, small_sync));

    // BB_SCALAR_COPY64_SYNC=1 -> writes guest memory; =2 without DEFER -> writes guest memory;
    // =2 with DEFER=1 (U2 profile) -> deferred to landing thread, leaves guest memory alone.
    const auto s1 = ParseMap({{"BB_SCALAR_COPY64_SYNC", "1"}});
    assert(s1.sync_64 == 1 && !RaycasterCopyLeavesGuestMemory(4096, s1));

    const auto s2_nodefer = ParseMap({{"BB_SCALAR_COPY64_SYNC", "2"}});
    assert(s2_nodefer.sync_64 == 2 && !s2_nodefer.defer);
    assert(!RaycasterCopyLeavesGuestMemory(4096, s2_nodefer));

    const auto s2_defer = ParseMap({{"BB_SCALAR_COPY64_SYNC", "2"}, {"BB_SCALAR_COPY64_DEFER", "1"}});
    assert(s2_defer.sync_64 == 2 && s2_defer.defer);
    assert(RaycasterCopyLeavesGuestMemory(4096, s2_defer));

    // BB_SCALAR_COPY_SYNC=1 overrides sync_64/defer.
    const auto sync_all = ParseMap({{"BB_SCALAR_COPY_SYNC", "1"}, {"BB_SCALAR_COPY64_SYNC", "2"},
                                    {"BB_SCALAR_COPY64_DEFER", "1"}});
    assert(sync_all.sync_all && !RaycasterCopyLeavesGuestMemory(4096, sync_all));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "test_scalar_copy.cpp"
            exe = Path(tmp) / "test_scalar_copy"
            src.write_text(code, encoding="utf-8")
            subprocess.run(
                ["g++", "-std=c++20", "-Wall", "-Wextra", f"-I{SHADPS4_DIR}", str(src), "-o", str(exe)],
                check=True,
            )
            subprocess.run([str(exe)], check=True)


class Issue996FilterDrawAndBindStateDedupTests(unittest.TestCase):
    """Issue #996: deduplicate FilterDraw vs FilterDrawPasses and 6 BindStateCache blocks."""

    def test_filter_draw_predicates_shared(self):
        rast_cpp = (VK_DIR / "vk_rasterizer.cpp").read_text(encoding="utf-8")

        self.assertIn("enum class DrawFilterAction", rast_cpp)
        self.assertIn("DrawFilterDecision ClassifyDrawFilter(const AmdGpu::Regs& regs)", rast_cpp)

        filter_draw = _extract_function_body(rast_cpp, "bool Rasterizer::FilterDraw()")
        filter_passes = _extract_function_body(rast_cpp, "bool Rasterizer::FilterDrawPasses() const")

        self.assertIn("ClassifyDrawFilter(Regs())", filter_draw)
        self.assertIn("ClassifyDrawFilter(Regs())", filter_passes)
        # Depth/stencil override copy predicates appear only once (in ClassifyDrawFilter).
        self.assertEqual(rast_cpp.count("force_z_dirty"), 1)
        self.assertEqual(rast_cpp.count("force_stencil_dirty"), 1)

    def test_bind_state_cache_blocks_deduplicated(self):
        rast_cpp = (VK_DIR / "vk_rasterizer.cpp").read_text(encoding="utf-8")
        tail_inc = (VK_DIR / "vk_rasterizer_tail.inc").read_text(encoding="utf-8")
        combined = rast_cpp + "\n" + tail_inc

        self.assertIn("BindState* ActiveBindState(Scheduler& scheduler)", rast_cpp)
        self.assertIn("bool ShouldBindPipeline(Scheduler& scheduler,", rast_cpp)

        # Toggle check + Invalidate() centralized in ActiveBindState (single occurrence).
        self.assertEqual(combined.count("BbToggle::Disabled2(BbToggle::BindStateCache)"), 1)
        # All 6 call sites use ShouldBindPipeline (4) or ActiveBindState (2) + 1 internal call.
        self.assertEqual(combined.count("ShouldBindPipeline(scheduler,"), 4)
        self.assertEqual(tail_inc.count("ActiveBindState(scheduler)"), 2)


class Issue995VramImageAllocFallbackTests(unittest.TestCase):
    """Issue #995: shared Vulkan::Vram image allocation/reclaim/fallback helper."""

    def test_presenter_and_unique_image_use_shared_helper(self):
        vram_h = (VK_DIR / "vk_vram.h").read_text(encoding="utf-8")
        vram_img_h = (VK_DIR / "vk_vram_image.h").read_text(encoding="utf-8")
        presenter_cpp = (VK_DIR / "vk_presenter.cpp").read_text(encoding="utf-8")
        image_cpp = (TEX_DIR / "image.cpp").read_text(encoding="utf-8")

        self.assertIn("AllocateImageWithFallback(", vram_h)
        self.assertIn("CreateImageWithFallback(", vram_img_h)
        self.assertIn("namespace Vulkan::Vram", vram_img_h)

        recreate_frame = _extract_function_body(
            presenter_cpp, "void Presenter::RecreateFrame(Frame* frame, u32 width, u32 height)"
        )
        self.assertIn("Vram::CreateImageWithFallback(", recreate_frame)
        self.assertNotIn("vmaCreateImage(", recreate_frame)

        unique_create = _extract_function_body(
            image_cpp, "void UniqueImage::Create(const vk::ImageCreateInfo& image_ci)"
        )
        self.assertIn("Vulkan::Vram::CreateImageWithFallback(", unique_create)
        self.assertNotIn("vmaCreateImage(", unique_create)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_vram_fallback_state_machine_and_existing_test_cpp20(self):
        code = r"""
#include <cassert>
#include <vector>
#include "video_core/renderer_vulkan/vk_vram.h"

using namespace Vulkan::Vram;

namespace {
struct ReclaimMock {
    int calls = 0;
    bool succeed_on_aggressive = false;
    bool allow_after_reclaim = true;
    static bool Callback(void* ctx, u64, bool aggressive) {
        auto* self = static_cast<ReclaimMock*>(ctx);
        ++self->calls;
        if (!self->succeed_on_aggressive || aggressive) {
            return true;
        }
        return false;
    }
};
} // namespace

int main() {
    // 1. Direct success path.
    failed_allocs = 0;
    recovered_allocs = 0;
    urgent = false;
    int estimate_calls = 0;
    auto path = AllocateImageWithFallback(
        ImageAllocPolicy{},
        [](bool within_budget, bool prefer_host) { return within_budget && !prefer_host; },
        [&]() -> u64 { ++estimate_calls; return 4096; });
    assert(path == ImageAllocPath::Direct);
    assert(failed_allocs == 0 && recovered_allocs == 0 && !urgent && estimate_calls == 0);

    // 2. Presenter-style relaxed-budget fallback.
    path = AllocateImageWithFallback(
        ImageAllocPolicy{},
        [](bool within_budget, bool prefer_host) { return !within_budget && !prefer_host; },
        []() -> u64 { return 0; });
    assert(path == ImageAllocPath::RelaxedBudget);
    assert(failed_allocs == 1 && recovered_allocs == 1 && urgent);

    // 3. Presenter-style host-memory fallback.
    path = AllocateImageWithFallback(
        ImageAllocPolicy{},
        [](bool within_budget, bool prefer_host) { return !within_budget && prefer_host; },
        []() -> u64 { return 0; });
    assert(path == ImageAllocPath::HostFallback);
    assert(failed_allocs == 2 && recovered_allocs == 1);

    // 4. UniqueImage-style reclaim recovery on aggressive pass.
    ReclaimMock mock{.calls = 0, .succeed_on_aggressive = true};
    SetReclaim(&ReclaimMock::Callback, &mock);
    int attempts = 0;
    estimate_calls = 0;
    const ImageAllocPolicy tex_policy{
        .check_test_budget = true,
        .try_reclaim = true,
        .honor_legacy_and_strict = true,
    };
    path = AllocateImageWithFallback(
        tex_policy,
        [&](bool within_budget, bool prefer_host) {
            ++attempts;
            return within_budget && !prefer_host && attempts == 2;
        },
        [&]() -> u64 { ++estimate_calls; return 8ull << 20; });
    ClearReclaim(&mock);
    assert(path == ImageAllocPath::Reclaimed);
    assert(mock.calls == 2); // non-aggressive returned false, aggressive returned true
    assert(estimate_calls == 1); // queried lazily once
    assert(failed_allocs == 3 && recovered_allocs == 2);

    // 5. Total failure returns Failed.
    path = AllocateImageWithFallback(
        ImageAllocPolicy{},
        [](bool, bool) { return false; },
        []() -> u64 { return 0; });
    assert(path == ImageAllocPath::Failed);
    assert(failed_allocs == 4);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            # Verify existing tests/test_vram_fallback.cpp still builds and passes untouched.
            existing_exe = Path(tmp) / "test_vram_fallback"
            shim_dir = ROOT / "gpu" / "shim"
            subprocess.run(
                [
                    "g++", "-std=c++20", "-Wall", "-Wextra",
                    f"-I{SHADPS4_DIR}",
                    f"-I{shim_dir}",
                    str(ROOT / "tests" / "test_vram_fallback.cpp"),
                    "-o", str(existing_exe),
                ],
                check=True,
            )
            subprocess.run([str(existing_exe)], check=True)

            # Verify our new AllocateImageWithFallback state machine.
            src = Path(tmp) / "test_vram_alloc.cpp"
            exe = Path(tmp) / "test_vram_alloc"
            src.write_text(code, encoding="utf-8")
            subprocess.run(
                [
                    "g++", "-std=c++20", "-Wall", "-Wextra",
                    f"-I{SHADPS4_DIR}",
                    f"-I{shim_dir}",
                    str(src),
                    "-o", str(exe),
                ],
                check=True,
            )
            subprocess.run([str(exe)], check=True)


class Issue989UpscalerPathAndDescriptorTests(unittest.TestCase):
    """Issue #989: shared ExecutableDirectory() and factored Resource->backend image helpers."""

    def test_executable_directory_centralized_in_path_util(self):
        path_h = (COMMON_DIR / "path_util.h").read_text(encoding="utf-8")
        path_cpp = (COMMON_DIR / "path_util.cpp").read_text(encoding="utf-8")

        self.assertIn("ExecutableDirectory();", path_h)
        self.assertIn("std::filesystem::path ExecutableDirectory()", path_cpp)
        self.assertIn("std::wstring path(32768, L'\\0')", path_cpp)
        self.assertIn("GetModuleFileNameW", path_cpp)
        self.assertIn("/proc/self/exe", path_cpp)

        for fname in ("vk_dlss.cpp", "vk_xess.cpp", "vk_fsr4.cpp"):
            src = (VK_DIR / fname).read_text(encoding="utf-8")
            self.assertIn('#include "common/path_util.h"', src, msg=fname)
            self.assertIn("Common::FS::ExecutableDirectory()", src, msg=fname)
            self.assertIsNone(
                re.search(r"std::filesystem::path\s+ExecutableDirectory\s*\(", src),
                msg=f"{fname} still defines local ExecutableDirectory()",
            )
            self.assertNotIn("GetModuleFileNameW", src, msg=fname)

    def test_resource_to_backend_image_lambdas_factored(self):
        upscaler_h = (VK_DIR / "vk_upscaler_common.h").read_text(encoding="utf-8")
        dlss_cpp = (VK_DIR / "vk_dlss.cpp").read_text(encoding="utf-8")
        xess_cpp = (VK_DIR / "vk_xess.cpp").read_text(encoding="utf-8")

        self.assertIn("UpscalerSubresourceRange(", upscaler_h)
        self.assertIn("enum class BackendImageOrder", upscaler_h)
        self.assertIn("ToBackendImage(", upscaler_h)

        self.assertIn('#include "video_core/renderer_vulkan/vk_upscaler_common.h"', dlss_cpp)
        self.assertIn("ToBackendImage<BbDlssImage>(", dlss_cpp)
        self.assertNotIn("const auto image = [](const Resource& r)", dlss_cpp)

        self.assertIn('#include "video_core/renderer_vulkan/vk_upscaler_common.h"', xess_cpp)
        self.assertIn("ToBackendImage<XessVkImage, BackendImageOrder::ViewFirst>(", xess_cpp)
        self.assertNotIn("const auto image = [](const Resource& r)", xess_cpp)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_executable_directory_runtime_cpp20(self):
        # Compile common/path_util.cpp with a minimal log stub and verify ExecutableDirectory().
        stub_log = r"""
#pragma once
#define LOG_ERROR(...) do {} while (0)
"""
        main_cpp = r"""
#include <cassert>
#include <filesystem>
#include "common/path_util.h"

int main(int, char** argv) {
#ifdef _WIN32
    const auto expected = std::filesystem::canonical(std::filesystem::path(argv[0]).parent_path());
#else
    const auto expected = std::filesystem::exists("/proc/self/exe")
        ? std::filesystem::canonical(argv[0]).parent_path()
        : std::filesystem::current_path();
#endif
    const auto actual = Common::FS::ExecutableDirectory();
    assert(!actual.empty());
    assert(std::filesystem::equivalent(actual, expected));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "common" / "logging").mkdir(parents=True)
            (tmp_path / "common" / "logging" / "log.h").write_text(stub_log, encoding="utf-8")
            src = tmp_path / "test_exe_dir.cpp"
            exe = tmp_path / "test_exe_dir"
            src.write_text(main_cpp, encoding="utf-8")
            subprocess.run(
                [
                    "g++", "-std=c++20", "-Wall", "-Wextra",
                    f"-I{tmp_path}", f"-I{SHADPS4_DIR}",
                    str(COMMON_DIR / "path_util.cpp"),
                    str(src),
                    "-o", str(exe),
                ],
                check=True,
            )
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
