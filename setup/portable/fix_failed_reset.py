"""Package the tested x86 presentation library over an exact preview.92 update.

Build setup/localization/build-runtime.cmd with MSVC x86, run the native
regressions and pin the tested DLL in VALIDATION.json before packaging.
Copy every other archive member unchanged. No user data is read or written.
"""
import hashlib
import json
import re

from fix_stalls import LOCALIZATION, PACKAGE, encode

DLL = 'DNF60_ACT12/ACT12/a12_live_score.dll'
OLD_DLL_SHA = '99beaf92bccee3a3fd3b8de49aab38797542a50f5328534f517feed36ca8fab3'
BASE_SOURCE = '6bea93982b12b85ac925206f98d19b7471245f0f'
PRIOR = '2.6.0-preview.92'
VERSION = '2.6.0-preview.93'
KEY = 'failedReset20261228'
DOCS = ['README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json']
CHANGED = {DLL, LOCALIZATION, PACKAGE, 'release-info.json', *DOCS}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_update(files, source, revision, runtime):
    """Return only changed members of either platform's cumulative update."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA, key=KEY)


def build_display_update(files, source, revision, runtime, *, prior, version, base_source, old_dll_sha,
                         key, relay=None, extra_docs=()):
    """Verify the exact parent release and pin its replacement runtime in both manifests."""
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
    runtime_hash = digest(runtime)
    if (digest(files[DLL]) != old_dll_sha or loc['runtimeHashes'][DLL] != old_dll_sha
            or runtime_hash == old_dll_sha or runtime_hash != record['clientRuntimeSha256']):
        raise ValueError('Unexpected client presentation library')
    changes = {name: source[name] for name in (*DOCS, *extra_docs)}
    changes[DLL] = runtime
    relay = relay or {}
    if relay and (record['baseVersion'] != prior or set(record['relaySha256']) != set(relay)):
        raise ValueError('Invalid runtime validation report')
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
    loc['runtimeHashes'][DLL] = runtime_hash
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
