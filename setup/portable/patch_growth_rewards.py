"""Update the paired preview.69 quest scripts and matching combat profile."""
import argparse
import hashlib
import json
from pathlib import Path

from fix_gift_packages import Pvf, digest, replace_scripts
from kagon_event import GIFTS, GIFT_LEVEL, GIFT_QUEST
from patch_kagon_exchange import (CLIENT, SERVER, PROFILE_LIBRARY, QUEST_INDEX, QUEST_TEXT,
                                  TEXT_FIELDS, TEXTS, GIFT_BOX, definition, file_index)


BASE_HASHES = {
    CLIENT: '7fcdbd7a26dbbf47032770f3c7fd503153c134e80817fa7d1082b19f7dcfc469',
    SERVER: '959d6ba6f07643381248cb0cdfdc1e036b0ec64739d329dd6953e77baf4b9e19',
    PROFILE_LIBRARY: '4a0e55675d46e71fecb4693bbc4ea2dc3d8979df6991a419f15ace6eb6593afd',
}
GIFT_TEXT = ('卡坤的职业成长礼盒', '达到5级后，每个角色可以在我这里领取一次本职业的成长礼盒。',
             '找卡坤领取本职业的5级成长礼盒。', '打开礼盒领取补给和下一阶段的礼盒，25级后可凭兑换券换取成长武器。')
DOCUMENT = 'quest/seria/3-1.qst'


def revised_archive(archive):
    quests = file_index(archive, QUEST_INDEX)
    items = file_index(archive, 'stackable/stackable.lst')
    if (quests.get(1331) != DOCUMENT[6:] or
            archive.read('quest/' + quests[GIFT_QUEST]) != definition('gift', 'all', None, (GIFT_BOX,))):
        raise ValueError('Unexpected quest catalog.')
    updated, additions = {}, {}
    index = archive.read(QUEST_INDEX).rstrip(b'\r\n') + b'\r\n'
    for quest, job, box in GIFTS:
        path = f'kagon/arad_growth_{quest}.qst'
        script = archive.read('stackable/' + items[box])
        next_box = box + (1 if job == 'at gunner' else 6)
        if str(next_box).encode() not in script:
            raise ValueError(f'Missing next growth box for {job}.')
        reward = definition('gift', job, None, (box,), GIFT_LEVEL)
        if quest == GIFT_QUEST and quests[quest] == path:
            updated['quest/' + path] = reward
        elif quest in quests or 'quest/' + path in archive.entries:
            raise ValueError(f'Quest number or path already used: {quest}.')
        else:
            index += f'{quest}\t`{path}`\r\n'.encode('ascii')
            additions['quest/' + path] = reward
    updated[QUEST_INDEX] = index
    strings = archive.read(QUEST_TEXT)
    for field, old, new in zip(TEXT_FIELDS, TEXTS['gift'], GIFT_TEXT):
        key = 'arad_kagon_gift_' + field.replace(' ', '_') + '>'
        before = (key + old).encode('gb18030')
        if strings.count(before) != 1:
            raise ValueError(f'Expected exactly one gift string for {field}.')
        strings = strings.replace(before, (key + new).encode('gb18030'))
    updated[QUEST_TEXT] = strings
    # Preserve enemy, dungeon, difficulties, one trial and a maximum holding of one.
    document = archive.read(DOCUMENT)
    for difficulty in (1, 2, 3):
        row = f'262 26 {difficulty} 4067 1 '.encode()
        if document.count(row + b'5 1') != 1:
            raise ValueError('Unexpected language quest drop table.')
        document = document.replace(row + b'5 1', row + b'100 1')
    updated[DOCUMENT] = document
    return replace_scripts(archive, updated, additions), {**updated, **additions}


def prepare(root, output):
    for name, fingerprint in BASE_HASHES.items():
        if digest(root / name) != fingerprint:
            raise ValueError('Expected the preview.69 build: ' + name)
    output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for name in (CLIENT, SERVER):
        archive = Pvf(root / name)
        data, edits = revised_archive(archive)
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        check = Pvf(path)
        if (check.entries.keys() != archive.entries.keys() | edits.keys()
                or any(check.read(key) != value for key, value in edits.items())
                or any(entry != check.entries[key] for key, entry in archive.entries.items() if key not in edits)):
            raise ValueError('Unexpected archive changes: ' + name)
        hashes[name] = hashlib.sha256(data).hexdigest()
    library = (root / PROFILE_LIBRARY).read_bytes()
    old = bytes.fromhex(BASE_HASHES[CLIENT])
    if library.count(old) != 1:
        raise ValueError('The combat profile lacks its exact client script fingerprint.')
    library = library.replace(old, bytes.fromhex(hashes[CLIENT]))
    (output / PROFILE_LIBRARY).write_bytes(library)
    hashes[PROFILE_LIBRARY] = hashlib.sha256(library).hexdigest()
    return hashes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.install, args.output), indent=2))
