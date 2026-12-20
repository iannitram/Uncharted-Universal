// SPDX-License-Identifier: GPL-2.0-only
// Teaching guide — What it does: NativeActivity + JNI + FEX + Vulkan Driver + Gamepad bridge for Stage 7.03 thin APKs (#524).
// How it fits: Called by android/scripts/build_apks.sh; coordinates with android/driver_loader.h, android/fex_bridge.h.
// What to read next: android/scripts/build_apks.sh and android/driver_loader.h.
// NativeActivity + JNI + FEX + Vulkan Driver + Gamepad bridge for Stage 7.03 thin APKs (#524).

#include "android/driver_loader.h"
#include "android/fex_bridge.h"

#include <android/configuration.h>
#include <android/input.h>
#include <android/keycodes.h>
#include <android/log.h>
#include <android/looper.h>
#include <android/native_activity.h>
#include <android/native_window.h>
#include <android/window.h>
#include <android_native_app_glue.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <jni.h>
#include <unistd.h>
#include <vulkan/vulkan.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <sys/stat.h>

#define LOG_TAG "UnchartedAPK"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

struct AndroidApkFfiSession;

extern "C" {
const char* uncharted_apk_compiled_game_key(void);
const char* uncharted_apk_first_boot_prompt_text(void);
AndroidApkFfiSession* uncharted_apk_session_create(const char* game_id,
                                                   const char* package_name,
                                                   const char* native_lib_dir,
                                                   const char* app_storage_dir,
                                                   const char* turnip_driver_so,
                                                   uint32_t gpu_vendor_id,
                                                   const char* gpu_driver_name,
                                                   uint32_t vk_api_version,
                                                   uint32_t vk_caps_flags,
                                                   uint32_t display_width,
                                                   uint32_t display_height,
                                                   bool game_files_present);
void uncharted_apk_session_destroy(AndroidApkFfiSession* session);
void uncharted_apk_session_connect_gamepad(AndroidApkFfiSession* session,
                                           int32_t device_id,
                                           int32_t vendor_id,
                                           const char* name);
void uncharted_apk_session_disconnect_gamepad(AndroidApkFfiSession* session, int32_t device_id);
int32_t uncharted_apk_session_on_key_event(AndroidApkFfiSession* session,
                                           int32_t device_id,
                                           int32_t key_code,
                                           int32_t action,
                                           bool shift_held,
                                           bool is_repeat);
int32_t uncharted_apk_session_on_axis_event(AndroidApkFfiSession* session,
                                            int32_t device_id,
                                            int32_t axis,
                                            float value);
int32_t uncharted_apk_session_on_display_change(AndroidApkFfiSession* session,
                                                uint32_t width,
                                                uint32_t height,
                                                uint64_t timestamp_ms);
int32_t uncharted_apk_session_first_boot_decision(const AndroidApkFfiSession* session);
}

namespace {

struct AppJniMetadata {
    std::string package_name;
    std::string game_id;
    std::string native_lib_dir;
    std::string app_storage_dir;
    bool game_files_present = false;
};

constexpr uint32_t kVkCapDynamicRendering = 1u << 0;
constexpr uint32_t kVkCapSynchronization2 = 1u << 1;
constexpr uint32_t kVkCapTimelineSemaphore = 1u << 2;
constexpr uint32_t kVkCapBufferDeviceAddress = 1u << 3;
constexpr uint32_t kVkCapSwapchainExt = 1u << 4;

struct ApkRuntimeState {
    AndroidApkFfiSession* session = nullptr;
    bool session_failed = false;
    AppJniMetadata meta;
    uint32_t gpu_vendor_id = 0;
    std::string gpu_driver_name = "unknown-vulkan";
    std::string vk_api_str = "0.0.0";
    uint32_t vk_api_version = 0;
    uint32_t vk_caps_flags = 0;
    void* driver_handle = nullptr;
    std::string turnip_driver_so;
    std::string driver_error;
    bool driver_ready = false;
    int driver_family = 0;
    int driver_rc = -1;
    uint32_t driver_mode = 0;
    bool fex_ok = false;
    uint32_t rt_ver = 0;
    uint32_t fex_ver = 0;
    int32_t display_w = 0;
    int32_t display_h = 0;
    std::string last_input = "none";
    uint64_t timestamp_ms = 0;
};

std::mutex g_ui_mutex;
ANativeActivity* g_ui_activity = nullptr;
JavaVM* g_ui_vm = nullptr;
jobject g_ui_activity_ref = nullptr;
void (*g_prev_on_destroy)(ANativeActivity*) = nullptr;
int g_ui_pipe[2] = {-1, -1};
std::atomic<int> g_asked_orientation{-1};
std::atomic<int32_t> g_last_smallest_dp{0};

bool ClearJniException(JNIEnv* env) {
    if (env && env->ExceptionCheck()) {
        env->ExceptionClear();
        return true;
    }
    return false;
}

void HideSystemBars(JNIEnv* env, jobject activity) {
    if (!env || !activity) {
        return;
    }
    jclass act = env->GetObjectClass(activity);
    if (ClearJniException(env) || !act) {
        if (act) env->DeleteLocalRef(act);
        return;
    }
    jmethodID get_win = env->GetMethodID(act, "getWindow", "()Landroid/view/Window;");
    if (ClearJniException(env) || !get_win) {
        env->DeleteLocalRef(act);
        return;
    }
    jobject window = env->CallObjectMethod(activity, get_win);
    if (ClearJniException(env) || !window) {
        if (window) env->DeleteLocalRef(window);
        env->DeleteLocalRef(act);
        return;
    }
    jclass winc = env->GetObjectClass(window);
    if (ClearJniException(env)) {
        if (winc) {
            env->DeleteLocalRef(winc);
            winc = nullptr;
        }
    }
    jmethodID get_ctl =
        winc ? env->GetMethodID(winc, "getInsetsController", "()Landroid/view/WindowInsetsController;")
             : nullptr;
    if (ClearJniException(env)) {
        get_ctl = nullptr;
    }
    jobject ctl = get_ctl ? env->CallObjectMethod(window, get_ctl) : nullptr;
    if (ClearJniException(env)) {
        if (ctl) {
            env->DeleteLocalRef(ctl);
            ctl = nullptr;
        }
    }
    if (ctl) {
        jclass cc = env->GetObjectClass(ctl);
        if (ClearJniException(env)) {
            if (cc) {
                env->DeleteLocalRef(cc);
                cc = nullptr;
            }
        }
        jclass types = env->FindClass("android/view/WindowInsets$Type");
        if (ClearJniException(env)) {
            if (types) {
                env->DeleteLocalRef(types);
                types = nullptr;
            }
        }
        jmethodID sys_bars =
            types ? env->GetStaticMethodID(types, "systemBars", "()I") : nullptr;
        if (ClearJniException(env)) {
            sys_bars = nullptr;
        }
        jint bars = sys_bars ? env->CallStaticIntMethod(types, sys_bars) : 0;
        if (ClearJniException(env)) {
            bars = 0;
        }
        jmethodID set_beh =
            cc ? env->GetMethodID(cc, "setSystemBarsBehavior", "(I)V") : nullptr;
        if (ClearJniException(env)) {
            set_beh = nullptr;
        }
        jmethodID hide_m = cc ? env->GetMethodID(cc, "hide", "(I)V") : nullptr;
        if (ClearJniException(env)) {
            hide_m = nullptr;
        }
        if (set_beh) {
            env->CallVoidMethod(ctl, set_beh, 2); // BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            ClearJniException(env);
        }
        if (hide_m && bars != 0) {
            env->CallVoidMethod(ctl, hide_m, bars);
            ClearJniException(env);
        }
        if (types) env->DeleteLocalRef(types);
        if (cc) env->DeleteLocalRef(cc);
        env->DeleteLocalRef(ctl);
    } else if (winc) {
        jmethodID get_decor = env->GetMethodID(winc, "getDecorView", "()Landroid/view/View;");
        if (ClearJniException(env)) {
            get_decor = nullptr;
        }
        jobject decor = get_decor ? env->CallObjectMethod(window, get_decor) : nullptr;
        if (ClearJniException(env)) {
            if (decor) {
                env->DeleteLocalRef(decor);
                decor = nullptr;
            }
        }
        if (decor) {
            jclass dc = env->GetObjectClass(decor);
            if (!ClearJniException(env) && dc) {
                jmethodID set_vis = env->GetMethodID(dc, "setSystemUiVisibility", "(I)V");
                if (!ClearJniException(env) && set_vis) {
                    env->CallVoidMethod(decor, set_vis, 0x1706);
                    ClearJniException(env);
                }
                env->DeleteLocalRef(dc);
            } else if (dc) {
                env->DeleteLocalRef(dc);
            }
            env->DeleteLocalRef(decor);
        }
    }
    if (winc) env->DeleteLocalRef(winc);
    env->DeleteLocalRef(window);
    env->DeleteLocalRef(act);
}

// Large screens (>= 600 dp, e.g. Pixel Fold inner screen or tablet) allow any user orientation
// (SCREEN_ORIENTATION_FULL_USER = 13), while smaller cover/phone screens lock to
// SCREEN_ORIENTATION_SENSOR_LANDSCAPE (6), matching ACNH-Universal.
void ApplyPixelFoldOrientation(JNIEnv* env, jobject activity) {
    if (!env || !activity) {
        return;
    }
    int32_t sw = -1;
    jclass ac = env->GetObjectClass(activity);
    if (ClearJniException(env) || !ac) {
        if (ac) env->DeleteLocalRef(ac);
        return;
    }
    jmethodID get_res = env->GetMethodID(ac, "getResources", "()Landroid/content/res/Resources;");
    if (ClearJniException(env)) {
        get_res = nullptr;
    }
    jobject res = get_res ? env->CallObjectMethod(activity, get_res) : nullptr;
    if (ClearJniException(env)) {
        if (res) {
            env->DeleteLocalRef(res);
            res = nullptr;
        }
    }
    if (res) {
        jclass rc = env->GetObjectClass(res);
        if (!ClearJniException(env) && rc) {
            jmethodID get_cfg =
                env->GetMethodID(rc, "getConfiguration", "()Landroid/content/res/Configuration;");
            if (!ClearJniException(env) && get_cfg) {
                jobject cfg = env->CallObjectMethod(res, get_cfg);
                if (ClearJniException(env)) {
                    if (cfg) env->DeleteLocalRef(cfg);
                } else if (cfg) {
                    jclass cc = env->GetObjectClass(cfg);
                    if (!ClearJniException(env) && cc) {
                        jfieldID f = env->GetFieldID(cc, "smallestScreenWidthDp", "I");
                        if (!ClearJniException(env) && f) {
                            const jint val = env->GetIntField(cfg, f);
                            if (!ClearJniException(env)) {
                                sw = val;
                            }
                        }
                        env->DeleteLocalRef(cc);
                    } else if (cc) {
                        env->DeleteLocalRef(cc);
                    }
                    env->DeleteLocalRef(cfg);
                }
            }
            env->DeleteLocalRef(rc);
        } else if (rc) {
            env->DeleteLocalRef(rc);
        }
        env->DeleteLocalRef(res);
    }
    if (sw > 0) g_last_smallest_dp.store(sw, std::memory_order_relaxed);
    const int want = sw >= 600 ? 13 : 6;
    if (want != g_asked_orientation.load(std::memory_order_relaxed)) {
        jmethodID m = env->GetMethodID(ac, "setRequestedOrientation", "(I)V");
        if (!ClearJniException(env) && m) {
            env->CallVoidMethod(activity, m, want);
            ClearJniException(env);
        }
        g_asked_orientation.store(want, std::memory_order_relaxed);
        LOGI("android: smallest side %d dp: orientation %s", sw,
             want == 13 ? "any (large screen)" : "landscape");
    }
    env->DeleteLocalRef(ac);
}

int OnUiThreadRequest(int fd, int, void*) {
    char buf[16];
    for (;;) {
        const ssize_t n = ::read(fd, buf, sizeof(buf));
        if (n > 0) continue;
        if (n < 0 && errno == EINTR) continue;
        break;
    }
    JNIEnv* env = nullptr;
    jobject local_activity = nullptr;
    {
        std::lock_guard<std::mutex> lock(g_ui_mutex);
        if (!g_ui_vm || !g_ui_activity_ref) {
            return 1;
        }
        if (g_ui_vm->GetEnv(reinterpret_cast<void**>(&env), JNI_VERSION_1_6) != JNI_OK || !env) {
            return 1;
        }
        local_activity = env->NewLocalRef(g_ui_activity_ref);
        if (ClearJniException(env)) {
            if (local_activity) {
                env->DeleteLocalRef(local_activity);
            }
            return 1;
        }
    }
    if (!local_activity) {
        return 1;
    }
    HideSystemBars(env, local_activity);
    ApplyPixelFoldOrientation(env, local_activity);
    env->DeleteLocalRef(local_activity);
    return 1;
}

void RequestUiBarsAndOrientation() {
    std::lock_guard<std::mutex> lock(g_ui_mutex);
    if (g_ui_pipe[1] >= 0) {
        const char b = 1;
        (void)::write(g_ui_pipe[1], &b, 1);
    }
}

void OnNativeActivityDestroy(ANativeActivity* activity) {
    void (*prev_destroy)(ANativeActivity*) = nullptr;
    jobject old_ref = nullptr;
    JavaVM* old_vm = nullptr;
    int read_fd = -1;
    int write_fd = -1;

    {
        std::lock_guard<std::mutex> lock(g_ui_mutex);
        prev_destroy = g_prev_on_destroy;
        if (g_ui_activity == activity) {
            g_ui_activity = nullptr;
            old_vm = g_ui_vm;
            g_ui_vm = nullptr;
            old_ref = g_ui_activity_ref;
            g_ui_activity_ref = nullptr;
            g_asked_orientation.store(-1, std::memory_order_relaxed);
            read_fd = g_ui_pipe[0];
            write_fd = g_ui_pipe[1];
            g_ui_pipe[0] = -1;
            g_ui_pipe[1] = -1;
        }
    }

    if (read_fd >= 0) {
        if (ALooper* looper = ALooper_forThread()) {
            ALooper_removeFd(looper, read_fd);
        }
        ::close(read_fd);
    }
    if (write_fd >= 0) {
        ::close(write_fd);
    }
    if (old_ref) {
        JNIEnv* env = (activity && activity->env) ? activity->env : nullptr;
        if (!env && old_vm) {
            if (old_vm->GetEnv(reinterpret_cast<void**>(&env), JNI_VERSION_1_6) != JNI_OK) {
                env = nullptr;
            }
        }
        if (env) {
            env->DeleteGlobalRef(old_ref);
        }
    }
    if (prev_destroy) {
        prev_destroy(activity);
    }
}

std::string JStringToStd(JNIEnv* env, jstring jstr) {
    if (!env || !jstr) {
        return {};
    }
    const char* utf = env->GetStringUTFChars(jstr, nullptr);
    if (ClearJniException(env)) {
        if (utf) {
            env->ReleaseStringUTFChars(jstr, utf);
            ClearJniException(env);
        }
        env->DeleteLocalRef(jstr);
        return {};
    }
    std::string out = utf ? utf : "";
    if (utf) {
        env->ReleaseStringUTFChars(jstr, utf);
        ClearJniException(env);
    }
    env->DeleteLocalRef(jstr);
    return out;
}

bool FileExists(const std::string& path) {
    struct stat st {};
    return ::stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode);
}

bool IsSymlink(const std::string& path) {
    struct stat st {};
    return ::lstat(path.c_str(), &st) == 0 && S_ISLNK(st.st_mode);
}

AppJniMetadata QueryAppMetadataViaJni(ANativeActivity* activity) {
    AppJniMetadata meta;
    const char* compiled_key = uncharted_apk_compiled_game_key();
    meta.game_id = compiled_key ? compiled_key : "";
    if (activity && activity->internalDataPath) {
        meta.app_storage_dir = activity->internalDataPath;
    }

    if (!activity || !activity->vm || !activity->clazz) {
        return meta;
    }

    JNIEnv* env = nullptr;
    bool attached = false;
    const jint get_rc = activity->vm->GetEnv(reinterpret_cast<void**>(&env), JNI_VERSION_1_6);
    if (get_rc == JNI_EDETACHED) {
        if (activity->vm->AttachCurrentThread(&env, nullptr) == JNI_OK) {
            attached = true;
        }
    }
    if (!env) {
        return meta;
    }

    jclass activity_cls = env->GetObjectClass(activity->clazz);
    if (!ClearJniException(env) && activity_cls) {
        jmethodID get_pkg = env->GetMethodID(activity_cls, "getPackageName", "()Ljava/lang/String;");
        if (!ClearJniException(env) && get_pkg) {
            auto pkg_jstr = static_cast<jstring>(env->CallObjectMethod(activity->clazz, get_pkg));
            if (ClearJniException(env)) {
                if (pkg_jstr) env->DeleteLocalRef(pkg_jstr);
            } else if (pkg_jstr) {
                meta.package_name = JStringToStd(env, pkg_jstr);
            }
        }

        jmethodID get_app_info =
            env->GetMethodID(activity_cls, "getApplicationInfo", "()Landroid/content/pm/ApplicationInfo;");
        if (!ClearJniException(env) && get_app_info) {
            jobject app_info = env->CallObjectMethod(activity->clazz, get_app_info);
            if (ClearJniException(env)) {
                if (app_info) env->DeleteLocalRef(app_info);
            } else if (app_info) {
                jclass app_info_cls = env->GetObjectClass(app_info);
                if (!ClearJniException(env) && app_info_cls) {
                    jfieldID native_lib_fid =
                        env->GetFieldID(app_info_cls, "nativeLibraryDir", "Ljava/lang/String;");
                    if (!ClearJniException(env) && native_lib_fid) {
                        auto lib_jstr =
                            static_cast<jstring>(env->GetObjectField(app_info, native_lib_fid));
                        if (ClearJniException(env)) {
                            if (lib_jstr) env->DeleteLocalRef(lib_jstr);
                        } else if (lib_jstr) {
                            meta.native_lib_dir = JStringToStd(env, lib_jstr);
                        }
                    }
                    env->DeleteLocalRef(app_info_cls);
                } else if (app_info_cls) {
                    env->DeleteLocalRef(app_info_cls);
                }
                env->DeleteLocalRef(app_info);
            }
        }

        // Read <meta-data android:name="org.uncharted.game_id" ... /> from PackageManager.
        jmethodID get_pm = env->GetMethodID(activity_cls, "getPackageManager",
                                            "()Landroid/content/pm/PackageManager;");
        if (!ClearJniException(env) && get_pm && !meta.package_name.empty()) {
            jobject pm = env->CallObjectMethod(activity->clazz, get_pm);
            if (ClearJniException(env)) {
                if (pm) env->DeleteLocalRef(pm);
            } else if (pm) {
                jclass pm_cls = env->GetObjectClass(pm);
                if (!ClearJniException(env) && pm_cls) {
                    jmethodID get_pm_app_info = env->GetMethodID(
                        pm_cls, "getApplicationInfo",
                        "(Ljava/lang/String;I)Landroid/content/pm/ApplicationInfo;");
                    if (!ClearJniException(env) && get_pm_app_info) {
                        jstring pkg_arg = env->NewStringUTF(meta.package_name.c_str());
                        if (!ClearJniException(env) && pkg_arg) {
                            constexpr jint kGetMetaData = 128;
                            jobject pm_app_info =
                                env->CallObjectMethod(pm, get_pm_app_info, pkg_arg, kGetMetaData);
                            env->DeleteLocalRef(pkg_arg);
                            if (ClearJniException(env)) {
                                if (pm_app_info) env->DeleteLocalRef(pm_app_info);
                            } else if (pm_app_info) {
                                jclass pm_info_cls = env->GetObjectClass(pm_app_info);
                                if (!ClearJniException(env) && pm_info_cls) {
                                    jfieldID meta_fid =
                                        env->GetFieldID(pm_info_cls, "metaData", "Landroid/os/Bundle;");
                                    if (!ClearJniException(env) && meta_fid) {
                                        jobject bundle = env->GetObjectField(pm_app_info, meta_fid);
                                        if (ClearJniException(env)) {
                                            if (bundle) env->DeleteLocalRef(bundle);
                                        } else if (bundle) {
                                            jclass bundle_cls = env->GetObjectClass(bundle);
                                            if (!ClearJniException(env) && bundle_cls) {
                                                jmethodID get_str = env->GetMethodID(
                                                    bundle_cls, "getString",
                                                    "(Ljava/lang/String;)Ljava/lang/String;");
                                                if (!ClearJniException(env) && get_str) {
                                                    jstring key = env->NewStringUTF("org.uncharted.game_id");
                                                    if (!ClearJniException(env) && key) {
                                                        auto val = static_cast<jstring>(
                                                            env->CallObjectMethod(bundle, get_str, key));
                                                        env->DeleteLocalRef(key);
                                                        if (ClearJniException(env)) {
                                                            if (val) env->DeleteLocalRef(val);
                                                        } else if (val) {
                                                            std::string from_manifest = JStringToStd(env, val);
                                                            if (!from_manifest.empty()) {
                                                                meta.game_id = from_manifest;
                                                            }
                                                        }
                                                    } else if (key) {
                                                        env->DeleteLocalRef(key);
                                                    }
                                                }
                                                env->DeleteLocalRef(bundle_cls);
                                            } else if (bundle_cls) {
                                                env->DeleteLocalRef(bundle_cls);
                                            }
                                            env->DeleteLocalRef(bundle);
                                        }
                                    }
                                    env->DeleteLocalRef(pm_info_cls);
                                } else if (pm_info_cls) {
                                    env->DeleteLocalRef(pm_info_cls);
                                }
                                env->DeleteLocalRef(pm_app_info);
                            }
                        } else if (pkg_arg) {
                            env->DeleteLocalRef(pkg_arg);
                        }
                    }
                    env->DeleteLocalRef(pm_cls);
                } else if (pm_cls) {
                    env->DeleteLocalRef(pm_cls);
                }
                env->DeleteLocalRef(pm);
            }
        }
        env->DeleteLocalRef(activity_cls);
    } else if (activity_cls) {
        env->DeleteLocalRef(activity_cls);
    }

    if (attached) {
        activity->vm->DetachCurrentThread();
    }

    // M9 thin APK: check if Stage 7.04 downloaded game files already exist in internal storage
    // (`<filesDir>/games/{u1,u2,u3}/manifest.json` + `.installed`, matching GameInfo.java/game.rs).
    if (!meta.app_storage_dir.empty() && !meta.game_id.empty()) {
        const std::string game_dir = meta.app_storage_dir + "/games/" + meta.game_id;
        const std::string marker = game_dir + "/.installed";
        const std::string manifest = game_dir + "/manifest.json";
        meta.game_files_present = FileExists(marker) && FileExists(manifest);
    }
    return meta;
}

std::string StripTrailingSlashes(const std::string& path) {
    std::string out = path;
    while (!out.empty() && out.back() == '/') {
        out.pop_back();
    }
    return out;
}

bool EnsureDirExists(const std::string& path) {
    if (path.empty()) {
        return false;
    }
    struct stat lst {};
    if (::lstat(path.c_str(), &lst) == 0) {
        return S_ISDIR(lst.st_mode);
    }
    if (::mkdir(path.c_str(), 0755) == 0) {
        return true;
    }
    if (errno == EEXIST) {
        return ::lstat(path.c_str(), &lst) == 0 && S_ISDIR(lst.st_mode);
    }
    return false;
}

bool CopyFileAtomic(const std::string& src, const std::string& dst) {
    const int in_fd = ::open(src.c_str(), O_RDONLY | O_CLOEXEC);
    if (in_fd < 0) {
        return false;
    }
    struct stat in_st {};
    if (::fstat(in_fd, &in_st) != 0 || !S_ISREG(in_st.st_mode) || in_st.st_size <= 0) {
        ::close(in_fd);
        return false;
    }
    const std::string tmp = dst + ".tmp";
    ::unlink(tmp.c_str());
    const int out_fd =
        ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0755);
    if (out_fd < 0) {
        ::close(in_fd);
        return false;
    }
    char buf[65536];
    bool ok = true;
    for (;;) {
        const ssize_t n = ::read(in_fd, buf, sizeof(buf));
        if (n < 0) {
            if (errno == EINTR) continue;
            ok = false;
            break;
        }
        if (n == 0) {
            break;
        }
        ssize_t written = 0;
        while (written < n) {
            const ssize_t w = ::write(out_fd, buf + written, static_cast<size_t>(n - written));
            if (w < 0) {
                if (errno == EINTR) continue;
                ok = false;
                break;
            }
            written += w;
        }
        if (!ok) {
            break;
        }
    }
    ::close(in_fd);
    if (ok && ::fchmod(out_fd, 0755) != 0) {
        ok = false;
    }
    if (::close(out_fd) != 0) {
        ok = false;
    }
    if (ok && IsSymlink(dst)) {
        ::unlink(dst.c_str());
    }
    if (!ok || ::rename(tmp.c_str(), dst.c_str()) != 0) {
        ::unlink(tmp.c_str());
        return false;
    }
    return true;
}

uint32_t PackVulkanCapsFlags(const BbAndroidVulkanCaps& caps) {
    uint32_t flags = 0;
    if (caps.has_dynamic_rendering) flags |= kVkCapDynamicRendering;
    if (caps.has_synchronization2) flags |= kVkCapSynchronization2;
    if (caps.has_timeline_semaphore) flags |= kVkCapTimelineSemaphore;
    if (caps.has_buffer_device_address) flags |= kVkCapBufferDeviceAddress;
    if (caps.has_swapchain_ext) flags |= kVkCapSwapchainExt;
    return flags;
}

// Resolves the packaged or user-supplied Turnip Vulkan driver inside `app_storage_dir`
// (`<app_storage_dir>/drivers/libvulkan_freedreno.so`) so `bb_android_open_vulkan_driver`
// can load it through `libadrenotools` while respecting the strict app-storage boundary.
std::string ResolveAndStageTurnipDriverSo(const AppJniMetadata& meta,
                                          uint32_t& out_mode,
                                          std::string& out_err) {
    out_mode = BB_ANDROID_DRIVER_BUNDLED;
    const std::string storage = StripTrailingSlashes(meta.app_storage_dir);
    if (storage.empty()) {
        out_err = "app_storage_dir is empty; cannot stage Turnip driver";
        return {};
    }

    const std::string tmp_dir = storage + "/adrenotools_tmp";
    if (!EnsureDirExists(tmp_dir)) {
        out_err = "failed to create adrenotools_tmp directory inside app_storage_dir";
        return {};
    }

    if (const char* env_so = std::getenv("UNCHARTED_TURNIP_SO")) {
        if (env_so[0] != '\0') {
            out_mode = BB_ANDROID_DRIVER_CUSTOM;
            const std::string custom_path(env_so);
            if (IsSymlink(custom_path) || !FileExists(custom_path)) {
                out_err = "UNCHARTED_TURNIP_SO must be a readable regular file: " + custom_path;
                return {};
            }
            return custom_path;
        }
    }

    const std::string drivers_dir = storage + "/drivers";
    if (!EnsureDirExists(drivers_dir)) {
        out_err = "failed to create drivers directory inside app_storage_dir";
        return {};
    }
    const std::string staged_so = drivers_dir + "/libvulkan_freedreno.so";
    if (IsSymlink(staged_so)) {
        ::unlink(staged_so.c_str());
    }

    const std::string native_dir = StripTrailingSlashes(meta.native_lib_dir);
    if (!native_dir.empty()) {
        const std::string packaged_so = native_dir + "/libvulkan_freedreno.so";
        struct stat pkg_st {};
        if (::stat(packaged_so.c_str(), &pkg_st) == 0 && S_ISREG(pkg_st.st_mode) &&
            pkg_st.st_size > 0) {
            struct stat staged_st {};
            const bool staged_valid =
                !IsSymlink(staged_so) && ::stat(staged_so.c_str(), &staged_st) == 0 &&
                S_ISREG(staged_st.st_mode) && staged_st.st_size == pkg_st.st_size &&
                staged_st.st_mtime >= pkg_st.st_mtime;
            if (staged_valid) {
                return staged_so;
            }
            if (CopyFileAtomic(packaged_so, staged_so)) {
                LOGI("Staged packaged Turnip driver: %s -> %s", packaged_so.c_str(),
                     staged_so.c_str());
                return staged_so;
            }
            out_err = "failed to stage packaged Turnip driver into app storage";
            return {};
        }
    }

    struct stat staged_st {};
    if (!IsSymlink(staged_so) && ::stat(staged_so.c_str(), &staged_st) == 0 &&
        S_ISREG(staged_st.st_mode) && staged_st.st_size > 0) {
        return staged_so;
    }

    out_err = "packaged libvulkan_freedreno.so not found in nativeLibraryDir or app_storage_dir/drivers";
    return {};
}

void ProbeVulkanGpuAndDriver(const AppJniMetadata& meta, ApkRuntimeState& state) {
    state.gpu_vendor_id = 0;
    state.gpu_driver_name = "unknown-vulkan";
    state.vk_api_str = "0.0.0";
    state.vk_api_version = 0;
    state.vk_caps_flags = 0;
    state.driver_ready = false;
    state.driver_rc = -1;
    state.driver_error.clear();
    state.turnip_driver_so.clear();
    if (state.driver_handle) {
        dlclose(state.driver_handle);
        state.driver_handle = nullptr;
    }

    void* vk_lib = dlopen("libvulkan.so", RTLD_NOW);
    if (!vk_lib) {
        state.driver_rc = -2;
        state.driver_error = "dlopen(libvulkan.so) failed";
        state.session_failed = true;
        LOGE("dlopen(libvulkan.so) failed: %s", dlerror());
        return;
    }

    auto vk_get_inst_proc =
        reinterpret_cast<PFN_vkGetInstanceProcAddr>(dlsym(vk_lib, "vkGetInstanceProcAddr"));
    if (vk_get_inst_proc) {
        auto vk_create_instance = reinterpret_cast<PFN_vkCreateInstance>(
            vk_get_inst_proc(VK_NULL_HANDLE, "vkCreateInstance"));
        if (vk_create_instance) {
            VkApplicationInfo app_info{};
            app_info.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
            app_info.pApplicationName = "UnchartedAPK";
            app_info.apiVersion = VK_API_VERSION_1_3;

            VkInstanceCreateInfo ci{};
            ci.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
            ci.pApplicationInfo = &app_info;

            VkInstance instance = VK_NULL_HANDLE;
            if (vk_create_instance(&ci, nullptr, &instance) == VK_SUCCESS && instance) {
                auto vk_enum_devs = reinterpret_cast<PFN_vkEnumeratePhysicalDevices>(
                    vk_get_inst_proc(instance, "vkEnumeratePhysicalDevices"));
                auto vk_get_props = reinterpret_cast<PFN_vkGetPhysicalDeviceProperties>(
                    vk_get_inst_proc(instance, "vkGetPhysicalDeviceProperties"));
                auto vk_destroy_inst = reinterpret_cast<PFN_vkDestroyInstance>(
                    vk_get_inst_proc(instance, "vkDestroyInstance"));

                uint32_t count = 1;
                VkPhysicalDevice gpu = VK_NULL_HANDLE;
                if (vk_enum_devs && vk_get_props &&
                    vk_enum_devs(instance, &count, &gpu) >= 0 && count > 0 && gpu) {
                    VkPhysicalDeviceProperties props{};
                    vk_get_props(gpu, &props);
                    state.gpu_vendor_id = props.vendorID;
                    state.gpu_driver_name = props.deviceName;
                    state.vk_api_version = props.apiVersion;
                    char api_buf[32];
                    std::snprintf(api_buf, sizeof(api_buf), "%u.%u.%u",
                                  VK_API_VERSION_MAJOR(props.apiVersion),
                                  VK_API_VERSION_MINOR(props.apiVersion),
                                  VK_API_VERSION_PATCH(props.apiVersion));
                    state.vk_api_str = api_buf;
                    LOGI("Vulkan physical device: vendor=0x%04x device=\"%s\" api=%s",
                         props.vendorID, props.deviceName, api_buf);
                }
                if (vk_destroy_inst) {
                    vk_destroy_inst(instance, nullptr);
                }
            }
        }
    }
    dlclose(vk_lib);

    const BbAndroidGpuFamily family =
        bb_android_classify_gpu(state.gpu_vendor_id, state.gpu_driver_name.c_str());
    state.driver_family = static_cast<int>(family);

    std::string stage_err;
    uint32_t turnip_mode = BB_ANDROID_DRIVER_BUNDLED;
    if (family == BB_ANDROID_GPU_ADRENO) {
        state.turnip_driver_so = ResolveAndStageTurnipDriverSo(meta, turnip_mode, stage_err);
    }

    BbAndroidDriverConfig turnip_cfg{};
    turnip_cfg.mode = turnip_mode;
    turnip_cfg.use_legacy_packaging = 1;
    turnip_cfg.native_library_dir = meta.native_lib_dir.c_str();
    turnip_cfg.app_storage_dir = meta.app_storage_dir.c_str();
    turnip_cfg.custom_driver_so = state.turnip_driver_so.c_str();
    turnip_cfg.expected_driver_name = "Turnip";

    BbAndroidDriverConfig selected{};
    char err_buf[256] = {};
    const BbAndroidDriverConfig* turnip_ptr =
        state.turnip_driver_so.empty() ? nullptr : &turnip_cfg;
    const int sel_rc = bb_android_select_driver_for_gpu(
        state.gpu_vendor_id, state.gpu_driver_name.c_str(), turnip_ptr, &selected, err_buf,
        sizeof(err_buf));
    state.driver_rc = sel_rc;
    state.driver_mode = selected.mode;
    if (sel_rc < 0) {
        state.driver_error = err_buf[0] != '\0' ? err_buf : stage_err;
        state.driver_ready = false;
        state.session_failed = true;
        LOGE("Driver selection failed fail-closed: family=%d rc=%d msg=\"%s\" stage_err=\"%s\"",
             state.driver_family, sel_rc, state.driver_error.c_str(), stage_err.c_str());
        return;
    }

    void* driver_handle = nullptr;
    err_buf[0] = '\0';
    const int open_rc =
        bb_android_open_vulkan_driver(&selected, nullptr, &driver_handle, err_buf, sizeof(err_buf));
    if (open_rc < 0 || !driver_handle) {
        state.driver_rc = open_rc < 0 ? open_rc : -2;
        state.driver_error =
            err_buf[0] != '\0' ? err_buf : "bb_android_open_vulkan_driver failed";
        state.driver_ready = false;
        state.session_failed = true;
        LOGE("bb_android_open_vulkan_driver failed fail-closed: family=%d rc=%d mode=%u msg=\"%s\"",
             state.driver_family, state.driver_rc, selected.mode, state.driver_error.c_str());
        return;
    }

    BbAndroidVulkanCaps probed_caps{};
    char caps_err[256] = {};
    if (bb_android_probe_vulkan_caps_from_handle(driver_handle, &probed_caps, caps_err,
                                                 sizeof(caps_err)) < 0) {
        dlclose(driver_handle);
        state.driver_rc = -3;
        state.driver_error =
            caps_err[0] != '\0' ? caps_err : "failed to probe validated Vulkan driver caps";
        state.driver_ready = false;
        state.session_failed = true;
        LOGE("Validated Vulkan driver caps probe failed fail-closed: msg=\"%s\"",
             state.driver_error.c_str());
        return;
    }

    if (selected.mode == BB_ANDROID_DRIVER_SYSTEM ||
        bb_android_classify_gpu(probed_caps.vendor_id, probed_caps.driver_name) ==
            BB_ANDROID_GPU_MALI) {
        caps_err[0] = '\0';
        if (bb_android_validate_mali_caps(&probed_caps, caps_err, sizeof(caps_err)) < 0) {
            dlclose(driver_handle);
            state.driver_rc = -3;
            state.driver_error =
                caps_err[0] != '\0' ? caps_err : "Tensor/Mali Vulkan 1.3 capability check failed";
            state.driver_ready = false;
            state.session_failed = true;
            LOGE("Tensor/Mali Vulkan 1.3 capability validation failed fail-closed: msg=\"%s\"",
                 state.driver_error.c_str());
            return;
        }
    }

    if (probed_caps.vendor_id != 0) {
        state.gpu_vendor_id = probed_caps.vendor_id;
    }
    if (probed_caps.driver_name[0] != '\0') {
        state.gpu_driver_name = probed_caps.driver_name;
    }
    state.vk_api_version = probed_caps.api_version;
    state.vk_caps_flags = PackVulkanCapsFlags(probed_caps);
    char api_buf[32];
    std::snprintf(api_buf, sizeof(api_buf), "%u.%u.%u",
                  VK_API_VERSION_MAJOR(probed_caps.api_version),
                  VK_API_VERSION_MINOR(probed_caps.api_version),
                  VK_API_VERSION_PATCH(probed_caps.api_version));
    state.vk_api_str = api_buf;

    state.driver_handle = driver_handle;
    state.driver_rc = 0;
    state.driver_mode = selected.mode;
    state.driver_ready = true;
    LOGI("Vulkan driver validated & opened: family=%d mode=%u driver=\"%s\" api=%s caps=0x%x",
         state.driver_family, state.driver_mode, state.gpu_driver_name.c_str(),
         state.vk_api_str.c_str(), state.vk_caps_flags);
}

void VerifyFexRuntimeBridge(ApkRuntimeState& state) {
    state.rt_ver = uncharted_runtime_version();
    state.fex_ver = runtime_fex_abi_version();
    state.fex_ok = bb::android::VerifyRuntimeAbi();
    const uint64_t ctx = bb::android::CreateGuestContext(0x1000, 0x2000);
    const int destroy_rc = ctx != 0 ? bb::android::DestroyGuestContext(ctx) : -1;
    LOGI("FEX bridge verified: abi_ok=%d rt_ver=%u fex_ver=%u ctx=%llu destroy_rc=%d",
         state.fex_ok ? 1 : 0, state.rt_ver, state.fex_ver, static_cast<unsigned long long>(ctx),
         destroy_rc);
}

// Compact 5x7 uppercase/ASCII bitmap font for ANativeWindow_Buffer diagnostics UI.
const uint8_t* Glyph5x7(char raw) {
    const unsigned char c = static_cast<unsigned char>(std::toupper(static_cast<unsigned char>(raw)));
    static constexpr uint8_t kSpace[5] = {0x00, 0x00, 0x00, 0x00, 0x00};
    static constexpr uint8_t kBang[5] = {0x00, 0x00, 0x5F, 0x00, 0x00};
    static constexpr uint8_t kParenL[5] = {0x00, 0x1C, 0x22, 0x41, 0x00};
    static constexpr uint8_t kParenR[5] = {0x00, 0x41, 0x22, 0x1C, 0x00};
    static constexpr uint8_t kPlus[5] = {0x08, 0x08, 0x3E, 0x08, 0x08};
    static constexpr uint8_t kComma[5] = {0x00, 0x50, 0x30, 0x00, 0x00};
    static constexpr uint8_t kDash[5] = {0x08, 0x08, 0x08, 0x08, 0x08};
    static constexpr uint8_t kDot[5] = {0x00, 0x60, 0x60, 0x00, 0x00};
    static constexpr uint8_t kSlash[5] = {0x20, 0x10, 0x08, 0x04, 0x02};
    static constexpr uint8_t kColon[5] = {0x00, 0x36, 0x36, 0x00, 0x00};
    static constexpr uint8_t kEq[5] = {0x14, 0x14, 0x14, 0x14, 0x14};
    static constexpr uint8_t kQ[5] = {0x02, 0x01, 0x51, 0x09, 0x06};
    static constexpr uint8_t kUnder[5] = {0x40, 0x40, 0x40, 0x40, 0x40};
    static constexpr uint8_t kPipe[5] = {0x00, 0x00, 0x7F, 0x00, 0x00};
    static constexpr uint8_t kDigits[10][5] = {
        {0x3E, 0x51, 0x49, 0x45, 0x3E}, {0x00, 0x42, 0x7F, 0x40, 0x00},
        {0x42, 0x61, 0x51, 0x49, 0x46}, {0x21, 0x41, 0x45, 0x4B, 0x31},
        {0x18, 0x14, 0x12, 0x7F, 0x10}, {0x27, 0x45, 0x45, 0x45, 0x39},
        {0x3C, 0x4A, 0x49, 0x49, 0x30}, {0x01, 0x71, 0x09, 0x05, 0x03},
        {0x36, 0x49, 0x49, 0x49, 0x36}, {0x06, 0x49, 0x49, 0x29, 0x1E},
    };
    static constexpr uint8_t kAlpha[26][5] = {
        {0x7E, 0x11, 0x11, 0x11, 0x7E}, {0x7F, 0x49, 0x49, 0x49, 0x36},
        {0x3E, 0x41, 0x41, 0x41, 0x22}, {0x7F, 0x41, 0x41, 0x22, 0x1C},
        {0x7F, 0x49, 0x49, 0x49, 0x41}, {0x7F, 0x09, 0x09, 0x09, 0x01},
        {0x3E, 0x41, 0x49, 0x49, 0x7A}, {0x7F, 0x08, 0x08, 0x08, 0x7F},
        {0x00, 0x41, 0x7F, 0x41, 0x00}, {0x20, 0x40, 0x41, 0x3F, 0x01},
        {0x7F, 0x08, 0x14, 0x22, 0x41}, {0x7F, 0x40, 0x40, 0x40, 0x40},
        {0x7F, 0x02, 0x0C, 0x02, 0x7F}, {0x7F, 0x04, 0x08, 0x10, 0x7F},
        {0x3E, 0x41, 0x41, 0x41, 0x3E}, {0x7F, 0x09, 0x09, 0x09, 0x06},
        {0x3E, 0x41, 0x51, 0x21, 0x5E}, {0x7F, 0x09, 0x19, 0x29, 0x46},
        {0x46, 0x49, 0x49, 0x49, 0x31}, {0x01, 0x01, 0x7F, 0x01, 0x01},
        {0x3F, 0x40, 0x40, 0x40, 0x3F}, {0x1F, 0x20, 0x40, 0x20, 0x1F},
        {0x3F, 0x40, 0x38, 0x40, 0x3F}, {0x63, 0x14, 0x08, 0x14, 0x63},
        {0x07, 0x08, 0x70, 0x08, 0x07}, {0x61, 0x51, 0x49, 0x45, 0x43},
    };
    if (c >= '0' && c <= '9') return kDigits[c - '0'];
    if (c >= 'A' && c <= 'Z') return kAlpha[c - 'A'];
    switch (c) {
        case '!': return kBang;
        case '(': return kParenL;
        case ')': return kParenR;
        case '+': return kPlus;
        case ',': return kComma;
        case '-': return kDash;
        case '.': return kDot;
        case '/': return kSlash;
        case ':': return kColon;
        case '=': return kEq;
        case '?': return kQ;
        case '_': return kUnder;
        case '|': return kPipe;
        default: return kSpace;
    }
}

inline uint32_t PackRgba(uint8_t r, uint8_t g, uint8_t b, uint8_t a = 255) {
    return static_cast<uint32_t>(r) | (static_cast<uint32_t>(g) << 8) |
           (static_cast<uint32_t>(b) << 16) | (static_cast<uint32_t>(a) << 24);
}

void FillRect(const ANativeWindow_Buffer& buf, int x, int y, int w, int h, uint32_t rgba) {
    const int x0 = std::max(0, x);
    const int y0 = std::max(0, y);
    const int x1 = std::min(static_cast<int>(buf.width), x + w);
    const int y1 = std::min(static_cast<int>(buf.height), y + h);
    auto* pixels = static_cast<uint32_t*>(buf.bits);
    for (int py = y0; py < y1; ++py) {
        uint32_t* row = pixels + py * buf.stride;
        for (int px = x0; px < x1; ++px) {
            row[px] = rgba;
        }
    }
}

void DrawText(const ANativeWindow_Buffer& buf, int x, int y, int scale, uint32_t rgba,
              const std::string& text) {
    int cx = x;
    for (const char ch : text) {
        if (cx + 6 * scale > static_cast<int>(buf.width)) break;
        const uint8_t* col = Glyph5x7(ch);
        for (int gx = 0; gx < 5; ++gx) {
            const uint8_t bits = col[gx];
            for (int gy = 0; gy < 7; ++gy) {
                if ((bits >> gy) & 1) {
                    FillRect(buf, cx + gx * scale, y + gy * scale, scale, scale, rgba);
                }
            }
        }
        cx += 6 * scale;
    }
}

void RenderSurfaceFrame(ANativeWindow* window, const ApkRuntimeState& s) {
    if (!window) return;
    const int32_t w = ANativeWindow_getWidth(window);
    const int32_t h = ANativeWindow_getHeight(window);
    if (w <= 0 || h <= 0) return;

    ANativeWindow_setBuffersGeometry(window, w, h, WINDOW_FORMAT_RGBA_8888);
    ANativeWindow_Buffer buf{};
    if (ANativeWindow_lock(window, &buf, nullptr) != 0 || !buf.bits) {
        return;
    }

    const uint32_t bg = PackRgba(18, 24, 34);
    const uint32_t card = PackRgba(34, 42, 56);
    const uint32_t border = PackRgba(212, 160, 62);
    const uint32_t title_col = PackRgba(245, 240, 224);
    const uint32_t text_col = PackRgba(206, 214, 226);
    const uint32_t ok_col = PackRgba(112, 224, 152);
    const uint32_t warn_col = PackRgba(235, 180, 90);

    FillRect(buf, 0, 0, w, h, bg);

    const int margin = std::max(24, std::min(w, h) / 14);
    const int cw = w - margin * 2;
    const int ch = h - margin * 2;
    const int t = std::max(3, std::min(w, h) / 280);
    FillRect(buf, margin, margin, cw, ch, border);
    FillRect(buf, margin + t, margin + t, cw - 2 * t, ch - 2 * t, card);

    const int scale = std::max(2, std::min(w, h) / 260);
    const int line_h = scale * 12;
    const int lx = margin + scale * 8;
    int ly = margin + scale * 8;

    const char* game_title = "UNCHARTED: DRAKE'S FORTUNE";
    if (s.meta.game_id == "u2") game_title = "UNCHARTED 2: AMONG THIEVES";
    else if (s.meta.game_id == "u3") game_title = "UNCHARTED 3: DRAKE'S DECEPTION";

    DrawText(buf, lx, ly, scale + 1, border, game_title);
    ly += line_h + scale * 4;
    DrawText(buf, lx, ly, scale, title_col, "ANDROID RUNTIME DIAGNOSTICS (STAGE 7.03 / 7.07)");
    ly += line_h * 2;

    char line[256];
    std::snprintf(line, sizeof(line), "PACKAGE: %s", s.meta.package_name.c_str());
    DrawText(buf, lx, ly, scale, text_col, line);
    ly += line_h;

    const int32_t smallest_dp = g_last_smallest_dp.load(std::memory_order_relaxed);
    std::snprintf(line, sizeof(line), "DISPLAY: %dx%d  SW: %d DP (%s)", w, h, smallest_dp,
                  smallest_dp >= 600 ? "UNFOLDED / FULL USER" : "COVER / LANDSCAPE");
    DrawText(buf, lx, ly, scale, text_col, line);
    ly += line_h;

    std::snprintf(line, sizeof(line), "VULKAN GPU: %s (0X%04X) API %s", s.gpu_driver_name.c_str(),
                  s.gpu_vendor_id, s.vk_api_str.c_str());
    DrawText(buf, lx, ly, scale, ok_col, line);
    ly += line_h;

    std::snprintf(line, sizeof(line), "DRIVER SELECTOR: FAMILY=%d RC=%d MODE=%u", s.driver_family,
                  s.driver_rc, s.driver_mode);
    DrawText(buf, lx, ly, scale, text_col, line);
    ly += line_h;

    std::snprintf(line, sizeof(line), "FEX BRIDGE: ABI=%s RT=%u FEX=%u",
                  s.fex_ok ? "OK" : "FAIL", s.rt_ver, s.fex_ver);
    DrawText(buf, lx, ly, scale, s.fex_ok ? ok_col : warn_col, line);
    ly += line_h;

    std::snprintf(line, sizeof(line), "GAME FILES: %s",
                  s.meta.game_files_present ? "INSTALLED" : "NOT DOWNLOADED (USE SETUP)");
    DrawText(buf, lx, ly, scale, s.meta.game_files_present ? ok_col : warn_col, line);
    ly += line_h;

    std::snprintf(line, sizeof(line), "LAST INPUT: %s", s.last_input.c_str());
    DrawText(buf, lx, ly, scale, text_col, line);

    const int fy = margin + ch - line_h - scale * 6;
    DrawText(buf, lx, fy, scale, border, "TAP SCREEN OR PRESS BACK TO RETURN TO SETUP");

    ANativeWindow_unlockAndPost(window);
    LOGI("Surface frame rendered (%dx%d)", w, h);
}

bool EnsureSessionInitialized(struct android_app* app, ApkRuntimeState* state,
                              int32_t w, int32_t h) {
    if (!app || !state || state->session_failed) {
        return false;
    }
    if (!state->driver_ready) {
        state->session_failed = true;
        LOGE("Refusing session init without validated Vulkan driver: rc=%d msg=\"%s\"",
             state->driver_rc, state->driver_error.c_str());
        if (app->activity) {
            ANativeActivity_finish(app->activity);
        }
        return false;
    }
    if (state->session) {
        return true;
    }

    const uint32_t init_w = (w > 0 && h > 0) ? static_cast<uint32_t>(w) : 1920u;
    const uint32_t init_h = (w > 0 && h > 0) ? static_cast<uint32_t>(h) : 1080u;
    state->session = uncharted_apk_session_create(
        state->meta.game_id.c_str(), state->meta.package_name.c_str(),
        state->meta.native_lib_dir.c_str(), state->meta.app_storage_dir.c_str(),
        state->turnip_driver_so.c_str(), state->gpu_vendor_id, state->gpu_driver_name.c_str(),
        state->vk_api_version, state->vk_caps_flags, init_w, init_h,
        state->meta.game_files_present);

    if (!state->session) {
        state->session_failed = true;
        LOGE("uncharted_apk_session_create failed fail-closed for game_id=%s package=%s",
             state->meta.game_id.c_str(), state->meta.package_name.c_str());
        if (app->activity) {
            ANativeActivity_finish(app->activity);
        }
        return false;
    }

    state->display_w = static_cast<int32_t>(init_w);
    state->display_h = static_cast<int32_t>(init_h);
    const int32_t decision = uncharted_apk_session_first_boot_decision(state->session);
    const char* prompt = uncharted_apk_first_boot_prompt_text();
    LOGI("Stage 7.04 handoff ready (%ux%u): decision=%d prompt=\"%s\"", init_w, init_h, decision,
         prompt ? prompt : "");
    return true;
}

int32_t HandleInputEvent(struct android_app* app, AInputEvent* event) {
    if (!app || !event) {
        return 0;
    }
    auto* state = static_cast<ApkRuntimeState*>(app->userData);
    if (!state || !state->session) {
        return 0;
    }

    const int32_t event_type = AInputEvent_getType(event);
    const int32_t device_id = AInputEvent_getDeviceId(event);

    if (event_type == AINPUT_EVENT_TYPE_KEY) {
        const int32_t key_code = AKeyEvent_getKeyCode(event);
        const int32_t action = AKeyEvent_getAction(event);
        const int32_t meta = AKeyEvent_getMetaState(event);
        const bool shift_held = (meta & AMETA_SHIFT_ON) != 0;
        const bool is_repeat = AKeyEvent_getRepeatCount(event) > 0;
        if (action == AKEY_EVENT_ACTION_UP &&
            (key_code == AKEYCODE_BACK || key_code == AKEYCODE_BUTTON_B)) {
            if (app->activity) {
                ANativeActivity_finish(app->activity);
            }
            return 1;
        }
        const int32_t slint_code = uncharted_apk_session_on_key_event(
            state->session, device_id, key_code, action, shift_held, is_repeat);
        char buf[64];
        std::snprintf(buf, sizeof(buf), "KEY %d ACT %d", key_code, action);
        state->last_input = buf;
        if (app->window) RenderSurfaceFrame(app->window, *state);
        if (slint_code >= 0) {
            const int32_t decision = uncharted_apk_session_first_boot_decision(state->session);
            LOGI("Gamepad KeyEvent: dev=%d key=%d -> slint_code=%d first_boot_decision=%d",
                 device_id, key_code, slint_code, decision);
            return 1;
        }
    } else if (event_type == AINPUT_EVENT_TYPE_MOTION) {
        const int32_t source = AInputEvent_getSource(event);
        const int32_t action = AMotionEvent_getAction(event) & AMOTION_EVENT_ACTION_MASK;
        if ((source & AINPUT_SOURCE_TOUCHSCREEN) == AINPUT_SOURCE_TOUCHSCREEN) {
            if (action == AMOTION_EVENT_ACTION_UP) {
                if (app->activity) {
                    ANativeActivity_finish(app->activity);
                }
                return 1;
            }
            return 0;
        }
        const bool is_gamepad_source =
            ((source & AINPUT_SOURCE_JOYSTICK) == AINPUT_SOURCE_JOYSTICK) ||
            ((source & AINPUT_SOURCE_GAMEPAD) == AINPUT_SOURCE_GAMEPAD) ||
            ((source & AINPUT_SOURCE_DPAD) == AINPUT_SOURCE_DPAD);
        if (!is_gamepad_source) {
            return 0;
        }
        constexpr int32_t kAxes[] = {
            AMOTION_EVENT_AXIS_X,
            AMOTION_EVENT_AXIS_Y,
            AMOTION_EVENT_AXIS_HAT_X,
            AMOTION_EVENT_AXIS_HAT_Y,
        };
        bool handled = false;
        for (const int32_t axis : kAxes) {
            const float value = AMotionEvent_getAxisValue(event, axis, 0);
            const int32_t slint_code =
                uncharted_apk_session_on_axis_event(state->session, device_id, axis, value);
            if (slint_code >= 0) {
                const int32_t decision = uncharted_apk_session_first_boot_decision(state->session);
                LOGI("Gamepad MotionEvent: dev=%d axis=%d val=%.2f -> slint_code=%d decision=%d",
                     device_id, axis, value, slint_code, decision);
                handled = true;
            }
        }
        return handled ? 1 : 0;
    }

    return 0;
}

void HandleAppCmd(struct android_app* app, int32_t cmd) {
    if (!app) {
        return;
    }
    auto* state = static_cast<ApkRuntimeState*>(app->userData);
    if (!state || state->session_failed) {
        return;
    }

    if ((cmd == APP_CMD_INIT_WINDOW || cmd == APP_CMD_WINDOW_RESIZED ||
         cmd == APP_CMD_GAINED_FOCUS || cmd == APP_CMD_CONFIG_CHANGED) &&
        app->window) {
        RequestUiBarsAndOrientation();
        const int32_t w = ANativeWindow_getWidth(app->window);
        const int32_t h = ANativeWindow_getHeight(app->window);
        if (!state->session) {
            if (EnsureSessionInitialized(app, state, w, h)) {
                RenderSurfaceFrame(app->window, *state);
            }
            return;
        }
        if (w > 0 && h > 0) {
            state->display_w = w;
            state->display_h = h;
            state->timestamp_ms += 200;
            const int32_t rc = uncharted_apk_session_on_display_change(
                state->session, static_cast<uint32_t>(w), static_cast<uint32_t>(h),
                state->timestamp_ms);
            LOGI("Display update (%dx%d) -> rc=%d", w, h, rc);
            RenderSurfaceFrame(app->window, *state);
        }
    }
}

} // namespace

extern "C" void glue_ANativeActivity_onCreate(ANativeActivity* activity, void* saved, size_t size);

extern "C" JNIEXPORT void ANativeActivity_onCreate(ANativeActivity* activity,
                                                   void* saved_state,
                                                   size_t saved_state_size) {
    if (!activity) {
        return;
    }
    jobject stale_ref = nullptr;
    {
        std::lock_guard<std::mutex> lock(g_ui_mutex);
        stale_ref = g_ui_activity_ref;
        g_ui_activity_ref = nullptr;
        g_ui_activity = activity;
        g_ui_vm = activity->vm;
        g_asked_orientation.store(-1, std::memory_order_relaxed);
        if (activity->env && activity->clazz) {
            jobject ref = activity->env->NewGlobalRef(activity->clazz);
            if (!ClearJniException(activity->env)) {
                g_ui_activity_ref = ref;
            } else if (ref) {
                activity->env->DeleteGlobalRef(ref);
            }
        }
        if (g_ui_pipe[0] < 0 && ::pipe(g_ui_pipe) == 0) {
            ::fcntl(g_ui_pipe[0], F_SETFL, O_NONBLOCK);
            ::fcntl(g_ui_pipe[1], F_SETFL, O_NONBLOCK);
            ALooper* looper = ALooper_forThread();
            if (!looper ||
                ALooper_addFd(looper, g_ui_pipe[0], ALOOPER_POLL_CALLBACK, ALOOPER_EVENT_INPUT,
                              OnUiThreadRequest, nullptr) < 0) {
                ::close(g_ui_pipe[0]);
                ::close(g_ui_pipe[1]);
                g_ui_pipe[0] = -1;
                g_ui_pipe[1] = -1;
            }
        }
    }
    if (stale_ref && activity->env) {
        activity->env->DeleteGlobalRef(stale_ref);
    }

    HideSystemBars(activity->env, activity->clazz);
    ApplyPixelFoldOrientation(activity->env, activity->clazz);
    glue_ANativeActivity_onCreate(activity, saved_state, saved_state_size);

    if (activity->callbacks && activity->callbacks->onDestroy != OnNativeActivityDestroy) {
        std::lock_guard<std::mutex> lock(g_ui_mutex);
        g_prev_on_destroy = activity->callbacks->onDestroy;
        activity->callbacks->onDestroy = OnNativeActivityDestroy;
    }
}

void android_main(struct android_app* app) {
    if (!app) {
        return;
    }

    // SPEC.md M9 / #853: FEXCore requires 4096-byte OS memory pages; fail closed on 16 KB kernels.
    const long page_size = sysconf(_SC_PAGESIZE);
    if (page_size != 4096) {
        LOGE("Failing closed on startup: unsupported OS page size %ld bytes (4096 bytes required "
             "for FEXCore)",
             page_size);
        if (app->activity) {
            ANativeActivity_finish(app->activity);
        }
        return;
    }

    ApkRuntimeState state;
    state.meta = QueryAppMetadataViaJni(app->activity);
    LOGI("Booting thin APK: game_id=%s package=%s m9_bundled_assets=false game_files_present=%d",
         state.meta.game_id.c_str(), state.meta.package_name.c_str(),
         state.meta.game_files_present ? 1 : 0);

    VerifyFexRuntimeBridge(state);
    ProbeVulkanGpuAndDriver(state.meta, state);
    if (!state.driver_ready || state.session_failed) {
        LOGE("Failing closed on startup: Vulkan driver validation failed (rc=%d, msg=\"%s\")",
             state.driver_rc, state.driver_error.c_str());
        if (app->activity) {
            ANativeActivity_finish(app->activity);
        }
    }

    app->userData = &state;
    app->onAppCmd = HandleAppCmd;
    app->onInputEvent = HandleInputEvent;

    if (app->window) {
        const int32_t w = ANativeWindow_getWidth(app->window);
        const int32_t h = ANativeWindow_getHeight(app->window);
        if (EnsureSessionInitialized(app, &state, w, h)) {
            RenderSurfaceFrame(app->window, state);
        }
    }

    while (app->destroyRequested == 0) {
        int events = 0;
        struct android_poll_source* source = nullptr;
        const int ident = ALooper_pollOnce(-1, nullptr, &events, reinterpret_cast<void**>(&source));
        if (ident >= 0 && source) {
            source->process(app, source);
        }
    }

    if (state.session) {
        uncharted_apk_session_destroy(state.session);
        state.session = nullptr;
    }
    if (state.driver_handle) {
        dlclose(state.driver_handle);
        state.driver_handle = nullptr;
    }
    LOGI("Thin APK exiting cleanly: game_id=%s", state.meta.game_id.c_str());
}
