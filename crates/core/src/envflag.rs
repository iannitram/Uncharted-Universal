// SPDX-License-Identifier: GPL-2.0-only
// Adapted from iannitram/universal-libs (MIT) — crates/universal-core/src/envflag.rs.
//! Teaching guide — What it does: Canonical boolean and integer environment switch parsing.
//! How it fits: Shared across crates/core, crates/cli, and crates/runtime for env flag parsing.
//! What to read next: crates/core/src/run_env.rs and crates/core/src/lib.rs.

use std::ffi::{OsStr, OsString};

fn is_space(c: char) -> bool {
    matches!(c, ' ' | '\t' | '\n' | '\r' | '\x0b' | '\x0c')
}

/// Parses a UTF-8 environment switch value.
///
/// Empty strings, `"0"`, `"false"`, `"off"`, and `"no"` (ASCII case-insensitive after trimming
/// ASCII whitespace) evaluate to `false`; all other values evaluate to `true`.
#[must_use]
pub fn parse(value: &str) -> bool {
    let v = value.trim_matches(is_space);
    !(v.is_empty()
        || v == "0"
        || v.eq_ignore_ascii_case("false")
        || v.eq_ignore_ascii_case("off")
        || v.eq_ignore_ascii_case("no"))
}

/// Parses an [`OsStr`] environment switch value (non-UTF-8 values evaluate to `true`).
#[must_use]
pub fn parse_os(value: &OsStr) -> bool {
    value.to_str().is_none_or(parse)
}

/// Resolves an optional [`OsStr`] switch value, returning `unset` when `None`.
#[must_use]
pub fn resolve(value: Option<&OsStr>, unset: bool) -> bool {
    value.map_or(unset, parse_os)
}

/// Reads and parses a named boolean switch via a caller-supplied lookup function.
pub fn get_with(lookup: impl Fn(&str) -> Option<OsString>, name: &str) -> Option<bool> {
    lookup(name).map(|v| parse_os(&v))
}

/// Resolves a named boolean switch via a caller-supplied lookup function with default `unset`.
pub fn flag_with(lookup: impl Fn(&str) -> Option<OsString>, name: &str, unset: bool) -> bool {
    resolve(lookup(name).as_deref(), unset)
}

/// Reads and parses a named boolean switch from the current process environment.
#[must_use]
pub fn get(name: &str) -> Option<bool> {
    get_with(|n| std::env::var_os(n), name)
}

/// Reads a named boolean switch from the process environment, defaulting to `false` when unset.
#[must_use]
pub fn flag(name: &str) -> bool {
    flag_or(name, false)
}

/// Reads a named boolean switch from the process environment, defaulting to `unset` when unset.
#[must_use]
pub fn flag_or(name: &str, unset: bool) -> bool {
    flag_with(|n| std::env::var_os(n), name, unset)
}

/// Parses a signed integer environment value after trimming ASCII whitespace.
#[must_use]
pub fn parse_i64(value: &str) -> Option<i64> {
    let v = value.trim_matches(is_space);
    if v.is_empty() {
        return None;
    }
    if let Some(hex) = v.strip_prefix("0x").or_else(|| v.strip_prefix("0X")) {
        i64::from_str_radix(hex, 16).ok()
    } else {
        v.parse::<i64>().ok()
    }
}

/// Parses an unsigned integer environment value after trimming ASCII whitespace.
#[must_use]
pub fn parse_u64(value: &str) -> Option<u64> {
    let v = value.trim_matches(is_space);
    if v.is_empty() {
        return None;
    }
    if let Some(hex) = v.strip_prefix("0x").or_else(|| v.strip_prefix("0X")) {
        u64::from_str_radix(hex, 16).ok()
    } else {
        v.parse::<u64>().ok()
    }
}

/// Reads and parses a named unsigned integer switch from the process environment.
#[must_use]
pub fn get_u64(name: &str) -> Option<u64> {
    std::env::var_os(name)
        .as_deref()
        .and_then(OsStr::to_str)
        .and_then(parse_u64)
}

/// Reads and parses a named signed integer switch from the process environment.
#[must_use]
pub fn get_i64(name: &str) -> Option<i64> {
    std::env::var_os(name)
        .as_deref()
        .and_then(OsStr::to_str)
        .and_then(parse_i64)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    const OFF: &[&str] = &[
        "",
        " ",
        "0",
        "false",
        "FALSE",
        "False",
        "off",
        "OFF",
        "Off",
        "no",
        "NO",
        "No",
        " 0 ",
        "off\n",
        "\t0\t",
        "\x0b0\x0b",
        "\x0cno\r\n",
    ];
    const ON: &[&str] = &[
        "1",
        "true",
        "TRUE",
        "on",
        "On",
        "yes",
        "YES",
        "2",
        "00",
        "01",
        "10",
        "-1",
        "anything",
        "0x0",
        "nope",
        "offline",
        "\u{a0}0",
        "0\u{3000}",
    ];

    fn env(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Option<OsString> {
        let map: HashMap<String, OsString> = pairs
            .iter()
            .map(|(k, v)| (k.to_string(), OsString::from(v)))
            .collect();
        move |name| map.get(name).cloned()
    }

    #[test]
    fn off_words_are_off() {
        for v in OFF {
            assert!(!parse(v), "{v:?} should be off");
            assert!(!parse_os(OsStr::new(v)), "{v:?} should be off");
        }
    }

    #[test]
    fn everything_else_is_on() {
        for v in ON {
            assert!(parse(v), "{v:?} should be on");
            assert!(parse_os(OsStr::new(v)), "{v:?} should be on");
        }
    }

    #[test]
    fn unset_takes_the_default() {
        assert!(resolve(None, true));
        assert!(!resolve(None, false));
        let lookup = env(&[]);
        assert_eq!(get_with(&lookup, "SYNTHETIC_SWITCH"), None);
        assert!(flag_with(&lookup, "SYNTHETIC_SWITCH", true));
        assert!(!flag_with(&lookup, "SYNTHETIC_SWITCH", false));
    }

    #[test]
    fn set_values_override_the_default() {
        for unset in [false, true] {
            assert!(!resolve(Some(OsStr::new("0")), unset));
            assert!(resolve(Some(OsStr::new("1")), unset));
            assert!(!resolve(Some(OsStr::new("")), unset));
        }
        let lookup = env(&[("A", "0"), ("B", "yes"), ("C", ""), ("D", "Off")]);
        assert_eq!(get_with(&lookup, "A"), Some(false));
        assert_eq!(get_with(&lookup, "B"), Some(true));
        assert_eq!(get_with(&lookup, "C"), Some(false));
        assert!(!flag_with(&lookup, "A", true));
        assert!(flag_with(&lookup, "B", false));
        assert!(!flag_with(&lookup, "C", true));
        assert!(!flag_with(&lookup, "D", true));
    }

    #[test]
    fn integer_parsers_handle_decimal_and_hex() {
        assert_eq!(parse_u64(" 42\n"), Some(42));
        assert_eq!(parse_u64("0x10"), Some(16));
        assert_eq!(parse_u64("0XFF"), Some(255));
        assert_eq!(parse_u64("-1"), None);
        assert_eq!(parse_u64(""), None);

        assert_eq!(parse_i64(" -7 "), Some(-7));
        assert_eq!(parse_i64("0x2a"), Some(42));
        assert_eq!(parse_i64("bad"), None);
    }

    #[test]
    fn process_environment_readers_agree_on_an_unset_name() {
        let name = "UNCHARTED_CORE_ENVFLAG_NEVER_SET_7F3A";
        assert_eq!(get(name), None);
        assert!(!flag(name));
        assert!(flag_or(name, true));
        assert_eq!(get_u64(name), None);
        assert_eq!(get_i64(name), None);
    }
}
