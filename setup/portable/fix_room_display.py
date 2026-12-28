"""Build the cumulative display fix from the exact preview.105 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = 'b5d1e6acf66eeb6dcea67e8c60377423da7f4865dfb93383a88e198be5b228ad'
BASE_SOURCE = 'c9aec4bd37cd217093f30cfc0b8b0500a76b2c69'
PRIOR = '2.6.0-preview.105'
VERSION = '2.6.0-preview.106'
KEY = 'roomDisplay20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
