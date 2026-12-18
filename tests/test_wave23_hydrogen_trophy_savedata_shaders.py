# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 23 Hydrogen fixes (#960, #962, #975).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies trophy/savedata single-source contracts, dead C reproducer removal, and consolidated host_shaders CMake rules.
# What to read next: crates/core/src/trophies.rs, crates/runtime/src/trophy.rs, crates/core/src/saves.rs, crates/runtime/src/savedata/store.rs, docs/review-2026-10-24/README.md, and gpu/CMakeLists.txt.
"""Wave 23 Hydrogen regression tests (#960, #962, #975)."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestIssue960TrophyAndSavedataContracts(unittest.TestCase):
    """#960: runtime::trophy and runtime::savedata reuse uncharted_core contracts."""

    def setUp(self):
        self.core_trophies = (ROOT / "crates" / "core" / "src" / "trophies.rs").read_text()
        self.runtime_trophy = (ROOT / "crates" / "runtime" / "src" / "trophy.rs").read_text()
        self.core_saves = (ROOT / "crates" / "core" / "src" / "saves.rs").read_text()
        self.runtime_store = (
            ROOT / "crates" / "runtime" / "src" / "savedata" / "store.rs"
        ).read_text()

    def test_core_exposes_parse_cache_and_parse_unlocks_with_format_check(self):
        self.assertIn("pub fn parse_cache(text: &str) -> Option<TrophySet>", self.core_trophies)
        self.assertIn("pub fn parse_unlocks(text: &str) -> BTreeMap<u32, u64>", self.core_trophies)
        self.assertIn('"format" if part.get(1) != Some(&expected_format.as_str()) => return None', self.core_trophies)
        self.assertRegex(
            self.core_trophies,
            r"pub fn read_cache\([^)]*\) -> Option<TrophySet> \{[^}]*parse_cache\(&text\)",
        )
        self.assertRegex(
            self.core_trophies,
            re.compile(r"pub fn read_unlocks\([^)]*\) -> BTreeMap<u32, u64> \{.*?parse_unlocks\(", re.DOTALL),
        )

    def test_runtime_trophy_delegates_to_core_and_has_no_duplicate_parsers(self):
        self.assertIn("use uncharted_core::trophies as core_trophies;", self.runtime_trophy)
        self.assertIn("core_trophies::parse_cache(", self.runtime_trophy)
        self.assertIn("core_trophies::parse_unlocks(", self.runtime_trophy)
        self.assertIn("core_trophies::unlock_log(", self.runtime_trophy)
        self.assertIn("core_trophies::CACHE_FILE", self.runtime_trophy)

        # Duplicated parser/unescape helpers must be removed from runtime::trophy.
        self.assertNotIn("fn unescape(", self.runtime_trophy)
        self.assertNotIn("fn scan_int(", self.runtime_trophy)
        self.assertNotIn("fn atoi(", self.runtime_trophy)
        self.assertNotIn("fn lines(", self.runtime_trophy)
        self.assertNotIn('b"npcommid"', self.runtime_trophy)
        self.assertNotIn('b"trophy"', self.runtime_trophy)

        # Unit test covering format-version rejection exists in runtime::trophy.
        self.assertIn("fn a_cache_with_mismatched_format_version_is_rejected()", self.runtime_trophy)

    def test_savedata_param_layout_shared_from_core_saves(self):
        for symbol in (
            "pub const PARAM_FILE: &str",
            "pub const PARAM_SIZE: usize = 1328;",
            "pub const PARAM_TITLE: (usize, usize) = (0, 128);",
            "pub const PARAM_SUBTITLE: (usize, usize) = (128, 128);",
            "pub const PARAM_DETAIL: (usize, usize) = (256, 1024);",
            "pub const PARAM_USER_PARAM: usize = 1280;",
            "pub const PARAM_MTIME: usize = 1288;",
            "pub fn param_text(",
        ):
            self.assertIn(symbol, self.core_saves)

        self.assertIn("uncharted_core::saves::PARAM_SIZE", self.runtime_store)
        self.assertIn("param_text(&self.0, field)", self.runtime_store)
        self.assertNotIn("const PARAM_SIZE: usize = 1328;", self.runtime_store)
        self.assertNotIn("const TITLE: (usize, usize) = (0, 128);", self.runtime_store)
        self.assertNotIn("const DETAIL: (usize, usize) = (256, 1024);", self.runtime_store)


class TestIssue962DeadSavedataReproducerRemoved(unittest.TestCase):
    """#962: broken dead C reproducer removed and review README marked historical."""

    def test_reproduce_savedata_c_deleted(self):
        reproducer = ROOT / "docs" / "review-2026-10-24" / "reproduce_savedata.c"
        self.assertFalse(reproducer.exists(), "dead C reproducer must be deleted")

    def test_review_readme_marked_historical_and_points_to_rust_tests(self):
        readme = (ROOT / "docs" / "review-2026-10-24" / "README.md").read_text()
        self.assertIn("historical snapshot", readme.lower())
        self.assertIn("crates/runtime/src/savedata.rs", readme)
        self.assertNotIn("reproduce_savedata.c", readme)
        self.assertNotIn("gcc -std=c11", readme)


class TestIssue975HostShadersCmakeConsolidated(unittest.TestCase):
    """#975: single host_shaders definition in gpu/CMakeLists.txt with depfile tracking."""

    def test_unused_host_shaders_cmakelists_removed(self):
        unused = (
            ROOT / "gpu" / "shadps4" / "video_core" / "host_shaders" / "CMakeLists.txt"
        )
        self.assertFalse(unused.exists(), "unused host_shaders/CMakeLists.txt must be deleted")

    def test_gpu_cmakelists_add_host_shader_tracks_depfile_and_script(self):
        cmake = (ROOT / "gpu" / "CMakeLists.txt").read_text()
        m = re.search(
            r"function\(add_host_shader FILENAME SHADER_NAME\)(.*?)endfunction\(\)",
            cmake,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "add_host_shader function must exist in gpu/CMakeLists.txt")
        body = m.group(1)

        self.assertIn("set(DEPFILE ${OUT}.d)", body)
        self.assertIn("--depfile ${DEPFILE}", body)
        self.assertIn("DEPFILE ${DEPFILE}", body)
        self.assertIn("BYPRODUCTS ${DEPFILE}", body)
        self.assertRegex(
            body,
            r"DEPENDS\s+[^\n]*\$\{GLSLANG_COMPILER\}[^\n]*\$\{SHADER_SRC\}/\$\{FILENAME\}",
        )
        self.assertIn("${SHADER_SRC}/AddShaderHeaderInclude.cmake", body)
        # Ensure AddShaderHeaderInclude.cmake appears in DEPENDS as well as COMMAND -P.
        depends_match = re.search(r"DEPENDS\s+(.*?)\n\s*(?:DEPFILE|BYPRODUCTS|COMMENT|VERBATIM)", body, re.DOTALL)
        self.assertIsNotNone(depends_match)
        self.assertIn("${SHADER_SRC}/AddShaderHeaderInclude.cmake", depends_match.group(1))


if __name__ == "__main__":
    unittest.main()
