# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Add a prepared boot image's imports to crates/runtime/data/import_names.inc.
# How it fits: Called by CLI/launcher/build entry points; coordinates with struct, pathlib.
# What to read next: tools/check_no_game_data.sh and build.sh.
"""Add a prepared boot image's imports to crates/runtime/data/import_names.inc.

Names come from shadPS4's aerolib.inl (public PS4 symbol lists) matched against
the scoped import NIDs written by `uncharted-universal prepare` into
`boot-linked.bin` or `boot.bin`. Usage:
  python3 tools/import_names.py path/to/aerolib.inl PREPARED_BOOT_OR_DIR [more ...]
"""
from pathlib import Path
import re
import struct
import sys

PORT = Path(__file__).resolve().parent.parent
INC = PORT / 'crates' / 'runtime' / 'data' / 'import_names.inc'
ENTRY = re.compile(r'\{"([^"]+)","([^"]+)"\}')
STUB_RE = re.compile(r'STUB\("([^"]+)",\s*([^)\s]+)\)')


def boot_import_names(data: bytes) -> list[str]:
    """Extract the 128-byte NUL-terminated scoped import names from a BBPROBE2-5 boot image."""
    if len(data) < 56:
        raise ValueError('boot image header truncated')
    magic = data[:8]
    _size, _entry, ns, _nr, ni, _caps = struct.unpack_from('<QQQQQQ', data, 8)
    pos = 56
    if magic == b'BBPROBE5':
        pos += 40  # procparam + 4 main_tls u64s
        (module_count,) = struct.unpack_from('<Q', data, pos)
        pos += 8 + module_count * 56
        (nb,) = struct.unpack_from('<Q', data, pos)
        pos += 8 + nb * 24
    elif magic in (b'BBPROBE3', b'BBPROBE4'):
        pos += 48  # single LinkedModule (6 u64s)
        nb, _procparam = struct.unpack_from('<QQ', data, pos)
        pos += 16
        if magic == b'BBPROBE4':
            pos += 32  # main_tls (4 u64s)
        pos += nb * 24
    elif magic != b'BBPROBE2':
        raise ValueError(f'unsupported boot image magic: {magic!r}')

    pos += ns * 24
    end = pos + ni * 128
    if end > len(data):
        raise ValueError('import table truncated')
    out: list[str] = []
    for i in range(ni):
        raw = data[pos + i * 128 : pos + (i + 1) * 128]
        scoped = raw.split(b'\0', 1)[0].decode('utf-8')
        if scoped:
            out.append(scoped)
    return out


def collect_new_entries(aerolib_text: str, existing_text: str, scoped_nids: list[str]) -> list[str]:
    """Return sorted `{"scoped","symbol"},` lines for NIDs in `scoped_nids` not yet in `existing_text`."""
    names = dict(STUB_RE.findall(aerolib_text))
    known = {m.group(1) for m in ENTRY.finditer(existing_text)}
    added: list[str] = []
    for scoped in scoped_nids:
        raw_nid = scoped.split('#', 1)[0]
        symbol = names.get(raw_nid)
        if symbol and scoped not in known:
            known.add(scoped)
            added.append(f'{{"{scoped}","{symbol}"}},')
    return sorted(added)


def resolve_boot_files(targets: list[str]) -> list[Path]:
    files: list[Path] = []
    for arg in targets:
        p = Path(arg)
        if p.is_dir():
            linked = p / 'boot-linked.bin'
            plain = p / 'boot.bin'
            if linked.is_file():
                files.append(linked)
            elif plain.is_file():
                files.append(plain)
            else:
                raise FileNotFoundError(f'no boot-linked.bin or boot.bin in {p}')
        else:
            files.append(p)
    return files


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2:
        print('usage: python3 tools/import_names.py path/to/aerolib.inl PREPARED_BOOT_OR_DIR [more ...]', file=sys.stderr)
        return 2
    aerolib = Path(args[0])
    boot_files = resolve_boot_files(args[1:])
    scoped_nids: list[str] = []
    for bf in boot_files:
        scoped_nids.extend(boot_import_names(bf.read_bytes()))
    aerolib_text = aerolib.read_text(encoding='utf-8', errors='replace')
    text = INC.read_text(encoding='utf-8')
    added = collect_new_entries(aerolib_text, text, scoped_nids)
    if added:
        INC.write_text(text.rstrip('\n') + '\n' + '\n'.join(added) + '\n', encoding='utf-8')
    print(f'{len(added)} names added to {INC.relative_to(PORT)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
