#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Run the Python suite and reject skips not listed for the current CI platform.
# How it fits: Called by .github/workflows/build.yml; coordinates with argparse, json.
# What to read next: tools/check_no_game_data.sh and build.sh.
"""Run the Python suite and reject skips not listed for the current CI platform."""

import argparse
import json
import os
import shutil
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SKIPS = Path(__file__).with_name("expected-test-skips.json")
CONCRETE_PLATFORMS = ("linux", "windows", "macos")
PLATFORMS = (*CONCRETE_PLATFORMS, "all")

_NATIVE_PROBE_SKIPS = (
    "test_boot_smoke.BootSmokeTests.test_guest_boots_through_the_rust_runtime_and_exits_cleanly",
    "test_boot_smoke.BootSmokeTests.test_without_the_runtime_capability_the_first_import_stops",
    "test_probe.LoaderTests.test_base_relative_address_is_relocated",
    "test_probe.LoaderTests.test_every_patches_file_is_applied",
    "test_probe.LoaderTests.test_failed_native_initializer_does_not_enter_game",
    "test_probe.LoaderTests.test_host_contract_takes_priority_over_native_export",
    "test_probe.LoaderTests.test_illegal_instruction_reports_guest_offset",
    "test_probe.LoaderTests.test_invalid_content_profile_is_rejected",
    "test_probe.LoaderTests.test_native_initializer_and_export_return",
    "test_probe.LoaderTests.test_native_metadata_and_bindings_are_validated",
    "test_probe.LoaderTests.test_null_binding_handler_call_sites_are_guarded",
    "test_probe.LoaderTests.test_original_instruction_reaches_named_import",
    "test_probe.LoaderTests.test_out_of_bounds_relocation_is_rejected",
    "test_probe.LoaderTests.test_runtime_returns_from_verified_init_env",
    "test_probe.LoaderTests.test_strict_mode_skips_native_initialization_and_binding",
    "test_probe.LoaderTests.test_too_many_patches_files_are_refused",
    "test_probe.LoaderTests.test_truncated_image_is_rejected",
    "test_probe.LoaderTests.test_unknown_capabilities_rejected",
    "test_probe.LoaderTests.test_unverified_runtime_stays_disabled",
    "test_runtime.RuntimeTests.test_runtime_contracts",
)

_POSIX_SHELL_SKIPS = (
    "test_apprun.AppRunEnvironmentTests.test_earlier_diagnostic_copy_is_kept_when_the_value_is_empty",
    "test_apprun.AppRunEnvironmentTests.test_older_glibc_is_refused_with_plain_message",
    "test_apprun.AppRunEnvironmentTests.test_rust_faces_are_cleaned_too",
    "test_check_no_game_data.CheckNoGameDataTests.test_a_plain_bundle_passes",
    "test_check_no_game_data.CheckNoGameDataTests.test_appdir_is_scanned",
    "test_check_no_game_data.CheckNoGameDataTests.test_executable_container_magic_fails",
    "test_check_no_game_data.CheckNoGameDataTests.test_missing_target_and_no_argument_fail",
    "test_check_no_game_data.CheckNoGameDataTests.test_names_that_only_dumps_carry_fail",
    "test_check_no_game_data.CheckNoGameDataTests.test_size_limits_fail",
    "test_check_no_game_data.CheckNoGameDataTests.test_tar_gz_and_tgz_are_unpacked_and_scanned",
    "test_check_no_game_data.CheckNoGameDataTests.test_zip_and_ipa_are_unpacked_and_scanned",
    "test_linux_system_libraries.SystemLibrariesTests.test_a_library_the_face_names_outside_the_system_list_is_reported",
    "test_linux_system_libraries.SystemLibrariesTests.test_libraries_pulled_in_by_system_libraries_are_not_checked",
    "test_linux_system_libraries.SystemLibrariesTests.test_the_app_needs_only_system_libraries",
    "test_linux_system_libraries.SystemLibrariesTests.test_the_command_line_faces_need_only_system_libraries",
    "test_linux_system_libraries.SystemLibrariesTests.test_windows_line_ends_are_read_too",
)

DEFAULT_PLATFORM_SKIPS = {
    "linux": (),
    "macos": _NATIVE_PROBE_SKIPS,
    "windows": (*_NATIVE_PROBE_SKIPS, *_POSIX_SHELL_SKIPS),
}


class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped_ids = set()

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.skipped_ids.add(test.id())


class Runner(unittest.TextTestRunner):
    resultclass = Result


def resolve_expected_skips(skips_map: dict, platform: str, skips_path: Path, parser: argparse.ArgumentParser) -> set[str]:
    for key, entries in skips_map.items():
        if len(entries) != len(set(entries)):
            parser.error(f"duplicate entries for {key!r} in {skips_path}")

    if platform == "all":
        if "all" in skips_map:
            return set(skips_map["all"])
        merged: set[str] = set()
        for plat in CONCRETE_PLATFORMS:
            merged.update(skips_map.get(plat, DEFAULT_PLATFORM_SKIPS[plat]))
        return merged

    if platform in skips_map:
        return set(skips_map[platform])
    return set(DEFAULT_PLATFORM_SKIPS[platform])



def _configure_chroot_rust_toolchain() -> None:
    if os.name != "posix":
        return
    if shutil.which("rustc") is None:
        roots = [Path.home() / ".rustup" / "toolchains", Path("/root/.rustup/toolchains")]
        candidates: list[Path] = []
        for root in roots:
            if root.is_dir():
                candidates.extend(sorted(root.glob("*/bin/rustc"), reverse=True))
        for rustc_bin in candidates:
            if rustc_bin.is_file() and os.access(rustc_bin, os.X_OK):
                bin_dir = str(rustc_bin.parent)
                cur_path = os.environ.get("PATH", "")
                os.environ["PATH"] = f"{bin_dir}:{cur_path}" if cur_path else bin_dir
                lib_dir = rustc_bin.parent.parent / "lib"
                if lib_dir.is_dir():
                    cur_ld = os.environ.get("LD_LIBRARY_PATH", "")
                    os.environ["LD_LIBRARY_PATH"] = f"{lib_dir}:{cur_ld}" if cur_ld else str(lib_dir)
                break
    if sys.platform.startswith("linux") and not Path("/proc/self/exe").exists():
        os.environ.setdefault(
            "CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS",
            "-C linker-features=-lld",
        )

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=PLATFORMS, required=True)
    parser.add_argument("--tests-dir", type=Path, default=ROOT / "tests")
    parser.add_argument("--skips-file", type=Path, default=SKIPS)
    args = parser.parse_args(argv)

    skips_map = json.loads(args.skips_file.read_text(encoding="utf-8"))
    expected = resolve_expected_skips(skips_map, args.platform, args.skips_file, parser)

    os.environ.pop("BASH_ENV", None)
    _configure_chroot_rust_toolchain()
    sys.path.insert(0, str(ROOT))
    suite = unittest.defaultTestLoader.discover(str(args.tests_dir))
    result = Runner(stream=sys.stdout, verbosity=1).run(suite)
    unexpected = sorted(result.skipped_ids - expected)
    if unexpected:
        print("Unexpected unittest skips:", file=sys.stderr)
        for test_id in unexpected:
            print(f"  {test_id}", file=sys.stderr)
    else:
        print(f"{len(result.skipped_ids)} unittest skip(s), all explicitly expected on {args.platform}")
    return 0 if result.wasSuccessful() and not unexpected else 1


if __name__ == "__main__":
    raise SystemExit(main())
