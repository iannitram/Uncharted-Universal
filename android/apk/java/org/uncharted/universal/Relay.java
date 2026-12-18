// Teaching guide — What it does: Java Save Relay client managing Keystore-encrypted credential files, shared sibling tokens, OAuth setup, and `pullSaves`/`pushSaves`.
// How it fits: Called by CLI/launcher/build entry points; coordinates with standard library / OS primitives.
// What to read next: android/scripts/build_apks.sh and android/driver_loader.h.
package org.uncharted.universal;

import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Process;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.system.Os;

import org.json.JSONObject;
import org.saverelay.SaveRelay;
import org.saverelay.SaveRelayHost;
import org.saverelay.SaveRelayResponse;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class Relay {
    static final int OFF = 0;
    static final int ON = 1;
    static final int SIGN_IN_AGAIN = 2;
    static final int BROKEN = 3;

    static final String DOWNLOAD_ACCOUNT = "download:dropbox";
    static volatile String lastHttpError;

    private static final String KEYSTORE_PROVIDER = "AndroidKeyStore";
    private static final String KEY_ALIAS = "org.uncharted.universal.relay.cred.v1";
    private static final String CIPHER_TRANSFORMATION = "AES/GCM/NoPadding";
    private static final int KEY_SIZE_BITS = 256;
    private static final int GCM_TAG_BITS = 128;
    private static final int GCM_TAG_BYTES = GCM_TAG_BITS / 8;
    private static final int MIN_IV_LEN = 12;
    private static final int MAX_IV_LEN = 32;
    private static final byte[] CRED_MAGIC = new byte[]{'U', 'R', 'C', '1'};

    private static final Object KEY_LOCK = new Object();
    private static final Object SYNC_LOCK = new Object();
    private static SaveRelay relay;

    private Relay() {}

    private static String files(Context c) {
        return c.getApplicationContext().getFilesDir().getAbsolutePath();
    }

    private static void applyPrivateDirPermissions(File dir) {
        try {
            Os.chmod(dir.getAbsolutePath(), 0700);
        } catch (Throwable ignored) {
            //noinspection ResultOfMethodCallIgnored
            dir.setReadable(false, false);
            //noinspection ResultOfMethodCallIgnored
            dir.setReadable(true, true);
            //noinspection ResultOfMethodCallIgnored
            dir.setWritable(false, false);
            //noinspection ResultOfMethodCallIgnored
            dir.setWritable(true, true);
            //noinspection ResultOfMethodCallIgnored
            dir.setExecutable(false, false);
            //noinspection ResultOfMethodCallIgnored
            dir.setExecutable(true, true);
        }
    }

    private static void applyPrivateFilePermissions(File f) {
        try {
            Os.chmod(f.getAbsolutePath(), 0600);
        } catch (Throwable ignored) {
            //noinspection ResultOfMethodCallIgnored
            f.setReadable(false, false);
            //noinspection ResultOfMethodCallIgnored
            f.setReadable(true, true);
            //noinspection ResultOfMethodCallIgnored
            f.setWritable(false, false);
            //noinspection ResultOfMethodCallIgnored
            f.setWritable(true, true);
            //noinspection ResultOfMethodCallIgnored
            f.setExecutable(false, false);
        }
    }

    private static SecretKey getOrCreateSecretKey() throws Exception {
        synchronized (KEY_LOCK) {
            KeyStore ks = KeyStore.getInstance(KEYSTORE_PROVIDER);
            ks.load(null);
            if (ks.containsAlias(KEY_ALIAS)) {
                KeyStore.Entry entry = ks.getEntry(KEY_ALIAS, null);
                if (entry instanceof KeyStore.SecretKeyEntry) {
                    SecretKey existing = ((KeyStore.SecretKeyEntry) entry).getSecretKey();
                    if (existing != null) {
                        return existing;
                    }
                }
                ks.deleteEntry(KEY_ALIAS);
            }
            KeyGenerator kg = KeyGenerator.getInstance(
                    KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER);
            KeyGenParameterSpec spec = new KeyGenParameterSpec.Builder(
                    KEY_ALIAS,
                    KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(KEY_SIZE_BITS)
                    .setRandomizedEncryptionRequired(true)
                    .build();
            kg.init(spec);
            return kg.generateKey();
        }
    }

    private static boolean hasCredMagic(byte[] raw) {
        if (raw == null || raw.length < CRED_MAGIC.length + 1) {
            return false;
        }
        for (int i = 0; i < CRED_MAGIC.length; i++) {
            if (raw[i] != CRED_MAGIC[i]) {
                return false;
            }
        }
        return true;
    }

    private static byte[] encryptCredential(String account, byte[] plaintext) throws Exception {
        SecretKey key = getOrCreateSecretKey();
        Cipher cipher = Cipher.getInstance(CIPHER_TRANSFORMATION);
        cipher.init(Cipher.ENCRYPT_MODE, key);
        cipher.updateAAD(account.getBytes(StandardCharsets.UTF_8));
        byte[] iv = cipher.getIV();
        if (iv == null || iv.length < MIN_IV_LEN || iv.length > MAX_IV_LEN) {
            throw new IllegalStateException("Unexpected GCM IV length");
        }
        byte[] ciphertext = cipher.doFinal(plaintext);
        ByteArrayOutputStream framed = new ByteArrayOutputStream(
                CRED_MAGIC.length + 1 + iv.length + ciphertext.length);
        framed.write(CRED_MAGIC);
        framed.write(iv.length & 0xFF);
        framed.write(iv);
        framed.write(ciphertext);
        return framed.toByteArray();
    }

    private static byte[] decryptCredential(String account, byte[] framed) throws Exception {
        int headerLen = CRED_MAGIC.length + 1;
        if (!hasCredMagic(framed) || framed.length < headerLen + MIN_IV_LEN + GCM_TAG_BYTES) {
            throw new IllegalArgumentException("Malformed credential frame");
        }
        int ivLen = framed[CRED_MAGIC.length] & 0xFF;
        if (ivLen < MIN_IV_LEN || ivLen > MAX_IV_LEN
                || framed.length < headerLen + ivLen + GCM_TAG_BYTES) {
            throw new IllegalArgumentException("Invalid credential IV length");
        }
        byte[] iv = Arrays.copyOfRange(framed, headerLen, headerLen + ivLen);
        byte[] ciphertext = Arrays.copyOfRange(framed, headerLen + ivLen, framed.length);
        SecretKey key = getOrCreateSecretKey();
        Cipher cipher = Cipher.getInstance(CIPHER_TRANSFORMATION);
        cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(GCM_TAG_BITS, iv));
        cipher.updateAAD(account.getBytes(StandardCharsets.UTF_8));
        return cipher.doFinal(ciphertext);
    }

    private static File credFile(String filesRoot, String account) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(account.getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder();
            for (byte b : digest) {
                hex.append(String.format("%02x", b));
            }
            File dir = new File(filesRoot, "relay-creds");
            if (!dir.exists()) {
                //noinspection ResultOfMethodCallIgnored
                dir.mkdirs();
                applyPrivateDirPermissions(dir);
            }
            return new File(dir, hex.toString() + ".cred");
        } catch (Exception e) {
            return new File(filesRoot, "relay-creds/default.cred");
        }
    }

    static byte[] credGet(String filesRoot, String account) {
        if (account == null || account.isEmpty()) return null;
        try {
            File f = credFile(filesRoot, account);
            if (!f.isFile()) return null;
            byte[] raw = Files.readAllBytes(f.toPath());
            if (!hasCredMagic(raw)) {
                // Reject and delete legacy unencrypted credential files; never log secret bytes.
                //noinspection ResultOfMethodCallIgnored
                f.delete();
                android.util.Log.w("UnchartedAPK", "Removed legacy unencrypted credential file; sign-in required");
                return null;
            }
            return decryptCredential(account, raw);
        } catch (Throwable e) {
            android.util.Log.w("UnchartedAPK", "Failed to decrypt credential; sign-in required");
            return null;
        }
    }

    static boolean credSet(String filesRoot, String account, String secret) {
        if (account == null || account.isEmpty() || secret == null) return false;
        byte[] plaintext = secret.getBytes(StandardCharsets.UTF_8);
        File tmp = null;
        try {
            byte[] framed = encryptCredential(account, plaintext);
            File f = credFile(filesRoot, account);
            File parent = f.getParentFile();
            if (parent != null) {
                if (!parent.exists()) {
                    //noinspection ResultOfMethodCallIgnored
                    parent.mkdirs();
                }
                applyPrivateDirPermissions(parent);
            }
            tmp = new File(parent, f.getName() + ".tmp." + Process.myPid() + "." + Thread.currentThread().getId());
            try (FileOutputStream out = new FileOutputStream(tmp)) {
                out.write(framed);
                out.getFD().sync();
            }
            applyPrivateFilePermissions(tmp);
            try {
                Files.move(tmp.toPath(), f.toPath(),
                        StandardCopyOption.REPLACE_EXISTING,
                        StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.REPLACE_EXISTING);
            }
            tmp = null;
            applyPrivateFilePermissions(f);
            return true;
        } catch (Throwable e) {
            android.util.Log.w("UnchartedAPK", "Failed to store encrypted credential");
            return false;
        } finally {
            Arrays.fill(plaintext, (byte) 0);
            if (tmp != null && tmp.exists()) {
                //noinspection ResultOfMethodCallIgnored
                tmp.delete();
            }
        }
    }

    static boolean credDelete(String filesRoot, String account) {
        if (account == null || account.isEmpty()) return true;
        File f = credFile(filesRoot, account);
        return !f.exists() || f.delete();
    }

    static synchronized SaveRelay saveRelay(Context c) {
        if (relay == null) {
            String f = files(c);
            new File(f, "relay-data").mkdirs();
            new File(f, "relay-config").mkdirs();
            relay = new SaveRelay(f, f + "/relay-data", f + "/relay-config", null, new Host(f));
        }
        return relay;
    }

    private static File configFile(Context c) {
        return new File(files(c), "relay-config/save-relay/config.json");
    }

    static String user(Context c) {
        try {
            File f = configFile(c);
            if (!f.isFile()) return null;
            JSONObject config = new JSONObject(new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8));
            if (!"dropbox".equals(config.optString("server"))) return null;
            String user = config.optString("user");
            return user.isEmpty() ? null : user;
        } catch (Exception e) {
            return null;
        }
    }

    private static String account(Context c) {
        String u = user(c);
        return (u == null || u.isEmpty()) ? null : "dropbox:" + u;
    }

    static boolean importSharedTokenIfNeeded(Context c) {
        String existing = dropboxRefresh(c);
        if (existing != null && !existing.isEmpty() && state(c) == ON) {
            return false;
        }
        final String selfAuthority = c.getPackageName() + ".saverelay.token";
        final String[] peerAuthorities = {
                "org.uncharted.universal.u1.saverelay.token",
                "org.uncharted.universal.u2.saverelay.token",
                "org.uncharted.universal.u3.saverelay.token",
                "io.github.acnhrecomp.saverelay.token",
        };
        for (String auth : peerAuthorities) {
            if (selfAuthority.equals(auth)) continue;
            Uri uri = Uri.parse("content://" + auth + "/dropbox");
            try (Cursor cur = c.getContentResolver().query(uri, null, null, null, null)) {
                if (cur != null && cur.moveToFirst()) {
                    int userIdx = cur.getColumnIndex("user");
                    int tokIdx = cur.getColumnIndex("refresh_token");
                    String sharedUser = userIdx >= 0 ? cur.getString(userIdx) : "";
                    String sharedRefresh = tokIdx >= 0 ? cur.getString(tokIdx) : "";
                    if (sharedRefresh != null && !sharedRefresh.isEmpty()) {
                        String effectiveUser = (sharedUser == null || sharedUser.isEmpty()) ? "shared" : sharedUser;
                        String f = files(c);
                        if (!credSet(f, "dropbox:" + effectiveUser, sharedRefresh)) {
                            continue;
                        }
                        credSet(f, DOWNLOAD_ACCOUNT, sharedRefresh);
                        File cfg = configFile(c);
                        File parent = cfg.getParentFile();
                        if (parent != null) parent.mkdirs();
                        JSONObject json = new JSONObject();
                        json.put("server", "dropbox");
                        json.put("user", effectiveUser);
                        json.put("device", "Android");
                        try (FileOutputStream out = new FileOutputStream(cfg)) {
                            out.write(json.toString().getBytes(StandardCharsets.UTF_8));
                        }
                        android.util.Log.i("UnchartedAPK", "Imported shared Dropbox token from " + auth);
                        return true;
                    }
                }
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    static int state(Context c) {
        File f = configFile(c);
        if (!f.isFile()) return OFF;
        try {
            JSONObject config = new JSONObject(new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8));
            String server = config.optString("server");
            if (server.isEmpty()) return OFF;
            if (!"dropbox".equals(server)) return BROKEN;
            String user = config.optString("user");
            if (user.isEmpty()) return SIGN_IN_AGAIN;
            byte[] tok = credGet(files(c), "dropbox:" + user);
            boolean hasTok = tok != null && tok.length > 0;
            if (tok != null) Arrays.fill(tok, (byte) 0);
            return hasTok ? ON : SIGN_IN_AGAIN;
        } catch (Exception e) {
            return BROKEN;
        }
    }

    static String dropboxRefresh(Context c) {
        String f = files(c);
        String acct = account(c);
        if (acct != null) {
            byte[] secret = credGet(f, acct);
            if (secret != null && secret.length > 0) {
                return new String(secret, StandardCharsets.UTF_8);
            }
        }
        byte[] dlSecret = credGet(f, DOWNLOAD_ACCOUNT);
        return (dlSecret != null && dlSecret.length > 0)
                ? new String(dlSecret, StandardCharsets.UTF_8)
                : null;
    }

    static void signedIn(Context c) {
        String acct = account(c);
        if (acct == null) return;
        byte[] tok = credGet(files(c), acct);
        if (tok != null && tok.length > 0) {
            credSet(files(c), DOWNLOAD_ACCOUNT, new String(tok, StandardCharsets.UTF_8));
        }
    }

    static void dropDropboxToken(Context c) {
        String f = files(c);
        String acct = account(c);
        if (acct != null) credDelete(f, acct);
        credDelete(f, DOWNLOAD_ACCOUNT);
    }

    static boolean turnOff(Context c) {
        String f = files(c);
        String acct = account(c);
        if (acct != null) {
            byte[] tok = credGet(f, acct);
            if (tok != null && tok.length > 0) {
                credSet(f, DOWNLOAD_ACCOUNT, new String(tok, StandardCharsets.UTF_8));
            }
            credDelete(f, acct);
        }
        File cfg = configFile(c);
        return !cfg.exists() || cfg.delete();
    }

    static boolean signOut(Context c) {
        dropDropboxToken(c);
        File cfg = configFile(c);
        return !cfg.exists() || cfg.delete();
    }

    static JSONObject pullSaves(Context c, GameInfo game, String resolve) {
        synchronized (SYNC_LOCK) {
            try {
                String raw = saveRelay(c).pull(game.manifestJson, game.savesDir(c).getAbsolutePath(), resolve);
                return new JSONObject(raw);
            } catch (Exception e) {
                return errorEnvelope(e);
            }
        }
    }

    static JSONObject pushSaves(Context c, GameInfo game, String resolve) {
        synchronized (SYNC_LOCK) {
            try {
                String raw = saveRelay(c).push(game.manifestJson, game.savesDir(c).getAbsolutePath(), resolve);
                return new JSONObject(raw);
            } catch (Exception e) {
                return errorEnvelope(e);
            }
        }
    }

    private static JSONObject errorEnvelope(Exception e) {
        JSONObject out = new JSONObject();
        try {
            out.put("ok", false);
            JSONObject err = new JSONObject();
            err.put("message", e.getMessage() == null ? e.toString() : e.getMessage());
            out.put("error", err);
        } catch (Exception ignored) {
        }
        return out;
    }

    private static final class Host implements SaveRelayHost {
        private final String files;

        Host(String files) {
            this.files = files;
        }

        @Override
        public byte[] credentialGet(String account) {
            return credGet(files, account);
        }

        @Override
        public boolean credentialSet(String account, String secret) {
            return credSet(files, account, secret);
        }

        @Override
        public boolean credentialDelete(String account) {
            return credDelete(files, account);
        }

        @Override
        public byte[] http(String method, String url, String headers, byte[] body, long maxResponseBytes) {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(20000);
                c.setReadTimeout(60000);
                c.setInstanceFollowRedirects(false);
                c.setRequestMethod(method);
                boolean contentType = false, encoding = false;
                if (headers != null) {
                    for (String line : headers.split("\n")) {
                        int colon = line.indexOf(':');
                        if (colon <= 0) continue;
                        String name = line.substring(0, colon).trim();
                        String value = line.substring(colon + 1).trim();
                        if (name.equalsIgnoreCase("Content-Length") || name.equalsIgnoreCase("Host")) continue;
                        if (name.equalsIgnoreCase("Content-Type")) contentType = true;
                        if (name.equalsIgnoreCase("Accept-Encoding")) encoding = true;
                        c.setRequestProperty(name, value);
                    }
                }
                if (method.equalsIgnoreCase("POST") && !contentType) {
                    c.setRequestProperty("Content-Type", "application/octet-stream");
                }
                if (!encoding) {
                    c.setRequestProperty("Accept-Encoding", "identity");
                }
                if (body != null && body.length > 0) {
                    c.setDoOutput(true);
                    c.setFixedLengthStreamingMode(body.length);
                    try (OutputStream o = c.getOutputStream()) {
                        o.write(body);
                    }
                }
                int status = c.getResponseCode();
                StringBuilder lines = new StringBuilder();
                for (Map.Entry<String, List<String>> h : c.getHeaderFields().entrySet()) {
                    if (h.getKey() == null) continue;
                    for (String v : h.getValue()) {
                        lines.append(h.getKey()).append(": ").append(v).append('\n');
                    }
                }
                InputStream in = status < 400 ? c.getInputStream() : c.getErrorStream();
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                if (in != null) {
                    byte[] buf = new byte[16384];
                    int n;
                    while ((n = in.read(buf)) > 0) {
                        out.write(buf, 0, n);
                        if (maxResponseBytes > 0 && out.size() > maxResponseBytes) {
                            lastHttpError = "the answer is over " + maxResponseBytes + " bytes (" + method + " "
                                    + url.replaceAll("\\?.*", "") + ")";
                            return null;
                        }
                    }
                    in.close();
                }
                return new SaveRelayResponse(status, lines.toString(), out.toByteArray()).toWire();
            } catch (Throwable e) {
                String where = method + " " + url.replaceAll("\\?.*", "");
                lastHttpError = e.getClass().getSimpleName()
                        + (e.getMessage() == null ? "" : ": " + e.getMessage())
                        + " (" + where + ")";
                android.util.Log.w("UnchartedAPK", "relay http " + where + " failed", e);
                return null;
            } finally {
                if (c != null) c.disconnect();
            }
        }
    }
}
