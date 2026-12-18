# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 10 Neon tools & install fixes (#818, #816, #806).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies tools/drive.py, bridge_helper.c, install.sh, AppRun, and bug_report.yml.
# What to read next: tools/drive.py, tools/bridge_helper/bridge_helper.c, and install.sh.
import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_drive_module():
    spec = importlib.util.spec_from_file_location("drive", ROOT / "tools" / "drive.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestDriveAndLegacyCleanup818(unittest.TestCase):
    def test_guest_argv_preserves_argv0_and_all_flags(self):
        drive = load_drive_module()
        self.assertEqual(
            drive.build_guest_argv_lines("u1", "forcefps 120"),
            ["/app0/eboot.bin", "eboot.bin", "forcefps", "120"],
        )
        self.assertEqual(
            drive.build_guest_argv_lines("u2", "--flag"),
            ["/app0/big2-ps4_Shipping.elf", "big2-ps4_Shipping.elf", "--flag"],
        )
        self.assertEqual(
            drive.build_guest_argv_lines("u3", "a b"),
            ["/app0/big3-ps4_Shipping.elf", "big3-ps4_Shipping.elf", "a", "b"],
        )

    def test_wait_for_scene_clears_stale_probe_and_handles_shot_failure(self):
        drive = load_drive_module()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            probe = tmp_path / "_scene.png"
            probe.write_bytes(b"stale-png-bytes")
            calls = []

            def failing_shot(dump, trigger, target):
                calls.append(target.exists())
                return False

            ok = drive.wait_for_scene(
                tmp_path,
                tmp_path / "trigger",
                probe,
                timeout_s=1.0,
                shot_fn=failing_shot,
                sleep_fn=lambda _: None,
                time_fn=lambda: 0.0,
            )
            self.assertFalse(ok)
            self.assertEqual(calls, [False], "stale probe file must be removed before frame_shot")
            self.assertFalse(probe.exists())

    def test_legacy_broken_tools_removed_while_active_tools_remain(self):
        for removed in ("try.py", "missing.py", "restart.sh", "soak.sh", "gpu_capabilities.c"):
            self.assertFalse(
                (ROOT / "tools" / removed).exists(),
                f"dead legacy tool tools/{removed} should be removed",
            )
        for kept in ("drive.py", "import_names.py", "got_import.py"):
            self.assertTrue(
                (ROOT / "tools" / kept).is_file(),
                f"active tool tools/{kept} should remain",
            )


class TestBridgeHelperSafety816(unittest.TestCase):
    def setUp(self):
        self.src = (ROOT / "tools" / "bridge_helper" / "bridge_helper.c").read_text(encoding="utf-8")

    def test_uuid_length_and_hex_validation_present(self):
        self.assertIn("#include <ctype.h>", self.src)
        self.assertIn("strlen(hex) != 2 * VK_UUID_SIZE", self.src)
        self.assertIn("isxdigit((unsigned char)hex[i])", self.src)
        self.assertIn("parse_uuid_hex(argv[3], uuid)", self.src)

    def test_memory_type_loops_bounded_and_checked(self):
        self.assertIn("memory_props.memoryTypeCount < 32 ? memory_props.memoryTypeCount : 32", self.src)
        self.assertGreaterEqual(self.src.count("while (type < max_types &&"), 2)
        self.assertGreaterEqual(self.src.count("if (type >= max_types)"), 2)

    def test_vulkan_calls_check_vkresult(self):
        for fn in (
            "vkEnumeratePhysicalDevices",
            "vkCreateBuffer",
            "vkAllocateMemory",
            "vkBindBufferMemory",
            "vkMapMemory",
        ):
            unassigned = re.findall(rf"^\s+{fn}\(", self.src, flags=re.MULTILINE)
            self.assertEqual(
                unassigned,
                [],
                f"{fn} must assign and check its VkResult",
            )
            self.assertRegex(self.src, rf"r\s*=\s*{fn}\(")


class TestInstallAndReportWiring806(unittest.TestCase):
    def test_install_sh_uses_current_repo_and_report_action(self):
        text = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("repo=iannitram/Uncharted-Universal", text)
        self.assertNotIn("spacepepperoni/uncharted_Linux", text)
        self.assertIn('Exec="$appimage" report', text)

    def test_apprun_routes_report_and_dash_dash_report(self):
        text = (ROOT / "packaging" / "linux" / "AppRun").read_text(encoding="utf-8")
        self.assertIn("--report)", text)
        self.assertIn('exec "$here/uncharted-universal" report "$@"', text)

    def test_bug_report_template_lists_supported_platforms_only(self):
        text = (ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").read_text(encoding="utf-8")
        for platform in (
            "Linux PC",
            "Steam Deck",
            "Windows PC",
            "macOS (Apple silicon)",
            "Android",
        ):
            self.assertIn(platform, text)
        self.assertNotIn("iOS", text)
        self.assertNotIn("iPadOS", text)
        self.assertIn("uncharted-universal report", text)
        self.assertIn("uncharted-app --report", text)


if __name__ == "__main__":
    unittest.main()
