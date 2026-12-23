"""Unit tests for Wave 4 tools/check_recomp_build_and_cli.py."""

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
        Path(__file__).resolve().parent.parent / "tools" / "check_recomp_build_and_cli.py"
    )
    spec = importlib.util.spec_from_file_location("check_recomp_build_and_cli", tool_path)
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


class Wave43RecompBuildAndCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_auditor()

    def test_remediated_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/recomp/Cargo.toml",
                '[package]\nname = "recomp"\n'
                '[target.\'cfg(not(target_os = "ios"))\'.build-dependencies]\n'
                'cc = "1.0"\n',
            )
            _write(
                root,
                "crates/recomp/build.rs",
                'fn main() {\n'
                '    // cargo:rustc-env=UU_RECOMP_LIB_DIR=/unused/comment\n'
                '    let api = env!("CARGO_PKG_VERSION");\n'
                '    let _ = api;\n'
                '}\n',
            )
            _write(
                root,
                "crates/recomp/src/lib.rs",
                "pub const API_VERSION: u32 = 2;\n",
            )
            _write(
                root,
                "crates/recomp/src/main.rs",
                "fn run(path: &str) {\n"
                "    let img = load_image(path);\n"
                "    let _inputs = recomp_inputs_from_image(&img);\n"
                "}\n",
            )
            _write(
                root,
                ".github/workflows/apple-recomp.yml",
                "jobs:\n"
                "  ios:\n"
                "    steps:\n"
                "      - run: BB_NO_JIT=1 xcrun simctl spawn booted ./test\n",
            )
            _write(
                root,
                "crates/recomp/tests/e2e.rs",
                "fn test_all() {\n"
                '    let _ = "mov rax, fs:0x28";\n'
                "    bbcpu_call();\n"
                "    unsafe { setjmp(); longjmp(); }\n"
                "}\n",
            )

            code, out = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, out)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(
                payload["counts"],
                {"recomp_build": 0, "recomp_cli": 0, "ios_nojit": 0},
            )

    def test_unremediated_repo_flags_all_expected_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/recomp/Cargo.toml",
                '[package]\nname = "recomp"\n'
                "[build-dependencies]\n"
                'cc = "1.0"\n',
            )
            _write(
                root,
                "crates/recomp/build.rs",
                "const EXPECTED_API_VERSION: u32 = 2;\n"
                "fn main() {\n"
                '    println!("cargo:rustc-env=UU_RECOMP_LIB_DIR=/tmp/lib");\n'
                "}\n",
            )
            _write(
                root,
                "crates/recomp/src/lib.rs",
                "pub const API_VERSION: u32 = 2;\n",
            )
            _write(
                root,
                "crates/recomp/src/main.rs",
                'const DEFAULT_GAME_DIR: &str = "/games";\n'
                "fn run(path: &str) {\n"
                "    let _ = load_image(path);\n"
                "    let _ = recomp_inputs(path);\n"
                "}\n",
            )
            _write(
                root,
                "crates/recomp/src/guard.rs",
                "pub fn expand_home(p: &str) -> String { p.to_string() }\n",
            )
            _write(
                root,
                ".github/workflows/apple-recomp.yml",
                "jobs:\n  macos:\n    steps:\n      - run: cargo test\n",
            )
            _write(
                root,
                "crates/recomp/tests/e2e.rs",
                "fn basic() {}\n",
            )

            strict_code, strict_out = _run_cli(
                self.mod, ["--repo-root", str(root), "--json", "--strict"]
            )
            self.assertEqual(strict_code, 1, strict_out)

            non_strict_code, non_strict_out = _run_cli(
                self.mod, ["--repo-root", str(root), "--json"]
            )
            self.assertEqual(non_strict_code, 0, non_strict_out)

            payload = json.loads(strict_out)
            found_ids = {f["id"] for f in payload["findings"]}
            expected_ids = {
                "recomp_unconditional_cc_build_dep",
                "recomp_dead_rustc_env_lib_dir",
                "recomp_duplicated_api_version_const",
                "recomp_hardcoded_default_game_dir",
                "recomp_duplicate_expand_home",
                "recomp_triple_image_parse",
                "workflow_missing_ios_simulator_nojit",
                "recomp_e2e_missing_edge_cases",
            }
            self.assertEqual(found_ids, expected_ids)
            self.assertEqual(payload["total_findings"], len(expected_ids))

    def test_api_version_mismatch_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/recomp/build.rs",
                "const EXPECTED_API_VERSION: u32 = 2;\nfn main() {}\n",
            )
            _write(
                root,
                "crates/recomp/src/lib.rs",
                "pub const API_VERSION: u32 = 3;\n",
            )
            code, out = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 1)
            payload = json.loads(out)
            ids = {f["id"] for f in payload["findings"]}
            self.assertIn("recomp_api_version_mismatch", ids)
            self.assertNotIn("recomp_duplicated_api_version_const", ids)

    def test_empty_repo_invalid_root_and_rust_lexing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, out = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertTrue(len(payload["missing_files"]) > 0)

            bad_code, _ = _run_cli(self.mod, ["--repo-root", str(root / "does-not-exist")])
            self.assertEqual(bad_code, 2)

            # Nested block comments, raw strings, byte-raw strings, char literals & lifetimes
            _write(
                root,
                "crates/recomp/src/main.rs",
                "/* outer /* const DEFAULT_GAME_DIR: &str = \"x\"; */ inner */\n"
                "pub fn helper<'a>(s: &'a str) -> &'a str {\n"
                "    let _c: char = 'x';\n"
                "    let _esc: char = '\\n';\n"
                '    let _r = r#"fn expand_home() {} const DEFAULT_GAME_DIR: &str = "";"#;\n'
                '    let _br = br#"load_image(x); recomp_inputs(x);"#;\n'
                "    let _ = s;\n"
                "    s\n"
                "}\n",
            )
            code2, out2 = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code2, 0, out2)
            self.assertEqual(json.loads(out2)["total_findings"], 0)

    def test_live_repo_smoke_json_schema(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        code, out = _run_cli(self.mod, ["--root", str(repo_root), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        for key in ("findings", "missing_files", "counts", "total_findings"):
            self.assertIn(key, payload)
        self.assertEqual(set(payload["counts"].keys()), {"recomp_build", "recomp_cli", "ios_nojit"})


if __name__ == "__main__":
    unittest.main()
