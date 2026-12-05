"""Restore dialogue fields removed from the client's aliased gatekeeper object."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patch_quest_data import Pvf, write_replacements

OBJECT = 'passiveobject/monster/gatekeeper/gatekeeper.obj'
LEGACY = 'passiveobject/monster/gatekeeper/gatekeeper.a12legacy.obj'
ARCHIVES = ('DNF60_ACT12/ACT12/Script.pvf', 'DNF60_ACT12/ACT12_Server/Script.pvf')
LIBRARY = 'DNF60_ACT12/ACT12/a12_score_base.dll'
STATE = 'setup/gift-repair.json'
MONSTERS = (50073, 50074, 50075, 50076)
DIALOGUE = (3650, 3651)
PREFIX = b'3650\r\n3651\r\n'
# Reuse only trailing padding, keeping every PVF offset and entry length intact.
PADDING = b' \r\n\r\n \r\n\r\n\r\n'
MARKER = b'[int data]\r\n'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def object_integers(script):
    match = re.search(rb'\[int data\](.*?)\[/int data\]', script, re.S)
    if not match:
        raise ValueError('Missing gatekeeper integer data.')
    values = re.sub(rb'//[^\r\n]*', b'', match[1]).split()
    if any(not re.fullmatch(rb'\d+', value) for value in values):
        raise ValueError('Unexpected gatekeeper integer data.')
    return tuple(map(int, values))


def legacy_pair(script):
    """Recognize both exact supported states so interrupted builds can resume."""
    if script.count(MARKER) != 1 or len(PREFIX) != len(PADDING):
        raise ValueError('Unexpected gatekeeper object framing.')
    start = script.index(MARKER) + len(MARKER)
    values = object_integers(script)
    if values == MONSTERS:
        if not script.endswith(PADDING):
            raise ValueError('Missing reviewed gatekeeper padding.')
        before = script
    elif values == DIALOGUE + MONSTERS and script[start:].startswith(PREFIX):
        before = script[:start] + script[start+len(PREFIX):] + PADDING
    else:
        raise ValueError('Unsupported gatekeeper object fields.')
    after = (before[:start] + PREFIX + before[start:])[:-len(PADDING)]
    if len(before) != len(after) or object_integers(after) != DIALOGUE + MONSTERS:
        raise ValueError('Gatekeeper dialogue repair failed verification.')
    if script not in (before, after):
        raise ValueError('Unrecognized gatekeeper repair state.')
    return before, after


def archive_pair(path):
    pvf = Pvf(path)
    if not pvf.classic or object_integers(pvf.read(OBJECT)) != DIALOGUE + MONSTERS:
        raise ValueError('Unsupported canonical gatekeeper definition.')
    current = pvf.read(LEGACY)
    before, after = legacy_pair(current)
    result = []
    for target in (before, after):
        if target == current:
            result.append(bytes(pvf.data))
        else:
            with TemporaryDirectory(dir=path.parent) as folder:
                candidate = Path(folder) / 'Script.pvf'
                write_replacements(copy.copy(pvf), {LEGACY: (current, target)}, candidate)
                result.append(candidate.read_bytes())
    return result


def install(root):
    root = Path(root)
    state = json.loads((root / STATE).read_text('utf-8-sig'))
    payloads = {}
    variants = {}
    for name in ARCHIVES:
        before, after = archive_pair(root / name)
        variants[name] = (digest(before), digest(after))
        if state['files'][name] not in variants[name]:
            raise ValueError('The staged script does not match its build record: ' + name)
        payloads[name] = after
    before_pin, after_pin = (bytes.fromhex(value) for value in variants[ARCHIVES[0]])
    library = (root / LIBRARY).read_bytes()
    pins = [pin for pin in (before_pin, after_pin) if library.count(pin) == 1]
    if len(pins) != 1:
        raise ValueError('Unexpected client archive fingerprint in the compatibility library.')
    old_library = library.replace(pins[0], before_pin)
    new_library = library.replace(pins[0], after_pin)
    if state['files'][LIBRARY] not in (digest(old_library), digest(new_library)):
        raise ValueError('The compatibility library does not match its build record.')
    payloads[LIBRARY] = new_library
    # Stage everything before replacing any installation file. Both accepted
    # hashes above allow a retry after interruption before the record is saved.
    with TemporaryDirectory(dir=root / 'setup') as folder:
        for index, (name, data) in enumerate(payloads.items()):
            candidate = Path(folder) / str(index)
            candidate.write_bytes(data)
            if digest(candidate.read_bytes()) != digest(data):
                raise ValueError('Could not verify the staged gatekeeper repair.')
        for index, (name, data) in enumerate(payloads.items()):
            if (root / name).read_bytes() != data:
                (Path(folder) / str(index)).replace(root / name)
            state['files'][name] = digest(data)
        record = Path(folder) / 'record.json'
        record.write_text(json.dumps(state) + '\n', encoding='utf-8')
        record.replace(root / STATE)
    return dict(dialogue=list(DIALOGUE), monsters=list(MONSTERS),
                files={name: digest(data) for name, data in payloads.items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    print(json.dumps(install(parser.parse_args().root)))
