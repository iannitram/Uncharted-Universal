# Teaching guide — What it does: Boundary tests for the native loader; uses tiny synthetic x86-64 images.
# How it fits: Called by tests/test_boot_smoke.py; coordinates with os, pathlib.
# What to read next: docs/code-map.md and build.sh.
"""Boundary tests for the native loader; uses tiny synthetic x86-64 images."""
from paths import ROOT
from pathlib import Path
import struct
import os
import subprocess
import tempfile
import unittest

def _find_loader():
    suffix = '.exe' if os.name == 'nt' else ''
    for rel in (f'out/uncharted-run{suffix}', f'out/bb-probe{suffix}'):
        candidate = ROOT / rel
        if candidate.exists():
            return candidate
    return ROOT / f'out/uncharted-run{suffix}'


EXE = _find_loader()
BB_PROBE_EXE = ROOT / f"out/bb-probe{'.exe' if os.name == 'nt' else ''}"


def package(code, relocs=(), names=(), capabilities=None):
    image = code.ljust(4096, b'\0')
    header = struct.pack('<8sQQQQQ', b'BBPROBE1' if capabilities is None else b'BBPROBE2', len(image), 0, 1, len(relocs), len(names))
    if capabilities is not None:
        header += struct.pack('<Q', capabilities)
    segment = struct.pack('<QQQ', 0, len(image), 5)
    return (header + segment + b''.join(n.encode().ljust(128, b'\0') for n in names)
            + b''.join(struct.pack('<QQqq', *r) for r in relocs) + image)


def native_package(name='fixture-native', binding_address=4112, binding_kind=1,
                   lib_flags=5, init=b'\x31\xc0\xc3', native=b'\xc3', metadata=None):
    # Main calls an import then tail-jumps to the terminal diagnostic import.
    code = b'\x48\x83\xec\x08\xff\x15\x16\0\0\0\x48\x83\xc4\x08\xff\x25\x14\0\0\0'
    image = code.ljust(4096,b'\0') + init.ljust(16,b'\0') + native
    image = image.ljust(12288,b'\0')
    header=struct.pack('<8s6Q',b'BBPROBE3',len(image),0,3,2,2,1)
    meta=metadata or (4096,8192,4096,8192,32,4,1,256)
    return (header + struct.pack('<8Q',*meta) + struct.pack('<3Q',0,binding_address,binding_kind)
            + struct.pack('<9Q',0,4096,5,4096,4096,lib_flags,8192,4096,6)
            + name.encode().ljust(128,b'\0') + b'after-native'.ljust(128,b'\0')
            + struct.pack('<8Q',32,1,0,0,40,1,1,0) + image)


@unittest.skipUnless(EXE.exists(), 'build uncharted-run or native probe first')
class LoaderTests(unittest.TestCase):
    def test_invalid_content_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'content.bin'
            for data in (b'BBCONT01',struct.pack('<8s5I',b'BBCONT01',2,0,0,0,0),
                         struct.pack('<8s5I',b'BBCONT01',3,0,0,0,0)+b'extra'):
                with self.subTest(data=data):
                    path.write_bytes(data)
                    r=self.run_image(package(b'\xc3'),'--content-profile',str(path))
                    self.assertEqual(r.returncode,1,r.stdout+r.stderr)
                    self.assertIn('content profile',r.stderr)

    def run_image(self, data, *options, exe=None):
        loader = EXE if exe is None else exe
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'boot.bin'
            path.write_bytes(data)
            return subprocess.run([str(loader.resolve()), str(path), '--cpu-only', *options],
                                  capture_output=True, text=True, timeout=5)

    def test_original_instruction_reaches_named_import(self):
        # jmp [rip+2]; two padding bytes; relocated function pointer at +8
        r = self.run_image(package(b'\xff\x25\x02\0\0\0\x90\x90', [(8, 1, 0, 0)], ['fixture-import']))
        self.assertEqual(r.returncode, 20, r.stderr)
        self.assertIn('first unsupported PS4 import: fixture-import', r.stdout)

    def test_native_initializer_and_export_return(self):
        r=self.run_image(native_package())
        self.assertEqual(r.returncode,20,r.stdout+r.stderr)
        self.assertIn('Module 0 initializer returned 0',r.stdout)
        self.assertIn('first unsupported PS4 import: after-native',r.stdout)

    def test_host_contract_takes_priority_over_native_export(self):
        r=self.run_image(native_package(name='bzQExy189ZI#q#q',native=b'\x0f\x0b'))
        self.assertEqual(r.returncode,20,r.stdout+r.stderr)
        self.assertIn('_init_env returned',r.stdout)
        self.assertIn('first unsupported PS4 import: after-native',r.stdout)

    def test_strict_mode_skips_native_initialization_and_binding(self):
        r=self.run_image(native_package(init=b'\x0f\x0b'), '--strict-imports')
        self.assertEqual(r.returncode,20,r.stdout+r.stderr)
        self.assertIn('first unsupported PS4 import: fixture-native',r.stdout)
        self.assertNotIn('Starting native libc',r.stdout)

    def test_native_metadata_and_bindings_are_validated(self):
        for kwargs,message in [
            ({'binding_address':12288},'invalid native binding'),
            ({'binding_kind':2},'native export kind/range mismatch'),
            ({'lib_flags':4},'native function is not executable'),
            ({'metadata':(4096,8192,4096,8192,32,33,1,256)},'invalid linked module metadata'),
            ({'metadata':(4096,8192,4096,8192,32,4,1,12280)},'unmapped procparam'),
        ]:
            with self.subTest(kwargs=kwargs):
                r=self.run_image(native_package(**kwargs))
                self.assertEqual(r.returncode,1,r.stdout+r.stderr)
                self.assertIn(message,r.stderr)

    def test_failed_native_initializer_does_not_enter_game(self):
        r=self.run_image(native_package(init=b'\xb8\x01\0\0\0\xc3'))
        self.assertEqual(r.returncode,1,r.stdout+r.stderr)
        self.assertIn('module initializer failed',r.stderr)
        self.assertNotIn('Entering original',r.stdout)

    def test_base_relative_address_is_relocated(self):
        # jump via a relative relocation to code at +16, then to an import at +24
        code = b'\xff\x25\x02\0\0\0\x90\x90' + b'\0'*8 + b'\xff\x25\x02\0\0\0\x90\x90'
        r = self.run_image(package(code, [(8, 0, 16, 0), (24, 1, 0, 0)], ['after-relative-jump']))
        self.assertEqual(r.returncode, 20, r.stderr)
        self.assertIn('after-relative-jump', r.stdout)

    def test_out_of_bounds_relocation_is_rejected(self):
        r = self.run_image(package(b'\xc3', [(4092, 0, 0, 0)]))
        self.assertEqual(r.returncode, 1)
        self.assertIn('bad relocation', r.stderr)

    def test_truncated_image_is_rejected(self):
        r = self.run_image(package(b'\xc3')[:-1])
        self.assertEqual(r.returncode, 1)
        self.assertIn('incorrect memory image size', r.stderr)

    def run_with_patch_files(self, data, *patch_files):
        with tempfile.TemporaryDirectory() as tmp:
            options = []
            for n, (base, writes) in enumerate(patch_files):
                path = Path(tmp) / f'patch{n}.bin'
                path.write_bytes(b'BBPATCH2' + struct.pack('<QQ', base, len(writes))
                                 + b''.join(struct.pack('<QQ', offset, len(data)) + data for offset, data in writes))
                options += ['--patches', str(path)]
            return self.run_image(data, *options)

    def test_every_patches_file_is_applied(self):
        # run.py passes bb-probe one --patches file per source (third-party patches, cheats, the
        # 720p patch), each with its own base: all of them reach the image, in the order given.
        # ud2 at 0 becomes two nops (first file); a ud2 written at 2 (second file) then stops it.
        image = package(b'\x0f\x0b')
        only_first = self.run_with_patch_files(image, (0x400000, [(0, b'\x90\x90')]))
        ill_rc = 3 if os.name == 'nt' else 132
        if os.name == 'nt':
            self.assertEqual(only_first.returncode, 3, only_first.stderr)
            fault_marker = 'kind=fault' if 'uncharted-run' in EXE.name else 'Fault:'
            self.assertIn(fault_marker, only_first.stderr)
            self.assertIn('at guest offset 0x2', only_first.stderr)
        else:
            self.assertNotEqual(only_first.returncode, 132)  # the nops run into zeroes (a fault), not the ud2
            self.assertIn('signal 11', only_first.stderr)
        both = self.run_with_patch_files(image, (0x400000, [(0, b'\x90\x90')]), (0, [(2, b'\x0f\x0b')]))
        self.assertEqual(both.returncode, ill_rc, both.stderr)
        self.assertIn('at guest offset 0x2', both.stderr)
        patch_msg = 'Patches: 2 bytes applied' if 'uncharted-run' in EXE.name else 'Patches: 1 writes'
        self.assertEqual(both.stdout.count(patch_msg), 2, both.stdout)
        # the same two files in the other order: the same image
        swapped = self.run_with_patch_files(image, (0, [(2, b'\x0f\x0b')]), (0x400000, [(0, b'\x90\x90')]))
        self.assertIn('at guest offset 0x2', swapped.stderr)

    def test_too_many_patches_files_are_refused(self):
        r = self.run_image(package(b'\xc3'), *(['--patches', 'x'] * 9))
        self.assertIn(r.returncode, (1, 2))
        self.assertIn('too many --patches', r.stderr)

    def test_illegal_instruction_reports_guest_offset(self):
        r = self.run_image(package(b'\x0f\x0b'))
        self.assertEqual(r.returncode, 3 if os.name == 'nt' else 132)
        self.assertIn('at guest offset 0x0', r.stderr)

    def test_runtime_returns_from_verified_init_env(self):
        # Align stack, call _init_env through +32, then tail-jump to unknown +40.
        code = b'\x48\x83\xec\x08\xff\x15\x16\0\0\0\x48\x83\xc4\x08\xff\x25\x14\0\0\0'
        data = package(code, [(32,1,0,0),(40,1,1,0)], ['bzQExy189ZI#q#q','after-init'], 1)
        r = self.run_image(data)
        self.assertEqual(r.returncode,20,r.stderr)
        self.assertIn('first unsupported PS4 import: after-init',r.stdout)
        self.assertIn('_init_env=1',r.stdout)
        strict = self.run_image(data,'--strict-imports')
        self.assertEqual(strict.returncode,20,strict.stderr)
        self.assertIn('first unsupported PS4 import: bzQExy189ZI#q#q',strict.stdout)

    def test_unverified_runtime_stays_disabled(self):
        r = self.run_image(package(b'\xff\x25\x02\0\0\0\x90\x90',[(8,1,0,0)],['bzQExy189ZI#q#q'],0))
        self.assertEqual(r.returncode,20,r.stderr)
        self.assertIn('_init_env=0',r.stdout)

    @unittest.skipUnless(BB_PROBE_EXE.exists(), 'null binding handler guard is bb-probe only')
    def test_null_binding_handler_call_sites_are_guarded(self):
        # The shader-binding call site of #391 at image offset 0: the 17-byte head, then the
        # 1.02 tail (mov rdx,r15; call rcx) or the 1.00 tail (lea rdx,[rbp-0x60]; call rcx).
        # The tail starts at 0x11, where the call to the guard thunk is written.
        head = bytes.fromhex('f6c1017408488b17488b4c11ff0fb67002')
        for name, tail in (('1.02', bytes.fromhex('4c89faffd1')), ('1.00', bytes.fromhex('488d55a0ffd1'))):
            with self.subTest(build=name):
                r = self.run_image(package(head + tail), exe=BB_PROBE_EXE)
                self.assertIn('Shader bindings: null handler guard at 0x11', r.stdout, r.stdout + r.stderr)
                self.assertNotIn('call site not found', r.stdout)
        r = self.run_image(package(b'\xc3'), exe=BB_PROBE_EXE)
        self.assertIn('Shader bindings: null handler call site not found', r.stdout, r.stdout + r.stderr)

    def test_unknown_capabilities_rejected(self):
        r = self.run_image(package(b'\xc3',capabilities=2))
        self.assertEqual(r.returncode,1)
        self.assertIn('unknown runtime capabilities',r.stderr)


if __name__ == '__main__':
    unittest.main()
