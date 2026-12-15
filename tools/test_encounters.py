"""Run on each portable update with ARAD_PREVIEW78_ZIP set to its local path."""
from collections import Counter
from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from test_cartel_rooms import imported_selectors
from test_southern_dale import mapped
from test_stall_data import clean, resolve, section, strings, validate_graph
from fix_stalls import mob_index
import fix_encounters as fix


def normalized(pvf, path):
    return '\n'.join(' '.join(line.split()) for line in clean(pvf.text(path)).lower().splitlines()
                     if line.strip())


def table(pvf, name):
    key = name + '/' + name + '.lst'
    return {int(index): resolve(key, entry) for index, entry in
            re.findall(r'(?m)^[ \t]*(\d+)\s+\x60([^\x60]+)\x60', clean(pvf.text(key)))}


def linked(pvf, key, target):
    path = resolve(key, target)
    return path if path in pvf.entries else target.replace('\\', '/')


def clip_length(pvf, key, text):
    base = re.search(r'\[base ani\]\s*\x60([^\x60]+)\x60', text)
    if not base:
        return None  # motionless dispatch or actor-owned animation
    clip = linked(pvf, key, base[1])
    return int.from_bytes(pvf.read(clip)[:2], 'little')


def check_action(test, pvf, key, text, mobs, objects, pending):
    # Trigger enable commands address a different table from behavior calls.
    # LOAD TARGET stores its target key before the local behavior index.
    commands = re.sub(r'\[trigger\]\s*\[(?:attack|custom|down|damage|move|stand|sit|wait|attack success)\]'
                      r'\s*(?:-?\d+\s*){1,2}\[(?:off|on|reset)\]', '', text)
    test.assertLessEqual(text.count('[base ani]'), 1, key)
    gates = commands.count('[/trigger]')
    test.assertEqual(len(re.findall(r'\[trigger\](?!\s*\d+)', commands)), gates, key)
    for number in re.findall(r'\[trigger\]\s*(\d+)\s*\[(?:on|off|reset)\]', commands):
        test.assertLess(int(number), gates, key)
    for name in ('motion', 'sub ani', 'behavior', 'checkup', 'is index', 'is team',
                 'summon monster', 'create passiveobject', 'set speed', 'is object type'):
        test.assertEqual(text.count('[' + name + ']'), text.count('[/' + name + ']'), (key, name))
    count = text.count('[/behavior]')
    for value in re.findall(r'\[(?:direct )?do behavior\]\s*(?:\[load target\]\s*\d+|\[(?!load target)[^]]+\])'
                            r'\s*(\d+)', text):
        test.assertLess(int(value), count, key)
    for values in re.findall(r'\[do behavior\]\s*\[[^]]+\]\s*\[random select\]([\s\d]+)', text):
        for value in values.split():
            test.assertLess(int(value), count, key)
    for value in re.findall(r'\[(?:summon|create) monster\]\s*\[index\]\s*(\d+)', text):
        test.assertIn(int(value), mobs, key)
    for value in re.findall(r'\[create passiveobject\]\s*\[index\]\s*(\d+)', text):
        test.assertIn(int(value), objects, key)
        pending.add(objects[int(value)])
    for low, high in re.findall(r'\[random\]\s*(-?\d+)\s+(-?\d+)', text):
        test.assertLessEqual(int(low), int(high), key)
    frames = clip_length(pvf, key, text)
    if frames is None:
        return
    for start, end in re.findall(r'\[frame\]\s*(-?\d+)\s+(-?\d+)', text):
        test.assertTrue(0 <= int(start) <= int(end) < frames, (key, start, end, frames))
    for value in re.findall(r'\[set frame\]\s*(\d+)', text):
        test.assertLess(int(value), frames, key)
    for kind in ('sound', 'speech'):
        for line in section(text, kind).splitlines():
            cue = re.search(r'(?:\x60|>)\s*(-?\d+)(?:\s|$)', line)
            if cue:
                test.assertLess(int(cue[1]), frames, (key, line))


def audit(test, pvf):
    @lru_cache(maxsize=600)
    def read(key):
        return normalized(pvf, key)

    mobs, objects = mob_index(pvf), table(pvf, 'passiveobject')
    test.assertEqual(len(mobs), 838)
    pending = set(mobs.values())
    for path in mobs.values():
        other = path[:-4] + '.a12legacy.mob'
        if other in pvf.entries:
            pending.add(other)
    for path in table(pvf, 'map').values():
        if path in pvf.entries:
            for value in re.findall(r'(?m)^\s*(\d+) ', section(read(path), 'passive object')):
                if int(value) in objects:
                    pending.add(objects[int(value)])
    seen = set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        text = read(path)
        for target in set(strings(text)):
            if not target.endswith(('.act', '.ai', '.atk', '.ptl', '.ani', '.obj')):
                continue
            child = linked(pvf, path, target)
            test.assertTrue(child in pvf.entries, (path, child))
            if not child.endswith('.ani'):
                pending.add(child)
        if path.endswith('.act'):
            check_action(test, pvf, path, text, mobs, objects, pending)
        if path.endswith('.mob'):
            down = re.search(r'\[down (?:motion|action)\]\s*\x60([^\x60]+)\x60', text)
            phases = re.search(r'\[lie frame\]\s*([\d ]+)', text)
            if down and phases:
                clip = linked(pvf, path, down[1])
                frames = (clip_length(pvf, clip, read(clip)) if clip.endswith('.act')
                          else int.from_bytes(pvf.read(clip)[:2], 'little'))
                if frames is not None:
                    test.assertLess(max(map(int, phases[1].split())), frames, path)
    test.assertFalse(fix.TARGETS.keys() - seen)
    return Counter(path.rsplit('.', 1)[1] for path in seen)


@unittest.skipUnless(os.getenv('ARAD_PREVIEW78_ZIP'), 'supply a preview.78 update')
class EncounterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.pairs = []
        with ZipFile(os.environ['ARAD_PREVIEW78_ZIP']) as archive:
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

    def test_whole_catalogue_and_room_graph(self):
        expected = dict(mob=1217, act=3803, ai=1347, atk=1222, obj=936, ptl=724)
        self.assertEqual(Counter(k.split('.')[-1] for k in fix.TARGETS),
                         dict(mob=52, act=118, obj=2, ptl=10))
        for _, after in self.pairs:
            with mapped(after) as pvf:
                self.assertEqual(audit(self, pvf), expected)
                self.assertEqual(validate_graph(pvf), (1484, 491, 786, 1758))
                self.assertEqual(imported_selectors(pvf), (491, 76, set()))

    def test_refuses_foreign_or_reapplied_inputs(self):
        for before, after in self.pairs:
            with mapped(before) as old, mapped(after) as new:
                wrong = fix.SERVER if before.name == 'client.pvf' else fix.CLIENT
                with self.assertRaises(ValueError):
                    fix.write_archive(old, wrong, self.root/'wrong.pvf')
                for path in fix.TARGETS:
                    with self.assertRaises(ValueError):
                        fix.patch_entry(path, old.read(path) + b' ')
                    with self.assertRaises(ValueError):
                        fix.patch_entry(path, new.read(path))
        self.assertFalse((self.root/'wrong.pvf').exists())

    def test_bound_airborne_loops_only_after_normal_landings_have_a_chance(self):
        for before, after in self.pairs:
            with mapped(before) as old, mapped(after) as new:
                for suffix, frame, cap in [('direzie/action/drill.act', 6, 16),
                                           ('direzie/action/jumpdrill.act', 4, 16),
                                           ('golgo/action/nochair_rollingjump.act', 2, 40)]:
                    key, = [k for k in fix.TARGETS if k.endswith(suffix)]
                    base = normalized(old, key)
                    script = normalized(new, key)
                    self.assertNotIn('[limit]', base)
                    self.assertIn(f'[limit] {cap}\n[frame] {frame} {frame}', script)
                    self.assertIn('[zpos] [<=]', script)
                    self.assertIn('[x axis] 0', script)
                    # Normalizing the reversed Y endpoints preserves the range.
                    self.assertEqual(script.replace(f'[limit] {cap}\n', ''),
                                     base.replace('[random] 80 -80', '[random] -80 80'))
                key, = [k for k in fix.TARGETS if k.endswith('hydracle/action/rolling.act')]
                script = normalized(new, key)
                old_times = re.findall(r'\[\+\] (\d+) \[<=\]', normalized(old, key))
                times = re.findall(r'\[\+\] (\d+) \[<=\]', script)
                self.assertEqual(times, old_times + ['6500', '8500'])
                self.assertEqual(max(map(int, old_times)), 5500)
                blocks = re.findall(r'(?s)\[behavior\](.*?)\[/behavior\]', script)
                self.assertIn('[trigger] 9 [off]', blocks[4])
                self.assertIn('[set action] [custom] 1 [now]', blocks[5])
                self.assertIn('[z axis] -1200', blocks[6])
                self.assertIn('[do behavior] [me] 4\n[do behavior] [me] 6', script)
                self.assertIn('8500 [<=] [get time] [/if]\n[do behavior] [me] 5', script)

    def test_legacy_order_and_summoned_move(self):
        for before, after in self.pairs:
            with mapped(before) as old, mapped(after) as new:
                mobs = mob_index(new)
                base = mobs[56303]
                compat = base[:-4]+'.a12legacy.mob'
                self.assertFalse(section(normalized(old, compat), 'etc action'))
                self.assertEqual(strings(section(normalized(new, compat), 'etc action')),
                                 strings(section(normalized(new, base), 'etc action')))
                self.assertIn('[set action] [custom] 0 [now]',
                              normalized(new, resolve(base, 'action/order.act')))
                key = resolve(mobs[61437], 'action/a_rara.act')
                text = normalized(new, key)
                self.assertEqual(normalized(old, key).count('[base ani]'), 2)
                self.assertEqual(clip_length(new, key, text), 12)
                self.assertIn('[frame] 11 11\n[do behavior] [me] 0\n[do behavior] [me] 2', text)
                self.assertIn('[remove category] 24', text)
                for key in fix.TARGETS:
                    if key.endswith('event_bignentan.act') or key.endswith('event_bignentan2.act'):
                        self.assertIn('[frame] 9 9', normalized(new, key))
                        self.assertIn('[destroy]', normalized(new, key))


if __name__ == '__main__':
    unittest.main()
