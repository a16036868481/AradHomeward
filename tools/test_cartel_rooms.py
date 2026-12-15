"""Regression checks against either shipping update. Set ARAD_PREVIEW77_ZIP."""
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from dungeon_clear_recovery import DungeonClearRecovery, TRACE_ROOMS
from test_southern_dale import mapped
from test_stall_data import clean, resolve, section, strings, validate_graph
from fix_stalls import mob_index
import fix_cartel_rooms as fix


def imported_selectors(pvf):
    """Keep the parent decision type during nested imports. Movement
    decisions return directions, not attack slots. Ignore commented code.
    """
    def text(k):
        return clean(pvf.text(k))

    def load(path, stack):
        if path in stack:
            raise ValueError('AI import cycle: ' + path)
        code = text(path)
        for ref in set(re.findall(r'(?i)\[import ai\]\s*\x60([^\x60]+)\x60', code)):
            sub = resolve(path, ref)
            yield sub
            yield from load(sub, stack | {path})

    actors = set()
    for i, ref in re.findall(r'(?m)^\s*(\d+)\s+\x60([^\x60]+)\x60', text('map/map.lst')):
        if i == '50000' and ref.lower().startswith('random '):
            continue
        room = text(resolve('map/map.lst', ref))
        for group in re.findall(r'(?is)\[monster\](.*?)\[/monster\]', room):
            actors.update(map(int, re.findall(r'(?m)^\s*(\d+)\s', group)))
    mobs = mob_index(pvf)
    checked, errors = 0, set()
    for index in actors:
        for name in (mobs[index], mobs[index][:-4] + '.a12legacy.mob'):
            if name not in pvf.entries:
                continue
            mob = text(name)
            # Some classic scripts start [action list] and end [/attack action].
            table = re.search(r'(?is)\[(?:attack action|action list)\](.*?)\[/(?:attack action|action list)\]', mob)
            attacks = len(strings(table[1])) if table else 0
            delays = len(section(mob, 'cooltime').split())
            for ref in set(strings(section(mob, 'ai pattern'))):
                path = resolve(name, ref)
                if not path.endswith('.ai'):
                    continue
                selector = re.search(r'/(?:event|action)[^/]*\.ai$', path)
                for sub in set(load(path, set())):
                    checked += 1
                    code = text(sub)
                    cd = re.findall(r'(?i)cooltime\(\)\x60\s*(\d+)', code)
                    ids = re.findall(r'(?i)\[return\]\s*(\d+)', code) if selector else []
                    if any(int(n) >= attacks for n in ids) or any(int(n) >= delays for n in cd):
                        errors.add((index, name.endswith('.a12legacy.mob')))
    return len(actors), checked, errors


def velocity_at_frames(code, frames, skipped):
    blocks = re.findall(r'(?s)\[BEHAVIOR\](.*?)\[/BEHAVIOR\]', code)
    triggers = re.findall(r'(?s)\[TRIGGER\](.*?)\[/TRIGGER\]', code)
    vx = vz = height = peak = 0
    for frame, ms in enumerate(frames):
        for trigger in triggers:
            a, b = map(int, re.search(r'\[FRAME\]\s+(\d+)\s+(\d+)', trigger).groups())
            if not a <= frame <= b or frame == skipped:
                continue
            if ('[ZPOS] [<=] 0' in trigger and height > 0) or ('[ZPOS] [>] 0' in trigger and height <= 0):
                continue
            action = blocks[int(re.search(r'\[DO BEHAVIOR\]\s*\[ME\]\s+(\d+)', trigger)[1])]
            axes = dict(re.findall(r'\[([XZ]) AXIS\]\s*(-?\d+)', action))
            vx, vz = int(axes.get('X', vx)), int(axes.get('Z', vz))
        height = max(0, height + vz * ms / 1000)
        if height == 0:
            vz = 0
        peak = max(height, peak)
    return vx, vz, height, peak


class RoomTraceTests(unittest.TestCase):
    def test_changed_input_rejected(self):
        for path in (*fix.TARGETS, 'other.mob'):
            with self.assertRaises(ValueError):
                fix.patch_entry(path, b'unknown')

    @staticmethod
    def enter(state, dungeon, room, ids):
        state.observe(28, struct.pack('<H4B', dungeon, 2, 0, 5, 3))
        head = struct.pack('<BBIBBHB', 2, 2, 123, 0, 1, room, len(ids))
        body = b''.join(struct.pack('<HIHHBBBB', 0, 0, uid, 61303, 50, 0, 0, 0) for uid in ids)
        state.observe(29, head + body + bytes(6))

    def test_notices_cannot_unlock_rooms_or_settle_boss(self):
        for dg, room in TRACE_ROOMS:
            state = DungeonClearRecovery()
            with self.assertLogs('dnf60.bridge') as logs:
                self.enter(state, dg, room, range(1, 8))
                state.observe(30, b'')
                for uid in (2, 2, 42, 4, 5, 7, 3, 6, 1):
                    self.assertIsNone(state.observe(38, struct.pack('<HI', uid, 0)))
                self.assertFalse(state.trace_roster)
                self.assertEqual(sum('death=' in s for s in logs.output), 7)
                self.assertIn('remaining=0', logs.output[-1])
            self.assertFalse(state.dead or state.ticket or state.boss_uid)
            state.observe(29, b'')
            self.assertFalse(state.trace_map)

    def test_wrong_map_duplicate_and_truncated_notices(self):
        state = DungeonClearRecovery()
        for dg, ids in ((61, [1]), (60, [1, 1]), (60, [65535])):
            self.enter(state, dg, 11118, ids)
            self.assertFalse(state.trace_map)
        self.enter(state, 60, 11118, [1])
        state.observe(38, b'\1\0')
        self.assertEqual(len(state.trace_roster), 1)
        state.observe(29, struct.pack('<BBIBBHB', 2, 2, 1, 0, 1, 11118, 7) + bytes(2))
        self.assertFalse(state.trace_roster or state.trace_map)
        self.enter(state, 60, 11118, [2])
        state.observe(31, b'')
        self.assertFalse(state.trace_roster or state.trace_map)


@unittest.skipUnless(os.getenv('ARAD_PREVIEW77_ZIP'), 'supply a preview.77 update')
class CartelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.pairs = []
        with ZipFile(os.environ['ARAD_PREVIEW77_ZIP']) as archive:
            cls.library = archive.read(fix.LIBRARY)
            for name, label in ((fix.CLIENT, 'client'), (fix.SERVER, 'server')):
                before, after = cls.root/(label+'.pvf'), cls.root/(label+'.patched.pvf')
                with archive.open(name) as src, before.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 262144)
                with mapped(before) as pvf:
                    fix.write_archive(pvf, name, after)
                cls.pairs.append((before, after))

    def test_only_reviewed_entries_changed(self):
        client = {}
        for before, after in self.pairs:
            with mapped(before) as old, mapped(after) as new:
                self.assertEqual(len(old.data), len(new.data))
                pos = 0
                for path in sorted(fix.TARGETS, key=lambda k: old.entries[k][2]):
                    size, _, offset = old.entries[path]
                    start = old.base + offset
                    for i in range(pos, start, 262144):
                        end = min(i + 262144, start)
                        self.assertTrue(old.data[i:end] == new.data[i:end])
                    actual = new.read(path)
                    self.assertEqual(actual, fix.patch_entry(path, old.read(path)))
                    self.assertEqual(actual, client.setdefault(path, actual))
                    pos = start + ((size + 3) & ~3)
                for i in range(pos, len(old.data), 262144):
                    self.assertTrue(old.data[i:i+262144] == new.data[i:i+262144])
                if before.name == 'client.pvf':
                    sha = fix.digest(new.data)
                    library = fix.update_pin(self.library, sha)
                    self.assertEqual(library.count(bytes.fromhex(sha)), 1)
                    self.assertEqual(library.replace(bytes.fromhex(sha), bytes.fromhex(fix.BASE[fix.CLIENT])),
                                     self.library)

    def test_action_graph_before_and_after(self):
        for before, after in self.pairs:
            with mapped(before) as pvf:
                self.assertEqual(imported_selectors(pvf), (491, 76, {(61303, True), (61304, False), (61323, True)}))
            with mapped(after) as pvf:
                self.assertEqual(imported_selectors(pvf), (491, 76, set()))
                self.assertEqual(validate_graph(pvf), (1484, 491, 786, 1758))

    def test_legacy_and_native_action_dependencies(self):
        with mapped(self.pairs[0][1]) as pvf:
            mobs = mob_index(pvf)
            for idx, count in ((61303, 4), (61321, 2), (61323, 2)):
                path = mobs[idx]
                alias = path[:-4] + '.a12legacy.mob'
                old, new = (clean(pvf.text(x)) for x in (path, alias))
                self.assertIn(alias.encode(), self.library)
                self.assertIn(path.encode(), self.library)
                actions = strings(section(new, 'attack action'))
                self.assertEqual(actions, strings(section(old, 'attack action')))
                self.assertEqual(len(set(actions)), count)
                self.assertEqual(len(strings(section(new, 'attack info'))), count)
                self.assertEqual(len(section(new, 'cooltime').split()), count)
                for i, ref in enumerate(actions):
                    act = resolve(path, ref)
                    code = clean(pvf.text(act))
                    for item in strings(code):
                        if item.lower().endswith(('.ani', '.ptl')):
                            self.assertIn(resolve(act, item), pvf.entries)
                    if idx == 61303:
                        self.assertEqual(re.findall(r'\[INDEX\]\s+(\d+)', code), [str(8000 + i)])
                        self.assertNotIn('[RANDOM]', code)
            self.assertNotIn('[BEHAVIOR]', clean(pvf.text(fix.SCARECROW)))
            self.assertIn('SCARECROW_BOUND', clean(pvf.text(fix.SCARECROW)))

    def test_obstacle_clearance_and_rosters(self):
        before, after = self.pairs[0]
        with mapped(before) as old, mapped(after) as pvf:
            for path in fix.ROOMS:
                rows = lambda src: [line.split() for line in section(clean(src.text(path)), 'monster').splitlines()
                                    if line.strip()]
                orig, new = rows(old), rows(pvf)
                self.assertEqual(len(new), 7)
                self.assertEqual(orig[2:], new[2:])
                for i in range(2):
                    self.assertEqual(orig[i][:4] + orig[i][5:], new[i][:4] + new[i][5:])
                tile = strings(section(clean(pvf.text(path)), 'tile'))[1]
                grid = clean(pvf.text(resolve(path, tile))).split('[pass type]')[1].split()
                first = grid.index('0') // 14 * 16
                self.assertEqual(first, 240)
                sacks = [int(line.split()[2]) for line in section(clean(pvf.text(path)), 'passive object').splitlines()
                         if line.strip().startswith('8056 ')]
                self.assertLess(int(orig[0][4]) - 5, first)
                for row in new[:2]:
                    self.assertGreaterEqual(int(row[4]) - 8, first)
                    self.assertLess(int(row[4]) + 8, min(sacks) - 40)
            mob = clean(pvf.text(fix.MCGEE))
            self.assertIn('action/ComeIn2.act', mob)
            self.assertNotIn('action/comeIn.act', mob)
            self.assertNotIn('[SET ACTION]', clean(pvf.text(resolve(fix.MCGEE, 'action/ComeIn2.act'))))
            self.assertEqual(section(mob, 'cooltime').split()[1:3], ['10000', '2000'])
            for name in ('independent drop', 'item'):
                self.assertEqual(section(mob, name).split(), section(clean(old.text(fix.MCGEE)), name).split())
            for path in ('map/groznyoutside/grozny02.map', 'map/groznyoutside/grozny02dialog.map'):
                actors = section(clean(pvf.text(path)), 'monster').split()
                self.assertEqual((actors.count('61320'), actors.count('61321')), (5, 2))

    def test_aircrow_complete_and_skipped_frames(self):
        with mapped(self.pairs[0][0]) as old, mapped(self.pairs[0][1]) as pvf:
            for path, count in ((fix.DASH, 9), (fix.WIND, 7)):
                code = clean(pvf.text(path))
                self.assertNotRegex(code, r'\[SET SPEED\]\s*\[/SET SPEED\]')
                clip = pvf.read(resolve(path, strings(code)[0]))
                times = [int.from_bytes(v, 'little') for v in re.findall(rb'\x0c\x00(.{2})\x00\x00', clip, re.S)]
                self.assertEqual((len(times), int.from_bytes(clip[:2], 'little')), (count, count))
                if path == fix.WIND:
                    self.assertEqual(velocity_at_frames(clean(old.text(path)), times, -1)[0], -500)
                    self.assertEqual(code.count('[INDEX] 8059'), 1)
                for scale in (0.75, 1, 1.5, 2):
                    for skip in range(-1, count):
                        result = velocity_at_frames(code, [ms*scale for ms in times], skip)
                        self.assertEqual(result[:3], (0, 0, 0))
                        self.assertLessEqual(result[3], 90)
                        if skip == -1 and path == fix.DASH:
                            self.assertGreater(result[3], 0)


if __name__ == '__main__':
    unittest.main()
