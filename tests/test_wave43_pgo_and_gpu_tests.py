"""Unit tests for Wave 5 tools/check_pgo_and_gpu_tests.py."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any


def _load_auditor() -> Any:
    tool_path = (
        Path(__file__).resolve().parent.parent / "tools" / "check_pgo_and_gpu_tests.py"
    )
    spec = importlib.util.spec_from_file_location("check_pgo_and_gpu_tests", tool_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec from {tool_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def _run_cli(mod: Any, argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = mod.main(argv)
    return code, buf.getvalue()


class Wave43PgoAndGpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_auditor()

    def test_clean_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profdata = root / "pgo" / "merged.profdata"
            profdata.parent.mkdir(parents=True, exist_ok=True)
            profdata.write_bytes(b"PROFDATA1234")

            _write(root, "tools/check_pgo.sh", "#!/usr/bin/env bash\nexit 0\n")
            _write(
                root,
                "gpu/CMakeLists.txt",
                "add_executable(shader-preload-test EXCLUDE_FROM_ALL test.cpp)\n",
            )
            _write(
                root,
                ".github/workflows/build.yml",
                "jobs:\n"
                "  linux:\n"
                "    env:\n"
                "      BB_PGO_MAX_UNMATCHED: 5\n"
                "    steps:\n"
                "      - run: ./tools/check_pgo.sh pgo/merged.profdata\n"
                "      - run: |\n"
                "          tests=(a-test b-test shader-preload-test)\n"
                '          for t in "${tests[@]}"; do ./"$t"; done\n'
                "  windows:\n"
                "    steps:\n"
                "      - run: |\n"
                "          ./a-test.exe\n"
                "          ./b-test.exe\n"
                "          ./shader-preload-test.exe\n",
            )

            code, out = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, out)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertTrue(payload["profdata_present"])
            self.assertEqual(payload["profdata_bytes"], 12)
            self.assertEqual(payload["skipped_slice_targets"], [])
            self.assertEqual(payload["unexecuted_exclude_from_all_targets"], [])
            self.assertEqual(payload["windows_omitted_targets"], [])

    def test_defective_repo_triggers_all_four_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "add_executable(shader-preload-test EXCLUDE_FROM_ALL preload_test.cpp)\n",
            )
            _write(
                root,
                ".github/workflows/build.yml",
                "jobs:\n"
                "  linux:\n"
                "    steps:\n"
                "      - run: ./tools/check_pgo.sh pgo/merged.profdata\n"
                "      - run: |\n"
                "          tests=(a-test b-test tiny-readback-test vram-probation-test)\n"
                '          for t in "${tests[@]:0:2}"; do ./"$t"; done\n'
                "  windows:\n"
                "    steps:\n"
                "      - run: ./a-test.exe\n",
            )

            strict_code, strict_out = _run_cli(
                self.mod, ["--repo-root", str(root), "--json", "--strict"]
            )
            self.assertEqual(strict_code, 1, strict_out)

            non_strict_code, _ = _run_cli(
                self.mod, ["--repo-root", str(root), "--json"]
            )
            self.assertEqual(non_strict_code, 0)

            payload = json.loads(strict_out)
            found_ids = {f["id"] for f in payload["findings"]}
            expected_ids = {
                "ci_missing_pgo_max_unmatched",
                "linux_truncated_gpu_test_slice",
                "exclude_from_all_unexecuted_tests",
                "windows_omitted_gpu_tests",
            }
            self.assertEqual(found_ids, expected_ids)
            self.assertEqual(
                payload["skipped_slice_targets"],
                ["tiny-readback-test", "vram-probation-test"],
            )
            self.assertEqual(
                payload["unexecuted_exclude_from_all_targets"],
                ["shader-preload-test"],
            )
            self.assertIn("b-test", payload["windows_omitted_targets"])

    def test_crlf_and_inline_comments_in_bash_array(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf_path = root / ".github" / "workflows" / "build.yml"
            wf_path.parent.mkdir(parents=True, exist_ok=True)
            content = (
                "jobs:\r\n"
                "  linux:\r\n"
                "    steps:\r\n"
                "      - run: |\r\n"
                "          tests=(\r\n"
                "            a-test # first test )\r\n"
                "            b-test # second test\r\n"
                "            c-test # third test\r\n"
                "          )\r\n"
                '          for t in "${tests[@]:0:1}"; do ./"$t"; done\r\n'
            )
            wf_path.write_bytes(content.encode("utf-8"))

            code, out = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 1, out)
            payload = json.loads(out)
            self.assertEqual(payload["skipped_slice_targets"], ["b-test", "c-test"])

    def test_empty_repo_and_invalid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, out = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertFalse(payload["profdata_present"])
            self.assertIsNone(payload["profdata_bytes"])

            bad_code, _ = _run_cli(self.mod, ["--repo-root", str(root / "missing-dir")])
            self.assertEqual(bad_code, 2)

    def test_live_repo_smoke_json_schema(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        code, out = _run_cli(self.mod, ["--root", str(repo_root), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        for key in (
            "profdata_present",
            "profdata_bytes",
            "skipped_slice_targets",
            "unexecuted_exclude_from_all_targets",
            "windows_omitted_targets",
            "findings",
            "missing_files",
            "counts",
            "total_findings",
        ):
            self.assertIn(key, payload)
        self.assertEqual(set(payload["counts"].keys()), {"pgo_guard", "gpu_tests"})


if __name__ == "__main__":
    unittest.main()
