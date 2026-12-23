"""Regression tests for Wave 30 Helium deduplication fixes (#918, #920, #923, #924)."""

from pathlib import Path
import re
import unittest

REPO = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def code_only(rel: str) -> str:
    return "\n".join(
        line for line in read(rel).splitlines() if not line.lstrip().startswith("//")
    )


class Wave30HeliumTests(unittest.TestCase):
    # ---- Issue #918 ----
    def test_918_launcher_input_single_source_of_truth(self) -> None:
        core_input = read("crates/core/src/launcher_input.rs")
        self.assertIn("pub const STICK_THRESHOLD: f32 = 0.6;", core_input)
        self.assertIn("pub enum Nav", core_input)
        self.assertIn("pub enum Input", core_input)
        self.assertIn("pub enum PromptStyle", core_input)
        self.assertIn("pub const fn slint_code(self) -> i32", core_input)
        self.assertIn("pub const fn from_code(code: i32) -> Option<Input>", core_input)
        for token in ('"xbox"', '"sixaxis"', '"ps3 controller"', '"dualsense"', '"joy-con"'):
            self.assertIn(token, core_input)
        self.assertNotIn("crate::", code_only("crates/core/src/launcher_input.rs"))

        self.assertIn("pub mod launcher_input;", read("crates/core/src/lib.rs"))
        self.assertIn("pub use uncharted_core::launcher_input::Nav;", read("app/src/focus.rs"))
        self.assertIn("pub use uncharted_core::launcher_input::Input;", read("app/src/screen.rs"))
        self.assertIn(
            "pub use uncharted_core::launcher_input::PromptStyle as Style;",
            read("app/src/prompts.rs"),
        )

        app_input = read("app/src/input.rs")
        self.assertIn("use uncharted_core::launcher_input::STICK_THRESHOLD;", app_input)
        self.assertIn("Style::classify(vendor, mapped_name, os_name)", app_input)
        self.assertNotIn("const STICK_THRESHOLD", app_input)

        android_pad = read("android/apk/src/gamepad.rs")
        self.assertIn('#[path = "../../../crates/core/src/launcher_input.rs"]', android_pad)
        self.assertIn(
            "pub use launcher_input::{Input as LauncherInput, Nav, PromptStyle, STICK_THRESHOLD};",
            android_pad,
        )
        self.assertNotIn("const STICK_THRESHOLD", android_pad)
        self.assertNotIn("pub enum PromptStyle", android_pad)
        self.assertNotIn("pub enum LauncherInput", android_pad)

    # ---- Issue #920 ----
    def test_920_single_settings_read_host_profile_and_copy_tree(self) -> None:
        launch = read("crates/core/src/launch_settings.rs")
        self.assertIn(
            'pub const BUTTON_PROMPT_CHOICES: [&str; 4] = ["xbox", "playstation", "nintendo", "keyboard"];',
            launch,
        )
        self.assertIn("pub fn parse_button_prompts(", launch)
        self.assertIn("pub button_prompts: Option<String>,", launch)
        self.assertIn('parse_button_prompts(json.get("button_prompts"))', launch)

        commands = read("crates/cli/src/commands.rs")
        self.assertIn("profile::detect_host(ctx.os)", commands)
        self.assertIn("resolved.button_prompts.clone()", commands)
        self.assertNotIn("fn device_strings(", commands)
        self.assertNotIn("/proc/cpuinfo", code_only("crates/cli/src/commands.rs"))
        self.assertNotIn("/etc/os-release", code_only("crates/cli/src/commands.rs"))

        profile = read("crates/core/src/profile.rs")
        self.assertIn("pub fn parse_cpu_model(", profile)
        self.assertIn("pub fn host_device_strings(", profile)
        self.assertIn("pub fn detect_host(os: Os)", profile)

        pages_io = read("app/src/pages_io.rs")
        self.assertIn("profile::detect_host(os)", pages_io)
        self.assertIn("core_saves::copy_tree(", pages_io)
        self.assertNotIn("fn copy_tree(", pages_io)
        self.assertNotIn("/proc/cpuinfo", code_only("app/src/pages_io.rs"))
        self.assertNotIn("/etc/os-release", code_only("app/src/pages_io.rs"))

        saves = read("crates/core/src/saves.rs")
        self.assertIn("pub fn copy_tree(from: &Path, to: &Path) -> Result<()>", saves)

    # ---- Issue #923 ----
    def test_923_civil_from_days_and_byte_formatters_deduplicated(self) -> None:
        fleet_core = read("crates/core/src/fleet.rs")
        self.assertIn("pub fn civil_from_days(days: i64)", fleet_core)
        self.assertIn("pub fn format_utc_date(unix: u64)", fleet_core)
        self.assertIn("pub fn format_utc_timestamp(unix: u64)", fleet_core)

        setup_core = read("crates/core/src/setup.rs")
        self.assertIn("pub fn gib_text(bytes: u64)", setup_core)
        self.assertIn("pub fn free_space_text(bytes: u64)", setup_core)

        # Howard Hinnant epoch offset constant must exist only in crates/core/src/fleet.rs.
        checked = [
            "crates/core/src/fleet.rs",
            "crates/cli/src/commands.rs",
            "app/src/vm/fleet.rs",
            "app/src/card.rs",
        ]
        hits = [p for p in checked if "719_468" in read(p)]
        self.assertEqual(hits, ["crates/core/src/fleet.rs"])

        commands = read("crates/cli/src/commands.rs")
        self.assertIn("fleet::format_utc_date(unix)", commands)
        self.assertIn("uncharted_core::setup::gib_text(bytes)", commands)

        vm_fleet = read("app/src/vm/fleet.rs")
        self.assertIn("fleet::format_utc_timestamp(unix)", vm_fleet)
        self.assertIn("uncharted_core::setup::free_space_text(bytes)", vm_fleet)
        self.assertNotIn("fn civil_from_days(", vm_fleet)

        card = read("app/src/card.rs")
        self.assertIn("uncharted_core::fleet::civil_from_days(days)", card)

    # ---- Issue #924 ----
    def test_924_stored_embeds_display_and_removes_dead_run_settings(self) -> None:
        launch = read("crates/core/src/launch_settings.rs")
        self.assertIn("pub fn write_to_map(", launch)
        self.assertIn("pub fn for_launch(&self) -> Self", launch)

        vm_settings = read("app/src/vm/settings.rs")
        self.assertIn("pub display: Display,", vm_settings)
        self.assertIn("impl Deref for Stored", vm_settings)
        self.assertIn("impl DerefMut for Stored", vm_settings)
        self.assertNotIn("pub fn run_settings(", vm_settings)

        # Stored struct must not re-declare Display's fields.
        stored_match = re.search(r"pub struct Stored \{(.*?)\}", vm_settings, re.DOTALL)
        self.assertIsNotNone(stored_match)
        stored_body = stored_match.group(1)
        for field in (
            "pub device_profile:",
            "pub frame_rate:",
            "pub render_resolution:",
            "pub anti_aliasing:",
            "pub upscale_preset:",
            "pub frame_generation:",
            "pub frame_gen_multiplier:",
            "pub stereo_mode:",
        ):
            self.assertNotIn(field, stored_body)

        store = read("app/src/settings_store.rs")
        self.assertIn("stored.display.write_to_map(&mut map);", store)
        self.assertNotIn('("device_profile", &stored.device_profile)', store)

        settings_tests = read("app/src/vm/settings/tests.rs")
        self.assertIn("launch_settings::run_settings(", settings_tests)


if __name__ == "__main__":
    unittest.main()
