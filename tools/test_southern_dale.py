"""Southern Dale regression checks. Set ARAD_PREVIEW76_ZIP to either .76 update."""
from contextlib import contextmanager
from itertools import product
import mmap
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from assets import Pvf
from test_stall_data import clean, resolve, section, strings, validate_graph
from fix_stalls import mob_index
import fix_southern_dale as fix


@contextmanager
def mapped(path):
    with path.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        with patch.object(Path, 'read_bytes', return_value=data):
            pvf = Pvf(path)
        yield pvf


def step(code, frame, height, velocity, target):
    """Evaluate the reviewed self-motion conditions only. No simulated gravity."""
    actions = re.findall(r'(?s)\[BEHAVIOR\](.*?)\[/BEHAVIOR\]', code)
    for gate in re.findall(r'(?s)\[TRIGGER\](.*?)\[/TRIGGER\]', code):
        window = re.search(r'\[FRAME\]\s+(\d+)\s+(\d+)', gate)
        if window and not int(window[1]) <= frame <= int(window[2]):
            continue
        checks = re.findall(r'\[(ZPOS|ZSPEED)\]\s*\[([<>]=?)\]\s*(-?\d+)', gate)
        def passed(test):
            var, op, cutoff = test
            a, b = (height if var == 'ZPOS' else velocity), int(cutoff)
            return {'<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b}[op]
        if not all(map(passed, checks)):
            continue
        who, idx = re.findall(r'\[DO BEHAVIOR\]\s*\[(ME|TARGET)\]\s*(\d+)', gate)[0]
        if who == 'TARGET' and target is None:
            continue
        action = actions[int(idx)]
        if '[TELEPORT]' in action:
            height = target + int(re.search(r'\[POS\]\s*-85\s+0\s+(\d+)', action)[1])
        z = re.search(r'\[Z AXIS\]\s*(-?\d+)', action)
        if z:
            velocity = int(z[1])
        switch = re.search(r'\[SET ACTION\]\s*\[ATTACK\]\s*(\d+)\s*\[NOW\]', action)
        if switch:
            return height, velocity, int(switch[1])
    return height, velocity, None


def exercise(texts, timings, entry, target, scale, skip, rounds=3):
    """One pass per animation frame, using elapsed milliseconds from the native clips."""
    z = speed = peak = transitions = 0
    for _ in range(rounds):
        path = entry
        for _ in range(2):
            for frame, ms in enumerate(timings[path]):
                change = None
                if (path, frame) != skip:
                    z, speed, change = step(texts[path], frame, z, speed, target)
                if change is not None:
                    transitions += 1
                    path = {3: fix.LAND, 4: fix.SLAM}[change]
                    break
                z = max(0, z + speed * ms * scale / 1000)
                peak = max(z, peak)
                if z == 0 and speed < 0:
                    speed = 0
            else:
                break
    return z, speed, peak, transitions


class GuardTests(unittest.TestCase):
    def test_unknown_entries_rejected(self):
        for name in (*fix.TARGETS, 'other.act'):
            with self.assertRaises(ValueError):
                fix.patch_action(name, b'unrelated data')
        with self.assertRaises(ValueError):
            fix.update_pin(b'unrelated library', '0'*64)


@unittest.skipUnless(os.getenv('ARAD_PREVIEW76_ZIP'), 'supply a preview.76 update')
class SouthernDaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.codes = {}
        cls.timings = {}
        with ZipFile(os.environ['ARAD_PREVIEW76_ZIP']) as archive:
            cls.library = archive.read(fix.LIBRARY)
            for name, label in ((fix.CLIENT, 'client'), (fix.SERVER, 'server')):
                before = cls.root / (label + '.pvf')
                after = cls.root / (label + '.patched.pvf')
                with archive.open(name) as src, before.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 262144)
                with mapped(before) as pvf:
                    fix.write_archive(pvf, name, after)
                    if name == fix.CLIENT:
                        cls.old = {k: clean(pvf.text(k)) for k in fix.TARGETS}
                with mapped(after) as pvf:
                    cls.codes[label] = {k: clean(pvf.text(k)) for k in fix.TARGETS}
                    for k, code in cls.codes[label].items():
                        ani = resolve(k, strings(code)[0])
                        data = pvf.read(ani)
                        # These clips have 16-bit delays in 32-bit fields.
                        # A sprite index of 12 is followed by offsets, not a delay.
                        times = [int.from_bytes(t, 'little') for t in
                                 re.findall(rb'\x0c\x00(.{2})\x00\x00', data, re.S)]
                        if len(times) != int.from_bytes(data[:2], 'little'):
                            raise ValueError('Unexpected animation layout')
                        cls.timings[k] = times
        cls.new = cls.codes['client']

    def test_only_target_entries_changed(self):
        self.assertEqual(self.new, self.codes['server'])
        for label in self.codes:
            with mapped(self.root/(label+'.pvf')) as old, mapped(self.root/(label+'.patched.pvf')) as new:
                pos = 0
                self.assertEqual(len(old.data), len(new.data))
                for path in sorted(fix.TARGETS, key=lambda k: old.entries[k][2]):
                    size, _, offset = old.entries[path]
                    start = old.base + offset
                    for i in range(pos, start, 262144):
                        end = min(i + 262144, start)
                        self.assertTrue(old.data[i:end] == new.data[i:end])
                    self.assertEqual(new.read(path), fix.patch_action(path, old.read(path)))
                    pos = start + ((size + 3) & ~3)
                for i in range(pos, len(old.data), 262144):
                    self.assertTrue(old.data[i:i+262144] == new.data[i:i+262144])
                if label == 'client':
                    fingerprint = bytes.fromhex(fix.digest(new.data))
                    lib = fix.update_pin(self.library, fingerprint.hex())
                    self.assertEqual(lib.count(fingerprint), 1)
                    self.assertEqual(lib.replace(fingerprint, bytes.fromhex(fix.BASE[fix.CLIENT])), self.library)

    def test_room_profiles_and_dependencies(self):
        for label in self.codes:
            with mapped(self.root/(label+'.patched.pvf')) as pvf:
                self.assertEqual(validate_graph(pvf), (1484, 491, 786, 1760))
                maps = clean(pvf.text('map/map.lst'))
                ref, = re.findall(r'(?m)^\s*12006\s+\x60([^\x60]+)\x60', maps)
                room = clean(pvf.text(resolve('map/map.lst', ref)))
                self.assertEqual(section(room, 'dungeon').strip(), '100')
                self.assertEqual(sorted(int(n) for n in re.findall(
                    r'(?m)^\s*(\d+)[^\n]*\[boss\]', section(room, 'monster'))), [61007, 61153, 61424])
                profiles = mob_index(pvf)
                for mob, jumps in [(56419, [fix.PREPARE, fix.SLAM]), (61153, [fix.PREPARE, fix.SLAM]),
                                   (61424, [fix.LAND, fix.DASH])]:
                    profile = profiles[mob]
                    slots = strings(section(clean(pvf.text(profile)), 'attack action'))
                    self.assertEqual([resolve(profile, s) for s in slots[3:5]], jumps)

    def test_original_animation_sound_and_effects(self):
        for k in fix.TARGETS:
            self.assertEqual(section(self.old[k], 'MOTION').split(), section(self.new[k], 'MOTION').split())
            for lo, hi in re.findall(r'\[FRAME\]\s+(\d+)\s+(\d+)', self.new[k]):
                self.assertTrue(0 <= int(lo) <= int(hi) < len(self.timings[k]))
            pattern = r'(?s)\[CREATE PASSIVEOBJECT\](.*?)\[/CREATE PASSIVEOBJECT\]'
            self.assertEqual([s.split() for s in re.findall(pattern, self.old[k])],
                             [s.split() for s in re.findall(pattern, self.new[k])])

    def test_evasion_clearance(self):
        # Static collision check for room 12006. Use each entire [width] as
        # padding, so that both the centre and footprint stay on open ground.
        def width(code):
            match = re.search(r'\[width\]\s+(\d+)\s+(\d+)', code)
            return int(match[1]), int(match[2])

        def bounds(code):
            region = re.search(r'\[POS\]\s+\[RANDOM\]\s+(\d+)\s+(\d+)\s+'
                               r'\[RANDOM\]\s+(\d+)\s+(\d+)\s+0\b', code)
            return tuple(map(int, region.groups()))

        for label in self.codes:
            with mapped(self.root/(label+'.patched.pvf')) as pvf:
                def lookup(group):
                    path = group + '/' + group + '.lst'
                    return {int(i): resolve(path, name) for i, name in
                            re.findall(r'(?m)^[ \t]*(\d+)\s+\x60([^\x60]+)\x60', clean(pvf.text(path)))}

                room_path = lookup('map')[12006]
                room = clean(pvf.text(room_path))
                tiles = strings(section(room, 'tile'))
                self.assertEqual(len(tiles), 5)
                obstacles = []
                for tile, name in enumerate(tiles):
                    grid = clean(pvf.text(resolve(room_path, name))).split('[pass type]')[1].split()
                    self.assertEqual(len(grid), 14 * 30)
                    for i, cell in enumerate(grid):
                        if cell != '0':
                            x, y = (tile * 14 + i % 14) * 16, i // 14 * 16
                            obstacles.append((x, x+15, y, y+15))
                static = lookup('passiveobject')
                for line in section(room, 'passive object').strip().splitlines():
                    obj, x, y, z = map(int, line.split())
                    code = clean(pvf.text(static[obj]))
                    if '[do not pass]' in code:
                        dx, dy = width(code)
                        obstacles.append((x-dx, x+dx, y-dy, y+dy))
                mob = mob_index(pvf)[61424]
                definition = clean(pvf.text(mob))
                w, h = width(definition)
                actions = strings(section(definition, 'attack action'))
                self.assertEqual([resolve(mob, a) for a in actions[5:7]], [fix.RIGHT, fix.LEFT])

                def overlaps(region):
                    x1, x2, y1, y2 = region
                    return any(x1-w <= r and x2+w >= l and y1-h <= b and y2+h >= t
                               for l, r, t, b in obstacles)

                for k in (fix.LEFT, fix.RIGHT):
                    before, after = bounds(self.old[k]), bounds(self.codes[label][k])
                    self.assertTrue(overlaps(before))
                    self.assertFalse(overlaps(after))
                    self.assertTrue(0 < after[0] < after[1] < 1120)
                    self.assertEqual(after[3]-after[2], before[3]-before[2])
                    self.assertEqual(after[1] < 560, k == fix.LEFT)
                    self.assertIn('[USE MAP POS]', self.codes[label][k])

    def test_evasion_interrupts_ascent(self):
        for k in (fix.LEFT, fix.RIGHT):
            self.assertEqual(step(self.new[k], 0, 0, 0, None), (0, 0, None))
            self.assertLess(step(self.new[k], 0, 80, 320, None)[1], 0)
            self.assertLess(step(self.new[k], 3, 80, 320, None)[1], 0)

    def test_windup_interrupted_before_handoff(self):
        self.assertEqual(step(self.old[fix.PREPARE], 1, 0, 0, None)[1], 1000)
        self.assertNotIn('[Z AXIS]', self.new[fix.PREPARE])
        self.assertEqual(step(self.new[fix.PREPARE], 2, 0, 0, None), (0, 0, 4))
        self.assertGreater(exercise(self.old, self.timings, fix.PREPARE, None, 1, None, 1)[0], 0)

    def test_airborne_reentry_does_not_add_lift(self):
        for path, frame in ((fix.SLAM, 0), (fix.DASH, 1)):
            self.assertLessEqual(step(self.new[path], frame, 30, 0, None)[1], 0)
            self.assertLess(step(self.new[path], frame, 100, 100, None)[1], 0)
        self.assertEqual(step(self.new[fix.DASH], 3, 10, 320, None), (10, -500, 3))
        self.assertEqual(step(self.new[fix.DASH], 3, 10, 320, 0), (0, -500, 3))

    def test_repeated_cycles_and_skipped_frames(self):
        for entry, follow in ((fix.PREPARE, fix.SLAM), (fix.DASH, fix.LAND)):
            skips = [None] + [(k, f) for k in (entry, follow) for f in range(len(self.timings[k]))]
            for target, scale, skip in product((None, 0, 60), (0.75, 1, 1.5, 2), skips):
                with self.subTest(entry=entry, target=target, scale=scale, skip=skip):
                    z, speed, peak, changes = exercise(self.new, self.timings, entry, target, scale, skip)
                    self.assertEqual((z, speed), (0, 0))
                    self.assertLessEqual(changes, 3)
                    if skip is None:
                        self.assertEqual(changes, 3)
                        self.assertGreater(peak, 0)


if __name__ == '__main__':
    unittest.main()
