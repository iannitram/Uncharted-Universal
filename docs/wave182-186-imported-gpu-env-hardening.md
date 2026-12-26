# Train 72 / Waves 182–186: Imported GPU Env-Parsing Hardening

Follows Wave 144 and Wave 174 (`#967`, `#17`) by routing the 5 remaining imported `gpu/shadps4` base-10 integer environment-variable sites off raw `std::strtol`/`std::strtoul`/`std::strtoull`/`std::strtoll` onto the strict bounded helpers in `gpu/shim/bbport_threads.h` (`BbThreads::ParseEnvIntBounded` / `BbThreads::ParseEnvU64Bounded`).

## Hardened Sites

| File | Env Var | Prior Parser | Helper & Bounds Rationale |
|---|---|---|---|
| `gpu/shadps4/core/libraries/gnmdriver/gnmdriver.cpp` | `BB_MAX_FRAMES_AHEAD` | `std::strtoull` | `BbThreads::ParseEnv*Bounded` — unsigned frame-ahead cap, default `0` (disabled); rejects negative wrap and trailing junk. |
| `gpu/shadps4/core/libraries/network/p2p_sockets.cpp` | `SHADPS4_P2P_PORT` | `std::strtol` | `BbThreads::ParseEnv*Bounded` — UDP port range `[1, 65535]`; invalid input keeps existing error log and `return false` behavior. |
| `gpu/shadps4/video_core/renderer_vulkan/vk_runtime.h` | `BB_TRACKER_CAP` | `std::strtoul` | `BbThreads::ParseEnv*Bounded` — barrier tracker flush threshold, default `64`; rejects sign-wrap and trailing garbage. |
| `gpu/shadps4/shader_recompiler/ir/passes/srt.h` | `BB_READCONST_WINDOW_DWORDS` | `std::strtoul` | `BbThreads::ParseEnv*Bounded` — ReadConst window size clamped to `[ReadConstSmallWindowDwords, 32768]`, default `8192`. |
| `gpu/shadps4/video_core/amdgpu/liverpool.cpp` | `BB_SUBMIT_DELAY_US` | `std::strtoll` | `BbThreads::ParseEnvU64Bounded(std::getenv("BB_SUBMIT_DELAY_US"), 0, 60'000'000ull, 0)` cast to `std::int64_t` for `std::chrono::microseconds`; rejects negative/invalid inputs to `0` (avoiding spurious `submit_times` queueing on negative values) and caps delay at 60 s to avoid `steady_clock` overflow. |

Note: `BB_READBACK_RANGE` in `gpu/shadps4/video_core/amdgpu/liverpool.cpp` parses a hex `<address>:<size>` diagnostic pair (`base 16`) and is intentionally outside this base-10 hardening scope.

## Verification Plan

1. Static & synthetic audit: `python3 tools/check_wave182_186_gpu_env_hardening.py --repo-root . --strict --json` verifies that none of the 5 target env-var sites call raw `std::strtol`/`std::strtoul`/`std::strtoull`/`std::strtoll`, each references `BbThreads::ParseEnv*Bounded`, and `gpu/VENDOR.txt`, `docs/shadps4-triage.md`, and this doc record Train 72.
2. Unit tests: `python3 -m unittest tests/test_wave182_186_gpu_env_hardening.py` covers both the live repository and synthetic bad/good snippets.
3. Native build & runtime check (on a host with the C++/Vulkan toolchain): rebuild `gpu` target and spot-check `BB_SUBMIT_DELAY_US=-1`, `BB_SUBMIT_DELAY_US=abc`, `BB_SUBMIT_DELAY_US=500`, and `SHADPS4_P2P_PORT=99999` behave as documented.
