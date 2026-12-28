"""Build the cumulative display fix from the exact preview.103 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = '16ab7989d1405825cbc6260d1d356efa9dabfaddfcefaa62f80ea6159540a88d'
BASE_SOURCE = 'f7acce333f2f016487ea62ea8733d6e7c5807a3c'
PRIOR = '2.6.0-preview.103'
VERSION = '2.6.0-preview.104'
KEY = 'scenePair20261229'


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY)
