# Teaching guide — What it does: Unit tests for check_wave52_probe_intra_ffi_and_bbport_settings.py and its companion plan doc.
# How it fits: Wave Train 22 (Wave 52, Refs #1014, #959, #1000, #963, GPL-2.0-only).
# What to read next: tools/check_wave52_probe_intra_ffi_and_bbport_settings.py and docs/wave52-probe-intra-ffi-and-bbport-settings-plan.md
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave52_probe_intra_ffi_and_bbport_settings.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave52-probe-intra-ffi-and-bbport-settings-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave52_probe_intra_ffi_and_bbport_settings", CHECKER_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load checker from {CHECKER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict) -> set[str]:
    return {item["code"] for check in report["checks"] for item in check["findings"]}


def _write_clean_repo(root: Path) -> None:
    _write(root, "src/probe.c", "int main(void) { return 0; }\n")
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        'pub fn title() -> &\'static str { "Uncharted" }\n',
    )
    _write(
        root,
        "crates/runtime/src/lib.rs",
        "//! Host runtime crate.\npub mod loader;\n",
    )
    _write(
        root,
        "crates/runtime/src/services.rs",
        "pub fn invitation_term() { dialog_term(INVITATION); }\n",
    )
    _write(
        root,
        "crates/runtime/src/trophy.rs",
        "pub fn user_dir() { crate::file::user_dir(); }\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "pub(crate) fn set_ndgi() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/abi/host.rs",
        "fn resolve_chain() {}\nfn report_modules() {}\n",
    )
    _write(
        root,
        "gpu/shim/bbport_settings.h",
        "constexpr int OutputWidths[] = {1280, 1600, 1920, 2560, 2880, 3200, 3840, 5120};\n",
    )
    _write(
        root,
        "gpu/shim/bbport_settings.cpp",
        "void apply_settings() {}\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        'option(BB_ONLINE "Enable shadp2p/bbnet online networking" OFF)\n'
        "if(BB_ONLINE)\n"
        "  target_link_libraries(bbgpu PRIVATE bbnet)\n"
        "endif()\n",
    )
    _write(
        root,
        "gpu/shim/bbgpu.cpp",
        "#ifdef BB_ONLINE\n  bbnet_register();\n#endif\n",
    )


class Wave52ProbeIntraFfiAndBbportSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_schema_and_metadata_constants(self) -> None:
        self.assertEqual(self.checker.SCHEMA_VERSION, 1)
        self.assertEqual(self.checker.WAVE, 52)
        self.assertEqual(self.checker.ISSUES, [1014, 959, 1000, 963])
        self.assertEqual(self.checker.CHECKER_ISSUES, self.checker.ISSUES)

    def test_plan_doc_exists_and_license_is_clean(self) -> None:
        self.assertTrue(PLAN_DOC_PATH.is_file(), f"Missing {PLAN_DOC_PATH}")
        text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for issue in ("#1014", "#959", "#1000", "#963"):
            self.assertIn(issue, text)
        forbidden = "GPL-" + "3.0"
        self.assertNotIn(forbidden, text)
        self.assertNotIn(forbidden, CHECKER_PATH.read_text(encoding="utf-8"))
        self.assertNotIn(forbidden, Path(__file__).read_text(encoding="utf-8"))

    def test_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            report = self.checker.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(len(report["checks"]), 4)

    def test_probe_and_bloodborne_leftover_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "src/probe.c",
                "static void sfo_value(void) {}\n"
                "void install_guest_hooks(void) {\n"
                "  void *p = VirtualAlloc(0, 4096, 0, 0);\n"
                "}\n",
            )
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                'enum RestartPlan { RunSh }\nlet _ = RestartPlan::RunSh;\nlet t = "Bloodborne";\n',
            )
            _write(
                root,
                "crates/runtime/src/lib.rs",
                "#![allow(unused_variables)]\n// no game loader yet\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("PROBE_DUPLICATE_RUNTIME_LOGIC", codes)
            self.assertIn("RUNTIME_RUNSH_OR_BLOODBORNE_FALLBACK", codes)
            self.assertIn("RUNTIME_LIB_UNUSED_VARS_ALLOW", codes)

    def test_intra_crate_extern_c_helper_and_check(self) -> None:
        sample = (
            'extern "C" {\n'
            "    fn runtime_file_open(p: *const u8) -> i32;\n"
            "    fn external_ok();\n"
            "}\n"
            'pub unsafe extern "C" fn runtime_ndgi_set(v: i32) {}\n'
            "fn runtime_file_read() {}\n"
        )
        hits = self.checker.find_intra_crate_runtime_externs(sample)
        self.assertEqual(hits, [(2, "runtime_file_open"), (5, "runtime_ndgi_set")])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(root, "crates/runtime/src/trophy.rs", sample)
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("RUNTIME_INTRA_CRATE_EXTERN_C", codes)

    def test_split_appcontent_invitation_and_duplicate_resolve_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "pub fn sceAppContentAddcontMount() {}\n"
                "pub fn invitation_term() {\n"
                "    DIALOGS[INVITATION] = 0;\n"
                "}\n",
            )
            _write(
                root,
                "crates/runtime/src/abi/host.rs",
                "fn resolve_chain() {}\nfn resolve_chain() {}\n"
                "fn report_modules() {}\nfn report_modules() {}\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("SPLIT_APPCONTENT_IN_SERVICES", codes)
            self.assertIn("DIRECT_INVITATION_DIALOG_MUTATION", codes)
            self.assertIn("DUPLICATE_ABI_HOST_RESOLVE_CHAIN", codes)

    def test_extract_output_widths_helper(self) -> None:
        hdr = "static constexpr int OutputWidths[4] = { 1280, 1920, 2560, 3840 };\n"
        self.assertEqual(self.checker.extract_output_widths(hdr), [1280, 1920, 2560, 3840])
        self.assertEqual(self.checker.extract_output_widths("int other = 1;\n"), [])

    def test_bbport_settings_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_settings.h",
                "constexpr int OutputWidths[] = {1280, 1920, 2560, 3840};\n"
                "int cheat_no_death = 0;\n",
            )
            _write(
                root,
                "gpu/shim/bbport_settings.cpp",
                'void DetectDeviceProfile() { load("bbport.ini"); }\n'
                "int model_lod = 0;\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("BBPORT_OUTPUT_WIDTHS_MISMATCH", codes)
            self.assertIn("BBPORT_DEAD_BLOODBORNE_EFFECTS", codes)
            self.assertIn("BBPORT_DUPLICATE_DEVICE_PROFILE", codes)

    def test_bbnet_cmake_and_shim_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "target_link_libraries(bbgpu PRIVATE bbnet)\n",
            )
            _write(
                root,
                "gpu/shim/bbgpu.cpp",
                "void init() { bbnet_register(); }\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("BBNET_UNCONDITIONAL_CMAKE_LINK", codes)
            self.assertIn("BBNET_UNGUARDED_SHIM_REGISTER", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_clean, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])

            _write(root, "gpu/shim/bbgpu.cpp", "void init() { bbnet_register(); }\n")
            buf_non_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_non_strict):
                rc_non_strict = self.checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)
            self.assertFalse(json.loads(buf_strict.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
