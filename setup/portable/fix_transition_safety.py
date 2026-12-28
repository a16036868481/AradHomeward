"""Build the cumulative display fix from the exact preview.99 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = 'd10895c1a3b156dfe381bf356d4e53661fbd6715af3c6b7403286dc723e30c78'
BASE_SOURCE = '72c594bba88319cf9732f0818bb28fee9bd8fa9a'
PRIOR = '2.6.0-preview.99'
VERSION = '2.6.0-preview.100'
KEY = 'transitionSafety20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
