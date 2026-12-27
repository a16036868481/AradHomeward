"""Build preview.89 from the exact previous update and unchanged .69 base.

Supply trainer/market_view.py from that base if absent from the .88 ZIP.
Verify both the previous runtime and the tested sources. Copy all unrelated
members of the selected platform's cumulative archive unchanged.
"""
import hashlib
import json
import re

from fix_stalls import LOCALIZATION, PACKAGE, encode

BASE_SOURCE = '68170ca6cf6fded4e62e96bc7d9f522e5921e417'
PRIOR = '2.6.0-preview.88'
VERSION = '2.6.0-preview.89'
KEY = 'runtimeContinuity20261228'
RELAY = {
    'trainer/bridge.py': '134f84ea58c4a7d788c37c57e5eb9922e2c2e1ab4e294ac904d2c5786e739039',
    'trainer/server.py': '8268d110b0f2752408236732d805a2c241c8509ce0f81d22e7dd48846d392349',
    'trainer/market_view.py': 'e4c8c912172e3429c601fed948730d681ca30e31c52ccdc05123f5bb8c88622e',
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
