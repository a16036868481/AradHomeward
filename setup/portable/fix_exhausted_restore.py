"""Build the cumulative display fix from the exact preview.97 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = '18eceb0bed2ea7a22cee61320cb382250c57929f899d7fc314353435b950cde2'
BASE_SOURCE = '6935c92cd6b4667957748dafb1b9e8235dd9b739'
PRIOR = '2.6.0-preview.97'
VERSION = '2.6.0-preview.98'
KEY = 'rejectedRestore20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
