
"""Update the normal Amazing Box pool in matching preview.67 archives."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from fix_gift_packages import Pvf, digest, replace_scripts


CLIENT = 'DNF60_ACT12/ACT12/Script.pvf'
SERVER = 'DNF60_ACT12/ACT12_Server/Script.pvf'
LIBRARY = 'DNF60_ACT12/ACT12/a12_score_base.dll'
BASE_HASHES = {
    CLIENT: '69c84e5550dbbb91fa648a5f9fd5025013290b4123a03414bbaa73407fdc2b95',
    SERVER: 'aeb58dc6a0173490d28c4094d167538689c586172cd7067fe90175e4b89e8625',
    LIBRARY: '2d51807aebd4d3419a7d2925443928ac1ca66677f47ed8fca38a66d70f398640',
}
BOX = 'stackable/ect/chn_random/chn_amazingbox.stk'
GROUP = re.compile(rb'\[int data\]([^\[]+)\[/int data\]')
# Spend part of the first group's fallback probability. The other groups,
# old weighted rewards and the original number of draws are unchanged.
EXTRA_REWARDS = (
    (8, 12000, 5, 0),  # Remy's Touch
    (63014, 100, 1, 1),  # Marbas egg
    (63016, 100, 1, 1),  # Haagenti egg
    (63024, 100, 1, 1),  # Amy egg
)


def rows(raw):
    lines = [line.split(b'//', 1)[0].split() for line in raw.splitlines()]
    return [tuple(map(int, line)) for line in lines if line]


def group_rows(raw):
    return [rows(match[1]) for match in GROUP.finditer(raw)]


def revised_script(original):
    start = original.index(b'[RANDOMBOX]')
    end = original.index(b'[/RANDOMBOX]', start)
    pool = original[start:end]
    matches = list(GROUP.finditer(pool))
    costs = re.search(rb'\[sealing removal item\](.*?)\[/sealing removal item\]', pool, re.S)
    if len(matches) != 3 or not costs or rows(costs[1]) != [(2,), (201, 4), (200, 1)]:
        raise ValueError('Unexpected Amazing Box draws or costs.')
    groups = group_rows(pool)
    if any(not group or len(group[0]) != 3 or
           any(len(row) != 4 for row in group[1:]) for group in groups):
        raise ValueError('Unexpected Amazing Box reward rows.')
    present = {row[0] for group in groups for row in group}
    if present.intersection(row[0] for row in EXTRA_REWARDS):
        raise ValueError('Extra rewards already exist in the Amazing Box.')
    if sum(row[1] for row in groups[0][1:] + list(EXTRA_REWARDS)) > 100_000:
        raise ValueError('Amazing Box weight exceeds the archive limit.')
    added = b''.join(('\t'.join(map(str, row)) + '\r\n').encode('ascii') for row in EXTRA_REWARDS)
    insert = start + matches[0].end(1)
    return original[:insert] + added + original[insert:]


def verify_items(archive):
    indexes = {}
    for category in ('stackable', 'equipment'):
        pattern = rb'^\s*(\d+)[ \t]+\x60([^\x60]+)\x60'
        indexes[category] = {int(item): path.decode('cp949').lower().replace('\\', '/')
                             for item, path in re.findall(pattern, archive.read(
                                 f'{category}/{category}.lst'), re.M)}
    for (item, _, _, _), category in zip(EXTRA_REWARDS, ('stackable', 'equipment', 'equipment', 'equipment')):
        script = archive.read(f'{category}/' + indexes[category][item])
        marker = b'[stackable type]' if category == 'stackable' else b'\x60[creature]\x60'
        if marker not in script:
            raise ValueError(f'Unexpected Amazing Box reward definition for item {item}.')


def prepare(root, output):
    for name, fingerprint in BASE_HASHES.items():
        if digest(root / name) != fingerprint:
            raise ValueError('The installed game is not the preview.67 build: ' + name)
    output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for name in (CLIENT, SERVER):
        archive = Pvf(root / name)
        verify_items(archive)
        updated = revised_script(archive.read(BOX))
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(replace_scripts(archive, {BOX: updated}))
        check = Pvf(path)
        if (check.read(BOX) != updated or check.entries.keys() != archive.entries.keys()
                or any(entry != check.entries[key] for key, entry in archive.entries.items() if key != BOX)):
            raise ValueError('The Amazing Box update changed unrelated scripts.')
        hashes[name] = digest(path)
    library = (root / LIBRARY).read_bytes()
    original = bytes.fromhex(BASE_HASHES[CLIENT])
    replacement = bytes.fromhex(hashes[CLIENT])
    if library.count(original) != 1:
        raise ValueError('The combat runtime is missing its exact script archive pin.')
    library = library.replace(original, replacement)
    (output / LIBRARY).write_bytes(library)
    hashes[LIBRARY] = hashlib.sha256(library).hexdigest()
    return dict(files=hashes, drops=[row[0] for row in EXTRA_REWARDS])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.install, args.output), indent=2))


if __name__ == '__main__':
    main()
