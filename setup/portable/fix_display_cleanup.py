"""Build the cumulative display fix from the exact preview.100 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = 'fc1955f75693d78241b0e85c132580c28476eabdfffafc517f333a3d1ec38d99'
BASE_SOURCE = '94f10d24c77491c33fdd0db5e7d5facdd94095b7'
PRIOR = '2.6.0-preview.100'
VERSION = '2.6.0-preview.101'
KEY = 'displayCleanup20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
