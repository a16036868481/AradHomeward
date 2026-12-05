"""Validate executable upgrades against an explicitly supplied native fixture."""
import hashlib
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'setup/portable'))
import fix_native_settings as fixes
from patch_market_stalls import strip_adapter
from patch_auction_catalog import strip_auction
from patch_crafting import strip_crafting
from patch_skill_styles import strip_styles


@unittest.skipUnless(os.environ.get('ARAD_NATIVE_FIXTURE'), 'Set ARAD_NATIVE_FIXTURE to a verified staged server')
class NativeSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = Path(os.environ['ARAD_NATIVE_FIXTURE']).read_bytes()
        cls.known, cls.updated = fixes.patch_server(cls.original)

    def test_existing_release_is_accepted_and_update_is_idempotent(self):
        self.assertIn(hashlib.sha256(self.original).hexdigest(), self.known)
        known, repeated = fixes.patch_server(self.updated)
        self.assertEqual(repeated, self.updated)
        self.assertIn(hashlib.sha256(repeated).hexdigest(), known)

    def test_only_reviewed_native_text_regions_change(self):
        old, new = strip_adapter(strip_auction(strip_crafting(strip_styles(self.original)))), strip_adapter(strip_auction(strip_crafting(strip_styles(self.updated))))
        changed = {i for i,(a,b) in enumerate(zip(old,new)) if a!=b}
        allowed = {i for group in (fixes.QUEST_PARTY_PATCHES,fixes.DUNGEON_CLEAR_PATCHES,fixes.MATERIAL_PATCHES)
                   for offset,before,after in group for i in range(offset,offset+len(before))}
        self.assertTrue(changed)
        self.assertTrue(changed.issubset(allowed), changed-allowed)
        self.assertEqual(len(old),len(new))

    def test_party_guard_and_first_clear_are_installed(self):
        for group in (fixes.QUEST_PARTY_PATCHES,fixes.DUNGEON_CLEAR_PATCHES):
            for offset,before,after in group:
                self.assertEqual(self.updated[offset:offset+len(after)],after)

    def test_unrecognized_native_modification_is_rejected(self):
        invalid=bytearray(self.original);invalid[0x1000]^=1
        with self.assertRaises(ValueError):fixes.patch_server(bytes(invalid))

    def test_modified_auction_payload_is_rejected(self):
        from patch_auction_catalog import SQL
        invalid=bytearray(self.updated)
        invalid[invalid.index(SQL)+10]^=1
        with self.assertRaises(ValueError):fixes.patch_server(bytes(invalid))


if __name__ == '__main__':unittest.main()
