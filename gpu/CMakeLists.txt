# Teaching guide — What it does: CMake build definition for `bbgpu`, `bbnet`, Windows `uncharted-run.exe`/`bb-probe.exe`, and 42 GPU unit/bench targets.
# How it fits: Called by build.sh, tests/test_core_delta.py; coordinates with standard library / OS primitives.
# What to read next: gpu/bbgpu.h and docs/shadps4-triage.md.
# bbport GPU library: shadPS4 video core + shader recompiler + Gnm/VideoOut
# drivers, adapted to the native_probe runtime through shims in shim/.
cmake_minimum_required(VERSION 3.24)
project(bbgpu LANGUAGES C CXX)
# Newer libc++ (clang 21+) and libstdc++ (GCC 14+ on Debian 13) no longer include these
# transitively; shadPS4, sirit and FFX sources rely on them across translation units.
foreach(header cstdlib cstring cstdio cstdint cstddef cmath new limits utility algorithm optional tuple bit array vector string string_view memory functional span)
    add_compile_options("$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include ${header}>")
endforeach()
if(WIN32)
    add_compile_options("$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include cwchar>")
endif()
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# bbport (#198): Allow pointing the GPU build at an external shared shadPS4 core tree
# (e.g., a pinned iannitram/shadPS4 gpucore checkout) instead of the vendored gpu/shadps4 copy.
set(BB_SHADPS4_CORE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/shadps4" CACHE PATH
    "Path to the shadPS4 core source tree (video_core, shader_recompiler, common, core/libraries)")
if (NOT IS_ABSOLUTE "${BB_SHADPS4_CORE_DIR}")
    get_filename_component(BB_SHADPS4_CORE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/${BB_SHADPS4_CORE_DIR}" ABSOLUTE)
endif()
foreach(bb_core_sub video_core shader_recompiler common core/libraries)
    if (NOT EXISTS "${BB_SHADPS4_CORE_DIR}/${bb_core_sub}")
        message(FATAL_ERROR
            "BB_SHADPS4_CORE_DIR (${BB_SHADPS4_CORE_DIR}) is missing required directory '${bb_core_sub}'")
    endif()
endforeach()
message(STATUS "shadPS4 core dir: ${BB_SHADPS4_CORE_DIR}")

set(BB_SHADPS4_NET_DIR "${CMAKE_CURRENT_SOURCE_DIR}/shadps4" CACHE PATH
    "Path to the shadNet / network / np source tree (defaults to vendored gpu/shadps4)")
if (NOT IS_ABSOLUTE "${BB_SHADPS4_NET_DIR}")
    get_filename_component(BB_SHADPS4_NET_DIR "${CMAKE_CURRENT_SOURCE_DIR}/${BB_SHADPS4_NET_DIR}" ABSOLUTE)
endif()
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()
# Frame pointers keep the loader's thread dumps (watchdog, SIGUSR2 sampling) walkable.
add_compile_options(-fno-omit-frame-pointer)

# bbport: link-time optimization (BB_LTO, default on) and profile-guided optimization
# (BB_PGO: off, generate = instrumented build writing into BB_PGO_DIR, use = build with that
# profile). Covers bbgpu and the static libraries linked into it. No -march: the same build
# runs on the Steam Deck.
option(BB_LTO "Link-time optimization of bbgpu" ON)
set(BB_PGO "off" CACHE STRING "Profile-guided optimization: off, generate, use")
set(BB_PGO_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../pgo" CACHE PATH "Profile directory")
if (BB_LTO)
    include(CheckIPOSupported)
    check_ipo_supported(RESULT bb_ipo_ok OUTPUT bb_ipo_error)
    if (bb_ipo_ok)
        set(CMAKE_INTERPROCEDURAL_OPTIMIZATION ON)
    else()
        message(WARNING "LTO unavailable: ${bb_ipo_error}")
    endif()
endif()
if (BB_PGO MATCHES "^(generate|use)$" AND CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    # Functions local to a file (static, lambdas, anonymous namespaces, coroutine parts: a fifth
    # of the profile, command processor included) are named in the profile with their source
    # path. Without this the path holds the checkout's folder, so a profile recorded in one
    # folder missed all of them in any other (another worktree, the GitHub runner). The leading
    # folders up to the repository go: names read "gpu/...;f" or "src/...;f" everywhere.
    get_filename_component(bb_repo_root "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
    string(REGEX MATCHALL "/" bb_repo_seps "${bb_repo_root}/")
    list(LENGTH bb_repo_seps bb_repo_depth)
    add_compile_options("SHELL:-mllvm -static-func-strip-dirname-prefix=${bb_repo_depth}")
endif()
if (BB_PGO STREQUAL "generate" AND CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    # perf7, clang (Windows): IR instrumentation; the profile goes where LLVM_PROFILE_FILE says and is
    # written every 30 s by bbgpu.cpp (the game often ends without the exit-time write). Atomic
    # counters: several threads run the same code.
    add_compile_options(-fprofile-generate -fprofile-update=atomic)
    add_link_options(-fprofile-generate)
    add_compile_definitions(BB_PGO_GENERATE BB_PGO_CLANG)
elseif (BB_PGO STREQUAL "use" AND CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    # perf7, clang: the merged profile (llvm-profdata merge -o pgo/merged.profdata pgo/*.profraw).
    # Functions changed since the profile keep the normal optimization. The IR profile's pass
    # names each function whose code changed ("hash mismatch") or that is new ("no profile
    # data"): build.sh counts them, so the build tells when the profile is due again. Warnings
    # only, never errors.
    add_compile_options(-fprofile-use=${BB_PGO_DIR}/merged.profdata
                        "SHELL:-mllvm -pgo-warn-missing-function"
                        -Wbackend-plugin -Wno-error=backend-plugin
                        -Wno-profile-instr-out-of-date -Wno-profile-instr-unprofiled)
elseif (BB_PGO STREQUAL "generate")
    # Atomic counters: the GPU, recording, preparation and copy threads run the same code.
    add_compile_options(-fprofile-generate=${BB_PGO_DIR} -fprofile-update=atomic)
    add_link_options(-fprofile-generate=${BB_PGO_DIR})
    add_compile_definitions(BB_PGO_GENERATE)
elseif (BB_PGO STREQUAL "use")
    # Partial training keeps unprofiled code optimized normally; counters from concurrent
    # threads can be slightly inconsistent (correction). Functions changed since the profile
    # (or built differently for it, bbgpu_init) are compiled without it.
    add_compile_options(-fprofile-use=${BB_PGO_DIR} -fprofile-partial-training
                        -fprofile-correction -Wno-missing-profile -Wno-coverage-mismatch)
endif()

find_package(Vulkan REQUIRED)
# Declared minimum Vulkan-Headers (1.4.x patch). v1.4.344 is the tested, bundled version
# (docs/BUILDING_LINUX.md); newer headers such as 1.4.365 build as well. Read from the header the
# build actually uses, so a stale system copy fails here instead of deep inside a compile.
set(BB_VULKAN_HEADERS_MIN "1.4.344" CACHE STRING "Minimum Vulkan-Headers version (1.4.x)")
set(bb_vk_header "${Vulkan_INCLUDE_DIR}/vulkan/vulkan_core.h")
if (NOT EXISTS "${bb_vk_header}")
    message(FATAL_ERROR "vulkan/vulkan_core.h not found under ${Vulkan_INCLUDE_DIR}")
endif()
file(STRINGS "${bb_vk_header}" bb_vk_version_line REGEX "^#define VK_HEADER_VERSION_COMPLETE")
string(REGEX MATCH "VK_MAKE_API_VERSION\\( *0 *, *([0-9]+) *, *([0-9]+) *, *([0-9]+|VK_HEADER_VERSION) *\\)"
       bb_vk_version_match "${bb_vk_version_line}")
if (NOT bb_vk_version_match)
    message(FATAL_ERROR "Cannot read VK_HEADER_VERSION_COMPLETE from ${bb_vk_header}")
endif()
set(bb_vk_major "${CMAKE_MATCH_1}")
set(bb_vk_minor "${CMAKE_MATCH_2}")
file(STRINGS "${bb_vk_header}" bb_vk_patch_line REGEX "^#define VK_HEADER_VERSION [0-9]+")
string(REGEX MATCH "VK_HEADER_VERSION +([0-9]+)" bb_vk_patch_match "${bb_vk_patch_line}")
if (NOT bb_vk_patch_match)
    message(FATAL_ERROR "Cannot read VK_HEADER_VERSION from ${bb_vk_header}")
endif()
set(bb_vk_patch "${CMAKE_MATCH_1}")
set(bb_vk_found "${bb_vk_major}.${bb_vk_minor}.${bb_vk_patch}")
if (bb_vk_found VERSION_LESS BB_VULKAN_HEADERS_MIN)
    message(FATAL_ERROR "Vulkan-Headers ${bb_vk_found} is older than the minimum "
                        "${BB_VULKAN_HEADERS_MIN} (set BB_VULKAN_HEADERS_MIN to override)")
endif()
message(STATUS "Vulkan-Headers ${bb_vk_found} (minimum ${BB_VULKAN_HEADERS_MIN})")
set(THREADS_PREFER_PTHREAD_FLAG ON)
find_package(Threads REQUIRED)
find_package(fmt REQUIRED)
find_package(Boost REQUIRED)
# bbport (Windows): MSYS2 has no magic_enum/miniz packages; the submodules are used instead.
find_package(magic_enum QUIET)
if (NOT magic_enum_FOUND)
    add_library(magic_enum INTERFACE)
    add_library(magic_enum::magic_enum ALIAS magic_enum)
    target_include_directories(magic_enum INTERFACE third_party/magic_enum/include
                                                    third_party/magic_enum/include/magic_enum)
endif()
find_package(tsl-robin-map REQUIRED)
find_package(VulkanMemoryAllocator CONFIG QUIET)
if (NOT VulkanMemoryAllocator_FOUND)
    # MSYS2 ships the header (include/vma/vk_mem_alloc.h) without a CMake package.
    find_path(VMA_INCLUDE_DIR vk_mem_alloc.h PATH_SUFFIXES vma REQUIRED)
    add_library(VulkanMemoryAllocator INTERFACE)
    add_library(GPUOpen::VulkanMemoryAllocator ALIAS VulkanMemoryAllocator)
    target_include_directories(VulkanMemoryAllocator INTERFACE ${VMA_INCLUDE_DIR})
endif()
find_package(PkgConfig REQUIRED)
pkg_check_modules(XXHASH REQUIRED IMPORTED_TARGET libxxhash)
pkg_check_modules(SDL3 REQUIRED IMPORTED_TARGET sdl3)
# Route A / ARM64 portability (#901): gate X11 behind UNIX AND NOT APPLE AND NOT ANDROID.
if (UNIX AND NOT APPLE AND NOT ANDROID)
    option(BB_ENABLE_X11 "Link X11 (Linux desktop)" ON)
else()
    option(BB_ENABLE_X11 "Link X11 (Linux desktop)" OFF)
endif()
if (BB_ENABLE_X11)
    pkg_check_modules(X11 REQUIRED IMPORTED_TARGET x11)
endif()
# Android arm64-v8a (#620): libbbgpu links without X11 when ANDROID is set; windowing uses
# ANativeWindow / VK_KHR_android_surface supplied by the SDL3 Android host activity.
if (ANDROID)
    target_compile_definitions(Vulkan::Headers INTERFACE VK_USE_PLATFORM_ANDROID_KHR)
endif()
find_package(miniz QUIET)
if (NOT miniz_FOUND)
    set(BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
    set(BUILD_TESTS OFF CACHE BOOL "" FORCE)
    set(BUILD_FUZZERS OFF CACHE BOOL "" FORCE)
    set(BUILD_SHARED_LIBS OFF)
    set(CMAKE_POLICY_VERSION_MINIMUM 3.5)
    add_subdirectory(third_party/miniz EXCLUDE_FROM_ALL)
    unset(CMAKE_POLICY_VERSION_MINIMUM)
    add_library(miniz::miniz ALIAS miniz)
endif()
find_package(Zydis REQUIRED)
find_program(GLSLANG_COMPILER NAMES glslang glslangValidator REQUIRED)

set(SIRIT_USE_SYSTEM_SPIRV_HEADERS OFF CACHE BOOL "" FORCE)
add_subdirectory(third_party/sirit EXCLUDE_FROM_ALL)

# bbport: FSR 3.1 temporal upscaling / frame generation, native Vulkan (MIT, FireBurn/FSR-Vulkan).
set(FFX_VK_PORTABLE_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(FFX_VK_PORTABLE_BUILD_PROBE OFF CACHE BOOL "" FORCE)
add_subdirectory(third_party/fsr-vulkan EXCLUDE_FROM_ALL)
if (TARGET ffx_vulkan_fsr3_vk_backend_1_1_4)
    target_compile_options(ffx_vulkan_fsr3_vk_backend_1_1_4 PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include mutex>")
endif()

# Host shaders -> headers (single source of truth; unused host_shaders/CMakeLists.txt removed).
set(SHADER_SRC ${BB_SHADPS4_CORE_DIR}/video_core/host_shaders)
set(SHADER_INCLUDE ${CMAKE_CURRENT_BINARY_DIR}/include)
set(SHADER_DIR ${SHADER_INCLUDE}/video_core/host_shaders)
set(SHADER_HEADERS "")
function(add_host_shader FILENAME SHADER_NAME)
    set(OUT ${SHADER_DIR}/${SHADER_NAME}.h)
    set(DEPFILE ${OUT}.d)
    string(TOUPPER ${SHADER_NAME} SYMBOL)
    set(DEFINES ${ARGN})
    list(TRANSFORM DEFINES PREPEND "-D")
    add_custom_command(
        OUTPUT ${OUT}
        COMMAND ${CMAKE_COMMAND} -E make_directory ${SHADER_DIR}
        COMMAND ${GLSLANG_COMPILER} --target-env vulkan1.3
                -o ${OUT} --vn ${SYMBOL} --depfile ${DEPFILE}
                ${DEFINES} ${SHADER_SRC}/${FILENAME}
        COMMAND ${CMAKE_COMMAND} "-DHEADER_FILE=${OUT}"
                -P ${SHADER_SRC}/AddShaderHeaderInclude.cmake
        DEPENDS ${GLSLANG_COMPILER} ${SHADER_SRC}/${FILENAME}
                ${SHADER_SRC}/AddShaderHeaderInclude.cmake
        DEPFILE ${DEPFILE}
        BYPRODUCTS ${DEPFILE}
        COMMENT "Building host shader ${FILENAME} -> ${OUT}"
        VERBATIM
    )
    set(SHADER_HEADERS ${SHADER_HEADERS} ${OUT} PARENT_SCOPE)
endfunction()
add_host_shader(color_to_ms_depth.frag color_to_ms_depth_frag)
add_host_shader(ms_image_blit.frag ms_image_blit_frag)
add_host_shader(ms_image_blit.frag ms_image_blit_msaa_frag SRC_MSAA=1)
add_host_shader(fault_buffer_process.comp fault_buffer_process_comp)
add_host_shader(fs_tri.vert fs_tri_vert)
add_host_shader(fsr.comp fsr_easu_comp SAMPLE_EASU=1)
add_host_shader(fsr.comp fsr_rcas_comp SAMPLE_RCAS=1)
add_host_shader(post_process.frag post_process_frag)
add_host_shader(stereo_reproject.frag stereo_reproject_frag)
add_host_shader(camera_motion.comp camera_motion_comp)
add_host_shader(upscale_merge.comp upscale_merge_comp)
add_host_shader(upscale_reactive.comp upscale_reactive_comp)
add_host_shader(taa.comp taa_comp)
add_host_shader(taa_sharpen.comp taa_sharpen_comp)
add_host_shader(taa_sharpen.comp taa_sharpen_ldr_comp LDR_OUTPUT=1)
add_host_shader(buffer_multi_copy.comp buffer_multi_copy_comp)
add_host_shader(depth_resample.frag depth_resample_frag)
add_host_shader(depth_resample.frag depth_stencil_resample_frag HAS_STENCIL=1)
add_host_shader(depth_resample.frag depth_stencil_bits_frag STENCIL_BITS=1)
add_host_shader(camera_motion.comp camera_motion_debug_comp DEBUG_OVERLAY=1)
add_host_shader(frame_gen_inputs.comp frame_gen_inputs_comp)
add_host_shader(frame_gen_ui.comp frame_gen_ui_comp)
foreach(BPP IN ITEMS 8 16 32 64 96 128)
    add_host_shader(tiling.comp tiling_micro_${BPP}_comp BITS_PER_PIXEL=${BPP} IS_MACRO_TILED=0)
    add_host_shader(tiling.comp tiling_macro_${BPP}_comp BITS_PER_PIXEL=${BPP} IS_MACRO_TILED=1)
endforeach()
add_custom_target(host_shaders DEPENDS ${SHADER_HEADERS})

file(GLOB_RECURSE VIDEO_CORE CONFIGURE_DEPENDS ${BB_SHADPS4_CORE_DIR}/video_core/*.cpp)
file(GLOB_RECURSE RECOMPILER CONFIGURE_DEPENDS ${BB_SHADPS4_CORE_DIR}/shader_recompiler/*.cpp)
list(FILTER VIDEO_CORE EXCLUDE REGEX "renderdoc\\.cpp$")
set(COMMON
    ${BB_SHADPS4_CORE_DIR}/common/decoder.cpp ${BB_SHADPS4_CORE_DIR}/common/error.cpp
    ${BB_SHADPS4_CORE_DIR}/common/io_file.cpp ${BB_SHADPS4_CORE_DIR}/common/native_clock.cpp ${BB_SHADPS4_CORE_DIR}/common/number_utils.cpp
    ${BB_SHADPS4_CORE_DIR}/common/path_util.cpp ${BB_SHADPS4_CORE_DIR}/common/rdtsc.cpp ${BB_SHADPS4_CORE_DIR}/common/spin_lock.cpp ${BB_SHADPS4_CORE_DIR}/common/recursive_lock.cpp
    ${BB_SHADPS4_CORE_DIR}/common/string_util.cpp ${BB_SHADPS4_CORE_DIR}/common/thread.cpp ${BB_SHADPS4_CORE_DIR}/common/signal_context.cpp
    shim/common/logging/log.cpp)
file(GLOB AVPLAYER CONFIGURE_DEPENDS ${BB_SHADPS4_CORE_DIR}/core/libraries/avplayer/*.cpp)
# Linux LGPL-2.1 FFmpeg (#896): prefer out/ffmpeg-lgpl built by packaging/linux/build_ffmpeg.sh
# over distro packages (which may carry --enable-gpl / --enable-version3) when present.
if (NOT WIN32 AND NOT APPLE)
    set(BB_FFMPEG_LGPL_PKGCONFIG "${CMAKE_CURRENT_SOURCE_DIR}/../out/ffmpeg-lgpl/lib/pkgconfig")
    if (EXISTS "${BB_FFMPEG_LGPL_PKGCONFIG}/libavcodec.pc")
        if (DEFINED ENV{PKG_CONFIG_PATH} AND NOT "$ENV{PKG_CONFIG_PATH}" STREQUAL "")
            set(ENV{PKG_CONFIG_PATH} "${BB_FFMPEG_LGPL_PKGCONFIG}:$ENV{PKG_CONFIG_PATH}")
        else()
            set(ENV{PKG_CONFIG_PATH} "${BB_FFMPEG_LGPL_PKGCONFIG}")
        endif()
        set(BB_FFMPEG_LGPL_LIB "${CMAKE_CURRENT_SOURCE_DIR}/../out/ffmpeg-lgpl/lib")
    endif()
endif()
pkg_check_modules(FFMPEG REQUIRED IMPORTED_TARGET libavformat libavcodec libavutil libswscale libswresample)
# Includes bbport_settings.cpp, bbport_xreal.cpp, and vertex_input_deny.cpp for every GPU build.
file(GLOB SHIM_SOURCES CONFIGURE_DEPENDS shim/*.cpp shim/*/*.cpp)
# Windows: a DLL cannot leave the runtime_* symbols for bb-probe.exe to resolve, so the
# library is static there and linked into the executable.
if (WIN32)
    set(BBGPU_KIND STATIC)
else()
    set(BBGPU_KIND SHARED)
endif()
add_library(bbgpu ${BBGPU_KIND} ${VIDEO_CORE} ${RECOMPILER} ${COMMON} ${SHIM_SOURCES}
    ${BB_SHADPS4_CORE_DIR}/core/libraries/gnmdriver/gnmdriver.cpp
    ${BB_SHADPS4_CORE_DIR}/core/libraries/videoout/driver.cpp ${BB_SHADPS4_CORE_DIR}/core/libraries/videoout/video_out.cpp
    ${BB_SHADPS4_CORE_DIR}/core/libraries/kernel/equeue.cpp ${AVPLAYER}
    ${BB_SHADPS4_CORE_DIR}/core/libraries/videodec/video_utils.cpp
    ${BB_SHADPS4_CORE_DIR}/core/libraries/videodec/videodec2.cpp ${BB_SHADPS4_CORE_DIR}/core/libraries/videodec/videodec2_impl.cpp)
add_dependencies(bbgpu host_shaders)
# bbport co-op (#963): PS4 network and PSN libraries with the shadNet client, from shadp2p
# (github.com/Wozzardman/shadp2p, GPL-2.0), for private Bloodborne co-op servers.
option(BB_ONLINE "Build and link shadNet/bbnet online co-op support" OFF)
if (BB_ONLINE)
    find_package(Protobuf CONFIG QUIET)
    if (NOT Protobuf_FOUND)
        # distributions with protobuf 3.x (Debian) ship no CMake package.
        find_package(Protobuf REQUIRED)
    endif()
    set(SHADNET_PROTO_OUT "${CMAKE_CURRENT_BINARY_DIR}/shadnet_proto_gen")
    file(MAKE_DIRECTORY "${SHADNET_PROTO_OUT}")
    add_custom_command(
        OUTPUT "${SHADNET_PROTO_OUT}/shadnet.pb.cc" "${SHADNET_PROTO_OUT}/shadnet.pb.h"
        COMMAND protobuf::protoc "--proto_path=${BB_SHADPS4_NET_DIR}/shadnet"
                "--cpp_out=${SHADNET_PROTO_OUT}" "${BB_SHADPS4_NET_DIR}/shadnet/shadnet.proto"
        DEPENDS "${BB_SHADPS4_NET_DIR}/shadnet/shadnet.proto")
    file(GLOB_RECURSE BBNET_SOURCES CONFIGURE_DEPENDS ${BB_SHADPS4_NET_DIR}/core/libraries/network/*.cpp
        ${BB_SHADPS4_NET_DIR}/core/libraries/np/*.cpp ${BB_SHADPS4_NET_DIR}/shadnet/*.cpp)
    # System dialogs and trophies stay in crates/runtime (src/services.rs, src/trophy.rs);
    # their shadPS4 versions need the emulator's UI layers (#839).
    list(FILTER BBNET_SOURCES EXCLUDE REGEX
        "np_sns_facebook_dialog|np_profile_dialog/|np_commerce/")
    find_package(nlohmann_json CONFIG REQUIRED)
    add_library(bbnet STATIC ${BBNET_SOURCES} "${SHADNET_PROTO_OUT}/shadnet.pb.cc" bbnet/bbnet_glue.cpp)
    target_include_directories(bbnet PRIVATE shim "${BB_SHADPS4_NET_DIR}" "${BB_SHADPS4_NET_DIR}/shadnet" "${SHADNET_PROTO_OUT}"
        third_party/imgui third_party/httplib)
    target_link_libraries(bbnet PRIVATE nlohmann_json::nlohmann_json)
    # HTTPS (the community game server only speaks TLS) and gzip replies in cpp-httplib.
    find_package(OpenSSL REQUIRED)
    find_package(ZLIB REQUIRED)
    target_compile_definitions(bbnet PRIVATE CPPHTTPLIB_OPENSSL_SUPPORT CPPHTTPLIB_ZLIB_SUPPORT)
    target_link_libraries(bbnet PRIVATE OpenSSL::SSL OpenSSL::Crypto ZLIB::ZLIB)
    if (WIN32)
        target_sources(bbnet PRIVATE third_party/wepoll/wepoll.c)
        target_include_directories(bbnet PRIVATE third_party/wepoll)
    endif()
    find_path(MINIUPNPC_INCLUDE miniupnpc.h PATH_SUFFIXES miniupnpc REQUIRED)
    find_library(MINIUPNPC_LIBRARY NAMES libminiupnpc.a miniupnpc REQUIRED)
    target_include_directories(bbnet PRIVATE "${MINIUPNPC_INCLUDE}")
    if (WIN32)
        target_compile_definitions(bbnet PRIVATE MINIUPNP_STATICLIB)
    endif()
    target_link_libraries(bbnet PRIVATE "${MINIUPNPC_LIBRARY}")
    target_compile_definitions(bbnet PRIVATE BOOST_ASIO_STANDALONE NDEBUG)
    target_compile_options(bbnet PRIVATE -Wno-deprecated-declarations -Wno-missing-field-initializers)
    target_link_libraries(bbnet PUBLIC Vulkan::Headers fmt::fmt Boost::headers magic_enum::magic_enum
        protobuf::libprotobuf)
    if (WIN32)
        target_compile_definitions(bbnet PUBLIC NOMINMAX WIN32_LEAN_AND_MEAN)
        target_compile_options(bbnet PRIVATE
            $<$<COMPILE_LANGUAGE:CXX>:-include ${CMAKE_CURRENT_SOURCE_DIR}/shim/bb_win_compat.h>)
        target_link_libraries(bbnet PUBLIC ws2_32 iphlpapi bcrypt crypt32)
    endif()
    target_link_libraries(bbgpu PUBLIC bbnet)
    target_compile_definitions(bbgpu PRIVATE BB_ONLINE=1)
endif()
# In-game settings menu: Dear ImGui (third_party/imgui, MIT) with its Vulkan backend, and an
# embedded Cyrillic font (third_party/fonts).
target_sources(bbgpu PRIVATE third_party/imgui/imgui.cpp third_party/imgui/imgui_draw.cpp
    third_party/imgui/imgui_tables.cpp third_party/imgui/imgui_widgets.cpp
    third_party/imgui/backends/imgui_impl_vulkan.cpp)
target_include_directories(bbgpu PRIVATE third_party/imgui third_party/imgui/backends)
target_compile_definitions(bbgpu PRIVATE IMGUI_IMPL_VULKAN_NO_PROTOTYPES
    BB_FONT_PATH="${CMAKE_CURRENT_SOURCE_DIR}/third_party/fonts/DejaVuSans.ttf")
set_source_files_properties(shim/bbport_overlay.cpp PROPERTIES
    OBJECT_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/third_party/fonts/DejaVuSans.ttf)
target_include_directories(bbgpu PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include third_party/half/include)
target_compile_definitions(bbgpu PRIVATE BOOST_ASIO_STANDALONE NDEBUG)
target_compile_options(bbgpu PRIVATE -Wno-deprecated-declarations -Wno-missing-field-initializers)
# Runtime symbols (runtime_memory_*, runtime_process_*) resolve against bb-probe / host app.
if (APPLE)
    target_link_options(bbgpu PRIVATE -Wl,-undefined,dynamic_lookup)
elseif (NOT WIN32)
    target_link_options(bbgpu PRIVATE -Wl,--allow-shlib-undefined "-Wl,-rpath,\$ORIGIN/../lib:\$ORIGIN")
    set_target_properties(bbgpu PROPERTIES
        BUILD_RPATH "\$ORIGIN/../lib;\$ORIGIN"
        INSTALL_RPATH "\$ORIGIN/../lib;\$ORIGIN")
endif()
target_link_libraries(bbgpu PRIVATE ffx-vulkan::portable ffx-vulkan::fsr4-v07-vulkan
    ffx-vulkan::fsr3-vk-framegeneration-3.1.6)
target_link_libraries(bbgpu PUBLIC Vulkan::Headers fmt::fmt Boost::headers magic_enum::magic_enum
    tsl::robin_map GPUOpen::VulkanMemoryAllocator PkgConfig::XXHASH PkgConfig::SDL3 PkgConfig::FFMPEG miniz::miniz Zydis::Zydis sirit Threads::Threads)
if (WIN32)
    # Guest code is entered with the System V ABI; NOMINMAX/WIN32_LEAN_AND_MEAN keep
    # <windows.h> out of the way of std::min/max and the Vulkan/SDL headers.
    target_compile_definitions(bbgpu PUBLIC NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(bbgpu PRIVATE -include ${CMAKE_CURRENT_SOURCE_DIR}/shim/bb_win_compat.h)
    target_include_directories(bbgpu PRIVATE third_party/xbyak)
    target_link_libraries(bbgpu PUBLIC Vulkan::Vulkan ws2_32 iphlpapi bcrypt crypt32 ntdll synchronization winmm onecore dbghelp userenv unwind -pthread)
else()
    if (CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64|amd64)$")
        target_include_directories(bbgpu PRIVATE third_party/xbyak)
    endif()
    if (BB_ENABLE_X11)
        target_link_libraries(bbgpu PUBLIC PkgConfig::X11)
    endif()
endif()

# bbport (Windows): bbgpu is a static library there, so the loader and the HLE runtime are
# linked here, where CMake knows its dependencies (build.sh builds them with ninja).
if (WIN32)
    enable_language(RC)
    file(GLOB BB_ATRAC9 CONFIGURE_DEPENDS ../third_party/LibAtrac9/C/src/*.c)
    add_library(atrac9 STATIC ${BB_ATRAC9})
    target_compile_options(atrac9 PRIVATE -w)
    set_target_properties(atrac9 PROPERTIES C_STANDARD 99 INTERPROCEDURAL_OPTIMIZATION OFF)
    # bb-probe: the C loader src/probe.c and nothing else from src/ (3.17e). The runtime modules,
    # cpu_patch and red_zone (3.14), the benchmark glue and bb_setjmp/bb_longjmp (3.17e) all come
    # from crates/runtime. bb-probe and src/probe.c go when it is retired (3.16, #443).
    add_executable(bb-probe ../src/probe.c ../packaging/windows/bb-probe.rc)
    set_target_properties(bb-probe PROPERTIES C_STANDARD 11 C_EXTENSIONS OFF)
    target_compile_options(bb-probe PRIVATE $<$<COMPILE_LANGUAGE:C>:-Wall -Wextra -Werror>)
    target_include_directories(bb-probe PRIVATE .. ../src)
    target_link_libraries(bb-probe PRIVATE bbgpu atrac9 Zydis::Zydis onecore bcrypt ws2_32 -pthread)
    # crates/runtime (piece 3.01): the runtime modules ported to Rust (src/runtime.c is now its
    # `abi`) and the benchmark mode (#173/#242), a static library linked into bb-probe. It needs
    # cargo with the x86_64-pc-windows-gnullvm target. UNCHARTED_GPU_BUILD (this build directory)
    # tells the crate it is linked with libbbgpu.a here (cfg(uncharted_loader),
    # crates/runtime/build.rs), which builds nothing itself on Windows: CMake builds gpu/ and runs
    # cargo; on Linux the crate's build script builds gpu/ instead (build.sh).
    find_program(BB_CARGO cargo)
    if (NOT BB_CARGO)
        message(FATAL_ERROR "bb-probe needs cargo (rustup target add x86_64-pc-windows-gnullvm): crates/runtime is part of the loader")
    endif()
    set(bb_rust_dir "${CMAKE_CURRENT_BINARY_DIR}/rust")
    set(bb_rust_lib "${bb_rust_dir}/x86_64-pc-windows-gnullvm/release/libuncharted_runtime.a")
    add_custom_target(uncharted_runtime_rust
        COMMAND ${CMAKE_COMMAND} -E env "CARGO_TARGET_DIR=${bb_rust_dir}"
                "UNCHARTED_GPU_BUILD=${CMAKE_CURRENT_BINARY_DIR}"
                ${BB_CARGO} build -p uncharted_runtime --lib --release --target x86_64-pc-windows-gnullvm
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/.."
        BYPRODUCTS "${bb_rust_lib}"
        COMMENT "Building crates/runtime (Rust)"
        USES_TERMINAL)
    add_dependencies(bb-probe uncharted_runtime_rust)
    target_link_libraries(bb-probe PRIVATE "${bb_rust_lib}" kernel32 ntdll userenv ws2_32 dbghelp unwind)
    # The PS4 range (64 GiB - 1 TiB) must stay free: no high-entropy ASLR for heaps and stacks.
    # The guest main thread runs on the process stack: 16 MiB, committed (no stack probes).
    target_link_options(bb-probe PRIVATE -Wl,--disable-high-entropy-va "SHELL:-Xlinker --stack -Xlinker 16777216,16777216")
    # uncharted-run (roadmap 3.17d, #457): the Rust loader (crates/runtime/src/loader/cli.rs) with a
    # C main (crates/runtime/c/uncharted_run_main.c) that hands it the GPU library's entry points.
    # It links the same libraries as bb-probe, minus probe.c, whose runtime_quit/runtime_restart
    # the C main replaces, and no file of src/ (3.17e). bb-probe stays until the live-hardware run
    # is checked and it is retired (3.16, #443).
    add_executable(uncharted-run ../crates/runtime/c/uncharted_run_main.c
        ../packaging/windows/uncharted-run.rc)
    set_target_properties(uncharted-run PROPERTIES C_STANDARD 11 C_EXTENSIONS OFF)
    target_compile_options(uncharted-run PRIVATE $<$<COMPILE_LANGUAGE:C>:-Wall -Wextra -Werror>)
    target_include_directories(uncharted-run PRIVATE ..)
    target_link_libraries(uncharted-run PRIVATE bbgpu atrac9 Zydis::Zydis onecore bcrypt ws2_32 -pthread
        "${bb_rust_lib}" kernel32 ntdll userenv ws2_32 dbghelp unwind)
    add_dependencies(uncharted-run uncharted_runtime_rust)
    target_link_options(uncharted-run PRIVATE -Wl,--disable-high-entropy-va "SHELL:-Xlinker --stack -Xlinker 16777216,16777216")
endif()

# Explicit test targets; neither launches the game nor needs a Vulkan device.
add_executable(motion-history-test EXCLUDE_FROM_ALL ../tests/test_motion_history.cpp)
target_compile_options(motion-history-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_include_directories(motion-history-test PRIVATE ..)
add_executable(motion-shader-test EXCLUDE_FROM_ALL ../tests/test_motion_shaders.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(motion-shader-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" third_party/gcn/include)
target_link_libraries(motion-shader-test PRIVATE bbgpu)
add_executable(wbinvl1-test EXCLUDE_FROM_ALL ../tests/test_wbinvl1.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(wbinvl1-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_link_libraries(wbinvl1-test PRIVATE bbgpu)
add_executable(shader-scalar-64-test EXCLUDE_FROM_ALL ../tests/test_shader_scalar_64.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(shader-scalar-64-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_link_libraries(shader-scalar-64-test PRIVATE bbgpu)
add_executable(image-sample-dref-grad-test EXCLUDE_FROM_ALL ../tests/test_image_sample_dref_grad.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(image-sample-dref-grad-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_options(image-sample-dref-grad-test PRIVATE -UNDEBUG)
target_link_libraries(image-sample-dref-grad-test PRIVATE bbgpu)
add_executable(ui-composition-test EXCLUDE_FROM_ALL ../tests/test_ui_composition.cpp)
target_compile_options(ui-composition-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_include_directories(ui-composition-test PRIVATE ..)

add_executable(scene-resolution-test EXCLUDE_FROM_ALL ../tests/test_scene_resolution.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(scene-resolution-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" third_party/gcn/include)
# The test's Vulkan-Hpp inline methods have a different set of platform extensions
# from vk_platform.cpp. Keep them local and use an explicit dispatcher in the test.
target_compile_options(scene-resolution-test PRIVATE -UNDEBUG -fPIC)
set_source_files_properties(../tests/test_scene_resolution.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(scene-resolution-test PRIVATE bbgpu)
add_executable(taa-shader-test EXCLUDE_FROM_ALL ../tests/test_taa_shader.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(taa-shader-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_options(taa-shader-test PRIVATE -UNDEBUG -fPIC)
set_source_files_properties(../tests/test_taa_shader.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(taa-shader-test PRIVATE bbgpu)
add_dependencies(taa-shader-test host_shaders)

add_executable(camera-motion-test EXCLUDE_FROM_ALL ../tests/test_camera_motion.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(camera-motion-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_options(camera-motion-test PRIVATE -UNDEBUG -fPIC)
target_link_libraries(camera-motion-test PRIVATE bbgpu)
add_dependencies(camera-motion-test host_shaders)

add_executable(dlss-policy-test EXCLUDE_FROM_ALL ../tests/test_dlss_policy.cpp)
target_compile_options(dlss-policy-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_include_directories(dlss-policy-test PRIVATE shim)

add_executable(upscaler-support-test EXCLUDE_FROM_ALL ../tests/test_upscaler_support.cpp
    shim/bbport_settings.cpp)
target_include_directories(upscaler-support-test PRIVATE shim)
target_compile_options(upscaler-support-test PRIVATE -UNDEBUG)

add_executable(settings-roundtrip-test EXCLUDE_FROM_ALL ../tests/test_settings_roundtrip.cpp
    shim/bbport_settings.cpp)
target_include_directories(settings-roundtrip-test PRIVATE shim)
target_compile_options(settings-roundtrip-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(gfx-menu-profiles-test EXCLUDE_FROM_ALL ../tests/test_gfx_menu_profiles.cpp
    shim/bbport_settings.cpp)
target_include_directories(gfx-menu-profiles-test PRIVATE shim)
target_compile_options(gfx-menu-profiles-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(vertex-input-deny-test EXCLUDE_FROM_ALL ../tests/test_vertex_input_deny.cpp
    shim/vertex_input_deny.cpp)
target_include_directories(vertex-input-deny-test PRIVATE shim)
target_compile_options(vertex-input-deny-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(video-pacing-test EXCLUDE_FROM_ALL ../tests/test_video_pacing.cpp)
target_include_directories(video-pacing-test PRIVATE shim)
target_compile_options(video-pacing-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(runtime-resize-test EXCLUDE_FROM_ALL ../tests/test_runtime_resize.cpp)
target_include_directories(runtime-resize-test PRIVATE shim)
target_compile_options(runtime-resize-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(videodec-recovery-test EXCLUDE_FROM_ALL ../tests/test_videodec_recovery.cpp)
target_include_directories(videodec-recovery-test PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(videodec-recovery-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(videodec-bounds-test EXCLUDE_FROM_ALL ../tests/test_videodec_bounds.cpp)
target_include_directories(videodec-bounds-test PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(videodec-bounds-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(expand-image-test EXCLUDE_FROM_ALL ../tests/test_expand_image.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(expand-image-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
# vk_common.h carries clang-only pragmas; GCC (the Linux package build) must not fail on them.
target_compile_options(expand-image-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(expand-image-test PRIVATE bbgpu)

add_executable(tiny-readback-test EXCLUDE_FROM_ALL ../tests/test_tiny_readback.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(tiny-readback-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(tiny-readback-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(tiny-readback-test PRIVATE bbgpu)

add_executable(small-readback-batch-test EXCLUDE_FROM_ALL ../tests/test_small_readback_batch.cpp)
target_include_directories(small-readback-batch-test PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(small-readback-batch-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(macro-mip-tiling-test EXCLUDE_FROM_ALL ../tests/test_macro_mip_tiling.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(macro-mip-tiling-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(macro-mip-tiling-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(macro-mip-tiling-test PRIVATE bbgpu)

add_executable(vram-fallback-test EXCLUDE_FROM_ALL ../tests/test_vram_fallback.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(vram-fallback-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(vram-fallback-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(vram-fallback-test PRIVATE bbgpu)

add_executable(vram-probation-test EXCLUDE_FROM_ALL ../tests/test_vram_probation.cpp)
target_include_directories(vram-probation-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(vram-probation-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-sign-compare)
target_link_libraries(vram-probation-test PRIVATE Vulkan::Headers Boost::headers)

add_executable(clear-state-and-submit-waits-test EXCLUDE_FROM_ALL
    ../tests/test_clear_state_and_submit_waits.cpp
    ${BB_SHADPS4_CORE_DIR}/video_core/amdgpu/regs.cpp)
target_include_directories(clear-state-and-submit-waits-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(clear-state-and-submit-waits-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(clear-state-and-submit-waits-test PRIVATE Vulkan::Headers Boost::headers)

add_executable(bind-state-cache-test EXCLUDE_FROM_ALL
    ../tests/test_bind_state_cache.cpp)
target_include_directories(bind-state-cache-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(bind-state-cache-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(bind-state-cache-test PRIVATE Vulkan::Headers Boost::headers)

add_executable(nv-perf-diag-test EXCLUDE_FROM_ALL
    ../tests/test_nv_perf_diag.cpp)
target_include_directories(nv-perf-diag-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(nv-perf-diag-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(nv-perf-diag-test PRIVATE Vulkan::Headers)

add_executable(signal-flip-gate-test EXCLUDE_FROM_ALL
    ../tests/test_signal_flip_gate.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/bbport_copy.cpp)
target_include_directories(signal-flip-gate-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(signal-flip-gate-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(signal-flip-gate-test PRIVATE Vulkan::Headers Boost::headers Threads::Threads)

# #592: a deferred flip hands its frame back to the GPU command thread (thread model).
add_executable(flip-handback-test EXCLUDE_FROM_ALL
    ../tests/test_flip_handback.cpp
    ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(flip-handback-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(flip-handback-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(flip-handback-test PRIVATE Vulkan::Headers Boost::headers Threads::Threads)

add_executable(u2-stall-guards-test EXCLUDE_FROM_ALL
    ../tests/test_u2_stall_guards.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(u2-stall-guards-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(u2-stall-guards-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(u2-stall-guards-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt)

add_executable(pipeline-cache-claims-test EXCLUDE_FROM_ALL
    ../tests/test_pipeline_cache_claims.cpp
    ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(pipeline-cache-claims-test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" shim ${SHADER_INCLUDE} third_party/gcn/include)
target_include_directories(pipeline-cache-claims-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(pipeline-cache-claims-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
set_source_files_properties(../tests/test_pipeline_cache_claims.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(pipeline-cache-claims-test PRIVATE bbgpu Threads::Threads)
add_dependencies(pipeline-cache-claims-test host_shaders)

add_executable(slot-vector-test EXCLUDE_FROM_ALL
    ../tests/test_slot_vector.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/common/slot_vector_pages.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(slot-vector-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(slot-vector-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(slot-vector-test PRIVATE fmt::fmt)

add_executable(pm4-wait-reg-mem-test EXCLUDE_FROM_ALL
    ../tests/test_pm4_wait_reg_mem.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/common/slot_vector_pages.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(pm4-wait-reg-mem-test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" shim third_party/gcn/include third_party/half/include third_party/magic_enum/include)
target_include_directories(pm4-wait-reg-mem-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(pm4-wait-reg-mem-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(pm4-wait-reg-mem-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt Threads::Threads)
if (WIN32)
    target_compile_definitions(pm4-wait-reg-mem-test PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(pm4-wait-reg-mem-test PRIVATE
        $<$<COMPILE_LANGUAGE:CXX>:-include ${CMAKE_CURRENT_SOURCE_DIR}/shim/bb_win_compat.h>)
    target_link_libraries(pm4-wait-reg-mem-test PRIVATE ws2_32)
endif()

add_executable(op-nclamp-test EXCLUDE_FROM_ALL
    ../tests/test_op_nclamp.cpp
    ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(op-nclamp-test PRIVATE shim ${SHADER_INCLUDE} third_party/gcn/include)
target_include_directories(op-nclamp-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(op-nclamp-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
set_source_files_properties(../tests/test_op_nclamp.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(op-nclamp-test PRIVATE bbgpu Vulkan::Vulkan)
add_dependencies(op-nclamp-test host_shaders)

add_executable(sampler-test EXCLUDE_FROM_ALL
    ../tests/test_sampler.cpp
    ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(sampler-test PRIVATE shim ${SHADER_INCLUDE} third_party/gcn/include)
target_include_directories(sampler-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(sampler-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(sampler-test PRIVATE bbgpu Vulkan::Vulkan)
add_dependencies(sampler-test host_shaders)

add_executable(overlay-layout-test EXCLUDE_FROM_ALL ../tests/test_overlay_layout.cpp)
target_include_directories(overlay-layout-test PRIVATE .. shim)
target_compile_options(overlay-layout-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(shim-thread-safety-test EXCLUDE_FROM_ALL ../tests/test_shim_thread_safety.cpp)
target_include_directories(shim-thread-safety-test PRIVATE shim)
target_compile_options(shim-thread-safety-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(shim-thread-safety-test PRIVATE Threads::Threads)

add_executable(m21-simulated-windows-test EXCLUDE_FROM_ALL ../tests/test_m21_simulated_windows.cpp)
target_include_directories(m21-simulated-windows-test PRIVATE .. shim)
target_compile_options(m21-simulated-windows-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(m21-simulated-windows-test PRIVATE Vulkan::Vulkan)

add_executable(wait-backoff-test EXCLUDE_FROM_ALL
    ../tests/test_wait_backoff.cpp)
target_include_directories(wait-backoff-test PRIVATE shim)
target_compile_options(wait-backoff-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(movie-scaling-test EXCLUDE_FROM_ALL ../tests/test_movie_scaling.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(movie-scaling-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(movie-scaling-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(movie-scaling-test PRIVATE bbgpu)

# Vulkan backend smoke test (command submission and readback, no game graphics): needs a Vulkan
# device, so CI runs it on Mesa lavapipe (.github/workflows/build.yml). It was bb-probe --vulkan-only.
add_executable(vulkan-smoke-test EXCLUDE_FROM_ALL ../tests/test_vulkan_smoke.c)
set_target_properties(vulkan-smoke-test PROPERTIES C_STANDARD 11 C_EXTENSIONS OFF)
target_compile_options(vulkan-smoke-test PRIVATE -Wall -Wextra -Werror)
target_link_libraries(vulkan-smoke-test PRIVATE Vulkan::Vulkan)

add_executable(shared-memory-bounds-test EXCLUDE_FROM_ALL ../tests/test_shared_memory_bounds.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(shared-memory-bounds-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_options(shared-memory-bounds-test PRIVATE -UNDEBUG -fPIC)
set_source_files_properties(../tests/test_shared_memory_bounds.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(shared-memory-bounds-test PRIVATE bbgpu)
add_dependencies(shared-memory-bounds-test host_shaders)

add_executable(nan-guard-test EXCLUDE_FROM_ALL ../tests/test_nan_guard.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(nan-guard-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_options(nan-guard-test PRIVATE -UNDEBUG -fPIC)
set_source_files_properties(../tests/test_nan_guard.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(nan-guard-test PRIVATE bbgpu)
add_dependencies(nan-guard-test host_shaders)

add_executable(stage-specialization-start-test EXCLUDE_FROM_ALL ../tests/test_stage_specialization_start.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(stage-specialization-start-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_options(stage-specialization-start-test PRIVATE -UNDEBUG -fPIC)
set_source_files_properties(../tests/test_stage_specialization_start.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(stage-specialization-start-test PRIVATE bbgpu)
add_dependencies(stage-specialization-start-test host_shaders)

add_executable(button-prompts-test EXCLUDE_FROM_ALL ../tests/test_button_prompts.cpp ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(button-prompts-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/gcn/include)
target_compile_definitions(button-prompts-test PRIVATE TEST_LINK_BBGPU)
target_compile_options(button-prompts-test PRIVATE -UNDEBUG -fPIC)
set_source_files_properties(../tests/test_button_prompts.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(button-prompts-test PRIVATE bbgpu)
add_dependencies(button-prompts-test host_shaders)

add_executable(shader-preload-test EXCLUDE_FROM_ALL ../tests/test_shader_preload.cpp)
target_include_directories(shader-preload-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(shader-preload-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(shader-preload-test PRIVATE fmt::fmt)

add_executable(lru-cache-test EXCLUDE_FROM_ALL ../tests/test_lru_cache.cpp)
target_include_directories(lru-cache-test PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(lru-cache-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(serdes-test EXCLUDE_FROM_ALL ../tests/test_serdes.cpp)
target_include_directories(serdes-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(serdes-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(serdes-test PRIVATE fmt::fmt)

add_executable(shim-boundary-test EXCLUDE_FROM_ALL ../tests/test_shim_boundary.cpp)
target_include_directories(shim-boundary-test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(shim-boundary-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(shim-boundary-test PRIVATE Vulkan::Headers)

add_executable(resolve-overlap-test EXCLUDE_FROM_ALL
    ../tests/test_resolve_overlap.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(resolve-overlap-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(resolve-overlap-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(resolve-overlap-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt)

add_executable(upscaler-latch-test EXCLUDE_FROM_ALL
    ../tests/test_upscaler_latch.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(upscaler-latch-test PRIVATE shim "${BB_SHADPS4_CORE_DIR}")
target_compile_options(upscaler-latch-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(upscaler-latch-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt)

add_executable(fsr411-safety-test EXCLUDE_FROM_ALL
    ../tests/test_fsr411_safety.cpp
    ${BB_SHADPS4_CORE_DIR}/video_core/renderer_vulkan/fsr411/fsr411.cpp)
target_include_directories(fsr411-safety-test PRIVATE "${BB_SHADPS4_CORE_DIR}/video_core/renderer_vulkan/fsr411")
target_compile_options(fsr411-safety-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-missing-field-initializers)
target_link_libraries(fsr411-safety-test PRIVATE Vulkan::Vulkan)

add_executable(stereo-test EXCLUDE_FROM_ALL
    ../tests/test_stereo.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/bbport_settings.cpp
    shim/bbport_xreal.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(stereo-test PRIVATE .. shim "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE})
target_compile_definitions(stereo-test PRIVATE BB_XREAL_NO_SDL=1)
target_compile_options(stereo-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(stereo-test PRIVATE fmt::fmt)
add_dependencies(stereo-test host_shaders)

add_executable(r133-gpu-fixes-test EXCLUDE_FROM_ALL
    ../tests/test_r133_gpu_fixes.cpp
    ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(r133-gpu-fixes-test PRIVATE shim)
target_include_directories(r133-gpu-fixes-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}" third_party/fsr-vulkan/include)
target_compile_options(r133-gpu-fixes-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(r133-gpu-fixes-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt)

add_executable(shadps4-peer-sync-test EXCLUDE_FROM_ALL
    ../tests/test_shadps4_peer_sync.cpp
    ../tests/test_gpu_runtime_stubs.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(shadps4-peer-sync-test PRIVATE shim)
target_include_directories(shadps4-peer-sync-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(shadps4-peer-sync-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-unused-variable)
target_link_libraries(shadps4-peer-sync-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt)
if (WIN32)
    target_link_libraries(shadps4-peer-sync-test PRIVATE ws2_32)
endif()

add_executable(upstream-0316-sync-test EXCLUDE_FROM_ALL
    ../tests/test_upstream_0316_sync.cpp
    ../tests/test_gpu_runtime_stubs.cpp)
target_include_directories(upstream-0316-sync-test PRIVATE shim)
target_include_directories(upstream-0316-sync-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}" ${SHADER_INCLUDE} third_party/magic_enum/include)
target_compile_options(upstream-0316-sync-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
set_source_files_properties(../tests/test_upstream_0316_sync.cpp PROPERTIES
    COMPILE_OPTIONS "-fvisibility=hidden;-fvisibility-inlines-hidden")
target_link_libraries(upstream-0316-sync-test PRIVATE bbgpu Boost::headers Threads::Threads Vulkan::Vulkan)
if (WIN32)
    target_link_libraries(upstream-0316-sync-test PRIVATE synchronization)
endif()

add_executable(route-a-metal-test EXCLUDE_FROM_ALL ../tests/test_route_a_metal.cpp)
target_include_directories(route-a-metal-test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" shim)
target_include_directories(route-a-metal-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(route-a-metal-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(route-a-metal-test PRIVATE Boost::headers)

add_executable(clear-snorm-test EXCLUDE_FROM_ALL
    ../tests/test_clear_snorm.cpp
    ${BB_SHADPS4_CORE_DIR}/common/number_utils.cpp)
target_include_directories(clear-snorm-test PRIVATE third_party/half/include)
target_include_directories(clear-snorm-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(clear-snorm-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)

add_executable(shader-specialization-test EXCLUDE_FROM_ALL
    ../tests/test_shader_specialization.cpp)
target_include_directories(shader-specialization-test PRIVATE shim third_party/gcn/include)
target_include_directories(shader-specialization-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(shader-specialization-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(shader-specialization-test PRIVATE Vulkan::Headers Boost::headers fmt::fmt magic_enum::magic_enum tsl::robin_map)

add_executable(wave9-core-hardening-test EXCLUDE_FROM_ALL
    ../tests/test_wave9_core_hardening.cpp)
target_compile_options(wave9-core-hardening-test PRIVATE -UNDEBUG -Wall -Wextra -Werror)
target_link_libraries(wave9-core-hardening-test PRIVATE Threads::Threads)

add_executable(wave9-vk-safety-test EXCLUDE_FROM_ALL
    ../tests/test_wave9_vk_safety.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(wave9-vk-safety-test PRIVATE shim third_party/gcn/include)
target_include_directories(wave9-vk-safety-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(wave9-vk-safety-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(wave9-vk-safety-test PRIVATE Boost::headers fmt::fmt)

add_executable(wave10-shader-ir-test EXCLUDE_FROM_ALL
    ../tests/test_wave10_shader_ir.cpp
    shim/common/assert.cpp
    shim/common/logging/log.cpp)
target_include_directories(wave10-shader-ir-test PRIVATE shim third_party/gcn/include)
target_include_directories(wave10-shader-ir-test SYSTEM PRIVATE "${BB_SHADPS4_CORE_DIR}")
target_compile_options(wave10-shader-ir-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas)
target_link_libraries(wave10-shader-ir-test PRIVATE Boost::headers fmt::fmt)

add_executable(wave10-gpu-safety-test EXCLUDE_FROM_ALL
    ../tests/test_wave10_gpu_safety.cpp
    ${BB_SHADPS4_CORE_DIR}/video_core/renderer_vulkan/fsr411/fsr411.cpp)
target_include_directories(wave10-gpu-safety-test PRIVATE
    "${BB_SHADPS4_CORE_DIR}"
    "${BB_SHADPS4_CORE_DIR}/video_core/renderer_vulkan/fsr411")
target_compile_options(wave10-gpu-safety-test PRIVATE -UNDEBUG -Wall -Wextra -Werror -Wno-unknown-pragmas -Wno-missing-field-initializers)
target_link_libraries(wave10-gpu-safety-test PRIVATE Vulkan::Headers)

# bbport: FSR 4 benchmark outside the game (tools/fsr4_bench.cpp): ninja -C out/gpu fsr4-bench.
add_executable(fsr4-bench EXCLUDE_FROM_ALL tools/fsr4_bench.cpp
    ${BB_SHADPS4_CORE_DIR}/video_core/renderer_vulkan/fsr411/fsr411.cpp)
target_include_directories(fsr4-bench PRIVATE "${BB_SHADPS4_CORE_DIR}/video_core/renderer_vulkan/fsr411")
target_link_libraries(fsr4-bench PRIVATE ffx-vulkan::fsr4-v07-vulkan ffx-vulkan::fsr4-v07-assets Vulkan::Vulkan)
