"""Bound Southern Dale hit reactions and end immediate attack self-reentry."""
import struct

from fix_stalls import CLIENT, SERVER, LIBRARY, digest, build_overlay, fit
from pvf_overlay import sync_pin, write_entries

BASE = {
    CLIENT: '9b93a726d42833c4dc1fb9309ad07e74529e6d196401f83c92f71ee74d9e9c88',
    SERVER: '1d79e6dab2afb4af17ecec49c252069cdcb6862d16e1193cf589648e83f78fae',
    LIBRARY: '239f518086b1e833643f111124b80c8793e33e18d648e5e17833e2163fb95eb8',
}
CLIENT_SHA = '81e6ff375399619c24027b5c31e631fc3a0945201d50c953c893536d67bd52ac'
BELIEVER = 'monster/newmonsters/aradman/grim_aradman/'
FIGHTER = 'monster/newmonsters/aradman/grim_kungfu/'
FINISHER = BELIEVER + 'action/attack2_continuity.act'
RELEASE = 'monster/newmonsters/lugaru/firelugaru/action/releasebite.act'
DOWN = BELIEVER + 'action/down.act'
MOVE = BELIEVER + 'action/move.act'
ORIGINALS = {
    FINISHER: '55b36f0c66c46c754b5fc2f4e6336579522ef1864e327a395a7cfea269d41abc',
    RELEASE: '2cc5752681fc5b531cdc84fa3a57921668534dc4ee38054731ee208ced4b42fb',
    DOWN: '43d49ae5c7c6c796053caf8db9ab4242f33a948bfea1edf5af1e34bc7cb56268',
    MOVE: 'f681da1a80122bafd801cfe64419e7ce67a34e0c15064454af5aa0f51b45680e',
    BELIEVER + 'animation/down.ani': '3a2bffef35a12df878673ee42eb613ddca32df2a459da0d85ec21e8613ab9760',
    BELIEVER + 'animation/weapon/down_wp.ani': '1e80979d4ba61ef7e84c5e0388e11fc748264b2b2eeb9673f4d96921650ae0eb',
    FIGHTER + 'animation/down.ani': '7f4e688c804c7039c385bd34006fc61545da9b2b0908c12878fc5a92394072fd',
}


def patch_entry(path, original):
    if digest(original) != ORIGINALS[path]:
        raise ValueError('Unexpected Southern Dale data ' + path)
    if path.endswith('.ani'):
        # Only the two intermediate, rotated poses. Retain collision boxes,
        # the two 80 ms lead-in frames and the 500 ms grounded pose.
        old = struct.pack('<HI', 12, 10000)
        if original[:2] != b'\x05\x00' or original.count(old) != 2:
            raise ValueError('Unexpected down motion ' + path)
        return original.replace(old, struct.pack('<HI', 12, 100))
    # 61400 keeps the opener -> follow-up but no longer restarts the
    # follow-up on every hit. Let normal hit physics drive the fall. MOVE
    # only reset the deleted DOWN trigger, so remove that reference too.
    # 61116 needs all three preceding release behaviors, including rect reset.
    split = original.rpartition if path == RELEASE else original.partition
    before, marker, tail = split(b'[TRIGGER]')
    expected = {FINISHER: b'[SET ACTION] [ATTACK] 1 [NOW]',
                RELEASE: b'[SET ACTION] [ATTACK] 4 [NOW]',
                DOWN: b'[X AXIS] -360', MOVE: b'[TRIGGER] [DOWN] 0 [RESET]'}
    if not marker or expected[path] not in tail or not tail.rstrip().endswith(b'[/BEHAVIOR]'):
        raise ValueError('Unexpected action suffix ' + path)
    return fit(before.rstrip() + b'\r\n', original)


def write_archive(pvf, name, destination):
    if name != CLIENT or digest(pvf.data) != BASE[CLIENT]:
        raise ValueError('Expected preview.82 client data')
    edits = {}
    for path in ORIGINALS:
        original = pvf.read(path)
        edits[path] = original, patch_entry(path, original)
    return write_entries(pvf, edits, destination)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched):
    if digest(patched[SERVER]) != BASE[SERVER]:
        raise ValueError('The server archive must remain original')
    if digest(patched[CLIENT]) != CLIENT_SHA or patched[LIBRARY][:] != update_pin(files[LIBRARY][:], CLIENT_SHA):
        raise ValueError('Expected the playtested client and matching integrity data')
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior='2.6.0-preview.82', version='2.6.0-preview.83',
                         record_key='daleCombat20261217', relay={})
