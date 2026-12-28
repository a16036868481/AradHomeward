"""Build both preview.103 updates from preview.102 and the matching .69 base.

Supply local_profiles.py and save_transfer.py from the base. Validate their
hashes against the installed file manifests before adding them to the ZIP.
Keep all unrelated members of the previous cumulative update unchanged.
"""
from fix_room_rejoin import DLL, DOCS, LOCALIZATION, PACKAGE, OLD_DLL_SHA, build_relay_update, digest

BASE_SOURCE = 'ba5d059353b13f0d37d577d7c5fc4535126ba93d'
PRIOR = '2.6.0-preview.102'
VERSION = '2.6.0-preview.103'
KEY = 'saveTransfer20261229'
RELAY = {
    'trainer/local_profiles.py': '712bb9828b67e1ee09b3afee33d2c5e1f8113447039aaa4f3be97dbae0bc23df',
    'trainer/save_transfer.py': 'ed8b97a67de23ab8f7e00f07fcebf2525e13ea76f91c7d48f229512c4f372de3',
}
CHANGED = {*RELAY, LOCALIZATION, PACKAGE, 'release-info.json', *DOCS}


def build_update(files, source, revision, runtime):
    return build_relay_update(files, source, revision, runtime, prior=PRIOR,
                              version=VERSION, base_source=BASE_SOURCE,
                              runtime_sha=OLD_DLL_SHA, key=KEY, relay=RELAY)
