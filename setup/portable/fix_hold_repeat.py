"""Build either cumulative preview.109 update from the matching preview.108 ZIP.

The parent update omits unchanged guides. Supply both USAGE files from the
preview.108 custom source in files so their package hashes are checked too.
"""
from fix_failed_reset import (CHANGED as RUNTIME_CHANGES, DLL, DOCS as RUNTIME_DOCS,
                              LOCALIZATION, PACKAGE, build_display_update, digest)

OLD_DLL_SHA = '03b2097c1dc1e214d3fcc3d161ac2d9bf96d5d3b9eff02d50672f1e4f1cfca5e'
BASE_SOURCE = '1ff67cf6055a3bc4fb3eff791e16c7f82e246564'
PRIOR = '2.6.0-preview.108'
VERSION = '2.6.0-preview.109'
KEY = 'holdRepeat20261230'
GUIDES = ('docs/USAGE.en.md', 'docs/USAGE.zh-CN.md')
DOCS = [*RUNTIME_DOCS, *GUIDES]
CHANGED = RUNTIME_CHANGES | set(GUIDES)


def build_update(files, source, revision, runtime):
    """Update the input runtime, instructions and manifests without changing saves."""
    return build_display_update(files, source, revision, runtime, prior=PRIOR,
                                version=VERSION, base_source=BASE_SOURCE, old_dll_sha=OLD_DLL_SHA,
                                key=KEY, extra_docs=GUIDES)
