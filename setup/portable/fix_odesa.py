"""Repair Odesa's two stationary enemy types in the preview.73 release data."""
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patch_quest_data import apply_replacements


CLIENT = 'DNF60_ACT12/ACT12/Script.pvf'
SERVER = 'DNF60_ACT12/ACT12_Server/Script.pvf'
LIBRARY = 'DNF60_ACT12/ACT12/a12_score_base.dll'
REPAIR = 'setup/gift-repair.json'
DEFAULTS = 'runtime/defaults/save-template.json'
LOCALIZATION = 'localization/manifest.json'
BASE = {
    CLIENT: 'a6530dbd8dd07a2e23fb7717c75d91c2aacb4824e33efd3824376154c6bef2bf',
    SERVER: '695a4e98eb9c87f0304e3fa5cddcd74e13776ba5515f28ed61658cb3b169a52d',
    LIBRARY: '659a4e8afafe61290e7e8801afd479021e5bbf0826789476ee39931a9c8d156e',
}
WEST = 'monster/newmonsters/cartel/westcoast/'
LAUNCHER = WEST + 'launcher/'
BUNKER = WEST + 'bunkertank/'
LEGACY = LAUNCHER + 'launcher.a12legacy.mob'
HIT = LAUNCHER + 'action/damage.act'
BUNKER_HIT = BUNKER + 'action/damage1.act'
EVENT = BUNKER + 'ai/event.ai'
EXPECTED = {
    LEGACY: '9dd84d7b7b22ef764c09b642d2cc1177be3623131b2f7a904aaf7b7757ce2921',
    HIT: '0d926d9fadf7f6418e1836993862507aabbde791f1f8bc3b7bc48192f70ed830',
    BUNKER_HIT: '695107c5f8c14a876e0e3838cddc036c69358d52b6952d8a9a2b4e72a3a1643a',
    EVENT: 'cdb6e9e54884c2d6ad9026c221012b83fe643b55ea81451145a8e23889b594ba',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fix_entry(path, original):
    if path not in EXPECTED or digest(original) != EXPECTED[path]:
        raise ValueError('Unexpected Odesa script: ' + path)
    if path == LEGACY:
        # The compatibility entry has one attack slot. Neither numbered
        # action exists in this archive. Pad *outside* the quoted paths.
        updated = original.replace(b'Action/Damage1.act`', b'Action/Damage.act` ')
        updated = updated.replace(b'Action/attack1.act`', b'Action/attack.act` ')
    elif path == EVENT:
        # Bunker has slots 0 and 1. The HP event requests nonexistent
        # slot 2. Its ordinary ai/action.ai continues to choose slot 0.
        updated = b'[ai pattern]\r\n[return] -1\r\n[/ai pattern]\r\n'
    else:
        # The last damage trigger interrupts even a lethal hit with
        # ATTACK 1 NOW. Keep all earlier particles and damage layers.
        start = original.rindex(b'[TRIGGER]')
        suffix = original[start:]
        threshold = b'33' if path == HIT else b'50'
        if (b'[HP] [<=] ' + threshold + b' [%]' not in suffix or
                b'[SET ACTION] [ATTACK] 1 [NOW]' not in suffix):
            raise ValueError('Unexpected damage action layout')
        updated = original[:start]
    return updated.ljust(len(original), b' ')


def repair_archive(pvf, name):
    if not pvf.classic or digest(pvf.data) != BASE[name]:
        raise ValueError('Use the unmodified preview.73 input for ' + name)
    changes = {}
    for path in EXPECTED:
        original = pvf.read(path)
        changes[path] = original, fix_entry(path, original)
    return bytes(apply_replacements(pvf, changes))


def update_metadata(files, hashes):
    """Refresh only the three pinned resources, including the save template."""
    repair = json.loads(files[REPAIR])
    loc = json.loads(files[LOCALIZATION])
    defaults = json.loads(files[DEFAULTS])
    scripts = [f for f in defaults['serverFiles'] if f['name'] == 'Script.pvf']
    if (len(scripts) != 1 or scripts[0]['mutable'] or scripts[0]['sha256'] != BASE[SERVER]
            or loc['runtimeHashes'][LIBRARY] != BASE[LIBRARY]
            or any(repair['files'][key] != value for key, value in BASE.items())):
        raise ValueError('Mismatched preview.73 manifests')
    repair['files'].update(hashes)
    loc['runtimeHashes'][LIBRARY] = hashes[LIBRARY]
    scripts[0]['sha256'] = hashes[SERVER]
    return {path: (json.dumps(doc, ensure_ascii=False, indent=2) + '\n').encode()
            for path, doc in ((REPAIR, repair), (LOCALIZATION, loc), (DEFAULTS, defaults))}


def repair_overlay(client, server, files):
    """Return replacements for both update variants, without writing to disk.

    Pass fresh assets.Pvf readers and the corresponding .73 archive members.
    The release packager updates version, revision and final file hashes.
    """
    for name in BASE:
        if digest(files[name]) != BASE[name]:
            raise ValueError('Unexpected input: ' + name)
    output = {CLIENT: repair_archive(client, CLIENT), SERVER: repair_archive(server, SERVER)}
    # Same single matching client data fingerprint as the gatekeeper repair.
    before = bytes.fromhex(BASE[CLIENT])
    after = hashlib.sha256(output[CLIENT]).digest()
    if files[LIBRARY].count(before) != 1 or after in files[LIBRARY]:
        raise ValueError('Expected a single matching client data fingerprint')
    output[LIBRARY] = files[LIBRARY].replace(before, after, 1)
    output.update(update_metadata(files, {key: digest(data) for key, data in output.items()}))
    return output


def build_update(client, server, files, docs, revision):
    """Build members of a preview.74 overlay from a verified .73 cumulative ZIP.

    client and server are unmodified Pvf readers. files is the .73 archive
    member dictionary of bytes, docs the new source tree's root documents.
    The two platform variants have separate templates and localization pins.
    """
    info = json.loads(files['release-info.json'])
    manifest = json.loads(files['setup/package-sha256.json'])
    loc = json.loads(files[LOCALIZATION])
    prior = '2.6.0-preview.73'
    version = '2.6.0-preview.74'
    if (info['version'] != prior or loc['version'] != prior or
            manifest['coveredVersions'] != [prior] or not re.fullmatch('[0-9a-f]{40}', revision)):
        raise ValueError('Wrong release base or source revision')
    validation = json.loads(docs['VALIDATION.json'])
    repair = validation['odesa20261213']
    if validation['version'] != version:
        raise ValueError('Wrong release documentation')
    changes = repair_overlay(client, server, files)
    for name, field in ((CLIENT, 'clientScriptSha256'), (SERVER, 'serverScriptSha256'),
                        (LIBRARY, 'combatLibrarySha256')):
        if digest(changes[name]) != repair[field]:
            raise ValueError('Unexpected patched hash for ' + name)
    for name in ('README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json'):
        changes[name] = docs[name]
    loc = json.loads(changes[LOCALIZATION])
    loc['version'] = version
    info.update(version=version, baseSourceRevision=info['customSourceRevision'],
                customSourceRevision=revision, odesa20261213=repair)

    def encode(record):
        return (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode()

    changes[LOCALIZATION] = encode(loc)
    changes['release-info.json'] = encode(info)
    manifest['coveredVersions'] = [version]
    checked = set()
    for row in manifest['files']:
        name = row['path']
        if name in changes:
            if name in checked or row['sha256'] != digest(files[name]):
                raise ValueError('Invalid source checksum for ' + name)
            row['sha256'] = digest(changes[name])
            checked.add(name)
    if checked != set(changes):
        raise ValueError('Update member missing from integrity manifest')
    changes['setup/package-sha256.json'] = encode(manifest)
    return {**files, **changes}
