/* Teaching guide — What it does: JNI bridge connecting `org.saverelay.SaveRelay` Java methods to `libsave_relay.a` C FFI callbacks.
 * How it fits: Called by android/scripts/build_apks.sh; coordinates with jni.h, stdint.h.
 * What to read next: android/scripts/build_apks.sh and android/driver_loader.h. */
#include <jni.h>
#include <limits.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "save_relay.h"

static JavaVM *g_vm = NULL;
static pthread_mutex_t g_host_mutex = PTHREAD_MUTEX_INITIALIZER;
static jobject g_host = NULL;
static jmethodID g_credential_get = NULL;
static jmethodID g_credential_set = NULL;
static jmethodID g_credential_delete = NULL;
static jmethodID g_http = NULL;

typedef struct HostSnapshot {
  jobject host_local;
  jmethodID credential_get;
  jmethodID credential_set;
  jmethodID credential_delete;
  jmethodID http;
} HostSnapshot;

static int clear_jni_exception(JNIEnv *env) {
  if (env != NULL && (*env)->ExceptionCheck(env)) {
    (*env)->ExceptionClear(env);
    return 1;
  }
  return 0;
}

static JNIEnv *get_env(int *attached) {
  JNIEnv *env = NULL;
  *attached = 0;
  if (g_vm == NULL) {
    return NULL;
  }
  jint status = (*g_vm)->GetEnv(g_vm, (void **)&env, JNI_VERSION_1_6);
  if (status == JNI_EDETACHED) {
    if ((*g_vm)->AttachCurrentThread(g_vm, (void **)&env, NULL) != JNI_OK) {
      return NULL;
    }
    *attached = 1;
  } else if (status != JNI_OK) {
    return NULL;
  }
  return env;
}

static void release_env(int attached) {
  if (attached && g_vm != NULL) {
    (*g_vm)->DetachCurrentThread(g_vm);
  }
}

static int acquire_host_snapshot(JNIEnv *env, HostSnapshot *out) {
  memset(out, 0, sizeof(*out));
  if (env == NULL) {
    return 0;
  }
  pthread_mutex_lock(&g_host_mutex);
  if (g_host != NULL) {
    out->host_local = (*env)->NewLocalRef(env, g_host);
    if (clear_jni_exception(env)) {
      if (out->host_local != NULL) {
        (*env)->DeleteLocalRef(env, out->host_local);
        out->host_local = NULL;
      }
    } else if (out->host_local != NULL) {
      out->credential_get = g_credential_get;
      out->credential_set = g_credential_set;
      out->credential_delete = g_credential_delete;
      out->http = g_http;
    }
  }
  pthread_mutex_unlock(&g_host_mutex);
  return out->host_local != NULL;
}

static void release_host_snapshot(JNIEnv *env, HostSnapshot *snap) {
  if (env != NULL && snap != NULL && snap->host_local != NULL) {
    (*env)->DeleteLocalRef(env, snap->host_local);
    snap->host_local = NULL;
  }
}

/* Converts standard UTF-8 (including 4-byte non-BMP code points) to a Java
 * UTF-16 jstring via NewString, avoiding Modified UTF-8 corruption/CheckJNI
 * aborts from NewStringUTF. */
static jstring utf8_to_jstring(JNIEnv *env, const char *utf8) {
  if (env == NULL || utf8 == NULL) {
    return NULL;
  }
  size_t byte_len = strlen(utf8);
  if (byte_len == 0) {
    jchar empty = 0;
    jstring jstr = (*env)->NewString(env, &empty, 0);
    if (clear_jni_exception(env)) {
      if (jstr != NULL) {
        (*env)->DeleteLocalRef(env, jstr);
      }
      return NULL;
    }
    return jstr;
  }
  /* Every valid UTF-8 byte sequence produces at most 1 UTF-16 code unit per
   * input byte (1->1, 2->1, 3->1, 4->2; invalid byte -> 1 U+FFFD). */
  if (byte_len > (size_t)INT32_MAX || byte_len > SIZE_MAX / sizeof(jchar)) {
    return NULL;
  }
  jchar *utf16 = (jchar *)malloc(byte_len * sizeof(jchar));
  if (utf16 == NULL) {
    return NULL;
  }

  const uint8_t *p = (const uint8_t *)utf8;
  size_t i = 0;
  size_t out_len = 0;
  while (i < byte_len) {
    uint8_t b0 = p[i];
    if (b0 < 0x80u) {
      utf16[out_len++] = (jchar)b0;
      i += 1;
    } else if (b0 >= 0xC2u && b0 <= 0xDFu && i + 1 < byte_len &&
               (p[i + 1] & 0xC0u) == 0x80u) {
      uint32_t cp = ((uint32_t)(b0 & 0x1Fu) << 6) | (uint32_t)(p[i + 1] & 0x3Fu);
      utf16[out_len++] = (jchar)cp;
      i += 2;
    } else if (b0 >= 0xE0u && b0 <= 0xEFu && i + 2 < byte_len) {
      uint8_t b1 = p[i + 1];
      uint8_t b2 = p[i + 2];
      int valid_b1 = (b0 == 0xE0u) ? (b1 >= 0xA0u && b1 <= 0xBFu)
                     : (b0 == 0xEDu) ? (b1 >= 0x80u && b1 <= 0x9Fu)
                                     : ((b1 & 0xC0u) == 0x80u);
      if (valid_b1 && (b2 & 0xC0u) == 0x80u) {
        uint32_t cp = ((uint32_t)(b0 & 0x0Fu) << 12) |
                      ((uint32_t)(b1 & 0x3Fu) << 6) |
                      (uint32_t)(b2 & 0x3Fu);
        utf16[out_len++] = (jchar)cp;
        i += 3;
      } else {
        utf16[out_len++] = (jchar)0xFFFDu;
        i += 1;
      }
    } else if (b0 >= 0xF0u && b0 <= 0xF4u && i + 3 < byte_len) {
      uint8_t b1 = p[i + 1];
      uint8_t b2 = p[i + 2];
      uint8_t b3 = p[i + 3];
      int valid_b1 = (b0 == 0xF0u) ? (b1 >= 0x90u && b1 <= 0xBFu)
                     : (b0 == 0xF4u) ? (b1 >= 0x80u && b1 <= 0x8Fu)
                                     : ((b1 & 0xC0u) == 0x80u);
      if (valid_b1 && (b2 & 0xC0u) == 0x80u && (b3 & 0xC0u) == 0x80u) {
        uint32_t cp = ((uint32_t)(b0 & 0x07u) << 18) |
                      ((uint32_t)(b1 & 0x3Fu) << 12) |
                      ((uint32_t)(b2 & 0x3Fu) << 6) |
                      (uint32_t)(b3 & 0x3Fu);
        cp -= 0x10000u;
        utf16[out_len++] = (jchar)(0xD800u + (cp >> 10));
        utf16[out_len++] = (jchar)(0xDC00u + (cp & 0x3FFu));
        i += 4;
      } else {
        utf16[out_len++] = (jchar)0xFFFDu;
        i += 1;
      }
    } else {
      utf16[out_len++] = (jchar)0xFFFDu;
      i += 1;
    }
  }

  jstring jstr = (*env)->NewString(env, utf16, (jsize)out_len);
  free(utf16);
  if (clear_jni_exception(env)) {
    if (jstr != NULL) {
      (*env)->DeleteLocalRef(env, jstr);
    }
    return NULL;
  }
  return jstr;
}

/* Converts a Java UTF-16 jstring to a newly allocated standard UTF-8 C string
 * (properly decoding surrogate pairs into 4-byte UTF-8). Caller must free(). */
static char *jstring_to_utf8(JNIEnv *env, jstring jstr) {
  if (env == NULL || jstr == NULL) {
    return NULL;
  }
  jsize len = (*env)->GetStringLength(env, jstr);
  if (clear_jni_exception(env) || len < 0) {
    return NULL;
  }
  if (len == 0) {
    char *empty = (char *)malloc(1);
    if (empty != NULL) {
      empty[0] = '\0';
    }
    return empty;
  }
  if ((size_t)len > (SIZE_MAX - 1) / 3) {
    return NULL;
  }
  const jchar *chars = (*env)->GetStringChars(env, jstr, NULL);
  if (clear_jni_exception(env)) {
    if (chars != NULL) {
      (*env)->ReleaseStringChars(env, jstr, chars);
      clear_jni_exception(env);
    }
    return NULL;
  }
  if (chars == NULL) {
    return NULL;
  }

  char *out = (char *)malloc((size_t)len * 3 + 1);
  if (out == NULL) {
    (*env)->ReleaseStringChars(env, jstr, chars);
    clear_jni_exception(env);
    return NULL;
  }

  size_t pos = 0;
  for (jsize i = 0; i < len; ++i) {
    uint32_t u = (uint32_t)chars[i];
    if (u >= 0xD800u && u <= 0xDBFFu && i + 1 < len) {
      uint32_t low = (uint32_t)chars[i + 1];
      if (low >= 0xDC00u && low <= 0xDFFFu) {
        uint32_t cp = 0x10000u + (((u - 0xD800u) << 10) | (low - 0xDC00u));
        out[pos++] = (char)(0xF0u | (cp >> 18));
        out[pos++] = (char)(0x80u | ((cp >> 12) & 0x3Fu));
        out[pos++] = (char)(0x80u | ((cp >> 6) & 0x3Fu));
        out[pos++] = (char)(0x80u | (cp & 0x3Fu));
        ++i;
        continue;
      }
    }
    if (u >= 0xD800u && u <= 0xDFFFu) {
      /* Unpaired surrogate -> U+FFFD */
      out[pos++] = (char)0xEFu;
      out[pos++] = (char)0xBFu;
      out[pos++] = (char)0xBDu;
    } else if (u < 0x80u) {
      out[pos++] = (char)u;
    } else if (u < 0x800u) {
      out[pos++] = (char)(0xC0u | (u >> 6));
      out[pos++] = (char)(0x80u | (u & 0x3Fu));
    } else {
      out[pos++] = (char)(0xE0u | (u >> 12));
      out[pos++] = (char)(0x80u | ((u >> 6) & 0x3Fu));
      out[pos++] = (char)(0x80u | (u & 0x3Fu));
    }
  }
  out[pos] = '\0';

  (*env)->ReleaseStringChars(env, jstr, chars);
  clear_jni_exception(env);
  return out;
}

static int host_credential_get(void *user_data, const char *account,
                               uint8_t *buf, size_t cap, size_t *len) {
  (void)user_data;
  if (account == NULL || buf == NULL || len == NULL) {
    return 2;
  }
  int attached = 0;
  int result = 2;
  JNIEnv *env = get_env(&attached);
  if (env == NULL) {
    release_env(attached);
    return 2;
  }
  HostSnapshot snap;
  if (!acquire_host_snapshot(env, &snap) || snap.credential_get == NULL) {
    release_host_snapshot(env, &snap);
    release_env(attached);
    return 2;
  }

  jstring jaccount = utf8_to_jstring(env, account);
  if (jaccount != NULL) {
    jbyteArray secret = (jbyteArray)(*env)->CallObjectMethod(
        env, snap.host_local, snap.credential_get, jaccount);
    if (clear_jni_exception(env)) {
      if (secret != NULL) {
        (*env)->DeleteLocalRef(env, secret);
      }
    } else if (secret == NULL) {
      result = 1;
    } else {
      jsize size = (*env)->GetArrayLength(env, secret);
      if (!clear_jni_exception(env) && size >= 0 && (size_t)size <= cap) {
        if (size > 0) {
          (*env)->GetByteArrayRegion(env, secret, 0, size, (jbyte *)buf);
        }
        if (!clear_jni_exception(env)) {
          *len = (size_t)size;
          result = 0;
        }
      }
      (*env)->DeleteLocalRef(env, secret);
    }
    (*env)->DeleteLocalRef(env, jaccount);
  }

  release_host_snapshot(env, &snap);
  release_env(attached);
  return result;
}

static int host_credential_set(void *user_data, const char *account,
                               const char *secret) {
  (void)user_data;
  if (account == NULL || secret == NULL) {
    return 2;
  }
  int attached = 0;
  int result = 2;
  JNIEnv *env = get_env(&attached);
  if (env == NULL) {
    release_env(attached);
    return 2;
  }
  HostSnapshot snap;
  if (!acquire_host_snapshot(env, &snap) || snap.credential_set == NULL) {
    release_host_snapshot(env, &snap);
    release_env(attached);
    return 2;
  }

  jstring jaccount = utf8_to_jstring(env, account);
  jstring jsecret = utf8_to_jstring(env, secret);
  if (jaccount != NULL && jsecret != NULL) {
    jboolean ok = (*env)->CallBooleanMethod(
        env, snap.host_local, snap.credential_set, jaccount, jsecret);
    if (!clear_jni_exception(env)) {
      result = ok ? 0 : 2;
    }
  }
  if (jaccount != NULL) {
    (*env)->DeleteLocalRef(env, jaccount);
  }
  if (jsecret != NULL) {
    (*env)->DeleteLocalRef(env, jsecret);
  }

  release_host_snapshot(env, &snap);
  release_env(attached);
  return result;
}

static int host_credential_delete(void *user_data, const char *account) {
  (void)user_data;
  if (account == NULL) {
    return 2;
  }
  int attached = 0;
  int result = 2;
  JNIEnv *env = get_env(&attached);
  if (env == NULL) {
    release_env(attached);
    return 2;
  }
  HostSnapshot snap;
  if (!acquire_host_snapshot(env, &snap) || snap.credential_delete == NULL) {
    release_host_snapshot(env, &snap);
    release_env(attached);
    return 2;
  }

  jstring jaccount = utf8_to_jstring(env, account);
  if (jaccount != NULL) {
    jboolean ok = (*env)->CallBooleanMethod(
        env, snap.host_local, snap.credential_delete, jaccount);
    if (!clear_jni_exception(env)) {
      result = ok ? 0 : 2;
    }
    (*env)->DeleteLocalRef(env, jaccount);
  }

  release_host_snapshot(env, &snap);
  release_env(attached);
  return result;
}

static int host_http(void *user_data, const SaveRelayHttpRequest *request,
                     SaveRelayHttpSink *sink) {
  (void)user_data;
  if (request == NULL || sink == NULL || request->method == NULL ||
      request->url == NULL) {
    return 2;
  }
  if (request->body_len > (size_t)INT32_MAX ||
      (request->body_len > 0 && request->body == NULL)) {
    return 2;
  }
  int attached = 0;
  int result = 1;
  JNIEnv *env = get_env(&attached);
  if (env == NULL) {
    release_env(attached);
    return 1;
  }
  HostSnapshot snap;
  if (!acquire_host_snapshot(env, &snap) || snap.http == NULL) {
    release_host_snapshot(env, &snap);
    release_env(attached);
    return 1;
  }

  jstring method = utf8_to_jstring(env, request->method);
  jstring url = utf8_to_jstring(env, request->url);
  jstring headers = request->headers == NULL
                        ? NULL
                        : utf8_to_jstring(env, request->headers);
  int headers_ok = (request->headers == NULL) || (headers != NULL);
  jbyteArray body = (*env)->NewByteArray(env, (jsize)request->body_len);
  if (clear_jni_exception(env)) {
    if (body != NULL) {
      (*env)->DeleteLocalRef(env, body);
      body = NULL;
    }
  }
  if (body != NULL && request->body_len > 0) {
    (*env)->SetByteArrayRegion(env, body, 0, (jsize)request->body_len,
                               (const jbyte *)request->body);
    if (clear_jni_exception(env)) {
      (*env)->DeleteLocalRef(env, body);
      body = NULL;
    }
  }

  if (method != NULL && url != NULL && headers_ok && body != NULL) {
    jbyteArray answer = (jbyteArray)(*env)->CallObjectMethod(
        env, snap.host_local, snap.http, method, url, headers, body,
        (jlong)request->max_response_bytes);
    if (clear_jni_exception(env)) {
      if (answer != NULL) {
        (*env)->DeleteLocalRef(env, answer);
      }
    } else if (answer != NULL) {
      jsize size = (*env)->GetArrayLength(env, answer);
      if (!clear_jni_exception(env) && size >= 8) {
        jbyte *bytes = (*env)->GetByteArrayElements(env, answer, NULL);
        if (clear_jni_exception(env)) {
          if (bytes != NULL) {
            (*env)->ReleaseByteArrayElements(env, answer, bytes, JNI_ABORT);
            clear_jni_exception(env);
          }
          bytes = NULL;
        }
        if (bytes != NULL) {
          const uint8_t *wire = (const uint8_t *)bytes;
          uint32_t status = ((uint32_t)wire[0] << 24) |
                            ((uint32_t)wire[1] << 16) |
                            ((uint32_t)wire[2] << 8) | (uint32_t)wire[3];
          uint32_t header_len = ((uint32_t)wire[4] << 24) |
                                ((uint32_t)wire[5] << 16) |
                                ((uint32_t)wire[6] << 8) | (uint32_t)wire[7];
          if ((size_t)header_len <= (size_t)size - 8) {
            char *header_text = (char *)malloc((size_t)header_len + 1);
            if (header_text != NULL) {
              if (header_len > 0) {
                memcpy(header_text, wire + 8, (size_t)header_len);
              }
              header_text[header_len] = '\0';
              const uint8_t *body_pointer = wire + 8 + header_len;
              size_t body_len = (size_t)size - 8 - (size_t)header_len;
              if (save_relay_http_respond(
                      sink, (uint16_t)status,
                      header_len > 0 ? header_text : NULL,
                      body_len > 0 ? body_pointer : NULL, body_len) == 0) {
                result = 0;
              }
              free(header_text);
            }
          }
          (*env)->ReleaseByteArrayElements(env, answer, bytes, JNI_ABORT);
          clear_jni_exception(env);
        }
      }
      (*env)->DeleteLocalRef(env, answer);
    }
  }

  if (method != NULL) {
    (*env)->DeleteLocalRef(env, method);
  }
  if (url != NULL) {
    (*env)->DeleteLocalRef(env, url);
  }
  if (headers != NULL) {
    (*env)->DeleteLocalRef(env, headers);
  }
  if (body != NULL) {
    (*env)->DeleteLocalRef(env, body);
  }
  release_host_snapshot(env, &snap);
  release_env(attached);
  return result;
}

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
  (void)reserved;
  g_vm = vm;
  return JNI_VERSION_1_6;
}

#define ENTER_STRING(value) jstring_to_utf8(env, (value))

#define LEAVE_STRING(value, chars) \
  do {                             \
    (void)(value);                 \
    free(chars);                   \
  } while (0)

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeInit(
    JNIEnv *env, jobject thiz, jstring home, jstring data, jstring config,
    jstring documents, jobject host) {
  (void)thiz;
  char *home_text = ENTER_STRING(home);
  char *data_text = ENTER_STRING(data);
  char *config_text = ENTER_STRING(config);
  char *documents_text = ENTER_STRING(documents);

  jobject new_host = NULL;
  jmethodID new_credential_get = NULL;
  jmethodID new_credential_set = NULL;
  jmethodID new_credential_delete = NULL;
  jmethodID new_http = NULL;

  if (host != NULL && home_text != NULL && data_text != NULL &&
      config_text != NULL) {
    jclass cls = (*env)->GetObjectClass(env, host);
    if (clear_jni_exception(env)) {
      if (cls != NULL) {
        (*env)->DeleteLocalRef(env, cls);
        cls = NULL;
      }
    }
    if (cls != NULL) {
      new_credential_get = (*env)->GetMethodID(
          env, cls, "credentialGet", "(Ljava/lang/String;)[B");
      if (clear_jni_exception(env)) {
        new_credential_get = NULL;
      }
      new_credential_set = (*env)->GetMethodID(
          env, cls, "credentialSet",
          "(Ljava/lang/String;Ljava/lang/String;)Z");
      if (clear_jni_exception(env)) {
        new_credential_set = NULL;
      }
      new_credential_delete = (*env)->GetMethodID(
          env, cls, "credentialDelete", "(Ljava/lang/String;)Z");
      if (clear_jni_exception(env)) {
        new_credential_delete = NULL;
      }
      new_http = (*env)->GetMethodID(
          env, cls, "http", "(Ljava/lang/String;Ljava/lang/String;"
                            "Ljava/lang/String;[BJ)[B");
      if (clear_jni_exception(env)) {
        new_http = NULL;
      }
      (*env)->DeleteLocalRef(env, cls);
    }
    if (new_credential_get != NULL && new_credential_set != NULL &&
        new_credential_delete != NULL && new_http != NULL) {
      new_host = (*env)->NewGlobalRef(env, host);
      if (clear_jni_exception(env)) {
        if (new_host != NULL) {
          (*env)->DeleteGlobalRef(env, new_host);
          new_host = NULL;
        }
      }
    }
  }

  pthread_mutex_lock(&g_host_mutex);
  jobject old_host = g_host;
  g_host = new_host;
  if (new_host != NULL) {
    g_credential_get = new_credential_get;
    g_credential_set = new_credential_set;
    g_credential_delete = new_credential_delete;
    g_http = new_http;
  } else {
    g_credential_get = NULL;
    g_credential_set = NULL;
    g_credential_delete = NULL;
    g_http = NULL;
  }
  pthread_mutex_unlock(&g_host_mutex);

  if (old_host != NULL) {
    (*env)->DeleteGlobalRef(env, old_host);
  }

  char *line;
  if (new_host != NULL && home_text != NULL && data_text != NULL &&
      config_text != NULL) {
    SaveRelayHost native = {NULL, home_text, data_text, config_text,
                            documents_text, host_credential_get,
                            host_credential_set, host_credential_delete,
                            host_http};
    line = save_relay_init(&native);
  } else {
    line = save_relay_init(NULL);
  }

  LEAVE_STRING(home, home_text);
  LEAVE_STRING(data, data_text);
  LEAVE_STRING(config, config_text);
  LEAVE_STRING(documents, documents_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jstring JNICALL Java_org_saverelay_SaveRelay_nativeRead(
    JNIEnv *env, jobject thiz, jlong pointer) {
  (void)thiz;
  const char *line = (const char *)(intptr_t)pointer;
  if (line == NULL) {
    return NULL;
  }
  return utf8_to_jstring(env, line);
}

JNIEXPORT void JNICALL Java_org_saverelay_SaveRelay_nativeFree(
    JNIEnv *env, jobject thiz, jlong pointer) {
  (void)env;
  (void)thiz;
  save_relay_free((char *)(intptr_t)pointer);
}

JNIEXPORT void JNICALL Java_org_saverelay_SaveRelay_nativeShutdown(
    JNIEnv *env, jobject thiz) {
  (void)thiz;
  char *line = save_relay_init(NULL);
  if (line != NULL) {
    save_relay_free(line);
  }
  pthread_mutex_lock(&g_host_mutex);
  jobject old_host = g_host;
  g_host = NULL;
  g_credential_get = NULL;
  g_credential_set = NULL;
  g_credential_delete = NULL;
  g_http = NULL;
  pthread_mutex_unlock(&g_host_mutex);
  if (old_host != NULL && env != NULL) {
    (*env)->DeleteGlobalRef(env, old_host);
  }
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativePull(
    JNIEnv *env, jobject thiz, jstring manifest, jstring saves,
    jstring resolve) {
  (void)thiz;
  char *manifest_text = ENTER_STRING(manifest);
  char *saves_text = ENTER_STRING(saves);
  char *resolve_text = ENTER_STRING(resolve);
  char *line = save_relay_pull(manifest_text, saves_text, resolve_text);
  LEAVE_STRING(manifest, manifest_text);
  LEAVE_STRING(saves, saves_text);
  LEAVE_STRING(resolve, resolve_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativePush(
    JNIEnv *env, jobject thiz, jstring manifest, jstring saves,
    jstring resolve) {
  (void)thiz;
  char *manifest_text = ENTER_STRING(manifest);
  char *saves_text = ENTER_STRING(saves);
  char *resolve_text = ENTER_STRING(resolve);
  char *line = save_relay_push(manifest_text, saves_text, resolve_text);
  LEAVE_STRING(manifest, manifest_text);
  LEAVE_STRING(saves, saves_text);
  LEAVE_STRING(resolve, resolve_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeStatus(
    JNIEnv *env, jobject thiz, jstring manifest, jstring saves) {
  (void)thiz;
  char *manifest_text = ENTER_STRING(manifest);
  char *saves_text = ENTER_STRING(saves);
  char *line = save_relay_status(manifest_text, saves_text);
  LEAVE_STRING(manifest, manifest_text);
  LEAVE_STRING(saves, saves_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeSetup(
    JNIEnv *env, jobject thiz, jstring server, jstring user, jstring password,
    jstring device, jstring root) {
  (void)thiz;
  char *server_text = ENTER_STRING(server);
  char *user_text = ENTER_STRING(user);
  char *password_text = ENTER_STRING(password);
  char *device_text = ENTER_STRING(device);
  char *root_text = ENTER_STRING(root);
  char *line = save_relay_setup(server_text, user_text, password_text,
                                device_text, root_text);
  LEAVE_STRING(server, server_text);
  LEAVE_STRING(user, user_text);
  LEAVE_STRING(password, password_text);
  LEAVE_STRING(device, device_text);
  LEAVE_STRING(root, root_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeSignInStart(
    JNIEnv *env, jobject thiz, jstring service, jstring redirect,
    jstring device, jstring root) {
  (void)thiz;
  char *service_text = ENTER_STRING(service);
  char *redirect_text = ENTER_STRING(redirect);
  char *device_text = ENTER_STRING(device);
  char *root_text = ENTER_STRING(root);
  char *line = save_relay_sign_in_start(service_text, redirect_text,
                                        device_text, root_text);
  LEAVE_STRING(service, service_text);
  LEAVE_STRING(redirect, redirect_text);
  LEAVE_STRING(device, device_text);
  LEAVE_STRING(root, root_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeSignInFinish(
    JNIEnv *env, jobject thiz, jstring redirect) {
  (void)thiz;
  char *redirect_text = ENTER_STRING(redirect);
  char *line = save_relay_sign_in_finish(redirect_text);
  LEAVE_STRING(redirect, redirect_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeDownloadGameFiles(
    JNIEnv *env, jobject thiz, jstring manifest, jstring dest) {
  (void)thiz;
  char *manifest_text = ENTER_STRING(manifest);
  char *dest_text = ENTER_STRING(dest);
  char *line = save_relay_download_game_files(manifest_text, dest_text);
  LEAVE_STRING(manifest, manifest_text);
  LEAVE_STRING(dest, dest_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeGameFilesStatus(
    JNIEnv *env, jobject thiz, jstring manifest, jstring dest) {
  (void)thiz;
  char *manifest_text = ENTER_STRING(manifest);
  char *dest_text = ENTER_STRING(dest);
  char *line = save_relay_game_files_status(manifest_text, dest_text);
  LEAVE_STRING(manifest, manifest_text);
  LEAVE_STRING(dest, dest_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL
Java_org_saverelay_SaveRelay_nativeGameFilesInstalledWithVerify(
    JNIEnv *env, jobject thiz, jstring app_id, jstring dest, jstring state,
    jint verify) {
  (void)thiz;
  char *app_id_text = ENTER_STRING(app_id);
  char *dest_text = ENTER_STRING(dest);
  char *state_text = ENTER_STRING(state);
  char *line = save_relay_game_files_installed_with_verify(
      app_id_text, dest_text, state_text, (int)verify);
  LEAVE_STRING(app_id, app_id_text);
  LEAVE_STRING(dest, dest_text);
  LEAVE_STRING(state, state_text);
  return (jlong)(intptr_t)line;
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeGameFilesProgress(
    JNIEnv *env, jobject thiz) {
  (void)env;
  (void)thiz;
  return (jlong)(intptr_t)save_relay_game_files_progress();
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeGameFilesCancel(
    JNIEnv *env, jobject thiz) {
  (void)env;
  (void)thiz;
  return (jlong)(intptr_t)save_relay_game_files_cancel();
}

JNIEXPORT jlong JNICALL Java_org_saverelay_SaveRelay_nativeGameFilesCleanup(
    JNIEnv *env, jobject thiz, jstring state) {
  (void)thiz;
  char *state_text = ENTER_STRING(state);
  char *line = save_relay_game_files_cleanup(state_text);
  LEAVE_STRING(state, state_text);
  return (jlong)(intptr_t)line;
}
