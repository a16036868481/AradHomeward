"""Repair damaged frame streams in the installed .69 asset baseline.

The native directory, encrypted names, entry offsets, sizes and frame IDs
stay fixed. Use intact layers already in the installation. Do not rewrite
an unrecognized archive or change animation timing or collision data.
"""
from pathlib import Path
import struct
import zlib

from fix_odesa import CLIENT, digest
from assets import Npk

PREFIX = CLIENT.rsplit('/', 1)[0] + '/ImagePacks2/'
STOCK = {
    'sprite_character_fighter_effect_jumpsuplex.NPK': '9e93c8a6a579f87ac547e3e8885fe90efd1dfb36abbe157d76313d7f5ead32c4',
    'sprite_character_fighter_effect_junkspin.NPK': 'b0fe765c515c0029ef3123d5907c660b5132830e6e7f8452def3e4b83d14177a',
    'sprite_character_priest_effect_atomicsmash.NPK': '119ee7161e0f11b2d855fea3a87445984f6275a771550528471ca7f785503eeb',
    'sprite_character_priest_effect_chakraofpassion.NPK': '1e28e08c36decffbb716310574c5e6bf7df71e701dcdfc18f7b40880848e2ff0',
    'sprite_character_priest_effect_changehptomp.NPK': 'e4ad8f412d797d943609536fdf02308d1df9e262bb9f67ef8441aa91e3c3ca44',
    'sprite_character_priest_effect_flashglobe.NPK': '6876565f424e88c2fe0a66989eb65bc3c5f1709b68ecf82e032e331c4cbbf70a',
    'sprite_map_towers_illusiontower.NPK': '3ef24a57ead245b7f133a332c716a229adfb3fd3b859040457f17d87d1f52227',
}
FIGHTER = 'sprite/character/fighter/effect/'
PRIEST = 'sprite/character/priest/effect/'
FLASH = PRIEST + 'flashglobe/'
TOWER = 'sprite/map/towers/illusiontower/'
BALL = PRIEST + 'baekho/ball.img'
LIGHT = PRIEST + 'baekho/ball-dodge.img'
BACKDROP = 'sprite/map/towers/deadtower/deadtowerback.img'
EXTRA = {
    BALL: '3cd9f9fae9bdd3b98feba42b57fb85343758df6a3350040c0141fd3c3c7637bd',
    LIGHT: 'f0c7cbbfc3a4896072fa52f6c6291ed59339b457ed679024d708cda5b426d471',
    BACKDROP: '90729f51a401a8e7a1064c8be3298b1e5ea8227884bf5c3862af6cea2fb3d839',
}


def frame(pack, key, index, center=None):
    data, frames = pack.img(key)
    entry = frames[index].copy()
    start = entry.pop('offset')
    payload = data[start:start+entry['length']]
    if center is not None:
        for axis in ('x', 'y'):
            dim = 'mw' if axis == 'x' else 'mh'
            entry[axis] += center - entry[dim]//2
            entry[dim] = center*2
    return entry, payload


def sheet(parts):
    """Integers reference earlier, non-link frames in this sheet."""
    table, body = bytearray(), bytearray()
    for i, item in enumerate(parts):
        if isinstance(item, int):
            if not 0 <= item < i or isinstance(parts[item], int):
                raise ValueError('Invalid link')
            table.extend(struct.pack('<II', 17, item))
        else:
            row, data = item
            table.extend(struct.pack('<9i', row['fmt'], row['comp'], row['w'], row['h'],
                                     len(data), row['x'], row['y'], row['mw'], row['mh']))
            body.extend(data)
    return b'Neople Img File\0' + struct.pack('<4I', len(table), 0, 2, len(parts)) + table + body


def restore_mp(pack):
    # The localized sheet has the same layout and identical first five
    # frames. Recompress losslessly within the shorter original allocation.
    name = PRIEST + 'changehptomp/(18)mpup.img'
    parts = []
    for i, (window, memory) in enumerate(((14, 7), (14, 7), (12, 6), (15, 6), (12, 7), (12, 6), (12, 5))):
        row, payload = frame(pack, name, i)
        raw = zlib.decompress(payload)
        compressor = zlib.compressobj(9, zlib.DEFLATED, window, memory)
        packed = compressor.compress(raw) + compressor.flush()
        if zlib.decompress(packed) != raw:
            raise ValueError('Frame recompression failed')
        parts.append((row, packed))
    return parts


def sheets(pack):
    def first(key, n):
        return [frame(pack, key, i) for i in range(n)]

    up = FIGHTER + 'jumpsuplex/s-up.img'
    yield up, first(up, 2) + [1, frame(pack, up, 3), frame(pack, up, 4), 1, 1, 0]
    yield FIGHTER + 'junkspin/ground.img', first(FIGHTER + 'junkspin/ground-effect.img', 4)
    storm = PRIEST + 'atomicsmash/typhoon.img'
    yield storm, first(storm, 6) + [4, 3, 2, 1, 0]
    for side in ('back', 'front'):
        prefix = PRIEST + 'chakraofpassion/'
        yield prefix + 'top-' + side + '.img', first(prefix + 'normal-' + side + '.img', 2)
    yield PRIEST + 'changehptomp/mpup.img', restore_mp(pack)
    blast = FLASH + 'blast.img'
    yield blast, first(blast, 5) + [4, frame(pack, FLASH + 'after_dodge.img', 6, 185)]
    yield FLASH + 'delay.img', [frame(pack, BALL, i, 68) for i in range(4)] + [2, 1]
    yield FLASH + 'dodge.img', [frame(pack, LIGHT, 0, 48)] + [0]*7
    yield FLASH + 'n-down.img', [frame(pack, BALL, 0, 48), 0, 0, 0]
    yield FLASH + 'n-up.img', [frame(pack, LIGHT, 0, 168), 0]
    # Both tower backgrounds were truncated. The existing tower panorama
    # at slot 12 has the same 640-pixel viewport width.
    for suffix in ('', '2'):
        yield TOWER + 'far_illusiontower' + suffix + '.img', [frame(pack, BACKDROP, 12)]


def repair(root):
    folder = Path(root)/PREFIX
    pack = Npk(folder, all_archives=True)
    files = {}
    for name, expected in STOCK.items():
        data = (folder/name).read_bytes()
        if digest(data) != expected:
            raise ValueError('Unexpected original ' + name)
        files[name] = bytearray(data)
    for key, expected in EXTRA.items():
        if digest(pack.img(key)[0]) != expected:
            raise ValueError('Unexpected fallback layer ' + key)
    changed = set()
    for key, parts in sheets(pack):
        path, offset, size = pack.entries[key]
        result = sheet(parts)
        if key in changed or len(result) > size or offset+size > len(files[path.name]):
            raise ValueError('Unsafe sprite replacement ' + key)
        files[path.name][offset:offset+size] = result.ljust(size, b'\0')
        changed.add(key)
    if len(changed) != 13:
        raise ValueError('Unexpected sprite count')
    pack.img.cache_clear()
    return {PREFIX + key: bytes(data) for key, data in files.items()}
