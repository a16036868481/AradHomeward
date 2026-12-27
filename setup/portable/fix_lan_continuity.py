"""Build preview.90 from the exact previous update and unchanged .69 base.

Supply unchanged LAN and warehouse modules from the base if absent from the .89 ZIP.
Verify both the previous runtime and the tested sources. Copy all unrelated
members of the selected platform's cumulative archive unchanged.
"""
import hashlib
import json
import re

from fix_stalls import LOCALIZATION, PACKAGE, encode

BASE_SOURCE = 'd80d8f87b7abd75e5cdfaf233d62ae274171c578'
PRIOR = '2.6.0-preview.89'
VERSION = '2.6.0-preview.90'
KEY = 'lanContinuity20261228'
RELAY = {
    'trainer/lan_room.py': '53c247f65812b1edb1cfaff935c886875fbec33880b0c660c65d0340ddca53c7',
    'trainer/lan_save.py': 'a312a0f9f5d9e2bf316690a246caa5d475fdab0d7aac3968904b08452a492543',
    'trainer/lan_guest.py': '660af79e2b03ac4d96f3ad47a02b20d023b010b799a3274d04adcced42476b70',
    'trainer/account_vault.py': '0570e9763bc5904d72f660cbaedd54d8bc6a7b56ec78254480e2b5212662410e',
    'trainer/server.py': '1dcd9a577e0fccb2cc3d2348026882de9cd49f0e48e1a51c832a2dda90eefd61',
}
DOCS = ['README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json']
CHANGED = {*RELAY, LOCALIZATION, PACKAGE, 'release-info.json', *DOCS}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_update(files, source, revision):
    manifest = json.loads(files[PACKAGE])
    loc = json.loads(files[LOCALIZATION])
    info = json.loads(files['release-info.json'])
    validation = json.loads(source['VALIDATION.json'])
    if (manifest['coveredVersions'] != [PRIOR] or loc['version'] != PRIOR
            or info['version'] != PRIOR or info['customSourceRevision'] != BASE_SOURCE
            or validation['version'] != VERSION or revision == BASE_SOURCE
            or not re.fullmatch('[0-9a-f]{40}', revision)):
        raise ValueError('Unexpected input release, documents or source revision')
    record = validation[KEY]
    if record['baseVersion'] != PRIOR or set(record['relaySha256']) != set(RELAY):
        raise ValueError('Invalid validation report')
    changes = {name: source[name] for name in DOCS}
    for name, old in RELAY.items():
        current = digest(source[name])
        if (digest(files[name]) != old or loc['runtimeHashes'][name] != old
                or current == old or current != record['relaySha256'][name]):
            raise ValueError('Unexpected runtime module ' + name)
        changes[name] = source[name]
        loc['runtimeHashes'][name] = current
    info.update(version=VERSION, baseSourceRevision=BASE_SOURCE, customSourceRevision=revision)
    info[KEY] = record
    loc['version'] = VERSION
    changes[LOCALIZATION] = encode(loc)
    changes['release-info.json'] = encode(info)
    manifest['coveredVersions'] = [VERSION]
    checked = set()
    for row in manifest['files']:
        name = row['path']
        if name in changes:
            if name in checked or row['sha256'] != digest(files[name]):
                raise ValueError('Invalid or duplicate manifest entry for ' + name)
            row['sha256'] = digest(changes[name])
            checked.add(name)
    if checked != changes.keys():
        raise ValueError('Missing manifest entries for the runtime or documentation')
    changes[PACKAGE] = encode(manifest)
    return changes
