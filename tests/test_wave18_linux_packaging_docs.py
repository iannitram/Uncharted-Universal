# Teaching guide — What it does: Wave 18 regression checks for Linux packaging RPATHs (#803) and docs accuracy (#730, #731, #732).
# How it fits: Called by python3 -m unittest; coordinates with paths.
# What to read next: packaging/linux/package.sh, docs/DEPTH_ADAPTIVE_TAA.md, docs/PKG.md, docs/parallel_gpu.md.
"""Regression checks for Wave 18 Neon Builder fixes:
- #730: docs/DEPTH_ADAPTIVE_TAA.md and docs/ru/DEPTH_ADAPTIVE_TAA.md toggle masks and CLI examples.
- #731: docs/PKG.md header endianness (big-endian) and crates/core/src/pkg.rs test references.
- #732: docs/parallel_gpu.md 64-bit toggle masks (1ull << 32..35) matching bbport_toggles.h.
- #803: Linux packaging RPATH/RUNPATH propagation and GPU-linked bin/uncharted-run verification.
"""
from paths import ROOT
import unittest


class DepthAdaptiveTaaDocsTests(unittest.TestCase):
    DOCS = (
        ROOT / 'docs' / 'DEPTH_ADAPTIVE_TAA.md',
        ROOT / 'docs' / 'ru' / 'DEPTH_ADAPTIVE_TAA.md',
    )

    def test_toggle_map_matches_camera_motion_and_upscaler_sources(self):
        cam = (ROOT / 'gpu' / 'shadps4' / 'video_core' / 'renderer_vulkan' / 'vk_camera_motion.cpp').read_text(encoding='utf-8')
        upscaler = (ROOT / 'gpu' / 'shadps4' / 'video_core' / 'renderer_vulkan' / 'vk_temporal_upscaler.cpp').read_text(encoding='utf-8')
        for bit in ('1u << 20', '1u << 21', '1u << 22', '1u << 23'):
            self.assertIn(bit, cam)
        self.assertIn('1u << 24', upscaler)

        for doc in self.DOCS:
            text = doc.read_text(encoding='utf-8')
            self.assertIn('0 = blended motion', text, doc)
            self.assertIn('(1<<20) = raw depth', text, doc)
            self.assertIn('(1<<21) = view-space z', text, doc)
            self.assertIn('(1<<22) = reprojection', text, doc)
            self.assertIn('(1<<23) = difference', text, doc)
            self.assertIn('(1<<24) = upscaler A/B off', text, doc)

    def test_deleted_run_sh_replaced_with_uncharted_universal_play(self):
        for doc in self.DOCS:
            text = doc.read_text(encoding='utf-8')
            self.assertNotIn('bash run.sh', text, doc)
            self.assertIn('uncharted-universal play', text, doc)


class PkgDocsTests(unittest.TestCase):
    def test_pkg_header_is_big_endian_and_references_rust_unit_tests(self):
        pkg_rs = (ROOT / 'crates' / 'core' / 'src' / 'pkg.rs').read_text(encoding='utf-8')
        self.assertIn('u32::from_be_bytes', pkg_rs)
        self.assertIn('#[cfg(test)]', pkg_rs)

        doc = (ROOT / 'docs' / 'PKG.md').read_text(encoding='utf-8')
        self.assertIn('Header (big-endian, `0x1000` bytes):', doc)
        self.assertNotIn('Header (little-endian', doc)
        self.assertNotIn('tests/test_pkg.py', doc)
        self.assertIn('crates/core/src/pkg.rs', doc)


class ParallelGpuDocsTests(unittest.TestCase):
    def test_64_bit_toggle_masks_match_bbport_toggles_header(self):
        header = (ROOT / 'gpu' / 'shim' / 'bbport_toggles.h').read_text(encoding='utf-8')
        self.assertIn('RecordPrefetch = 1ull << 32', header)
        self.assertIn('TextureViewMemo = 1ull << 33', header)
        self.assertIn('TextureBindHelper = 1ull << 34', header)
        self.assertIn('EarlyDrawInputs = 1ull << 35', header)

        doc = (ROOT / 'docs' / 'parallel_gpu.md').read_text(encoding='utf-8')
        for mask in ('1ull << 32', '1ull << 33', '1ull << 34', '1ull << 35'):
            self.assertIn(mask, doc)
        for stale in ('1 << 20', '1 << 21', '1 << 22', '1 << 23'):
            self.assertNotIn(stale, doc)


class LinuxPackagingRpathTests(unittest.TestCase):
    def test_build_sh_embeds_origin_lib_rpath_for_bb_probe(self):
        text = (ROOT / 'build.sh').read_text(encoding='utf-8')
        self.assertIn("-Wl,-rpath,'$ORIGIN/gpu:$ORIGIN/lib:$ORIGIN'", text)

    def test_gpu_cmake_sets_unconditional_origin_lib_rpath_on_linux(self):
        text = (ROOT / 'gpu' / 'CMakeLists.txt').read_text(encoding='utf-8')
        self.assertIn('"-Wl,-rpath,\\$ORIGIN/../lib:\\$ORIGIN"', text)
        self.assertIn('BUILD_RPATH "\\$ORIGIN/../lib;\\$ORIGIN"', text)
        self.assertIn('INSTALL_RPATH "\\$ORIGIN/../lib;\\$ORIGIN"', text)

    def test_ffmpeg_build_embeds_origin_rpath(self):
        text = (ROOT / 'packaging' / 'linux' / 'build_ffmpeg.sh').read_text(encoding='utf-8')
        self.assertIn("--extra-ldflags='-Wl,-rpath,$ORIGIN'", text)

    def test_package_sh_verifies_gpu_linked_runner_and_normalizes_rpaths(self):
        text = (ROOT / 'packaging' / 'linux' / 'package.sh').read_text(encoding='utf-8')
        self.assertIn('uncharted_run_dyn=$(readelf -d "$dest/bin/uncharted-run")', text)
        self.assertIn('''grep -Eq '\(NEEDED\).*\[libbbgpu\.so\]' <<<"$uncharted_run_dyn"''', text)
        self.assertIn("patchelf --set-rpath '$ORIGIN/gpu:$ORIGIN/lib:$ORIGIN'", text)
        self.assertIn("patchelf --set-rpath '$ORIGIN/../lib:$ORIGIN' \"$dest/bin/gpu/libbbgpu.so\"", text)
        self.assertIn('[[ -f $lib && ! -L $lib ]] || continue', text)
        self.assertIn('readelf -h "$lib" >/dev/null 2>&1 || continue', text)
        self.assertIn("patchelf --set-rpath '$ORIGIN' \"$lib\"", text)


if __name__ == '__main__':
    unittest.main()
