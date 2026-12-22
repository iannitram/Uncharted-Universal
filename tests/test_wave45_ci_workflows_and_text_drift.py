# Teaching guide — What it does: Verifies tools/check_ci_workflows_and_text_drift.py against the live repo and synthetic defective/clean fixtures.
# How it fits: Runs via unittest or pytest as part of Wave 5 CI workflow, Python placement, Windows gnullvm, and text-drift verification.
# What to read next: tools/check_ci_workflows_and_text_drift.py, docs/ci-workflows-unblock-patch.md, and .github/workflows/check.yml.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools/check_ci_workflows_and_text_drift.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_ci_workflows_and_text_drift", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "on:\n"
        "  push:\n"
        "    paths:\n"
        '      - "apple/**"\n'
        '      - ".github/workflows/apple-ios.yml"\n',
    )
    _write(
        root,
        ".github/workflows/apple-gpu.yml",
        "on:\n"
        "  push:\n"
        "    paths:\n"
        '      - "tests/apple_metal/**"\n',
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "jobs:\n"
        "  lint:\n"
        "    steps:\n"
        "      - name: Enforce no Python runtime files\n"
        '        run: |\n'
        '          py_runtime=$(find . -name "*.py" -not -path "*/.*" -not -path "./tools/*" -not -path "./tests/*" -not -path "./packaging/*" -not -path "./gpu/third_party/*" 2>/dev/null || true)\n'
        "  native-windows:\n"
        "    steps:\n"
        "      - run: pacman -S --needed --noconfirm git patch\n"
        "      - run: cargo test --workspace --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        ".github/workflows/build.yml",
        "jobs:\n"
        "  windows:\n"
        "    steps:\n"
        "      - run: pacman -S --needed --noconfirm mingw-w64-ucrt-x86_64-gcc\n",
    )
    _write(root, "apple/check_games_json.py", "print('ok')\n")
    _write(root, "android/test_wave17_mesa_patch.py", "print('ok')\n")
    _write(root, "foo/bar.py", "print('stray')\n")
    _write(root, "packaging/windows/package.sh", "#!/usr/bin/env bash\ncargo build --release\n")
    _write(root, "packaging/rust_faces.sh", "#!/usr/bin/env bash\ncargo build --release\n")
    _write(
        root,
        "crates/core/src/prepare.rs",
        'pub fn summary() { println!("wrote 11 files alongside install.json"); }\n',
    )
    _write(root, "src/probe.c", 'puts("run prepare.py first");\n')
    _write(
        root,
        "packaging/windows/README-Uncharted.txt",
        "Raw-mouse support requires title update 1.02 or later.\n",
    )


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "on:\n"
        "  push:\n"
        "    paths:\n"
        '      - "apple/**"\n'
        '      - "crates/runtime/**"\n'
        '      - "crates/core/**"\n'
        '      - "Cargo.toml"\n'
        '      - "Cargo.lock"\n',
    )
    _write(
        root,
        ".github/workflows/apple-gpu.yml",
        "on:\n"
        "  push:\n"
        "    paths:\n"
        '      - "apple/**"\n'
        '      - "gpu/**"\n'
        '      - "tests/apple_metal/**"\n',
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "jobs:\n"
        "  lint:\n"
        "    steps:\n"
        "      - name: Enforce no Python runtime files\n"
        "        run: |\n"
        '          py_runtime=$(find . -name "*.py" -not -path "*/.*" -not -path "./tools/*" -not -path "./tests/*" -not -path "./packaging/*" -not -path "./gpu/third_party/*" -not -path "./apple/check_games_json.py" -not -path "./android/test_wave*.py" 2>/dev/null || true)\n'
        "  native-windows:\n"
        "    steps:\n"
        "      - run: pacman -Sy --needed --noconfirm git patch\n"
        "      - run: CARGO_BUILD_JOBS=2 cargo test --workspace --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        ".github/workflows/build.yml",
        "jobs:\n"
        "  windows:\n"
        "    steps:\n"
        "      - run: pacman -Sy --needed --noconfirm mingw-w64-ucrt-x86_64-gcc\n",
    )
    _write(root, "tools/helper.py", "print('ok')\n")
    _write(root, "apple/check_games_json.py", "print('ok')\n")
    _write(root, "android/test_wave17_mesa_patch.py", "print('ok')\n")
    _write(root, "packaging/windows/package.sh", "#!/usr/bin/env bash\nexport CARGO_TARGET_DIR=target/win\n")
    _write(root, "packaging/rust_faces.sh", "#!/usr/bin/env bash\nexport CARGO_TARGET_DIR=target/faces\n")
    _write(
        root,
        "crates/core/src/prepare.rs",
        'pub fn summary(n: usize) { println!("wrote {n} files (see install.json)"); }\n',
    )
    _write(root, "src/probe.c", 'puts("run prepare command first");\n')
    _write(
        root,
        "packaging/windows/README-Uncharted.txt",
        "Raw-mouse support requires base version 01.00.\n",
    )


class CiWorkflowsAndTextDriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.auditor = _load_auditor()

    def test_live_repo_report_schema_and_default_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.auditor.main(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["issues"], ["#695", "#671", "#626", "#628"])
        self.assertIn(report["status"], {"clean", "findings"})
        for key in ("workflow_paths", "python_placement", "windows_ci_guards", "text_drift"):
            self.assertIn(key, report["checks"])
        self.assertIsInstance(report["checks"]["python_placement"]["unexcluded_py_files"], list)
        self.assertEqual(
            report["finding_count"],
            sum(len(c["findings"]) for c in report["checks"].values()),
        )

    def test_defective_fixture_flags_all_four_issue_clusters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.auditor.audit_repo(root)
            self.assertEqual(report["status"], "findings")

            wp = report["checks"]["workflow_paths"]
            self.assertIn("crates/runtime/**", wp["apple_ios_missing"])
            self.assertIn("Cargo.lock", wp["apple_ios_missing"])
            self.assertIn("apple/**", wp["apple_gpu_missing"])
            self.assertIn("gpu/**", wp["apple_gpu_missing"])

            py = report["checks"]["python_placement"]
            self.assertIn("apple/check_games_json.py", py["unexcluded_py_files"])
            self.assertIn("android/test_wave17_mesa_patch.py", py["unexcluded_py_files"])
            self.assertIn("foo/bar.py", py["unexcluded_py_files"])
            self.assertIn("foo/bar.py", py["nonstandard_py_locations"])

            win = report["checks"]["windows_ci_guards"]
            self.assertFalse(win["check_yml_has_cargo_build_jobs"])
            self.assertFalse(win["check_yml_has_pacman_sy"])
            self.assertTrue(win["build_yml_windows_pacman_missing_sy"])
            self.assertEqual(
                sorted(win["scripts_missing_cargo_target_dir"]),
                ["packaging/rust_faces.sh", "packaging/windows/package.sh"],
            )

            td = report["checks"]["text_drift"]
            self.assertTrue(td["prepare_rs_hardcoded_counts"])
            self.assertTrue(td["probe_c_mentions_prepare_py"])
            self.assertTrue(td["windows_readme_raw_mouse_102"])

            buf_default = io.StringIO()
            with contextlib.redirect_stdout(buf_default):
                self.assertEqual(self.auditor.main(["--root", str(root)]), 0)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                self.assertEqual(self.auditor.main(["--root", str(root), "--strict", "--json"]), 1)

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.auditor.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["status"], "clean")
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["checks"]["python_placement"]["unexcluded_py_files"], [])
            # Relocation inventory stays informational and does not fail --strict.
            self.assertIn(
                "apple/check_games_json.py",
                report["checks"]["python_placement"]["nonstandard_py_locations"],
            )


if __name__ == "__main__":
    unittest.main()
