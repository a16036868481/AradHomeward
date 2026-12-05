"""Make physical Skill Style Plus vouchers usable without resetting skills."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patch_quest_data import Pvf
from fix_gift_packages import replace_scripts

SCRIPT = 'stackable/cash/skilltree_plusitem.stk'
ORIGINAL = '56de28384a5ff6685f3d35c1c4e028e398ca412b55b835ae43d11f957abbcaa4'
OLD_TYPE = b'[stackable type] `[etc]` 0'
NEW_TYPE = b'[stackable type] `[booster]` 0'
REWARD = b'[booster info]\r\n[etc]\r\n1\r\n821 1 1\r\n[/etc]\r\n[/booster info]\r\n'
ARCHIVES = ('DNF60_ACT12/ACT12/Script.pvf', 'DNF60_ACT12/ACT12_Server/Script.pvf')
LIBRARY = 'DNF60_ACT12/ACT12/a12_score_base.dll'
FILES = ARCHIVES + (LIBRARY,)
STATE = 'setup/gift-repair.json'
PENDING = 'setup/skill-style-resource-update'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def voucher_script(current):
    if digest(current) == ORIGINAL:
        if current.count(OLD_TYPE) != 1 or b'[booster info]' in current:
            raise ValueError('Unexpected physical skill voucher definition.')
        return current.replace(OLD_TYPE, NEW_TYPE) + REWARD
    if current.endswith(REWARD) and current.count(NEW_TYPE) == 1:
        before = current[:-len(REWARD)].replace(NEW_TYPE, OLD_TYPE)
        if digest(before) == ORIGINAL:
            return current
    raise ValueError('Unsupported physical skill voucher definition.')


def atomic_replace(path, data):
    with TemporaryDirectory(dir=path.parent) as folder:
        candidate = Path(folder) / path.name
        candidate.write_bytes(data)
        candidate.replace(path)


def recover(root):
    """Resume an interrupted build without accepting unknown installation bytes."""
    pending = root / PENDING
    journal = pending / 'transaction.json'
    if not journal.is_file():
        return False
    transaction = json.loads(journal.read_text('utf-8'))
    before, after = transaction['before'], transaction['after']
    recorded = json.loads((root / STATE).read_text('utf-8-sig'))
    if (recorded not in (before, after) or set(transaction['files']) != set(FILES)
            or set(before['files']) != set(after['files'])
            or {k: v for k, v in before.items() if k != 'files'} !=
               {k: v for k, v in after.items() if k != 'files'}
            or any(before['files'][name] != after['files'][name]
                   for name in before['files'] if name not in FILES)):
        raise ValueError('Unexpected pending skill voucher build record.')
    payloads = {}
    for index, name in enumerate(FILES):
        data = (pending / str(index)).read_bytes()
        if (digest(data) != after['files'][name]
                or digest((root / name).read_bytes()) not in
                   (before['files'][name], after['files'][name])):
            raise ValueError('Pending skill voucher resources do not match their record.')
        payloads[name] = data
    for name, data in payloads.items():
        if (root / name).read_bytes() != data:
            atomic_replace(root / name, data)
    atomic_replace(root / STATE, (json.dumps(after) + '\n').encode('utf-8'))
    # Delete only this build's fixed files, never recurse over installation data.
    journal.unlink()
    for index in range(len(FILES)):
        (pending / str(index)).unlink()
    pending.rmdir()
    return True


def install(root):
    root = Path(root)
    recover(root)
    state = json.loads((root / STATE).read_text('utf-8-sig'))
    payloads = {}
    old_client_hash = None
    for name in ARCHIVES:
        archive = Pvf(root / name)
        if not archive.classic or digest(archive.data) != state['files'][name]:
            raise ValueError('The staged skill voucher archive does not match its build record.')
        original = archive.read(SCRIPT)
        updated = voucher_script(original)
        payloads[name] = (bytes(archive.data) if original == updated else
                          bytes(replace_scripts(archive, {SCRIPT: updated})))
        if name == ARCHIVES[0]:
            old_client_hash = hashlib.sha256(archive.data).digest()
    library = (root / LIBRARY).read_bytes()
    if digest(library) != state['files'][LIBRARY] or library.count(old_client_hash) != 1:
        raise ValueError('The skill voucher compatibility library does not match its archive.')
    payloads[LIBRARY] = library.replace(old_client_hash, hashlib.sha256(payloads[ARCHIVES[0]]).digest())
    after = copy.deepcopy(state)
    after['files'].update({name: digest(data) for name, data in payloads.items()})
    if after == state:
        return after['files']
    pending = root / PENDING
    pending.mkdir(exist_ok=True)
    # All replacement data and its recovery record are durable before the first
    # installation file changes. The append-only PVF writer preserves all other entries.
    for index, name in enumerate(FILES):
        candidate = pending / str(index)
        candidate.write_bytes(payloads[name])
        if digest(candidate.read_bytes()) != after['files'][name]:
            raise ValueError('Could not verify staged skill voucher data.')
    atomic_replace(pending / 'transaction.json',
                   (json.dumps(dict(before=state, after=after, files=list(FILES))) + '\n').encode('utf-8'))
    recover(root)
    for name in ARCHIVES:
        if Pvf(root / name).read(SCRIPT) != voucher_script(Pvf(root / name).read(SCRIPT)):
            raise ValueError('Could not verify the installed physical skill voucher.')
    return after['files']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    print(json.dumps(install(parser.parse_args().root)))
