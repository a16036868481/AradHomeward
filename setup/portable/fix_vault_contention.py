"""Build the cumulative warehouse fix from the exact preview.98 update.

Use the tested x86 DLL built with setup/localization/build-runtime.cmd.
Keep the server, gameplay data and saves unchanged on both editions.
"""
from fix_failed_reset import (CHANGED, DLL, DOCS, LOCALIZATION, PACKAGE,
                              build_display_update, digest)

OLD_DLL_SHA = '96de836e20d49b1797abc096845eb532a413d0da989c5f4276e36379955886b0'
BASE_SOURCE = 'b5a78771f8166f010774a961d0e850671728947f'
PRIOR = '2.6.0-preview.98'
VERSION = '2.6.0-preview.99'
KEY = 'vaultContention20261229'
RELAY = {'trainer/bridge.py': '8039916d604d9ec1855cccdd6a85095ed0557c89788eb0968dda17d4fa4bdee8'}
CHANGED = CHANGED | set(RELAY)


def build_update(files, source, revision, runtime):
    """Return the changed members after verifying the parent release and new DLL."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY, relay=RELAY)

