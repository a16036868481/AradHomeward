# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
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

    def test_export_does_not_publish_over_unmerged_sqlite_files(self):
        self.call(self.target, 'export')
        before = self.export.read_bytes()
        for suffix in ('-wal', '-journal'):
            side = self.export.with_name(self.export.name + suffix)
            with self.subTest(suffix=suffix):
                side.write_bytes(b'pending')
                with self.assertRaisesRegex(ValueError, 'save_live_file'):
                    self.call(self.source, 'export')
                self.assertEqual(self.export.read_bytes(), before)
                self.assertEqual(side.read_bytes(), b'pending')
                side.unlink()

    def test_recheck_export_destination_after_snapshot(self):
        self.call(self.target, 'export')
        before = self.export.read_bytes()
        side = self.export.with_name(self.export.name + '-wal')
        copy = self.source.copy_portable_save

        def copy_and_open(staged):
            digest = copy(staged)
            side.write_bytes(b'pending')
            return digest

        with patch.object(self.source, 'copy_portable_save', copy_and_open):
            with self.assertRaisesRegex(ValueError, 'save_live_file'):
                self.call(self.source, 'export')
        self.assertEqual(self.export.read_bytes(), before)
        self.assertEqual(side.read_bytes(), b'pending')

    def test_import_detects_local_progress_during_safety_backup(self):
        self.call(self.source, 'export')
        digest = self.call(self.target, 'preview')['sha256']
        backup = self.target.backup
        for mode in ('delete', 'wal'):
            with self.subTest(mode=mode):
                with self.target.connect() as db:
                    self.assertEqual(db.execute('PRAGMA journal_mode=' + mode).fetchone()[0], mode)
                    db.execute("INSERT OR REPLACE INTO characters VALUES(15,1,'Local',59)")

                def reward(*args, **kwargs):
                    folder = backup(*args, **kwargs)
                    with self.target.connect() as db:
                        db.execute('UPDATE characters SET level=60 WHERE character_id=15')
                    return folder

                with patch.object(self.target, 'backup', reward):
                    with self.assertRaisesRegex(ValueError, 'save_game_running'):
                        self.call(self.target, 'import', digest=digest)
                with self.target.connect() as db:
                    self.assertEqual(db.execute('SELECT level FROM characters WHERE character_id=15').fetchone()[0], 60)
                self.assertEqual(self.target.state()['selectedId'], self.previous_id)

    def test_preview_and_import_recheck_for_a_new_log(self):
        self.call(self.source, 'export')
        digest = self.call(self.target, 'preview')['sha256']
        side = self.export.with_name(self.export.name + '-wal')
        from save_transfer import inspect_snapshot

        def reader(filename):
            result = inspect_snapshot(filename)
            side.write_bytes(b'late commit')
            return result

        for operation in ('preview', 'import'):
            with self.subTest(operation=operation), patch('save_transfer.inspect_snapshot', reader):
                with self.assertRaisesRegex(ValueError, 'save_live_file'):
                    self.call(self.target, operation, digest=digest)
                self.assertEqual(self.target.state()['selectedId'], self.previous_id)
                self.assertEqual(side.read_bytes(), b'late commit')
                side.unlink()

    def test_restoring_to_wal_and_repeated_rollback_keeps_original_data(self):
        with self.target.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute("INSERT INTO characters VALUES(15,1,'Local',60)")
        self.call(self.source, 'export')
        digest = self.call(self.target, 'preview')['sha256']
        result = self.call(self.target, 'import', digest=digest)
        self.assertEqual(self.target.state()['selectedId'], self.profile_id)
        saved = Path(result['backupPath']) / self.target.database.name
        digest = self.call(self.target, 'preview', saved)['sha256']
        self.call(self.target, 'import', saved, digest)
        self.assertEqual(self.target.state()['selectedId'], self.previous_id)
        with self.target.connect() as db:
            self.assertEqual(db.execute('SELECT level FROM characters WHERE character_id=15').fetchone()[0], 60)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_busy_import_does_not_queue_an_overwrite_after_unlock(self):
        self.call(self.source, 'export')
        digest = self.call(self.target, 'preview')['sha256']
        with closing(sqlite3.connect(self.target.database, check_same_thread=False)) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("INSERT INTO characters VALUES(15,1,'Local',60)")
            timer = threading.Timer(4, db.commit)
            timer.start()
            try:
                with patch('save_transfer.IMPORT_TIMEOUT', .10), self.assertRaisesRegex(ValueError, 'save_game_running'):
                    self.call(self.target, 'import', digest=digest)
            finally:
                timer.cancel()
                timer.join()
            db.commit()
        with self.target.connect() as db:
            self.assertEqual(db.execute('SELECT level FROM characters WHERE character_id=15').fetchone()[0], 60)
        self.call(self.target, 'import', digest=digest)
        self.assertEqual(self.target.state()['selectedId'], self.profile_id)

    def test_locked_automatic_backup_times_out_without_a_success_marker(self):
        parent = self.export.parent / 'auto'
        with closing(sqlite3.connect(self.source.database, check_same_thread=False)) as db:
            db.execute('BEGIN EXCLUSIVE')
            timer = threading.Timer(4, db.rollback)
            timer.start()
            try:
                with patch('local_profiles.BACKUP_BUSY_SECONDS', .10), self.assertRaises(sqlite3.OperationalError):
                    self.source.backup('game-exit', parent=parent)
            finally:
                timer.cancel()
                timer.join()
            db.rollback()
        self.assertEqual(list(parent.iterdir()), [])
        retry = self.source.backup('game-exit', parent=parent)
        self.assertTrue((retry / 'COMPLETE.json').is_file())

    def test_no_writer_can_enter_between_last_check_and_restore(self):
        from save_transfer import open_snapshot
        self.call(self.source, 'export')
        digest = self.call(self.target, 'preview')['sha256']
        for mode in ('delete', 'wal'):
            with self.subTest(mode=mode):
                with self.target.connect() as db:
                    self.assertEqual(db.execute('PRAGMA journal_mode=' + mode).fetchone()[0], mode)
                calls = []

                def check_lock(path):
                    calls.append(path)
                    # First inspect the staged file, then open it for the restore.
                    if len(calls) == 2:
                        with closing(sqlite3.connect(self.target.database, timeout=0)) as writer:
                            with self.assertRaisesRegex(sqlite3.OperationalError, 'locked'):
                                writer.execute('BEGIN IMMEDIATE')
                    return open_snapshot(path)

                with patch('save_transfer.open_snapshot', check_lock):
                    self.call(self.target, 'import', digest=digest)
                self.assertEqual(len(calls), 2)
                with self.target.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_short_lock_allows_committed_automatic_backup(self):
        parent = self.export.parent / 'auto'
        with closing(sqlite3.connect(self.source.database, check_same_thread=False)) as db:
            db.execute('BEGIN EXCLUSIVE')
            db.execute("INSERT INTO characters VALUES(15,1,'Local',60)")
            timer = threading.Timer(.2, db.commit)
            timer.start()
            try:
                backup = self.source.backup('game-exit', parent=parent)
            finally:
                timer.join()
        with closing(sqlite3.connect(backup / self.source.database.name)) as saved:
            self.assertEqual(saved.execute('SELECT level FROM characters WHERE character_id=15').fetchone()[0], 60)
            self.assertEqual(saved.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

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
