"""Verify Odesa effects against ARAD_PREVIEW75_ZIP (either cumulative update)."""
import os
from pathlib import Path
import re
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from test_stall_data import clean, read_pvf, resolve, section, strings, validate_graph
from fix_odesa import HIT, LEGACY
from fix_stalls import mob_index
import fix_odesa_attack as fix

ROOMS = {11111: 3, 11112: 8, 11113: 8, 11114: 5, 11115: 4,
         11120: 2, 11121: 1, 11122: 1, 11123: 2}


class InputTests(unittest.TestCase):
    def test_reject_unknown_action_or_data(self):
        for path in (HIT, fix.ATTACK, fix.BROKEN):
            with self.assertRaises(ValueError):
                fix.compact_action(path, b'unknown', b'')
        with self.assertRaises(ValueError):
            fix.repair_resources(None, None, dict.fromkeys(fix.BASE, b''))


@unittest.skipUnless(os.getenv('ARAD_PREVIEW75_ZIP'), 'supply a preview.75 update')
class AttackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(os.environ['ARAD_PREVIEW75_ZIP']) as z:
            cls.before = {k: z.read(k) for k in fix.BASE}
        cls.after = fix.repair_resources(read_pvf(cls.before[fix.CLIENT]),
                                         read_pvf(cls.before[fix.SERVER]), cls.before)
        cls.archives = [read_pvf(cls.after[name]) for name in (fix.CLIENT, fix.SERVER)]

    def test_only_two_entries_change(self):
        for name, pvf in zip((fix.CLIENT, fix.SERVER), self.archives):
            before = memoryview(self.before[name])
            after = memoryview(self.after[name])
            pos = 0
            for path in sorted(fix.TARGETS, key=lambda k: pvf.entries[k][2]):
                size, _, offset = pvf.entries[path]
                start = pvf.base + offset
                self.assertTrue(before[pos:start] == after[pos:start])
                self.assertEqual(len(pvf.read(path)), size)
                self.assertNotEqual(fix.digest(pvf.read(path)), fix.TARGETS[path])
                pos = start + ((size + 3) & ~3)
            self.assertTrue(before[pos:] == after[pos:])
        for path in fix.TARGETS:
            self.assertEqual(self.archives[0].read(path), self.archives[1].read(path))

    def test_preserve_profiles_and_damage_fix(self):
        for pvf in self.archives:
            normal = mob_index(pvf)[61306]
            for path in (normal, LEGACY):
                slots = strings(section(clean(pvf.text(path)), 'attack action'))
                self.assertEqual(resolve(path, slots[0]), fix.ATTACK)
            change = fix.LAUNCHER + 'action/break.act'
            self.assertIn(fix.BROKEN, [resolve(change, s) for s in strings(clean(pvf.text(change)))])
            self.assertNotIn('[SET ACTION]', clean(pvf.text(HIT)).upper())

    def test_single_stage_effect(self):
        for pvf in self.archives:
            for path in fix.TARGETS:
                text = clean(pvf.text(path))
                self.assertEqual(text.count('[CREATE PASSIVEOBJECT]'), 1)
                self.assertRegex(text, r'\[INDEX\]\s+8005\b')
                self.assertNotRegex(text.lower(), r'8171|8174|8030|smoke\.ani')
                self.assertRegex(text, r'\[FRAME\]\s+1\s+1\s+\[DO BEHAVIOR\]\s+\[ME\]\s+0')
                motion, = [s for s in strings(text) if s.lower().endswith('.ptl')]
                self.assertEqual(resolve(path, motion), fix.MOTION)
                for fn in strings(text):
                    if fn.lower().endswith('.ani'):
                        self.assertIn(resolve(path, fn), pvf.entries)
            trajectory = clean(pvf.text(fix.MOTION))
            self.assertRegex(trajectory, r'\[life time\]\s+1500\b')
            self.assertIn('[vanish]', trajectory)
            objects = clean(pvf.text('passiveobject/passiveobject.lst'))
            obj, = re.findall(r'(?m)^[ \t]*8005\s+\x60([^\x60]+)\x60', objects)
            self.assertEqual(resolve('passiveobject/passiveobject.lst', obj), fix.OBJECT)
            for ref in strings(clean(pvf.text(fix.OBJECT))):
                if ref.lower().endswith(('.act', '.atk')):
                    path = resolve(fix.OBJECT, ref)
                    self.assertIn(path, pvf.entries)
                    if path.endswith('.act'):
                        action = clean(pvf.text(path))
                        self.assertNotIn('[CREATE PASSIVEOBJECT]', action.upper())
                        for fn in strings(action):
                            self.assertIn(resolve(path, fn), pvf.entries)

    def test_rooms_and_action_references(self):
        for pvf in self.archives:
            self.assertEqual(validate_graph(pvf), (1484, 491, 786, 1760))
            counts = {}
            maps = clean(pvf.text('map/map.lst'))
            for idx, ref in re.findall(r'(?m)^[ \t]*(\d+)\s+\x60([^\x60]+)\x60', maps):
                path = resolve('map/map.lst', ref)
                if path not in pvf.entries:
                    continue
                blocks = re.findall(r'(?si)\[monster\](.*?)\[/monster\]', clean(pvf.text(path)))
                count = sum(len(re.findall(r'(?m)^\s*61306\s', block)) for block in blocks)
                if count:
                    counts[int(idx)] = count
            self.assertEqual(counts, ROOMS)

    def test_data_fingerprint(self):
        old = bytes.fromhex(fix.BASE[fix.CLIENT])
        new = bytes.fromhex(fix.digest(self.after[fix.CLIENT]))
        self.assertTrue(self.after[fix.LIBRARY] == self.before[fix.LIBRARY].replace(old, new, 1))
        self.assertEqual(self.after[fix.LIBRARY].count(new), 1)
        self.assertNotIn(old, self.after[fix.LIBRARY])


if __name__ == '__main__':
    unittest.main()
