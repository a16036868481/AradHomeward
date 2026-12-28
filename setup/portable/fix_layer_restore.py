"""Build the cumulative display fix from the exact preview.106 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = 'e926daa5c5d59fdc08b25ae8bcb8f75b18c359fe5527ca2a2a1379775be8949f'
BASE_SOURCE = '1e7699404cd1dde51a97397669318992b19b4f6e'
PRIOR = '2.6.0-preview.106'
VERSION = '2.6.0-preview.107'
KEY = 'layerRestore20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
