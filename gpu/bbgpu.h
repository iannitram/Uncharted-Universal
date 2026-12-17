/* Teaching guide — What it does: Stable C ABI boundary between the Rust host runtime (`crates/runtime`) and the C++ Vulkan renderer (`gpu/`).
 * How it fits: Called by crates/runtime/c/uncharted_run_main.c, gpu/shim/bbgpu.cpp; coordinates with stdint.h.
 * What to read next: gpu/shim/bbgpu.cpp and crates/runtime/src/loader/entry.rs. */
/* C interface of the GPU library (gpu/): shadPS4's Liverpool/Vulkan video core,
 * GnmDriver, VideoOut and kernel event queues, adapted to the native loader. */
#ifndef BBGPU_H
#define BBGPU_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct {
    uint32_t width, height;
} BbRenderSize;

/* Native surface kinds for host-owned surfaces (#888). */
enum {
    BB_SURFACE_NONE = 0,     /* SDL creates and owns the window (desktop default) */
    BB_SURFACE_METAL = 1,    /* CAMetalLayer* (macOS Route A) */
    BB_SURFACE_ANDROID = 2,  /* ANativeWindow* (Android NativeActivity) */
    BB_SURFACE_HEADLESS = 3, /* Offscreen/headless */
};

typedef struct {
    const char *title;          /* window title */
    const char *serial;         /* CUSA id, names the pipeline cache */
    const char *user_dir;       /* pipeline cache/logs directory */
    uint32_t sdk_version;       /* from the eboot's procparam */
    uint32_t psf_attributes;    /* param.sfo ATTRIBUTE */
    int32_t width, height;      /* initial window size */
    /* Optional: called with the initial window's pixel size before creating the presenter. */
    BbRenderSize (*prepare_render)(uint32_t width, uint32_t height, void *context);
    void *render_context;
    /* Optional host-owned native surface & lifecycle (#888, zero = desktop SDL default). */
    void *native_surface;         /* CAMetalLayer* / ANativeWindow* */
    void *native_display;         /* optional display connection (or NULL) */
    uint32_t native_surface_type; /* BB_SURFACE_* */
    uint32_t external_lifecycle;  /* non-zero: host owns lifecycle (no detached thread / _Exit) */
} BbGpuConfig;
/* Registers kernel event queues (needed with or without graphics). */
void bbgpu_register_kernel(void);
/* Co-op: the game folder and param.sfo identity for the network and PSN libraries. */
void bbnet_configure(const char *app0, const char *serial, const char *title, const char *app_ver);
/* Creates window, Vulkan device, presenter and GPU command processor. */
int bbgpu_init(const BbGpuConfig *config);
/* Dimensions applied by prepare_render, or zero for an unpatched or explicit launch. */
BbRenderSize bbgpu_auto_render_size(void);
/* Camera FOV mode (0 Native, 1 HorPlus, 2 VertPlus) and tangent scale factors (M21c, #434). */
typedef struct {
    uint32_t mode;
    float horizontal, vertical;
} BbFovScale;
BbFovScale bbgpu_fov_scale(void);
/* Centered letterbox/pillarbox rectangle for pre-rendered video/cutscenes (M21d, #435). */
typedef struct {
    uint32_t x, y, width, height;
} BbMovieRect;
BbMovieRect bbgpu_movie_fit_rect(uint32_t screen_w, uint32_t screen_h, uint32_t movie_w, uint32_t movie_h);
/* Centered 16:9 HUD/menu safe-area rectangle inside screen_w x screen_h (M21b, #433). */
BbMovieRect bbgpu_safe_area(uint32_t screen_w, uint32_t screen_h);
/* Presenter resize notification (M21e, #436): returns 1 if a restart prompt is advised. */
int bbgpu_notify_resize(uint32_t width, uint32_t height);
/* Host-owned surface resize hook (#888): updates window dimensions and notifies presenter. */
void bbgpu_resize(uint32_t width, uint32_t height);
/* Explicit teardown for host-owned lifecycle (#888): flushes pipeline cache without _Exit. */
void bbgpu_shutdown(void);
/* Function for an imported NID ("NID#lib#mod"), or 0 when the GPU library does not provide it. */
uintptr_t bbgpu_resolve(const char *scoped_nid);
/* Called first by the loader's SIGSEGV handler: 1 when a GPU page-tracking fault was handled. */
int bbgpu_handle_fault(void *ucontext, void *address);
/* Resumes a GPU speculative-read recovery point (runtime_fault_recover), or returns 0. */
int bbgpu_fault_recover(int sig_or_code, void *context);
/* BB_WRITE_LOG=1: prints the logged GPU-side writes to guest memory near the fault. */
void bbgpu_dump_guest_writes(void *ucontext);
/* Keyboard text entry through the game window (IME dialog). begin returns 0 when
 * no window exists; poll returns 0 typing, 1 confirmed, 2 cancelled (UTF-8 text). */
int bbgpu_text_input_begin(const char *initial_utf8, const char *prompt_utf8);
int bbgpu_text_input_poll(char *out_utf8, uint64_t size);
/* 1 while the in-game settings menu is open: the game's pad input is held neutral. */
int bbgpu_overlay_captures_input(void);
/* The game reads the controller: the frame start of the low latency mode (NVIDIA Reflex / AMD
 * Anti-Lag 2, BB_LOW_LATENCY), which may sleep there until the GPU is ready for the next frame. */
void bbgpu_input_sample(void);
/* The shader cache's last writes, before the process ends without destructors (runtime_quit). */
void bbgpu_prepare_exit(void);
/* Button prompts (button_prompts.cpp), the device used last: 0 keyboard or mouse (pictures of the
 * bound keys), 1 a PlayStation controller (the game's own buttons), 2 an Xbox or other controller
 * (Xbox buttons), 3 a Nintendo controller (Switch Pro or Joy-Con, Nintendo buttons). */
void bbgpu_prompts_controller(int device);
/* Mouse controls: look=1 captures the cursor while the game window has the focus (relative
 * mode). sample returns the motion (pixels) and wheel steps since the last call and the held
 * buttons (1 left, 2 right, 4 middle, 8 X1, 16 X2); 1 while the cursor is captured. */
void bbgpu_mouse_configure(int look);
/* Heading (degrees, about the vertical axis) of the camera the game last rendered with and how old
 * it is; 0 before the first frame with a known camera. */
int bbgpu_camera_yaw(float *yaw_degrees, double *age_seconds);
int bbgpu_mouse_sample(float *dx, float *dy, uint32_t *buttons, int *wheel);
/* In-game trophy notice (the overlay draws it for a few seconds, one at a time): grade 1 platinum,
 * 2 gold, 3 silver, 4 bronze; png is the trophy's icon (a PNG file) or empty. */
void bbgpu_trophy_notify(int grade, const char *game, const char *name, const void *png, uint64_t png_size);
/* Number of symbols registered by the vendored libraries (diagnostics). */
unsigned bbgpu_symbol_count(void);
#ifdef __cplusplus
}
#endif
#endif
