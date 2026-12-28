"""Build the cumulative preview.97 update from a verified preview.96 archive.

Apply the complete-row room save checks to both editions. Retain all
unrelated members byte for byte, including the client and server.
"""
import hashlib
import json
import re

from fix_stalls import LOCALIZATION, PACKAGE, encode

BASE_SOURCE = 'cfb3c084ab56828b81ee36ada89740a61c6d3b0a'
PRIOR = '2.6.0-preview.96'
VERSION = '2.6.0-preview.97'
KEY = 'roomSnapshot20261228'
RELAY = {
    'trainer/lan_save.py': '69095a97d7e6f34a4cb26f4c35843923f3d3237c6584ecaa4699fa1b6440cdcf',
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
