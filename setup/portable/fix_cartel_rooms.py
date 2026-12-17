"""Pinned repairs for the Odesa sandbag rooms and Grozny's imported combat AI."""

from fix_odesa import CLIENT, SERVER, LIBRARY, digest
from fix_stalls import build_overlay, fit, once, section
from pvf_overlay import write_legacy_entries, sync_pin

BASE = {
    CLIENT: '4e5441d011e737dc47665e5f570e0f598b6a4f705a444e3952a8934d726954b5',
    SERVER: 'adad0a7980abf66ac0282fc937810d4d45440c873a44d35fa51b3c8f7aef0ae7',
    LIBRARY: '8a21170c12daef2df5c91a561a6aa0351cfd101b0e4148eb06a1e7a57e7adef1',
}
RELAY = {'trainer/dungeon_clear_recovery.py': '987772a74cd8f4856669fd1b94dd7e9938e2688c0e9f5b647dc928509baa9112'}
WEST = 'monster/newmonsters/cartel/westcoast/'
GROZNY = 'monster/newmonsters/cartel/cypher/'
JUNK = WEST + 'junk_thrower/junk_thrower.a12legacy.mob'
TREE = WEST + 'tree_thrower/ai/rangeaction.ai'
MCGEE = WEST + 'macgee/macgee.a12legacy.mob'
TABLE = GROZNY + 'poltergeistobject/poltergeistobject.a12legacy.mob'
SCARECROW = GROZNY + 'scarecrow/action/move.act'
AIRCROW = GROZNY + 'aircrow/aircrow.a12legacy.mob'
DASH = GROZNY + 'aircrow/action/attack2.act'
WIND = GROZNY + 'aircrow/action/attack3.act'
ROOMS = ('map/odesa2/odesa15.map', 'map/odesa2/odesa15-1.map')


TARGETS = {
    JUNK: 'c17590626fb89c919c924c9d5591933ca7d0affd7231ca326de7f9a9147f4d64',
    TREE: '27d0b1b804e7116764dba0d7c948cf3e3bda2d41c2824ce503b8892fdce14d30',
    MCGEE: 'a7c76e3bd2ed0472e6c4ab5cd34f40505457d4d8705f9659420a9115fb64d9ab',
    TABLE: 'ad007276252f664f26892c898c67e3bddabca5171ffcb5502f3c69ae442a99e1',
    SCARECROW: '0df6535fbc08705033dd3d1131884dd34f8d57a4cb4e05a21e425d2b6002754e',
    AIRCROW: 'c6751762030765a2a84bb8bf516308aa4dd269f79a19ea004f3d499a98c51f3f',
    DASH: '8e144ca9d2429f52cfa81c6699d144dd0f49ad098c243fd5e72c7195305c0d03',
    WIND: 'ca60a17934d9db69d59994e4a5e11b331ce33f0903a89b82baeed8e6f00db49e',
    ROOMS[0]: '77382854774a902d1bde86e999579c584f671e837ba68a1df055d0abfcda8063',
    ROOMS[1]: '0e032ed87ea99523ae8704a371b3f258fa57a8f8079fff449c2e553f221103b5',
}


def table(data, name, values):
    field = section(data, name)
    return data[:field.start(1)] + b'\r\n' + b'\r\n'.join(values) + b'\r\n' + data[field.end(1):]


def patch_entry(path, original):
    if path not in TARGETS or digest(original) != TARGETS[path]:
        raise ValueError('Unexpected source entry ' + path)
    if path in ROOMS:
        # First walkable row starts at y=240. The top two hurtboxes need
        # clearance from the wall as well as the sandbags below them.
        data = once(original, b'61303 1 0 239 242 ', b'61303 1 0 239 264 ')
        data = once(data, b'61300 1 0 308 247 ', b'61300 1 0 308 268 ')
    elif path == JUNK:
        # RangeAction.ai returns 3, 1 and 2 in addition to the direct 0.
        # Use the four native actions and their own trajectories instead
        # of the random generic throw (which can also create a barricade).
        names = (b'Wagon', b'Brick', b'Ladder', b'Nipper')
        data = table(original, b'attack action', [b'`Action/shoot' + v + b'.act`' for v in names])
        data = table(data, b'attack info', [b'`AttackInfo/' + v + b'.atk`' for v in names])
        data = table(data, b'cooltime', [b'12500', b'5000', b'7500', b'2500'])
    elif path == TREE:
        # The single attack selects its own custom direction internally.
        data = once(original, b'is the skill in cooltime()` 1', b'is the skill in cooltime()` 0')
        data = once(data, b'[return] 1', b'[return] 0')
    elif path == TABLE:
        data = table(original, b'attack action', [b'`action/attack.act`', b'`action/RingAttack.act`'])
        data = table(data, b'attack info', [b'`attackinfo/attack.atk`', b'`attackinfo/RingAttack.atk`'])
        data = table(data, b'cooltime', [b'5000', b'6000'])
    elif path == MCGEE:
        # The intro invoked slot 3, replaying the same untargetable clip.
        # Play the complete smoke intro once. Keep death and drops intact.
        data = once(original, b'[come in action] `action/comeIn.act`', b'[come in action] `action/ComeIn2.act`')
        data = once(data, b'500\r\n10\r\n0\r\n10000\r\n', b'500\r\n10000\r\n2000\r\n10000\r\n')
    elif path == SCARECROW:
        # Keep the motion, sound and speech. The old frame-8 gate invoked
        # an empty behavior every time the movement clip looped.
        data = original.split(b'[/MOTION]')[0] + b'[/MOTION]\r\n'
    elif path == AIRCROW:
        # The first new actor in both second-room variants. Restore the
        # dash at range and reserve the wind escape for close contact.
        data = table(original, b'attack action', [b'`action/attack2.act`', b'`action/attack3.act`'])
        data = table(data, b'attack info', [b'`attackinfo/attack2.atk`', b'`attackinfo/attack.atk`'])
    elif path == DASH:
        # The disabled landing gate depended on observing a negative
        # vertical velocity at ground level. Remove the empty speed block
        # and use the nine-frame clip to brake even if a frame is skipped.
        # At double frame duration, missing frame 4 can extend ascent to
        # 800 ms. Keep the hop under 90 units even without gravity.
        data = original.split(b'[/MOTION]')[0] + b'[/MOTION]\r\n'
        data += speed(0, 2, 2, b'[X AXIS] 700', b'[ZPOS] [<=] 0')
        data += speed(1, 3, 3, b'[X AXIS] 500\r\n[Z AXIS] 110', b'[ZPOS] [<=] 0')
        data += speed(2, 4, 4, b'[X AXIS] 250')
        data += speed(3, 5, 5, b'[X AXIS] 100')
        data += speed(4, 6, 8, b'[X AXIS] 0')
        data += speed(5, 4, 8, b'[Z AXIS] -500', b'[ZPOS] [>] 0')
    elif path == WIND:
        # Keep object 8059 and the push at frame 3. Stop before recovery.
        data = original.rstrip() + b'\r\n' + speed(2, 4, 6, b'[X AXIS] 0')
    else:
        raise ValueError(path)
    return fit(data, original)


def speed(index, start, end, axes, condition=b''):
    gate = b'[TRIGGER]\r\n[FRAME] %d %d\r\n' % (start, end)
    if condition:
        gate += condition + b'\r\n'
    return (gate + b'[DO BEHAVIOR] [ME] %d\r\n[/TRIGGER]\r\n' % index
            + b'[BEHAVIOR]\r\n[SET SPEED]\r\n' + axes + b'\r\n[/SET SPEED]\r\n[/BEHAVIOR]\r\n')


def write_archive(pvf, name, destination):
    if name not in (CLIENT, SERVER) or not pvf.classic or digest(pvf.data) != BASE[name]:
        raise ValueError('Expected the corresponding preview.77 archive')
    edits = {}
    for path in TARGETS:
        original = pvf.read(path)
        edits[path] = original, patch_entry(path, original)
    write_legacy_entries(pvf, edits, destination)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched):
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior='2.6.0-preview.77', version='2.6.0-preview.78',
                         record_key='cartelRooms20261215', relay=RELAY)
