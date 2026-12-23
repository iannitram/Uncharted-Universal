# SPDX-License-Identifier: BSD-2-Clause
# Teaching guide — What it does: Wave 19 regression tests for Issue #1032 (SharedTokenProvider permission/signature, Relay Keystore AES-GCM, post-session Relay.pushSaves).
# How it fits: Run via python3 -m unittest -v android/test_wave19_keystore_provider_push.py.
# What to read next: android/apk/java/org/uncharted/universal/SharedTokenProvider.java, Relay.java, GameActivity.java, and Home.java.
"""Wave 19 Neon regression tests for GitHub Issue #1032."""

from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_TEMPLATE = REPO_ROOT / "android" / "apk" / "AndroidManifest.xml.in"
JAVA_DIR = REPO_ROOT / "android" / "apk" / "java" / "org" / "uncharted" / "universal"

SHARED_TOKEN_PROVIDER = JAVA_DIR / "SharedTokenProvider.java"
RELAY = JAVA_DIR / "Relay.java"
GAME_ACTIVITY = JAVA_DIR / "GameActivity.java"
HOME = JAVA_DIR / "Home.java"

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
CANONICAL_PERM = "org.uncharted.universal.permission.READ_SHARED_TOKEN"
GAMES = ("u1", "u2", "u3")
APP_LABELS = {"u1": "Uncharted 1", "u2": "Uncharted 2", "u3": "Uncharted 3"}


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


class Wave19KeystoreProviderPushTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.provider_src = SHARED_TOKEN_PROVIDER.read_text(encoding="utf-8")
        cls.relay_src = RELAY.read_text(encoding="utf-8")
        cls.game_activity_src = GAME_ACTIVITY.read_text(encoding="utf-8")
        cls.home_src = HOME.read_text(encoding="utf-8")
        template = MANIFEST_TEMPLATE.read_text(encoding="utf-8")
        cls.manifests = {
            game: ET.fromstring(
                template.replace("@PACKAGE_NAME@", f"org.uncharted.universal.{game}")
                .replace("@APP_LABEL@", APP_LABELS[game])
                .replace("@GAME_ID@", game)
            )
            for game in GAMES
        }

    # ---- Structural sanity ----

    def test_java_files_have_balanced_delimiters(self):
        pairs = {"}": "{", ")": "(", "]": "["}
        for path in (SHARED_TOKEN_PROVIDER, RELAY, GAME_ACTIVITY, HOME):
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

    def test_java_files_stay_java8_compatible(self):
        # build_apks.sh compiles with javac -source 8 -target 8.
        forbidden = ("Files.writeString(", "Files.readString(", "List.of(", "Map.of(")
        for path in (SHARED_TOKEN_PROVIDER, RELAY, GAME_ACTIVITY, HOME):
            src = path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, src, f"Java 9+ API {token} found in {path.name}")

    # ---- Defect 1: SharedTokenProvider permission & signature enforcement ----

    def test_all_manifests_declare_signature_permission_and_protect_provider(self):
        for game, root in self.manifests.items():
            # 1. Custom <permission> with protectionLevel="signature"
            perms = [
                el
                for el in root.findall("permission")
                if el.attrib.get(f"{ANDROID_NS}name") == CANONICAL_PERM
            ]
            self.assertEqual(
                len(perms), 1, f"{game}: missing custom <permission> {CANONICAL_PERM}"
            )
            self.assertEqual(
                perms[0].attrib.get(f"{ANDROID_NS}protectionLevel"),
                "signature",
                f"{game}: custom permission must use protectionLevel='signature'",
            )

            # 2. Matching <uses-permission> so sibling APKs can query each other
            uses_perms = [
                el.attrib.get(f"{ANDROID_NS}name")
                for el in root.findall("uses-permission")
            ]
            self.assertIn(
                CANONICAL_PERM,
                uses_perms,
                f"{game}: missing <uses-permission> for {CANONICAL_PERM}",
            )

            # 3. <provider> has android:permission set to the custom permission
            app = root.find("application")
            self.assertIsNotNone(app, f"{game}: missing <application>")
            providers = [
                el
                for el in app.findall("provider")
                if el.attrib.get(f"{ANDROID_NS}name")
                == "org.uncharted.universal.SharedTokenProvider"
            ]
            self.assertEqual(
                len(providers), 1, f"{game}: expected exactly one SharedTokenProvider"
            )
            provider = providers[0]
            self.assertEqual(
                provider.attrib.get(f"{ANDROID_NS}authorities"),
                f"org.uncharted.universal.{game}.saverelay.token",
            )
            self.assertEqual(
                provider.attrib.get(f"{ANDROID_NS}permission"),
                CANONICAL_PERM,
                f"{game}: SharedTokenProvider missing android:permission={CANONICAL_PERM}",
            )

    def test_shared_token_provider_enforces_signature_permission_and_read_only(self):
        self.assertIn(f'READ_PERMISSION = "{CANONICAL_PERM}"', self.provider_src)

        enforce_body = _extract_method(
            self.provider_src, "private static void enforceAuthorizedCaller("
        )
        self.assertIn("Binder.getCallingUid()", enforce_body)
        self.assertIn("Process.myUid()", enforce_body)
        self.assertIn("checkSignatures(myUid, callingUid)", enforce_body)
        self.assertIn("PackageManager.SIGNATURE_MATCH", enforce_body)
        self.assertIn("checkCallingPermission(READ_PERMISSION)", enforce_body)
        self.assertIn("PackageManager.PERMISSION_GRANTED", enforce_body)
        self.assertIn("throw new SecurityException(", enforce_body)

        query_body = _extract_method(self.provider_src, "public Cursor query(")
        idx_enforce = query_body.index("enforceAuthorizedCaller(ctx);")
        idx_clear = query_body.index("Binder.clearCallingIdentity()")
        idx_relay = query_body.index("Relay.dropboxRefresh(ctx)")
        idx_restore = query_body.index("Binder.restoreCallingIdentity(")
        self.assertLess(
            idx_enforce,
            idx_clear,
            "query() must enforce caller authorization before clearing binder identity",
        )
        self.assertLess(
            idx_clear,
            idx_relay,
            "query() must clear binder identity before reading Keystore credentials",
        )
        self.assertLess(
            idx_relay,
            idx_restore,
            "query() must restore binder identity in finally after reading credentials",
        )

        for method_sig in (
            "public Uri insert(",
            "public int delete(",
            "public int update(",
        ):
            body = _extract_method(self.provider_src, method_sig)
            self.assertIn("enforceAuthorizedCaller(getContext());", body)
            self.assertIn("throw new UnsupportedOperationException(", body)

    # ---- Defect 2: Relay.java AndroidKeyStore AES-256-GCM credential storage ----

    def test_relay_uses_android_keystore_aes_256_gcm(self):
        self.assertIn('KEYSTORE_PROVIDER = "AndroidKeyStore"', self.relay_src)
        self.assertIn('CIPHER_TRANSFORMATION = "AES/GCM/NoPadding"', self.relay_src)
        self.assertIn("KEY_SIZE_BITS = 256", self.relay_src)
        self.assertIn("GCM_TAG_BITS = 128", self.relay_src)

        key_body = _extract_method(
            self.relay_src, "private static SecretKey getOrCreateSecretKey()"
        )
        self.assertIn("KeyStore.getInstance(KEYSTORE_PROVIDER)", key_body)
        self.assertIn(
            "KeyGenerator.getInstance(\n                    KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER)",
            key_body,
        )
        self.assertIn("new KeyGenParameterSpec.Builder(", key_body)
        self.assertIn("KeyProperties.BLOCK_MODE_GCM", key_body)
        self.assertIn("KeyProperties.ENCRYPTION_PADDING_NONE", key_body)
        self.assertIn(".setKeySize(KEY_SIZE_BITS)", key_body)
        self.assertIn(".setRandomizedEncryptionRequired(true)", key_body)

        enc_body = _extract_method(
            self.relay_src, "private static byte[] encryptCredential("
        )
        self.assertIn("Cipher.getInstance(CIPHER_TRANSFORMATION)", enc_body)
        self.assertIn("cipher.init(Cipher.ENCRYPT_MODE, key)", enc_body)
        self.assertIn("cipher.updateAAD(", enc_body)
        self.assertIn("cipher.getIV()", enc_body)
        self.assertIn("framed.write(CRED_MAGIC)", enc_body)

        dec_body = _extract_method(
            self.relay_src, "private static byte[] decryptCredential("
        )
        self.assertIn("new GCMParameterSpec(GCM_TAG_BITS, iv)", dec_body)
        self.assertIn("cipher.init(Cipher.DECRYPT_MODE, key,", dec_body)
        self.assertIn("cipher.updateAAD(", dec_body)

    def test_relay_cred_set_writes_framed_ciphertext_atomically_with_0600(self):
        set_body = _extract_method(self.relay_src, "static boolean credSet(")
        self.assertIn("encryptCredential(account, plaintext)", set_body)
        self.assertIn("out.write(framed);", set_body)
        self.assertNotIn("out.write(secret.getBytes(", set_body)
        self.assertIn("out.getFD().sync();", set_body)
        self.assertIn("applyPrivateFilePermissions(tmp);", set_body)
        self.assertIn("StandardCopyOption.ATOMIC_MOVE", set_body)
        self.assertIn("Arrays.fill(plaintext, (byte) 0);", set_body)

        perm_body = _extract_method(
            self.relay_src, "private static void applyPrivateFilePermissions("
        )
        self.assertIn("Os.chmod(f.getAbsolutePath(), 0600)", perm_body)

    def test_relay_cred_get_rejects_and_removes_legacy_plaintext_safely(self):
        get_body = _extract_method(self.relay_src, "static byte[] credGet(")
        self.assertIn("if (!hasCredMagic(raw))", get_body)
        self.assertIn("f.delete();", get_body)
        self.assertIn("return decryptCredential(account, raw);", get_body)
        # Ensure neither raw bytes nor secret material are logged.
        self.assertNotIn("new String(raw", get_body)

    def test_relay_synchronizes_pull_and_push_saves(self):
        pull_body = _extract_method(self.relay_src, "static JSONObject pullSaves(")
        push_body = _extract_method(self.relay_src, "static JSONObject pushSaves(")
        self.assertIn("synchronized (SYNC_LOCK)", pull_body)
        self.assertIn("synchronized (SYNC_LOCK)", push_body)

    # ---- Defect 3: Relay.pushSaves wired on NativeActivity exit ----

    def test_all_manifests_register_game_activity_with_native_lib_metadata(self):
        for game, root in self.manifests.items():
            app = root.find("application")
            self.assertIsNotNone(app, f"{game}: missing <application>")
            activities = app.findall("activity")
            names = [el.attrib.get(f"{ANDROID_NS}name") for el in activities]
            self.assertIn(
                "org.uncharted.universal.GameActivity",
                names,
                f"{game}: manifest must register org.uncharted.universal.GameActivity",
            )
            self.assertNotIn(
                "android.app.NativeActivity",
                names,
                f"{game}: manifest should use GameActivity instead of bare NativeActivity",
            )
            game_act = next(
                el
                for el in activities
                if el.attrib.get(f"{ANDROID_NS}name")
                == "org.uncharted.universal.GameActivity"
            )
            lib_meta = [
                m
                for m in game_act.findall("meta-data")
                if m.attrib.get(f"{ANDROID_NS}name") == "android.app.lib_name"
            ]
            self.assertEqual(len(lib_meta), 1)
            self.assertEqual(
                lib_meta[0].attrib.get(f"{ANDROID_NS}value"),
                "uncharted_android_apk",
            )

    def test_game_activity_pushes_saves_on_exit_without_blocking_ui(self):
        self.assertIn("public class GameActivity extends NativeActivity", self.game_activity_src)
        self.assertIn("AtomicBoolean", self.game_activity_src)

        stop_body = _extract_method(self.game_activity_src, "protected void onStop()")
        self.assertIn("if (isFinishing())", stop_body)
        self.assertIn("triggerPostSessionSavePush();", stop_body)

        destroy_body = _extract_method(
            self.game_activity_src, "protected void onDestroy()"
        )
        self.assertIn("if (!isChangingConfigurations())", destroy_body)
        self.assertIn("triggerPostSessionSavePush();", destroy_body)
        self.assertIn("super.onDestroy();", destroy_body)

        claim_body = _extract_method(
            self.game_activity_src, "static boolean claimPostSessionPush()"
        )
        self.assertIn("pushedOnExit.compareAndSet(false, true)", claim_body)

        push_body = _extract_method(
            self.game_activity_src, "private void triggerPostSessionSavePush()"
        )
        self.assertIn("pushedOnExit.compareAndSet(false, true)", push_body)
        self.assertIn("new Thread(", push_body)
        self.assertIn("Relay.state(appCtx) != Relay.ON", push_body)
        self.assertIn("Relay.pushSaves(appCtx, game, null)", push_body)
        self.assertIn("catch (Throwable", push_body)

    def test_home_launches_game_activity_for_result_and_pushes_saves_on_return(self):
        self.assertNotIn("NativeActivity.class", self.home_src)
        self.assertIn("REQ_GAME_SESSION", self.home_src)

        start_body = _extract_method(self.home_src, "private void startGameActivity()")
        self.assertIn(
            "startActivityForResult(new Intent(this, GameActivity.class), REQ_GAME_SESSION);",
            start_body,
        )

        result_body = _extract_method(self.home_src, "protected void onActivityResult(")
        self.assertIn("req == REQ_GAME_SESSION", result_body)
        self.assertIn("pushSavesAfterSession();", result_body)

        push_body = _extract_method(self.home_src, "private void pushSavesAfterSession()")
        self.assertIn("Relay.state(this) != Relay.ON", push_body)
        self.assertIn("GameActivity.claimPostSessionPush()", push_body)
        self.assertIn("new Thread(", push_body)
        self.assertIn("Relay.pushSaves(this, game, null)", push_body)
        self.assertIn("handlePushResult(res)", push_body)

        import_body = _extract_method(
            self.relay_src, "static boolean importSharedTokenIfNeeded("
        )
        idx_cred_set = import_body.index('if (!credSet(f, "dropbox:" + effectiveUser, sharedRefresh))')
        idx_cfg_write = import_body.index("new FileOutputStream(cfg)")
        self.assertLess(
            idx_cred_set,
            idx_cfg_write,
            "importSharedTokenIfNeeded must store encrypted credentials before writing config.json",
        )


if __name__ == "__main__":
    unittest.main()
