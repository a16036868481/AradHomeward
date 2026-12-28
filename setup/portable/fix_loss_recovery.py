"""Build the cumulative display fix from the exact preview.94 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = '5565e75b19d15692f3850e185a64407e8c4b390bffc34c510c166de68c258f54'
BASE_SOURCE = '30530dec2d04820cdadddd89cef66b069144294f'
PRIOR = '2.6.0-preview.94'
VERSION = '2.6.0-preview.95'
KEY = 'deviceLoss20261228'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
