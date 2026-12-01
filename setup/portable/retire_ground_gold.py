"""Keep the ground-gold item out of stall inventories."""

import hashlib
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patch_quest_data import Pvf, write_replacements


SERVER_PVF = 'DNF60_ACT12/ACT12_Server/Script.pvf'
GOLD_SCRIPT = 'stackable/bundle_gold.stk'
FREE = b'[attach type] \x60[free]\x60\r\n'
BOUND = b'[attach type] \x60[trade]\x60\r\n'
ORIGINAL_PADDING = b'\r\n\r\n'
BOUND_PADDING = b'\r\n\n'


def retire_ground_gold(archive, recorded_hash):
    pvf = Pvf(archive)
    entry = rb'(?m)^[ \t]*1199[ \t]+\x60bundle_gold\.stk\x60[ \t]*\r?$'
    if not pvf.classic or not re.search(entry, pvf.read('stackable/stackable.lst')):
        raise ValueError('The staged game does not use the expected ground-gold item.')

    script = pvf.read(GOLD_SCRIPT)
    current_hash = hashlib.sha256(pvf.data).hexdigest()
    with TemporaryDirectory(dir=archive.parent) as folder:
        candidate = Path(folder) / archive.name
        if script.count(BOUND) == 1 and script.endswith(BOUND_PADDING):
            if current_hash != recorded_hash:
                # If an earlier build stopped between file and manifest updates,
                # reverse the exact change to verify the recorded original hash.
                original = script[:-len(BOUND_PADDING)].replace(BOUND, FREE) + ORIGINAL_PADDING
                if write_replacements(pvf, {GOLD_SCRIPT: (script, original)}, candidate) != recorded_hash:
                    raise ValueError('The staged server script does not match its build record.')
            return current_hash

        if current_hash != recorded_hash or script.count(FREE) != 1 or not script.endswith(ORIGINAL_PADDING):
            raise ValueError('Unexpected ground-gold definition in the staged server script.')
        updated = script[:-len(ORIGINAL_PADDING)].replace(FREE, BOUND) + BOUND_PADDING
        # The native market excludes untradeable items and the dungeon still resolves ID 1199.
        result = write_replacements(pvf, {GOLD_SCRIPT: (script, updated)}, candidate)
        candidate.replace(archive)
        return result
