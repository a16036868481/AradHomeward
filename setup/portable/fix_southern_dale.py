"""Bound Southern Dale leaps and evasion destinations without changing monster or room data."""
import copy
import re
from pathlib import Path

from fix_odesa import CLIENT, SERVER, LIBRARY, digest
from fix_stalls import build_overlay, fit, once
from patch_quest_data import apply_replacements

BASE = {
    CLIENT: '7c944c3c0e5a38f1f93d79e8b4cc69a229d3f83ce12a25eadf475b2bc5abd49e',
    SERVER: 'e15d4000d6f47d8a8329fc142117b0d03085536ca41ecb963a1b7f60d781e33f',
    LIBRARY: '9f52faaf920efca121fc0f1fe3efcbc0261d1abb281ac3c573d39ebe52ef9ab1',
}
BOGERS = 'monster/newmonsters/grim/grim_bogers/action/'
YORKSHIRE = 'monster/newmonsters/aradman/grim_yorkshire/action/'
PREPARE = BOGERS + 'jump.act'
SLAM = BOGERS + 'jumpattack.act'
DASH = YORKSHIRE + 'dash.act'
LAND = YORKSHIRE + 'jump_attack.act'
LEFT = YORKSHIRE + 'evasion_left.act'
RIGHT = YORKSHIRE + 'evasion_right.act'
TARGETS = {
    LEFT: '76102027e638f1151affce8cc96cbd10f34f3492274c9107df128b05f962b539',
    RIGHT: 'dbac4e441920f3970a0964e7b44993c4a90f6d90d2dead30931964a4222e8130',
    PREPARE: 'aabdd11ffb28888448593b9ee8ac00a5d0124c02f39fbfd16b0ed3336673e4c1',
    SLAM: '3c08929c77e104ce9003f4be7552d2e719d883f1aaa41f5328e97b57252d435b',
    DASH: '93585a8fa6a826ff4d1fb58a9e5d3ca24363525e2d9783a32c7a1916d6913df5',
    LAND: 'a783e3ff20795d2f51c4eab27afdff971710a11fba87915f6bf69cc5b751d42c',
}


def patch_action(path, original):
    if path not in TARGETS or digest(original) != TARGETS[path]:
        raise ValueError('Expected a preview.76 Southern Dale action')
    if path in (LEFT, RIGHT):
        # Room 12006. Keep both sides random, clear of the north wall, the
        # energy balls and the central column. Preserve the vertical span.
        before, after = ((b'200 500', b'330 490') if path == LEFT else (b'700 950', b'710 890'))
        data = once(original, before + b' [RANDOM] 160 300 0', after + b' [RANDOM] 224 364 0')
        # A hit may interrupt a leap. Descent must work even if the teleport
        # frame is skipped, but must not hold a grounded boss in place.
        return fit(data.rstrip() + b'\r\n[TRIGGER]\r\n[ZPOS] [>] 0\r\n[DO BEHAVIOR] [ME] 1\r\n'
                   b'[/TRIGGER]\r\n[BEHAVIOR]\r\n[SET SPEED]\r\n[Z AXIS] -500\r\n'
                   b'[/SET SPEED]\r\n[/BEHAVIOR]\r\n', original)
    if path == PREPARE:
        # The old wind-up applied +1000 on a 600 ms frame before switching
        # actions. Keep the animation grounded until the slam actually starts.
        motion, _ = original.split(b'[TRIGGER]', 1)
        return fit(motion + b'[TRIGGER]\r\n[FRAME] 2 2\r\n[DO BEHAVIOR] [ME] 0\r\n[/TRIGGER]\r\n'
                   b'[BEHAVIOR]\r\n[SET ACTION] [ATTACK] 4 [NOW]\r\n[/BEHAVIOR]\r\n', original)
    if path == SLAM:
        # Keep the original three effects together in behavior 0. A position
        # check and a frame range can each start descent without a target.
        extra = b"""
[TRIGGER]
[FRAME] 0 0
[ZPOS] [<=] 0
[DO BEHAVIOR] [ME] 1
[/TRIGGER]
[BEHAVIOR]
[SET SPEED]
[Z AXIS] 400
[/SET SPEED]
[/BEHAVIOR]
[TRIGGER]
[ZPOS] [>=] 90
[DO BEHAVIOR] [ME] 2
[/TRIGGER]
[TRIGGER]
[FRAME] 2 6
[ZPOS] [>] 0
[DO BEHAVIOR] [ME] 2
[/TRIGGER]
[BEHAVIOR]
[SET SPEED]
[Z AXIS] -500
[/SET SPEED]
[/BEHAVIOR]
[TRIGGER]
[ZSPEED] [<] 0
[ZPOS] [<=] 0
[DO BEHAVIOR] [ME] 3
[/TRIGGER]
[BEHAVIOR]
[SET SPEED]
[Z AXIS] 0
[/SET SPEED]
[/BEHAVIOR]
"""
        return fit(original.rstrip() + extra.replace(b'\n', b'\r\n'), original)
    if path == DASH:
        # Do not add altitude to a moving target's coordinates. Start the
        # follow-up on self before the transparent final frame. Only the
        # original reposition step needs a target.
        data = once(original, b'[FRAME] 1 3', b'[FRAME] 1 1\r\n\t[ZPOS] [<=] 0')
        data = once(data, b'[Z AXIS] 500', b'[Z AXIS] 320')
        data = once(data, b'[POS] -85 0 60', b'[POS] -85 0 0')
        data = once(data, b'[Z AXIS] 70', b'[Z AXIS] -500')
        if data.count(b'[FRAME] 4 4') != 2:
            raise ValueError('Unexpected dash handoff')
        data = data.replace(b'[FRAME] 4 4', b'[FRAME] 3 4')
        data = once(data, b'[ATTACK] 3 [END]', b'[ATTACK] 3 [NOW]')
        data = data.rstrip() + b'\r\n[TRIGGER]\r\n[ZPOS] [>=] 90\r\n[DO BEHAVIOR] [ME] 3\r\n[/TRIGGER]\r\n'
        return fit(data, original)
    # Descend throughout the follow-up, including the long fourth frame.
    # Preserve the original horizontal stop at frame 4.
    data = once(original, b'[FRAME] 0 2', b'[FRAME] 0 3')
    data = once(data, b'[X AXIS] 150', b'[X AXIS] 150\r\n\t[Z AXIS] -500')
    data = once(data, b'[FRAME] 4 4', b'[FRAME] 4 5')
    return fit(once(data, b'[Z AXIS] -150', b'[Z AXIS] -500'), original)


def replacements(pvf, name):
    if name not in (CLIENT, SERVER) or not pvf.classic or digest(pvf.data) != BASE[name]:
        raise ValueError('Expected the corresponding preview.76 archive')
    edits = {}
    for path in TARGETS:
        original = pvf.read(path)
        edits[path] = original, patch_action(path, original)
    return edits


def write_archive(pvf, name, destination):
    """Copy one PVF to a new file, encoding only the changed entries."""
    edits = replacements(pvf, name)
    blocks = []
    for path, change in edits.items():
        size, key, offset = pvf.entries[path]
        start = pvf.base + offset
        # Reuse the existing checked encoder on a single aligned block.
        one = copy.copy(pvf)
        one.base = 0
        one.entries = {path: (size, key, 0)}
        one.data = pvf.data[start:start + ((size + 3) & ~3)]
        blocks.append((start, apply_replacements(one, {path: change})))
    with Path(destination).open('xb') as stream, memoryview(pvf.data) as data:
        pos = 0
        for start, block in sorted(blocks):
            if start < pos or start + len(block) > len(data):
                raise ValueError('Invalid PVF entry range')
            stream.write(data[pos:start])
            stream.write(block)
            pos = start + len(block)
        stream.write(data[pos:])


def update_pin(library, client_sha):
    """Keep the existing client data integrity check in sync."""
    old = bytes.fromhex(BASE[CLIENT])
    if digest(library) != BASE[LIBRARY] or not re.fullmatch('[0-9a-f]{64}', client_sha):
        raise ValueError('Invalid library or client fingerprint')
    new = bytes.fromhex(client_sha)
    if library.count(old) != 1 or new in library:
        raise ValueError('Unexpected client fingerprint')
    return library.replace(old, new, 1)


def build_update(files, source, revision, patched):
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior='2.6.0-preview.76', version='2.6.0-preview.77',
                         record_key='southernDale20261214', relay={})
