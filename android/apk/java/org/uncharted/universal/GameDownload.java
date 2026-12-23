// Teaching guide — What it does: Foreground Android Service downloading and untarring `game.tar` with HTTP `Range` resume (`#852` migrates to `save-relay`).
// How it fits: Called by CLI/launcher/build entry points; coordinates with standard library / OS primitives.
// What to read next: android/scripts/build_apks.sh and android/driver_loader.h.
package org.uncharted.universal;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

public class GameDownload extends Service {
    static final String EXTRA_AUTH_ONLY = "auth_only";
    static final String CHANNEL = "download";
    static final int NOTE = 1;
    static final int DONE_NOTE = 2;
    private static final int JOB_ID = 704;
    private static final long MAX_TAR_METADATA_BYTES = 1024L * 1024L;

    static volatile boolean running;
    static volatile long done;
    static volatile long total;
    static volatile String status = "";
    static volatile String error;
    static volatile boolean finished;

    interface ProgressSink {
        void onProgress(String text, long done, long total);
        void onFinish(String fail);
    }

    static final class Fatal extends Exception {
        Fatal(String m) {
            super(m);
        }
    }

    private static Thread worker;
    private static volatile PowerManager.WakeLock sharedWake;
    private static volatile ProgressSink activeSink;

    static boolean downloaded(Context c) {
        return GameInfo.forContext(c).isInstalled(c);
    }

    static void ensureChannel(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(
                    new NotificationChannel(CHANNEL, "Game download", NotificationManager.IMPORTANCE_LOW));
        }
    }

    static void start(Context c) {
        c.startForegroundService(new Intent(c, GameDownload.class));
    }

    static void startAuthKeepAlive(Context c) {
        c.startForegroundService(new Intent(c, GameDownload.class).putExtra(EXTRA_AUTH_ONLY, true));
    }

    static void startWorker(Context c, ProgressSink sink) {
        final Context appCtx = c.getApplicationContext();
        synchronized (GameDownload.class) {
            activeSink = sink;
            if (worker == null || !worker.isAlive()) {
                running = true;
                finished = false;
                error = null;
                if (sharedWake == null) {
                    PowerManager pm = appCtx.getSystemService(PowerManager.class);
                    if (pm != null) {
                        sharedWake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "uncharted:download");
                    }
                }
                if (sharedWake != null && !sharedWake.isHeld()) {
                    sharedWake.acquire();
                }
                worker = new Thread(() -> runDownload(appCtx), "game-download");
                worker.start();
            }
        }
    }

    static void stopWorker() {
        synchronized (GameDownload.class) {
            if (worker != null) worker.interrupt();
        }
        running = false;
        releaseWake();
    }

    private static void releaseWake() {
        try {
            if (sharedWake != null && sharedWake.isHeld()) sharedWake.release();
        } catch (Exception ignored) {
        }
    }

    static Notification buildNote(Context c, String text, long cur, long max) {
        GameInfo game = GameInfo.forContext(c);
        Intent open = new Intent(c, Home.class);
        PendingIntent pi = PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = new Notification.Builder(c, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_sys_download)
                .setContentTitle(game.shortLabel)
                .setContentText(text)
                .setContentIntent(pi)
                .setOngoing(true);
        if (max > 0) {
            b.setProgress(1000, (int) Math.min(1000L, cur * 1000L / max), false);
        } else {
            b.setProgress(0, 0, true);
        }
        return b.build();
    }

    static void postDoneNotification(Context c, String fail) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm == null) return;
        GameInfo game = GameInfo.forContext(c);
        Intent open = new Intent(c, Home.class);
        PendingIntent pi = PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_IMMUTABLE);
        Notification note = new Notification.Builder(c, CHANNEL)
                .setSmallIcon(fail == null ? android.R.drawable.stat_sys_download_done : android.R.drawable.stat_notify_error)
                .setContentTitle(game.shortLabel)
                .setContentText(fail == null ? "Game files ready to play" : fail)
                .setContentIntent(pi)
                .setAutoCancel(true)
                .build();
        nm.notify(DONE_NOTE, note);
    }

    private static void updateStatus(String msg, long cur, long max) {
        status = msg;
        done = cur;
        total = max;
        ProgressSink sink = activeSink;
        if (sink != null) sink.onProgress(msg, cur, max);
    }

    private static void runDownload(Context ctx) {
        String fail = null;
        try {
            if (!DropboxAuth.signedIn(ctx)) {
                updateStatus("Waiting for Dropbox sign-in in browser...", 0, 0);
                String authErr = DropboxAuth.await(DropboxAuth.current());
                if (authErr != null) {
                    throw new Fatal("Dropbox sign-in: " + authErr);
                }
            }
            GameInfo game = GameInfo.forContext(ctx);
            updateStatus("Fetching manifest from Dropbox...", 0, 0);
            byte[] manifestBytes = fetchDropbox(ctx, game.remoteDir + "/manifest.json", null, 0, 0);
            JSONObject manifest = new JSONObject(new String(manifestBytes, StandardCharsets.UTF_8));
            JSONArray files = manifest.getJSONArray("files");

            long sum = 0;
            for (int i = 0; i < files.length(); i++) {
                sum += files.getJSONObject(i).optLong("size", 0);
            }
            done = 0;
            total = sum;
            File partial = game.partialDir(ctx);
            File dest = game.gameDir(ctx);
            partial.mkdirs();
            dest.mkdirs();

            long completed = 0;
            for (int i = 0; i < files.length(); i++) {
                JSONObject entry = files.getJSONObject(i);
                String rel = entry.getString("path");
                long size = entry.getLong("size");
                String sha256 = entry.optString("sha256", "");

                File target = new File(partial, rel);
                File parent = target.getParentFile();
                if (parent != null) parent.mkdirs();

                long have = target.isFile() ? target.length() : 0;
                if (have > size) {
                    //noinspection ResultOfMethodCallIgnored
                    target.delete();
                    have = 0;
                }
                done = completed + have;
                if (have < size || size == 0) {
                    updateStatus("Downloading " + rel + " (" + (done / (1024 * 1024)) + " / "
                            + Math.max(1L, sum / (1024 * 1024)) + " MB)", done, sum);
                    fetchDropbox(ctx, game.remoteDir + "/" + rel, target, have, completed);
                }
                if (!sha256.isEmpty()) {
                    updateStatus("Verifying " + rel + "...", sum, sum);
                    if (!sha256Matches(target, sha256)) {
                        //noinspection ResultOfMethodCallIgnored
                        target.delete();
                        throw new Fatal("Checksum mismatch for " + rel + ". Tap Download to retry.");
                    }
                }
                completed += size;
                updateStatus("Verified " + rel, completed, sum);
            }

            for (int i = 0; i < files.length(); i++) {
                String rel = files.getJSONObject(i).getString("path");
                File src = new File(partial, rel);
                if (rel.endsWith(".tar")) {
                    updateStatus("Unpacking " + rel + "...", sum, sum);
                    extractTar(src, dest);
                    //noinspection ResultOfMethodCallIgnored
                    src.delete();
                } else {
                    File out = new File(dest, rel);
                    File outParent = out.getParentFile();
                    if (outParent != null) outParent.mkdirs();
                    if (out.exists()) {
                        //noinspection ResultOfMethodCallIgnored
                        out.delete();
                    }
                    if (!src.renameTo(out)) {
                        throw new IOException("Failed to move " + rel + " into place");
                    }
                }
            }
            try (FileOutputStream out = new FileOutputStream(new File(dest, "manifest.json"))) {
                out.write(manifestBytes);
            }
            try (FileOutputStream out = new FileOutputStream(new File(dest, ".installed"))) {
                out.write("ok\n".getBytes(StandardCharsets.UTF_8));
            }
            finished = true;
            updateStatus("Game files ready", sum, sum);
        } catch (Fatal f) {
            fail = f.getMessage();
        } catch (Throwable e) {
            fail = e.getMessage() == null ? e.toString() : e.getMessage();
        } finally {
            error = fail;
            running = false;
            releaseWake();
            ProgressSink sink = activeSink;
            if (sink != null) sink.onFinish(fail);
        }
    }

    private static byte[] fetchDropbox(Context ctx, String path, File into, long from, long baseDone) throws Exception {
        boolean forceRefresh = false;
        boolean retriedAuth = false;
        boolean retriedRange = false;
        long offset = from;

        while (true) {
            String token = DropboxAuth.access(ctx, forceRefresh);
            forceRefresh = false;
            HttpURLConnection c = (HttpURLConnection)
                    new URL("https://content.dropboxapi.com/2/files/download").openConnection();
            c.setConnectTimeout(20000);
            c.setReadTimeout(60000);
            c.setRequestMethod("POST");
            c.setRequestProperty("Authorization", "Bearer " + token);
            c.setRequestProperty("Dropbox-API-Arg", new JSONObject().put("path", path).toString());
            c.setRequestProperty("Content-Type", "application/octet-stream");
            if (offset > 0) {
                c.setRequestProperty("Range", "bytes=" + offset + "-");
            }
            int code = c.getResponseCode();
            if (code >= 400) {
                InputStream es = c.getErrorStream();
                String body = es == null ? "" : new String(DropboxAuth.readAll(es), StandardCharsets.UTF_8);
                c.disconnect();
                if (code == 409 && body.contains("not_found")) {
                    throw new Fatal("The game files are not in Dropbox yet (" + path.substring(1)
                            + " in Save Relay's Dropbox app folder).");
                }
                if (code == 401) {
                    if (!retriedAuth) {
                        retriedAuth = true;
                        forceRefresh = true;
                        continue;
                    }
                    DropboxAuth.signOut(ctx);
                    throw new Fatal("Dropbox refused the sign-in. Sign in again.");
                }
                if (code == 416 && into != null && offset > 0 && !retriedRange) {
                    //noinspection ResultOfMethodCallIgnored
                    into.delete();
                    offset = 0;
                    retriedRange = true;
                    done = baseDone;
                    updateStatus("Downloading " + into.getName() + " (" + (done / (1024 * 1024))
                            + " / " + Math.max(1L, total / (1024 * 1024)) + " MB)", done, total);
                    continue;
                }
                throw new Fatal("Dropbox answered " + code + (body.isEmpty() ? "" : ": " + body));
            }
            if (into == null) {
                byte[] data = DropboxAuth.readAll(c.getInputStream());
                c.disconnect();
                return data;
            }
            boolean append = offset > 0 && code == 206;
            if (!append) {
                done = baseDone;
                if (offset > 0) {
                    updateStatus("Downloading " + into.getName() + " (" + (done / (1024 * 1024))
                            + " / " + Math.max(1L, total / (1024 * 1024)) + " MB)", done, total);
                }
            }
            try (InputStream in = c.getInputStream();
                 FileOutputStream out = new FileOutputStream(into, append)) {
                byte[] buf = new byte[65536];
                int n;
                long lastNotify = done;
                String label = into.getName();
                while ((n = in.read(buf)) > 0) {
                    if (Thread.currentThread().isInterrupted()) {
                        throw new Fatal("Download cancelled");
                    }
                    out.write(buf, 0, n);
                    done += n;
                    if (done - lastNotify >= 2L * 1024 * 1024) {
                        lastNotify = done;
                        updateStatus("Downloading " + label + " (" + (done / (1024 * 1024))
                                + " / " + Math.max(1L, total / (1024 * 1024)) + " MB)", done, total);
                    }
                }
            } finally {
                c.disconnect();
            }
            return null;
        }
    }

    private static void extractTar(File tarFile, File destDir) throws IOException {
        String destCanonical = destDir.getCanonicalPath() + File.separator;
        byte[] header = new byte[512];
        byte[] buf = new byte[65536];
        String nextLongName = null;
        long nextPaxSize = -1;

        try (FileInputStream in = new FileInputStream(tarFile)) {
            while (readFullyOrEof(in, header, 512)) {
                boolean allZero = true;
                for (byte b : header) {
                    if (b != 0) {
                        allZero = false;
                        break;
                    }
                }
                if (allZero) break;

                String name = parseTarString(header, 0, 100);
                String prefix = parseTarString(header, 345, 155);
                if (!prefix.isEmpty()) {
                    name = prefix + "/" + name;
                }
                long headerSize = parseTarOctal(header, 124, 12);
                if (headerSize < 0) {
                    throw new IOException("Invalid negative tar entry size: " + headerSize);
                }
                byte type = header[156];

                if (type == 'L') {
                    if (headerSize > MAX_TAR_METADATA_BYTES) {
                        throw new IOException("Tar longname header exceeds limit: " + headerSize);
                    }
                    byte[] nameBytes = readExactBytes(in, (int) headerSize);
                    skipTarPadding(in, headerSize);
                    nextLongName = trimNulls(nameBytes);
                    continue;
                }
                if (type == 'x') {
                    if (headerSize > MAX_TAR_METADATA_BYTES) {
                        throw new IOException("Tar PAX header exceeds limit: " + headerSize);
                    }
                    byte[] paxBytes = readExactBytes(in, (int) headerSize);
                    skipTarPadding(in, headerSize);
                    String pax = new String(paxBytes, StandardCharsets.UTF_8);
                    for (String line : pax.split("\n")) {
                        int sp = line.indexOf(' ');
                        if (sp <= 0) continue;
                        String kv = line.substring(sp + 1);
                        if (kv.startsWith("path=")) nextLongName = kv.substring(5);
                        else if (kv.startsWith("size=")) {
                            long parsedSize;
                            try {
                                parsedSize = Long.parseLong(kv.substring(5));
                            } catch (NumberFormatException e) {
                                throw new IOException("Invalid tar PAX size: " + kv.substring(5), e);
                            }
                            if (parsedSize < 0) {
                                throw new IOException("Invalid negative tar PAX size: " + parsedSize);
                            }
                            nextPaxSize = parsedSize;
                        }
                    }
                    continue;
                }

                long size = nextPaxSize >= 0 ? nextPaxSize : headerSize;
                if (size < 0) {
                    throw new IOException("Invalid negative tar entry size: " + size);
                }

                if (nextLongName != null) {
                    name = nextLongName;
                }
                nextLongName = null;
                nextPaxSize = -1;

                while (name.startsWith("./")) name = name.substring(2);
                while (name.startsWith("/")) name = name.substring(1);
                if (name.isEmpty() || ".".equals(name)) {
                    skipFully(in, size);
                    skipTarPadding(in, size);
                    continue;
                }

                File out = new File(destDir, name);
                String outCanonical = out.getCanonicalPath();
                if (!outCanonical.startsWith(destCanonical)) {
                    throw new IOException("Blocked tar path traversal: " + name);
                }

                if (type == '5') {
                    //noinspection ResultOfMethodCallIgnored
                    out.mkdirs();
                    skipFully(in, size);
                } else if (type == '0' || type == 0) {
                    File parent = out.getParentFile();
                    if (parent != null) parent.mkdirs();
                    try (FileOutputStream fos = new FileOutputStream(out)) {
                        long rem = size;
                        while (rem > 0) {
                            int want = (int) Math.min(buf.length, rem);
                            int got = in.read(buf, 0, want);
                            if (got <= 0) throw new IOException("Unexpected EOF in tar entry " + name);
                            fos.write(buf, 0, got);
                            rem -= got;
                        }
                    }
                } else {
                    skipFully(in, size);
                }
                skipTarPadding(in, size);
            }
        }
    }

    private static boolean readFullyOrEof(InputStream in, byte[] dst, int len) throws IOException {
        int off = 0;
        while (off < len) {
            int n = in.read(dst, off, len - off);
            if (n < 0) {
                if (off == 0) return false;
                throw new IOException("Truncated tar header");
            }
            off += n;
        }
        return true;
    }

    private static byte[] readExactBytes(InputStream in, int len) throws IOException {
        byte[] out = new byte[len];
        if (!readFullyOrEof(in, out, len)) throw new IOException("Unexpected EOF in tar");
        return out;
    }

    private static void skipFully(InputStream in, long n) throws IOException {
        long rem = n;
        while (rem > 0) {
            long skipped = in.skip(rem);
            if (skipped <= 0) {
                if (in.read() < 0) throw new IOException("Unexpected EOF skipping tar");
                rem--;
            } else {
                rem -= skipped;
            }
        }
    }

    private static void skipTarPadding(InputStream in, long size) throws IOException {
        long mod = size % 512;
        if (mod != 0) skipFully(in, 512 - mod);
    }

    private static String parseTarString(byte[] buf, int off, int len) {
        int end = off;
        int max = off + len;
        while (end < max && buf[end] != 0) end++;
        return new String(buf, off, end - off, StandardCharsets.UTF_8);
    }

    private static String trimNulls(byte[] buf) {
        int end = buf.length;
        while (end > 0 && buf[end - 1] == 0) end--;
        return new String(buf, 0, end, StandardCharsets.UTF_8);
    }

    private static long parseTarOctal(byte[] buf, int off, int len) throws IOException {
        if ((buf[off] & 0x80) != 0) {
            if (buf[off] != (byte) 0x80) {
                throw new IOException("Invalid tar base-256 size header");
            }
            long v = 0;
            for (int i = 1; i < len; i++) {
                if ((v >>> 55) != 0) {
                    throw new IOException("Tar base-256 size overflow");
                }
                v = (v << 8) | (buf[off + i] & 0xFFL);
            }
            return v;
        }
        long v = 0;
        boolean seenDigit = false;
        for (int i = off; i < off + len; i++) {
            byte b = buf[i];
            if (b == 0 || b == ' ') {
                if (seenDigit) break;
                continue;
            }
            if (b < '0' || b > '7') {
                throw new IOException("Invalid tar octal size digit: " + (b & 0xFF));
            }
            seenDigit = true;
            int digit = b - '0';
            if (v > (Long.MAX_VALUE - digit) / 8) {
                throw new IOException("Tar octal size overflow");
            }
            v = (v << 3) | digit;
        }
        return v;
    }

    private static boolean sha256Matches(File file, String expectedHex) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (FileInputStream in = new FileInputStream(file)) {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) {
                md.update(buf, 0, n);
            }
        }
        byte[] digest = md.digest();
        StringBuilder hex = new StringBuilder();
        for (byte b : digest) {
            hex.append(String.format("%02x", b));
        }
        return hex.toString().equalsIgnoreCase(expectedHex);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        ensureChannel(this);
        boolean authOnly = intent != null && intent.getBooleanExtra(EXTRA_AUTH_ONLY, false);
        String msg = authOnly
                ? "Waiting for Dropbox sign-in..."
                : (status.isEmpty() ? "Starting download" : status);
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTE, buildNote(this, msg, done, total),
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } else {
            startForeground(NOTE, buildNote(this, msg, done, total));
        }
        if (authOnly) {
            final int gen = DropboxAuth.current();
            new Thread(() -> {
                DropboxAuth.await(gen);
                stopSelf(startId);
            }, "dropbox-auth-keepalive").start();
            return START_NOT_STICKY;
        }
        startWorker(this, new ProgressSink() {
            @Override
            public void onProgress(String text, long cur, long max) {
                NotificationManager nm = getSystemService(NotificationManager.class);
                if (nm != null) nm.notify(NOTE, buildNote(GameDownload.this, text, cur, max));
            }

            @Override
            public void onFinish(String fail) {
                postDoneNotification(GameDownload.this, fail);
                stopSelf();
            }
        });
        return START_NOT_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
