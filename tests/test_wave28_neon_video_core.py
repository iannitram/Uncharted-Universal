# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 28 Neon video_core cleanup (#993, #991, #990, #988).
# How it fits: Run by Python unittest alongside tests/test_check_no_game_data.py.
# What to read next: gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp, vk_image_readback.h, vk_address_range.h, vk_vertex_input.h.
"""Regression tests for Wave 28 Neon video_core cleanup (#993, #991, #990, #988)."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHADPS4_DIR = ROOT / "gpu" / "shadps4"
VC_DIR = SHADPS4_DIR / "video_core"
VK_DIR = VC_DIR / "renderer_vulkan"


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


class Issue993PipelineCacheDedupTests(unittest.TestCase):
    """Issue #993: deduplicate graphics/compute pipeline creation, claim locking, and refusal logic."""

    def test_shared_helpers_and_try_emplace_everywhere(self):
        hdr = (VK_DIR / "vk_pipeline_cache.h").read_text(encoding="utf-8")
        cpp = (VK_DIR / "vk_pipeline_cache.cpp").read_text(encoding="utf-8")

        self.assertIn("CreateAndRegisterGraphicsPipeline(", hdr)
        self.assertIn("CreateAndRegisterComputePipeline(", hdr)

        gfx_helper = _extract_function_body(
            cpp, "const GraphicsPipeline* PipelineCache::CreateAndRegisterGraphicsPipeline("
        )
        cmp_helper = _extract_function_body(
            cpp, "const ComputePipeline* PipelineCache::CreateAndRegisterComputePipeline("
        )
        self.assertIn("graphics_pipelines.try_emplace(", gfx_helper)
        self.assertIn("refused_graphics_pipelines.insert(", gfx_helper)
        self.assertIn("compute_pipelines.try_emplace(", cmp_helper)
        self.assertIn("refused_compute_pipelines.insert(", cmp_helper)

        ensure_worker = _extract_function_body(
            cpp, "void PipelineCache::EnsureWorkerPipeline(PipelineSelection& worker_sel)"
        )
        get_gfx = _extract_function_body(
            cpp, "const GraphicsPipeline* PipelineCache::GetGraphicsPipeline("
        )
        get_cmp = _extract_function_body(
            cpp, "const ComputePipeline* PipelineCache::GetComputePipeline("
        )
        prep_cmp = _extract_function_body(
            cpp, "void PipelineCache::PrepareComputePipeline(PipelineSelection& worker_sel)"
        )

        self.assertIn("CreateAndRegisterGraphicsPipeline(", ensure_worker)
        self.assertNotIn("graphics_pipelines.emplace(", ensure_worker)
        self.assertIn("CreateAndRegisterGraphicsPipeline(", get_gfx)
        self.assertIn("CreateAndRegisterComputePipeline(", get_cmp)
        self.assertIn("CreateAndRegisterComputePipeline(", prep_cmp)

        # Single construction site each in vk_pipeline_cache.cpp.
        self.assertEqual(cpp.count("std::make_unique<GraphicsPipeline>("), 1)
        self.assertEqual(cpp.count("std::make_unique<ComputePipeline>("), 1)
        self.assertEqual(cpp.count("refused_graphics_pipelines.insert("), 1)
        self.assertEqual(cpp.count("refused_compute_pipelines.insert("), 1)


class Issue991ImageReadbackDedupTests(unittest.TestCase):
    """Issue #991: consolidate SaveImage and Presenter::DumpRaw into Vulkan::ReadbackImageToHost."""

    def test_readback_helper_declaration_guard_and_callers(self):
        hdr = (VK_DIR / "vk_image_readback.h").read_text(encoding="utf-8")
        capture_cpp = (VK_DIR / "vk_frame_capture.cpp").read_text(encoding="utf-8")
        presenter_cpp = (VK_DIR / "vk_presenter.cpp").read_text(encoding="utf-8")

        self.assertIn("bool ReadbackImageToHost(", hdr)

        helper = _extract_function_body(capture_cpp, "bool ReadbackImageToHost(")
        self.assertIn("if (size == 0 || width == 0 || height == 0 || !on_complete)", helper)
        self.assertIn("vmaCreateBuffer(", helper)
        self.assertIn("copyImageToBuffer(", helper)
        self.assertIn("pipelineBarrier2(", helper)
        self.assertIn("vmaInvalidateAllocation(", helper)
        self.assertIn("vmaDestroyBuffer(", helper)

        save_image = _extract_function_body(capture_cpp, "bool SaveImage(")
        self.assertIn("ReadbackImageToHost(", save_image)
        self.assertNotIn("vmaCreateBuffer(", save_image)

        dump_raw = _extract_function_body(presenter_cpp, "static void DumpRaw(")
        self.assertIn('#include "video_core/renderer_vulkan/vk_image_readback.h"', presenter_cpp)
        self.assertIn("ReadbackImageToHost(", dump_raw)
        self.assertNotIn("vmaCreateBuffer(", dump_raw)


class Issue990VertexInputAndRangeHelpersTests(unittest.TestCase):
    """Issue #990: share vertex input descriptor builder and address range helpers."""

    def test_shared_headers_reused_across_three_callers(self):
        addr_h = (VK_DIR / "vk_address_range.h").read_text(encoding="utf-8")
        vtx_h = (VK_DIR / "vk_vertex_input.h").read_text(encoding="utf-8")
        draw_prep_h = (VK_DIR / "vk_draw_prep.h").read_text(encoding="utf-8")
        draw_prep_cpp = (VK_DIR / "vk_draw_prep.cpp").read_text(encoding="utf-8")
        gfx_cpp = (VK_DIR / "vk_graphics_pipeline.cpp").read_text(encoding="utf-8")
        tail_inc = (VK_DIR / "vk_rasterizer_tail.inc").read_text(encoding="utf-8")

        self.assertIn("struct AddressRange", addr_h)
        self.assertIn("void MergeAddressRanges(", addr_h)
        self.assertIn("FindAddressRangeIndex(", addr_h)
        self.assertIn("bool BuildVertexInputDescriptors(", vtx_h)

        self.assertIn("using Range = AddressRange;", draw_prep_h)

        prep_fn = _extract_function_body(draw_prep_cpp, "void PrepareVertexInputs(")
        self.assertIn("BuildVertexInputDescriptors<", prep_fn)
        self.assertIn("MergeAddressRanges(", prep_fn)
        self.assertIn("FindAddressRangeIndex(", prep_fn)

        get_vtx_fn = _extract_function_body(gfx_cpp, "void GraphicsPipeline::GetVertexInputs(")
        self.assertIn("BuildVertexInputDescriptors<", get_vtx_fn)

        bind_vb_fn = _extract_function_body(tail_inc, "void Rasterizer::ResolveVertexBuffers(")
        self.assertIn("MergeAddressRanges(", bind_vb_fn)

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_vk_address_range_cpp20_strict(self):
        code = r"""
#include <cassert>
#include <vector>
#include "video_core/renderer_vulkan/vk_address_range.h"

using Vulkan::AddressRange;
using Vulkan::FindAddressRangeIndex;
using Vulkan::MergeAddressRanges;

int main() {
    // 1. Empty input clears existing output.
    {
        std::vector<AddressRange> in;
        std::vector<AddressRange> out{{1, 2}};
        MergeAddressRanges(in, out);
        assert(out.empty());
    }

    // 2. Unsorted, overlapping, touching, and disjoint intervals.
    {
        std::vector<AddressRange> in{
            {0x4000, 0x5000},
            {0x1000, 0x2000},
            {0x1800, 0x2400}, // overlaps [0x1000, 0x2000)
            {0x2400, 0x3000}, // touches [0x1000, 0x2400)
            {0x1200, 0x1300}, // contained inside [0x1000, 0x3000)
        };
        std::vector<AddressRange> merged;
        MergeAddressRanges(in, merged);
        assert(merged.size() == 2);
        assert((merged[0] == AddressRange{0x1000, 0x3000}));
        assert(merged[0].Size() == 0x2000);
        assert((merged[1] == AddressRange{0x4000, 0x5000}));
        assert(merged[1].Size() == 0x1000);

        assert(FindAddressRangeIndex(merged, 0x1000) == 0);
        assert(FindAddressRangeIndex(merged, 0x2fff) == 0);
        assert(FindAddressRangeIndex(merged, 0x3000) == merged.size());
        assert(FindAddressRangeIndex(merged, 0x4000) == 1);
        assert(FindAddressRangeIndex(merged, 0x5000) == merged.size());
    }

    // 3. Single range.
    {
        std::vector<AddressRange> in{{0x800, 0x900}};
        std::vector<AddressRange> merged;
        MergeAddressRanges(in, merged);
        assert(merged.size() == 1);
        assert((merged[0] == AddressRange{0x800, 0x900}));
    }

    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "test_address_range.cpp"
            exe = tmp_path / "test_address_range"
            src.write_text(code, encoding="utf-8")
            subprocess.run(
                [
                    "g++",
                    "-std=c++20",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    f"-I{SHADPS4_DIR}",
                    str(src),
                    "-o",
                    str(exe),
                ],
                check=True,
            )
            subprocess.run([str(exe)], check=True)


class Issue988DeadCodeAndStaleCommentsTests(unittest.TestCase):
    """Issue #988: remove dead ComputePipeline sharp fetch, unused preloading, Poll(), dup break, stale comments."""

    def test_dead_code_and_unused_params_removed(self):
        comp_h = (VK_DIR / "vk_compute_pipeline.h").read_text(encoding="utf-8")
        comp_cpp = (VK_DIR / "vk_compute_pipeline.cpp").read_text(encoding="utf-8")
        gfx_h = (VK_DIR / "vk_graphics_pipeline.h").read_text(encoding="utf-8")
        gfx_cpp = (VK_DIR / "vk_graphics_pipeline.cpp").read_text(encoding="utf-8")
        cap_h = (VK_DIR / "vk_frame_capture.h").read_text(encoding="utf-8")
        cap_cpp = (VK_DIR / "vk_frame_capture.cpp").read_text(encoding="utf-8")
        rast_cpp = (VK_DIR / "vk_rasterizer.cpp").read_text(encoding="utf-8")
        l2vk_cpp = (VK_DIR / "liverpool_to_vk.cpp").read_text(encoding="utf-8")

        self.assertNotIn("buffer.GetSharp(*info)", comp_cpp)
        self.assertNotIn("preloading", comp_h)
        self.assertNotIn("preloading", comp_cpp)
        self.assertIn("void BuildDescSetLayout();", gfx_h)
        self.assertIn("void GraphicsPipeline::BuildDescSetLayout()", gfx_cpp)
        self.assertNotIn("Poll()", cap_h)
        self.assertNotIn("FrameCapture::Poll", cap_cpp)
        self.assertNotIn("FrameCapture::Poll", rast_cpp)
        self.assertIsNone(re.search(r"break;\s*\n\s*break;", l2vk_cpp))

    def test_no_stale_run_py_references_in_video_core(self):
        for path in VC_DIR.rglob("*"):
            if path.is_file() and path.suffix in {".h", ".cpp", ".inc", ".comp"}:
                text = path.read_text(encoding="utf-8", errors="ignore")
                self.assertNotIn("run.py", text, msg=f"Stale run.py reference in {path.relative_to(ROOT)}")

        cap_h = (VK_DIR / "vk_frame_capture.h").read_text(encoding="utf-8")
        self.assertNotIn("Bloodborne", cap_h)
        tex_cpp = (VC_DIR / "texture_cache" / "texture_cache.cpp").read_text(encoding="utf-8")
        self.assertNotIn("(from the Bloodborne port)", tex_cpp)


if __name__ == "__main__":
    unittest.main()
