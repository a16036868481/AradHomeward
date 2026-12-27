"""Pinned preview.85 -> .86 client resource and animation repair.

Offline only. Does not open game processes, saves or character databases.
"""
from collections import Counter
import json
from pathlib import Path
import posixpath
import re
import struct

from assets import Npk
from fix_stalls import CLIENT, SERVER, LIBRARY, PACKAGE, build_overlay, digest, encode
from pvf_overlay import sync_pin, write_entries
from repair_effects import PREFIX, STOCK, rebuild
from sprite_audit import resource_name, scan, selectors

KEY = 'resourceSafety20261228'
BASE = {
    CLIENT: 'd8266950c7cb5510959de05afdf25d0e6fadceb5bc0ad022ba0661d1d3c2f3db',
    SERVER: '1d79e6dab2afb4af17ecec49c252069cdcb6862d16e1193cf589648e83f78fae',
    LIBRARY: '5227c5eac703e7668400bebe83e3faa9d71e42ecf860765549e3b9a7f9af25cd',
}
CLIENT_SHA = '7f51402043f27b15791f6414ea1b7b9e691ee7c22a4ae0b36eaa0fb7dd357300'
M = 'monster/newmonsters/'
P = 'passiveobject/'
A = P + 'actionobject/'
B = A + 'breakableobject/'
T = P + 'mapobject/trap/'
CH = M + 'blood_an/goblin_chariot/animation/'
FX = A + 'monster/animation/'
BROKEN_POSES = (6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 2, 17, 18)


def clip(name, indices, origin, delay=75):
    """A finite visual-only clip with no collision boxes, events, or logic."""
    name = name.encode('ascii')
    data = struct.pack('<HHI', len(indices), 1, len(name)) + name + b'\0\0'
    for index in indices:
        data += struct.pack('<HHHiiHHI', 0, 0, index, *origin, 1, 12, delay)
    return data


def fill_empty(pvf, path):
    # Exact sibling action names come first. Avoid copying attack boxes
    # from different actors into decorative clips.
    names = {
        CH+'goblin_c/wp/spearattack_w.ani': 'spreaattack_w.ani',
        CH+'goblin_c/hat/spearattack_h.ani': 'spreaattack_h.ani',
        CH+'goblin_b/hat/bowattack2.ani': 'bowattack_h2.ani',
        CH+'goblin_a/pants/move_h.ani': 'move.ani',
        CH+'chariot/spearattack.ani': 'bowattack.ani',
        M+'gbl/blacktentacle/animation/move1.ani': 'move.ani',
        'common/emotionexpression/complex_embossed.ani': 'complex_normal.ani',
        'common/etc/animation/1rankingeffectback2.ani': '3rankingeffectback2.ani',
        'common/etc/animation/2rankingeffectback2.ani': '3rankingeffectback2.ani',
    }
    if path in names:
        return pvf.read(posixpath.join(posixpath.dirname(path), names[path]))
    if path.startswith(M+'tau/') and path.endswith('/horn/attackup.ani'):
        return pvf.read(posixpath.dirname(path) + '/attack1_500.ani')
    if path.startswith(A+'map/nightassault/animation/bamboo_low'):
        return clip('Map/Act7/FieldDay/BambooS.img', [int(path[-5])-1], (-22,-54))
    if path == B + 'animation/telephone_destroy.ani':
        return clip('Map/Village/Telephone_Destroy.img', range(3), (-50,-93))
    if path == P + 'throwitem/animation/earthquake.ani':
        return clip('Common/CommonEffect/EarthQuake.img', range(10), (-260,-370), 50)
    if path == A + 'monster/nicolas/animation/spike.ani':
        return clip('Monster/Spider/SpiderBoss.img', range(34,39), (-241,-375))
    if path.startswith(FX):
        stem = path.rsplit('/', 1)[1]
        if re.fullmatch(r'(?:fullcharge|charge|ball)\d\.ani', stem):
            start = (int(stem[-5])-1)*3
            return clip('Common/CommonEffect/ForceField/ChargeCircle.img', range(start,start+5), (-77,-208))
        if re.fullmatch(r'exp\d\.ani', stem):
            return clip('Common/CommonEffect/ForceField/Blast.img', range(5), (-77,-190))
    raise ValueError('Unreviewed empty clip ' + path)


def fix_name(path, data):
    if path in {'equipment/monster/cosmofiend/animation_'+key+'/down.ani' for key in ('braze', 'overgrowth')}:
        # Movement and all other frames of this clip use the actor's aura.
        size, = struct.unpack_from('<I', data, 4)
        correct = data[4:8+size]
        broken = struct.pack('<I', 20) + b'Monster/CosmoFiend/v'
    elif path in {A+'map/nightassault/animation/fruit_destroy'+i+'.ani' for i in ('2','3')}:
        name = b'Map/Act7/FieldNight/FruitSackDestroy_n'
        broken = struct.pack('<I', len(name)) + name
        correct = struct.pack('<I', len(name)+4) + name + b'.img'
    else:
        return data
    if data.count(broken) != 1:
        raise ValueError('Missing malformed name in ' + path)
    return data.replace(broken, correct)


def valid_pose(name, index, length):
    if not length or index < length:
        raise ValueError('Invalid source selector')
    if name.startswith('sprite/monster/soldier/') and length == 25:
        # Broken-state limb layers use exactly the normal attack, pierce,
        # idle and damage timings. Preserve the corresponding body pose.
        return BROKEN_POSES[index - 25]
    if name.endswith('/nugol/bugboss.img') and 81 <= index <= 89:
        return length - 9 + index - 81
    if name.endswith('/randomkick/kick.img') and index in (9, 10):
        return index - 5
    if name.endswith('/succubus_tri.img') or name.endswith('/grim_crazy_b.img'):
        return 0
    # The remaining tails run past their last frame. Hold the final
    # available sprite while keeping the original frame delays/events.
    return length - 1


IMAGE = re.compile(rb'(?i)\x60([^\x60\r\n]+\.img)\x60\s+(\d+)')


def patch_selectors(path, data, short, totals):
    if path.endswith('.ani'):
        updated = bytearray(data)
        for name, i, offset in selectors(data):
            key = resource_name(name)
            if key in short and i >= short[key]:
                if offset is None:
                    raise ValueError('Unexpected textual selector')
                struct.pack_into('<H', updated, offset, valid_pose(key, i, short[key]))
                totals['frameSelectors'] += 1
        return bytes(updated)
    if not path.endswith(('.equ','.til','.stk','.npc')):
        return data

    def substitute(match):
        key = resource_name(match[1].decode('cp949', 'replace'))
        index = int(match[2])
        if key not in short or index < short[key]:
            return match[0]
        # Hold a legal frame within the same icon family. Preserve script
        # layout, item IDs, statistics, and collision tiles.
        value = str(short[key]-1).encode().rjust(len(match[2]))
        totals['iconAndTileSelectors'] += 1
        return match[0][:-len(match[2])] + value

    return IMAGE.sub(substitute, data)


def connections():
    """Map each bad link to a real file, relative to its caller."""
    out = {}
    def link(key, missing, target):
        out.setdefault(key, {})[missing] = target
    boss = M+'aradman/boss_aradman/boss_aradman'
    for suffix in ('.mob', '.a12legacy.mob'):
        link(boss+suffix, 'action/long_attack.act', 'action/longattack1.act')
    for actor in ('mist/slaveofsiroco_man', 'aradwoman/grim_aradwoman_hidden'):
        link(M+actor+'/action/sit.act', '../animation/weapon/sit.ani', '../animation/weapon/sit_wp.ani')
    link('creature/silverpig/silverpig.cre', 'animation/skill_dodge.ani', '../goldpig/animation/skill_dodge.ani')
    link(P+'monster/cosmofiend/fireball.obj', '/animation/fireballloop.ani', 'animation/fireballloop.ani')
    link(P+'common/gorecrossattack.obj', 'animation/gorecross2.ani', '../character/swordman/animation/gorecross2.ani')
    link(P+'character/fighter/gaiacrasherearthquake.obj', 'attackinfo/earthquake.atk', '../../common/attackinfo/earthquake.atk')
    link(P+'mapobject/breakableobject/hellgate.obj', 'animation/stay2.ani', 'animation/hellgate.ani')
    link(P+'mapobject/obstacle/act4scrock1.obj', '../../../map/marpissa/animation/scrock1.ani',
         '../../../map/marpissalair/animation/scrock1.ani')
    for source, target in (('helipad','helipad'), ('helipadlight','helipad2')):
        link(P+'mapobject/obstacle/act3helipad.obj', '../../../map/behemoth/animation/'+source+'.ani',
             '../../actionobject/common/animation/'+target+'.ani')
    for stem in ('snowball1', 'chn_scent_bag'):
        link(P+'throwitem/'+stem+'.obj', 'animation/snowballattack.ani', '../actionobject/common/animation/snowballattack.ani')
    for fn in ('animation/bombmineactive.ani', 'animation/bombmineready.ani', 'attackinfo/bombmine.atk',
               'particle/bombminedestroy.ptl'):
        link(T+'mineold.obj', fn, '../../throwitem/'+fn)
    for fn in ('earthquake', 'earthquakering'):
        link(P+'monster/dendroid/rodinglosplash.obj', '../common/animation/'+fn+'.ani', '../../common/animation/'+fn+'.ani')
    link(P+'monster/dendroid/rodinglosplash.obj', 'animation/flybombflash.ani', '../../throwitem/animation/flybombflash.ani')
    link(A+'monster/grim/priest_noirfera/action/priest_energy.act', '../animation/fireball.ani',
         '../../grim_seeker/animation/fireball.ani')
    link(A+'monster/icestalactite.obj', 'attackinfo/icestalactite.atk', 'attackinfo/fallingstone.atk')
    for i in range(1,4):
        name = 'animation/motorfangemdestroy0'+str(i)+'.ani'
        link(A+'trap/particle/spinerdestroy.ptl', '../'+name, '../../../mapobject/trap/'+name)
    for stem in ('obstacle_tong', 'obstacle_tong2', 'obstacle_tong3', 'summon_tong'):
        link(B+stem+'.obj', 'particle/aganzo_namutong_particle.ptl', 'particle/aganzo_siktak_particle.ptl')
    for i in range(6):
        link(B+'totem.obj', 'particle/totem_particle'+str(i)+'.ptl',
             'particle/'+('dustdestroy' if i % 2 else 'aganzo_siktak_particle')+'.ptl')
    link(A+'map/bloodbutterfly/action/antnest.act', '../particle/dustdestroy.ptl',
         '../../../breakableobject/particle/dustdestroy.ptl')
    link(A+'map/supplycut/steelbox.obj', 'particle/steelbox.ptl', '../../breakableobject/particle/odesaboxdestroy.ptl')
    link(A+'trap/action/behemothaltar.act', '../particle/behemoth.ptl', '../../breakableobject/particle/dustdestroy.ptl')
    for stem in ('sweepinglegoflotus', 'sweepinglegoflotusfromright'):
        link(T+stem+'.obj', 'particle/sweepinglegoflotus.ptl', 'particle/fume.ptl')
    return out


def replace_script(pvf, key, original, links):
    data = original
    for old, new in links.items():
        target = posixpath.normpath(posixpath.join(posixpath.dirname(key), new))
        if target not in pvf.entries:
            raise ValueError('Missing alternate ' + target)
        pat = rb'\x60' + re.escape(old.encode()).replace(b'/', rb'[\\/]') + rb'\x60'
        data, count = re.subn(pat, b'\x60'+new.encode()+b'\x60', data, flags=re.I)
        if not count:
            raise ValueError('Expected link ' + key + ' ' + old)
    if key == A+'common/bomb.obj':
        data, count = re.subn(rb'(?i)\[basic action\]\s*\x60action[\\/]bombfly.act\x60',
                              b'[basic motion] \x60animation/bombfly.ani\x60', data)
        if count != 1:
            raise ValueError('Unrecognized bomb action')
    elif key == B+'obstacle_tong3.obj':
        # This destructible has no throw action. Let its normal destruction
        # and particles complete, without restarting an idle motion on death.
        data, count = re.subn(rb'(?i)\[last action\]\s*\x60action[\\/]obstacle_tong_throw.act\x60', b'', data)
        if count != 1:
            raise ValueError('Unrecognized terminal action')
    elif not links:
        # Only the optional visual overlay is absent. The body, attack
        # frames, triggers, sounds, and motion remain unchanged.
        data, count = re.subn(rb'(?is)\[sub ani\].*?\[/sub ani\]', b'', data)
        if count != 1 or b'[base ani]' not in data.lower():
            raise ValueError('Unexpected sub-layer ' + key)
    return data.ljust(len(original), b' ')



LAST_FRAME = {
    M+'aradwoman/proto_aradwoman/action/casting.act': 5,
    M+'aradman/grim_aradman_n/action/casting.act': 5,
    M+'aradman/proto_aradman/action/casting.act': 5,
    M+'aradman/grim_neuer/action/casting.act': 5,
    M+'aradman/grim_neuer/action/summon.act': 5,
    A+'monster/queen_soul/action/queen_stay.act': 5,
    A+'monster/queen_soul/action/queen_soul.act': 2,
}
INDEX_CHECKS = (A+'spc/_isilienconverter/action/body.act', A+'spc/action/icedropmanager.act')
BOX, TRAP = B+'action/grim_secret_box.act', A+'trap/action/grim_trap_tile_effect4.act'
EGG, THROW = A+'trap/action/gbleggfast.act', A+'common/action/throw_wave.act'
TOWER = M+'cartel/westcoast/tower/action/attack1.act'
ACTIONS = set(LAST_FRAME) | set(INDEX_CHECKS) | {EGG, THROW, TOWER, BOX, TRAP}


def fix_action(key, data):
    old = data
    if key in LAST_FRAME:
        last = LAST_FRAME[key]
        def bound(m):
            a, b = min(last, int(m[1])), min(last, int(m[2]))
            return b'[FRAME] %d %d' % (a,b)
        data = re.sub(rb'(?i)\[frame\]\s*(\d+)\s+(\d+)', bound, data)
    elif key in INDEX_CHECKS:
        data = re.sub(rb'(?i)\[/index\]', b'[/IS INDEX]', data)
        data = re.sub(rb'(?i)\[random\]\s+(\d+)\s+-\1\b', rb'[RANDOM] -\1 \1', data)
    elif key == EGG:
        # Leave the egg's existing blast on destruction. The tail is a
        # partial trigger with no condition or behavior, not a new action.
        data = re.sub(rb'(?i)\[trigger\]\s*\[limit\]\s*1\s*$', b'', data)
    elif key == THROW:
        data += b'\r\n[/BEHAVIOR]\r\n'
    elif key == TOWER:
        # The unused tower variant points at absent projectile 8006.
        # Use the registered standard straight projectile and keep xmove.
        data = re.sub(rb'(?i)(\[index\]\s*)8006\b', rb'\g<1>8200', data)
    elif key in (BOX, TRAP):
        # Only dangling summons in the legacy variants. Never substitute a
        # different enemy, XP or drops. Preserve their one-shot cleanup.
        expected, count = (b'61151', 1) if key == BOX else (b'61500', 2)
        pattern = rb'(?is)\[summon monster\](?:[ \t]*//[^\r\n]*)?\s*\[index\]\s*' + expected + rb'\b.*?\[/summon monster\]'
        data, actual = re.subn(pattern, b'', data)
        if count != actual:
            raise ValueError('Unknown summon list ' + key)
        if key == TRAP:
            data, actual = re.subn(rb'(?i)\[behavior\]\s*\[/behavior\]', b'[BEHAVIOR]\r\n[DESTROY]\r\n[/BEHAVIOR]', data)
            if actual != 1:
                raise ValueError('Unexpected empty trigger')
    if old == data:
        raise ValueError('Unchanged action ' + key)
    return data.ljust(len(old), b' ')


def object_list(data):
    # Keep all object IDs and line order intact. The two abbreviated
    # paths otherwise leave the laser and lightning without definitions.
    for old, new in ((b'monster/tau/metacowsmalleyelaser', b'monster/tau/metacowsmalleyelaser.obj'),
                     (b'actionobject/common/darkthunderbolt.obj', b'common/darkthunderbolt.obj')):
        pat = rb'\x60' + re.escape(old).replace(b'/', rb'[\\/]') + rb'\x60'
        data, count = re.subn(pat, b'\x60'+new+b'\x60', data, flags=re.I)
        if count != 1:
            raise ValueError('Unexpected object list')
    return data


def edits_for(pvf, empty, short):
    totals = Counter()
    edits = {}
    links = connections()
    for action in ('stay', 'move', 'damage1', 'damage2', 'down', 'overturn', 'sit', 'attack1'):
        links[M+'mist/slaveofsiroco_woman/action/'+action+'.act'] = {}
    for key in (M+'aradman/grim_neuer/action/casting.act', A+'common/bomb.obj', B+'obstacle_tong3.obj'):
        links.setdefault(key, {})
    for key in pvf.entries:
        if key not in links and key not in ACTIONS and key != P+'passiveobject.lst' and not key.endswith(('.ani','.equ','.til','.stk','.npc')):
            continue
        data = updated = pvf.read(key)
        if key in links:
            updated = replace_script(pvf, key, data, links.pop(key))
            totals['linkedScripts'] += 1
        if key in ACTIONS:
            updated = fix_action(key, updated)
            totals['actionChecks'] += 1
        if key == P+'passiveobject.lst':
            updated = object_list(data).ljust(len(data), b' ')
        if key in empty:
            updated = fill_empty(pvf, key)
            totals['emptyClips'] += 1
        elif key.endswith('.ani'):
            updated = fix_name(key, data)
            totals['truncatedNames'] += int(updated != data)
        updated = patch_selectors(key, updated, short, totals)
        if updated != data:
            edits[key] = data, updated
    if links:
        raise ValueError('Unexpected script catalogue ' + str(links.keys()))
    return edits, totals


def require_lengths(pack, limits):
    missing, short = {}, {}
    for name,count in limits.items():
        if name not in pack.entries:
            missing[name] = count
            continue
        path, offset, _ = pack.entries[name]
        with path.open('rb') as src:
            src.seek(offset+28)
            size, = struct.unpack('<I',src.read(4))
        if size < count:
            short[name] = size
    return missing, short


def write_archive(pvf, name, destination, root):
    if name != CLIENT or digest(pvf.data) != BASE[CLIENT]:
        raise ValueError('Expected original preview.85 client')
    limits, origins, empty, counters = scan(pvf)
    pack = Npk(root/PREFIX, True)
    pack.entries.update(Npk(root/PREFIX.replace('Packs2','Packs4'),True).entries)
    missing, short = require_lengths(pack, limits)
    for key in ('sprite/monster/cosmofiend/v','sprite/map/act7/fieldnight/fruitsackdestroy_n'):
        del missing[key]  # repaired in the name tables
    if (len(missing),len(short),len(empty)) != (283,48,32):
        raise ValueError('Unexpected source art inventory')
    edits, totals = edits_for(pvf, empty, short)
    if (len(edits), totals['frameSelectors'], totals['iconAndTileSelectors']) != (196,254,19):
        raise ValueError('Unexpected clip edits')
    return write_entries(pvf, edits, destination, grow_resources=frozenset(edits))


def write_sprites(root, pvf, output):
    """Use an empty output directory. Only run on the .85 manifest."""
    from repair_layers import build_layers
    if digest(pvf.data) != BASE[CLIENT]:
        raise ValueError('Wrong client data')
    manifest = json.loads((root/PACKAGE).read_bytes())
    if manifest['coveredVersions'] != ['2.6.0-preview.85']:
        raise ValueError('Wrong build')
    import hashlib
    for row in manifest['files']:
        if '/ImagePacks' in row['path']:
            with (root/row['path']).open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest() != row['sha256']:
                    raise ValueError('Unexpected sprite source ' + row['path'])
    limits, origins, _, _ = scan(pvf)
    pack = Npk(root/PREFIX, True)
    secondary = Npk(root/PREFIX.replace('Packs2','Packs4'), True)
    missing = {k:v for k,v in limits.items() if k.endswith('.img') and k not in pack.entries
               and k not in secondary.entries}
    if len(missing) != 283:
        raise ValueError('Unexpected source layers')
    images, methods = rebuild(root, pack, missing, origins)
    for name,data in images.items():
        (output/name).parent.mkdir(parents=True,exist_ok=True)
        with (output/name).open('xb') as f:
            f.write(data)
    return methods, build_layers(root, pvf, output)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched, images):
    if digest(patched[SERVER]) != BASE[SERVER] or digest(patched[CLIENT]) != CLIENT_SHA:
        raise ValueError('Unexpected combat data')
    if patched[LIBRARY][:] != update_pin(files[LIBRARY][:], CLIENT_SHA):
        raise ValueError('Expected matching client fingerprint')
    result = build_overlay(files, source, revision, patched, base=BASE,
                           prior='2.6.0-preview.85', version='2.6.0-preview.86',
                           record_key=KEY, relay={})
    manifest = json.loads(result[PACKAGE])
    expected = json.loads(source['VALIDATION.json'])[KEY]['spriteUpdates']
    if len(expected) != 33 or images.keys() != expected.keys() or not STOCK.keys() <= images.keys():
        raise ValueError('Incomplete sprite set')
    rows = {row['path']:row for row in manifest['files']}
    for path, data in images.items():
        if not path.startswith((PREFIX, PREFIX.replace('Packs2','Packs4'))) or not path.endswith('.NPK'):
            raise ValueError('Unexpected resource ' + path)
        before, after = expected[path]
        if rows[path]['sha256'] != before or digest(data) != after or before == after:
            raise ValueError('Invalid sprite fingerprint ' + path)
        rows[path]['sha256'] = after
        result[path] = data
    result[PACKAGE] = encode(manifest)
    return result
