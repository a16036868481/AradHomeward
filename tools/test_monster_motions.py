"""Set ARAD_PREVIEW83_ZIP to either cumulative update and optionally ARAD_BASE_GAME."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from zipfile import ZipFile

from test_encounters import (audit, linked, mapped, mob_index, normalized, section,
                             strings, table, validate_graph)
from test_room_assets import Npk, sprite_indices, decode_frame
from test_dale_combos import self_restarts
from pvf_overlay import verify_archive
import fix_monster_motions as fix


def other_fields(data, monster):
    text = fix.clean(data)
    for tag in fix.fields(monster):
        field = fix.field(text, tag)
        if field:
            text = text.replace(field, b'', 1)
    return text.split()


def clips(pv, path, tag):
    return strings(section(normalized(pv, path), tag))


def check_profiles(test, old, new):
    mobs = mob_index(new)
    aliases = {p for p in old.entries if p.endswith('.a12legacy.mob')}
    test.assertEqual(len(aliases), 400)
    changed = {p for p in new.entries if old.entries[p] != new.entries[p]}
    test.assertEqual(changed, {mobs[n][:-4]+'.a12legacy.mob' for n in fix.TARGETS})
    test.assertEqual(len(changed), 30)
    test.assertEqual(old.entries.keys(), new.entries.keys())
    for alias in aliases:
        path = alias.replace('.a12legacy.mob', '.mob')
        for tag in ('attack motion', 'etc motion'):
            original = clips(new, path, tag)
            actual = clips(new, alias, tag)
            test.assertGreaterEqual(len(actual), len(original), (alias, tag))
            for i, ref in enumerate(original):
                if ref:
                    test.assertTrue(actual[i], (alias, tag, i))
        if fix.field(fix.clean(new.read(path)), b'overturn motion'):
            test.assertTrue(fix.field(fix.clean(new.read(alias)), b'overturn motion'), alias)
        test.assertGreaterEqual(len(section(normalized(new, alias), 'int data').split()),
                                len(section(normalized(new, path), 'int data').split()), alias)
    for monster in fix.TARGETS:
        path = mobs[monster]
        alias = path[:-4] + '.a12legacy.mob'
        before, after = old.read(alias), new.read(alias)
        test.assertEqual(other_fields(before, monster), other_fields(after, monster), path)
        for tag in fix.fields(monster):
            test.assertEqual(fix.field(fix.clean(new.read(path)), tag).split(),
                             fix.field(fix.clean(after), tag).split(), (path, tag))
        with test.assertRaises(ValueError):
            fix.patch_entry(monster, new.read(path), after)
    boss = 'monster/drake/drake.a12legacy.mob'
    test.assertEqual(mobs[1010], boss.replace('.a12legacy', ''))
    test.assertEqual(len(clips(old, boss, 'etc motion')), 1)
    test.assertEqual([Path(s).stem for s in clips(new, boss, 'attack motion')],
                     ['bite', 'roar', 'breathready', 'chain', 'chainrapid'])
    test.assertEqual([Path(s).stem for s in clips(new, boss, 'etc motion')],
                     ['breathfire', 'breathafter', 'suicidingcommand', 'ef_roarai'])
    test.assertEqual(section(normalized(new, boss), 'int data').split()[14:], ['10', '8000', '5000'])
    roster = section(normalized(new, table(new, 'map')[5424]), 'monster')
    test.assertEqual([int(line.split()[0]) for line in roster.strip().splitlines()],
                     [50069, 1001, 1000, 1010, 1001, 411, 1000])


def check_frames(test, pv, game):
    packs = [Npk(game/f'ImagePacks{n}', all_archives=True) for n in (2, 4)]
    mobs = mob_index(pv)
    keys, refs = set(), set()
    for monster in fix.TARGETS | {1011, 50069, 411, 1000, 1001, 60116}:
        for path in (mobs[monster], mobs[monster][:-4] + '.a12legacy.mob'):
            if path in pv.entries:
                for name in strings(normalized(pv, path)):
                    if name.endswith('.ani'):
                        keys.add(linked(pv, path, name))
    for path in keys:
        for name, frame in sprite_indices(pv.read(path)):
            refs.add(('sprite/' + name, frame))
    total = 0
    for name, i in refs:
        test.assertTrue(any(name in p.entries for p in packs), name)
        for pack in packs:
            if name in pack.entries:
                decode_frame(pack, name, i)
                total += 1
    test.assertEqual((len(keys), total), (393, 1220))


class MotionTests(unittest.TestCase):
    def test_reject_unknown(self):
        with self.assertRaises(ValueError):
            fix.patch_entry(-1, b'unknown', b'unknown')
        with self.assertRaises(ValueError):
            fix.build_update({}, {}, '0'*40, {fix.SERVER: b'unknown'})

    @unittest.skipUnless(os.getenv('ARAD_PREVIEW83_ZIP'), 'supply preview.83')
    def test_native_motion_contracts(self):
        with tempfile.TemporaryDirectory() as folder:
            before, after = (Path(folder)/name for name in ('original.pvf', 'result.pvf'))
            with ZipFile(os.environ['ARAD_PREVIEW83_ZIP']) as z:
                with z.open(fix.CLIENT) as src, before.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 262144)
                library = z.read(fix.LIBRARY)
            with mapped(before) as old:
                fix.write_archive(old, fix.CLIENT, after)
                with mapped(after) as new:
                    self.assertEqual(fix.digest(new.data), fix.CLIENT_SHA)
                    self.assertEqual(verify_archive(new), 145746)
                    check_profiles(self, old, new)
                    self.assertEqual(audit(self, new)['mob'], 1217)
                    self.assertEqual(validate_graph(new), (1484, 491, 786, 1758))
                    self.assertEqual(self_restarts(new), set())
                    if os.getenv('ARAD_BASE_GAME'):
                        check_frames(self, new, Path(os.environ['ARAD_BASE_GAME'])/'DNF60_ACT12'/'ACT12')
                    with self.assertRaises(ValueError):
                        fix.write_archive(new, fix.CLIENT, after)
            paired = fix.update_pin(library, fix.CLIENT_SHA)
            self.assertEqual(paired.replace(bytes.fromhex(fix.CLIENT_SHA), bytes.fromhex(fix.BASE[fix.CLIENT])), library)


if __name__ == '__main__':
    unittest.main()
