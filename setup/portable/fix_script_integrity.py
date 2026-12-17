"""Restore per-script checksums without changing gameplay or the archive layout.

The classic directory has its own CRC, but that alone does not validate the
bodies. Each entry key is the CRC of its *padded* plaintext seeded by the
stored file number. A same-length edit can pass a read-back with a stale key.
"""
import json

from fix_stalls import CLIENT, SERVER, LIBRARY, digest, build_overlay
from pvf_overlay import sync_pin, write_entries

BASE = {
    CLIENT: '418eb39a74dfd529e38a5f94aaf6fa4f62cd11de4039f9149a0fa1c05332414d',
    SERVER: '1d79e6dab2afb4af17ecec49c252069cdcb6862d16e1193cf589648e83f78fae',
    LIBRARY: 'dd2ec7af62e61b3a1efb053a4a15c156550f7276daf38d2ec80e5d71737d2e78',
}
EXPECTED = dict(map=63, monster=223, passiveobject=44)
CLIENT_SHA = '9b93a726d42833c4dc1fb9309ad07e74529e6d196401f83c92f71ee74d9e9c88'
PROGRAMS = ('AradHomeward.exe', 'StopAll.exe')
CONTROLLERS = {
    'standard': '01dc8f230dcbad90243728389b36274ee13e04f9289a8d9284befe3914f222e8',
    'win7': 'de6811d71c714dfcfb6f0c8b6cca131612c7dc48753eb8cf3bac81b909b98087',
}


def write_archive(pvf, name, destination):
    if name != CLIENT or digest(pvf.data) != BASE[CLIENT]:
        raise ValueError('Expected the pinned preview.81 client')
    return write_entries(pvf, {}, destination, repair_counts=EXPECTED)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched, controller):
    """Supply the matching PORTABLE controller from build.ps1 for this edition."""
    if digest(patched[SERVER]) != BASE[SERVER]:
        raise ValueError('The server requires the original archive fingerprint')
    if digest(patched[CLIENT]) != CLIENT_SHA or patched[LIBRARY][:] != update_pin(files[LIBRARY][:], CLIENT_SHA):
        raise ValueError('Expected the tested client and paired library')
    previous = digest(files[PROGRAMS[0]])
    edition = next((k for k, pin in CONTROLLERS.items() if pin == previous), None)
    if not edition or digest(files[PROGRAMS[1]]) != previous:
        raise ValueError('Unrecognized controller pair')
    record = json.loads(source['VALIDATION.json'])['scriptIntegrity20261217']
    if digest(controller) != record['controllerSha256'][edition]:
        raise ValueError('Unexpected controller build for ' + edition)
    inputs = dict(source)
    inputs.update(dict.fromkeys(PROGRAMS, controller))
    return build_overlay(files, inputs, revision, patched, base=BASE,
                         prior='2.6.0-preview.81', version='2.6.0-preview.82',
                         record_key='scriptIntegrity20261217', relay=dict.fromkeys(PROGRAMS, previous))
