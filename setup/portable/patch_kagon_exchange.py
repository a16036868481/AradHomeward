"""Add the Kagon exchange to both preview.60 script archives."""
import argparse
import hashlib
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fix_gift_packages import Pvf, replace_scripts
from kagon_event import COUPONS, EXCHANGES, GIFT_QUEST, MIN_LEVEL


QUEST_INDEX = 'quest/quest.lst'
GIFT_BOX = 2680493  # Original preview.60 -> .61 archive.
QUESTS = frozenset(EXCHANGES) | {GIFT_QUEST}
QUEST_TEXT = 'quest/quest.chn.str'
NPC = 11
CLIENT = 'DNF60_ACT12/ACT12/Script.pvf'
SERVER = 'DNF60_ACT12/ACT12_Server/Script.pvf'
PROFILE_LIBRARY = 'DNF60_ACT12/ACT12/a12_score_base.dll'
BASE_ARCHIVES = {
    CLIENT: 'a60e75d1492b60f0d678504dce060a25a36fe44f078c710db864c4fa567066d7',
    SERVER: 'a53323a8715404fb611702f22166aa4eeb89d86e2876cc1f42b1ff2fb1f74b7b',
}
TEXTS = {
    'gift': ('卡坤的成长礼盒',
             '达到25级后，可以在我这里领取一次成长礼盒。',
             '找卡坤领取25级成长礼盒。',
             '礼盒里有武器兑换券。打开礼盒后再来找我兑换。'),
    'exchange_0': ('卡坤武器兑换（成长礼盒券）',
                   '带来成长礼盒里的武器兑换券，选一件适合你职业的武器吧。',
                   '交出1张卡坤的武器兑换券（成长礼盒），选择1件武器。',
                   '选好的武器已经放进背包。'),
    'exchange_1': ('卡坤武器兑换（女枪手礼盒券）',
                   '带来女枪手成长礼盒里的武器兑换券，选一件适合你职业的武器吧。',
                   '交出1张卡坤的武器兑换券（女枪手礼盒），选择1件武器。',
                   '选好的武器已经放进背包。'),
}
TEXT_FIELDS = ('name', 'depend message', 'condition message', 'solve message')
INDEX_ROW = re.compile(rb'^\s*(\d+)[ \t]+`([^`]+)`', re.M)


def file_index(pvf, name):
    return {int(id_): path.decode('cp949').lower().replace('\\', '/')
            for id_, path in INDEX_ROW.findall(pvf.read(name))}


def check_catalog(pvf):
    if file_index(pvf, 'npc/npc.lst').get(NPC) != 'kagon.npc':
        raise ValueError('The Kagon NPC index does not match.')
    if file_index(pvf, 'string.lst').get(11) != QUEST_TEXT:
        raise ValueError('The game quest string index does not match.')
    items = file_index(pvf, 'stackable/stackable.lst')
    for item in (GIFT_BOX, *COUPONS):
        script = pvf.read('stackable/' + items[item])
        if ((item != GIFT_BOX and b'`[material]`' not in script) or
                (item == GIFT_BOX and str(COUPONS[0]).encode() not in script)):
            raise ValueError(f'Unexpected growth event item {item}.')
    equipment = file_index(pvf, 'equipment/equipment.lst')
    for job, _, rewards in EXCHANGES.values():
        for item in rewards:
            script = pvf.read('equipment/' + equipment[item])
            jobs = re.search(rb'\[usable job\](.*?)\[/usable job\]', script, re.S)
            if (not jobs or f'`[{job}]`'.encode() not in jobs[1] or b'[required skill]' in script or
                    not re.search(rb'^\[minimum level\][ \t]+25\b', script, re.M)):
                raise ValueError(f'Unexpected restrictions on weapon {item}.')


def definition(text_key, job, coupon, rewards, level=MIN_LEVEL):
    grade = 'normaly repeat' if coupon else 'common unique'
    kind = 'seeking' if coupon else 'meet npc'
    targets = f'{coupon} 1' if coupon else str(NPC)
    reward_field = 'reward selection int data' if coupon else 'reward int data'
    lines = [
        f'[grade] `[{grade}]`', f'[npc index] {NPC}', f'[complete npc index] {NPC}',
        '[delete npc index] -1', '[event] 0', '[exposed by npc] 1',
        f'[job] `[{job}]`', '[grow type] -1', f'[level] {level} 99',
        '[appear map] -1 -1 -1 -1', f'[type] `[{kind}]`', '[sub type] -1',
        '[int data]', targets, '[/int data]', '[reward type] `[item]`',
        f'[{reward_field}]', *(f'{item} 1' for item in rewards), f'[/{reward_field}]',
    ]
    for field in TEXT_FIELDS:
        string = f'<11::arad_kagon_{text_key}_{field.replace(" ", "_")}>'
        lines.append(f'[{field}] {string}' if field == 'name' else f'[{field}]\r\n{string}')
    return ('\r\n'.join(lines) + '\r\n').encode('ascii')


def patch_archive(pvf):
    check_catalog(pvf)
    if QUESTS.intersection(file_index(pvf, QUEST_INDEX)):
        raise ValueError('The Kagon quest numbers are already in use.')
    scripts = {GIFT_QUEST: definition('gift', 'all', None, (GIFT_BOX,))}
    for quest, (job, coupon, weapons) in EXCHANGES.items():
        scripts[quest] = definition(f'exchange_{COUPONS.index(coupon)}', job, coupon, weapons)
    paths = {quest: f'kagon/arad_growth_{quest}.qst' for quest in scripts}
    additions = {f'quest/{paths[quest]}': script for quest, script in scripts.items()}
    index_rows = ''.join(f'{quest}\t`{path}`\r\n' for quest, path in paths.items()).encode('ascii')
    string_rows = ''.join(f'arad_kagon_{key}_{field.replace(" ", "_")}>{value}\r\n'
                          for key, words in TEXTS.items() for field, value in zip(TEXT_FIELDS, words))
    strings = pvf.read(QUEST_TEXT)
    if b'arad_kagon_' in strings:
        raise ValueError('The Kagon quest text keys already exist.')
    updated = {
        QUEST_INDEX: pvf.read(QUEST_INDEX).rstrip(b'\r\n') + b'\r\n\r\n' + index_rows,
        QUEST_TEXT: strings.rstrip(b'\r\n') + b'\r\n\r\n' + string_rows.encode('gb18030'),
    }
    return replace_scripts(pvf, updated, additions), {**updated, **additions}


def build(root, output):
    output.mkdir()
    summary = {}
    with TemporaryDirectory(dir=output) as folder:
        staged = Path(folder)
        for name, expected in BASE_ARCHIVES.items():
            pvf = Pvf(root / name)
            if hashlib.sha256(pvf.data).hexdigest() != expected:
                raise ValueError('This builder requires the matching preview.60 script archive: ' + name)
            data, expected_entries = patch_archive(pvf)
            candidate = staged / ('client.pvf' if name == CLIENT else 'server.pvf')
            candidate.write_bytes(data)
            check = Pvf(candidate)
            if (len(check.entries) != len(pvf.entries) + len(QUESTS) or
                    any(check.read(entry) != value for entry, value in expected_entries.items())):
                raise ValueError(f'Kagon script archive verification failed for {name}.')
            summary[name] = (candidate, hashlib.sha256(data).hexdigest())
        dll = (root / PROFILE_LIBRARY).read_bytes()
        original = bytes.fromhex(BASE_ARCHIVES[CLIENT])
        if dll.count(original) != 1:
            raise ValueError('The combat profile is missing the exact client archive fingerprint.')
        updated = dll.replace(original, bytes.fromhex(summary[CLIENT][1]))
        profile = staged / 'profile.dll'
        profile.write_bytes(updated)
        summary[PROFILE_LIBRARY] = (profile, hashlib.sha256(updated).hexdigest())
        for name, (file, digest) in summary.items():
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            file.rename(target)
            print(digest, name, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.root, args.output)
