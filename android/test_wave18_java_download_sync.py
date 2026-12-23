# SPDX-License-Identifier: BSD-2-Clause
# Teaching guide — What it does: Wave 18 regression tests for Android Java download, OAuth, manifest, and Save Relay sync fixes (#677, #678).
# How it fits: Run via python3 -m unittest -v android/test_wave18_java_download_sync.py.
# What to read next: android/apk/java/org/uncharted/universal/GameDownload.java and Home.java.
"""Wave 18 regression tests for Issues #677 and #678 in android/apk/java/**."""

import json
from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
JAVA_DIR = REPO_ROOT / "android" / "apk" / "java" / "org" / "uncharted" / "universal"
GAME_DOWNLOAD = JAVA_DIR / "GameDownload.java"
DROPBOX_AUTH = JAVA_DIR / "DropboxAuth.java"
GAME_INFO = JAVA_DIR / "GameInfo.java"
HOME = JAVA_DIR / "Home.java"


def _strip_java_comments_and_strings(src: str) -> str:
    """Remove Java comments, char literals, and string literals for delimiter checks."""
    out = []
    i = 0
    n = len(src)
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
        elif c == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                i += 1
            i += 2
        elif c in ('"', "'"):
            quote = c
            i += 1
            while i < n:
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i] == quote:
                    i += 1
                    break
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _extract_method(src: str, signature_substring: str) -> str:
    """Extract a Java method body starting at signature_substring using brace matching."""
    idx = src.find(signature_substring)
    if idx < 0:
        raise AssertionError(f"Method signature not found: {signature_substring}")
    brace_start = src.find("{", idx)
    if brace_start < 0:
        raise AssertionError(f"Opening brace not found for: {signature_substring}")
    depth = 0
    in_str = None
    i = brace_start
    n = len(src)
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
            i += 1
            continue
        if c == "/" and nxt == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                i += 1
            i += 2
            continue
        if c in ('"', "'"):
            in_str = c
            i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return src[idx : i + 1]
        i += 1
    raise AssertionError(f"Unclosed method body for: {signature_substring}")


class Wave18JavaDownloadSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game_download = GAME_DOWNLOAD.read_text(encoding="utf-8")
        cls.dropbox_auth = DROPBOX_AUTH.read_text(encoding="utf-8")
        cls.game_info = GAME_INFO.read_text(encoding="utf-8")
        cls.home = HOME.read_text(encoding="utf-8")

    # ---- Structural sanity ----

    def test_modified_java_files_have_balanced_delimiters(self):
        pairs = {"}": "{", ")": "(", "]": "["}
        for path in (GAME_DOWNLOAD, DROPBOX_AUTH, GAME_INFO, HOME):
            cleaned = _strip_java_comments_and_strings(path.read_text(encoding="utf-8"))
            stack = []
            for ch in cleaned:
                if ch in "{([":
                    stack.append(ch)
                elif ch in "})]":
                    self.assertTrue(stack, f"Unexpected closing {ch!r} in {path.name}")
                    self.assertEqual(
                        stack.pop(),
                        pairs[ch],
                        f"Mismatched delimiter {ch!r} in {path.name}",
                    )
            self.assertEqual(stack, [], f"Unclosed delimiters in {path.name}: {stack}")

    # ---- Finding 1: HTTP 401 refreshes token once before signing out ----

    def test_fetch_dropbox_401_retries_once_with_force_refresh(self):
        body = _extract_method(self.game_download, "private static byte[] fetchDropbox(")
        self.assertIn("DropboxAuth.access(ctx, forceRefresh)", body)
        self.assertIn("if (code == 401)", body)
        self.assertIn("if (!retriedAuth)", body)
        self.assertIn("retriedAuth = true;", body)
        self.assertIn("forceRefresh = true;", body)
        # Ensure signOut only appears AFTER the !retriedAuth guard inside the 401 block.
        idx_401 = body.index("if (code == 401)")
        idx_retry = body.index("if (!retriedAuth)", idx_401)
        idx_signout = body.index("DropboxAuth.signOut(ctx);", idx_401)
        self.assertLess(idx_retry, idx_signout)

    def test_dropbox_auth_token_only_signs_out_on_invalid_grant(self):
        token_body = _extract_method(self.dropbox_auth, "private static JSONObject token(")
        self.assertIn('body.contains("invalid_grant")', token_body)
        self.assertIn("signOut(appContext);", token_body)

    # ---- Finding 2: HTTP 416 recovery and HTTP 200 progress reset ----

    def test_fetch_dropbox_416_deletes_partial_and_retries_bounded_once(self):
        body = _extract_method(self.game_download, "private static byte[] fetchDropbox(")
        self.assertIn("code == 416 && into != null && offset > 0 && !retriedRange", body)
        self.assertIn("into.delete();", body)
        self.assertIn("offset = 0;", body)
        self.assertIn("retriedRange = true;", body)
        self.assertIn("done = baseDone;", body)

    def test_fetch_dropbox_resets_done_when_server_returns_200_instead_of_206(self):
        body = _extract_method(self.game_download, "private static byte[] fetchDropbox(")
        self.assertIn("boolean append = offset > 0 && code == 206;", body)
        self.assertIn("if (!append)", body)
        self.assertIn("done = baseDone;", body)
        self.assertIn("new FileOutputStream(into, append)", body)
        # runDownload must pass completed as baseDone for per-file downloads.
        run_body = _extract_method(self.game_download, "private static void runDownload(")
        self.assertIn('fetchDropbox(ctx, game.remoteDir + "/" + rel, target, have, completed);', run_body)

    # ---- Finding 3: extractTar metadata header size bounds ----

    def test_extract_tar_bounds_longname_and_pax_metadata_sizes(self):
        self.assertIn("MAX_TAR_METADATA_BYTES = 1024L * 1024L;", self.game_download)
        body = _extract_method(self.game_download, "private static void extractTar(")
        self.assertIn("long headerSize = parseTarOctal(header, 124, 12);", body)
        self.assertIn("if (headerSize < 0)", body)

        idx_l = body.index("if (type == 'L')")
        idx_l_check = body.index("if (headerSize > MAX_TAR_METADATA_BYTES)", idx_l)
        idx_l_read = body.index("readExactBytes(in, (int) headerSize)", idx_l)
        self.assertLess(idx_l_check, idx_l_read)

        idx_x = body.index("if (type == 'x')")
        idx_x_check = body.index("if (headerSize > MAX_TAR_METADATA_BYTES)", idx_x)
        idx_x_read = body.index("readExactBytes(in, (int) headerSize)", idx_x)
        self.assertLess(idx_x_check, idx_x_read)

        # nextPaxSize must only be applied AFTER metadata headers ('L' / 'x') are handled.
        idx_pax_apply = body.index("long size = nextPaxSize >= 0 ? nextPaxSize : headerSize;")
        self.assertGreater(idx_pax_apply, idx_x_read)
        self.assertGreater(idx_pax_apply, idx_l_read)

        # PAX size= parsing must reject negative or malformed sizes with IOException.
        self.assertIn("NumberFormatException", body)
        self.assertIn("if (parsedSize < 0)", body)

    def test_parse_tar_octal_rejects_overflow_negative_and_invalid_digits(self):
        body = _extract_method(self.game_download, "private static long parseTarOctal(")
        self.assertIn("throws IOException", body)
        self.assertIn("if (buf[off] != (byte) 0x80)", body)
        self.assertIn("if ((v >>> 55) != 0)", body)
        self.assertIn("if (b < '0' || b > '7')", body)
        self.assertIn("if (v > (Long.MAX_VALUE - digit) / 8)", body)

    def test_run_download_resets_oversized_partial_file(self):
        body = _extract_method(self.game_download, "private static void runDownload(")
        self.assertIn("if (have > size)", body)
        idx_over = body.index("if (have > size)")
        idx_del = body.index("target.delete();", idx_over)
        idx_zero = body.index("have = 0;", idx_over)
        self.assertLess(idx_over, idx_del)
        self.assertLess(idx_del, idx_zero)

    # ---- Finding 4: GameInfo.manifestJson uses -slot-1 suffix ----

    def test_game_info_manifests_use_slot_1_ids_and_valid_json(self):
        # Extract the three concatenated JSON string literals in GameInfo.forContext.
        pattern = re.compile(
            r'"(\{\\"format\\":1.*?)"\s*\+\s*"(\\"saves\\":.*?)"\s*\+\s*"(\\"include\\":.*?)"\s*\+\s*"(\\"exclude\\":.*?\})"',
            re.DOTALL,
        )
        matches = pattern.findall(self.game_info)
        self.assertEqual(len(matches), 3, "Expected 3 Save Relay manifests in GameInfo.java")

        manifests = {}
        for parts in matches:
            raw = "".join(parts).replace('\\"', '"')
            parsed = json.loads(raw)
            manifests[parsed["id"]] = parsed

        self.assertEqual(
            set(manifests.keys()),
            {"uncharted-1-slot-1", "uncharted-2-slot-1", "uncharted-3-slot-1"},
        )
        self.assertEqual(manifests["uncharted-1-slot-1"]["include"], ["SAVEDATA01*/**"])
        self.assertEqual(manifests["uncharted-2-slot-1"]["include"], ["SAVEDATA02*/**"])
        self.assertEqual(manifests["uncharted-3-slot-1"]["include"], ["SAVEDATA03*/**"])
        for m in manifests.values():
            self.assertEqual(m["format"], 1)
            self.assertEqual(m["saves_from"], "launcher")

    # ---- Finding 5: Re-tapping Download reuses active OAuth & guards openOAuthBrowser ----

    def test_dropbox_auth_exposes_active_url_without_restarting(self):
        self.assertIn("private static String activeUrl;", self.dropbox_auth)
        active_body = _extract_method(self.dropbox_auth, "static synchronized String activeUrl()")
        self.assertIn("waiting != null && !waiting.isClosed() && finished < generation && !cancelled", active_body)
        self.assertIn("return activeUrl;", active_body)

        cancel_body = _extract_method(self.dropbox_auth, "static synchronized void cancel(int gen)")
        self.assertIn("activeUrl = null;", cancel_body)

        start_body = _extract_method(self.dropbox_auth, "static synchronized String start(")
        self.assertIn("activeUrl = url;", start_body)
        self.assertIn("activeUrl = null;", start_body)

        # Once a matching OAuth callback is received in serve(), activeUrl must be cleared
        # so re-tapping Download during signInFinish does not reopen a consumed OAuth URL.
        serve_body = _extract_method(self.dropbox_auth, "private static String serve(")
        self.assertIn("activeUrl = null;", serve_body)
        idx_clear = serve_body.index("activeUrl = null;")
        idx_finish = serve_body.index("signInFinish(redirectUrl)")
        self.assertLess(idx_clear, idx_finish)

    def test_home_download_reuses_active_url_and_guards_open_oauth_browser(self):
        self.assertIn("import android.content.ActivityNotFoundException;", self.home)

        browser_body = _extract_method(self.home, "private boolean openOAuthBrowser(String url)")
        self.assertIn("catch (ActivityNotFoundException", browser_body)
        self.assertIn("catch (RuntimeException", browser_body)
        self.assertIn("return false;", browser_body)

        dl_body = _extract_method(self.home, "private void download()")
        running_block = _extract_method(dl_body, "if (GameDownload.running)")
        self.assertIn("DropboxAuth.activeUrl()", running_block)
        self.assertNotIn("DropboxAuth.start(", running_block)
        self.assertIn("abortPendingDownloadAuth();", running_block)

        abort_body = _extract_method(self.home, "private void abortPendingDownloadAuth()")
        self.assertIn("DropboxAuth.cancel(DropboxAuth.current());", abort_body)
        self.assertIn("GameDownload.stopWorker();", abort_body)
        self.assertIn("stopService(new Intent(this, GameDownload.class));", abort_body)

        setup_body = _extract_method(self.home, "private void setUpSync()")
        self.assertIn("if (!openOAuthBrowser(url))", setup_body)
        self.assertIn("DropboxAuth.cancel(gen);", setup_body)
        self.assertIn("stopService(new Intent(this, GameDownload.class));", setup_body)

    # ---- Finding 6: Home.handleSyncResult reads data.action ----

    def test_home_handle_sync_result_reads_action_and_handles_conflict_held_offline(self):
        opt_body = _extract_method(self.home, "private static String optText(")
        self.assertIn("obj.isNull(key)", opt_body)

        body = _extract_method(self.home, "private void handleSyncResult(")
        self.assertIn('res != null && res.optBoolean("ok")', body)
        self.assertIn('optText(data, "action")', body)
        self.assertIn('optText(held, "device")', body)
        self.assertIn('optText(held, "since")', body)
        self.assertIn('if ("conflict".equals(action))', body)
        self.assertIn("showConflictDialog(launchAfter);", body)
        self.assertIn('if ("held".equals(action))', body)
        self.assertIn("Game Open Elsewhere", body)
        self.assertIn('if ("offline".equals(action))', body)
        for expected_action in ('"pulled"', '"pushed"', '"noop"', '"up_to_date"', '"adopted"', '"empty"'):
            self.assertIn(expected_action, body)

        # Held branch must return without launching NativeActivity.
        held_block = _extract_method(body, 'if ("held".equals(action))')
        self.assertNotIn("NativeActivity.class", held_block)
        self.assertIn("return;", held_block)

        # Conflict branch must return without launching NativeActivity.
        conflict_block = _extract_method(body, 'if ("conflict".equals(action))')
        self.assertNotIn("NativeActivity.class", conflict_block)
        self.assertIn("return;", conflict_block)

    def test_home_abort_and_tick_clear_stale_progress_ui(self):
        abort_body = _extract_method(self.home, "private void abortPendingDownloadAuth()")
        self.assertIn("progress.setVisibility(View.GONE)", abort_body)
        self.assertIn("bar.setVisibility(View.GONE)", abort_body)

        dl_body = _extract_method(self.home, "private void download()")
        self.assertIn("authGen = DropboxAuth.current();", dl_body)
        self.assertIn("DropboxAuth.cancel(authGen);", dl_body)

        tick_body = _extract_method(self.home, "private void tick()")
        self.assertIn("progress.setVisibility(View.GONE);", tick_body)
        self.assertIn("bar.setVisibility(View.GONE);", tick_body)


if __name__ == "__main__":
    unittest.main()
