"""Build the cumulative preview.92 update from verified preview.91 files.

Use the same placement index for both distributions. Keep every other
member of the selected platform's cumulative archive unchanged.
"""
import hashlib
import json
import re

from fix_stalls import LOCALIZATION, PACKAGE, encode

BASE_SOURCE = '3d5407fbc65c4465d0884e9db734a70300830b5e'
PRIOR = '2.6.0-preview.91'
VERSION = '2.6.0-preview.92'
KEY = 'warehouseConsistency20261228'
INDEX = 'trainer/vault-placements.json'
INDEX_SHA = '66b7526b4f8b8a88f502f82f4bcf714acae6e7fdd64ddbd51cecf39a1f80d63a'
RELAY = {
    'trainer/account_vault.py': 'c12cf6da93e3abc97419f077967d281c6289fa8d54cda45bcd05128407c7b8ec',
    'trainer/bridge.py': '3d8fbf5360be5d4339b0099f4b0293302d870f94463c03729bc1b6f32774018d',
}
DOCS = ['README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json']
CHANGED = {INDEX, *RELAY, LOCALIZATION, PACKAGE, 'release-info.json', *DOCS}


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
    if (INDEX in files or INDEX in loc['runtimeHashes']
            or digest(source[INDEX]) != INDEX_SHA or record['placementIndexSha256'] != INDEX_SHA):
        raise ValueError('Invalid placement index or conflicting base files')
    changes[INDEX] = source[INDEX]
    loc['runtimeHashes'][INDEX] = INDEX_SHA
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
            if name == INDEX or name in checked or row['sha256'] != digest(files[name]):
                raise ValueError('Invalid or duplicate manifest entry for ' + name)
            row['sha256'] = digest(changes[name])
            checked.add(name)
    manifest['files'].append({'path': INDEX, 'sha256': INDEX_SHA})
    checked.add(INDEX)
    if checked != changes.keys():
        raise ValueError('Missing manifest entries for the runtime or documentation')
    changes[PACKAGE] = encode(manifest)
    return changes
