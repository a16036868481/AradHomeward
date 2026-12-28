"""Apply the confirmed-exit and reconnect changes to the exact preview.101 update.

Supply the unchanged shipping DLL for validation. Copy every archive
member outside CHANGED from the corresponding edition of preview.101.
"""
import json
import re

from fix_failed_reset import DLL, DOCS, digest
from fix_stalls import LOCALIZATION, PACKAGE, encode

BASE_SOURCE = 'c807ed521ad74bbd892872adb3965254ce75868b'
PRIOR = '2.6.0-preview.101'
VERSION = '2.6.0-preview.102'
KEY = 'roomRejoin20261229'
OLD_DLL_SHA = '16ab7989d1405825cbc6260d1d356efa9dabfaddfcefaa62f80ea6159540a88d'
RELAY = {
    'trainer/lan_save.py': 'b0dc456800c604f96cd61f95b8fe0f38e4a981e9ea5465173af5ede89414b54c',
    'trainer/lan_guest.py': 'b84e94278b5f73ca17b22f35f4bcaf076c9a0966a8780fa14b76577b586314e1',
    'trainer/account_vault.py': 'd8de2c2bc5aab08b83048703b55d8215ce7709d2a25017d368cafb52fd9694f1',
}
CHANGED = {*RELAY, LOCALIZATION, PACKAGE, 'release-info.json', *DOCS}


def build_update(files, source, revision, runtime):
    return build_relay_update(files, source, revision, runtime, prior=PRIOR,
                              version=VERSION, base_source=BASE_SOURCE,
                              runtime_sha=OLD_DLL_SHA, key=KEY, relay=RELAY)


def build_relay_update(files, source, revision, runtime, *, prior, version, base_source, runtime_sha, key, relay):
    """Update only the specified Python modules and metadata, keeping the existing display DLL."""
    manifest = json.loads(files[PACKAGE])
    loc = json.loads(files[LOCALIZATION])
    info = json.loads(files['release-info.json'])
    validation = json.loads(source['VALIDATION.json'])
    if (manifest['coveredVersions'] != [prior] or loc['version'] != prior
            or info['version'] != prior or info['customSourceRevision'] != base_source
            or validation['version'] != version or revision == base_source
            or not re.fullmatch('[0-9a-f]{40}', revision)):
        raise ValueError('Unexpected input release, documents or source revision')
    record = validation[key]
    if (files[DLL] != runtime or digest(runtime) != runtime_sha
            or loc['runtimeHashes'][DLL] != runtime_sha or record['clientRuntimeSha256'] != runtime_sha
            or [row['sha256'] for row in manifest['files'] if row['path'] == DLL] != [runtime_sha]):
        raise ValueError('Unexpected client presentation library')
    if record['baseVersion'] != prior or set(record['relaySha256']) != set(relay):
        raise ValueError('Invalid validation report')
    changes = {name: source[name] for name in DOCS}
    for name, old in relay.items():
        current = digest(source[name])
        if (digest(files[name]) != old or loc['runtimeHashes'][name] != old
                or current == old or current != record['relaySha256'][name]):
            raise ValueError('Unexpected runtime module ' + name)
        changes[name] = source[name]
        loc['runtimeHashes'][name] = current
    info.update(version=version, baseSourceRevision=base_source, customSourceRevision=revision)
    info[key] = record
    loc['version'] = version
    changes[LOCALIZATION] = encode(loc)
    changes['release-info.json'] = encode(info)
    manifest['coveredVersions'] = [version]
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
