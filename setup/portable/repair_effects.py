"""Reconstruct two damaged skill directories, retaining all intact IMG streams.

Run on the pinned preview.85 installation. Includes supplemental layers in
these existing archives so no wildcard load order or duplicate name is needed.
"""
from hashlib import sha256
from pathlib import Path
import struct

from assets import Npk
from fallback_frames import draw
from repair_room_sprites import PREFIX, frame, sheet

KICK = PREFIX + 'sprite_character_fighter_effect_strongestlowkick.NPK'
STRIKE = PREFIX + 'sprite_character_priest_effect_darkstrike.NPK'
STOCK = {KICK: '5ab7aca0939e4cc5be925b85950f2d1efde47afc41633d191204319004153a50',
         STRIKE: '4b174af216fbdf1f3013ef690bf5e5c3f5a3568113e3bc17ad2c603df4d6a117'}
K = 'character/fighter/effect/strongestlowkick/'
D = 'character/priest/effect/darkstrike/'
# Offsets checked against embedded frame counts and exact payload ends.
STREAMS = {
    KICK: [(90529, 'dust(normal)', 10), (98508, 'finish', 1), (111510, 'in-circle', 10),
           (144613, 'in-line', 6), (167670, 'leg', 5), (174534, 'spin', 6),
           (191469, 'start', 3), (211008, 'stone(normal)', 6), (211749, 'type-c', 6),
           (947352, 'universe', 1), (1080808, 'wind-1', 13), (1116358, 'wind-2', 13),
           (1131326, 'wind-3', 13), (1141029, 'wind-circle', 1)],
    STRIKE: [(96065, 'strongcut-normal', 5)],
}

# Alternate regional filenames, consolidated art and matching families.
ALIAS = {
    'ani/bug-stone': 'monster/nugol/bug-stone',
    'bug-stone': 'monster/nugol/bug-stone',
    'monsterface': 'monster/monsterface',
    'map/04far1': 'map/04far0', 'map/04mid1': 'map/04mid0',
    'map/act3/vine_dh+bb': 'map/act3/vine_dh_bb',
    'map/act3/gblaradsociety/gblegg_blast': 'map/act3/gblaradsociety/gbleggblast',
    'map/act5/ricu_stone1': 'map/act5/ricu_stone2',
    'map/stormpass/sptile_flip2': 'map/stormpass/sptile2_flip',
    'map/gatebacklight': 'map/gatelight1', 'map/town': 'map/gate',
    'map/breakableobject/seagrass': 'map/breakableobject/seagrass/seagrass1',
    'map/breakableobject/fruitsackdestroy': 'map/act7/fieldday/fruitsackdestroy',
    'map/title/amonmiddle': 'map/title/amonlow', 'map/title/oceanmiddle': 'map/title/oceanlow',
    'map/title/edge': 'map/title/bhm_heoulnok',
    'map/act7/fieldnight/stonetower': 'map/act7/fieldnight/bigpagoda_n',
    'map/antber/bamboo_wall': 'map/act7/fieldday/bamboofence',
    'map/antber/bamboo_cut': 'map/act7/fieldday/bamboo',
    'map/antber/bamboo_destroy': 'map/act7/fieldday/bamboodestroy',
    'map/antber/bamboo_low': 'map/act7/fieldday/bamboos',
    'map/antber/fruit': 'map/act7/fieldday/fruitsack',
    'map/antber/fruit_dumi': 'map/act7/fieldday/fruitsacks',
    'map/antber/fruit_destroy': 'map/act7/fieldday/fruitsackdestroy',
    'map/antber/stonetower': 'map/act7/fieldday/bigpagoda',
    'map/antber/stonelantern': 'map/act7/fieldday/smallpagoda',
    'map/antber/stonelantern_destroy': 'map/act7/fieldday/smallpagodadestroy',
    'map/antber/heavenradio': 'map/act7/fieldday/gentradio',
    'map/antber/heavenradio_destroy': 'map/act7/fieldday/gentradiodestroy',
    'map/antber/rebelarmyradio': 'map/act7/fieldday/cartelradio',
    'map/antber/rebelarmyradio_light': 'map/act7/fieldday/radiolight',
    'map/antber/rebelarmyradio_destroy': 'map/act7/fieldday/cartelradiodestroy',
    'map/village/cartel/object/alarm': 'map/act7/fieldnight/alarm',
    'map/village/cartel/object/alarm_dei': 'map/act7/fieldnight/alarmdestroy',
    'map/village/cartel/object/alarm_sht': 'map/act7/fieldnight/alarmlight',
    'map/village/cartel/object/alarm_nor': 'map/act7/fieldnight/alarmarea',
    'common/activestatus/poisonparticle': 'common/activestatus/poison2',
    'creature/common/dark_explosion1': 'creature/common/dark_explosion_1',
    'creature/common/dark_explosion2': 'creature/common/dark_explosion_2',
    'creature/haagenti/acidraincloud': 'character/mage/effect/acidcloud/cloud',
    'character/fighter/effect/junkspin/backback': 'character/fighter/effect/junkspin/back-normal',
    'character/gunner/effect/satelaser/movedust': 'character/gunner/effect/satelaser/dust',
    'character/priest/effect/bladeofpurewhite/target': 'character/priest/effect/bladeofpurewhite/hit-cross',
    'character/priest/effect/bladeofpurewhite/hook': 'character/priest/effect/bladeofpurewhite/blade',
    'character/priest/effect/bladeofpurewhite/upper': 'character/priest/effect/bladeofpurewhite/blade',
    'character/priest/effect/throwweapon/guwon-scrach': 'character/priest/effect/throwweapon/throw2',
    'character/priest/effect/throwweapon/guwon-spin': 'character/priest/effect/throwweapon/throw1',
    'character/priest/effect/healwind/start': 'character/priest/effect/healwind/buff_light_glow',
    'monster/dog/doberman': 'monster/dog/dog', 'monster/dog/dreckdog': 'monster/dog/maddog',
    'monster/snowman/frenken': 'monster/snowman/louis', 'monster/snowman/frenken_baby': 'monster/snowman/snowman',
    'monster/snowman/blanka': 'monster/snowman/sasquatch', 'monster/snowman/ball': 'monster/snowman/snowball',
    'monster/snowman/rolling': 'monster/snowman/snowball',
    'monster/thief/confusethief': 'monster/thief/thief_male',
    'monster/thief/posoningthief': 'monster/thief/thief_male',
    'monster/scasa/scasa_defalt': 'map/act5/scasaboss',
    'monster/starfish/starfish': 'monster/starfish/tentacle',
    'monster/vehicle/vehicledestroy': 'monster/vehicle/catapultparticle',
    'monster/impossible_goblin/homelessgoblinbottle': 'monster/cartel/homelessgoblinbottle',
    'monster/grim/passiveobject/kagelbomb': 'monster/goblin/passiveobject/kagelbomb',
    'monster/gbl/berserkbg': 'monster/zealot/berserkbg',
    'interface/cashshop': 'interface/cashshop/cashshopimg',
    'interface/skillcutscene/ghost_berserker_teen': 'interface/skillcutscene/(tn)ghost_berserker',
    'interface/skillcutscene/fighter_grap_teen': 'interface/skillcutscene/(tn)fighter_grap',
    'item/title/limit_breakthrough': 'item/title/limit_breakthoguh',
    'item/title/warrior_arad_jp_neko': 'item/title/warrior_arad_jp',
    'item/title/warrior_arad_jp_daruma': 'item/title/warrior_arad_jp',
    'item/avatar/fighter/ch_avata_icon': 'item/avatar/fighter/ft_acap',
    'item/stackable/cash_japan': 'item/stackable/cash',
}
for n in range(1, 5):
    ALIAS['character/swordman/effect/icewaveparticle' + str(n)] = 'character/swordman/effect/icewaveparticle'
for move in ('move', 'stay'):
    for layer, name in (('d', 'dodge'), ('n', 'normal')):
        ALIAS['character/priest/effect/exorcist/' + move + '-' + layer] = 'character/priest/effect/exorcist/' + name
for action in ('throw', 'move', 'sit', 'damagedown'):
    for layer, filename in (('acc201', 'acc1'), ('acc202','acc2'), ('hair04','hcc1')):
        ALIAS['monster/goblin/equipment/' + layer + '/' + action] = 'monster/goblin/equipment/' + filename


def recover(root):
    result = {}
    for path, expected in STOCK.items():
        data = (root/path).read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError('Unexpected source archive ' + path)
        rows = STREAMS[path]
        parser = Npk.__new__(Npk)
        parser.entries = {}
        for j, (offset, stem, count) in enumerate(rows):
            end = rows[j+1][0] if j+1 < len(rows) else len(data)
            key = (K if path == KICK else D) + stem
            parser.entries[key] = (root/path, offset, end-offset)
            img, frames = parser.img(key)
            if len(frames) != count or max(r['offset']+r['length'] for r in frames if 'offset' in r) != len(img):
                raise ValueError('Invalid embedded stream ' + key)
            result[key] = img
        parser.img.cache_clear()
    return result


def alias(pack, stem, count):
    name = 'sprite/' + ALIAS[stem] + '.img'
    raw, frames = pack.img(name)
    if not frames:
        raise ValueError('Empty alternate layer ' + name)
    if len(frames) == count:
        return raw
    # In the combined ice-wave atlas each shard owns a run of 17 frames.
    first = 17*(int(stem[-1])-1) if stem.startswith('character/swordman/effect/icewaveparticle') else 0
    if first + count > len(frames) and first:
        raise ValueError('Unexpected ice particle atlas')
    parts, used = [], {}
    for i in range(count):
        index = first + min(i, len(frames)-1)
        seen = set()
        while 'link' in frames[index]:
            if index in seen:
                raise ValueError('Cyclic alternate frame')
            seen.add(index)
            index = frames[index]['link']
        if index in used:
            parts.append(used[index])
        else:
            used[index] = i
            parts.append(frame(pack, name, index))
    return sheet(parts)


def archive(images):
    # Same fixed-width path format as trainer/assets.py and the standard
    # directory checksum used by localization/localize_popup_captions.
    mask = ('puchikon@neople dungeon and fighter ' + 'DNF'*73 + '\0').encode('ascii')
    header = bytearray(b'NeoplePack_Bill\0' + struct.pack('<I', len(images)))
    offset = 52 + 264*len(images)
    body = bytearray()
    for name, data in sorted(images.items()):
        path = Path(name)
        if path.is_absolute() or '..' in path.parts or not name.endswith('.img') or not name.startswith('sprite/'):
            raise ValueError('Unexpected sprite path')
        encoded = name.replace('/', '\\').encode('cp949')
        if len(encoded) >= 256 or b'\0' in encoded:
            raise ValueError('Invalid sprite name')
        header.extend(struct.pack('<II', offset+len(body), len(data)))
        header.extend(bytes(a ^ b for a,b in zip(encoded.ljust(256,b'\0'), mask)))
        body.extend(data)
    return bytes(header) + sha256(header[:len(header)//17*17]).digest() + body


def rebuild(root, pack, missing, origins):
    layers = recover(root)
    groups = {KICK: {}, STRIKE: {}}
    report = {}
    for name, count in sorted(missing.items()):
        if name in pack.entries or not 1 <= count <= 128:
            raise ValueError('Unexpected replacement ' + name)
        stem = name[7:-4]
        if stem in layers:
            data, method = layers.pop(stem), 'recovered'
        elif stem in ALIAS:
            data, method = alias(pack, stem, count), 'alternate'
        else:
            anchor = origins.get(name, (0, 0))
            data = sheet([draw(stem + '.img', anchor, i, count) for i in range(count)])
            method = 'generated'
        frames, = struct.unpack_from('<I', data, 28)
        if frames < count:
            raise ValueError('Insufficient frames ' + name)
        report[name] = (method, frames)
        group = STRIKE if stem.startswith(('character/priest/', 'monster/', 'creature/')) else KICK
        groups[group][name] = data
        if len(report) % 8 == 0:
            pack.img.cache_clear()
    if layers:
        raise ValueError('Unclaimed original layers')
    return {k:archive(v) for k,v in groups.items()}, report
