"""Use ARAD_PREVIEW84_ZIP and ARAD_BASE_GAME to test an unmodified preview.84 input."""
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from zipfile import ZipFile

from test_encounters import audit, mapped, normalized, section, strings, table, linked, validate_graph
from test_room_assets import Npk, sprite_indices, decode_frame
from pvf_overlay import verify_archive
import fix_shop_hameln as fix
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup' / 'localization'))
from repair_text_packs import read_pack, MARKUP, FORMATS


def check_gifts(test, archive):
    packages = section(normalized(archive, 'etc/newcashshop.etc'), 'package')
    stock = table(archive, 'stackable')
    equipment = table(archive, 'equipment')
    for key in range(74, 84):
        product = key - 74 + 9000002
        rows = [line.split()[:5] for line in packages.splitlines() if line.startswith(str(product) + ' ')]
        test.assertEqual(rows, [[str(product), str(key), '0', '0', '18800']])
        items = section(normalized(archive, stock[key]), 'package data')
        rewards = [tuple(map(int, line.split())) for line in items.splitlines() if line.strip()]
        test.assertEqual(len(set(rewards[:9])), 9)
        for item, count in rewards[:9]:
            test.assertIn('/avatar/', equipment[item])
            test.assertEqual(count, 1)
        title = 26087 + (key - 74) // 2
        test.assertIn('/title/', equipment[title])
        test.assertEqual(rewards[9:], [(title, 1), (33, 1), (45, 1), (8, 100), (15, 5)])


def check_rooms(test, old, new):
    test.assertEqual(new.entries.keys(), old.entries.keys())
    test.assertEqual({p for p in new.entries if old.entries[p] != new.entries[p]}, set(fix.TARGETS))
    test.assertEqual(fix.mob_index(new)[1071], fix.TARGETS[0])
    for path in fix.TARGETS:
        original = normalized(old, path)
        updated = normalized(new, path)
        expected = (original.replace('[diving sight] 80 100\n', '')
                    .replace('[sight] 500', '[sight] 760')
                    .replace('[targeting low level] 1', '[targeting low hp] 1')
                    .replace('[close-carefully]', '[close-tough]'))
        test.assertEqual(updated, expected)
        test.assertEqual(len(new.read(path)), len(old.read(path)))
        test.assertIn('[range combat]', updated)
        test.assertEqual(updated.count('`[throw frame]` 4'), 2)
        test.assertIn(30524, table(new, 'passiveobject'))
        with test.assertRaises(ValueError):
            fix.patch_thief(new.read(path), path == fix.TARGETS[1])
    rooms = {}
    for number, path in table(new, 'map').items():
        if path not in new.entries:
            continue
        text = normalized(new, path)
        positions = [tuple(map(int, l.split()[3:5])) for l in section(text, 'monster').splitlines()
                     if l.startswith('1071 ')]
        if positions:
            rooms[number] = len(positions)
        if number == 6401:
            # Check the data-level view radius at the left lane and at the
            # entrance. Collision/pathfinding is still handled by the game.
            test.assertEqual(positions, [(675, 320), (675, 365), (684, 409), (687, 458)])
            sight = int(re.search(r'\[sight\] (\d+)', normalized(new, fix.TARGETS[0]))[1])
            test.assertLess(max(math.dist((x, y), loc) for x in (10, 309) for y in (320, 478)
                                for loc in positions), sight)
    test.assertEqual(rooms, {6207: 8, 6208: 7, 6220: 5, 6401: 4, 6403: 3})


def check_clips(test, archive, root):
    packs = [Npk(root / ('ImagePacks' + n), all_archives=True) for n in ('2', '4')]
    path = fix.TARGETS[0]
    clips = set()
    for name in strings(normalized(archive, path)):
        if name.endswith(('.ani', '.ptl', '.atk')):
            resource = linked(archive, path, name)
            test.assertIn(resource, archive.entries)
            if name.endswith('.ani'):
                clips.add(resource)
    test.assertEqual(len(clips), 10)
    for clip in clips:
        frames = list(sprite_indices(archive.read(clip)))
        test.assertTrue(frames)
        if clip.endswith('/throw.ani'):
            test.assertEqual(len(frames), 9)
        for name, index in frames:
            filename = 'sprite/' + name
            matches = [pack for pack in packs if filename in pack.entries]
            test.assertTrue(matches, filename)
            for pack in matches:
                decode_frame(pack, filename, index)


class TestShopHameln(unittest.TestCase):
    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            fix.patch_pack(b'')
        with self.assertRaises(ValueError):
            fix.patch_thief(b'', False)
        with self.assertRaises(ValueError):
            fix.build_update({}, {}, '0' * 40, {fix.SERVER: b''})

    def test_scope_and_format(self):
        for original, text in fix.PROMPTS.items():
            self.assertEqual(MARKUP.findall(original), MARKUP.findall(text))
            self.assertEqual(FORMATS.findall(original), FORMATS.findall(text))
            self.assertNotIn('\0', text)
        self.assertNotIn('物品栏空间不足', fix.PROMPTS)
        self.assertIn('装备格', fix.PROMPTS['装扮套装属性设置窗'])
        self.assertIn('衣柜', fix.PROMPTS['- 购买结果 -'])

    @unittest.skipUnless(os.getenv('ARAD_BASE_GAME'), 'needs original language packs')
    def test_pack(self):
        root = Path(os.environ['ARAD_BASE_GAME'])
        path = root / fix.PACK
        original = read_pack(path)
        reference = read_pack(path.with_name('en-US.arlp'))
        with tempfile.TemporaryDirectory() as temp:
            result = Path(temp) / path.name
            result.write_bytes(fix.patch_pack(path.read_bytes()))
            self.assertEqual(read_pack(result), {**original, **fix.PROMPTS})
            self.assertTrue(all(raw.lstrip(' ') in reference for raw in fix.PROMPTS))
            with self.assertRaises(ValueError):
                fix.patch_pack(result.read_bytes())

    @unittest.skipUnless(os.getenv('ARAD_PREVIEW84_ZIP'), 'needs preview.84 update')
    def test_native_resources(self):
        with tempfile.TemporaryDirectory() as temp:
            before, after, server = (Path(temp) / name for name in ('before', 'after', 'server'))
            with ZipFile(os.environ['ARAD_PREVIEW84_ZIP']) as source:
                for key, dest in ((fix.CLIENT, before), (fix.SERVER, server)):
                    with source.open(key) as data, dest.open('xb') as output:
                        shutil.copyfileobj(data, output, 262144)
                library = source.read(fix.LIBRARY)
            with mapped(server) as pv:
                self.assertEqual(fix.digest(pv.data), fix.BASE[fix.SERVER])
                check_gifts(self, pv)
            with mapped(before) as old:
                fix.write_archive(old, fix.CLIENT, after)
                with mapped(after) as new:
                    self.assertEqual(fix.digest(new.data), fix.CLIENT_SHA)
                    self.assertEqual(verify_archive(new), 145746)
                    check_gifts(self, new)
                    check_rooms(self, old, new)
                    self.assertEqual(audit(self, new)['mob'], 1217)
                    self.assertEqual(validate_graph(new), (1484, 491, 786, 1758))
                    if os.getenv('ARAD_BASE_GAME'):
                        check_clips(self, new, Path(os.environ['ARAD_BASE_GAME']) / 'DNF60_ACT12/ACT12')
            paired = fix.update_pin(library, fix.CLIENT_SHA)
            self.assertEqual(paired.replace(bytes.fromhex(fix.CLIENT_SHA),
                                            bytes.fromhex(fix.BASE[fix.CLIENT])), library)


if __name__ == '__main__':
    unittest.main()
