/* Teaching guide — What it does: Minimal NDK bionic C smoke binary verifying `arm64-v8a` toolchain linkage.
 * How it fits: Called by gpu/CMakeLists.txt, android/synthetic/CMakeLists.txt; coordinates with SDL3/SDL.h.
 * What to read next: android/scripts/build_dependencies.sh and crates/runtime/src/android_fex.rs. */
#include <SDL3/SDL.h>

int main(void) {
    const int version = SDL_GetVersion();
    return SDL_VERSIONNUM_MAJOR(version) == 3 ? 0 : 1;
}
