// Teaching guide — What it does: Ported to Java from iannitram/save-relay (MIT), bindings/android/src/main/kotlin/org/saverelay/SaveRelay.kt.
// How it fits: Called by CLI/launcher/build entry points; coordinates with standard library / OS primitives.
// What to read next: android/scripts/build_apks.sh and android/driver_loader.h.
// Ported to Java from iannitram/save-relay (MIT), bindings/android/src/main/kotlin/org/saverelay/SaveRelay.kt.
// Linked into libuncharted_android_apk.so via android/apk/native/save_relay_jni.c.
package org.saverelay;

public final class SaveRelay implements AutoCloseable {
    static {
        System.loadLibrary("uncharted_android_apk");
    }

    public final String initialized;
    private boolean closed;

    public SaveRelay(String home, String data, String config, String documents, SaveRelayHost host) {
        initialized = take(nativeInit(home, data, config, documents, host));
    }

    public String pull(String manifestJson, String savesDir, String resolve) {
        return take(nativePull(manifestJson, savesDir, resolve));
    }

    public String push(String manifestJson, String savesDir, String resolve) {
        return take(nativePush(manifestJson, savesDir, resolve));
    }

    public String status(String manifestJson, String savesDir) {
        return take(nativeStatus(manifestJson, savesDir));
    }

    public String setup(String server, String user, String password, String device, String root) {
        return take(nativeSetup(server, user, password, device, root));
    }

    public String signInStart(String service, String redirectUri, String device, String root) {
        return take(nativeSignInStart(service, redirectUri, device, root));
    }

    public String signInFinish(String redirectUrl) {
        return take(nativeSignInFinish(redirectUrl));
    }

    public String downloadGameFiles(String manifestJson, String destDir) {
        return take(nativeDownloadGameFiles(manifestJson, destDir));
    }

    public String gameFilesStatus(String manifestJson, String destDir) {
        return take(nativeGameFilesStatus(manifestJson, destDir));
    }

    public String gameFilesInstalledWithVerify(String appId, String destDir, String stateDir, int verify) {
        return take(nativeGameFilesInstalledWithVerify(appId, destDir, stateDir, verify));
    }

    public String gameFilesProgress() {
        return take(nativeGameFilesProgress());
    }

    public String gameFilesCancel() {
        return take(nativeGameFilesCancel());
    }

    public String gameFilesCleanup(String stateDir) {
        return take(nativeGameFilesCleanup(stateDir));
    }

    @Override
    public void close() {
        if (!closed) {
            closed = true;
            nativeShutdown();
        }
    }

    private String take(long pointer) {
        if (pointer == 0L) return "";
        try {
            return nativeRead(pointer);
        } finally {
            nativeFree(pointer);
        }
    }

    private native long nativeInit(String home, String data, String config, String documents, SaveRelayHost host);

    private native String nativeRead(long pointer);

    private native void nativeFree(long pointer);

    private native void nativeShutdown();

    private native long nativePull(String manifestJson, String savesDir, String resolve);

    private native long nativePush(String manifestJson, String savesDir, String resolve);

    private native long nativeStatus(String manifestJson, String savesDir);

    private native long nativeSetup(String server, String user, String password, String device, String root);

    private native long nativeSignInStart(String service, String redirectUri, String device, String root);

    private native long nativeSignInFinish(String redirectUrl);

    private native long nativeDownloadGameFiles(String manifestJson, String destDir);

    private native long nativeGameFilesStatus(String manifestJson, String destDir);

    private native long nativeGameFilesInstalledWithVerify(String appId, String destDir, String stateDir, int verify);

    private native long nativeGameFilesProgress();

    private native long nativeGameFilesCancel();

    private native long nativeGameFilesCleanup(String stateDir);
}
