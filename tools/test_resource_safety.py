"""Resource regression suite for the actual portable client, without GUI input.

Set ARAD_GAME86 to a clean installation with the preview.86 update applied.
Set ARAD_GAME85 to compare every changed dynamic sheet with its predecessor.
"""
from collections import Counter
import hashlib
import os
from pathlib import Path
import struct
import unittest

from test_encounters import (audit, check_action, mapped, mob_index, normalized, table, validate_graph)
from test_room_assets import Npk, check_sprites, decode_frame
from test_dale_combos import self_restarts
from pvf_overlay import verify_archive
from repair_layers import ART, inspect_layers, patterns
from repair_effects import KICK, STRIKE
from sprite_audit import selectors, scan, script_images
import fix_resource_safety as fix


def stream_digest(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src, 'sha256').hexdigest()


def all_frames(root):
    """Check even a shadowed directory entry. Never retain rendered pixels."""
    stats = Counter()
    pack = Npk.__new__(Npk)
    pack.entries = {}
    for bank in ('ImagePacks2','ImagePacks4'):
        for path in sorted((root/ART/bank).glob('*.NPK')):
            with path.open('rb') as src:
                header = src.read(20)
                if header[:16] != b'NeoplePack_Bill\0':
                    raise ValueError('Missing directory ' + path.name)
                count, = struct.unpack_from('<I', header, 16)
                if count > 100000:
                    raise ValueError('Invalid archive count')
                entries = src.read(count*264)
            stats['archives'] += 1
            size = path.stat().st_size
            for i in range(count):
                offset, length = struct.unpack_from('<II', entries, i*264)
                if offset < 20+count*264 or offset+length > size or length < 32:
                    raise ValueError(('Bad range', path.name, i))
                key = str(i)
                pack.entries[key] = (path, offset, length)
                raw, rows = pack.img(key)
                if len(raw) != length:
                    raise ValueError('Truncated IMG')
                if not rows:
                    if path.name.lower() != 'sprite_interface.npk' or length != 32:
                        raise ValueError('Unexpected empty sheet ' + path.name)
                    stats['unreferencedEmpty'] += 1
                for frame in range(len(rows)):
                    decode_frame(pack, key, frame)
                stats['sheets'] += 1
                stats['frames'] += len(rows)
                pack.img.cache_clear()
                pack.entries.clear()
    return stats


def compare_layers(before, after, patterns):
    """All original poses are byte-identical. New links resolve in one hop."""
    stats = Counter()
    for bank in ('ImagePacks2','ImagePacks4'):
        old, changes, count = inspect_layers(before/ART/bank, patterns)
        new, pending, n = inspect_layers(after/ART/bank, patterns)
        if n != count or pending:
            raise AssertionError(('Dynamic layer coverage', n, count, len(pending)))
        stats['checked'] += count
        for filename, entries in changes.items():
            path = after/ART/bank/filename
            with path.open('rb') as f:
                header = f.read(20)
                header += f.read(struct.unpack_from('<I', header, 16)[0]*264)
                if f.read(32) != hashlib.sha256(header[:len(header)//17*17]).digest():
                    raise ValueError('Bad layer directory ' + filename)
            stats['archives'] += 1
            for name, (low, high) in entries.items():
                original, first = old.img(name)
                updated, last = new.img(name)
                if len(first) != low or len(last) != high:
                    raise ValueError('Incorrect layer length')
                for a,b in zip(first,last):
                    if 'link' in a:
                        if a != b:
                            raise ValueError('Original link changed')
                    else:
                        if dict(a, offset=0) != dict(b, offset=0):
                            raise ValueError('Original geometry changed')
                        x,y,size = a['offset'],b['offset'],a['length']
                        if original[x:x+size] != updated[y:y+size]:
                            raise ValueError('Original pixels changed')
                for i in range(low,high):
                    target = last[i]['link']
                    if not 0 <= target < low or 'link' in last[target]:
                        raise ValueError('Nonlocal fallback')
                    decode_frame(new,name,i)
                stats['added'] += high-low
                stats['repaired'] += 1
                old.img.cache_clear()
    return stats


def check_references(test, root):
    with mapped(root/fix.CLIENT) as pvf:
        test.assertEqual(fix.digest(pvf.data), fix.CLIENT_SHA)
        test.assertEqual(verify_archive(pvf), 145746)
        limits, _, empty, totals = scan(pvf)
        test.assertEqual(totals['animations'], 84834)
        test.assertFalse(empty)
        test.assertEqual(len(limits), 7192)
        pack = Npk(root/ART/'ImagePacks2', True)
        other = Npk(root/ART/'ImagePacks4', True)
        for key in limits:
            test.assertTrue(key in pack.entries or key in other.entries, key)
        for bank in (pack, other):
            available = {k:v for k,v in limits.items() if k in bank.entries}
            test.assertEqual(fix.require_lengths(bank,available), ({},{}))
        for path in (KICK, STRIKE):
            with (root/path).open('rb') as f:
                header = f.read(20)
                header += f.read(264*struct.unpack_from('<I',header,16)[0])
                test.assertEqual(f.read(32),hashlib.sha256(header[:len(header)//17*17]).digest())
        test.assertEqual(validate_graph(pvf), (1484,491,786,1758))
        test.assertEqual(audit(test,pvf)['mob'], 1217)
        test.assertFalse(self_restarts(pvf))
        test.assertEqual(check_sprites(pvf,root/ART), (8319,15464))
        mob, objects = mob_index(pvf), table(pvf,'passiveobject')
        for key in fix.ACTIONS:
            check_action(test,pvf,key,normalized(pvf,key),mob,objects,set())
        for code in (30261,8507):
            test.assertIn(objects[code],pvf.entries)
        for path,changes in fix.connections().items():
            for old,new in changes.items():
                text = normalized(pvf,path).replace('\\','/')
                test.assertNotIn(chr(96)+old+chr(96),text)
                test.assertIn(chr(96)+new+chr(96),text)
        return totals


class ClientResources(unittest.TestCase):
    def test_clip_selector_and_position(self):
        data = fix.clip('test.img', [0, 9], (-10,-35))
        for name, expected, pos in selectors(data):
            self.assertEqual(name,'test.img')
            self.assertEqual(struct.unpack_from('<Hii',data,pos),(expected,-10,-35))
        self.assertEqual(list(selectors(data))[1][1],9)
        with self.assertRaises((ValueError,struct.error)):
            list(selectors(data[:-1]))
        with self.assertRaises(ValueError):
            list(selectors(data+bytes(1)))

    def test_held_pose_preserves_other_fields(self):
        data = fix.clip('test.img',[0,9],(-10,-35))
        pos = list(selectors(data))[-1][2]
        result = fix.patch_selectors('a.ani',data,{'sprite/test.img':3},Counter())
        self.assertEqual(result,data[:pos]+b'\x02\0'+data[pos+2:])
        self.assertEqual(fix.valid_pose('sprite/monster/soldier/leg.img',37,25),17)

    def test_count_and_time_are_not_indices(self):
        self.assertEqual(list(script_images('a.ui','`button.img`\n4\n1 1 0 1\n')), [('button.img',i) for i in (1,1,0,1)])
        self.assertEqual(list(script_images('a.tlk','`scene.img`\n100 `[wait]` 2000')), [('scene.img',0)])

    def test_refuse_incomplete_release(self):
        with self.assertRaises(ValueError):
            fix.build_update({}, {}, 'a'*40, {fix.SERVER:b'bad'}, {})

    @unittest.skipUnless(os.environ.get('ARAD_GAME86'), 'requires an updated installation')
    def test_installation(self):
        root = Path(os.environ['ARAD_GAME86'])
        check_references(self,root)
        with mapped(root/fix.CLIENT) as pv:
            dynamic = patterns(pv)
            self.assertEqual(len(dynamic),629)
        if os.environ.get('ARAD_GAME85'):
            old = Path(os.environ['ARAD_GAME85'])
            self.assertEqual(compare_layers(old,root,dynamic),
                             Counter(checked=32540,added=27939,repaired=1488,archives=31))
            with mapped(old/fix.CLIENT) as before, mapped(root/fix.CLIENT) as after:
                self.assertEqual(before.entries.keys(), after.entries.keys())
                self.assertEqual(sum(before.entries[k]!=after.entries[k] for k in before.entries),196)
            self.assertEqual(stream_digest(root/fix.SERVER), fix.BASE[fix.SERVER])
            self.assertEqual((root/fix.LIBRARY).read_bytes(),fix.update_pin((old/fix.LIBRARY).read_bytes(), fix.CLIENT_SHA))
        if os.environ.get('ARAD_ALL_FRAMES') == '1':
            self.assertEqual(all_frames(root),Counter(archives=852, sheets=41304, frames=6024690, unreferencedEmpty=1))


if __name__ == '__main__':
    unittest.main()
