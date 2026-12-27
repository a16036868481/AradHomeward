"""Package the tested x86 presentation library over an exact preview.90 update.

Build setup/localization/build-runtime.cmd with MSVC x86, run the native
regressions and pin the tested DLL in VALIDATION.json before packaging.
Copy every other archive member unchanged. No user data is read or written.
"""
import hashlib
import json
import re

from fix_stalls import LOCALIZATION, PACKAGE, encode

DLL = 'DNF60_ACT12/ACT12/a12_live_score.dll'
OLD_DLL_SHA = 'd3c9d031236e28bfdb4e45e7d8c95bd2a69c5350895845c6fd406c84e647681f'
BASE_SOURCE = 'a4982484ab0b679b87bccb065b37bc07f5e03433'
PRIOR = '2.6.0-preview.90'
VERSION = '2.6.0-preview.91'
KEY = 'paneRecovery20261228'
DOCS = ['README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json']
CHANGED = {DLL, LOCALIZATION, PACKAGE, 'release-info.json', *DOCS}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_update(files, source, revision, runtime):
    """Return only changed members of either platform's cumulative update."""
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
    runtime_hash = digest(runtime)
    if (digest(files[DLL]) != OLD_DLL_SHA or loc['runtimeHashes'][DLL] != OLD_DLL_SHA
            or runtime_hash == OLD_DLL_SHA or runtime_hash != record['clientRuntimeSha256']):
        raise ValueError('Unexpected client presentation library')
    changes = {name: source[name] for name in DOCS}
    changes[DLL] = runtime
    info.update(version=VERSION, baseSourceRevision=BASE_SOURCE, customSourceRevision=revision)
    info[KEY] = record
    loc['version'] = VERSION
    loc['runtimeHashes'][DLL] = runtime_hash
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
