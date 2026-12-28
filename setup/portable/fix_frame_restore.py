"""Package the tested x86 presentation library over an exact preview.93 update.

Build setup/localization/build-runtime.cmd with MSVC x86, run the native
regressions and pin the tested DLL in VALIDATION.json before packaging.
Copy every other archive member unchanged. No user data is read or written.
"""
from fix_failed_reset import (CHANGED as DISPLAY_CHANGES, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = '1a70f672a28365e0485b593f452e13dc7216099f3bde534f8143688c196d078e'
BASE_SOURCE = '2dffd23848820001fe543c4ba9f55268e669bbfd'
PRIOR = '2.6.0-preview.93'
VERSION = '2.6.0-preview.94'
KEY = 'frameRestore20261228'
RELAY = {'trainer/lan_room.py': 'b819c3c8870d74474a2ae259052fd7d5ad98e87bcd8241dca1572bd5d404812d'}
CHANGED = DISPLAY_CHANGES | set(RELAY)


def build_update(files, source, revision, runtime):
    """Return only changed members of either platform's cumulative update."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY, relay=RELAY)
