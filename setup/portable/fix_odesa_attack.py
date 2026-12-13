"""Odesa 61306. Keep both native profiles and isolate their attack effects."""
import posixpath
import re

from fix_odesa import CLIENT, SERVER, LIBRARY, LAUNCHER, WEST, digest
from fix_stalls import build_overlay
from patch_quest_data import apply_replacements

BASE = {
    CLIENT: '7fa83fa444122b02a44bef1c8d8b5fb10ed0736632d1dc0dd14aa5c41fb0e706',
    SERVER: '0295b1bdeb8bcc1d4bb3c4346a236139a3616e045d44cfd7e0bca7029fc3b4a6',
    LIBRARY: '4a8f26a7455d1788845a1632ea0738572c2b86659f38a2f1f3493deaac5f9bbe',
}
ATTACK = LAUNCHER + 'action/attack.act'
BROKEN = LAUNCHER + 'action/brokenattack.act'
TARGETS = {
    ATTACK: 'e894aada78db483628fa498fd463e7e7ea9bc3b333ce91faa8e9fc896e1adf5e',
    BROKEN: '33f09bea3f1c3053b51bd950bdd3a377c896d2372b7056207ddf310b2be199e9',
}
REFERENCE = WEST + 'macgee/action/attack.act'
MOTION = WEST + 'macgee/particle/bullet.ptl'
OBJECT = 'passiveobject/actionobject/common/macgee_bullet.obj'
CREATE = re.compile(rb'\[CREATE PASSIVEOBJECT\].*?\[/CREATE PASSIVEOBJECT\]', re.S)


def compact_action(path, data, reference):
    """Reuse the existing single-stage Odesa action block, once per animation."""
    if path not in TARGETS or digest(data) != TARGETS[path]:
        raise ValueError('Not a preview.75 Odesa attack action')
    if digest(reference) != '12a1cc6c98194298608a013c7e06cac37bf7a7c5bb4661e753abae1c7b0bad63':
        raise ValueError('Unexpected reference action')
    source, = CREATE.findall(reference)
    original, = CREATE.findall(data)
    if b'[INDEX] 8171' not in original or b'[INDEX]\t8005' not in source:
        raise ValueError('Unexpected effect selector')
    # Keep the local horizontal origin. Use the reference animation height,
    # level and limited lifetime. Rebase its relative path at the new caller.
    relative = posixpath.relpath(MOTION, posixpath.dirname(path)).encode('ascii')
    effect = source.replace(b'../particle/bullet.ptl', relative).replace(b'[POS] 83 ', b'[POS] 27 ')
    if relative not in effect or b'[POS] 27 0 50' not in effect:
        raise ValueError('Unexpected reference block')
    # The old secondary smoke animation belongs to the removed effect.
    smoke = b'\t\t\x60../Animation/Smoke.ani\x60 0 0\r\n'
    if data.count(smoke) != 1:
        raise ValueError('Unexpected animation layout')
    changed = data.replace(original, effect, 1).replace(smoke, b'', 1)
    if len(changed) > len(data):
        raise ValueError('Action exceeds allocated space')
    return changed.ljust(len(data), b' ')


def replacements(pvf, name):
    if name not in (CLIENT, SERVER) or not pvf.classic or digest(pvf.data) != BASE[name]:
        raise ValueError('Expected a clean preview.75 script archive')
    reference = pvf.read(REFERENCE)
    if (digest(pvf.read(MOTION)) != 'dbccdbf1301142dfe9abe408834a48e7dc8f1d7d1caccc54d889b551f987acb8'
            or digest(pvf.read(OBJECT)) != '683575df6493244dc5f72ccc1bf516970d2612856394463c4d0bacc43594be2e'):
        raise ValueError('Unexpected effect dependencies')
    edits = {}
    for path in TARGETS:
        original = pvf.read(path)
        edits[path] = original, compact_action(path, original, reference)
    return edits


def repair_resources(client, server, files):
    """Apply the two edits to fresh readers and refresh the client data fingerprint."""
    if any(digest(files[k]) != expected for k, expected in BASE.items()):
        raise ValueError('Expected the preview.75 resource set')
    left = replacements(client, CLIENT)
    right = replacements(server, SERVER)
    if left != right:
        raise ValueError('Inconsistent Odesa actions')
    changed = {CLIENT: bytes(apply_replacements(client, left)),
               SERVER: bytes(apply_replacements(server, right))}
    before = bytes.fromhex(BASE[CLIENT])
    after = bytes.fromhex(digest(changed[CLIENT]))
    if files[LIBRARY].count(before) != 1 or after in files[LIBRARY]:
        raise ValueError('Unexpected client data pin')
    changed[LIBRARY] = files[LIBRARY].replace(before, after, 1)
    return changed


def build_update(files, source, revision, patched):
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior='2.6.0-preview.75', version='2.6.0-preview.76',
                         record_key='odesaAttack20261213', relay={})
