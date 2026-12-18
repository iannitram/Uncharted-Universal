// Teaching guide — What it does: NativeActivity subclass triggering non-blocking Save Relay `pushSaves` when a game session exits (`#1032`).
// How it fits: Declared in android/apk/manifests/{u1,u2,u3}/AndroidManifest.xml and launched from Home.java.
// What to read next: android/apk/java/org/uncharted/universal/Home.java and Relay.java.
package org.uncharted.universal;

import android.app.NativeActivity;
import android.content.Context;
import android.util.Log;

import org.json.JSONObject;

import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Thin NativeActivity subclass that ensures Save Relay uploads modified saves
 * on a background thread when the game exits, even if the user leaves directly
 * without returning to {@link Home}. Coordinates with {@link Home} via
 * {@link #claimPostSessionPush()} so normal returns do not trigger duplicate pushes.
 */
public class GameActivity extends NativeActivity {
    private static final String TAG = "UnchartedAPK";
    private static final AtomicBoolean pushedOnExit = new AtomicBoolean(false);

    static boolean claimPostSessionPush() {
        return pushedOnExit.compareAndSet(false, true);
    }

    @Override
    protected void onStart() {
        super.onStart();
        pushedOnExit.set(false);
    }

    @Override
    protected void onStop() {
        super.onStop();
        if (isFinishing()) {
            triggerPostSessionSavePush();
        }
    }

    @Override
    protected void onDestroy() {
        try {
            if (!isChangingConfigurations()) {
                triggerPostSessionSavePush();
            }
        } finally {
            super.onDestroy();
        }
    }

    private void triggerPostSessionSavePush() {
        if (!pushedOnExit.compareAndSet(false, true)) {
            return;
        }
        final Context appCtx = getApplicationContext();
        if (appCtx == null) {
            return;
        }
        final GameInfo game = GameInfo.forContext(appCtx);
        new Thread(() -> {
            try {
                if (Relay.state(appCtx) != Relay.ON) {
                    return;
                }
                JSONObject res = Relay.pushSaves(appCtx, game, null);
                if (res != null && res.optBoolean("ok")) {
                    JSONObject data = res.optJSONObject("data");
                    String action = data != null ? data.optString("action", "done") : "done";
                    Log.i(TAG, "Post-session save push completed: " + action);
                } else {
                    Log.w(TAG, "Post-session save push returned non-ok status");
                }
            } catch (Throwable t) {
                Log.w(TAG, "Post-session save push failed", t);
            }
        }, "save-push-exit").start();
    }
}
