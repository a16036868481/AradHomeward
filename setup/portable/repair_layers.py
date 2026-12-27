"""Check dynamic equipment patterns against both installed sprite banks.

A layer absent for a particular outfit is optional. A layer that exists must
accept every pose used by its matching animation. Where no authored pose is
available, append a link to the nearest pose of the *same* item. No change to
existing frame bytes, actor timings, weapon stats, or layer precedence.
"""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re
import struct

from assets import Npk
from fix_odesa import CLIENT
from sprite_audit import selectors, resource_name

ART = CLIENT.rsplit('/', 1)[0]
ROLE = {'priest':'pr', 'fighter':'ft', 'mage':'mg', 'gunner':'gn'}


def patterns(pvf):
    found = {}
    for path in pvf.entries:
        if not path.endswith('.ani'):
            continue
        data = pvf.read(path)
        if b'%' not in data:
            continue
        for ref, index, _ in selectors(data):
            if '%' not in ref:
                continue
            name = resource_name(ref)
            if '%' in re.sub(r'%(?:0[24])?d', '', name):
                raise ValueError('Unsupported layer pattern ' + name)
            found[name] = max(index+1, found.get(name, 0))
    return found


def required(entries, patterns):
    groups = defaultdict(list)
    for key, count in sorted(patterns.items()):
        pattern = re.compile(re.escape(key).replace('%02d', '[0-9]{2,3}').replace('%04d', '[0-9]{4}').replace('%d', '[0-9]{1,3}'))
        groups[key.rsplit('/',1)[0]].append((pattern, count))
    for name in sorted(entries):
        canonical = name.replace('(tn)', '')
        matches = [n for rx,n in groups[canonical.rsplit('/',1)[0]] if rx.fullmatch(canonical)]
        if matches:
            yield name, max(matches)


def inspect_layers(folder, patterns):
    pack = Npk(folder, True)
    changes = defaultdict(dict)
    checked = 0
    files = {}
    try:
        for name, minimum in required(pack.entries, patterns):
            path, start, _ = pack.entries[name]
            if path not in files:
                files[path] = path.open('rb')
            f = files[path]
            f.seek(start+28)
            count, = struct.unpack('<I', f.read(4))
            if count < minimum:
                changes[path.name][name] = count, minimum
            checked += 1
    finally:
        for f in files.values():
            f.close()
    return pack, changes, checked


def concrete(frames, i):
    seen = set()
    while 'link' in frames[i]:
        if i in seen:
            raise ValueError('Cyclic frame link')
        seen.add(i)
        i = frames[i]['link']
    return i


def reference_poses(pack, role, old, target):
    """Score the joint silhouette across default hair/coat/pants layers.
    Include the weapon layer when the class has extra weapon-only poses.
    """
    if (role, old, target) == ('mage', 8, 13):
        # mark21 is an elemental effect with a shorter fading tail.
        return [7] * 5
    prefix = 'sprite/character/' + role + '/equipment/'
    names = [prefix + 'avatar/' + piece + '/' + ROLE[role] + '_' + piece + '0000a.img'
             for piece in ('coat','hair','pants')]
    if role == 'priest' and target == 193:
        names += [prefix+'weapon/axe/pr_axe0000'+side+'.img' for side in 'cd']
    poses = [[] for _ in range(target)]
    for name in names:
        if name not in pack.entries:
            continue
        _, rows = pack.img(name)
        for i, row in enumerate(rows[:target]):
            f = rows[concrete(rows, i)]
            poses[i].extend((2*f['x']+f['w'], 2*f['y']+f['h'], f['w'], f['h']))
    result = []
    for i in range(old,target):
        signature = poses[i]
        if not signature:
            raise ValueError('No reference pose ' + role)
        def score(j):
            return sum((a-b)**2 for a,b in zip(signature, poses[j]))
        result.append(min(range(old), key=score))
    return result


def grow(pack, name, old, minimum, poses):
    data, frames = pack.img(name)
    if len(frames) != old or len(poses) != minimum-old:
        raise ValueError('Unexpected layer length')
    extra = b''.join(struct.pack('<II', 17, concrete(frames,i)) for i in poses)
    size, _, version = struct.unpack_from('<III', data, 16)
    if version == 1:
        # Legacy v1 stores each payload directly after the frame entry.
        split = 32 + sum(8 if 'link' in f else 36+f['length'] for f in frames)
        if not 0 <= len(data)-split <= 8:
            raise ValueError('Unexpected v1 padding')
    elif version == 2:
        split = 32 + size
    else:
        raise ValueError('Unsupported sprite layer')
    header = bytearray(data[:32])
    struct.pack_into('<I', header, 28, minimum)
    if version == 2:
        struct.pack_into('<I', header, 16, size+len(extra))
    return bytes(header) + data[32:split] + extra + data[split:]


def append_poses(pack, changes, reference, source, target):
    """Stream a single archive, retaining original order and unrelated bytes."""
    poses, patches = {}, {}
    for name,(old,minimum) in sorted(changes.items()):
        path, start, length = pack.entries[name]
        if source != path or start in patches:
            raise ValueError('Unexpected or overlapping entry')
        signature = (name.split('/')[2], old, minimum)
        if signature not in poses:
            poses[signature] = reference_poses(reference, *signature)
        patches[start] = name, old, minimum, poses[signature]
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open('rb') as src, target.open('xb') as dst:
        header = bytearray(src.read(20))
        count, = struct.unpack_from('<I', header, 16)
        header += src.read(count*264)
        end = len(header)//17*17
        if src.read(32) != sha256(header[:end]).digest():
            raise ValueError('Unexpected directory checksum')
        rows = sorted((*struct.unpack_from('<II', header, 20+264*i), i) for i in range(count))
        dst.seek(src.tell())
        for j,(start,length,i) in enumerate(rows):
            if start != src.tell():
                raise ValueError('Non-contiguous sprite archive')
            pos = dst.tell()
            if start in patches:
                name, old, minimum, mapping = patches.pop(start)
                dst.write(grow(pack, name, old, minimum, mapping))
                src.seek(length, 1)
            else:
                remaining = length
                while remaining:
                    chunk = src.read(min(remaining, 262144))
                    if not chunk:
                        raise ValueError('Short sprite data')
                    dst.write(chunk)
                    remaining -= len(chunk)
            struct.pack_into('<II', header, 20+264*i, pos, dst.tell()-pos)
            if j % 12 == 0:
                pack.img.cache_clear()
        if patches or src.read(1):
            raise ValueError('Unaccounted archive data')
        dst.seek(0)
        dst.write(header)
        dst.write(sha256(header[:end]).digest())
    pack.img.cache_clear()


def build_layers(root, pvf, output):
    required_poses = patterns(pvf)
    reference = Npk(root/ART/'ImagePacks2', True)
    report = {}
    for bank in ('ImagePacks2', 'ImagePacks4'):
        folder = ART+'/'+bank+'/'
        pack, changes, count = inspect_layers(root/folder, required_poses)
        for filename, entries in sorted(changes.items()):
            key = folder + filename
            append_poses(pack, entries, reference, root/key, output/key)
        report[bank] = dict(layers=count, repaired=sum(map(len,changes.values())),
                            added=sum(b-a for d in changes.values() for a,b in d.values()),
                            archives=sorted(folder+name for name in changes))
    return report
