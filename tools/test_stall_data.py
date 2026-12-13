"""Rescan the two shipping archives, optionally from a preview.74 update ZIP."""
import os
from pathlib import Path
import posixpath
import re
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from assets import Pvf
from dungeon_clear_recovery import DungeonClearRecovery
from fix_stalls import CLIENT, SERVER, correct_action, fit, replacements, apply_replacements, mob_index


def clean(text):
    return re.sub(r'(?s)/\*.*?\*/|//[^\r\n]*', '', text)


def section(text, name):
    match = re.search(r'(?is)\[' + name + r'\](.*?)\[/' + name + r'\]', text)
    return match[1] if match else ''


def strings(text):
    return re.findall(r'\x60([^\x60]*)\x60', text)


def resolve(parent, path):
    return posixpath.normpath(posixpath.join(posixpath.dirname(parent), path.lower().replace('\\', '/')))


def read_pvf(data):
    with patch.object(Path, 'read_bytes', return_value=data):
        return Pvf('Script.pvf')


def validate_graph(pvf):
    """Check fixed map spawns and both normal and compatibility definitions."""
    mobs = mob_index(pvf)
    maps = {int(i): 'map/' + path.lower().replace('\\', '/') for i, path in
            re.findall(r'(?m)^[ \t]*(\d+)\s+\x60([^\x60]+)\x60', clean(pvf.text('map/map.lst')))}
    spawns = {}
    for n, path in maps.items():
        if n == 50000 and path.startswith('map/random '):  # unused PvP selection
            continue
        text = clean(pvf.text(path))
        rows = [row.strip() for block in re.findall(r'(?si)\[monster\](.*?)\[/monster\]', text)
                for row in block.splitlines() if re.match(r'^\s*\d+\s', row)]
        spawns[n] = {int(row.split()[0]) for row in rows}
        dungeon = section(text, 'dungeon').strip()
        if dungeon.isdigit() and (int(dungeon), n) in DungeonClearRecovery.FULL_ROOMS:
            _, boss, others = DungeonClearRecovery.FULL_ROOMS[int(dungeon), n]
            if ([int(row.split()[0]) for row in rows if '[boss]' in row.lower()] != [boss]
                    or sorted(int(row.split()[0]) for row in rows) != sorted([boss] + others)):
                raise ValueError(('different room', n))
    actors = set().union(*spawns.values())
    acts = set()
    profiles = 0
    errors = []
    for idx in sorted(actors):
        for f in (mobs[idx], mobs[idx][:-4] + '.a12legacy.mob'):
            if f not in pvf.entries and f != mobs[idx]:
                continue
            profiles += 1
            text = clean(pvf.text(f))
            table = re.search(r'(?is)\[(?:attack action|action list)\](.*?)\[/(?:attack action|action list)\]', text)
            slots = strings(table[1]) if table else []
            delays = section(text, 'cooltime').split()
            for name in strings(text):
                if not name.lower().endswith(('.act', '.ai', '.atk')):
                    continue
                path = resolve(f, name)
                if path not in pvf.entries:
                    errors.append((idx, f, path))
                    continue
                if path.endswith('.act'):
                    acts.add(path)
                    action = clean(pvf.text(path))
                    chosen = re.findall(r'(?i)\[set action\]\s*\[attack\]\s*(\d+)', action)
                    for choices in re.findall(r'(?i)\[set action\]\s*\[attack\]\s*\[random select\]\s*([\d\s]+)', action):
                        chosen.extend(choices.split())
                    if any(int(i) >= len(slots) for i in chosen):
                        errors.append((idx, 'transition', path, chosen))
            for name in set(strings(section(text, 'ai pattern'))):
                path = resolve(f, name)
                if not path.endswith('.ai'):
                    continue
                code = clean(pvf.text(path))
                if any(int(v) >= len(delays) for v in re.findall(r'(?i)cooltime\(\)\x60\s*(\d+)', code)):
                    errors.append((idx, 'cooldown', path))
                if (re.search(r'/(?:event|action)[^/]*\.ai$', path)
                        and any(int(v) >= len(slots) for v in re.findall(r'(?i)\[return\]\s*(\d+)', code))):
                    errors.append((idx, 'selector', path))
    for f in sorted(acts):
        code = clean(pvf.text(f)).upper()
        # Cross-action trigger controls are not new declarations.
        code = re.sub(r'\[TRIGGER\]\s*\[(?:ATTACK|CUSTOM|DOWN|DAMAGE|MOVE|STAND|SIT|WAIT|ATTACK SUCCESS)\]'
                      r'\s*(?:-?\d+\s*){1,2}\[(?:OFF|ON|RESET)\]', '', code)
        count = code.count('[/BEHAVIOR]')
        gates = code.count('[/TRIGGER]')
        if (code.count('[BEHAVIOR]') != count or len(re.findall(r'\[TRIGGER\](?!\s*\d+)', code)) != gates
                or any(int(v) >= count for v in re.findall(r'\[(?:DIRECT )?DO BEHAVIOR\]\s*\[[^]]+\]\s*(\d+)', code))
                or any(int(v) >= gates for v in re.findall(r'\[TRIGGER\]\s*(\d+)\s*\[(?:ON|OFF|RESET)\]', code))):
            errors.append(('invalid trigger/behavior', f))
        for name in re.findall(r'\[BASE ANI\]\s*\x60([^\x60]+)\x60', code):
            if resolve(f, name) not in pvf.entries:
                errors.append(('missing base animation', f))
    if errors:
        raise ValueError((len(errors), errors[:8]))
    return len(spawns), len(actors), profiles, len(acts)


class ScriptTests(unittest.TestCase):
    def test_no_truncation_or_guessing(self):
        with self.assertRaises(ValueError):
            fit(b'too long', b'foo')
        with self.assertRaises(ValueError):
            correct_action(61456, '', b'[TRIGGER]')

    def test_cannon_reaches_destroy(self):
        source = b'[BEHAVIOR]\r\n\t[DESTROY]\r\n[BEHAVIOR]\r\n\r\n'
        fixed = correct_action(56507, '', source)
        self.assertEqual(len(fixed), len(source))
        self.assertEqual(fixed.split(), [b'[BEHAVIOR]', b'[DESTROY]', b'[/BEHAVIOR]'])


@unittest.skipUnless(os.getenv('ARAD_PREVIEW74_ZIP'), 'Set ARAD_PREVIEW74_ZIP for real archive checks')
class PackedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readers = {}
        cls.original = {}
        cls.changes = {}
        with ZipFile(os.environ['ARAD_PREVIEW74_ZIP']) as zipped:
            for name in (CLIENT, SERVER):
                data = zipped.read(name)
                cls.original[name] = data
                reader = read_pvf(data)
                changes = replacements(reader, name)
                cls.changes[name] = changes
                cls.readers[name] = read_pvf(bytes(apply_replacements(reader, changes)))

    def test_agree_and_only_touch_reviewed_sections(self):
        self.assertEqual(self.changes[CLIENT], self.changes[SERVER])
        for name, reader in self.readers.items():
            items = self.changes[name]
            self.assertEqual(len(items), 36)
            self.assertEqual(len(self.original[name]), len(reader.data))
            end = 0
            for key in sorted(items, key=lambda k: reader.entries[k][2]):
                self.assertTrue(key.endswith(('.act', '.mob')))
                size, _, offset = reader.entries[key]
                start = reader.base + offset
                self.assertTrue(self.original[name][end:start] == reader.data[end:start])
                self.assertEqual(reader.read(key), items[key][1])
                self.assertNotEqual(*items[key])
                end = start + ((size + 3) & ~3)
            self.assertTrue(self.original[name][end:] == reader.data[end:])

    def test_room_action_graph(self):
        for reader in self.readers.values():
            stats = validate_graph(reader)
            self.assertEqual(stats[:2], (1484, 491))
            self.assertGreater(stats[3], 1700)

    def test_scasa_uses_real_three_second_timer_and_existing_recovery(self):
        for reader in self.readers.values():
            path = mob_index(reader)[61456]
            body = clean(reader.text(resolve(path, 'action/alive1.act')))
            self.assertIn('[+] 3000', body)
            self.assertIn('[TRIGGER] 1 [ON]', body)
            self.assertIn('[SET ACTION] [ATTACK] 22 [NOW]', body)
            self.assertEqual(body.count('[/TRIGGER]'), 2)
            self.assertNotIn('[DO BEHAVIOR] [ME] 3', body)
            for profile in (path, path[:-4] + '.a12legacy.mob'):
                slots = strings(section(clean(reader.text(profile)), 'attack action'))
                self.assertTrue(slots[22].lower().endswith('/aliveback.act'))

    def test_attack_prefix_and_placement_preserved(self):
        for path, (before, after) in self.changes[CLIENT].items():
            if not path.endswith('.mob'):
                continue
            def fields(data):
                text = clean(data.decode('cp949', 'replace'))
                attacks = re.search(r'(?is)\[(?:attack action|action list)\](.*?)\[/(?:attack action|action list)\]', text)
                rows = strings(attacks[1])
                keep = re.sub(r'(?is)\[(?:attack action|action list|attack info|cooltime|ai pattern)\].*?'
                              r'\[/(?:attack action|action list|attack info|cooltime|ai pattern)\]', '', text)
                return rows, keep.split()
            old, rest = fields(before)
            new, now = fields(after)
            self.assertEqual(rest, now, path)
            self.assertEqual(old, new[:len(old)], path)

    def test_priest_timer_has_a_matching_start(self):
        for reader in self.readers.values():
            path = resolve(mob_index(reader)[56803], 'action/priest2_angry.act')
            text = clean(reader.text(path))
            self.assertIn('[DIM] ' + chr(96) + 'time123123123' + chr(96), text)
            self.assertIn('[IF] ' + chr(96) + 'time123123123' + chr(96), text)
            self.assertIn('[+] 8000', text)


if __name__ == '__main__':
    unittest.main()
