# Train 74 / Waves 192–196: Imported GPU Env-Parsing Hardening

Continues imported `gpu/shadps4` and `gpu/shim` environment-variable hardening across the remaining five diagnostic and configuration parsers so invalid, negative, overflowing, or malformed inputs fail closed instead of silently wrapping or truncating.

## Hardened Sites

| File | Env Var | Hardening |
|---|---|---|
| `gpu/shadps4/video_core/renderer_vulkan/vk_dlss.cpp` | `BB_DLSS_PRESET` | Requires single-character letter match (`env[1] == '\0'`) for presets `A`–`O` and falls back to `BbThreads::ParseEnvU64Bounded(env, 0ull, std::numeric_limits<u32>::max(), 0ull)` instead of raw `std::atoi`. |
| `gpu/shadps4/video_core/renderer_vulkan/vk_shader_util.cpp` | `BB_TEST_SPV_SALT` | Parses once into `std::optional<u32>` via `std::strtoull` (base `0`) with sign rejection, `errno == 0`, `<= 0xFFFFFFFFull` bound, and trailing-junk check instead of per-module `std::strtoul`. |
| `gpu/shim/bbport_write_log.cpp` | `BB_WRITE_LOG` | Routes `Mode()` through `BbThreads::ParseEnvIntBounded(std::getenv("BB_WRITE_LOG"), 0, INT_MAX, 0)` instead of raw `std::atoi`. |
| `gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv_image.cpp` | `BB_FORCE_IMAGE` | Validates all three `<hash>:<image>:<value>` fields with `errno == 0`, strict `:` delimiter checks, `<= 0xFFFFFFFFull` bounds, `std::isfinite(value)`, and trailing-junk rejection before populating `ForcedImage`. |
| `gpu/shadps4/video_core/renderer_vulkan/vk_camera_motion.cpp` | `BB_VELOCITY_PS` | Splits comma-separated tokens cleanly and checks `errno == 0`, sign rejection, exact token consumption, and `<= 0xFFFFFFFFull`, skipping invalid or overflowing tokens to the next comma instead of breaking out of the loop. |

## Verification

1. Static audit: `python3 tools/check_wave192_196_imported_gpu_env_parsing.py --repo-root . --strict --json`.
2. Unit tests: `python3 -m unittest tests/test_wave192_196_imported_gpu_env_parsing.py`.
3. Native GPU/C++ compilation: verified on Linux/Windows GPU CI jobs.
