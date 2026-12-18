# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Save Relay cache refresh (#801) and fsr4cap safety invariants (#817).
# How it fits: Called by unittest test runners; coordinates with packaging/ios/fetch_save_relay.py and tools/fsr4cap/.
# What to read next: tests/test_check_no_game_data.py and packaging/ios/fetch_save_relay.py.
"""Regression tests for Wave 11 Track 3 (#801 Save Relay checkout refresh and #817 fsr4cap safety)."""
import importlib.util
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FETCH_SAVE_RELAY = ROOT / "packaging" / "ios" / "fetch_save_relay.py"
CAPTURE_C = ROOT / "tools" / "fsr4cap" / "capture.c"
FSR4CAP_C = ROOT / "tools" / "fsr4cap" / "fsr4cap.c"
VERIFY_SH = ROOT / "tools" / "fsr4cap" / "verify.sh"


def _load_fetch_save_relay():
    spec = importlib.util.spec_from_file_location("fetch_save_relay", FETCH_SAVE_RELAY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _extract_c_function(source_text, signature_prefix):
    start = source_text.index(signature_prefix)
    brace_start = source_text.index("{", start)
    depth = 0
    for idx in range(brace_start, len(source_text)):
        ch = source_text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source_text[start : idx + 1]
    raise AssertionError(f"Unclosed C function starting with {signature_prefix!r}")


@unittest.skipUnless(shutil.which("git"), "needs git")
class SaveRelayCheckoutRefreshTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.mod = _load_fetch_save_relay()

        # Build a local bare repository with tags v1 and v2.
        self.bare = self.root / "save-relay.git"
        subprocess.run(["git", "init", "--bare", "-q", str(self.bare)], check=True)
        work = self.root / "work"
        subprocess.run(["git", "init", "-q", str(work)], check=True)
        _git(work, "config", "user.name", "Test")
        _git(work, "config", "user.email", "test@example.com")
        _git(work, "remote", "add", "origin", str(self.bare))

        (work / "version.txt").write_text("v1\n")
        _git(work, "add", "version.txt")
        _git(work, "commit", "-q", "-m", "release v1")
        self.v1_commit = _git(work, "rev-parse", "HEAD")
        _git(work, "tag", "v1")

        (work / "version.txt").write_text("v2\n")
        _git(work, "add", "version.txt")
        _git(work, "commit", "-q", "-m", "release v2")
        self.v2_commit = _git(work, "rev-parse", "HEAD")
        _git(work, "tag", "v2")
        _git(work, "push", "-q", "origin", "HEAD", "--tags")

        # Component "source" omits ".git", matching apple/ios/components.lock.json.
        self.source_base = str(self.root / "save-relay")

    def test_stale_cache_updates_from_v1_to_v2(self):
        cache_src = self.root / "cache" / "save-relay-src"
        comp_v1 = {
            "source": self.source_base,
            "version": "v1",
            "source_commit": self.v1_commit,
        }
        head_v1 = self.mod.ensure_source_checkout(comp_v1, cache_src)
        self.assertEqual(head_v1, self.v1_commit)
        self.assertEqual((cache_src / "version.txt").read_text().strip(), "v1")

        # Re-running at v1 is a fast cache hit.
        self.assertEqual(self.mod.ensure_source_checkout(comp_v1, cache_src), self.v1_commit)

        # Updating lockfile to v2 on the same cache directory refreshes to v2.
        comp_v2 = {
            "source": self.source_base,
            "version": "v2",
            "source_commit": self.v2_commit,
        }
        head_v2 = self.mod.ensure_source_checkout(comp_v2, cache_src)
        self.assertEqual(head_v2, self.v2_commit)
        self.assertEqual(_git(cache_src, "rev-parse", "HEAD"), self.v2_commit)
        self.assertEqual((cache_src / "version.txt").read_text().strip(), "v2")

    def test_broken_stale_directory_falls_back_to_reclone(self):
        cache_src = self.root / "cache" / "save-relay-src"
        cache_src.mkdir(parents=True)
        (cache_src / "garbage.txt").write_text("not a git checkout\n")

        comp_v2 = {
            "source": self.source_base,
            "version": "v2",
            "source_commit": self.v2_commit,
        }
        head = self.mod.ensure_source_checkout(comp_v2, cache_src)
        self.assertEqual(head, self.v2_commit)
        self.assertFalse((cache_src / "garbage.txt").exists())
        self.assertEqual((cache_src / "version.txt").read_text().strip(), "v2")

    def test_corrupted_cache_inside_parent_git_repo_does_not_touch_parent(self):
        parent_repo = self.root / "parent-repo"
        subprocess.run(["git", "init", "-q", str(parent_repo)], check=True)
        _git(parent_repo, "config", "user.name", "Test")
        _git(parent_repo, "config", "user.email", "test@example.com")
        _git(parent_repo, "remote", "add", "origin", str(self.bare))

        sentinel = parent_repo / "parent_sentinel.txt"
        sentinel.write_text("parent-untouched\n")
        _git(parent_repo, "add", "parent_sentinel.txt")
        _git(parent_repo, "commit", "-q", "-m", "parent commit")
        parent_head = _git(parent_repo, "rev-parse", "HEAD")

        # Corrupted save-relay-src nested inside the parent git repo (like out/apple-ios/cache).
        cache_src = parent_repo / "out" / "apple-ios" / "cache" / "save-relay-src"
        cache_src.mkdir(parents=True)
        (cache_src / "garbage.txt").write_text("corrupted checkout without .git\n")

        comp_v2 = {
            "source": self.source_base,
            "version": "v2",
            "source_commit": self.v2_commit,
        }
        head = self.mod.ensure_source_checkout(comp_v2, cache_src)
        self.assertEqual(head, self.v2_commit)
        self.assertEqual(_git(cache_src, "rev-parse", "HEAD"), self.v2_commit)
        self.assertEqual((cache_src / "version.txt").read_text().strip(), "v2")
        self.assertFalse((cache_src / "garbage.txt").exists())

        # Parent repository HEAD and working tree must remain completely untouched.
        self.assertEqual(_git(parent_repo, "rev-parse", "HEAD"), parent_head)
        self.assertEqual(sentinel.read_text(), "parent-untouched\n")
        self.assertFalse((parent_repo / "version.txt").exists())
        self.assertEqual(_git(parent_repo, "diff", "--name-only"), "")

    def test_mismatched_commit_still_fails(self):
        cache_src = self.root / "cache" / "save-relay-src"
        comp_bad = {
            "source": self.source_base,
            "version": "v2",
            "source_commit": "0" * 40,
        }
        with self.assertRaises(SystemExit) as ctx:
            self.mod.ensure_source_checkout(comp_bad, cache_src)
        self.assertIn(self.v2_commit, str(ctx.exception))


class Fsr4CapSafetyInvariantsTests(unittest.TestCase):
    def test_capture_c_mapread_dumpbytes_and_install_invariants(self):
        src = CAPTURE_C.read_text()
        self.assertTrue(src.splitlines()[0].endswith("SPDX-License-Identifier: GPL-2.0-only"))

        map_read = _extract_c_function(src, "static const void* MapRead(")
        self.assertNotIn("ID3D12Resource_Unmap", map_read, "MapRead must not unmap before returning pointer")
        self.assertIn("!r || !r->res", map_read)
        self.assertIn("D3D12_RESOURCE_DIMENSION_BUFFER", map_read)
        self.assertIn("offset > r->desc.Width", map_read)
        self.assertIn("size > r->desc.Width - offset", map_read)
        self.assertNotIn("offset + size", map_read)

        dump_bytes = _extract_c_function(src, "static void DumpBytes(")
        self.assertNotIn("offset + size", dump_bytes)
        self.assertIn("size > r->desc.Width - offset", dump_bytes)
        fnv_pos = dump_bytes.index("Fnv(")
        write_pos = dump_bytes.index("WriteFile2(")
        unmap_pos = dump_bytes.index("ID3D12Resource_Unmap(")
        self.assertLess(fnv_pos, unmap_pos, "Fnv must run while resource is still mapped")
        self.assertLess(write_pos, unmap_pos, "WriteFile2 must run while resource is still mapped")

        install = _extract_c_function(src, "void CaptureInstall(")
        self.assertRegex(install, r"if\s*\(\s*trace\s*\)\s*setvbuf\s*\(\s*trace\b")
        self.assertIn("ID3D12Resource_Release(probe)", install)

        # Ensure every setvbuf(trace, ...) is guarded.
        for lineno, line in enumerate(src.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("//"):
                continue
            if "setvbuf(trace" in stripped:
                self.assertIn("if (trace)", stripped, f"capture.c:{lineno} unguarded setvbuf(trace)")

    def test_fsr4cap_c_stderr_path_bounds_and_cleanup_invariants(self):
        src = FSR4CAP_C.read_text()
        self.assertTrue(src.splitlines()[0].endswith("SPDX-License-Identifier: GPL-2.0-only"))

        self.assertNotIn("*stderr = *stdout", src)
        self.assertIn("#include <io.h>", src)
        self.assertRegex(src, r"if\s*\(\s*freopen\s*\(\s*log_path")
        self.assertIn("fflush(stderr)", src)
        self.assertIn("_dup2(_fileno(stdout), _fileno(stderr))", src)

        # No unchecked strrchr(...) + 1 or strcpy into path buffers or hardcoded 64 capacity.
        self.assertNotRegex(src, r"strrchr\([^)]*\)\s*\+\s*1")
        self.assertNotIn("strcpy(", src)
        self.assertNotRegex(src, r"snprintf\([^,]+,\s*64\s*,")

        # Remaining buffer size must be computed for log_path, capture_dir, and path.
        self.assertIn("sizeof(log_path) - (size_t)(", src)
        self.assertIn("sizeof(capture_dir) - (size_t)(", src)
        self.assertIn("sizeof(path) - (size_t)(", src)

        # Readback resource must be unmapped and released cleanly.
        self.assertIn("ID3D12Resource_Unmap(rb, 0, NULL)", src)
        self.assertIn("ID3D12Resource_Release(rb)", src)

    def test_verify_sh_clears_stale_output_and_checks_umu_run(self):
        src = VERIFY_SH.read_text()

        rm_pos = src.index('rm -f "$R/output_$2.raw"')
        umu_pos = src.index('umu-run "$R/fsr4cap.exe"')
        self.assertLess(rm_pos, umu_pos, "verify.sh must delete stale output_$2.raw before running fsr4cap.exe")

        for line in src.splitlines():
            if "umu-run" in line and not line.lstrip().startswith("#"):
                self.assertNotIn("|| true", line, "umu-run must not ignore non-zero exit status")

        self.assertRegex(src, r'\[\s*!\s*-[sf]\s*"\$R/output_\$2\.raw"\s*\]')


if __name__ == "__main__":
    unittest.main()
