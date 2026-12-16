"""Set ARAD_PREVIEW80_ZIP and optionally ARAD_BASE_GAME (unpacked .69 root).
Set ARAD_ALL_FRAMES=1 to include the full ImagePacks2 and ImagePacks4 sweep.
"""
from collections import Counter, defaultdict
from pathlib import Path
import os
import re
import shutil
import struct
import sys
import tempfile
import unittest
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'trainer'), str(ROOT/'setup'/'portable')]
from assets import Npk
from test_cartel_rooms import velocity_at_frames
from test_encounters import (audit, imported_selectors, linked, mapped, mob_index, normalized,
                             section, strings, table, validate_graph)
import fix_room_assets as fix


def sprite_indices(data):
    """Follow the legacy ANI name table and per-frame image selector.
    An image-less (0xffff) frame omits the second word. Unknown attributes
    must fail the audit instead of shifting the rest of the frame stream.
    """
    offset = 0

    def take(fmt):
        nonlocal offset
        result, = struct.unpack_from('<' + fmt, data, offset)
        offset += struct.calcsize('<' + fmt)
        return result

    def attributes():
        nonlocal offset
        widths = {0: 1, 1: 1, 3: 2, 7: 8, 8: 4, 9: 4, 10: 1, 12: 4, 13: 2,
                  17: 0, 18: 15, 24: 2, 25: 0, 26: 4}
        for _ in range(take('H')):
            tag = take('H')
            if tag == 11:
                effect = take('H')
                if effect > 5:
                    raise ValueError(('Unknown effect', effect))
                if effect == 5:
                    offset += 3
            elif tag == 16:
                size = take('I')
                offset += size
            else:
                offset += widths[tag]

    frames = take('H')
    names = []
    for _ in range(take('H')):
        length = take('I')
        if not 0 < length < 512:
            raise ValueError('Invalid ANI image name')
        names.append(data[offset:offset+length].decode('cp949').lower().replace('\\', '/'))
        offset += length
    attributes()
    for _ in range(frames):
        boxes = take('H')
        offset += boxes*26
        image = take('H')
        if image != 65535:
            yield names[image], take('H')
        offset += 8  # origin
        attributes()
    if offset != len(data):
        raise ValueError('Unconsumed ANI bytes')


def room_refs(pvf, room_ids=None):
    """Static references from the maps, initial roster and placed props."""
    rooms, mobs, props = table(pvf, 'map'), mob_index(pvf), table(pvf, 'passiveobject')
    pending, seen = set(), set()
    for n, path in rooms.items():
        if room_ids is not None and n not in room_ids:
            continue
        if n == 50000 and path.startswith('map/random '):
            continue
        pending.add(path)
        text = normalized(pvf, path)
        for row in section(text, 'monster').splitlines():
            if row.strip():
                profile = mobs[int(row.split()[0])]
                pending.add(profile)
                other = profile[:-4] + '.a12legacy.mob'
                if other in pvf.entries:
                    pending.add(other)
        for name in ('passive object', 'special passive object'):
            for row in section(text, name).splitlines():
                fields = row.split()
                if len(fields) >= 4 and fields[0].isdigit() and int(fields[0]):
                    pending.add(props[int(fields[0])])
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        if path.endswith('.ani'):
            yield path, list(sprite_indices(pvf.read(path)))
            continue
        text = normalized(pvf, path)
        for target in strings(text):
            if target.endswith(('.act', '.atk', '.ai', '.ani', '.mob', '.obj', '.ptl', '.til')):
                pending.add(linked(pvf, path, target))
        yield path, [(k.replace('\\', '/'), int(i)) for k, i in
                     re.findall(r'\x60([^\x60\n]+\.img)\x60\s+(\d+)', text)]


def decode_frame(pack, name, index):
    """Check the encoded pixel payload without retaining rendered bitmaps."""
    data, frames = pack.img(name)
    chain = set()
    while 'link' in frames[index]:
        if index in chain:
            raise ValueError(('Sprite link cycle', name, index))
        chain.add(index)
        index = frames[index]['link']
    frame = frames[index]
    w, h = frame['w'], frame['h']
    if not 0 < w <= 4096 or not 0 < h <= 4096:
        raise ValueError(('Frame dimensions', name, index))
    required = w*h*{14: 2, 15: 2, 16: 4}[frame['fmt']]
    start = frame['offset']
    payload = data[start:start+frame['length']]
    if frame['comp'] == 6:
        stream = zlib.decompressobj()
        payload = stream.decompress(payload, required+1)
        if not stream.eof:
            raise ValueError(('Incomplete frame', name, index))
    if frame['comp'] not in (5, 6) or len(payload) != required:
        raise ValueError(('Frame encoding', name, index, len(payload), required))


def check_sprites(pvf, game, changes=None):
    packs = [Npk(game/f'ImagePacks{n}', all_archives=True) for n in (2, 4)]
    if changes:
        packs[0].entries.update(Npk(changes/'ImagePacks2', all_archives=True).entries)
    refs = defaultdict(set)
    clips = decoded = 0
    for path, frames in room_refs(pvf):
        clips += int(path.endswith('.ani'))
        for name, frame in frames:
            refs['sprite/'+name].add(frame)
    for key, indices in sorted(refs.items()):
        # Gates substitute two decimal fields at runtime. Check concrete
        # variants in the packs, without assuming a particular room theme.
        pattern = re.escape(key).replace('%d', r'\d+')
        names = {k for p in packs for k in p.entries if re.fullmatch(pattern, k)} if '%' in key else {key}
        if not names:
            raise ValueError(('Gate family missing', key))
        for name in names:
            available = [p for p in packs if name in p.entries]
            if not available:
                raise ValueError(('Image missing', name))
            for pack in available:
                for i in sorted(indices):
                    decode_frame(pack, name, i)
                    decoded += 1
    return clips, decoded


@unittest.skipUnless(os.getenv('ARAD_PREVIEW80_ZIP'), 'set ARAD_PREVIEW80_ZIP')
class RoomAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name)
        cls.updated = {}
        with ZipFile(os.environ['ARAD_PREVIEW80_ZIP']) as z:
            for name in (fix.CLIENT, fix.SERVER):
                before = cls.work / (str(len(cls.updated)) + '.old')
                after = before.with_suffix('.pvf')
                with z.open(name) as src, before.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 262144)
                with mapped(before) as pvf:
                    fix.write_archive(pvf, name, after)
                cls.updated[name] = before, after
            cls.library = z.read(fix.LIBRARY)

    def test_paired_data_and_unchanged_spans(self):
        shared = []
        for name, (before, after) in self.updated.items():
            with mapped(before) as old, mapped(after) as new:
                edits = fix.replacements(old)
                self.assertEqual(len(edits), 112)
                self.assertEqual(old.entries, new.entries)
                self.assertEqual(len(old.data), len(new.data))
                self.assertEqual(old.base, new.base)
                pos = 0
                for path in sorted(edits, key=lambda k: old.entries[k][2]):
                    size, _, offset = old.entries[path]
                    start = old.base + offset
                    self.assertLessEqual(pos, start)
                    while pos < start:
                        end = min(start, pos+262144)
                        self.assertEqual(old.data[pos:end], new.data[pos:end])
                        pos = end
                    self.assertEqual(new.read(path), edits[path][1])
                    pos = start + ((size+3) & ~3)
                for offset in range(pos, len(old.data), 262144):
                    self.assertEqual(old.data[offset:offset+262144], new.data[offset:offset+262144])
                shared.append({k: fix.digest(new.read(k)) for k in edits})
                with self.assertRaises(ValueError):
                    fix.write_archive(new, name, after.with_suffix('.twice'))
                if name == fix.CLIENT:
                    sha = fix.digest(new.data)
                    updated = fix.update_pin(self.library, sha)
                    self.assertEqual(updated.count(bytes.fromhex(sha)), 1)
                    self.assertEqual(updated.replace(bytes.fromhex(sha), bytes.fromhex(fix.BASE[name])), self.library)
                    with self.assertRaises(ValueError):
                        fix.update_pin(updated, sha)
        self.assertEqual(*shared)

    def test_spawns(self):
        before, after = self.updated[fix.CLIENT]
        with mapped(before) as old, mapped(after) as new:
            counts = Counter()
            mobs, objects = mob_index(new), table(new, 'passiveobject')
            for number, path in table(new, 'map').items():
                if not path.startswith(fix.REGIONS):
                    continue
                data = new.read(path)
                if old.read(path) == data:
                    continue
                self.assertFalse(fix.move_spawns(new, path, data, mobs, objects)[1])
                def rows(pvf):
                    return [r.split() for r in section(normalized(pvf, path), 'monster').splitlines() if r.strip()]
                a, b = rows(old), rows(new)
                self.assertEqual(len(a), len(b))
                clear, _ = fix.footprint(new, path, fix.clean(data), objects)
                for prev, now in zip(a, b):
                    if prev == now:
                        continue
                    self.assertEqual(prev[:3]+prev[5:], now[:3]+now[5:])
                    self.assertEqual(now[5], '0')
                    self.assertIn('\x60[normal]\x60', now)
                    self.assertNotIn(int(now[0]), (61305, 61306))
                    x, y = map(int, now[3:5])
                    ox, oy = map(int, prev[3:5])
                    self.assertLessEqual((x-ox)**2 + (y-oy)**2, 192**2)
                    w, h = fix.bounds(fix.clean(new.read(mobs[int(now[0])])), (24, 10))
                    self.assertTrue(clear(x, y, w+2, h+2))
                    self.assertFalse(clear(ox, oy, 0, min(h, 8)))
                    counts[number] += 1
            self.assertEqual((len(counts), sum(counts.values())), (61, 225))
            self.assertEqual([counts[i] for i in [2405, 2406, 2416, 11102, 11103]], [7, 7, 8, 6, 6])

    def test_dragon_slots_and_landing(self):
        with mapped(self.updated[fix.CLIENT][1]) as pvf:
            for actor in (50, 51):
                path = mob_index(pvf)[actor]
                for profile in (path, path[:-4]+'.a12legacy.mob'):
                    text = normalized(pvf, profile)
                    for name, count in [('etc motion', 9), ('attack info', 2), ('etc attack info', 2)]:
                        refs = strings(section(text, name))
                        self.assertEqual(len(refs), count)
                        for ref in refs:
                            self.assertTrue(ref)
                            self.assertIn(linked(pvf, profile, ref), pvf.entries)
            for path in (*fix.AI, fix.COMMAND):
                self.assertIn('[false] [return] -1', normalized(pvf, path))
            code = normalized(pvf, fix.JUMP).upper()
            for skip in (None, *range(6)):
                result = velocity_at_frames(code, (200, 600, 50, 50, 150, 300), skip)
                self.assertEqual(result[:3], (0, 0, 0))
                self.assertLessEqual(result[3], 150)
                if skip is None:
                    self.assertEqual(result[3], 132)

    def test_graph(self):
        for _, after in self.updated.values():
            with mapped(after) as pvf:
                self.assertEqual(validate_graph(pvf), (1484, 491, 786, 1758))
                self.assertEqual(imported_selectors(pvf), (491, 76, set()))
                self.assertEqual(audit(self, pvf), dict(mob=1217, act=3803, ai=1347, atk=1224, obj=936, ptl=724))

    @unittest.skipUnless(os.getenv('ARAD_BASE_GAME'), 'set ARAD_BASE_GAME')
    def test_animation_and_sprite_payloads(self):
        from repair_room_sprites import repair, PREFIX, STOCK
        base = Path(os.environ['ARAD_BASE_GAME'])
        packs = repair(base)
        self.assertEqual(set(packs), {PREFIX + n for n in STOCK})
        for name, data in packs.items():
            target = self.work / name
            target.parent.mkdir(exist_ok=True, parents=True)
            original = (base/name).read_bytes()
            self.assertEqual(len(original), len(data))
            target.write_bytes(data)
        with self.assertRaisesRegex(ValueError, 'Unexpected original'):
            repair(self.work)
        pack = Npk(self.work/PREFIX, all_archives=True)
        changes = 0
        for name in packs:
            target = self.work / name
            original = (base/name).read_bytes()
            pos = 0
            for start, size, key in sorted((start, size, k) for k, (p, start, size)
                                           in pack.entries.items() if p == target):
                self.assertEqual(original[pos:start], packs[name][pos:start])
                pos = start + size
                if original[start:pos] != packs[name][start:pos]:
                    changes += 1
                for i in range(len(pack.img(key)[1])):
                    decode_frame(pack, key, i)
            self.assertEqual(original[pos:], packs[name][pos:])
        self.assertEqual(changes, 13)
        pack.img.cache_clear()
        if os.getenv('ARAD_ALL_FRAMES') == '1':
            checked = 0
            for folder in ('ImagePacks2', 'ImagePacks4'):
                merged = Npk((base/fix.CLIENT).parent/folder, all_archives=True)
                if folder == 'ImagePacks2':
                    merged.entries.update(pack.entries)
                for key in merged.entries:
                    if not key.endswith('.img'):
                        continue
                    for index in range(len(merged.img(key)[1])):
                        decode_frame(merged, key, index)
                        checked += 1
                    merged.img.cache_clear()
            self.assertEqual(checked, 5993941)
        with mapped(self.updated[fix.CLIENT][1]) as pvf:
            self.assertEqual(check_sprites(pvf, (base/fix.CLIENT).parent,
                                           (self.work/fix.CLIENT).parent), (8322, 15473))


if __name__ == '__main__':
    unittest.main()
