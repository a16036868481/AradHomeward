"""Build the cumulative display fix from the exact preview.104 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = '1c01e57f85a0b3cd09416ca6b26865bc1ab84eaa025149bd7fc42995172d8173'
BASE_SOURCE = 'c4e082ead78769480320ff586646ca70bb156bdb'
PRIOR = '2.6.0-preview.104'
VERSION = '2.6.0-preview.105'
KEY = 'frameBindings20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
