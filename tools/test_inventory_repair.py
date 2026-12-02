"""Save-preserving regression checks for legacy coin recovery."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import sqlite3
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'trainer'))
from inventory_repair import repair_legacy_coins
from item_grants import load_grant_rules
from local_profiles import ProfileStore


class InventoryRepairTests(unittest.TestCase):
    def fixture(self, root):
        profiles=ProfileStore(root)
        profiles.database.parent.mkdir(parents=True)
        with closing(sqlite3.connect(profiles.database)) as db,db:
            db.executescript('''
                create table accounts(account_id integer primary key);
                create table characters(character_id integer primary key,revival_coins integer,win_points integer);
                insert into accounts values(1);
                insert into characters values(11,190,9910);
                create table character_items(character_id integer,item_space integer,slot_index integer,
                    item_key integer,item_count integer,quality_seed integer,lock_state integer,
                    avatar_sockets blob,primary key(character_id,item_space,slot_index));
                create table character_mail(id integer primary key,item integer,count integer,
                    claimed integer,deleted integer,space integer,gold integer,body text);
                create table account_vault_items(account_id integer,slot_index integer,data text,
                    primary key(account_id,slot_index));
            ''')
            db.executemany('insert into character_items values(?,?,?,?,?,?,?,?)',[
                (11,0,41,1,1,999,0,b'\x00\x01'),(11,2,7,1,100,-1,1,b'\x05\x06'),
                (11,0,42,42,2,-1,0,b'normal'),(11,0,43,2,3,-1,0,b'points')])
            db.executemany('insert into character_mail values(?,?,?,?,?,?,?,?)',[
                (1,1,10,0,0,0,55,'keep gold and text'),(2,1,20,1,0,0,0,'claimed'),
                (3,1,30,0,1,0,0,'deleted'),(4,1,40,0,0,1,0,'avatar')])
            record=dict(item=dict(item_key=1,item_count=4,quality_seed=123,extra='keep'),lock=0)
            db.execute('insert into account_vault_items values(1,6,?)',(json.dumps(record),))
        return profiles

    def test_repair_preserves_quantities_currency_locks_and_backup(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);profiles=self.fixture(root)
            result=repair_legacy_coins(root,idle_check=lambda:True)
            self.assertEqual((result['items'],result['mails'],result['accountWarehouse'],result['quantity']),(2,1,1,115))
            with profiles.connect() as db:
                rows=list(db.execute('select item_key,item_count,quality_seed,lock_state,avatar_sockets from character_items order by item_space,slot_index'))
                self.assertEqual([tuple(row) for row in rows],[(42,1,-1,0,b'\x00\x01'),(42,2,-1,0,b'normal'),(2,3,-1,0,b'points'),(42,100,-1,1,b'\x05\x06')])
                self.assertEqual(tuple(db.execute('select revival_coins,win_points from characters').fetchone()),(190,9910))
                self.assertEqual([tuple(row) for row in db.execute('select item,count,claimed,deleted,space,gold,body from character_mail order by id')],
                    [(42,10,0,0,0,55,'keep gold and text'),(1,20,1,0,0,0,'claimed'),(1,30,0,1,0,0,'deleted'),(1,40,0,0,1,0,'avatar')])
                record=json.loads(db.execute('select data from account_vault_items').fetchone()[0])
                self.assertEqual(record,dict(item=dict(item_key=42,item_count=4,quality_seed=-1,extra='keep'),lock=0))
            with closing(sqlite3.connect(str(Path(result['backup'])/'dnf_a12.sqlite'))) as old:
                self.assertEqual(old.execute('select item_key,item_count,quality_seed from character_items where slot_index=41').fetchone(),(1,1,999))
            again=repair_legacy_coins(root,idle_check=lambda:True)
            self.assertEqual(again['quantity'],0)
            self.assertEqual(len(list((root/'saves/backups/accounts').glob('*/dnf_a12.sqlite'))),1)

    def test_active_services_defer_without_modifying_the_save(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);profiles=self.fixture(root)
            before=hashlib.sha256(profiles.database.read_bytes()).hexdigest()
            result=repair_legacy_coins(root,idle_check=lambda:False)
            self.assertTrue(result['deferred'])
            self.assertEqual(hashlib.sha256(profiles.database.read_bytes()).hexdigest(),before)
            self.assertFalse((root/'saves/backups/accounts').exists())

    def test_service_start_during_backup_prevents_mutation(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);profiles=self.fixture(root)
            checks=iter((True,True,False))
            result=repair_legacy_coins(root,idle_check=lambda:next(checks))
            self.assertTrue(result['deferred'])
            with profiles.connect() as db:
                self.assertEqual(db.execute('select item_key from character_items where slot_index=41').fetchone()[0],1)

    def test_invalid_quantity_aborts_all_changes(self):
        for count in (0,-1,1000001):
            with self.subTest(count=count),TemporaryDirectory() as folder:
                root=Path(folder);profiles=self.fixture(root)
                with profiles.connect() as db:db.execute('update character_items set item_count=? where slot_index=41',(count,))
                with self.assertRaisesRegex(ValueError,'数量不合法'):
                    repair_legacy_coins(root,idle_check=lambda:True)
                with profiles.connect() as db:
                    self.assertEqual(db.execute('select item from character_mail where id=1').fetchone()[0],1)
                    self.assertEqual(db.execute('select item_key from character_items where slot_index=41').fetchone()[0],1)
                self.assertFalse((root/'saves/backups/accounts').exists())

    def test_clean_legacy_schema_is_not_created_or_replaced(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);profiles=ProfileStore(root)
            profiles.database.parent.mkdir(parents=True)
            with closing(sqlite3.connect(profiles.database)) as db,db:
                db.executescript('create table accounts(id integer);create table characters(id integer);')
            self.assertEqual(repair_legacy_coins(root,idle_check=lambda:True)['quantity'],0)
            self.assertFalse((root/'saves/backups/accounts').exists())

    def test_catalogue_hides_currency_placeholder_and_retains_usable_coin(self):
        replacements,blocked,_=load_grant_rules()
        self.assertEqual(replacements[1],42)
        self.assertIn(2,blocked)
        self.assertNotIn(42,blocked)


if __name__=='__main__':unittest.main()
