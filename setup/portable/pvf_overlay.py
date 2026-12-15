"""Bounded-memory writing of size-preserving PVF edits and paired integrity pins."""
import copy
import re
from pathlib import Path

from fix_odesa import CLIENT, LIBRARY, digest
from patch_quest_data import apply_replacements


def write_entries(pvf, edits, destination):
    """Copy one PVF to a new file, encoding only the changed entries."""
    blocks = []
    for path, change in edits.items():
        size, key, offset = pvf.entries[path]
        start = pvf.base + offset
        # Reuse the existing checked encoder on a single aligned block.
        one = copy.copy(pvf)
        one.base = 0
        one.entries = {path: (size, key, 0)}
        one.data = pvf.data[start:start + ((size + 3) & ~3)]
        blocks.append((start, apply_replacements(one, {path: change})))
    with Path(destination).open('xb') as stream, memoryview(pvf.data) as data:
        pos = 0
        for start, block in sorted(blocks):
            if start < pos or start + len(block) > len(data):
                raise ValueError('Invalid PVF entry range')
            stream.write(data[pos:start])
            stream.write(block)
            pos = start + len(block)
        stream.write(data[pos:])


def sync_pin(library, client_sha, base):
    """Keep the existing client data integrity check in sync."""
    old = bytes.fromhex(base[CLIENT])
    if digest(library) != base[LIBRARY] or not re.fullmatch('[0-9a-f]{64}', client_sha):
        raise ValueError('Invalid library or client fingerprint')
    new = bytes.fromhex(client_sha)
    if library.count(old) != 1 or new in library:
        raise ValueError('Unexpected client fingerprint')
    return library.replace(old, new, 1)
