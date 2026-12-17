"""Run with ARAD_PREVIEW82_ZIP pointing to the public cumulative update."""
from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import unittest
from zipfile import ZipFile

from test_encounters import (audit, mapped, mob_index, normalized, resolve, section,
                             strings, table, validate_graph)
import fix_dale_combos as fix
from pvf_overlay import verify_archive


def self_restarts(pv):
    @lru_cache(maxsize=512)
    def read(path):
        return normalized(pv, path)

    result = set()
    for monster, current in mob_index(pv).items():
        for path in (current, current[:-4] + '.a12legacy.mob'):
            if path not in pv.entries:
                continue
            profile = read(path)
            slots = strings(section(profile, 'attack action') or section(profile, 'action list'))
            for slot, name in enumerate(slots):
                if name.endswith('.act'):
                    act = read(resolve(path, name))
                    pattern = rf'\[set action\]\s*\[attack\]\s*{slot}\s*\[now\]'
                    if '[on attacksuccess]' in act and re.search(pattern, act):
                        result.add((monster, slot))
    return result


class DaleTests(unittest.TestCase):
    def test_reject_unknown(self):
        for key in fix.ORIGINALS:
            with self.assertRaises(ValueError):
                fix.patch_entry(key, b'unknown')
        with self.assertRaises(ValueError):
            fix.build_update({}, {}, '0'*40, {fix.SERVER: b'unrecognized'})

    @unittest.skipUnless(os.environ.get('ARAD_PREVIEW82_ZIP'), 'needs preview.82')
    def test_portable_data(self):
        with tempfile.TemporaryDirectory() as folder:
            before, after = (Path(folder)/x for x in ['stock.pvf', 'candidate.pvf'])
            with ZipFile(os.environ['ARAD_PREVIEW82_ZIP']) as z:
                with z.open(fix.CLIENT) as source, before.open('xb') as dest:
                    shutil.copyfileobj(source, dest, 262144)
                library = z.read(fix.LIBRARY)
            with mapped(before) as old:
                self.assertEqual(self_restarts(old), {(61400, 1), (61116, 4)})
                changed = fix.write_archive(old, fix.CLIENT, after)
                self.assertEqual(changed, set(fix.ORIGINALS))
                with mapped(after) as new:
                    self.assertEqual(fix.digest(new.data), fix.CLIENT_SHA)
                    self.assertEqual(verify_archive(new), 145746)
                    self.assertEqual(old.entries.keys(), new.entries.keys())
                    self.assertEqual({p for p in new.entries if old.entries[p] != new.entries[p]}, changed)
                    self.assertEqual(self_restarts(new), set())
                    for path in changed:
                        self.assertEqual(old.entries[path][::2], new.entries[path][::2])
                        raw = new.read(path)
                        with self.assertRaises(ValueError):
                            fix.patch_entry(path, raw)
                        if not path.endswith('.ani'):
                            continue
                        marker = struct.pack('<HI', 12, 100)
                        self.assertEqual(raw.count(marker), 2)
                        self.assertEqual(raw.replace(marker, struct.pack('<HI', 12, 10000)), old.read(path))
                        self.assertTrue(raw.endswith(struct.pack('<HI', 12, 500)))
                    opener = fix.BELIEVER + 'action/attack2.act'
                    self.assertIn('[set action] [attack] 1 [now]', normalized(new, opener))
                    for path in (fix.DOWN, fix.MOVE, fix.FINISHER):
                        self.assertTrue(new.read(path).rstrip().endswith(b'[/MOTION]'))
                        self.assertTrue(old.read(path).startswith(new.read(path).rstrip()))
                    release = normalized(new, fix.RELEASE)
                    self.assertEqual(release.count('[behavior]'), 3)
                    self.assertIn('[attackrect] [reset]', release)
                    self.assertIn('[z axis] 100', release)
                    self.assertIn('[set pos force]', release)
                    self.assertNotIn('[on attacksuccess]', release)
                    maps = table(new, 'map')
                    rooms = {12000: 15, 12001: 11, 12010: 11, 12011: 11, 12002: 10,
                             12004: 16, 12006: 3, 12007: 10, 12008: 9}
                    for room, count in rooms.items():
                        roster = section(normalized(new, maps[room]), 'monster').strip().splitlines()
                        self.assertEqual(len(roster), count)
                    self.assertEqual(audit(self, new)['mob'], 1217)
                    self.assertEqual(validate_graph(new), (1484, 491, 786, 1758))
            paired = fix.update_pin(library, fix.CLIENT_SHA)
            self.assertEqual(paired.replace(bytes.fromhex(fix.CLIENT_SHA), bytes.fromhex(fix.BASE[fix.CLIENT])), library)


if __name__ == '__main__':
    unittest.main()
