# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Wave 27 Helium core/runtime cleanup (#935, #936, #939, #954).
# How it fits: Discovered by python3 -m unittest discover -s tests; verifies crates/core/{link,logs,relay,content_profile}.rs
# and crates/runtime/{loader.rs,loader/entry.rs,benchmark.rs,benchmark_run.rs} with source checks and rustc harnesses.
# What to read next: crates/core/src/link.rs, logs.rs, relay.rs, and crates/runtime/src/benchmark.rs.

import re
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE_SRC = ROOT / "crates" / "core" / "src"
RUNTIME_SRC = ROOT / "crates" / "runtime" / "src"


def extract_item(src: str, start_regex: str) -> str:
    m = re.search(start_regex, src, re.MULTILINE)
    assert m is not None, f"Item not found: {start_regex}"
    start = m.start()
    brace = src.find("{", m.end() - 1)
    assert brace != -1, f"Opening brace not found for: {start_regex}"
    depth = 0
    for idx in range(brace, len(src)):
        ch = src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start : idx + 1]
    raise AssertionError(f"Unbalanced braces for: {start_regex}")


def compile_and_run_rust_tests(rust_source: str, extra_files: dict[str, str] | None = None) -> None:
    rustc = shutil.which("rustc")
    if not rustc:
        raise unittest.SkipTest("rustc not available")
    # Place compiled binaries in /tmp (never /dev/shm, which may be mounted noexec).
    with tempfile.TemporaryDirectory(prefix="wave27_he_", dir="/tmp" if Path("/tmp").is_dir() else None) as td:
        tmp = Path(td)
        for rel, content in (extra_files or {}).items():
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        main_rs = tmp / "harness.rs"
        main_rs.write_text(rust_source, encoding="utf-8")
        exe = tmp / "harness_test"
        lld_flags = ["-C", "linker-features=-lld"] if (sys.platform.startswith("linux") and not Path("/proc/self/exe").exists()) else []
        res = subprocess.run(
            [rustc, *lld_flags, "--edition", "2021", "--test", "-D", "warnings", str(main_rs), "-o", str(exe)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise AssertionError(
                f"rustc failed ({res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
            )
        run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
        if run.returncode != 0:
            raise AssertionError(
                f"Rust test harness failed ({run.returncode}):\nSTDOUT:\n{run.stdout}\nSTDERR:\n{run.stderr}"
            )


class TestIssue935LinkCleanup(unittest.TestCase):
    def setUp(self) -> None:
        self.src = (CORE_SRC / "link.rs").read_text(encoding="utf-8")

    def test_link_libc_with_reuses_boot_parse_and_serde_json(self) -> None:
        self.assertNotIn("enum Json", self.src)
        self.assertNotIn("fn write_json_string", self.src)
        fn_body = extract_item(self.src, r"^fn link_libc_with\(")
        self.assertIn("Boot::parse(", fn_body)
        self.assertIn("serde_json::json!(", fn_body)
        self.assertIn("serde_json::to_string_pretty(&report)", fn_body)
        self.assertNotIn("BOOT_MAGIC", fn_body)
        self.assertNotIn("Json::Object", fn_body)
        tests_src = (CORE_SRC / "link" / "tests.rs").read_text(encoding="utf-8")
        self.assertNotIn("write_json_string", tests_src)
        self.assertNotIn("Json::", tests_src)

    def test_boot_parse_rustc_harness(self) -> None:
        boot_struct = extract_item(self.src, r"^struct Boot\s*\{")
        boot_impl = extract_item(self.src, r"^impl Boot\s*\{")
        harness = textwrap.dedent(
            f"""\
            const BOOT_MAGIC: [u8; 8] = *b"BBPROBE2";
            const NAME_FIELD: usize = 128;
            type BootRelocation = (u64, u64, i64, i64);
            type Result<T> = std::result::Result<T, String>;

            fn fail(message: impl Into<String>) -> String {{
                message.into()
            }}

            fn span<'a>(data: &'a [u8], offset: u64, size: u64, what: &str) -> Result<&'a [u8]> {{
                let start = usize::try_from(offset).map_err(|_| fail(format!("{{what}} out of bounds")))?;
                let len = usize::try_from(size).map_err(|_| fail(format!("{{what}} out of bounds")))?;
                start
                    .checked_add(len)
                    .and_then(|end| data.get(start..end))
                    .ok_or_else(|| fail(format!("{{what}} out of bounds")))
            }}

            fn u64_at(data: &[u8], offset: usize) -> u64 {{
                u64::from_le_bytes(data[offset..offset + 8].try_into().expect("eight bytes"))
            }}

            #[derive(Debug, Clone)]
            {boot_struct}

            {boot_impl}

            fn build_bbprobe2(names: &[&str], image_len: usize) -> Vec<u8> {{
                let mut raw = BOOT_MAGIC.to_vec();
                for word in [
                    image_len as u64,
                    0x40u64,
                    1u64,
                    1u64,
                    names.len() as u64,
                    1u64,
                    0u64,
                    image_len as u64,
                    5u64,
                ] {{
                    raw.extend_from_slice(&word.to_le_bytes());
                }}
                for name in names {{
                    let mut field = [0u8; NAME_FIELD];
                    field[..name.len()].copy_from_slice(name.as_bytes());
                    raw.extend_from_slice(&field);
                }}
                for word in [0x10u64, 1u64, 0u64, 0u64] {{
                    raw.extend_from_slice(&word.to_le_bytes());
                }}
                raw.resize(raw.len() + image_len, 0x90);
                raw
            }}

            #[test]
            fn boot_parse_validates_magic_tables_and_trailer() {{
                let valid = build_bbprobe2(&["fixture#q#q"], 4096);
                let parsed = Boot::parse(&valid).unwrap();
                assert_eq!(parsed.entry, 0x40);
                assert_eq!(parsed.flags, 1);
                assert_eq!(parsed.segments, vec![[0, 4096, 5]]);
                assert_eq!(parsed.names, vec!["fixture#q#q"]);
                assert_eq!(parsed.relocations, vec![(0x10, 1, 0, 0)]);
                assert_eq!(parsed.image.len(), 4096);

                let mut bad_magic = valid.clone();
                bad_magic[7] = b'1';
                assert_eq!(Boot::parse(&bad_magic).unwrap_err(), "linker expects freshly prepared BBPROBE2");

                let mut trailer = valid;
                trailer.push(0);
                assert_eq!(Boot::parse(&trailer).unwrap_err(), "unexpected boot trailer");
            }}
            """
        )
        compile_and_run_rust_tests(harness)


class TestIssue936LogsCleanup(unittest.TestCase):
    def setUp(self) -> None:
        self.src = (CORE_SRC / "logs.rs").read_text(encoding="utf-8")

    def test_legacy_python_markers_dropped(self) -> None:
        self.assertNotIn("Fatal Python error", self.src)
        self.assertNotIn("Traceback (most recent call last)", self.src)
        self.assertRegex(
            self.src,
            r'const LAUNCHER_ERRORS:\s*\[&str;\s*1\]\s*=\s*\["panicked at"\];',
        )

    def test_launcher_errors_rustc_harness(self) -> None:
        m = re.search(r"^const LAUNCHER_ERRORS:.*$", self.src, re.MULTILINE)
        self.assertIsNotNone(m)
        harness = textwrap.dedent(
            f"""\
            {m.group(0)}

            fn has_launcher_error(log: &str) -> bool {{
                LAUNCHER_ERRORS.iter().any(|marker| log.contains(marker))
            }}

            #[test]
            fn only_rust_panics_trigger_launcher_error() {{
                assert!(has_launcher_error("thread 'main' panicked at app/src/main.rs:1:1"));
                assert!(!has_launcher_error("Fatal Python error: init_fs_encoding"));
                assert!(!has_launcher_error("Traceback (most recent call last):\\n  File ..."));
            }}
            """
        )
        compile_and_run_rust_tests(harness)


class TestIssue939RelayEnvelope(unittest.TestCase):
    def setUp(self) -> None:
        self.src = (CORE_SRC / "relay.rs").read_text(encoding="utf-8")

    def test_all_five_decoders_share_decode_envelope_single_pass(self) -> None:
        self.assertNotIn("fn decode_setup_error", self.src)
        self.assertNotIn("fn missing_vcruntime_error", self.src)
        self.assertIn("fn decode_envelope(", self.src)

        # Single-pass JSON parsing across all 5 decoders: only decode_envelope calls from_slice.
        self.assertEqual(self.src.count("serde_json::from_slice"), 1)
        envelope_body = extract_item(self.src, r"^fn decode_envelope\(")
        self.assertIn("is_missing_vcruntime(code)", envelope_body)
        self.assertIn("serde_json::from_slice", envelope_body)

        for fn_name in (
            "decode",
            "decode_status",
            "decode_sign_in_nextcloud",
            "decode_start_oauth",
            "decode_sign_out",
        ):
            body = extract_item(self.src, rf"^fn {fn_name}\(")
            self.assertIn("decode_envelope(", body, f"{fn_name} must delegate to decode_envelope")
            self.assertNotIn("is_missing_vcruntime", body, f"{fn_name} duplicated VCRUNTIME check")
            self.assertNotIn("serde_json::from_slice", body, f"{fn_name} duplicated JSON parsing")

    def test_decode_envelope_rustc_harness(self) -> None:
        expected_cmd = extract_item(self.src, r"^enum ExpectedCommand<'a>")
        envelope_enum = extract_item(self.src, r"^enum Envelope\s*\{")
        envelope_spec = extract_item(self.src, r"^struct EnvelopeSpec<'a>")
        map_shared = extract_item(self.src, r"^fn map_shared_error\(")
        decode_env = extract_item(self.src, r"^fn decode_envelope\(")
        harness = textwrap.dedent(
            f"""\
            use std::collections::BTreeMap;
            use std::ops::Index;

            #[derive(Debug, Clone, PartialEq, Eq)]
            enum Error {{
                Launch(String),
                Saves(String),
            }}
            type Result<T> = std::result::Result<T, Error>;

            const MISSING_VCRUNTIME: &str = "missing vcruntime";
            const TOO_OLD: &str = "too old";

            fn is_missing_vcruntime(code: Option<i32>) -> bool {{
                code == Some(0xc0000135_u32 as i32)
            }}

            fn credential_store_error_message(code: Option<&str>) -> Option<&'static str> {{
                match code {{
                    Some("keyring_locked") => Some("credential store locked"),
                    _ => None,
                }}
            }}

            #[derive(Debug, Clone, PartialEq, Eq)]
            enum Value {{
                Null,
                Bool(bool),
                Str(String),
                Object(BTreeMap<String, Value>),
            }}

            static NULL_VALUE: Value = Value::Null;

            impl Value {{
                fn is_null(&self) -> bool {{
                    matches!(self, Value::Null)
                }}
                fn as_bool(&self) -> Option<bool> {{
                    match self {{
                        Value::Bool(b) => Some(*b),
                        _ => None,
                    }}
                }}
                fn as_str(&self) -> Option<&str> {{
                    match self {{
                        Value::Str(s) => Some(s.as_str()),
                        _ => None,
                    }}
                }}
            }}

            impl Index<&str> for Value {{
                type Output = Value;
                fn index(&self, key: &str) -> &Self::Output {{
                    match self {{
                        Value::Object(map) => map.get(key).unwrap_or(&NULL_VALUE),
                        _ => &NULL_VALUE,
                    }}
                }}
            }}

            impl PartialEq<&str> for Value {{
                fn eq(&self, other: &&str) -> bool {{
                    self.as_str() == Some(*other)
                }}
            }}

            mod serde_json {{
                use super::Value;
                use std::collections::BTreeMap;

                pub fn from_slice<T>(_bytes: &[u8]) -> std::result::Result<Value, ()> {{
                    let text = std::str::from_utf8(_bytes).map_err(|_| ())?;
                    if !text.starts_with("ok=") {{
                        return Err(());
                    }}
                    let mut map = BTreeMap::new();
                    for part in text.split(';') {{
                        if let Some((k, v)) = part.split_once('=') {{
                            match k {{
                                "ok" => match v {{
                                    "true" => {{ map.insert("ok".into(), Value::Bool(true)); }}
                                    "false" => {{ map.insert("ok".into(), Value::Bool(false)); }}
                                    "none" => {{}}
                                    _ => return Err(()),
                                }},
                                "cmd" => {{ map.insert("command".into(), Value::Str(v.into())); }}
                                "err" => {{
                                    let mut err = BTreeMap::new();
                                    err.insert("code".into(), Value::Str(v.into()));
                                    map.insert("error".into(), Value::Object(err));
                                }}
                                _ => return Err(()),
                            }}
                        }}
                    }}
                    Ok(Value::Object(map))
                }}
            }}

            {expected_cmd}
            {envelope_enum}
            {envelope_spec}
            {map_shared}
            {decode_env}

            fn invalid() -> Error {{
                Error::Launch("invalid".into())
            }}
            fn account_invalid() -> Error {{
                Error::Saves("account_invalid".into())
            }}

            #[test]
            fn decode_envelope_covers_vcruntime_command_ok_and_error_mappings() {{
                let spec_pull = EnvelopeSpec {{
                    command: ExpectedCommand::Required("pull"),
                    require_success: None,
                    map_network_errors: false,
                    wrap_error: Error::Launch,
                    invalid_error: invalid,
                }};
                assert_eq!(
                    decode_envelope(spec_pull, Some(0xc0000135_u32 as i32), b"").err(),
                    Some(Error::Launch(MISSING_VCRUNTIME.into()))
                );

                // Required command mismatch and missing ok fail with invalid_error.
                let spec_pull = EnvelopeSpec {{
                    command: ExpectedCommand::Required("pull"),
                    require_success: None,
                    map_network_errors: false,
                    wrap_error: Error::Launch,
                    invalid_error: invalid,
                }};
                assert_eq!(decode_envelope(spec_pull, Some(0), b"ok=true;cmd=push").err(), Some(invalid()));
                let spec_pull = EnvelopeSpec {{
                    command: ExpectedCommand::Required("pull"),
                    require_success: None,
                    map_network_errors: false,
                    wrap_error: Error::Launch,
                    invalid_error: invalid,
                }};
                assert_eq!(decode_envelope(spec_pull, Some(0), b"ok=none;cmd=pull").err(), Some(invalid()));

                // Optional command allows null or matching command.
                let spec_status = EnvelopeSpec {{
                    command: ExpectedCommand::Optional("status"),
                    require_success: None,
                    map_network_errors: false,
                    wrap_error: Error::Saves,
                    invalid_error: account_invalid,
                }};
                let Ok(Envelope::Ok(val)) = decode_envelope(spec_status, Some(0), b"ok=true") else {{ panic!("expected Ok"); }};
                assert_eq!(val["ok"].as_bool(), Some(true));

                // Setup failure with non-JSON stdout falls back to Failed(None); with JSON maps shared errors.
                let spec_fail = || EnvelopeSpec {{
                    command: ExpectedCommand::Any,
                    require_success: Some(false),
                    map_network_errors: true,
                    wrap_error: Error::Saves,
                    invalid_error: account_invalid,
                }};
                assert!(matches!(decode_envelope(spec_fail(), Some(1), b"not json"), Ok(Envelope::Failed(None))));
                assert_eq!(
                    decode_envelope(spec_fail(), Some(2), b"ok=false;err=usage").err(),
                    Some(Error::Saves(TOO_OLD.into()))
                );
                assert_eq!(
                    decode_envelope(spec_fail(), Some(4), b"ok=false;err=keyring_locked").err(),
                    Some(Error::Saves("credential store locked".into()))
                );
                assert_eq!(
                    decode_envelope(spec_fail(), Some(5), b"ok=false;err=server_unreachable").err(),
                    Some(Error::Saves("Could not reach the save sync server. Check your connection and try again.".into()))
                );
                assert!(matches!(
                    decode_envelope(spec_fail(), Some(1), b"ok=false;err=other"),
                    Ok(Envelope::Failed(Some(ref code))) if code == "other"
                ));
            }}
            """
        )
        compile_and_run_rust_tests(harness)


class TestIssue954RuntimeCoreReuse(unittest.TestCase):
    def test_entry_reuses_core_sfo_and_parses_once_per_boot(self) -> None:
        src = (RUNTIME_SRC / "loader" / "entry.rs").read_text(encoding="utf-8")
        self.assertIn("pub use uncharted_core::sfo::SfoValue;", src)
        self.assertIn("uncharted_core::sfo::parse(", src)
        self.assertNotIn("fn sfo_lookup_file", src)
        self.assertNotIn("pub enum SfoValue", src)

        boot_body = extract_item(src, r"^\s+pub fn boot\(")
        self.assertEqual(boot_body.count("load_sfo_file("), 1)
        self.assertNotIn("sfo_lookup_file(", boot_body)

    def test_loader_reuses_core_content_profile(self) -> None:
        src = (RUNTIME_SRC / "loader.rs").read_text(encoding="utf-8")
        cp_impl = extract_item(src, r"^impl ContentProfile\s*\{")
        self.assertIn("uncharted_core::content_profile::ContentProfile::from_bin(bytes)", cp_impl)
        self.assertNotIn('b"BBCONT01"', cp_impl)

    def test_benchmark_reuses_core_game_and_benchmark_seconds(self) -> None:
        src = (RUNTIME_SRC / "benchmark.rs").read_text(encoding="utf-8")
        self.assertIn("pub use uncharted_core::games::Game;", src)
        self.assertIn("use uncharted_core::run_env::{benchmark_seconds, MAX_BENCHMARK_SECONDS};", src)
        self.assertNotIn("pub enum Game", src)
        self.assertNotIn("const MAX_BENCHMARK_SECONDS", src)
        self.assertNotIn("fn parse_bounded_seconds", src)
        self.assertIn("self.game.key()", src)

        run_src = (RUNTIME_SRC / "benchmark_run.rs").read_text(encoding="utf-8")
        self.assertIn("crate::benchmark::game_from_executable(name)", run_src)

    def test_core_sfo_content_profile_game_and_benchmark_seconds_rustc_harness(self) -> None:
        # Compile and run real core/runtime modules together in a standalone rustc test harness.
        error_rs = (CORE_SRC / "error.rs").read_text(encoding="utf-8")
        sfo_rs = (CORE_SRC / "sfo.rs").read_text(encoding="utf-8")
        games_rs = (CORE_SRC / "games.rs").read_text(encoding="utf-8")
        run_env_rs = (CORE_SRC / "run_env.rs").read_text(encoding="utf-8")
        cp_rs = (CORE_SRC / "content_profile.rs").read_text(encoding="utf-8")
        bench_rs = (RUNTIME_SRC / "benchmark.rs").read_text(encoding="utf-8")

        # Extract pure-std parts of content_profile (without to_json which uses serde_json)
        cp_cut = cp_rs[: cp_rs.index("    /// `content-profile.json`")] + "}\n"
        # Extract MAX_BENCHMARK_SECONDS + benchmark_seconds from run_env.rs
        bench_secs_fn = extract_item(run_env_rs, r"^pub fn benchmark_seconds\(")
        # Extract parse_seconds_for and game_from_executable from benchmark.rs
        parse_secs_for = extract_item(bench_rs, r"^fn parse_seconds_for\(")
        game_from_exe = extract_item(bench_rs, r"^pub fn game_from_executable\(")

        extra_files = {
            "lib.rs": (CORE_SRC / "lib.rs").read_text(encoding="utf-8"),
            "error.rs": error_rs,
            "sfo.rs": sfo_rs,
            "games.rs": games_rs,
            "content_profile.rs": cp_cut,
        }
        harness = textwrap.dedent(
            f"""\
            mod error;
            mod sfo;
            mod games;
            mod content_profile;

            use std::io;
            use games::Game;

            pub mod uncharted_core {{
                pub use crate::error::Error;
                pub mod games {{
                    pub use crate::games::Game;
                }}
                pub mod run_env {{
                    use crate::error::{{Error, Result}};
                    pub const MAX_BENCHMARK_SECONDS: u32 = 86_400;
                    {bench_secs_fn}
                }}
            }}

            use uncharted_core::run_env::benchmark_seconds;

            {parse_secs_for}
            {game_from_exe}

            #[test]
            fn sfo_parse_and_lookup_work_end_to_end() {{
                let keys = b"TITLE\\0ATTRIBUTE\\0";
                let mut vals = Vec::new();
                vals.extend_from_slice(b"Uncharted\\0\\0\\0");
                vals.extend_from_slice(&0x1234u32.to_le_bytes());
                let kbase = 20u32 + 2 * 16;
                let vbase = kbase + keys.len() as u32;
                let mut data = b"\\0PSF\\x01\\x01\\0\\0".to_vec();
                for n in [kbase, vbase, 2u32] {{
                    data.extend_from_slice(&n.to_le_bytes());
                }}
                data.extend_from_slice(&0u16.to_le_bytes());
                data.extend_from_slice(&0x0204u16.to_le_bytes());
                data.extend_from_slice(&10u32.to_le_bytes());
                data.extend_from_slice(&12u32.to_le_bytes());
                data.extend_from_slice(&0u32.to_le_bytes());
                data.extend_from_slice(&6u16.to_le_bytes());
                data.extend_from_slice(&0x0404u16.to_le_bytes());
                data.extend_from_slice(&4u32.to_le_bytes());
                data.extend_from_slice(&4u32.to_le_bytes());
                data.extend_from_slice(&12u32.to_le_bytes());
                data.extend_from_slice(keys);
                data.extend_from_slice(&vals);

                let parsed = sfo::parse(&data).unwrap();
                assert_eq!(sfo::text(&parsed, sfo::TITLE), Some("Uncharted"));
                assert_eq!(parsed["ATTRIBUTE"].as_int(), Some(0x1234));
                let from_sfo = content_profile::from_sfo(&parsed, content_profile::Sku::Full).unwrap();
                assert_eq!(from_sfo.sku, content_profile::Sku::Full);
            }}

            #[test]
            fn content_profile_from_bin_matches_runtime_contract() {{
                let p = content_profile::ContentProfile {{
                    title_id: None,
                    sku: content_profile::Sku::Trial,
                    user_params: [2, 3, 4, 5],
                }};
                let bin = p.to_bin();
                let parsed = content_profile::ContentProfile::from_bin(&bin).unwrap();
                assert_eq!(parsed.to_words(), [1, 2, 3, 4, 5]);
                let mut bad_sku = bin;
                bad_sku[8..12].copy_from_slice(&2u32.to_le_bytes());
                assert!(content_profile::ContentProfile::from_bin(&bad_sku).is_err());
            }}

            #[test]
            fn game_from_executable_and_parse_seconds_for_match_benchmark_contract() {{
                assert_eq!(game_from_executable("u1"), Some(Game::U1));
                assert_eq!(game_from_executable("C:\\\\g\\\\u2"), Some(Game::U2));
                assert_eq!(game_from_executable("/dump/big3-ps4_Shipping.elf"), Some(Game::U3));
                assert_eq!(game_from_executable("BIG2-PS4_SHIPPING.ELF"), Some(Game::U2));
                assert_eq!(game_from_executable("other.elf"), None);
                assert_eq!(Game::U2.key(), "u2");

                assert_eq!(parse_seconds_for("BB_BENCHMARK", "90").unwrap(), 90);
                let err = parse_seconds_for("BB_BENCHMARK_GAMEPLAY_TIMEOUT", "0").unwrap_err();
                assert_eq!(err.kind(), io::ErrorKind::InvalidInput);
                assert!(err.to_string().contains("BB_BENCHMARK_GAMEPLAY_TIMEOUT"));
                assert!(parse_seconds_for("BB_BENCHMARK", "86401").is_err());
            }}
            """
        )
        compile_and_run_rust_tests(harness, extra_files=extra_files)


if __name__ == "__main__":
    unittest.main()
