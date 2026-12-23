// Teaching guide — What it does: Android `ContentProvider` sharing Save Relay / Dropbox credentials across the three per-game APKs (`#1032`).
// How it fits: Called by CLI/launcher/build entry points; coordinates with standard library / OS primitives.
// What to read next: android/scripts/build_apks.sh and android/driver_loader.h.
package org.uncharted.universal;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Binder;
import android.os.Process;

/**
 * Signature-protected ContentProvider exposing this app's Dropbox Save Relay
 * refresh token to sibling apps (Uncharted 1/2/3 and compatible apps)
 * signed with the same signing key, so the player only logs in once per device.
 */
public final class SharedTokenProvider extends ContentProvider {
    static final String READ_PERMISSION = "org.uncharted.universal.permission.READ_SHARED_TOKEN";
    static final String[] COLUMNS = {"user", "refresh_token"};

    @Override
    public boolean onCreate() {
        return true;
    }

    private static void enforceAuthorizedCaller(Context ctx) {
        if (ctx == null) {
            throw new SecurityException("Provider context unavailable");
        }
        int callingUid = Binder.getCallingUid();
        int myUid = Process.myUid();
        if (callingUid != myUid) {
            PackageManager pm = ctx.getPackageManager();
            if (pm == null || pm.checkSignatures(myUid, callingUid) != PackageManager.SIGNATURE_MATCH) {
                throw new SecurityException("Caller signature mismatch for SharedTokenProvider");
            }
            if (ctx.checkCallingPermission(READ_PERMISSION) != PackageManager.PERMISSION_GRANTED) {
                throw new SecurityException("Missing required permission: " + READ_PERMISSION);
            }
        }
    }

    @Override
    public Cursor query(
            Uri uri,
            String[] projection,
            String selection,
            String[] selectionArgs,
            String sortOrder) {
        Context ctx = getContext();
        enforceAuthorizedCaller(ctx);
        MatrixCursor cursor = new MatrixCursor(COLUMNS);
        if (uri == null || !"/dropbox".equals(uri.getPath())) {
            return cursor;
        }
        long identity = Binder.clearCallingIdentity();
        try {
            String user = Relay.user(ctx);
            String refresh = Relay.dropboxRefresh(ctx);
            if (refresh != null && !refresh.isEmpty()) {
                cursor.addRow(new Object[]{user == null ? "" : user, refresh});
            }
        } finally {
            Binder.restoreCallingIdentity(identity);
        }
        return cursor;
    }

    @Override
    public String getType(Uri uri) {
        return "vnd.android.cursor.item/vnd.saverelay.dropbox.token";
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        enforceAuthorizedCaller(getContext());
        throw new UnsupportedOperationException("SharedTokenProvider is read-only");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        enforceAuthorizedCaller(getContext());
        throw new UnsupportedOperationException("SharedTokenProvider is read-only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        enforceAuthorizedCaller(getContext());
        throw new UnsupportedOperationException("SharedTokenProvider is read-only");
    }
}
