"""Bounded-memory PVF updates with checked entry, directory and runtime pins."""
import copy
import re
import struct
import zlib
from collections import Counter
from pathlib import Path

from fix_odesa import CLIENT, LIBRARY, digest
from patch_quest_data import apply_replacements
from assets import decrypt, u32
from fix_gift_packages import encrypt


def write_legacy_entries(pvf, edits, destination):
    """Reproduce pinned releases up through preview.81, including their old keys."""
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


def directory(pvf):
    data = pvf.data
    header = 4 + u32(data)
    size, key, count = struct.unpack_from('<3I', data, header + 4)
    start = header + 16
    if not pvf.classic or size % 4 or start + size != pvf.base:
        raise ValueError('Expected a classic script directory')
    tree = bytearray(decrypt(data[start:pvf.base], key))
    if zlib.crc32(tree, count) != key:
        raise ValueError('Bad directory checksum')
    return header, tree, count


def _changes(pvf, tree, count, edits, repair, grow_profiles=False, grow_resources=()):
    """Check every padded body with its original file number as CRC seed."""
    missing = set(edits)
    pos = 0
    for _ in range(count):
        number, length = struct.unpack_from('<II', tree, pos)
        pos += 8
        if not 0 < length < 8192 or pos + length + 12 > len(tree):
            raise ValueError('Bad directory entry')
        path = tree[pos:pos+length].rstrip(b'\0').decode('cp949', 'replace').lower().replace('\\', '/')
        pos += length
        size, key, offset = struct.unpack_from('<3I', tree, pos)
        start = pvf.base + offset
        end = start + ((size + 3) & ~3)
        if offset % 4 or end > len(pvf.data):
            raise ValueError('Invalid script range ' + path)
        plain = decrypt(pvf.data[start:end], key)
        actual = zlib.crc32(plain, number)
        if actual != key and not repair:
            raise ValueError('Invalid script checksum ' + path)
        if path in edits:
            if path not in missing:
                raise ValueError('Duplicate entry ' + path)
            missing.remove(path)
            original, updated = edits[path]
            if plain[:size] != original:
                raise ValueError('Unexpected source for ' + path)
            if len(updated) != size:
                profile = grow_profiles and path.endswith('.a12legacy.mob')
                resource = path in grow_resources and path.endswith(('.ani', '.obj', '.act', '.cre', '.ptl', '.aic', '.ai'))
                if not ((profile or resource)
                        and size < len(updated) <= 65536):
                    raise ValueError('Expected a fixed size edit for ' + path)
                # The caller will append this block and redirect only its directory
                # entry. No original offsets, including unrelated gaps, are reused.
                plain = updated + bytes(-len(updated) % 4)
                yield path, pos + 4, zlib.crc32(plain, number), None, plain
                pos += 12
                continue
            if original != updated:
                # Preserve nonzero padding. The checksum covers the whole block.
                plain = updated + plain[size:]
                yield path, pos + 4, zlib.crc32(plain, number), start, plain
                pos += 12
                continue
        if actual != key:
            yield path, pos + 4, actual, start, plain
        pos += 12
    if missing:
        raise ValueError('Missing script ' + min(missing))
    if not 4 <= len(tree) - pos <= 7 or any(tree[pos:]):
        raise ValueError('Unexpected directory suffix')


def verify_archive(pvf):
    """Release gate. Reject an inconsistent entry even if the index is valid."""
    _, tree, count = directory(pvf)
    for _ in _changes(pvf, tree, count, {}, repair=False):
        raise AssertionError('Unexpected edit in read-only scan')
    return count


def write_entries(pvf, edits, destination, *, repair_counts=None, grow_profiles=False, grow_resources=()):
    """Encode client edits (fixed length unless explicitly opted in) and rebuild entry and index checksums.

    Refuse stale inputs except for a pinned, count-checked repair. Historical
    server data is independently fingerprinted. Do not repack that archive.
    """
    if (edits or grow_profiles or grow_resources) and repair_counts is not None:
        raise ValueError('Separate repairs from gameplay edits')
    header, tree, count = directory(pvf)
    changed, blocks = set(), []
    end = len(pvf.data)
    for path, pos, key, start, plain in _changes(pvf, tree, count, edits, repair_counts is not None, grow_profiles, grow_resources):
        if path in changed:
            raise ValueError('Duplicate entry ' + path)
        changed.add(path)
        if start is None:
            if end % 4 != pvf.base % 4:
                raise ValueError('Unaligned archive suffix')
            struct.pack_into('<I', tree, pos - 4, len(edits[path][1]))
            struct.pack_into('<I', tree, pos + 4, end - pvf.base)
            start = end
            end += len(plain)
        struct.pack_into('<I', tree, pos, key)
        blocks.append((start, encrypt(plain, key)))
    if repair_counts is not None and Counter(p.split('/')[0] for p in changed) != repair_counts:
        raise ValueError('Unexpected checksum repair set')
    key = zlib.crc32(tree, count)
    # Stream unchanged sections directly from the mapped archive. No full
    # in-memory copy of the game, and no in-place mutation of installed files.
    with Path(destination).open('xb') as out, memoryview(pvf.data) as data:
        out.write(data[:header+8])
        out.write(struct.pack('<II', key, count))
        out.write(encrypt(tree, key))
        pos = pvf.base
        for start, block in sorted(blocks):
            if start < pos:
                raise ValueError('Overlapping script ranges')
            out.write(data[pos:start])
            out.write(block)
            pos = start + len(block)
        out.write(data[pos:])
    return changed


def sync_pin(library, client_sha, base):
    """Keep the existing client data integrity check in sync."""
    old = bytes.fromhex(base[CLIENT])
    if digest(library) != base[LIBRARY] or not re.fullmatch('[0-9a-f]{64}', client_sha):
        raise ValueError('Invalid library or client fingerprint')
    new = bytes.fromhex(client_sha)
    if library.count(old) != 1 or new in library:
        raise ValueError('Unexpected client fingerprint')
    return library.replace(old, new, 1)
