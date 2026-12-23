# Teaching guide — What it does: Unit tests for check_campaign_gpu_rendering_and_videodec.py covering #144, #129, #128, #63, #64, and #108.
# How it fits: Pure stdlib unittest suite runnable offline against synthetic trees and the live staging root.
# What to read next: tools/check_campaign_gpu_rendering_and_videodec.py.
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_campaign_gpu_rendering_and_videodec as checker  # noqa: E402


def _run_cli(args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = checker.main(args)
    return rc, buf.getvalue()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "crates/core/src/run_env.rs",
        '// #129 U2/U3 DOF matrix: BB_TINY_READBACK and BB_READBACK_SMALL_BUFFERS\npub fn env() {}\n',
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        '{"issues": [{"id": "#144", "gpu": "RX 9070 XT / RX 6600", "related": "#130"}]}\n',
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv.cpp",
        "// #144 RDNA 4 black-weapon material tracking\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// #128 U1 blue texture diagnostic\nvoid ExpandImage() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
        "// #63 U3 missing climbable geometry cache barrier\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "// #64 60 Hz video-freeze decode pts flush drain stall instrumentation\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        '// #108 TAA ghosting sweep; FSR allow-list: "PHOENIX", "STRIX_HALO"\n',
    )


def _build_defective_tree(root: Path) -> None:
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// basic launcher config stub\npub fn env() {}\n",
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        '{"issues": []}\n',
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv.cpp",
        "// generic backend stub\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// generic image handler stub\nvoid UploadBuffer() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
        "// generic vector translator stub\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "// generic decoder stub\nint decode_step() { return 0; }\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        "// generic tuning stub\npub fn tune() {}\n",
    )


class TestWave49CampaignGpuRenderingAndVideodec(unittest.TestCase):
    def test_live_repo_report_mode_exits_zero(self) -> None:
        rc, out = _run_cli(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [144, 129, 128, 63, 64, 108])
        self.assertEqual(len(payload["checks"]), 3)
        self.assertIsInstance(payload["finding_count"], int)

    def test_defective_tree_flags_all_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            rc_report, out_report = _run_cli(["--root", str(root), "--json"])
            self.assertEqual(rc_report, 0)
            payload = json.loads(out_report)
            self.assertGreater(payload["finding_count"], 0)
            by_id = {c["id"]: c for c in payload["checks"]}

            dof_findings = by_id["u2_u3_dof_and_rdna4_weapons_129_144"]["findings"]
            self.assertIn("missing_bb_tiny_readback_wiring_129", dof_findings)
            self.assertIn("missing_dof_second_input_marker_129", dof_findings)
            self.assertIn("missing_rdna4_weapon_entry_in_known_issues_144", dof_findings)
            self.assertIn("missing_130_xref_in_known_issues_144", dof_findings)
            self.assertIn("missing_rdna4_weapon_marker_in_gpu_144", dof_findings)

            tex_findings = by_id["u1_blue_textures_and_u3_geometry_128_63"]["findings"]
            self.assertIn("missing_expand_image_128", tex_findings)
            self.assertIn("missing_u1_blue_texture_marker_128", tex_findings)
            self.assertIn("missing_u3_geometry_marker_63", tex_findings)

            vid_findings = by_id["u3_videodec2_freeze_and_fsr_allowlist_64_108"]["findings"]
            self.assertIn("missing_videodec2_marker_64", vid_findings)
            self.assertIn("missing_videodec2_stall_instrumentation_64", vid_findings)
            self.assertIn("missing_phoenix_fsr_allowlist_108", vid_findings)
            self.assertIn("missing_strix_halo_fsr_allowlist_108", vid_findings)
            self.assertIn("missing_taa_ghosting_sweep_marker_108", vid_findings)

            rc_strict, _ = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_clean_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            rc, out = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertEqual(payload["finding_count"], 0)
            self.assertTrue(payload["ok"])
            for check in payload["checks"]:
                self.assertEqual(check["status"], "pass")


if __name__ == "__main__":
    unittest.main()
