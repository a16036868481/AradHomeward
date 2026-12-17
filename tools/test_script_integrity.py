"""Client script regression tests. Set ARAD_PREVIEW81_ZIP to either .81 update.
Optionally set ARAD_PREVIEW82_ZIP to compare the matching release archive.
"""
from collections import Counter
import hashlib
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from test_encounters import mapped, table
from fix_gift_packages import decrypt, encrypt, script_path_number
from pvf_overlay import verify_archive, write_entries, write_legacy_entries
import fix_script_integrity as fix


class ScriptIntegrityTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.before = Path(work.name) / 'before'
        self.after = self.before.with_name('after')
        tree, body = bytearray(), bytearray()
        for path, data in [(b'map/a.map', b'ABCDX'), (b'monster/b.mob', b'1234')]:
            number = script_path_number(path)
            padded = data + b'\xf5' * (-len(data) % 4)
            key = zlib.crc32(padded, number)
            tree += struct.pack('<2I', number, len(path)) + path
            tree += struct.pack('<3I', len(data), key, len(body))
            body += encrypt(padded, key)
        tree += bytes(4 + (-len(tree) % 4))
        key = zlib.crc32(tree, 2)
        self.before.write_bytes(struct.pack('<5I', 0, 1, len(tree), key, 2) + encrypt(tree, key) + body)
        self.edit = {'map/a.map': (b'ABCDX', b'ABCDF')}

    def test_stale_key_survives_ordinary_readback_but_fails_audit(self):
        with mapped(self.before) as pvf:
            self.assertEqual(verify_archive(pvf), 2)
            write_legacy_entries(pvf, self.edit, self.after)
        with mapped(self.after) as pvf:
            self.assertTrue(pvf.classic)
            self.assertEqual(pvf.read('map/a.map'), b'ABCDF')
            with self.assertRaisesRegex(ValueError, 'Invalid script checksum map/a.map'):
                verify_archive(pvf)
            with self.assertRaisesRegex(ValueError, 'Invalid script checksum'):
                write_entries(pvf, {}, self.after.with_suffix('.bad'))

    def test_equal_length_rekey_preserves_padding_and_neighbor(self):
        with mapped(self.before) as old:
            self.assertEqual(write_entries(old, self.edit, self.after), set(self.edit))
            with mapped(self.after) as new:
                self.assertEqual(verify_archive(new), 2)
                self.assertEqual(new.base, old.base)
                self.assertEqual(new.entries['monster/b.mob'], old.entries['monster/b.mob'])
                self.assertEqual(new.data[-4:], old.data[-4:])
                size, key, offset = new.entries['map/a.map']
                self.assertEqual((size, offset), (5, 0))
                self.assertNotEqual(key, old.entries['map/a.map'][1])
                self.assertEqual(decrypt(new.data[new.base:new.base+8], key), b'ABCDF\xf5\xf5\xf5')

    def test_invalid_input_is_rejected_before_writing(self):
        with mapped(self.before) as pvf:
            for edits in ({'map/a.map': (b'ABCDX', b'longer')},
                          {'map/a.map': (b'wrong', b'ABCDF')},
                          {'map/missing': (b'x', b'y')}):
                with self.assertRaises(ValueError):
                    write_entries(pvf, edits, self.after)
            with self.assertRaises(ValueError):
                write_entries(pvf, {}, self.after, repair_counts={'map': 1})
            with self.assertRaises(ValueError):
                fix.write_archive(pvf, fix.SERVER, self.after)
        self.assertFalse(self.after.exists())

    def test_build_rejects_a_repacked_server(self):
        with self.assertRaisesRegex(ValueError, 'server'):
            fix.build_update({}, {}, '0'*40, {fix.SERVER: b'unexpected'}, b'')


@unittest.skipUnless(os.getenv('ARAD_PREVIEW81_ZIP'), 'set ARAD_PREVIEW81_ZIP')
class ReleaseIntegrityTests(unittest.TestCase):
    def test_rebuild_from_preview81(self):
        with tempfile.TemporaryDirectory() as tmp, ZipFile(os.environ['ARAD_PREVIEW81_ZIP']) as z:
            before, after = Path(tmp)/'before', Path(tmp)/'after'
            with z.open(fix.CLIENT) as src, before.open('xb') as dst:
                shutil.copyfileobj(src, dst, 262144)
            with mapped(before) as old:
                with self.assertRaisesRegex(ValueError, 'Invalid script checksum'):
                    verify_archive(old)
                changed = fix.write_archive(old, fix.CLIENT, after)
                self.assertEqual(Counter(k.split('/')[0] for k in changed),
                                 dict(map=63, monster=223, passiveobject=44))
                rooms = table(old, 'map')
                for room in (2405, 2406, 2416, 2420, 11100, 11102, 11103):
                    self.assertIn(rooms[room], changed)
                self.assertTrue(any('/cypher/' in k and k.endswith('.ai') for k in changed))
                with mapped(after) as new:
                    self.assertEqual(verify_archive(new), 145746)
                    self.assertEqual(fix.digest(new.data), fix.CLIENT_SHA)
                    self.assertEqual((len(new.data), new.base), (len(old.data), old.base))
                    self.assertEqual(old.entries.keys(), new.entries.keys())
                    self.assertEqual({k for k in old.entries if old.entries[k] != new.entries[k]}, changed)
                    pos = old.base
                    for path in sorted(changed, key=lambda k: old.entries[k][2]):
                        size, old_key, offset = old.entries[path]
                        start = old.base + offset
                        end = start + ((size + 3) & ~3)
                        self.assertEqual((size, offset), new.entries[path][::2])
                        self.assertEqual(decrypt(old.data[start:end], old_key),
                                         decrypt(new.data[start:end], new.entries[path][1]))
                        for i in range(pos, start, 262144):
                            stop = min(start, i + 262144)
                            self.assertEqual(old.data[i:stop], new.data[i:stop])
                        pos = end
                    for i in range(pos, len(old.data), 262144):
                        self.assertEqual(old.data[i:i+262144], new.data[i:i+262144])
                    with self.assertRaises(ValueError):
                        fix.write_archive(new, fix.CLIENT, after.with_suffix('.twice'))
            library = z.read(fix.LIBRARY)
            updated = fix.update_pin(library, fix.CLIENT_SHA)
            self.assertEqual(updated.replace(bytes.fromhex(fix.CLIENT_SHA),
                                             bytes.fromhex(fix.BASE[fix.CLIENT])), library)
            with z.open(fix.SERVER) as server:
                self.assertEqual(hashlib.file_digest(server, 'sha256').hexdigest(), fix.BASE[fix.SERVER])
            if os.getenv('ARAD_PREVIEW82_ZIP'):
                with ZipFile(os.environ['ARAD_PREVIEW82_ZIP']) as result:
                    self.assertEqual(result.read(fix.LIBRARY), updated)
                    import json
                    metadata = json.loads(result.read('VALIDATION.json'))['scriptIntegrity20261217']
                    for program in fix.PROGRAMS:
                        old_hash = fix.digest(z.read(program))
                        edition = next(k for k, pin in fix.CONTROLLERS.items() if pin == old_hash)
                        self.assertEqual(fix.digest(result.read(program)), metadata['controllerSha256'][edition])
                    for name, expected in [(fix.CLIENT, fix.CLIENT_SHA), (fix.SERVER, fix.BASE[fix.SERVER])]:
                        with result.open(name) as stream:
                            self.assertEqual(hashlib.file_digest(stream, 'sha256').hexdigest(), expected)


if __name__ == '__main__':
    unittest.main()
