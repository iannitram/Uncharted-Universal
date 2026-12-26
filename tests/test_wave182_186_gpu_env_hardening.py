# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Train 72 (Waves 182-186) imported GPU env-parsing hardening checker and repo state.
# How it fits: Pure stdlib unittest suite; synthetic tests validate checker rules independently of parallel edits.
# What to read next: tools/check_wave182_186_gpu_env_hardening.py.
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/check_wave182_186_gpu_env_hardening.py"
sys.path.insert(0, str(ROOT / "tools"))

import check_wave182_186_gpu_env_hardening as auditor


class TestWave182186SyntheticRules(unittest.TestCase):
    def test_accepts_parse_env_u64_bounded(self) -> None:
        snippet = """
static std::chrono::microseconds SubmitDelay() {
    static const std::chrono::microseconds delay{
        static_cast<std::int64_t>(BbThreads::ParseEnvU64Bounded(
            std::getenv("BB_SUBMIT_DELAY_US"), 0, 60'000'000ull, 0))};
    return delay;
}
"""
        ok, detail = auditor.check_site_text(snippet, "BB_SUBMIT_DELAY_US")
        self.assertTrue(ok, msg=detail)

    def test_accepts_parse_env_int_bounded(self) -> None:
        snippet = """
const int port = BbThreads::ParseEnvIntBounded(std::getenv("SHADPS4_P2P_PORT"), 1, 65535, 0);
"""
        ok, detail = auditor.check_site_text(snippet, "SHADPS4_P2P_PORT")
        self.assertTrue(ok, msg=detail)

    def test_rejects_raw_strtoll(self) -> None:
        snippet = """
const char* env = std::getenv("BB_SUBMIT_DELAY_US");
return env ? std::strtoll(env, nullptr, 10) : 0LL;
"""
        ok, detail = auditor.check_site_text(snippet, "BB_SUBMIT_DELAY_US")
        self.assertFalse(ok)
        self.assertIn("strtoll", detail)

    def test_rejects_raw_strtoull(self) -> None:
        snippet = """
const char* env = std::getenv("BB_MAX_FRAMES_AHEAD");
return env ? std::strtoull(env, nullptr, 10) : 0ull;
"""
        ok, detail = auditor.check_site_text(snippet, "BB_MAX_FRAMES_AHEAD")
        self.assertFalse(ok)
        self.assertIn("strtoull", detail)

    def test_rejects_raw_strtoul(self) -> None:
        snippet = """
const char* env = std::getenv("BB_TRACKER_CAP");
return env ? u32(std::strtoul(env, nullptr, 10)) : 64u;
"""
        ok, detail = auditor.check_site_text(snippet, "BB_TRACKER_CAP")
        self.assertFalse(ok)
        self.assertIn("strtoul", detail)

    def test_rejects_raw_strtol(self) -> None:
        snippet = """
if (const char* env = std::getenv("SHADPS4_P2P_PORT"); env != nullptr) {
    const long parsed = std::strtol(env, &end, 10);
}
"""
        ok, detail = auditor.check_site_text(snippet, "SHADPS4_P2P_PORT")
        self.assertFalse(ok)
        self.assertIn("strtol", detail)

    def test_rejects_missing_helper(self) -> None:
        snippet = """
const char* env = std::getenv("BB_READCONST_WINDOW_DWORDS");
return env ? 256u : 8192u;
"""
        ok, detail = auditor.check_site_text(snippet, "BB_READCONST_WINDOW_DWORDS")
        self.assertFalse(ok)
        self.assertIn("missing BbThreads::ParseEnv*Bounded", detail)

    def test_rejects_missing_env_var(self) -> None:
        ok, detail = auditor.check_site_text("int x = 0;\n", "BB_SUBMIT_DELAY_US")
        self.assertFalse(ok)
        self.assertIn("missing std::getenv", detail)


class TestWave182186RepoState(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = auditor.audit(ROOT, strict=True)
        cls.by_id = {c["id"]: c for c in cls.result["checks"]}

    def test_script_header_spdx_and_teaching_guide(self) -> None:
        lines = SCRIPT.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
        self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
        self.assertTrue(lines[2].startswith("# How it fits:"))
        self.assertTrue(lines[3].startswith("# What to read next:"))

    def test_liverpool_bb_submit_delay_us(self) -> None:
        self.assertTrue(
            self.by_id["liverpool_bb_submit_delay_us"]["ok"],
            msg=self.by_id["liverpool_bb_submit_delay_us"]["detail"],
        )

    def test_shadps4_triage_train72(self) -> None:
        self.assertTrue(self.by_id["shadps4_triage_train72"]["ok"])

    def test_gpu_vendor_train72(self) -> None:
        self.assertTrue(self.by_id["gpu_vendor_train72"]["ok"])

    def test_wave182_186_doc_exists(self) -> None:
        self.assertTrue(self.by_id["wave182_186_doc_exists"]["ok"])

    def test_all_five_sites_hardened_and_cli_json_ok(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo-root", str(ROOT), "--strict", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Failed checks: {[c for c in payload['checks'] if not c['ok']]}",
        )
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["failed"], 0)
        self.assertEqual(payload["total"], 8)


if __name__ == "__main__":
    unittest.main()
