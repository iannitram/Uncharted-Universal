//! Shared C-style integer parsing utilities (`atoi`, `strtol`/`strtoll`, `strtoul`/`strtoull`)
//! with explicit overflow semantics.

/// C `isspace`: ASCII space, tab, newline, vertical tab, form feed, carriage return.
#[inline]
pub(crate) fn is_c_space(byte: u8) -> bool {
    matches!(byte, b' ' | 0x09..=0x0d)
}

/// Core scanner for C `strto*` integer parsing at the start of `text`.
///
/// Skips leading C whitespace (`is_c_space`), parses an optional `+`/`-` sign, handles `radix == 0`
/// auto-detection (`0x`/`0X` hex, leading `0` octal, otherwise decimal) and optional `0x`/`0X`
/// prefix for `radix == 16` (only when followed by a valid hex digit), then reads digits.
///
/// Returns `Some((magnitude, negative, bytes_consumed))` when at least one digit was parsed,
/// where `magnitude` is `None` if the unsigned value overflowed `u64::MAX`. Returns `None` when
/// no valid digits are present.
pub(crate) fn parse_c_uint_prefix(text: &[u8], radix: u32) -> Option<(Option<u64>, bool, usize)> {
    debug_assert!(radix == 0 || (2..=36).contains(&radix));
    let mut at = text
        .iter()
        .position(|&byte| !is_c_space(byte))
        .unwrap_or(text.len());
    let negative = text.get(at) == Some(&b'-');
    if matches!(text.get(at), Some(b'-' | b'+')) {
        at += 1;
    }
    let digit_at = |pos: usize, base: u32| {
        text.get(pos)
            .and_then(|&byte| char::from(byte).to_digit(base))
    };
    let effective_radix = if radix == 0 {
        if text.get(at) == Some(&b'0')
            && matches!(text.get(at + 1), Some(b'x' | b'X'))
            && digit_at(at + 2, 16).is_some()
        {
            at += 2;
            16
        } else if text.get(at) == Some(&b'0') {
            8
        } else {
            10
        }
    } else {
        if radix == 16
            && text.get(at) == Some(&b'0')
            && matches!(text.get(at + 1), Some(b'x' | b'X'))
            && digit_at(at + 2, 16).is_some()
        {
            at += 2;
        }
        radix
    };
    let start = at;
    let mut magnitude = Some(0u64);
    while let Some(d) = digit_at(at, effective_radix) {
        magnitude = magnitude
            .and_then(|value| value.checked_mul(u64::from(effective_radix)))
            .and_then(|value| value.checked_add(u64::from(d)));
        at += 1;
    }
    (at > start).then_some((magnitude, negative, at))
}

/// C `strtoul`/`strtoull` prefix parser: overflow saturates to `u64::MAX`; a leading `-` negates
/// modulo 2^64 when the magnitude fits `u64`. Returns `(value, bytes_consumed)` or `None` when no
/// digits are present.
pub(crate) fn parse_c_u64_prefix(text: &[u8], radix: u32) -> Option<(u64, usize)> {
    let (magnitude, negative, end) = parse_c_uint_prefix(text, radix)?;
    let value = match magnitude {
        None => u64::MAX,
        Some(value) if negative => value.wrapping_neg(),
        Some(value) => value,
    };
    Some((value, end))
}

/// C `strtoull(text, NULL, radix)`: returns `0` when no digits are present; overflow saturates to
/// `u64::MAX`.
pub(crate) fn parse_c_u64(text: &[u8], radix: u32) -> u64 {
    parse_c_u64_prefix(text, radix).map_or(0, |(value, _)| value)
}

/// C `strtoll(text, NULL, radix)`: returns `0` when no digits are present; overflow saturates to
/// `i64::MIN..=i64::MAX`.
pub(crate) fn parse_c_i64_saturating(text: &[u8], radix: u32) -> i64 {
    match parse_c_uint_prefix(text, radix) {
        None => 0,
        Some((Some(value), false, _)) => i64::try_from(value).unwrap_or(i64::MAX),
        Some((None, false, _)) => i64::MAX,
        // 2^63 itself is `i64::MIN` (`as` wraps it there, and negating it keeps it).
        Some((Some(value), true, _)) if value <= 1 << 63 => (value as i64).wrapping_neg(),
        Some((_, true, _)) => i64::MIN,
    }
}

/// C `atoi` with wrapping 32-bit overflow: skips leading C whitespace, optional sign, then decimal
/// digits; no digits returns `0`.
pub(crate) fn parse_c_i32_wrapping(text: &str) -> i32 {
    let bytes = text.as_bytes();
    let mut i = bytes
        .iter()
        .position(|&byte| !is_c_space(byte))
        .unwrap_or(bytes.len());
    let negative = match bytes.get(i) {
        Some(b'-') => {
            i += 1;
            true
        }
        Some(b'+') => {
            i += 1;
            false
        }
        _ => false,
    };
    let mut value = 0i32;
    while let Some(digit @ b'0'..=b'9') = bytes.get(i) {
        value = value.wrapping_mul(10).wrapping_add(i32::from(digit - b'0'));
        i += 1;
    }
    if negative {
        value.wrapping_neg()
    } else {
        value
    }
}

/// C `atoi` with saturating 32-bit overflow: skips leading whitespace (`str::trim_start`), optional
/// sign, then decimal digits; no digits returns `0`, and out-of-range values clamp to
/// `i32::MIN..=i32::MAX`.
pub(crate) fn parse_c_i32_saturating(text: &str) -> i32 {
    parse_c_i64_saturating(text.trim_start().as_bytes(), 10)
        .clamp(i64::from(i32::MIN), i64::from(i32::MAX)) as i32
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wrapping_atoi_edge_cases() {
        assert_eq!(parse_c_i32_wrapping(""), 0);
        assert_eq!(parse_c_i32_wrapping("   "), 0);
        assert_eq!(parse_c_i32_wrapping("abc"), 0);
        assert_eq!(parse_c_i32_wrapping("+"), 0);
        assert_eq!(parse_c_i32_wrapping("-"), 0);
        assert_eq!(parse_c_i32_wrapping(" \t\n\x0b\x0c\r-42xyz"), -42);
        assert_eq!(parse_c_i32_wrapping("+17"), 17);
        assert_eq!(parse_c_i32_wrapping("2147483647"), i32::MAX);
        assert_eq!(parse_c_i32_wrapping("2147483648"), i32::MIN);
        assert_eq!(parse_c_i32_wrapping("-2147483648"), i32::MIN);
    }

    #[test]
    fn saturating_atoi_edge_cases() {
        assert_eq!(parse_c_i32_saturating(""), 0);
        assert_eq!(parse_c_i32_saturating(" -12x"), -12);
        assert_eq!(parse_c_i32_saturating("x"), 0);
        assert_eq!(parse_c_i32_saturating("+99"), 99);
        assert_eq!(parse_c_i32_saturating("2147483648"), i32::MAX);
        assert_eq!(parse_c_i32_saturating("-2147483649"), i32::MIN);
        assert_eq!(parse_c_i32_saturating("999999999999999999999"), i32::MAX);
        assert_eq!(parse_c_i32_saturating("-999999999999999999999"), i32::MIN);
    }

    #[test]
    fn saturating_i64_edge_cases() {
        assert_eq!(parse_c_i64_saturating(b"", 10), 0);
        assert_eq!(parse_c_i64_saturating(b"junk", 10), 0);
        assert_eq!(parse_c_i64_saturating(b"  -100MiB", 10), -100);
        assert_eq!(parse_c_i64_saturating(b"+7", 10), 7);
        assert_eq!(parse_c_i64_saturating(b"9223372036854775807", 10), i64::MAX);
        assert_eq!(parse_c_i64_saturating(b"9223372036854775808", 10), i64::MAX);
        assert_eq!(
            parse_c_i64_saturating(b"-9223372036854775808", 10),
            i64::MIN
        );
        assert_eq!(
            parse_c_i64_saturating(b"-9223372036854775809", 10),
            i64::MIN
        );
        assert_eq!(
            parse_c_i64_saturating(b"99999999999999999999", 10),
            i64::MAX
        );
        assert_eq!(
            parse_c_i64_saturating(b"-99999999999999999999", 10),
            i64::MIN
        );
    }

    #[test]
    fn unsigned_prefix_and_base_autodetect() {
        assert_eq!(parse_c_u64_prefix(b"", 10), None);
        assert_eq!(parse_c_u64_prefix(b"  +", 10), None);
        assert_eq!(parse_c_u64_prefix(b"1920x1080", 10), Some((1920, 4)));
        assert_eq!(parse_c_u64_prefix(b" 0x1f!", 16), Some((31, 5)));
        assert_eq!(parse_c_u64_prefix(b"0x", 16), Some((0, 1)));
        assert_eq!(parse_c_u64(b"0x1f", 0), 31);
        assert_eq!(parse_c_u64(b"017", 0), 15);
        assert_eq!(parse_c_u64(b"17", 0), 17);
        assert_eq!(parse_c_u64(b"0x", 0), 0);
        assert_eq!(parse_c_u64(b"-1", 0), u64::MAX);
        assert_eq!(parse_c_u64(b"99999999999999999999", 10), u64::MAX);
    }
}
