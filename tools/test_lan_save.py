"""Regression cases for bringing a local role into an invitation-only room."""

from contextlib import ExitStack, closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from lan_room import guest_credentials
from lan_save import HomeSave, HostedSave, SaveError, local_characters, room_save_id
from local_profiles import ProfileStore


def fixture_save(directory):
    store = ProfileStore(directory)
    store.database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(store.database)) as db, db:
        db.executescript('''
            CREATE TABLE accounts(account_id INTEGER PRIMARY KEY, account_name TEXT UNIQUE,
                password TEXT, gm_enabled INTEGER, cera INTEGER);
            CREATE TABLE characters(character_id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE, slot_index INTEGER, display_order INTEGER DEFAULT 0,
                job INTEGER NOT NULL DEFAULT 3, grow_type INTEGER NOT NULL DEFAULT 2, level INTEGER DEFAULT 16,
                gold INTEGER DEFAULT 100, UNIQUE(account_id,slot_index));
            CREATE TABLE character_items(character_id INTEGER, item_space INTEGER, slot_index INTEGER,
                item_key INTEGER, item_count INTEGER, creature_uid INTEGER NOT NULL DEFAULT 0, avatar_sockets BLOB,
                PRIMARY KEY(character_id,item_space,slot_index));
            CREATE TABLE character_creatures(creature_uid INTEGER PRIMARY KEY AUTOINCREMENT,
                character_id INTEGER NOT NULL, item_key INTEGER, level INTEGER, stomach REAL);
            CREATE TABLE creature_feed_effects(creature_uid INTEGER PRIMARY KEY
                REFERENCES character_creatures(creature_uid) ON DELETE CASCADE, expires_at_ms INTEGER);
            CREATE TABLE character_mail(id INTEGER PRIMARY KEY, character_id INTEGER, creature_uid INTEGER,
                claimed INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
            CREATE TABLE auction_escrow(id INTEGER PRIMARY KEY, creature_uid INTEGER, closed INTEGER);
            CREATE TABLE character_completed_quests(character_id INTEGER, quest_id INTEGER,
                PRIMARY KEY(character_id,quest_id));
            CREATE TABLE character_skills(character_id INTEGER, skill_id INTEGER, skill_level INTEGER,
                PRIMARY KEY(character_id,skill_id));
            CREATE TRIGGER quest_reward AFTER INSERT ON character_completed_quests BEGIN
                UPDATE characters SET gold=gold+10000 WHERE character_id=NEW.character_id;
            END;
        ''')
    return store


def local_role(store, label, name):
    profile = store.create(label)['selectedId']
    with store.connect() as db:
        account, = db.execute('SELECT account_id FROM dnf60_local_profiles WHERE profile_id=?', (profile,)).fetchone()
        character = db.execute('INSERT INTO characters(account_id,name,slot_index) VALUES(?,?,0)',
                               (account, name)).lastrowid
        pet = db.execute('INSERT INTO character_creatures(character_id,item_key,level,stomach) VALUES(?,908,4,43.5)',
                         (character,)).lastrowid
        db.execute('INSERT INTO character_items VALUES (?,3,19,908,1,?,?)', (character, pet, b'\x00\x11'))
        db.execute('INSERT INTO creature_feed_effects VALUES (?,12345)', (pet,))
        db.execute('INSERT INTO character_skills VALUES (?,20,4)', (character,))
        db.execute('INSERT INTO character_completed_quests VALUES (?,650)', (character,))
        db.execute('INSERT INTO character_mail(character_id,creature_uid) VALUES (?,0)', (character,))
    return character, pet


class PortableCharacterTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        guest = resources.enter_context(TemporaryDirectory())
        host = resources.enter_context(TemporaryDirectory())
        self.guest, self.host = fixture_save(guest), fixture_save(host)
        self.source, self.pet = local_role(self.guest, 'Guest', 'Same Name')
        self.other, self.other_pet = local_role(self.host, 'Host', 'Same Name')
        self.home = HomeSave(self.guest, self.source)
        self.realm = room_save_id(self.host)
        self.player = '24' * 32
        with patch('lan_room.authenticate_local'):
            self.login, _ = guest_credentials(self.host, self.player, self.home.name)

    def arrive(self, home):
        return HostedSave(self.host, self.login, self.player, home.name, home.prepare(self.realm))

    def test_both_players_keep_their_roles_and_pet_ids(self):
        visitor = self.arrive(self.home)
        self.assertNotEqual(visitor.character, self.other)
        with self.host.connect() as db:
            self.assertNotEqual(db.execute('SELECT name FROM characters WHERE character_id=?',
                                           (visitor.character,)).fetchone()[0], 'Same Name')
            self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?',
                                        (visitor.character,)).fetchone()[0], 10100)
            remote_pet = db.execute('SELECT creature_uid FROM character_items WHERE character_id=?',
                                    (visitor.character,)).fetchone()[0]
            self.assertNotEqual(remote_pet, self.other_pet)
            db.execute('UPDATE characters SET level=19,gold=2100 WHERE character_id=?', (visitor.character,))
            db.execute('UPDATE character_items SET item_count=2 WHERE character_id=?', (visitor.character,))
            db.execute('UPDATE character_creatures SET level=6 WHERE creature_uid=?', (remote_pet,))
            db.execute('UPDATE character_skills SET skill_level=5 WHERE character_id=?', (visitor.character,))
            db.execute('INSERT INTO character_completed_quests VALUES (?,651)', (visitor.character,))
        self.home.apply(visitor.export())
        with self.guest.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT name,level,gold FROM characters WHERE character_id=?',
                                             (self.source,)).fetchone()), ('Same Name', 19, 12100))
            self.assertEqual(tuple(db.execute('SELECT item_count,creature_uid,avatar_sockets FROM character_items '
                                              'WHERE character_id=?', (self.source,)).fetchone()),
                             (2, self.pet, b'\x00\x11'))
            self.assertEqual(db.execute('SELECT level FROM character_creatures WHERE creature_uid=?',
                                        (self.pet,)).fetchone()[0], 6)
            self.assertEqual(db.execute('SELECT expires_at_ms FROM creature_feed_effects WHERE creature_uid=?',
                                        (self.pet,)).fetchone()[0], 12345)
            self.assertEqual(db.execute('SELECT skill_level FROM character_skills WHERE character_id=?',
                                        (self.source,)).fetchone()[0], 5)
            self.assertEqual(db.execute('SELECT count(*) FROM character_mail').fetchone()[0], 1)
        self.assertEqual([role['id'] for role in local_characters(self.host)['characters']], [self.other])
        with self.host.connect() as db:
            self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?', (self.other,)).fetchone()[0], 10100)

    def test_rejoining_after_connection_loss_keeps_the_hosts_progress(self):
        visitor = self.arrive(self.home)
        with self.host.connect() as db:
            db.execute('UPDATE characters SET gold=200 WHERE character_id=?', (visitor.character,))
        returning = HomeSave(self.guest, self.source)
        resumed = self.arrive(returning)
        self.assertEqual(resumed.export()['character']['gold'], 200)
        with self.assertRaisesRegex(SaveError, 'lan_save_conflict'):
            visitor.export()
        returning.apply(resumed.export())
        self.assertEqual(self.arrive(HomeSave(self.guest, self.source)).export()['character']['gold'], 200)

    def test_local_edit_prevents_an_old_room_from_overwriting_it(self):
        visitor = self.arrive(self.home)
        with self.host.connect() as db:
            db.execute('UPDATE characters SET gold=9400 WHERE character_id=?', (visitor.character,))
        with self.guest.connect() as db:
            db.execute('UPDATE characters SET gold=3300 WHERE character_id=?', (self.source,))
        with self.assertRaisesRegex(SaveError, 'lan_save_conflict'):
            self.home.apply(visitor.export())
        self.assertEqual(self.arrive(HomeSave(self.guest, self.source)).export()['character']['gold'], 3300)
        for marker in self.host.root.glob('saves/backups/accounts/*/COMPLETE.json'):
            if json.loads(marker.read_text(encoding='utf-8'))['action'] == 'reseed-lan-character':
                with closing(sqlite3.connect(marker.with_name('dnf_a12.sqlite'))) as backup:
                    self.assertEqual(backup.execute('SELECT gold FROM characters WHERE character_id=?',
                                                    (visitor.character,)).fetchone()[0], 9400)
                break
        else:
            self.fail('The uncollected room progress was not backed up')

    def test_invalid_item_rolls_back_the_entire_save(self):
        visitor = self.arrive(self.home)
        malformed = visitor.export()
        malformed['character']['gold'] = 18
        malformed['tables']['character_items'][0]['item_count'] = 'bad'
        # Exercise the SQLite trigger fallback used by the older Python runtime.
        with patch('lan_save.sqlite3', object()), self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
            self.home.apply(malformed)
        with self.guest.connect() as db:
            self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?', (self.source,)).fetchone()[0], 10100)
            db.execute('INSERT INTO character_completed_quests VALUES (?,652)', (self.source,))
            self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?', (self.source,)).fetchone()[0], 20100)
