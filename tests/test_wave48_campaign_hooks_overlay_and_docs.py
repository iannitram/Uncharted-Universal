# Teaching guide — What it does: Unit tests for tools/check_campaign_hooks_overlay_and_docs.py covering #430, #70, #160/#154/#130, and #833.
# How it fits: Verifies report-mode JSON exit 0 and --strict exit codes (0 on clean fixture, 1 with 4 open gaps on defective fixture).
# What to read next: tools/check_campaign_hooks_overlay_and_docs.py.
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "check_campaign_hooks_overlay_and_docs.py"


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "// #430 Mevlock e8d4a6b tunnel gate live-NPC hold\n"
        "pub fn should_hold_tunnel_gate() -> bool { true }\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "pub fn install_hooks() { /* u2sniper wired */ }\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        'static const char* T(const char* en, const char* ru) { return std::strcmp(std::getenv("BB_LANGUAGE"), "8") == 0 ? ru : en; }\n'
        'ImGui::Checkbox(T("FPS counter in the corner###fps_corner", "Счётчик FPS###fps_corner"), &show_fps);\n'
        'ImGui::BeginCombo(T("Preset###preset", "Пресет###preset"), cur);\n'
        'ImGui::Button(T("Apply and restart the game###apply", "Применить###apply"));\n'
        'ImGui::TextUnformatted(T("Sharpening (RCAS)", "Резкость (RCAS)"));\n'
        'ImGui::Checkbox(T("Live resolution changes###live_res", "Живое разрешение###live_res"), &live);\n',
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        json.dumps(
            [
                {"id": "#160", "title": "U3 Sully vertex explosion"},
                {"id": "#154", "title": "U2 flashlight and torch projection"},
                {"id": "#130", "title": "U-BLACKPIX black pixel mass"},
            ]
        ),
    )
    _write(
        root,
        "docs/README.md",
        "SPEC.md status: pending owner re-approval.\n",
    )
    _write(
        root,
        "docs/BUILDING_LINUX.md",
        "Clone iannitram/Uncharted-Universal and run cargo build.\n",
    )
    _write(
        root,
        "docs/LINUX_BUILD.md",
        "Historical snapshot replaced by crates/runtime.\n",
    )
    _write(
        root,
        "docs/PKG.md",
        "Verified by Rust pkg unit tests.\n",
    )
    _write(
        root,
        "docs/maps/overview.md",
        "Current architecture lives under crates/core and crates/runtime.\n",
    )


def _populate_defective_fixture(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "pub fn install_hooks() {}\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        'ImGui::Checkbox("FPS counter in the corner", &show_fps);\n'
        'ImGui::BeginCombo("Preset", cur);\n'
        'ImGui::Button("Apply and restart the game");\n',
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        json.dumps([]),
    )
    _write(
        root,
        "docs/README.md",
        "See SPEC.md (approved spec).\n",
    )
    _write(
        root,
        "docs/BUILDING_LINUX.md",
        "git clone https://github.com/iannitram/uncharted_pc.git && bash ./build.sh # out/bb-probe\n",
    )
    _write(
        root,
        "docs/LINUX_BUILD.md",
        "cd ~/uncharted_pc && ./run.sh\n",
    )
    _write(
        root,
        "docs/PKG.md",
        "Run pytest tests/test_pkg.py\n",
    )
    _write(
        root,
        "docs/maps/overview.md",
        "Core lives in src/runtime*.c and .github/workflows/sync-upstream.yml\n",
    )


class TestCampaignHooksOverlayAndDocs(unittest.TestCase):
    def test_report_mode_exits_zero_and_valid_schema(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(REPO_ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema_version"], 1)
        ids = {chk["id"] for chk in data["checks"]}
        self.assertEqual(
            ids,
            {
                "u2_monastery_sniper_hook_430",
                "overlay_russian_literals_70",
                "gpu_visual_known_issues_160_154_130",
                "active_docs_pre_universal_drift_833",
            },
        )
        self.assertEqual(data["summary"]["total"], 4)

    def test_clean_synthetic_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 0)
            self.assertEqual(data["summary"]["passed"], 4)

    def test_defective_synthetic_fixture_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 4)
            self.assertEqual(data["summary"]["passed"], 0)


if __name__ == "__main__":
    unittest.main()
