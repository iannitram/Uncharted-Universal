# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 26 Hydrogen cleanup (#971, #970, #969, #964).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies slot_vector.h, serdes.h,
# bbport_shader_preload.h, path_util.{h,cpp}, and liverpool.cpp with source checks and C++23 harnesses.
# What to read next: gpu/shadps4/common/slot_vector.h, serdes.h, path_util.cpp, and liverpool.cpp.

import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMON_DIR = ROOT / "gpu" / "shadps4" / "common"
SHIM_DIR = ROOT / "gpu" / "shim"
AMDGPU_DIR = ROOT / "gpu" / "shadps4" / "video_core" / "amdgpu"


def extract_function(src: str, signature_regex: str) -> str:
    m = re.search(signature_regex + r"[^{]*\{.*?\n\}", src, re.DOTALL)
    assert m is not None, f"Function not found: {signature_regex}"
    return m.group(0)


def compile_and_run_cpp23(
    cpp_source: str,
    stubs: dict[str, str],
    extra_sources: list[Path] | None = None,
    extra_includes: list[Path] | None = None,
    extra_flags: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        raise unittest.SkipTest("No C++ compiler available")
    with tempfile.TemporaryDirectory(prefix="wave26_h_") as td:
        tmp = Path(td)
        for rel, content in stubs.items():
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        main_cpp = tmp / "harness.cpp"
        main_cpp.write_text(cpp_source, encoding="utf-8")
        exe = tmp / "harness"
        cmd = [compiler, "-std=c++23", "-Wall", "-Wextra", f"-I{tmp}"]
        for inc in extra_includes or []:
            cmd.append(f"-I{inc}")
        cmd.extend(extra_flags or [])
        cmd.append(str(main_cpp))
        for src in extra_sources or []:
            cmd.append(str(src))
        cmd.extend(["-o", str(exe)])
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise AssertionError(
                f"Compilation failed ({res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
            )
        run_env = os.environ.copy()
        if env:
            run_env.update(env)
        run = subprocess.run([str(exe)], capture_output=True, text=True, check=False, env=run_env)
        if run.returncode != 0:
            raise AssertionError(
                f"Harness failed ({run.returncode}):\nSTDOUT:\n{run.stdout}\nSTDERR:\n{run.stderr}"
            )
        return run


class TestIssue971SlotVector(unittest.TestCase):
    def setUp(self) -> None:
        self.src = (COMMON_DIR / "slot_vector.h").read_text(encoding="utf-8")

    def test_reverse_iterators_removed_and_validate_index_uses_read_storage_bit(self) -> None:
        for forbidden in (
            "reverse_iterator",
            "const_reverse_iterator",
            "rbegin(",
            "crbegin(",
            "rend(",
            "crend(",
        ):
            self.assertNotIn(forbidden, self.src)

        # Live helpers used by tests/test_slot_vector.cpp and runtime callers must remain.
        for required in ("size()", "begin()", "end()", "cbegin()", "cend()", "is_allocated("):
            self.assertIn(required, self.src)

        validate_m = re.search(
            r"void ValidateIndex\([^)]*\) const noexcept\s*\{.*?\n    \}",
            self.src,
            re.DOTALL,
        )
        self.assertIsNotNone(validate_m)
        validate_body = validate_m.group(0)
        self.assertIn("DEBUG_ASSERT(ReadStorageBit(id.index));", validate_body)
        self.assertNotIn("stored_bitset[id.index / 64]", validate_body)

    def test_slot_vector_cpp23_behavior_with_debug_validate(self) -> None:
        stubs = {
            "common/types.h": textwrap.dedent(
                """\
                #pragma once
                #include <cstdint>
                using u8 = std::uint8_t;
                using u32 = std::uint32_t;
                using u64 = std::uint64_t;
                """
            ),
            "common/assert.h": textwrap.dedent(
                """\
                #pragma once
                #include <cassert>
                #define ASSERT_MSG(cond, ...) assert(cond)
                #define DEBUG_ASSERT(cond) assert(cond)
                """
            ),
        }
        cpp = textwrap.dedent(
            """\
            #include <cassert>
            #include <cstdlib>
            #include <vector>
            #include "common/slot_vector.h"

            namespace Common {
            void* SlotVectorReservePages(std::size_t size) noexcept { return std::malloc(size); }
            void SlotVectorCommitPages(void*, std::size_t) noexcept {}
            void SlotVectorReleasePages(void* base, std::size_t) noexcept { std::free(base); }
            } // namespace Common

            template <typename T>
            concept HasRbegin = requires(T& t) { t.rbegin(); };

            int main() {
                static_assert(!HasRbegin<Common::SlotVector<int>>);

                Common::SlotVector<int> sv;
                assert(sv.size() == 0);
                assert(sv.begin() == sv.end());

                auto a = sv.insert(10);
                auto b = sv.insert(20);
                auto c = sv.insert(30);
                assert(sv.size() == 3);
                assert(sv.is_allocated(a) && sv.is_allocated(b) && sv.is_allocated(c));
                assert(sv[a] == 10 && sv[b] == 20 && sv[c] == 30);

                const auto& csv = sv;
                assert(csv[b] == 20);

                sv.erase(b);
                assert(!sv.is_allocated(b));
                assert(sv.size() == 2);

                std::vector<int> seen;
                for (auto it = csv.cbegin(); it != csv.cend(); ++it) {
                    seen.push_back(*it);
                }
                assert(seen.size() == 2 && seen[0] == 10 && seen[1] == 30);
                return 0;
            }
            """
        )
        compile_and_run_cpp23(
            cpp,
            stubs,
            extra_includes=[ROOT / "gpu" / "shadps4"],
            extra_flags=["-D_DEBUG"],
        )


class TestIssue970SerdesAndPreload(unittest.TestCase):
    def setUp(self) -> None:
        self.serdes_src = (COMMON_DIR / "serdes.h").read_text(encoding="utf-8")
        self.preload_src = (SHIM_DIR / "bbport_shader_preload.h").read_text(encoding="utf-8")

    def test_serdes_read_wraps_try_read_and_preload_uses_max_len(self) -> None:
        self.assertIn("ASSERT_MSG(TryRead(ptr, size),", self.serdes_src)
        self.assertIn("ASSERT_MSG(TryRead(&value, sizeof(value)),", self.serdes_src)
        self.assertIn("ASSERT_MSG(TryRead(v),", self.serdes_src)
        self.assertIn("ASSERT_MSG(TryRead(s),", self.serdes_src)
        self.assertRegex(
            self.serdes_src,
            r"TryRead\(std::string&\s+s,\s*size_t\s+max_len\s*=",
        )
        # Archive helpers still exercised by tests/test_serdes.cpp and Wave 16 tests.
        self.assertIn("void Alloc(size_t size)", self.serdes_src)
        self.assertIn("void Merge(const Archive& ar)", self.serdes_src)
        self.assertIn("size_t SizeBytes() const", self.serdes_src)

        self.assertNotIn("auto read_str =", self.preload_src)
        self.assertIn("r.TryRead(game_serial, 1024)", self.preload_src)
        self.assertIn("r.TryRead(app_ver, 1024)", self.preload_src)

    def test_serdes_and_cache_identity_cpp23_behavior(self) -> None:
        stubs = {
            "common/types.h": textwrap.dedent(
                """\
                #pragma once
                #include <cstdint>
                using u8 = std::uint8_t;
                using u32 = std::uint32_t;
                using u64 = std::uint64_t;
                """
            ),
            "common/assert.h": textwrap.dedent(
                """\
                #pragma once
                #include <stdexcept>
                struct SerdesFail : std::runtime_error {
                    explicit SerdesFail(const char* m) : std::runtime_error(m) {}
                };
                #define ASSERT_MSG(cond, ...) do { if (!(cond)) throw SerdesFail(#cond); } while (0)
                """
            ),
            "bbport_shader_env.h": textwrap.dedent(
                """\
                #pragma once
                #include <array>
                #include <cstdint>
                #include <span>
                #include <vector>
                namespace BbShaderEnv {
                inline constexpr const char* SafeShaders = "BB_SAFE_SHADERS";
                inline constexpr const char* NanGuard = "BB_NAN_GUARD";
                inline constexpr const char* EffectLoopClamp = "BB_EFFECT_LOOP_CLAMP";
                inline constexpr const char* InterpIntFix = "BB_INTERP_INT_FIX";
                inline constexpr const char* LdsBarriersMultiwave = "BB_LDS_BARRIERS_MULTIWAVE";
                inline constexpr const char* ScopeSplitBarrier = "BB_SCOPE_SPLIT_BARRIER";
                inline constexpr const char* LdsBarrierRegions = "BB_LDS_BARRIER_REGIONS";
                inline constexpr const char* WaveBufferBarriers = "BB_WAVE_BUFFER_BARRIERS";
                inline constexpr const char* LdsBounds = "BB_LDS_BOUNDS";
                inline std::vector<std::uint64_t> ParseShaderHashEnv(
                    const char*, std::span<const std::uint64_t>) {
                    return {};
                }
                } // namespace BbShaderEnv
                """
            ),
        }
        cpp = textwrap.dedent(
            """\
            #include <cassert>
            #include <string>
            #include <vector>
            #include "bbport_shader_preload.h"

            int main() {
                using Serialization::Archive;
                using Serialization::Reader;
                using Serialization::Writer;

                // 1. TryRead(std::string&, max_len) enforces max_len and rolls back on failure.
                {
                    Archive ar;
                    Writer w{ar};
                    w.Write(std::string{"hello"});
                    w.Write(std::string(20, 'x'));

                    Archive rd{ar.TakeOff()};
                    Reader r{rd};
                    std::string out = "keep";
                    assert(r.TryRead(out, 5));
                    assert(out == "hello");

                    const size_t rem_before = rd.Remaining();
                    assert(!r.TryRead(out, 10));
                    assert(rd.Remaining() == rem_before);
                    assert(out == "hello");

                    assert(r.TryRead(out, 20));
                    assert(out == std::string(20, 'x'));
                    assert(rd.IsEoS());
                }

                // 2. Read overloads wrap TryRead and throw on truncation without mutating target.
                {
                    Archive ar;
                    Writer w{ar};
                    w.Write(u32{0x12345678u});
                    w.Write(std::vector<u32>{1, 2, 3});
                    w.Write(std::string{"ok"});

                    Archive rd{ar.TakeOff()};
                    Reader r{rd};
                    u32 v = 0;
                    std::vector<u32> vec;
                    std::string s;
                    r.Read(v);
                    r.Read(vec);
                    r.Read(s);
                    assert(v == 0x12345678u);
                    assert(vec.size() == 3 && vec[2] == 3);
                    assert(s == "ok");

                    bool threw = false;
                    try {
                        r.Read(s);
                    } catch (const SerdesFail&) {
                        threw = true;
                    }
                    assert(threw);
                    assert(s == "ok");
                }

                // 3. CacheIdentity round-trip and >1024 string rejection.
                {
                    BbShaderPreload::CacheIdentity id{};
                    id.meta_version = 1;
                    id.binary_version = 2;
                    id.pipeline_key_version = 3;
                    id.game_serial = "CUSA00001";
                    id.app_ver = "01.00";

                    BbShaderPreload::CacheIdentity decoded{};
                    assert(decoded.Deserialize(id.Serialize()));
                    assert(decoded == id);

                    BbShaderPreload::CacheIdentity oversized = id;
                    oversized.game_serial = std::string(1025, 'A');
                    BbShaderPreload::CacheIdentity bad{};
                    assert(!bad.Deserialize(oversized.Serialize()));
                }
                return 0;
            }
            """
        )
        compile_and_run_cpp23(
            cpp,
            stubs,
            extra_includes=[ROOT / "gpu" / "shadps4", SHIM_DIR],
        )


class TestIssue969PathUtil(unittest.TestCase):
    def setUp(self) -> None:
        self.h_src = (COMMON_DIR / "path_util.h").read_text(encoding="utf-8")
        self.cpp_src = (COMMON_DIR / "path_util.cpp").read_text(encoding="utf-8")

    def test_dead_paths_zarchive_and_run_py_removed(self) -> None:
        for forbidden in (
            "FindGameByID",
            ".zar",
            "UntranslocateBundlePath",
            "GetBundleParentDirectory",
            "run.py",
            "ScreenshotsDir",
            "TempDataDir",
            "GameDataDir",
            "SysModuleDir",
            "DownloadDir",
            "CapturesDir",
            "CheatsDir",
            "MetaDataDir",
            "CustomConfigs",
            "FontsDir",
            "TrophyDir",
            "HomeDir",
            "CustomModulesDir",
        ):
            self.assertNotIn(forbidden, self.h_src)
            self.assertNotIn(forbidden, self.cpp_src)

        for live in ("UserDir", "LogDir", "ShaderDir", "PatchesDir", "CacheDir"):
            self.assertIn(live, self.h_src)
            self.assertIn(f"PathType::{live}", self.cpp_src)

        self.assertIn("bb-probe", self.cpp_src)

    def test_path_util_creates_only_live_user_directories(self) -> None:
        stubs = {
            "common/logging/log.h": textwrap.dedent(
                """\
                #pragma once
                #define LOG_ERROR(...) do {} while (0)
                """
            ),
        }
        cpp = textwrap.dedent(
            """\
            #include <cassert>
            #include <filesystem>
            #include <set>
            #include <string>
            #include "common/path_util.h"

            int main() {
                using namespace Common::FS;
                const auto& user_dir = GetUserPath(PathType::UserDir);
                assert(std::filesystem::is_directory(user_dir));
                assert(GetUserPath(PathType::LogDir) == user_dir / "log");
                assert(GetUserPath(PathType::ShaderDir) == user_dir / "shader");
                assert(GetUserPath(PathType::PatchesDir) == user_dir / "patches");
                assert(GetUserPath(PathType::CacheDir) == user_dir / "cache");

                std::set<std::string> subdirs;
                for (const auto& entry : std::filesystem::directory_iterator(user_dir)) {
                    subdirs.insert(entry.path().filename().string());
                }
                const std::set<std::string> expected{"cache", "log", "patches", "shader"};
                assert(subdirs == expected);
                return 0;
            }
            """
        )
        tmp_parent = "/dev/shm" if Path("/dev/shm").is_dir() else None
        with tempfile.TemporaryDirectory(dir=tmp_parent, prefix="wave26_user_") as user_dir:
            compile_and_run_cpp23(
                cpp,
                stubs,
                extra_sources=[COMMON_DIR / "path_util.cpp"],
                extra_includes=[ROOT / "gpu" / "shadps4"],
                env={"BB_GPU_USER_DIR": user_dir},
            )


class TestIssue964LiverpoolDedup(unittest.TestCase):
    def setUp(self) -> None:
        self.src = (AMDGPU_DIR / "liverpool.cpp").read_text(encoding="utf-8")

    def test_shared_dma_data_helper_and_typo_fix(self) -> None:
        self.assertIn("void DispatchDmaData(", self.src)
        self.assertIn('UNREACHABLE_MSG("DmaData src_sel = {}, dst_sel = {}"', self.src)
        self.assertNotIn("WriteData src_sel", self.src)

        run_dma = extract_function(self.src, r"void RunDmaData\(")
        self.assertIn("DispatchDmaData(", run_dma)

        comp_fn = extract_function(self.src, r"Liverpool::Task Liverpool::ProcessCompute\(")
        self.assertIn("DispatchDmaData(", comp_fn)

    def test_set_sh_reg_uses_apply_compute_register_packet(self) -> None:
        gfx_fn = extract_function(self.src, r"Liverpool::Task Liverpool::ProcessGraphics\(")
        comp_fn = extract_function(self.src, r"Liverpool::Task Liverpool::ProcessCompute\(")
        self.assertIn("ApplyComputeRegisterPacket(mapped_queues[GfxQueueId].cs_state, header);", gfx_fn)
        self.assertIn("ApplyComputeRegisterPacket(mapped_queues[vqid + 1].cs_state, header);", comp_fn)

        apply_cs = extract_function(self.src, r"void Liverpool::ApplyComputeRegisterPacket\(")
        self.assertIn("constexpr u32 CsRegStart = 0x200;", apply_cs)
        self.assertIn("constexpr u32 CsRegCount = sizeof(ComputeProgram) / sizeof(u32);", apply_cs)
        self.assertIn("overlap_end = std::min(reg_offset + num_words, CsRegEnd);", apply_cs)

    def test_shared_backing_fence_write_helper(self) -> None:
        self.assertIn("void WriteFenceBacking(", self.src)
        self.assertIn("StoreFenceRelease(address, data, num_bytes);", self.src)
        self.assertIn("StoreFenceRelease(address, value, num_bytes);", self.src)

        sig_eop = extract_function(self.src, r"void SignalEop\(")
        self.assertIn("WriteFenceBacking(address, data, num_bytes, BbStats::FenceEop);", sig_eop)

        asc_rel = extract_function(self.src, r"void RunAscReleaseMem\(")
        self.assertIn("WriteFenceBacking(", asc_rel)
        self.assertIn("BbStats::FenceCompute", asc_rel)

        eos_fn = extract_function(self.src, r"void RunEventWriteEos\(")
        self.assertIn("WriteFenceBacking(address, value, num_bytes, BbStats::FenceEos);", eos_fn)

    def test_shared_write_data_sync_helper(self) -> None:
        helper = extract_function(self.src, r"void ExecuteWriteDataSync\(")
        self.assertIn("BbStats::NoteFenceWrite(", helper)
        self.assertIn("BbWriteLog::Note(", helper)

        run_wd = extract_function(self.src, r"void RunWriteData\(")
        self.assertIn("if (header->type3.count.Value() < 2)", run_wd)
        self.assertIn("ExecuteWriteDataSync(", run_wd)

        run_asc_wd = extract_function(self.src, r"void RunAscWriteData\(")
        self.assertIn("if (header->type3.count.Value() < 2)", run_asc_wd)
        self.assertIn("ExecuteWriteDataSync(", run_asc_wd)

        comp_fn = extract_function(self.src, r"Liverpool::Task Liverpool::ProcessCompute\(")
        self.assertIn("ExecuteWriteDataSync(", comp_fn)


if __name__ == "__main__":
    unittest.main()
