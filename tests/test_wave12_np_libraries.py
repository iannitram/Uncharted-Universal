# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 12 Helium GPU NP library fixes (#773, #771, #770, #769).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies np_tus.cpp, np_matching2.cpp, np_common.cpp, and np_auth.cpp.
# What to read next: gpu/shadps4/core/libraries/np/np_tus.cpp, gpu/shadps4/core/libraries/np/np_matching2/np_matching2.cpp, gpu/shadps4/core/libraries/np/np_common.cpp, and gpu/shadps4/core/libraries/np/np_auth.cpp.
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NP_DIR = ROOT / "gpu" / "shadps4" / "core" / "libraries" / "np"


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    if m is None:
        raise AssertionError(f"Function not found for pattern: {signature_regex}")
    return m.group(0)


class TestSpdxHeaders(unittest.TestCase):
    def test_upstream_spdx_headers_preserved(self):
        files = [
            NP_DIR / "np_tus.cpp",
            NP_DIR / "np_matching2" / "np_matching2.cpp",
            NP_DIR / "np_common.cpp",
            NP_DIR / "np_auth.cpp",
        ]
        for path in files:
            head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
            self.assertIn(
                "SPDX-License-Identifier: GPL-2.0-or-later",
                head,
                f"Missing upstream SPDX header in {path}",
            )


class TestNpTusFixes773(unittest.TestCase):
    def setUp(self):
        self.src = (NP_DIR / "np_tus.cpp").read_text(encoding="utf-8")

    def test_all_sync_wrappers_propagate_wait_and_task_results(self):
        wrappers = [
            "sceNpTusGetData",
            "sceNpTusGetMultiSlotVariable",
            "sceNpTusSetData",
            "sceNpTssGetData",
            "sceNpTusGetDataA",
            "sceNpTusGetMultiSlotDataStatusA",
            "sceNpTusSetDataA",
        ]
        for fn_name in wrappers:
            body = extract_function(self.src, rf"s32 PS4_SYSV_ABI {fn_name}\(")
            self.assertIn(
                "const s32 wait_res = sceNpTusWaitAsync(reqId, &ret);",
                body,
                f"{fn_name} must capture sceNpTusWaitAsync return value",
            )
            self.assertRegex(
                body,
                r"if\s*\(\s*wait_res\s*<\s*0\s*\)\s*\{\s*return\s+wait_res;\s*\}",
                f"{fn_name} must return wait_res on error",
            )
            self.assertIn(
                "return ret;",
                body,
                f"{fn_name} must return task result ret",
            )
            self.assertNotIn(
                "return ORBIS_OK;",
                body,
                f"{fn_name} must not unconditionally return ORBIS_OK",
            )

    def test_no_unchecked_wait_async_calls_in_np_tus(self):
        bare_calls = re.findall(r"(?m)^\s*sceNpTusWaitAsync\s*\(", self.src)
        self.assertEqual(
            bare_calls,
            [],
            "Found unchecked sceNpTusWaitAsync call discarding its return value",
        )


class TestNpMatching2Fixes771(unittest.TestCase):
    def setUp(self):
        self.src = (NP_DIR / "np_matching2" / "np_matching2.cpp").read_text(encoding="utf-8")

    def test_create_context_validates_before_logging_and_checks_npid(self):
        body = extract_function(self.src, r"int PS4_SYSV_ABI sceNpMatching2CreateContext\(")
        init_pos = body.index("if (!IsInitialized())")
        validate_pos = body.index("if (!param || param->size != 0x28 || !param->npId || !ctxId)")
        log_pos = body.index("LOG_INFO(")
        deref_pos = body.index("param->npId->handle.data")

        self.assertLess(init_pos, log_pos, "IsInitialized check must precede LOG_INFO")
        self.assertLess(validate_pos, log_pos, "param/size/npId/ctxId check must precede LOG_INFO")
        self.assertLess(validate_pos, deref_pos, "param->npId check must precede dereference")

    def test_create_context_a_validates_before_logging(self):
        body = extract_function(self.src, r"int PS4_SYSV_ABI sceNpMatching2CreateContextA\(")
        init_pos = body.index("if (!IsInitialized())")
        validate_pos = body.index("if (!param || param->size != 0x10 || !ctxId)")
        log_pos = body.index("LOG_INFO(")
        deref_pos = body.index("param->userId")

        self.assertLess(init_pos, log_pos, "IsInitialized check must precede LOG_INFO")
        self.assertLess(validate_pos, log_pos, "param/size/ctxId check must precede LOG_INFO")
        self.assertLess(validate_pos, deref_pos, "param check must precede param->userId dereference")


class TestNpCommonFixes770(unittest.TestCase):
    def setUp(self):
        self.src = (NP_DIR / "np_common.cpp").read_text(encoding="utf-8")

    def test_cmp_np_id_in_order_uses_signed_compare_and_checks_nulls(self):
        body = extract_function(self.src, r"s32 PS4_SYSV_ABI sceNpCmpNpIdInOrder\(")
        self.assertIn(
            "if (np_id1 == nullptr || np_id2 == nullptr || out_result == nullptr)",
            body,
        )
        self.assertNotRegex(body, r"\bu32\s+compare\b")
        self.assertRegex(body, r"\b(?:const\s+)?(?:int|s32)\s+compare\s*=\s*std::strncmp\(")

    @unittest.skipUnless(shutil.which("g++"), "needs g++ to compile and run C++ ordering test")
    def test_cmp_np_id_in_order_cpp_behavior(self):
        body = extract_function(self.src, r"s32 PS4_SYSV_ABI sceNpCmpNpIdInOrder\(")
        # Strip PS4_SYSV_ABI for host compilation and verify exact function body from source.
        fn_code = body.replace("PS4_SYSV_ABI ", "")
        harness = f"""
#include <cassert>
#include <cstdint>
#include <cstring>

using s32 = int32_t;
using u32 = uint32_t;
using u8 = uint8_t;

constexpr s32 ORBIS_OK = 0;
constexpr s32 ORBIS_NP_ERROR_INVALID_ARGUMENT = -2141913087;
constexpr size_t ORBIS_NP_ONLINEID_MAX_LENGTH = 16;

struct OrbisNpOnlineId {{
    char data[ORBIS_NP_ONLINEID_MAX_LENGTH];
    char term;
    char dummy[3];
}};

struct OrbisNpId {{
    OrbisNpOnlineId handle;
    u8 opt[8];
    u8 reserved[8];
}};

{fn_code}

int main() {{
    OrbisNpId a{{}}, b{{}};
    std::strncpy(a.handle.data, "alpha", sizeof(a.handle.data));
    std::strncpy(b.handle.data, "beta", sizeof(b.handle.data));

    u32 out = 0;
    assert(sceNpCmpNpIdInOrder(nullptr, &b, &out) == ORBIS_NP_ERROR_INVALID_ARGUMENT);
    assert(sceNpCmpNpIdInOrder(&a, nullptr, &out) == ORBIS_NP_ERROR_INVALID_ARGUMENT);
    assert(sceNpCmpNpIdInOrder(&a, &b, nullptr) == ORBIS_NP_ERROR_INVALID_ARGUMENT);

    assert(sceNpCmpNpIdInOrder(&a, &b, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == -1);

    assert(sceNpCmpNpIdInOrder(&b, &a, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == 1);

    assert(sceNpCmpNpIdInOrder(&a, &a, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == 0);

    OrbisNpId a2 = a;
    a2.opt[3] = 5;
    assert(sceNpCmpNpIdInOrder(&a, &a2, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == -1);
    assert(sceNpCmpNpIdInOrder(&a2, &a, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == 1);

    OrbisNpId a3 = a;
    a3.reserved[7] = 1;
    assert(sceNpCmpNpIdInOrder(&a, &a3, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == -1);
    assert(sceNpCmpNpIdInOrder(&a3, &a, &out) == ORBIS_OK);
    assert(static_cast<s32>(out) == 1);

    return 0;
}}
"""
        with tempfile.TemporaryDirectory() as tmp:
            cpp_path = Path(tmp) / "test_cmp.cpp"
            bin_path = Path(tmp) / "test_cmp"
            cpp_path.write_text(harness, encoding="utf-8")
            compile_res = subprocess.run(
                ["g++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(cpp_path), "-o", str(bin_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                compile_res.returncode,
                0,
                f"C++ compile failed:\nstdout={compile_res.stdout}\nstderr={compile_res.stderr}",
            )
            run_res = subprocess.run([str(bin_path)], capture_output=True, text=True)
            self.assertEqual(
                run_res.returncode,
                0,
                f"C++ test binary failed:\nstdout={run_res.stdout}\nstderr={run_res.stderr}",
            )


class TestNpAuthFixes769(unittest.TestCase):
    def setUp(self):
        self.src = (NP_DIR / "np_auth.cpp").read_text(encoding="utf-8")

    def test_create_request_locks_before_limit_check_and_resets_reused_result(self):
        body = extract_function(self.src, r"s32 CreateNpAuthRequest\(")
        lock_pos = body.index("std::scoped_lock lk{g_auth_request_mutex};")
        limit_pos = body.index("ORBIS_NP_AUTH_REQUEST_LIMIT")
        self.assertLess(
            lock_pos,
            limit_pos,
            "g_auth_request_mutex must be locked before checking g_active_auth_requests limit",
        )
        reuse_branch = re.search(
            r"if\s*\(g_auth_requests\[req_index\]\.state\s*==\s*NpAuthRequestState::None\)\s*\{.*?\}",
            body,
            re.DOTALL,
        )
        self.assertIsNotNone(reuse_branch, "Slot reuse branch not found in CreateNpAuthRequest")
        self.assertIn(
            "g_auth_requests[req_index].result = ORBIS_OK;",
            reuse_branch.group(0),
            "Reused slot must reset result to ORBIS_OK",
        )

    def test_get_authorization_code_sets_result_before_complete_on_all_paths(self):
        body = extract_function(self.src, r"s32 GetAuthorizationCode\(")
        signed_out_pos = body.index("if (!g_shadnet_enabled)")
        self.assertNotIn(
            "request.state = NpAuthRequestState::Complete;",
            body[:signed_out_pos],
            "Must not mark Complete before setting result on signed-out/success paths",
        )
        signed_out_branch = re.search(
            r"if\s*\(!g_shadnet_enabled\)\s*\{.*?\n    \}",
            body,
            re.DOTALL,
        )
        self.assertIsNotNone(signed_out_branch)
        so_text = signed_out_branch.group(0)
        self.assertLess(
            so_text.index("request.result = ORBIS_NP_ERROR_SIGNED_OUT;"),
            so_text.index("request.state = NpAuthRequestState::Complete;"),
        )

        success_tail = body[signed_out_branch.end():]
        self.assertIn("request.result = ORBIS_OK;", success_tail)
        self.assertLess(
            success_tail.index("request.result = ORBIS_OK;"),
            success_tail.index("request.state = NpAuthRequestState::Complete;"),
        )

    def test_get_id_token_sets_result_before_complete_on_all_paths(self):
        body = extract_function(self.src, r"s32 GetIdToken\(")
        signed_out_pos = body.index("if (!g_shadnet_enabled)")
        self.assertNotIn(
            "request.state = NpAuthRequestState::Complete;",
            body[:signed_out_pos],
            "Must not mark Complete before setting result on signed-out/success paths",
        )
        signed_out_branch = re.search(
            r"if\s*\(!g_shadnet_enabled\)\s*\{.*?\n    \}",
            body,
            re.DOTALL,
        )
        self.assertIsNotNone(signed_out_branch)
        so_text = signed_out_branch.group(0)
        self.assertLess(
            so_text.index("request.result = ORBIS_NP_ERROR_SIGNED_OUT;"),
            so_text.index("request.state = NpAuthRequestState::Complete;"),
        )

        success_tail = body[signed_out_branch.end():]
        self.assertIn("request.result = ORBIS_OK;", success_tail)
        self.assertLess(
            success_tail.index("request.result = ORBIS_OK;"),
            success_tail.index("request.state = NpAuthRequestState::Complete;"),
        )

    def test_delete_request_clears_result(self):
        body = extract_function(self.src, r"s32 PS4_SYSV_ABI sceNpAuthDeleteRequest\(")
        self.assertIn("g_auth_requests[req_index].state = NpAuthRequestState::None;", body)
        self.assertIn("g_auth_requests[req_index].result = ORBIS_OK;", body)


if __name__ == "__main__":
    unittest.main()
