# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from lan_guest import player_identity
from local_profiles import LAN_PLAYER_KEY_PATH, ProfileStore
from runtime_compat import file_sha256
from save_transfer import transfer


def make_store(root, name):
    store = ProfileStore(root)
    store.database.parent.mkdir(parents=True)
    with closing(sqlite3.connect(store.database)) as db:
        db.executescript('''
            CREATE TABLE accounts(account_id INTEGER PRIMARY KEY, account_name TEXT UNIQUE,
                password TEXT, gm_enabled INTEGER, cera INTEGER);
            CREATE TABLE characters(character_id INTEGER PRIMARY KEY, account_id INTEGER, name TEXT, level INTEGER);
            CREATE TABLE character_items(character_id INTEGER, item_key INTEGER, item_count INTEGER);
            CREATE TABLE character_quests(character_id INTEGER, quest_id INTEGER);
            CREATE TABLE character_completed_quests(character_id INTEGER, quest_id INTEGER);
            CREATE TABLE character_mail(character_id INTEGER, item INTEGER, count INTEGER);
        ''')
    state = store.create(name)
    return store, state['selectedId']


class SaveTransferTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.source, self.profile_id = make_store(root/'source', '备份账号')
        self.target, self.previous_id = make_store(root/'target', '目标原有账号')
        self.export = root/'角色存档.sqlite'

    def call(self, store, operation, path=None, digest=None):
        return transfer(store, 'save-'+operation, str(self.export if path is None else path), digest)

    def test_restore_progress_and_lan_identity_with_a_rollback_copy(self):
        with self.source.connect() as db:
            db.executescript('''
                INSERT INTO characters VALUES(9,1,'归途角色',60);
                INSERT INTO character_quests VALUES(9,12);
                INSERT INTO character_completed_quests VALUES(9,11);
                INSERT INTO character_mail VALUES(9,3037,9999);
                INSERT INTO accounts VALUES(2,'900000001','guest-secret',0,0);
                INSERT INTO characters VALUES(10,2,'来宾角色',7);
                CREATE TABLE dnf60_lan_guests(player_hash TEXT PRIMARY KEY, display_name TEXT,
                    account_id INTEGER, login_secret TEXT);
                INSERT INTO dnf60_lan_guests VALUES('guest','来宾',2,'guest-secret');
            ''')
        original_player = player_identity(self.source.root, 'visitor')
        previous_player = player_identity(self.target.root, 'visitor')
        self.assertNotEqual(previous_player, original_player)
        with closing(sqlite3.connect(self.source.database)) as writer:
            writer.execute('PRAGMA journal_mode=WAL')
            writer.execute('PRAGMA wal_autocheckpoint=0')
            writer.execute('INSERT INTO character_items VALUES(9,3037,10000)')
            writer.commit()
            self.call(self.source, 'export')
            self.assertEqual(self.source.selected_account_id(), 1)
        self.assertFalse(self.export.with_name(self.export.name+'-wal').exists())
        preview = self.call(self.target, 'preview')
        self.assertEqual((preview['accounts'], preview['characters']), (2, 2))
        result = self.call(self.target, 'import', digest=preview['sha256'])
        self.assertEqual(self.target.selected()['name'], '备份账号')
        self.assertEqual(self.target.credentials(self.profile_id), self.source.credentials(self.profile_id))
        self.assertEqual(player_identity(self.target.root, 'visitor'), original_player)
        with self.target.connect() as db:
            self.assertEqual(db.execute('SELECT item_count FROM character_items').fetchone()[0], 10000)
            self.assertEqual(db.execute('SELECT count FROM character_mail').fetchone()[0], 9999)
            self.assertEqual(db.execute('SELECT quest_id FROM character_quests').fetchone()[0], 12)
            self.assertEqual(db.execute('SELECT quest_id FROM character_completed_quests').fetchone()[0], 11)
            self.assertEqual(db.execute('SELECT account_id FROM dnf60_lan_guests').fetchone()[0], 2)

        rollback = Path(result['backupPath']) / self.target.database.name
        preview = self.call(self.target, 'preview', rollback)
        self.call(self.target, 'import', rollback, preview['sha256'])
        self.assertEqual(self.target.state()['selectedId'], self.previous_id)
        self.assertEqual(player_identity(self.target.root, 'visitor'), previous_player)

    def test_existing_automatic_backup_import_preserves_local_guest_identity(self):
        old_backup = self.source.backup('game-exit') / self.source.database.name
        player = player_identity(self.target.root, 'visitor')
        preview = self.call(self.target, 'preview', old_backup)
        self.call(self.target, 'import', old_backup, preview['sha256'])
        self.assertEqual(self.target.state()['selectedId'], self.profile_id)
        self.assertEqual(player_identity(self.target.root, 'visitor'), player)
        self.assertTrue((self.target.root/LAN_PLAYER_KEY_PATH).is_file())

    def test_rejects_unrelated_database_and_a_file_changed_after_preview(self):
        before = file_sha256(self.target.database)
        bogus = self.export.with_name('invalid.db')
        bogus.write_bytes(b'not SQLite')
        with self.assertRaisesRegex(ValueError, 'save_invalid'):
            self.call(self.target, 'preview', bogus)
        self.call(self.source, 'export')
        preview = self.call(self.target, 'preview')
        with closing(sqlite3.connect(self.export)) as db, db:
            db.execute("UPDATE dnf60_local_profiles SET display_name='Changed'")
        with self.assertRaisesRegex(ValueError, 'save_changed'):
            self.call(self.target, 'import', digest=preview['sha256'])
        self.assertEqual(file_sha256(self.target.database), before)

    def test_refuses_live_files_or_failed_safety_backup(self):
        before = file_sha256(self.target.database)
        self.call(self.source, 'export')
        journal = self.export.with_name(self.export.name+'-wal')
        journal.write_bytes(b'pending')
        with self.assertRaisesRegex(ValueError, 'save_live_file'):
            self.call(self.target, 'preview')
        journal.unlink()
        preview = self.call(self.target, 'preview')
        with patch.object(self.target, 'backup', side_effect=OSError('cannot create backup')):
            with self.assertRaisesRegex(ValueError, 'save_safety_backup_failed'):
                self.call(self.target, 'import', digest=preview['sha256'])
        with self.assertRaisesRegex(ValueError, 'save_bad_path'):
            self.call(self.target, 'export', self.target.database)
        self.assertEqual(file_sha256(self.target.database), before)
