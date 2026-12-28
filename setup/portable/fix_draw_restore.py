"""Build the cumulative display fix from the exact preview.107 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = 'f4ec136361dfc67f1bdde0d117bb48bdaffc68ffc4441cf43289851bc59cf864'
BASE_SOURCE = 'eabd2239a400edc0d95ebd2343017d2318d2ed92'
PRIOR = '2.6.0-preview.107'
VERSION = '2.6.0-preview.108'
KEY = 'drawRestore20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
