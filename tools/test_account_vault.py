"""Regression cases for atomic account-owned storage and portable room saves."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_lan_save import fixture_save

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
import account_vault as vault
import item_unlock
import lan_save


class VaultTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = fixture_save(folder.name)
        with self.store.connect() as db:
            db.executescript('''
                 ALTER TABLE characters ADD cargo_capacity INTEGER NOT NULL DEFAULT 8;
                 ALTER TABLE character_items ADD expires_at INTEGER NOT NULL DEFAULT 0;
                 ALTER TABLE character_items ADD sealed INTEGER NOT NULL DEFAULT 0;
                 ALTER TABLE character_items ADD enhance_value INTEGER NOT NULL DEFAULT 0;
                 CREATE TABLE character_item_locks(character_id INTEGER,item_space INTEGER,slot_index INTEGER,
                        unlock_at INTEGER,PRIMARY KEY(character_id,item_space,slot_index));
                 INSERT INTO accounts VALUES(1,'SharedTest','',0,0),(2,'OtherTest','',0,0);
                 INSERT INTO characters(character_id,account_id,name,slot_index,cargo_capacity)
                     VALUES(1,1,'One',0,24),(2,1,'Two',1,8),(3,2,'Other',0,8);
            ''')
        items = {1000: (0, 9, 40, 1), 1001: (0, 105, 136, 5000), 1002: (1, 0, 104, 1), 1003: (7, 0, 139, 1)}
        rules = patch.object(vault, 'definition', side_effect=items.get)
        self.addCleanup(rules.stop)
        rules.start()

    def store_item(self, role, space, slot, item, count=1, pet=0, sockets=b''):
        with self.store.connect() as db:
            db.execute('''INSERT INTO character_items(character_id,item_space,slot_index,item_key,item_count,
                creature_uid,avatar_sockets,sealed,enhance_value) VALUES(?,?,?,?,?,?,?,?,?)''',
                       (role, space, slot, item, count, pet, sockets, 1, 12))

    def move(self, account, role, source, slot, item, amount, target, target_slot, target_key=0):
        with self.store.connect() as db:
            return vault.move(db, account, role, source, slot, item, amount, target, target_slot, target_key)

    def test_confirmed_unlocks_settle_on_upgrade_and_inside_native_transaction(self):
        with self.store.connect() as db:
            db.executemany('INSERT INTO character_item_locks VALUES(?,?,?,?)',
                           [(1,0,9,0),(1,0,10,4102444800),(2,0,9,0)])
        item_unlock.install(self.store.database)
        item_unlock.install(self.store.database)
        with self.store.connect() as db:
            def state():
                return [tuple(r) for r in db.execute('SELECT character_id,slot_index,unlock_at FROM character_item_locks ORDER BY 1,2')]
            original = [(1,9,0),(1,10,1),(2,9,0)]
            self.assertEqual(state(), original)
            db.execute('BEGIN IMMEDIATE')
            # The native game uses an UPSERT for both locking and requesting release.
            db.execute('INSERT INTO character_item_locks VALUES(1,0,9,4102444800) '
                       'ON CONFLICT(character_id,item_space,slot_index) DO UPDATE SET unlock_at=excluded.unlock_at')
            self.assertEqual(state()[0], (1,9,1))
            db.rollback()
            self.assertEqual(state(), original)
            db.execute('INSERT INTO character_item_locks VALUES(1,2,7,4102444800)')
            self.assertEqual(db.execute('SELECT unlock_at FROM character_item_locks WHERE item_space=2').fetchone()[0],1)

    def test_shared_and_personal_locks_in_same_slot_are_independent(self):
        self.store_item(1,0,9,1000)
        self.store_item(1,2,0,1000)
        with self.store.connect() as db:
            db.executemany('INSERT INTO character_item_locks VALUES(?,?,?,0)', [(1,0,9),(1,2,0)])
        self.move(1,1,0,9,1000,1,2,0)
        with self.assertRaises(vault.VaultError), self.store.connect() as db:
            vault.unlock(db,1,3,0)
        with self.store.connect() as db:
            vault.unlock(db,1,2,0)
        with self.assertRaises(vault.VaultError), self.store.connect() as db:
            vault.unlock(db,1,2,0)
        self.move(1,2,2,0,1000,1,0,9)
        with self.store.connect() as db:
            self.assertEqual([tuple(r) for r in db.execute('SELECT * FROM character_item_locks')], [(1,2,0,0)])
            item=db.execute('SELECT item_key,sealed,enhance_value FROM character_items WHERE character_id=2 AND slot_index=9').fetchone()
            self.assertEqual(tuple(item), (1000,1,12))

    def test_legacy_room_and_vault_saves_keep_only_permanent_locks(self):
        self.store_item(1,0,9,1000)
        self.store_item(1,0,10,1000)
        self.move(1,1,0,10,1000,1,2,0)
        with self.store.connect() as db:
            db.executemany('INSERT INTO character_item_locks VALUES(?,?,?,?)', [(1,0,9,4102444800),(1,3,1,0)])
            record=vault.account_rows(db,1)[0]
            db.execute('UPDATE account_vault_items SET data=? WHERE account_id=1', (vault.encode(dict(record,lock=4102444800)),))
            snap=lan_save.snapshot(db,1)
            self.assertIsNone(snap['accountVault']['slots'][0][1]['lock'])
            snap['accountVault']['slots'][0][1]['lock']=4102444800
            lan_save.restore(db,2,snap)
            self.assertEqual([tuple(r) for r in db.execute('SELECT item_space,slot_index,unlock_at FROM character_item_locks WHERE character_id=2')], [(3,1,0)])
            self.assertEqual(db.execute('SELECT data FROM account_vault_items WHERE account_id=1').fetchone()[0],vault.encode(dict(record,lock=None)))

    def test_bound_locked_gear_and_capacity_with_distinct_personal_stashes(self):
        self.store_item(1, 0, 9, 1000)
        self.store_item(2, 2, 0, 1002)
        with self.store.connect() as db:
            db.execute('INSERT INTO character_item_locks VALUES(1,0,9,0)')
            db.executescript('''CREATE TRIGGER prevent_locked_delete BEFORE DELETE ON character_items
                WHEN EXISTS(SELECT 1 FROM character_item_locks WHERE character_id=OLD.character_id
                     AND item_space=OLD.item_space AND slot_index=OLD.slot_index)
                BEGIN SELECT RAISE(ABORT,'locked'); END;''')
        self.assertEqual(self.move(1, 1, 0, 9, 1000, 1, 2, 23), (2, 23, 1))
        with self.store.connect() as db:
            self.assertEqual(vault.capacity(db, 1), 24)
            self.assertEqual(vault.account_rows(db, 2), {})
            self.assertIsNone(db.execute('SELECT * FROM character_items WHERE character_id=1').fetchone())
        with self.assertRaises(vault.VaultError):
            self.move(1, 3, 2, 23, 1000, 1, 0, 9)
        self.assertEqual(self.move(1, 2, 2, 23, 1000, 1, 0, 9), (0, 9, 1))
        with self.store.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT item_key,sealed,enhance_value FROM character_items '
                                             'WHERE character_id=2 AND item_space=0').fetchone()), (1000, 1, 12))
            self.assertEqual(tuple(db.execute('SELECT * FROM character_item_locks').fetchone()), (2, 0, 9, 0))
            self.assertEqual(db.execute('SELECT item_key FROM character_items WHERE character_id=2 AND item_space=2')
                             .fetchone()[0], 1002)

    def test_pet_and_avatar_instances_survive_a_portable_room_save(self):
        with self.store.connect() as db:
            pet = db.execute('INSERT INTO character_creatures(character_id,item_key,level,stomach) VALUES(1,1003,25,41.5)').lastrowid
            db.execute('INSERT INTO creature_feed_effects VALUES(?,4321)', (pet,))
        self.store_item(1, 7, 3, 1003, pet=pet)
        self.store_item(1, 1, 5, 1002, sockets=bytes(range(30)))
        self.move(1, 1, 7, 3, 1003, None, 2, 0)
        self.move(1, 1, 1, 5, 1002, 1, 2, 1)
        with self.store.connect() as db:
            exported = vault.portable_vault(db, 1)
            vault.restore_vault(db, 2, exported)
            self.assertEqual(vault.portable_vault(db, 2), exported)
        self.assertEqual(self.move(2, 3, 2, 0, 1003, None, 7, 3), (7, 3, 1))
        self.assertEqual(self.move(2, 3, 2, 1, 1002, 1, 1, 5), (1, 5, 1))
        with self.store.connect() as db:
            new = db.execute('SELECT creature_uid FROM character_items WHERE character_id=3 AND item_space=7').fetchone()[0]
            self.assertNotEqual(new, pet)
            self.assertEqual(tuple(db.execute('SELECT level,stomach FROM character_creatures WHERE creature_uid=?',
                                             (new,)).fetchone()), (25, 41.5))
            self.assertEqual(db.execute('SELECT expires_at_ms FROM creature_feed_effects WHERE creature_uid=?',
                                        (new,)).fetchone()[0], 4321)
            self.assertEqual(db.execute('SELECT avatar_sockets FROM character_items WHERE character_id=3 AND item_space=1')
                             .fetchone()[0], bytes(range(30)))

    def test_partial_stack_and_rejected_moves_conserve_items(self):
        self.store_item(1, 0, 105, 1001, count=12)
        self.move(1, 1, 0, 105, 1001, 4, 2, 0)
        with self.assertRaises(vault.VaultError):
            self.move(1, 1, 0, 105, 1001, 9, 2, 0, 1001)
        with self.assertRaises(vault.VaultError):
            self.move(1, 1, 0, 105, 1001, 0, 2, 0, 9999)
        self.move(1, 1, 0, 105, 1001, 3, 2, 0, 1001)
        self.move(1, 2, 2, 0, 1001, 5, 0, 110)
        with self.store.connect() as db:
            amounts = [row[0] for row in db.execute('SELECT item_count FROM character_items ORDER BY character_id')]
            self.assertEqual(amounts, [5, 5])
            self.assertEqual(vault.count(vault.account_rows(db, 1)[0]), 2)

    def test_repeated_native_put_in_uses_zero_as_a_hint(self):
        for slot in (9, 10, 11):
            self.store_item(1, 0, slot, 1000)
        for target, source in enumerate((9, 10, 11)):
            self.assertEqual(self.move(1, 1, 0, source, 1000, 1, 2, 0, 0 if target == 0 else 9999), (2, target, 1))
        with self.store.connect() as db:
            rows = vault.account_rows(db, 1)
            self.assertEqual(list(rows), [0, 1, 2])
            self.assertTrue(all(record['item']['enhance_value'] == 12 for record in rows.values()))
        for slot in (2, 1, 0):
            self.move(1, 2, 2, slot, 1000, 1, 0, 65535)
        with self.store.connect() as db:
            self.assertFalse(vault.account_rows(db, 1))
            self.assertEqual(db.execute('SELECT count(*) FROM character_items WHERE character_id=2 AND item_key=1000').fetchone()[0], 3)

    def test_reorder_still_rejects_a_changed_destination(self):
        self.store_item(1, 0, 9, 1000)
        self.store_item(1, 0, 105, 1001, count=2)
        self.move(1, 1, 0, 9, 1000, 1, 2, 0)
        self.move(1, 1, 0, 105, 1001, 2, 2, 1)
        with self.assertRaises(vault.VaultError):
            self.move(1, 1, 2, 0, 1000, 1, 2, 1, 0)
        with self.store.connect() as db:
            rows = vault.account_rows(db, 1)
            self.assertEqual([(slot, vault.key(item), vault.count(item)) for slot, item in rows.items()],
                             [(0, 1000, 1), (1, 1001, 2)])
