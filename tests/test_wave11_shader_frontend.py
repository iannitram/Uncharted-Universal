# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 11 Track 1 shader & frontend fixes (#753, #752, #751, #750).
# How it fits: Discovered by python3 -m unittest discover -s tests; guards upscale_reactive.comp, taa_sharpen.comp, vector_memory.cpp, and vector_alu.cpp.
# What to read next: gpu/shadps4/video_core/host_shaders/upscale_reactive.comp, gpu/shadps4/video_core/host_shaders/taa_sharpen.comp, gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp, and gpu/shadps4/shader_recompiler/frontend/translate/vector_alu.cpp.
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHADER_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "host_shaders"
TRANSLATE_DIR = ROOT / "gpu" / "shadps4" / "shader_recompiler" / "frontend" / "translate"


def extract_function_body(source: str, signature: str) -> str:
    start = source.index(signature)
    brace_start = source.index("{", start)
    depth = 0
    for idx in range(brace_start, len(source)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace_start : idx + 1]
    raise AssertionError(f"Unmatched braces for {signature}")


class TestUpscaleReactiveBounds753(unittest.TestCase):
    def setUp(self):
        self.shader = SHADER_DIR / "upscale_reactive.comp"
        self.src = self.shader.read_text(encoding="utf-8")

    def test_bounds_check_guards_scene_opaque_and_reactive(self):
        main_body = extract_function_body(self.src, "void main()")
        self.assertNotIn(
            "greaterThanEqual(pixel, imageSize(scene))",
            main_body,
            "Bounds check must not check only imageSize(scene)",
        )
        self.assertIn(
            "min(imageSize(scene), min(imageSize(opaque), imageSize(reactive)))",
            main_body,
            "Bounds check must clamp against scene, opaque, and reactive image sizes",
        )
        guard_pos = main_body.index("greaterThanEqual(pixel,")
        first_load = main_body.index("imageLoad(")
        first_store = main_body.index("imageStore(")
        self.assertLess(guard_pos, first_load)
        self.assertLess(guard_pos, first_store)

    def test_shader_compiles_with_glslang(self):
        compiler = shutil.which("glslangValidator") or shutil.which("glslang")
        if not compiler:
            self.skipTest("glslangValidator/glslang not installed")
        with tempfile.TemporaryDirectory() as tmp:
            out_spv = Path(tmp) / "upscale_reactive.spv"
            proc = subprocess.run(
                [compiler, "--target-env", "vulkan1.3", "-V", "-o", str(out_spv), str(self.shader)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"glslang failed:\n{proc.stdout}\n{proc.stderr}")


class TestTaaSharpenNonFiniteSanitization752(unittest.TestCase):
    def setUp(self):
        self.shader = SHADER_DIR / "taa_sharpen.comp"
        self.src = self.shader.read_text(encoding="utf-8")

    def test_load_color_sanitizes_nan_negatives_and_inf(self):
        body = extract_function_body(self.src, "vec3 loadColor(ivec2 p)")
        self.assertIn("isnan(c)", body, "loadColor must explicitly sanitize NaN before max/min")
        self.assertIn("max(c, vec3(0.0))", body, "loadColor must clamp negative values and -Inf to 0.0")
        self.assertIn("isinf(c)", body, "loadColor must explicitly sanitize +Inf")
        self.assertIn("65504.0", body, "loadColor must clamp +Inf and fp16-overflow values to 65504.0")
        self.assertLess(
            body.index("isnan(c)"),
            body.index("max(c, vec3(0.0))"),
            "NaN must be replaced before calling max()",
        )
        self.assertLess(
            body.index("max(c, vec3(0.0))"),
            body.index("isinf(c)"),
            "-Inf must be clamped to 0.0 before mapping remaining +Inf to 65504.0",
        )

    def test_fast_paths_and_rcas_output_use_sanitized_center(self):
        main_body = extract_function_body(self.src, "void main()")
        self.assertIn("vec3 center = loadColor(p);", main_body)
        self.assertRegex(
            main_body,
            r"if\s*\(amount\s*==\s*0\.0\)\s*\{\s*imageStore\(result_img,\s*p,\s*vec4\(center,\s*1\)\);",
        )
        self.assertRegex(
            main_body,
            r"if\s*\(all\(lessThanEqual\(peak-low,\s*vec3\(1e-6\*color_scale\)\)\)\)\s*\{\s*imageStore\(result_img,\s*p,\s*vec4\(center,\s*1\)\);",
        )
        self.assertIn("if (any(isnan(out_rgb)) || any(isinf(out_rgb))) out_rgb = center;", main_body)

    def test_shader_compiles_hdr_and_ldr_with_glslang(self):
        compiler = shutil.which("glslangValidator") or shutil.which("glslang")
        if not compiler:
            self.skipTest("glslangValidator/glslang not installed")
        with tempfile.TemporaryDirectory() as tmp:
            for variant, extra_args in (("hdr", []), ("ldr", ["-DLDR_OUTPUT"])):
                out_spv = Path(tmp) / f"taa_sharpen_{variant}.spv"
                cmd = [
                    compiler,
                    "--target-env",
                    "vulkan1.3",
                    *extra_args,
                    f"-I{SHADER_DIR}",
                    "-V",
                    "-o",
                    str(out_spv),
                    str(self.shader),
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"glslang ({variant}) failed:\n{proc.stdout}\n{proc.stderr}",
                )


class TestImageAtomicSwapInfo751(unittest.TestCase):
    def setUp(self):
        self.src = (TRANSLATE_DIR / "vector_memory.cpp").read_text(encoding="utf-8")

    def test_image_atomic_swap_passes_texture_inst_info(self):
        body = extract_function_body(self.src, "void Translator::IMAGE_ATOMIC(AtomicOp op, const GcnInst& inst)")
        self.assertNotIn(
            "ir.ImageAtomicExchange(handle, body, value, {})",
            body,
            "IMAGE_ATOMIC Swap must not drop TextureInstInfo",
        )
        self.assertIn(
            "return ir.ImageAtomicExchange(handle, body, value, info);",
            body,
            "IMAGE_ATOMIC Swap must forward info (is_array, is_r128)",
        )


class TestVRcpLegacyF32BitCast750(unittest.TestCase):
    def setUp(self):
        self.src = (TRANSLATE_DIR / "vector_alu.cpp").read_text(encoding="utf-8")

    def test_v_rcp_legacy_f32_uses_bitcast_for_sign_bit(self):
        body = extract_function_body(self.src, "void Translator::V_RCP_LEGACY_F32(const GcnInst& inst)")
        self.assertNotIn(
            "ConvertFToU",
            body,
            "V_RCP_LEGACY_F32 must not call ConvertFToU on potentially infinite result",
        )
        self.assertIn(
            "const auto raw_result = ir.BitCast<IR::U32>(result);",
            body,
            "V_RCP_LEGACY_F32 must bitcast result to U32 to inspect the IEEE-754 sign bit",
        )


if __name__ == "__main__":
    unittest.main()
