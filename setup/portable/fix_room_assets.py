"""Rebuild the paired preview.81 room fixes from the pinned .80 archives."""
from functools import lru_cache
import json
import posixpath
import re

from fix_odesa import CLIENT, SERVER, LIBRARY, digest
from fix_stalls import PACKAGE, build_overlay, encode, fit, mob_index, once
from repair_room_sprites import PREFIX, STOCK
from pvf_overlay import sync_pin, write_legacy_entries

BASE = {
    CLIENT: '08ede2ae685f044f316829c5a31e81d42f4060f7649d4f65da25766bfbc0bc8d',
    SERVER: '01398b4a4f3fbe38aea87f31d3454b7b8bad4a4fb0d3d8d5e5c31d92cf1df8d0',
    LIBRARY: 'ad6ba5611a9df2bb95b9e2ed88fc9b2dfe1d18305fa1d3d41daed3d7ae821a69',
}
RELAY = {'trainer/dungeon_clear_recovery.py': 'e9bffe0bb178cf7824c5924f19c3353e04cfac0a4a1bfcee8888b28fb718da9c'}
REGIONS = ('map/palaceofload/', 'map/draconiantower/', 'map/odesa2/')
WEST = 'monster/newmonsters/cartel/westcoast/'
JUMP = WEST + 'special_rod_aradman/action/jumpattack.act'
FRUIT = 'passiveobject/actionobject/breakableobject/'
AI = {
    WEST + 'special_rod_aradman/ai/action.ai': 1,
    WEST + 'rod_boss/ai/event.ai': 1,
    'monster/newmonsters/heaven/captain_berhik/ai/event.ai': 1,
    'monster/newmonsters/heaven/captain_berhik_boss/ai/event.ai': 1,
    'monster/newmonsters/cartel/cypher/cypher/ai/event.ai': 1,
    'monster/newmonsters/disguiser/disease_spirit/ai/action.ai': 1,
}
COMMAND = WEST + 'rod_aradman/ai/action.ai'


def clean(data):
    return re.sub(rb'(?s)/\*.*?\*/|//[^\r\n]*', b'', data)


def index(pvf, folder):
    data = clean(pvf.read(folder + '/' + folder + '.lst'))
    return {int(i): folder + '/' + path.decode('cp949').lower().replace('\\', '/')
            for i, path in re.findall(rb'(?m)^[ \t]*(\d+)\s+\x60([^\x60]+)\x60', data)}


def block(data, name):
    match = re.search(rb'(?is)\[' + name + rb'\](.*?)\[/' + name + rb'\]', data)
    return match[1] if match else b''


def bounds(data, default):
    match = re.search(rb'(?i)\[width\]\s*(\d+)\s+(\d+)', data)
    return tuple(map(int, match.groups())) if match else default


def footprint(pvf, path, data, objects):
    """Return a clearance predicate for the base strip only. Extended rows
    have a different origin and are left alone. Special objects include a
    reward count and reward rows, which are not more placements.
    """
    tiles = re.findall(rb'\x60([^\x60]+)\x60', block(data, b'tile'))
    grids = []
    for tile in tiles:
        key = posixpath.normpath(posixpath.join(posixpath.dirname(path),
                                 tile.decode('cp949').lower().replace('\\', '/')))
        grid = clean(pvf.read(key)).lower().split(b'[pass type]')[1].split()
        if len(grid) != 14 * 30:
            raise ValueError('Unexpected collision grid ' + key)
        grids.append(grid)
    fixed = []
    for tag in (b'passive object', b'special passive object'):
        for row in block(data, tag).splitlines():
            fields = row.split()
            if len(fields) != 4 or not fields[0].isdigit():
                continue
            oid, x, y, z = map(int, fields)
            obj = clean(pvf.read(objects[oid])).lower()
            if not z and b'[do not pass]' in obj:
                w, h = bounds(obj, (20, 10))
                fixed.append((x, y, w, h))

    def clear(x, y, w, h):
        if not (w <= x < len(grids)*224-w and h <= y < 480-h):
            return False
        for cx in range((x-w)//16, (x+w)//16+1):
            for cy in range((y-h)//16, (y+h)//16+1):
                if grids[cx//14][cy*14+cx%14] != b'0':
                    return False
        return not any(abs(x-ox) <= w+ow and abs(y-oy) <= h+oh
                       for ox, oy, ow, oh in fixed)

    return clear, len(grids)*224


# Never reassign an actor or reorder the spawn list. The AI list is positional.
SPAWN = re.compile(rb'(?m)^[ \t]*(\d+)[ \t]+\d+[ \t]+-?\d+[ \t]+(-?\d+)[ \t]+(-?\d+)[ \t]+(-?\d+)[ \t]+([^\r\n]+)')


@lru_cache(maxsize=1)
def offsets():
    # Search locally in four-pixel steps, preferring the same lane.
    return sorted(((dx, dy) for dx in range(-192, 193, 4) for dy in range(-192, 193, 4)
                   if dx*dx + dy*dy <= 192**2),
                  key=lambda d: (2*d[0]**2+d[1]**2, abs(d[0]), -d[1], d[0]))


def move_spawns(pvf, path, original, mobs, objects):
    data = clean(original)
    raw = block(original, b'monster')
    if not raw:
        return original, []
    if clean(raw) != raw:
        raise ValueError('Spawn table contains comments ' + path)
    clear, width = footprint(pvf, path, data, objects)
    occupied, pending, changes = [], [], []
    # The bunker and launcher are scenery-mounted. Their sockets need not
    # be traversable. Leave bosses, air spawns and extension layers in place.
    for row in SPAWN.finditer(raw):
        unit, x, y, z = map(int, row.groups()[:4])
        w, h = bounds(clean(pvf.read(mobs[unit])), (24, 10))
        if (unit in (61305, 61306) or z != 0 or b'`[fixed]` `[normal]`' not in b' '.join(row[5].lower().split())
                or not (0 <= x < width and 0 <= y < 480) or clear(x, y, 0, min(h, 8))):
            occupied.append((x, y, w, h))
            continue
        pending.append((row, x, y, w, h))

    # Reserve the player entry rectangle and actual doors for new positions.
    start = re.search(rb'\[dungeon start area\]\s+(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)', data)
    if start:
        x, y, dx, dy = map(int, start.groups())
        occupied.append((x+dx//2, y+dy//2, (dx+1)//2, (dy+1)//2))
    if b'[pathgate pos]' in data:
        gates = data.split(b'[pathgate pos]', 1)[1].split(b'[', 1)[0].split()
        if len(gates) != 8:
            raise ValueError('Unexpected exit list ' + path)
        for key in range(0, 8, 2):
            occupied.append((int(gates[key]), int(gates[key+1]), 32, 16))
    adjusted = bytearray(raw)
    for row, x, y, w, h in pending:
        for dx, dy in offsets():
            nx, ny = x+dx, y+dy
            if not clear(nx, ny, w+2, h+2):
                continue
            if any(abs(nx-ox) <= w+ow and abs(ny-oy) <= h+oh for ox, oy, ow, oh in occupied):
                continue
            occupied.append((nx, ny, w, h))
            changes.append((row, nx, ny))
            break
        else:
            raise ValueError(('No safe nearby position', path, x, y))
    for row, nx, ny in reversed(changes):
        for column, value in ((3, ny), (2, nx)):
            adjusted[row.start(column):row.end(column)] = str(value).encode('ascii')
    if not changes:
        return original, []
    return fit(once(original, raw, bytes(adjusted)), original), changes


def selector(data, expected, original=None):
    """Supply idle only to a tested true-only predicate. Nested assignments
    (such as get random followed by last result) have no branch labels.
    """
    text = clean(data)
    pending, insert = [], []
    for match in re.finditer(rb'(?i)\[(/?think|true|false)\]', text):
        op = match[1].lower()
        if op == b'think':
            pending.append([])
        elif op == b'/think':
            labels = pending.pop()
            if labels == [b'true']:
                insert.append(match.start())
            elif labels not in ([], [b'true', b'false']):
                raise ValueError('Ambiguous AI predicate')
        else:
            pending[-1].append(op)
    if pending or len(insert) != expected:
        raise ValueError('Unexpected number of missing fallback paths')
    for pos in reversed(insert):
        text = text[:pos] + b'[false] [return] -1\r\n' + text[pos:]
    return fit(text, original if original is not None else data)


def dragon(original, unit):
    """Bind both melee indices and the two native movement lookups. Keep
    the legacy flight slots in their original order (dash starts at 5).
    """
    data = clean(original)
    name = b'LooseSeri' if unit == 51 else b'Serimalion'
    bite = b'`' + name + b'AttackInfo/Bite.atk`'
    if unit == 51:
        data = once(data, bite, bite + b'\r\n' + bite)
        data = once(data, b'[etc attack info] \r\n[/etc attack info]', b'')
    extra = (b'[etc attack info]\r\n`' + name + b'AttackInfo/MoveAttack.atk`\r\n'
             + bite + b'\r\n[/etc attack info]\r\n')
    data = once(data, b'[int data]', extra + b'[int data]')
    # An unused motion may still be requested on reset. Reuse this actor's
    # short non-looping recovery pose, with no attack or movement frames.
    slots = block(data, b'etc motion')
    if len(re.findall(rb'\x60[^\x60]*\x60', slots)) != 9:
        raise ValueError('Unexpected flight motion table')
    return fit(once(data, slots, slots.replace(b'``', b'`' + name + b'Animation/Sit.ani`')), original)


def jump(data):
    # Falling and braking used to require seeing one exact frame, then
    # observing a negative velocity after the engine had already landed.
    # Keep the native cues and hit layers. Even without gravity, 600 ms
    # of ascent adds 132 units, less than the last 300 ms of descent.
    motion, tail = data.split(b'[/MOTION]', 1)
    if tail.count(b'[BEHAVIOR]') != 3:
        raise ValueError('Unexpected jump action')
    from fix_cartel_rooms import speed
    result = motion + b'[/MOTION]\r\n'
    result += speed(0, 1, 1, b'[X AXIS] 350\r\n[Z AXIS] 220', b'[ZPOS] [<=] 0')
    result += speed(1, 2, 2, b'[X AXIS] 300')
    result += speed(2, 2, 5, b'[Z AXIS] -500', b'[ZPOS] [>] 0')
    result += speed(3, 3, 5, b'[X AXIS] 0')
    return fit(result, data)


def replacements(pvf):
    mobs = mob_index(pvf)
    objects = index(pvf, 'passiveobject')
    rooms = index(pvf, 'map')
    edits = {}

    def put(key, data):
        original = pvf.read(key)
        if key in edits or len(data) != len(original) or original == data:
            raise ValueError('Unexpected edit ' + key)
        edits[key] = original, data

    moved = {}
    for number, key in rooms.items():
        if key.startswith(REGIONS):
            result, changed = move_spawns(pvf, key, pvf.read(key), mobs, objects)
            if changed:
                moved[number] = len(changed)
                put(key, result)
    if len(moved) != 61 or sum(moved.values()) != 225 or not {2405, 2406, 2416, 11102, 11103} <= moved.keys():
        raise ValueError('Unexpected map coverage')

    for unit in (50, 51):
        path = mobs[unit]
        for key in (path, path[:-4] + '.a12legacy.mob'):
            put(key, dragon(pvf.read(key), unit))
    for key, count in AI.items():
        put(key, selector(pvf.read(key), count))
    raw = pvf.read(COMMAND)
    state = b'[think] [my state] 0.0'
    put(COMMAND, selector(once(raw, state, state + b'\r\n[true]'), 1, raw))
    put(JUMP, jump(pvf.read(JUMP)))

    # The archive contains sprite/monster/MonsterFace.img only. Reuse the
    # current entry's own portrait, never an ID from another creature.
    face = re.compile(rb'(?i)\[face image\]\s+`MonsterFace\.img`\s+\d+')
    corrected = 0
    for key in sorted(set(mobs.values())):
        alias = key[:-4] + '.a12legacy.mob'
        if alias not in pvf.entries:
            continue
        raw = pvf.read(alias)
        bad = face.search(raw)
        if bad:
            main = re.search(rb'(?i)\[face image\]\s+`Monster/MonsterFace\.img`\s+(\d+)', pvf.read(key))
            if not main or int(main[1]) >= 444:
                raise ValueError('Cannot resolve portrait ' + key)
            put(alias, fit(once(raw, bad[0], main[0]), raw))
            corrected += 1
    if corrected != 35:
        raise ValueError('Unexpected portrait coverage')
    # This unused imported profile requests frame 463 in a 444-frame sheet.
    key = mobs[56124]
    raw = pvf.read(key)
    frame = re.search(rb'(?i)\[face image\]\s+`Monster/MonsterFace\.img`\s+463\b', raw)
    put(key, fit(once(raw, frame[0], frame[0][:-3] + b'0'), raw))

    # Both prop variants used unavailable particle names. Keep the number
    # of particles, triggers, timing, and their random ranges unchanged.
    for path in ('fruit_particle.ptl', 'fruitsack_particle.ptl'):
        key = FRUIT + 'particle/' + path
        raw = result = pvf.read(key)
        for i in range(3):
            result = once(result, b'../Animation/fruit_particle%d.ani' % i,
                          b'../Animation/fruitsack2_particle.ani')
        put(key, fit(result, raw))
    key = FRUIT + 'animation/fruitnight_particle.ani'
    put(key, once(pvf.read(key), b'Map/Act7/FieldDay/FruitSackDestroy_r.img',
                  b'Map/Act7/Rampart2/FruitSackDestroy_r.img'))
    return edits


def write_archive(pvf, name, destination):
    if name not in (CLIENT, SERVER) or not pvf.classic or digest(pvf.data) != BASE[name]:
        raise ValueError('Expected the matching preview.80 archive')
    write_legacy_entries(pvf, replacements(pvf), destination)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched, sprites):
    result = build_overlay(files, source, revision, patched, base=BASE,
                           prior='2.6.0-preview.80', version='2.6.0-preview.81',
                           record_key='roomAssets20261217', relay=RELAY)
    package = json.loads(result[PACKAGE])
    expected = json.loads(source['VALIDATION.json'])['roomAssets20261217']['sprites']
    if set(sprites) != {PREFIX + name for name in STOCK} or set(sprites) != set(expected):
        raise ValueError('Incomplete sprite pack set')
    seen = set()
    for item in package['files']:
        key = item['path']
        if key in sprites:
            if (key in seen or item['sha256'] != STOCK[key[len(PREFIX):]]
                    or digest(sprites[key]) != expected[key]):
                raise ValueError('Unexpected sprite hash ' + key)
            item['sha256'] = expected[key]
            result[key] = sprites[key]
            seen.add(key)
    if seen != set(sprites):
        raise ValueError('Missing sprite pin')
    result[PACKAGE] = encode(package)
    return result
