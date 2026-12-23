"""Verification tests for Wave 24 Hydrogen cleanup (#1012, #983, #1002)."""

import pathlib
import subprocess
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent

DEAD_FFMPEG_LICENSES = (
    "ffmpeg",
    "gmp",
    "gnutls",
    "lame",
    "libidn2",
    "libssh",
    "libtheora",
    "libvorbis",
    "libvpx",
    "libx264",
    "nettle",
    "opencore-amr",
    "p11-kit",
    "rtmpdump",
    "x265",
    "xvidcore",
)

TEXT_SUFFIXES = {".c", ".cc", ".cpp", ".h", ".hpp", ".sh", ".py", ".md", ".txt", ".rc", ".manifest", ".cmake"}


def _iter_text_files(base: pathlib.Path) -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    for p in sorted(base.rglob("*")):
        if p.is_file() and (p.suffix in TEXT_SUFFIXES or p.name == "CMakeLists.txt"):
            files.append(p)
    return files


class TestWave24HydrogenCleanup(unittest.TestCase):
    """Covers #1012 (Windows packaging), #983 (trophy/Notice.txt), #1002 (Bloodborne co-op)."""

    def test_1012_dead_windows_packaging_files_deleted(self) -> None:
        deleted = [
            "packaging/windows/README-Windows.txt",
            "packaging/windows/make_icon.py",
            "packaging/windows/make_uncharted_icon.py",
            "packaging/windows/bb-probe.manifest",
        ]
        for rel in deleted:
            self.assertFalse((ROOT / rel).exists(), f"{rel} should be deleted")

        # No remaining references to deleted Windows packaging files anywhere under packaging/windows/.
        forbidden = (
            "README-Windows.txt",
            "make_icon.py",
            "make_uncharted_icon.py",
            "bb-probe.manifest",
            "msys2_ffmpeg_only",
            "bbport.bb-probe",
        )
        for p in _iter_text_files(ROOT / "packaging/windows"):
            text = p.read_text(encoding="utf-8", errors="replace")
            for token in forbidden:
                self.assertNotIn(token, text, f"{p.relative_to(ROOT)} still references {token}")

    def test_1012_dead_msys2_ffmpeg_licenses_deleted(self) -> None:
        lic_dir = ROOT / "packaging/windows/licenses"
        for name in DEAD_FFMPEG_LICENSES:
            path = lic_dir / f"{name}-LICENSE.txt"
            self.assertFalse(path.exists(), f"{path.name} should be deleted")
        self.assertTrue((lic_dir / "kenney-input-prompts-LICENSE.txt").is_file())
        self.assertTrue((lic_dir / "nlohmann-json-LICENSE.txt").is_file())
        remaining = sorted(p.name for p in lic_dir.glob("*-LICENSE.txt"))
        self.assertEqual(
            remaining,
            ["kenney-input-prompts-LICENSE.txt", "nlohmann-json-LICENSE.txt"],
        )

    def test_1012_package_sh_cleaned_and_valid_syntax(self) -> None:
        pkg = ROOT / "packaging/windows/package.sh"
        text = pkg.read_text(encoding="utf-8")
        self.assertNotIn("msys2_ffmpeg_only", text)
        self.assertIn('cp packaging/windows/README-Uncharted.txt "$dest/README.txt"', text)
        self.assertIn('cp packaging/windows/licenses/*-LICENSE.txt "$dest/licenses/"', text)
        self.assertIn('cp "$ffmpeg/COPYING.LGPLv2.1" "$dest/licenses/ffmpeg/COPYING.LGPLv2.1"', text)
        self.assertIn('FFmpeg-NOTICE.txt', text)
        self.assertIn('rust-crates.txt', text)
        res = subprocess.run(
            ["bash", "-n", str(pkg)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"bash -n failed: {res.stderr}")

    def test_1012_windows_readme_updated_for_uncharted(self) -> None:
        readme = (ROOT / "packaging/windows/README.md").read_text(encoding="utf-8")
        self.assertIn("Uncharted Universal", readme)
        self.assertIn("README-Uncharted.txt", readme)
        self.assertNotIn("README-Windows.txt", readme)
        self.assertNotIn("make_icon.py", readme)
        self.assertNotIn("make_uncharted_icon.py", readme)
        self.assertNotIn("Bloodborne", readme)

    def test_1012_manifest_consolidation_consistent(self) -> None:
        manifest_path = ROOT / "packaging/windows/uncharted-run.manifest"
        self.assertTrue(manifest_path.is_file())
        tree = ET.parse(manifest_path)
        root = tree.getroot()
        ns = {
            "asm": "urn:schemas-microsoft-com:asm.v1",
            "v3": "urn:schemas-microsoft-com:asm.v3",
            "ws2016": "http://schemas.microsoft.com/SMI/2016/WindowsSettings",
            "ws2019": "http://schemas.microsoft.com/SMI/2019/WindowsSettings",
        }
        ident = root.find("asm:assemblyIdentity", ns)
        self.assertIsNotNone(ident)
        assert ident is not None
        self.assertEqual(ident.attrib.get("name"), "UnchartedUniversal.uncharted-run")

        code_page = root.find(".//ws2019:activeCodePage", ns)
        long_path = root.find(".//ws2016:longPathAware", ns)
        dpi = root.find(".//ws2016:dpiAwareness", ns)
        self.assertIsNotNone(code_page)
        self.assertIsNotNone(long_path)
        self.assertIsNotNone(dpi)
        assert code_page is not None and long_path is not None and dpi is not None
        self.assertEqual(code_page.text, "UTF-8")
        self.assertEqual(long_path.text, "true")
        self.assertEqual(dpi.text, "PerMonitorV2")

        for rc_rel in ("packaging/windows/uncharted-run.rc", "packaging/windows/bb-probe.rc"):
            rc_text = (ROOT / rc_rel).read_text(encoding="utf-8")
            self.assertIn('"uncharted-run.manifest"', rc_text)
            self.assertNotIn("bb-probe.manifest", rc_text)

        cmake = (ROOT / "gpu/CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("../packaging/windows/uncharted-run.rc", cmake)
        self.assertIn("../packaging/windows/bb-probe.rc", cmake)

    def test_983_dead_trophy_files_and_notice_removed(self) -> None:
        for rel in (
            "gpu/shadps4/core/libraries/np/np_trophy.cpp",
            "gpu/shadps4/core/libraries/np/np_trophy.h",
            "gpu/shadps4/core/libraries/np/trophy_ui.cpp",
            "gpu/shadps4/core/libraries/np/trophy_ui.h",
        ):
            self.assertFalse((ROOT / rel).exists(), f"{rel} should be deleted")

        forbidden = ("np_trophy", "trophy_ui", "CustomTrophy", "CUSTOM_TROPHY", "Notice.txt")
        for p in _iter_text_files(ROOT / "gpu"):
            text = p.read_text(encoding="utf-8", errors="replace")
            for token in forbidden:
                self.assertNotIn(token, text, f"{p.relative_to(ROOT)} still references {token}")

        path_util_cpp = (ROOT / "gpu/shadps4/common/path_util.cpp").read_text(encoding="utf-8")
        self.assertNotIn("#include <fstream>", path_util_cpp)

    def test_1002_bloodborne_summon_helpers_and_hooks_removed(self) -> None:
        self.assertFalse((ROOT / "gpu/shim/core/bloodborne_re.h").exists())

        forbidden_tokens = (
            "bloodborne_re.h",
            "Core::Bloodborne",
            "GetSeamlessHostPlacementHeader",
            "SetSeamlessHostPlacementHeader",
            "ClearSeamlessHostPlacementHeader",
            "TraceMatching2LeaveRoom",
            "ApplyBloodborneSeamlessRoute",
            "CaptureBloodborneSummon",
            "SHADPS4_BLOODBORNE_SEAMLESS_COOP",
            "SHADPS4_CAPTURE_BLOODBORNE_SUMMON",
            "X-ShadPS4-Bloodborne-",
        )
        for p in _iter_text_files(ROOT / "gpu"):
            text = p.read_text(encoding="utf-8", errors="replace")
            for token in forbidden_tokens:
                self.assertNotIn(token, text, f"{p.relative_to(ROOT)} still contains {token}")

        bbnet_glue = (ROOT / "gpu/bbnet/bbnet_glue.cpp").read_text(encoding="utf-8")
        self.assertNotIn("#include <optional>", bbnet_glue)

        # Verify non-Bloodborne networking & matching2 paths remain intact.
        http_cpp = (ROOT / "gpu/shadps4/core/libraries/network/http.cpp").read_text(
            encoding="utf-8"
        )
        self.assertIn("RunRealHttpRequest", http_cpp)
        self.assertIn("ApplyHostOverride", http_cpp)

        matching2_cpp = (
            ROOT / "gpu/shadps4/core/libraries/np/np_matching2/np_matching2.cpp"
        ).read_text(encoding="utf-8")
        self.assertIn("sceNpMatching2LeaveRoom", matching2_cpp)
        self.assertIn("MmLeaveRoom(ctxId, reqId, *request);", matching2_cpp)


if __name__ == "__main__":
    unittest.main()
