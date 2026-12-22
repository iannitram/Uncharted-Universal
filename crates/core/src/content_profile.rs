//! Teaching guide — What it does: The offline AppContent metadata the game asks for through `sceAppContentAppParamGetInt`: the four user-defined...
//! How it fits: Called by crates/core/src/lib.rs, crates/core/src/prepare.rs; coordinates with error, sfo::SfoValue.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! The offline AppContent metadata the game asks for through `sceAppContentAppParamGetInt`:
//! the four user-defined parameters, the SKU, no add-ons. Replaces `scripts/content_profile.py`
//! (the SKU is a probe setting, not a licence check).

use crate::error::{Error, Result};
use crate::sfo::SfoValue;
use std::collections::BTreeMap;

/// `content.bin` starts with this and is 28 bytes: the magic, then five little-endian u32
/// (the SKU code, then the four user parameters).
pub const MAGIC: [u8; 8] = *b"BBCONT01";

/// Exact byte length of a serialized `BBCONT01` content profile (`MAGIC` + 5 little-endian `u32`).
pub const BIN_LEN: usize = 28;

/// The SKU the probe reports.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Sku {
    /// Code 3 in `content.bin`.
    Full,
    /// Code 1 in `content.bin`.
    Trial,
}

impl Sku {
    /// The code written to `content.bin`: Full 3, Trial 1.
    pub fn code(self) -> u32 {
        match self {
            Sku::Full => 3,
            Sku::Trial => 1,
        }
    }

    /// Decode a `content.bin` SKU code: `3` is Full, `1` is Trial.
    pub fn from_code(code: u32) -> Option<Self> {
        match code {
            3 => Some(Sku::Full),
            1 => Some(Sku::Trial),
            _ => None,
        }
    }
}

/// The values for one title.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ContentProfile {
    pub title_id: Option<String>,
    pub sku: Sku,
    /// `USER_DEFINED_PARAM_1` .. `_4`, 0 when absent.
    pub user_params: [u32; 4],
}

/// Build the profile from a parsed `param.sfo`. A dump without `USER_DEFINED_PARAM_1` (the
/// collection) answers parameter 1 with its title number, as the console does
/// (`CUSA02320` -> 2320; no digits -> 0). A parameter that is not a `u32` is
/// `Error::Prepare("invalid user-defined parameter")`.
pub fn from_sfo(values: &BTreeMap<String, SfoValue>, sku: Sku) -> Result<ContentProfile> {
    let title_id = match values.get("TITLE_ID") {
        None => None,
        Some(SfoValue::Text(value)) => Some(value.clone()),
        Some(SfoValue::Int(_)) => {
            return Err(Error::Prepare("invalid title id".into()));
        }
    };

    let mut user_params = [0; 4];
    for (index, value) in user_params.iter_mut().enumerate() {
        let key = format!("USER_DEFINED_PARAM_{}", index + 1);
        if let Some(parameter) = values.get(&key) {
            *value = parameter
                .as_int()
                .ok_or_else(|| Error::Prepare("invalid user-defined parameter".into()))?;
        }
    }

    // Collection titles omit parameter 1. The console supplies the numeric title ID in that
    // case; an explicitly present zero (or any other value) takes precedence.
    if !values.contains_key("USER_DEFINED_PARAM_1") {
        let digits: String = title_id
            .as_deref()
            .unwrap_or_default()
            .chars()
            .filter(char::is_ascii_digit)
            .collect();
        user_params[0] = if digits.is_empty() {
            0
        } else {
            digits
                .parse::<u32>()
                .map_err(|_| Error::Prepare("invalid user-defined parameter".into()))?
        };
    }

    Ok(ContentProfile {
        title_id,
        sku,
        user_params,
    })
}

impl ContentProfile {
    /// The five `u32` words stored after `MAGIC`: `[sku_code, param1, param2, param3, param4]`.
    pub fn to_words(&self) -> [u32; 5] {
        [
            self.sku.code(),
            self.user_params[0],
            self.user_params[1],
            self.user_params[2],
            self.user_params[3],
        ]
    }

    /// The 28 bytes of `content.bin`.
    pub fn to_bin(&self) -> [u8; BIN_LEN] {
        let mut bytes = [0; BIN_LEN];
        bytes[..8].copy_from_slice(&MAGIC);
        for (index, word) in self.to_words().iter().enumerate() {
            let start = 8 + index * 4;
            bytes[start..start + 4].copy_from_slice(&word.to_le_bytes());
        }
        bytes
    }

    /// Parse and validate a 28-byte `BBCONT01` binary record.
    pub fn from_bin(bytes: &[u8]) -> Result<Self> {
        if bytes.len() != BIN_LEN || bytes[..8] != MAGIC {
            return Err(Error::Prepare("invalid content profile".into()));
        }
        let word = |index: usize| {
            let start = 8 + index * 4;
            u32::from_le_bytes(bytes[start..start + 4].try_into().unwrap())
        };
        let sku = Sku::from_code(word(0))
            .ok_or_else(|| Error::Prepare("invalid content profile".into()))?;
        Ok(Self {
            title_id: None,
            sku,
            user_params: [word(1), word(2), word(3), word(4)],
        })
    }

    /// `content-profile.json` as the runtime reads it: `title_id`, `sku` ("full"/"trial"),
    /// `sku_source` ("explicit probe setting"), `user_params`, `mounted_addons` ([]),
    /// `boot_attr` (0), indented two spaces, ending in a newline.
    pub fn to_json(&self) -> String {
        // Serialize the optional title independently so serde_json applies its full string
        // escaping while keeping the field order identical to the legacy contract.
        let title_id =
            serde_json::to_string(&self.title_id).expect("serializing a string is infallible");
        let sku = match self.sku {
            Sku::Full => "full",
            Sku::Trial => "trial",
        };
        format!(
            "{{\n  \"title_id\": {title_id},\n  \"sku\": \"{sku}\",\n  \"sku_source\": \"explicit probe setting\",\n  \"user_params\": [\n    {},\n    {},\n    {},\n    {}\n  ],\n  \"mounted_addons\": [],\n  \"boot_attr\": 0\n}}\n",
            self.user_params[0],
            self.user_params[1],
            self.user_params[2],
            self.user_params[3],
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn values(entries: &[(&str, SfoValue)]) -> BTreeMap<String, SfoValue> {
        entries
            .iter()
            .map(|(key, value)| ((*key).to_owned(), value.clone()))
            .collect()
    }

    #[test]
    fn full_and_trial_profiles_have_exact_binary_layout() {
        let input = values(&[
            ("TITLE_ID", SfoValue::Text("CUSA02320".into())),
            ("USER_DEFINED_PARAM_1", SfoValue::Int(1)),
            ("USER_DEFINED_PARAM_2", SfoValue::Int(0x1234_5678)),
            ("USER_DEFINED_PARAM_3", SfoValue::Int(u32::MAX)),
            ("USER_DEFINED_PARAM_4", SfoValue::Int(4)),
        ]);
        for (sku, code) in [(Sku::Full, 3), (Sku::Trial, 1)] {
            let profile = from_sfo(&input, sku).unwrap();
            assert_eq!(profile.user_params, [1, 0x1234_5678, u32::MAX, 4]);
            let mut expected = Vec::from(*b"BBCONT01");
            for value in [code, 1, 0x1234_5678, u32::MAX, 4] {
                expected.extend(value.to_le_bytes());
            }
            assert_eq!(profile.to_bin().as_slice(), expected);
            assert_eq!(profile.to_bin().len(), 28);
        }
    }

    #[test]
    fn absent_parameters_default_to_zero_and_title_number_fallback_is_only_for_absent_one() {
        let input = values(&[("TITLE_ID", SfoValue::Text("CUSA02320".into()))]);
        assert_eq!(
            from_sfo(&input, Sku::Full).unwrap().user_params,
            [2320, 0, 0, 0]
        );

        let explicit_zero = values(&[
            ("TITLE_ID", SfoValue::Text("CUSA02320".into())),
            ("USER_DEFINED_PARAM_1", SfoValue::Int(0)),
        ]);
        assert_eq!(
            from_sfo(&explicit_zero, Sku::Full).unwrap().user_params,
            [0, 0, 0, 0]
        );

        let no_digits = values(&[("TITLE_ID", SfoValue::Text("COLLECTION".into()))]);
        assert_eq!(from_sfo(&no_digits, Sku::Full).unwrap().user_params[0], 0);
    }

    #[test]
    fn invalid_parameters_title_id_and_fallback_overflow_are_rejected() {
        let invalid_parameter = values(&[("USER_DEFINED_PARAM_2", SfoValue::Text("1".into()))]);
        assert_eq!(
            from_sfo(&invalid_parameter, Sku::Full).unwrap_err(),
            Error::Prepare("invalid user-defined parameter".into())
        );
        let bad_title = values(&[("TITLE_ID", SfoValue::Int(2320))]);
        assert_eq!(
            from_sfo(&bad_title, Sku::Full).unwrap_err(),
            Error::Prepare("invalid title id".into())
        );
        let overflow = values(&[("TITLE_ID", SfoValue::Text("CUSA4294967296".into()))]);
        assert_eq!(
            from_sfo(&overflow, Sku::Full).unwrap_err(),
            Error::Prepare("invalid user-defined parameter".into())
        );
    }

    #[test]
    fn json_is_pretty_escaped_deterministic_and_round_trips() {
        let input = values(&[
            ("TITLE_ID", SfoValue::Text("CUSA\"\n1".into())),
            ("USER_DEFINED_PARAM_1", SfoValue::Int(9)),
        ]);
        let profile = from_sfo(&input, Sku::Trial).unwrap();
        let json = profile.to_json();
        assert!(json.ends_with('\n'));
        assert!(json.contains("CUSA\\\"\\n1"));
        assert_eq!(profile.to_json(), json);
        let parsed: serde_json::Value = serde_json::from_str(&json).unwrap();
        assert_eq!(parsed["title_id"], "CUSA\"\n1");
        assert_eq!(parsed["sku"], "trial");
        assert_eq!(parsed["sku_source"], "explicit probe setting");
        assert_eq!(parsed["user_params"], serde_json::json!([9, 0, 0, 0]));
        assert_eq!(parsed["mounted_addons"], serde_json::json!([]));
        assert_eq!(parsed["boot_attr"], 0);
    }

    #[test]
    fn missing_title_id_is_null_with_zero_parameters_and_full_sku_json() {
        let profile = from_sfo(&values(&[]), Sku::Full).unwrap();
        assert_eq!(profile.title_id, None);
        assert_eq!(profile.user_params, [0, 0, 0, 0]);
        assert_eq!(profile.to_bin()[8..12], 3u32.to_le_bytes());
        let json = profile.to_json();
        assert!(json.contains("\"title_id\": null,\n  \"sku\": \"full\""));
        let parsed: serde_json::Value = serde_json::from_str(&json).unwrap();
        assert_eq!(parsed["title_id"], serde_json::Value::Null);
        assert_eq!(parsed["sku"], "full");
    }

    #[test]
    fn from_bin_round_trips_and_rejects_bad_magic_length_or_sku() {
        let profile = ContentProfile {
            title_id: None,
            sku: Sku::Trial,
            user_params: [2, 3, 4, 5],
        };
        let bin = profile.to_bin();
        let parsed = ContentProfile::from_bin(&bin).unwrap();
        assert_eq!(parsed, profile);
        assert_eq!(parsed.to_words(), [1, 2, 3, 4, 5]);

        let mut bad_sku = bin;
        bad_sku[8..12].copy_from_slice(&2u32.to_le_bytes());
        assert!(ContentProfile::from_bin(&bad_sku).is_err());
        assert!(ContentProfile::from_bin(b"BBCONT01short").is_err());
        let mut bad_magic = bin;
        bad_magic[0] = b'X';
        assert!(ContentProfile::from_bin(&bad_magic).is_err());
    }
}
