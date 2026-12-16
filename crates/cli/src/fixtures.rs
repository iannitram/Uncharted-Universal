//! Teaching guide — What it does: Test fixtures: temporary folders and a synthetic dump (a `param.sfo` and three tiny fake ELF headers; never a byte)...
//! How it fits: Called by crates/cli/src/commands/tests.rs, crates/cli/src/main.rs; coordinates with core::games::Game.
//! What to read next: crates/cli/src/commands.rs and crates/core/src/lib.rs.
//!
//! Test fixtures: temporary folders and a synthetic dump (a `param.sfo` and three tiny fake
//! ELF headers; never a byte of a real game).

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use uncharted_core::games::Game;

static NEXT: AtomicU64 = AtomicU64::new(0);

/// A folder under the system temp folder, removed when dropped.
pub struct TempDir(pub PathBuf);

impl TempDir {
    pub fn new(label: &str) -> Self {
        let nonce = NEXT.fetch_add(1, Ordering::Relaxed);
        let path =
            std::env::temp_dir().join(format!("uu-cli-{}-{label}-{nonce}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }

    pub fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// A `param.sfo` holding `TITLE_ID` and `APP_VER` as UTF-8 strings.
pub fn sfo(title_id: &str, app_ver: &str) -> Vec<u8> {
    let pairs = [("TITLE_ID", title_id), ("APP_VER", app_ver)];
    let (mut keys, mut values, mut entries) = (Vec::new(), Vec::new(), Vec::new());
    for (key, value) in pairs {
        let key_offset = keys.len() as u16;
        keys.extend_from_slice(key.as_bytes());
        keys.push(0);
        let value_offset = values.len() as u32;
        values.extend_from_slice(value.as_bytes());
        values.push(0);
        let len = (value.len() + 1) as u32;
        entries.extend_from_slice(&key_offset.to_le_bytes());
        entries.extend_from_slice(&0x0204u16.to_le_bytes());
        entries.extend_from_slice(&len.to_le_bytes());
        entries.extend_from_slice(&len.to_le_bytes());
        entries.extend_from_slice(&value_offset.to_le_bytes());
    }
    let key_base = 20 + entries.len();
    let value_base = key_base + keys.len();
    let mut data = b"\0PSF".to_vec();
    data.extend_from_slice(&0x0000_0101u32.to_le_bytes());
    data.extend_from_slice(&(key_base as u32).to_le_bytes());
    data.extend_from_slice(&(value_base as u32).to_le_bytes());
    data.extend_from_slice(&(pairs.len() as u32).to_le_bytes());
    data.extend(entries);
    data.extend(keys);
    data.extend(values);
    data
}

/// A complete, decrypted-looking collection dump at version `app_ver`.
pub fn dump(label: &str, app_ver: &str) -> TempDir {
    let dir = TempDir::new(label);
    for name in ["sce_sys", "u1data", "u2data", "u3data"] {
        fs::create_dir(dir.0.join(name)).unwrap();
    }
    for game in Game::ALL {
        fs::write(dir.0.join(game.executable()), b"\x7fELF\x02fake header").unwrap();
    }
    fs::write(dir.0.join("sce_sys/param.sfo"), sfo("CUSA02320", app_ver)).unwrap();
    dir
}

/// A made-up 32-hex trophy key (`*b"not the real key"`) for synthetic test `.trp` packs.
pub const TEST_TROPHY_KEY_HEX: &str = "6e6f7420746865207265616c206b6579";

/// Minimal third-party patch XML targeting `eboot.bin` at `01.00` (`CUSA02320`).
pub const PATCH_XML_U1: &str = r#"<?xml version="1.0"?>
<Patches><TitleID><ID>CUSA02320</ID></TitleID>
<Metadata Name="Nop" Author="test" AppVer="01.00" AppElf="eboot.bin" isEnabled="true">
<PatchList><Line Type="bytes" Address="0x00400010" Value="90 90"/></PatchList></Metadata>
</Patches>"#;

const PT_LOAD: u32 = 1;
const PT_DYNAMIC: u32 = 2;
const PT_SCE_DYNLIBDATA: u32 = 0x6100_0000;
const PT_SCE_PROCPARAM: u32 = 0x6100_0001;
const DT_SCE_MODULE_INFO: u64 = 0x6100_000d;
const DT_SCE_NEEDED_MODULE: u64 = 0x6100_000f;
const DT_SCE_IMPORT_LIB: u64 = 0x6100_0015;
const DT_SCE_EXPORT_LIB: u64 = 0x6100_0013;
const DT_SCE_JMPREL: u64 = 0x6100_0029;
const DT_SCE_PLTRELSZ: u64 = 0x6100_002d;
const DT_SCE_RELA: u64 = 0x6100_002f;
const DT_SCE_RELASZ: u64 = 0x6100_0031;
const DT_SCE_STRTAB: u64 = 0x6100_0035;
const DT_SCE_STRSZ: u64 = 0x6100_0037;
const DT_SCE_SYMTAB: u64 = 0x6100_0039;
const DT_SCE_SYMTABSZ: u64 = 0x6100_003f;

fn put(data: &mut [u8], at: usize, bytes: &[u8]) {
    data[at..at + bytes.len()].copy_from_slice(bytes);
}

fn synthetic_elf(
    code: &[u8],
    procparam: Option<u64>,
    ids: &[(u64, u64, u64, &str)],
    symbols: &[(&str, u8, u8, u16, u64)],
) -> Vec<u8> {
    let mut strings = vec![0u8];
    let mut intern = |s: &str| -> u64 {
        if s.is_empty() {
            return 0;
        }
        let at = strings.len() as u64;
        strings.extend_from_slice(s.as_bytes());
        strings.push(0);
        at
    };
    let id_names: Vec<u64> = ids.iter().map(|id| intern(id.3)).collect();
    let sym_names: Vec<u64> = symbols.iter().map(|s| intern(s.0)).collect();
    while strings.len() % 8 != 0 {
        strings.push(0);
    }
    let mut blob = strings.clone();
    let symtab = blob.len() as u64;
    for (&(_, kind, binding, section, value), name) in symbols.iter().zip(&sym_names) {
        blob.extend_from_slice(&(*name as u32).to_le_bytes());
        blob.push((binding << 4) | kind);
        blob.push(0);
        blob.extend_from_slice(&section.to_le_bytes());
        blob.extend_from_slice(&value.to_le_bytes());
        let size: u64 = if section != 0 { 1 } else { 0 };
        blob.extend_from_slice(&size.to_le_bytes());
    }
    let rel_at = blob.len() as u64;
    let mut dynamic = vec![
        (12, 0),
        (DT_SCE_STRTAB, 0),
        (DT_SCE_STRSZ, strings.len() as u64),
        (DT_SCE_SYMTAB, symtab),
        (DT_SCE_SYMTABSZ, symbols.len() as u64 * 24),
        (DT_SCE_JMPREL, rel_at),
        (DT_SCE_PLTRELSZ, 0),
        (DT_SCE_RELA, rel_at),
        (DT_SCE_RELASZ, 0),
    ];
    for (&(tag, id, version, _), name) in ids.iter().zip(&id_names) {
        dynamic.push((tag, (id << 48) | (version << 32) | name));
    }
    dynamic.push((0, 0));

    let mut headers = vec![
        (
            PT_LOAD,
            5u32,
            0x1000u64,
            0u64,
            code.len() as u64,
            0x1000u64,
            0x1000u64,
        ),
        (7u32, 4u32, 0x1000u64, 0u64, 8u64, 8u64, 8u64),
        (PT_SCE_DYNLIBDATA, 4, 0x2000, 0, blob.len() as u64, 0, 16),
        (
            PT_DYNAMIC,
            4,
            0x3000,
            0,
            dynamic.len() as u64 * 16,
            dynamic.len() as u64 * 16,
            8,
        ),
    ];
    if let Some(vaddr) = procparam {
        headers.push((PT_SCE_PROCPARAM, 4, 0x1000 + vaddr, vaddr, 0, 0x40, 8));
    }
    let mut data = vec![0u8; 0x3000 + dynamic.len() * 16];
    put(&mut data, 0, b"\x7fELF\x02\x01\x01");
    put(&mut data, 18, &62u16.to_le_bytes());
    put(&mut data, 32, &64u64.to_le_bytes());
    put(&mut data, 54, &56u16.to_le_bytes());
    put(&mut data, 56, &(headers.len() as u16).to_le_bytes());
    for (i, (kind, flags, offset, vaddr, filesz, memsz, align)) in headers.iter().enumerate() {
        let at = 64 + i * 56;
        put(&mut data, at, &kind.to_le_bytes());
        put(&mut data, at + 4, &flags.to_le_bytes());
        for (field, value) in [
            (8, offset),
            (16, vaddr),
            (32, filesz),
            (40, memsz),
            (48, align),
        ] {
            put(&mut data, at + field, &value.to_le_bytes());
        }
    }
    put(&mut data, 0x1000, code);
    put(&mut data, 0x2000, &blob);
    for (i, (tag, value)) in dynamic.iter().enumerate() {
        put(&mut data, 0x3000 + i * 16, &tag.to_le_bytes());
        put(&mut data, 0x3000 + i * 16 + 8, &value.to_le_bytes());
    }
    data
}

pub fn synthetic_game_exe() -> Vec<u8> {
    let mut code = vec![0u8; 0x40];
    code[0] = 0xc3;
    synthetic_elf(
        &code,
        Some(0x100),
        &[
            (DT_SCE_IMPORT_LIB, 0, 1, "libc"),
            (DT_SCE_IMPORT_LIB, 1, 1, "libSceFios2"),
            (DT_SCE_NEEDED_MODULE, 0, 1, "libc"),
            (DT_SCE_NEEDED_MODULE, 1, 1, "libSceFios2"),
        ],
        &[("", 3, 0, 0, 0)],
    )
}

pub fn synthetic_libc_prx() -> Vec<u8> {
    let mut code = vec![0u8; 0x40];
    code[0] = 0xc3;
    synthetic_elf(
        &code,
        None,
        &[
            (DT_SCE_EXPORT_LIB, 0, 1, "libc"),
            (DT_SCE_MODULE_INFO, 0, 1, "libc"),
        ],
        &[("", 3, 0, 1, 0), ("bzQExy189ZI#A#A", 2, 1, 1, 0)],
    )
}

pub fn synthetic_fios_prx() -> Vec<u8> {
    let mut code = vec![0u8; 0x40];
    code[0] = 0xc3;
    synthetic_elf(
        &code,
        None,
        &[
            (DT_SCE_EXPORT_LIB, 0, 1, "libSceFios2"),
            (DT_SCE_MODULE_INFO, 0, 1, "libSceFios2"),
        ],
        &[("", 3, 0, 1, 0)],
    )
}

/// A synthetic collection dump at `app_ver` with linkable ELFs (`eboot.bin`, `big2`, `big3`,
/// `sce_module/libc.prx`, `sce_module/libSceFios2.prx`) that passes `prepare::prepare`.
pub fn preparable_dump(label: &str, app_ver: &str) -> TempDir {
    let dir = dump(label, app_ver);
    fs::create_dir_all(dir.0.join("sce_module")).unwrap();
    let exe = synthetic_game_exe();
    for game in Game::ALL {
        fs::write(dir.0.join(game.executable()), &exe).unwrap();
    }
    fs::write(dir.0.join("sce_module/libc.prx"), synthetic_libc_prx()).unwrap();
    fs::write(
        dir.0.join("sce_module/libSceFios2.prx"),
        synthetic_fios_prx(),
    )
    .unwrap();
    dir
}

/// A synthetic standalone single-game dump (e.g. `CUSA03289` for U2, executable `eboot.bin`).
pub fn standalone_preparable_dump(
    label: &str,
    title_id: &str,
    data_dir: &str,
    app_ver: &str,
) -> TempDir {
    let dir = TempDir::new(label);
    fs::create_dir_all(dir.0.join("sce_sys")).unwrap();
    fs::create_dir_all(dir.0.join("sce_module")).unwrap();
    fs::create_dir_all(dir.0.join(data_dir)).unwrap();
    fs::write(dir.0.join("eboot.bin"), synthetic_game_exe()).unwrap();
    fs::write(dir.0.join("sce_module/libc.prx"), synthetic_libc_prx()).unwrap();
    fs::write(
        dir.0.join("sce_module/libSceFios2.prx"),
        synthetic_fios_prx(),
    )
    .unwrap();
    fs::write(dir.0.join("sce_sys/param.sfo"), sfo(title_id, app_ver)).unwrap();
    dir
}

/// Write a synthetic encrypted `.trp` trophy pack under `<dump>/sce_sys/trophy/<trp_name>`
/// with English (`TROP_01.ESFM`) and Spanish (`TROP_03.ESFM`) texts encrypted with
/// `TEST_TROPHY_KEY_HEX`.
pub fn write_synthetic_trp(dump: &Path, trp_name: &str, npcommid: &str) {
    use uncharted_core::trophies::{TrophyKey, TRP_MAGIC};

    let key = TrophyKey::from_hex(TEST_TROPHY_KEY_HEX).unwrap();
    let aes = key.title_key(npcommid).unwrap();
    let encrypt_esfm = |xml: &str| -> Vec<u8> {
        let mut body = vec![0u8; 16];
        body.extend_from_slice(xml.as_bytes());
        body.resize(body.len().div_ceil(16) * 16, 0);
        let mut out = Vec::new();
        let mut prev = [0u8; 16];
        for chunk in body.chunks(16) {
            let mut block = [0u8; 16];
            for (i, b) in block.iter_mut().enumerate() {
                *b = chunk[i] ^ prev[i];
            }
            prev = aes.encrypt_block(&block);
            out.extend_from_slice(&prev);
        }
        out
    };
    let conf = format!(
        "<trophyconf version=\"1.1\"><npcommid>{npcommid}</npcommid><group id=\"001\"/>\
         <trophy id=\"000\" hidden=\"no\" ttype=\"P\" pid=\"-1\"/>\
         <trophy id=\"001\" hidden=\"no\" ttype=\"B\" pid=\"000\"/></trophyconf>"
    );
    let en = format!(
        "<trophyconf><npcommid>{npcommid}</npcommid><title-name>Synthetic Test</title-name>\
         <title-detail>Test</title-detail><group id=\"001\"><name>G</name></group>\
         <trophy id=\"000\" ttype=\"P\"><name>Platinum</name><detail>All</detail></trophy>\
         <trophy id=\"001\" ttype=\"B\"><name>First Step</name><detail>English</detail></trophy></trophyconf>"
    );
    let es = en
        .replace("First Step", "Primer Paso")
        .replace("English", "Espanol");
    let entries: [(&str, u32, Vec<u8>); 3] = [
        ("TROPCONF.ESFM", 3, encrypt_esfm(&conf)),
        ("TROP_01.ESFM", 3, encrypt_esfm(&en)),
        ("TROP_03.ESFM", 3, encrypt_esfm(&es)),
    ];
    let mut table = Vec::new();
    let mut data = Vec::new();
    let base_offset = 0x60 + 64 * entries.len() as u64;
    for (name, flag, blob) in &entries {
        let mut row = name.as_bytes().to_vec();
        row.resize(32, 0);
        row.extend_from_slice(&(base_offset + data.len() as u64).to_be_bytes());
        row.extend_from_slice(&(blob.len() as u64).to_be_bytes());
        row.extend_from_slice(&flag.to_be_bytes());
        row.resize(64, 0);
        table.extend(row);
        data.extend_from_slice(blob);
    }
    let mut trp = Vec::new();
    trp.extend_from_slice(&TRP_MAGIC.to_be_bytes());
    trp.extend_from_slice(&3u32.to_be_bytes());
    trp.extend_from_slice(&((0x60 + table.len() + data.len()) as u64).to_be_bytes());
    trp.extend_from_slice(&(entries.len() as u32).to_be_bytes());
    trp.extend_from_slice(&64u32.to_be_bytes());
    trp.extend_from_slice(&0u32.to_be_bytes());
    trp.resize(0x60, 0);
    trp.extend(table);
    trp.extend(data);

    let trophy_dir = dump.join("sce_sys/trophy");
    fs::create_dir_all(&trophy_dir).unwrap();
    fs::write(trophy_dir.join(trp_name), trp).unwrap();
    let mut npbind = vec![0u8; 8];
    npbind.extend_from_slice(npcommid.as_bytes());
    npbind.extend_from_slice(&[0u8; 8]);
    fs::write(dump.join("sce_sys/npbind.dat"), npbind).unwrap();
}
