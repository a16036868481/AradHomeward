"""Material selection and supported native adapter boundaries."""
import os
import hashlib
from pathlib import Path
import sqlite3
import sys
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup/portable'))
import patch_crafting as craft
import fix_native_settings as fixes
from patch_skill_styles import strip_styles


class CraftMaterialTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('''CREATE TABLE character_items(character_id,item_space,slot_index,item_key,item_count,expires_at);
            CREATE TABLE character_item_locks(character_id,item_space,slot_index,unlock_at);''')
    def add(self,slot,space=0,key=26155,expires=0,role=1,count=1):
        self.db.execute('INSERT INTO character_items VALUES(?,?,?,?,?,?)',(role,space,slot,key,count,expires))
    def selected(self):
        return self.db.execute(craft.SQL[:-1].decode(),(1,26155)).fetchall()
    def test_only_owned_main_bag_rows_are_materials(self):
        for slot,space,role,key in ((9,0,1,26155),(10,0,1,26155),(0,0,1,26155),(12,2,1,26155),(13,0,2,26155),(14,0,1,26158),(232,0,1,26155)):
            self.add(slot,space,key,role=role)
        self.assertEqual(self.selected(),[(9,1),(10,1)])
    def test_active_and_pending_unlocks_are_not_consumed(self):
        for slot in (9,10,11):self.add(slot)
        self.db.executemany('INSERT INTO character_item_locks VALUES(1,0,?,?)',[(9,0),(10,int(time.time())+3600)])
        self.assertEqual(self.selected(),[(11,1)])
    def test_expired_unlock_and_other_character_locks_do_not_block(self):
        self.add(9);self.add(10)
        self.db.executemany('INSERT INTO character_item_locks VALUES(?,?,?,?)',[(1,0,9,int(time.time())-10),(2,0,10,0),(1,2,10,0)])
        self.assertEqual(self.selected(),[(9,1),(10,1)])
    def test_expired_items_and_nonpositive_counts_are_excluded(self):
        self.add(9,expires=int(time.time())-10);self.add(10,count=0);self.add(11,expires=int(time.time())+3600)
        self.assertEqual(self.selected(),[(11,1)])


@unittest.skipUnless(os.environ.get('ARAD_NATIVE_FIXTURE'),'Set ARAD_NATIVE_FIXTURE to a supported native build')
class CraftAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original=Path(os.environ['ARAD_NATIVE_FIXTURE']).read_bytes()
        cls.updated=fixes.patch_server(cls.original)[1]
    def test_adapter_roundtrip_and_reinstall(self):
        # The style adapter is linked after the crafting data section.
        crafting_build=strip_styles(self.updated)
        stripped=craft.strip_crafting(crafting_build)
        self.assertLess(len(stripped),len(crafting_build))
        self.assertEqual(hashlib.sha256(craft.install_crafting(stripped)).digest(),hashlib.sha256(crafting_build).digest())
        self.assertEqual(hashlib.sha256(fixes.patch_server(self.updated)[1]).digest(),hashlib.sha256(self.updated).digest())
    def test_recipe_material_guard_is_removed(self):
        for offset,before,after in craft.MATERIAL_PATCHES:
            self.assertEqual(self.updated[offset:offset+len(after)],after)
    def test_modified_native_material_query_is_rejected(self):
        invalid=bytearray(self.updated);invalid[invalid.index(craft.SQL)+10]^=1
        with self.assertRaises(ValueError):fixes.patch_server(bytes(invalid))
    def test_unrecognized_material_guard_is_rejected(self):
        invalid=bytearray(self.original);offset=craft.MATERIAL_PATCHES[0][0];invalid[offset]^=1
        with self.assertRaises(ValueError):fixes.patch_server(bytes(invalid))

if __name__=='__main__':unittest.main()
