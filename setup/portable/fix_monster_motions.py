"""Match the ACT12 native monster state machines to their shipped motion tables."""
import re

from fix_stalls import CLIENT, SERVER, LIBRARY, digest, build_overlay, mob_index
from pvf_overlay import sync_pin, write_entries

BASE = {
    CLIENT: '81e6ff375399619c24027b5c31e631fc3a0945201d50c953c893536d67bd52ac',
    SERVER: '1d79e6dab2afb4af17ecec49c252069cdcb6862d16e1193cf589648e83f78fae',
    LIBRARY: 'cfa2ad3f23bbc0acf9a21eda8f8f7865a0ff4a26800458f414a7cb84b9bcc254',
}
CLIENT_SHA = 'dc3576f30be2a0e71fd1183d6c4ef5d53636267b87c9b3556c812e26a6a2f856'
# At 1010 an eight-attack/one-extra profile was supplied to a five-attack/
# four-extra state machine. The second breath phase then had no animation.
# Use complete, ordered groups, not appended duplicates or placeholder frames.
ATTACK = (40, 251, 600, 900, 901, 902, 904, 1010, 1022, 1072, 50093, 60006, 60010, 60030, 60103)
EXTRA = (60004, 60012, 61305)
OVERTURN = (1083, 1086, 1087, 1088, 60030)
PARAMETERS = (70, 280, 281, 501, 702, 1079, 1093, 1097)
TARGETS = frozenset(ATTACK + EXTRA + OVERTURN + PARAMETERS)
GROUP = (b'attack kind', b'attack motion', b'etc motion', b'attack info', b'int data')


def clean(data):
    return re.sub(rb'(?s)/\*.*?\*/|//[^\r\n]*', b'', data)


def field(data, name):
    tag = rb'(?mi)^[ \t]*\[' + name + rb'\]'
    if name.endswith(b'motion') and name not in GROUP:
        tag += rb'[ \t]*\x60[^\x60\r\n]+\x60'
    else:
        tag += rb'(?s:.*?)\[/' + name + rb'\]'
    found = re.findall(tag, data)
    if len(found) > 1:
        raise ValueError('Ambiguous group ' + name.decode())
    return found[0] if found else b''


def fields(monster):
    names = []
    if monster in ATTACK:
        names.extend(GROUP)
    if monster in EXTRA:
        names.append(b'etc motion')
    if monster == 60012:
        names.append(b'waiting motion')
    if monster in OVERTURN:
        names.append(b'overturn motion')
    if monster in PARAMETERS:
        names.append(b'int data')
    return names


def patch_entry(monster, reference, original):
    if monster not in TARGETS:
        raise ValueError('Unreviewed profile')
    source, text = clean(reference), clean(original)
    for name in fields(monster):
        new, old = field(source, name), field(text, name)
        if not new:
            if old or name not in (b'etc motion', b'attack info', b'int data'):
                raise ValueError((monster, name))
            continue
        if old:
            if text.count(old) != 1:
                raise ValueError('Ambiguous source')
            text = text.replace(old, new, 1)
        else:
            text = text.rstrip() + b'\r\n' + new + b'\r\n'
    # Preserve every unrelated field including stats, levels, loot and names.
    if clean(original).split() == text.split():
        raise ValueError('No change for ' + str(monster))
    return text.ljust(len(original), b' ')


def write_archive(pvf, name, destination):
    if name != CLIENT or digest(pvf.data) != BASE[CLIENT]:
        raise ValueError('Expected preview.83 client data')
    edits = {}
    index = mob_index(pvf)
    for monster in sorted(TARGETS):
        path = index[monster]
        alias = path[:-4] + '.a12legacy.mob'
        current = pvf.read(alias)
        edits[alias] = current, patch_entry(monster, pvf.read(path), current)
    if len(edits) != len(TARGETS):
        raise ValueError('Overlapping aliases')
    return write_entries(pvf, edits, destination, grow_profiles=True)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched):
    if digest(patched[SERVER]) != BASE[SERVER]:
        raise ValueError('The server archive must remain original')
    if digest(patched[CLIENT]) != CLIENT_SHA or patched[LIBRARY][:] != update_pin(files[LIBRARY][:], CLIENT_SHA):
        raise ValueError('Expected the playtested client and matching integrity data')
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior='2.6.0-preview.83', version='2.6.0-preview.84',
                         record_key='monsterMotions20261227', relay={})
