// Teaching guide — What it does: bbport: SDL3 window for the Vulkan swapchain (X11 or Wayland).
// How it fits: Called by CLI/launcher/build entry points; coordinates with cstdlib, cstring.
// What to read next: gpu/bbgpu.h and gpu/shim/bbgpu.cpp.
// bbport: SDL3 window for the Vulkan swapchain (X11 or Wayland).
#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <vector>
#include <SDL3/SDL.h>
#include "common/assert.h"
#include "common/logging/log.h"
#include "sdl_window.h"
#include "bbport_overlay.h"
#include "bbport_xreal.h"
#include "video_core/renderer_vulkan/vk_frame_capture.h"

namespace {
// bbport: mouse input for crates/runtime/src/pad.rs (keyboard and mouse controls). The window thread adds
// the motion, buttons and wheel of its events; the pad sampling takes them (bbgpu_mouse_sample).
std::mutex mouse_mutex;
float mouse_dx{}, mouse_dy{};
int mouse_wheel{};
u32 mouse_buttons{};
std::atomic<bool> mouse_look{false}, mouse_captured{false};
bool window_focused{true};

u32 MouseBit(u8 button) {
    switch (button) {
    case SDL_BUTTON_LEFT: return 1u;
    case SDL_BUTTON_RIGHT: return 2u;
    case SDL_BUTTON_MIDDLE: return 4u;
    case SDL_BUTTON_X1: return 8u;
    case SDL_BUTTON_X2: return 16u;
    default: return 0u;
    }
}

#if !defined(_WIN32) && SDL_VERSION_ATLEAST(3, 4, 0)
std::filesystem::path ExecutableDirectory() {
    std::error_code error;
    const auto exe = std::filesystem::read_symlink("/proc/self/exe", error);
    if (!error && !exe.empty()) {
        return exe.parent_path();
    }
    if (const char* base = SDL_GetBasePath(); base && base[0]) {
        return std::filesystem::path{base};
    }
    return std::filesystem::current_path(error);
}

// The runtime window icon (on Windows the executable's icon resource gives it). Searches
// packaged runtime locations relative to ExecutableDirectory() (root uncharted.ico, AppDir
// uncharted-linux.png, share/icons/...) as well as crates/core/data/icons/ in a source tree.
// Accepts both .png and .ico (taking the largest PNG entry in the .ico).
void SetWindowIcon(SDL_Window* window) {
    const auto exe_dir = ExecutableDirectory();
    const auto parent_dir = exe_dir.parent_path();
    const auto grandparent_dir = parent_dir.parent_path();
    std::vector<std::filesystem::path> candidates = {
        exe_dir / "uncharted.ico",
        exe_dir / "share/icons/hicolor/256x256/apps/uncharted-linux.png",
        exe_dir / "uncharted-linux.png",
        exe_dir / "uncharted.png",
        parent_dir / "uncharted.ico",
        parent_dir / "share/icons/hicolor/256x256/apps/uncharted-linux.png",
        parent_dir / "uncharted-linux.png",
        parent_dir / "uncharted.png",
        parent_dir / "crates/core/data/icons/uncharted.ico",
        parent_dir / "crates/core/data/icons/uncharted.png",
        grandparent_dir / "crates/core/data/icons/uncharted.ico",
        grandparent_dir / "crates/core/data/icons/uncharted.png",
    };
    if (const char* base = SDL_GetBasePath(); base && base[0]) {
        const std::filesystem::path base_dir{base};
        candidates.push_back(base_dir / "uncharted.ico");
        candidates.push_back(base_dir / "../uncharted.ico");
        candidates.push_back(base_dir / "../share/icons/hicolor/256x256/apps/uncharted-linux.png");
        candidates.push_back(base_dir / "../crates/core/data/icons/uncharted.ico");
    }
    candidates.emplace_back("uncharted.ico");
    candidates.emplace_back("crates/core/data/icons/uncharted.ico");
    candidates.emplace_back("crates/core/data/icons/uncharted.png");

    static constexpr u8 png_sig[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
    for (const auto& candidate : candidates) {
        const std::string path = candidate.string();
        size_t size = 0;
        auto* data = static_cast<const u8*>(SDL_LoadFile(path.c_str(), &size));
        if (!data) {
            continue;
        }
        SDL_Surface* icon = nullptr;
        if (size >= sizeof(png_sig) && std::memcmp(data, png_sig, sizeof(png_sig)) == 0) {
            icon = SDL_LoadPNG_IO(SDL_IOFromConstMem(data, size), true);
        } else if (size >= 6 && data[0] == 0 && data[1] == 0 && data[2] == 1 && data[3] == 0) {
            const auto u32_at = [&](size_t at) {
                return u32(data[at]) | u32(data[at + 1]) << 8 | u32(data[at + 2]) << 16 |
                       u32(data[at + 3]) << 24;
            };
            const size_t count = size_t(data[4]) | (size_t(data[5]) << 8);
            u32 best_size = 0, best_offset = 0;
            for (size_t i = 0; i < count && 6 + 16 * (i + 1) <= size; ++i) {
                const u32 image_size = u32_at(6 + 16 * i + 8), offset = u32_at(6 + 16 * i + 12);
                if (image_size > best_size && offset <= size && image_size <= size - offset) {
                    best_size = image_size;
                    best_offset = offset;
                }
            }
            if (best_size) {
                icon = SDL_LoadPNG_IO(SDL_IOFromConstMem(data + best_offset, best_size), true);
            }
        }
        if (icon) {
            SDL_SetWindowIcon(window, icon);
            SDL_DestroySurface(icon);
            SDL_free(const_cast<u8*>(data));
            return;
        }
        SDL_free(const_cast<u8*>(data));
    }
}
#else
void SetWindowIcon(SDL_Window*) {}
#endif
} // namespace

extern "C" void bbgpu_mouse_configure(int look) {
    mouse_look = look != 0;
}

extern "C" int bbgpu_mouse_sample(float* dx, float* dy, uint32_t* buttons, int* wheel) {
    std::scoped_lock lock{mouse_mutex};
    *dx = mouse_dx;
    *dy = mouse_dy;
    *buttons = mouse_buttons;
    *wheel = mouse_wheel;
    mouse_dx = mouse_dy = 0.0f;
    mouse_wheel = 0;
    return mouse_captured ? 1 : 0;
}

namespace Frontend {

WindowSDL::WindowSDL(s32 width_, s32 height_, const char* title, bool follow_display)
    : width{width_}, height{height_} {
    // Gamepads are sampled by crates/runtime/src/pad.rs; their events are pumped here with the window's.
    // Linux fork: they keep working while the window does not have the focus (issue #74; the
    // same hint as runtime_pad_hints in crates/runtime/src/pad.rs).
    SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    if (!SDL_InitSubSystem(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD)) {
        UNREACHABLE_MSG("Failed to initialize SDL video: {}", SDL_GetError());
    }
    BbXreal::GlobalMonitor().Poll(true);
    const char* fullscreen = std::getenv("BB_FULLSCREEN");
    const bool fullscreen_desktop = fullscreen && fullscreen[0] == '1';
    if (follow_display && !fullscreen_desktop) {
        const auto display = SDL_GetPrimaryDisplay();
        SDL_Rect usable{};
        const auto* mode = SDL_GetDesktopDisplayMode(display);
        if (mode && mode->w > 0 && mode->h > 0 &&
            SDL_GetDisplayUsableBounds(display, &usable) && usable.w > 0 && usable.h > 0) {
            const double scale = std::min(double(std::min(width_, usable.w)) / mode->w,
                                          double(std::min(height_, usable.h)) / mode->h);
            width_ = std::max(1, int(mode->w * scale + 0.5));
            height_ = std::max(1, int(mode->h * scale + 0.5));
        }
    }
    SDL_PropertiesID props = SDL_CreateProperties();
    SDL_SetStringProperty(props, SDL_PROP_WINDOW_CREATE_TITLE_STRING, title);
    SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_X_NUMBER, SDL_WINDOWPOS_CENTERED);
    SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_Y_NUMBER, SDL_WINDOWPOS_CENTERED);
    SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_WIDTH_NUMBER, width_);
    SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_HEIGHT_NUMBER, height_);
    SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_RESIZABLE_BOOLEAN, true);
    SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_VULKAN_BOOLEAN, true);
    SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_HIGH_PIXEL_DENSITY_BOOLEAN, true);
    SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_FULLSCREEN_BOOLEAN, fullscreen_desktop);
    base_title = title;
    window = SDL_CreateWindowWithProperties(props);
    SDL_DestroyProperties(props);
    ASSERT_MSG(window, "Failed to create window: {}", SDL_GetError());
    SetWindowIcon(window);

    const char* driver = SDL_GetCurrentVideoDriver();
    const SDL_PropertiesID wp = SDL_GetWindowProperties(window);
#ifdef _WIN32
    if (driver && !std::strcmp(driver, "windows")) {
        window_info.type = WindowSystemType::Windows;
        window_info.render_surface = SDL_GetPointerProperty(wp, SDL_PROP_WINDOW_WIN32_HWND_POINTER, nullptr);
    } else
#endif
    if (driver && !std::strcmp(driver, "x11")) {
        window_info.type = WindowSystemType::X11;
        window_info.display_connection = SDL_GetPointerProperty(wp, SDL_PROP_WINDOW_X11_DISPLAY_POINTER, nullptr);
        window_info.render_surface = reinterpret_cast<void*>(SDL_GetNumberProperty(wp, SDL_PROP_WINDOW_X11_WINDOW_NUMBER, 0));
    } else if (driver && !std::strcmp(driver, "wayland")) {
        window_info.type = WindowSystemType::Wayland;
        window_info.display_connection = SDL_GetPointerProperty(wp, SDL_PROP_WINDOW_WAYLAND_DISPLAY_POINTER, nullptr);
        window_info.render_surface = SDL_GetPointerProperty(wp, SDL_PROP_WINDOW_WAYLAND_SURFACE_POINTER, nullptr);
    } else if (driver && !std::strcmp(driver, "cocoa")) {
        window_info.type = WindowSystemType::Metal;
        window_info.render_surface = SDL_GetPointerProperty(wp, SDL_PROP_WINDOW_COCOA_WINDOW_POINTER, nullptr);
    } else if (driver && !std::strcmp(driver, "android")) {
        window_info.type = WindowSystemType::Android;
        window_info.render_surface = SDL_GetPointerProperty(wp, SDL_PROP_WINDOW_ANDROID_WINDOW_POINTER, nullptr);
    } else {
        UNREACHABLE_MSG("Unsupported SDL video driver {}", driver ? driver : "(none)");
    }
    int w = 0, h = 0;
    SDL_GetWindowSizeInPixels(window, &w, &h);
    width = w;
    height = h;
    LOG_INFO(Frontend, "Window {}x{} on {}", w, h, driver);
}

WindowSDL::WindowSDL(s32 width_, s32 height_, WindowSystemInfo external_info)
    : width{width_ > 0 ? width_ : 1280}, height{height_ > 0 ? height_ : 720},
      window{nullptr}, window_info{external_info} {
    BbXreal::GlobalMonitor().Poll(true);
    LOG_INFO(Frontend, "External host surface {}x{} (type={})", GetWidth(), GetHeight(),
             static_cast<u32>(window_info.type));
}

WindowSDL::~WindowSDL() {
    if (window) {
        SDL_DestroyWindow(window);
    }
}

void WindowSDL::BeginTextInput(const std::string& initial, const std::string& prompt) {
    std::scoped_lock lock{text_mutex};
    text = initial;
    text_prompt = prompt;
    text_state = 0;
    text_requested = true;
}

int WindowSDL::PollTextInput(std::string& out) {
    std::scoped_lock lock{text_mutex};
    out = text;
    return text_state;
}

void WindowSDL::UpdateTextTitle() {
    const std::string title = text_active ? base_title + " \u2014 " + text_prompt + ": " + text + "_  (Enter = OK, Esc = cancel)"
                                          : base_title;
    if (window) {
        SDL_SetWindowTitle(window, title.c_str());
    }
    BbOverlay::SetTextEntry(text_active, text_prompt, text);
}

bool WindowSDL::PollEvents() {
    if (!window) {
        BbXreal::GlobalMonitor().Poll(false);
        return is_open.load(std::memory_order_relaxed);
    }
    {
        std::scoped_lock lock{text_mutex};
        if (text_requested) { // SDL text input must be toggled from the window thread
            text_requested = false;
            text_active = true;
            SDL_StartTextInput(window);
            UpdateTextTitle();
        }
    }
    if (!text_active) {
        BbOverlay::UpdateTextInput(window);
    }
    // Mouse look holds the cursor in the window (relative mode) while the game has the focus;
    // the settings menu, text entry and a held Left Alt give it back.
    {
        const bool* keys = SDL_GetKeyboardState(nullptr);
        const bool want = mouse_look && window_focused && !text_active &&
                          !BbOverlay::CapturesInput() && !(keys && keys[SDL_SCANCODE_LALT]);
        if (want != mouse_captured) {
            SDL_SetWindowRelativeMouseMode(window, want);
            mouse_captured = want;
            std::scoped_lock lock{mouse_mutex};
            mouse_dx = mouse_dy = 0.0f;
            mouse_buttons = 0;
        }
    }
    bool xreal_display_changed = false;
    SDL_Event event;
    while (SDL_PollEvent(&event)) {
        if (text_active && (event.type == SDL_EVENT_TEXT_INPUT || event.type == SDL_EVENT_KEY_DOWN)) {
            std::scoped_lock lock{text_mutex};
            if (event.type == SDL_EVENT_TEXT_INPUT) {
                text += event.text.text;
            } else if (event.key.key == SDLK_BACKSPACE && !text.empty()) {
                size_t cut = text.size() - 1; // drop one UTF-8 code point
                while (cut > 0 && (static_cast<unsigned char>(text[cut]) & 0xC0) == 0x80) --cut;
                text.erase(cut);
            } else if (event.key.key == SDLK_RETURN || event.key.key == SDLK_KP_ENTER || event.key.key == SDLK_ESCAPE) {
                text_state = event.key.key == SDLK_ESCAPE ? 2 : 1;
                text_active = false;
                SDL_StopTextInput(window);
            }
            UpdateTextTitle();
            continue;
        }
        // BB_TEXTURE_DUMP=1: F10 saves the textures of the next frame (user/texture_dump).
        if (event.type == SDL_EVENT_KEY_DOWN && event.key.key == SDLK_F10 && !event.key.repeat) {
            Vulkan::FrameCapture::ArmTextureDump();
        }
        // The controller finishes the text dialog too: Cross (A) accepts, Circle (B) cancels.
        if (text_active && event.type == SDL_EVENT_GAMEPAD_BUTTON_DOWN &&
            (event.gbutton.button == SDL_GAMEPAD_BUTTON_SOUTH ||
             event.gbutton.button == SDL_GAMEPAD_BUTTON_EAST)) {
            std::scoped_lock lock{text_mutex};
            text_state = event.gbutton.button == SDL_GAMEPAD_BUTTON_SOUTH ? 1 : 2;
            text_active = false;
            SDL_StopTextInput(window);
            UpdateTextTitle();
            continue;
        }
        if (BbOverlay::HandleEvent(event)) {
            continue;
        }
        switch (event.type) {
        case SDL_EVENT_MOUSE_MOTION:
            if (mouse_captured) {
                std::scoped_lock lock{mouse_mutex};
                mouse_dx += event.motion.xrel;
                mouse_dy += event.motion.yrel;
            }
            break;
        case SDL_EVENT_MOUSE_BUTTON_DOWN:
        case SDL_EVENT_MOUSE_BUTTON_UP: {
            std::scoped_lock lock{mouse_mutex};
            if (event.type == SDL_EVENT_MOUSE_BUTTON_DOWN && !BbOverlay::CapturesInput()) {
                mouse_buttons |= MouseBit(event.button.button);
            } else {
                mouse_buttons &= ~MouseBit(event.button.button);
            }
            break;
        }
        case SDL_EVENT_MOUSE_WHEEL: {
            std::scoped_lock lock{mouse_mutex};
            const float y = event.wheel.direction == SDL_MOUSEWHEEL_FLIPPED ? -event.wheel.y : event.wheel.y;
            mouse_wheel += y > 0 ? 1 : y < 0 ? -1 : 0;
            break;
        }
        case SDL_EVENT_WINDOW_FOCUS_GAINED:
            window_focused = true;
            break;
        case SDL_EVENT_WINDOW_FOCUS_LOST: {
            window_focused = false;
            std::scoped_lock lock{mouse_mutex};
            mouse_buttons = 0;
            break;
        }
        case SDL_EVENT_DISPLAY_ADDED:
        case SDL_EVENT_DISPLAY_REMOVED:
        case SDL_EVENT_DISPLAY_CURRENT_MODE_CHANGED:
        case SDL_EVENT_DISPLAY_DESKTOP_MODE_CHANGED:
        case SDL_EVENT_DISPLAY_CONTENT_SCALE_CHANGED:
        case SDL_EVENT_WINDOW_DISPLAY_CHANGED:
            xreal_display_changed = true;
            break;
        case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
        case SDL_EVENT_WINDOW_RESIZED: {
            int w = 0, h = 0;
            SDL_GetWindowSizeInPixels(window, &w, &h);
            width = w;
            height = h;
            xreal_display_changed = true;
            break;
        }
        case SDL_EVENT_QUIT:
        case SDL_EVENT_WINDOW_CLOSE_REQUESTED:
            is_open = false;
            break;
        default:
            break;
        }
    }
    BbXreal::GlobalMonitor().Poll(xreal_display_changed);
    return is_open;
}

} // namespace Frontend
