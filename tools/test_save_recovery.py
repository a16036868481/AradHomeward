"""Use real SQLite journals left behind by a killed writer. Never use a player save."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SOURCE/'tools'), str(SOURCE/'trainer')]
import save_bootstrap as bootstrap
import save_recovery as recovery
from save_paths import database_path
from test_save_update import clean_templates, database

CRASH = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA synchronous=FULL')
db.execute('PRAGMA cache_size=8')
if sys.argv[2] == 'wal':
    assert db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    db.execute('PRAGMA wal_autocheckpoint=0')
    db.execute("UPDATE characters SET level=59")
    db.commit()
db.execute('BEGIN IMMEDIATE')
db.execute('UPDATE characters SET level=4')
db.execute('UPDATE payload SET data=zeroblob(4000)')
os._exit(27)
"""


def crashed(root, mode='delete'):
    path = database_path(root)
    database(path, progress=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE payload (data BLOB)")
        db.executemany('INSERT INTO payload VALUES (randomblob(4000))', [()] * 80)
    result = subprocess.run([sys.executable, '-I', '-B', '-c', CRASH, str(path), mode],
                            capture_output=True, timeout=20)
    if result.returncode != 27:
        raise AssertionError(result.stderr)
    return path


@unittest.skipUnless(os.name == 'nt', 'Windows portable launcher')
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='DNF 60 中文-')
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.seed = clean_templates(self.root)
        self.db = database_path(self.root)

    def mark(self, path):
        os.chmod(path, stat.S_IREAD)
        self.addCleanup(lambda: path.exists() and os.chmod(path, stat.S_IWRITE))

    def raw_state(self):
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.db.parent.glob(self.db.name+'*')}

    def check_progress(self, level):
        with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro', uri=True)) as db:
            self.assertEqual(db.execute('pragma integrity_check').fetchall(), [('ok',)])
            for table, field, expected in (('characters', 'level', level), ('character_items', 'item_count', 10000),
                                           ('character_quests', 'quest_id', 321), ('character_mail', 'count', 10),
                                           ('character_account_vault', 'item_count', 1)):
                self.assertEqual(db.execute('select '+field+' from '+table).fetchall(), [(expected,)])
            self.assertEqual(db.execute('select count(*) from payload').fetchone()[0], 80)

    def verify_backup(self, before):
        report = json.loads((self.root/'logs/save-recovery.json').read_bytes())
        raw = self.db.parent/'backups'/report['backup']
        self.assertEqual({p.name[:-4]: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in raw.glob('*.raw')}, before)
        self.assertFalse((raw/'COMPLETE.json').exists())
        self.assertFalse((raw/'dnf_a12.sqlite').exists())
        self.assertNotIn(raw, [p.parent for p in bootstrap.recovery_candidates(self.root)])
        return report

    def test_exact_readonly_error_and_idempotent_recovery(self):
        crashed(self.root)
        before = self.raw_state()
        with self.assertRaisesRegex(sqlite3.OperationalError, 'readonly database') as caught:
            bootstrap.inspect(self.db)
        if hasattr(caught.exception, 'sqlite_errorname'):
            self.assertEqual(caught.exception.sqlite_errorname, 'SQLITE_READONLY_ROLLBACK')
        self.assertEqual(bootstrap.prepare(self.root), self.db)
        self.verify_backup(before)
        self.check_progress(60)
        self.assertEqual(bootstrap.prepare(self.root), self.db)
        self.assertEqual(len(list(self.root.rglob('RECOVERY.json'))), 1)
        self.check_progress(60)

    def test_wal_preserves_last_commit_and_excludes_partial_update(self):
        crashed(self.root, 'wal')
        for path in self.db.parent.glob(self.db.name+'*'):
            self.mark(path)
        before = self.raw_state()
        self.assertIn(self.db.name+'-wal', before)
        bootstrap.prepare(self.root)
        self.verify_backup(before)
        self.check_progress(59)

    def test_readonly_rollback_and_database_attributes_only(self):
        crashed(self.root)
        self.mark(self.db)
        self.mark(self.db.with_name(self.db.name+'-journal'))
        self.mark(self.seed)
        neighbor = self.db.parent/'other.sqlite'
        neighbor.write_bytes(b'leave alone')
        self.mark(neighbor)
        before = self.raw_state()
        bootstrap.prepare(self.root)
        self.assertEqual(self.verify_backup(before)['readonlyAttributesCleared'], 2)
        self.assertTrue(os.access(self.db, os.W_OK))
        self.assertFalse(os.access(neighbor, os.W_OK))
        self.assertFalse(os.access(self.seed, os.W_OK))
        self.check_progress(60)

    def test_plain_readonly_save_and_clean_second_launch(self):
        database(self.db, True)
        self.mark(self.db)
        self.assertEqual(recovery.ensure_existing(self.root, bootstrap.inspect), 'recovered')
        with patch.object(recovery, '_recover', side_effect=AssertionError):
            self.assertEqual(recovery.ensure_existing(self.root, bootstrap.inspect, True), 'healthy')

    def test_does_not_claim_missing_or_corrupt_data(self):
        self.db.parent.mkdir()
        orphan = self.db.with_name(self.db.name+'-wal')
        orphan.write_bytes(b'keep the log')
        with self.assertRaisesRegex(RuntimeError, 'LOGIN-SAVE-MISSING'):
            bootstrap.prepare(self.root)
        self.assertFalse(self.db.exists())
        self.assertEqual(orphan.read_bytes(), b'keep the log')
        orphan.unlink()
        self.db.write_bytes(b'not a sqlite file')
        self.mark(self.db)
        with self.assertRaises(sqlite3.DatabaseError):
            bootstrap.prepare(self.root)
        self.assertFalse(os.access(self.db, os.W_OK))
        self.assertEqual(self.db.read_bytes(), b'not a sqlite file')

    def test_no_original_write_on_backup_failure_or_low_space(self):
        crashed(self.root)
        before = self.raw_state()
        with patch.object(shutil, 'copyfile', side_effect=PermissionError()):
            with self.assertRaisesRegex(RuntimeError, 'LOGIN-DATABASE-READONLY'):
                bootstrap.prepare(self.root)
        with patch.object(shutil, 'disk_usage') as usage:
            usage.return_value.free = 1
            with self.assertRaisesRegex(RuntimeError, 'LOGIN-SAVE-SPACE'):
                bootstrap.prepare(self.root)
        self.assertEqual(self.raw_state(), before)
        self.assertFalse(list(self.root.rglob('RECOVERY.json')))

    def test_open_writer_defers_repair(self):
        database(self.db, True)
        with self.db.open('rb+') as writer:
            self.mark(self.db)
            with self.assertRaisesRegex(RuntimeError, 'LOGIN-DATABASE-BUSY'):
                bootstrap.prepare(self.root)
            self.assertFalse(os.access(self.db, os.W_OK))
            self.assertGreater(len(writer.read(20)), 0)

    def test_recover_refuses_linked_sidecar(self):
        database(self.db, True)
        other = self.root/'private.bin'
        other.write_bytes(b'keep')
        os.link(other, self.db.with_name(self.db.name+'-journal'))
        self.mark(other)
        with self.assertRaisesRegex(RuntimeError, 'LOGIN-SAVE-PATH'):
            bootstrap.prepare(self.root)
        self.assertEqual(other.read_bytes(), b'keep')
        self.assertFalse(os.access(other, os.W_OK))

    def test_failed_live_open_restores_original_attributes(self):
        database(self.db, True)
        self.mark(self.db)
        before = self.raw_state()
        stage_check = recovery._check_rw

        def deny_original(path, inspect):
            if path == self.db:
                raise sqlite3.OperationalError('attempt to write a readonly database')
            return stage_check(path, inspect)

        with patch.object(recovery, '_check_rw', side_effect=deny_original):
            with self.assertRaisesRegex(RuntimeError, 'LOGIN-DATABASE-READONLY'):
                bootstrap.prepare(self.root)
        self.assertEqual(self.raw_state(), before)
        self.assertFalse(os.access(self.db, os.W_OK))
        self.assertFalse((self.root/'logs/save-recovery.json').exists())

    def test_repair_tool_never_initializes_account_or_creates_empty_save(self):
        dest = self.root/'trainer'
        dest.mkdir()
        for name in ('save_bootstrap.py', 'save_paths.py', 'save_recovery.py'):
            shutil.copyfile(SOURCE/'trainer'/name, dest/name)
        cmd = [sys.executable, '-I', '-B', str(dest/'save_recovery.py'), '--repair-save']
        self.assertEqual(subprocess.run(cmd, capture_output=True, timeout=30).returncode, 1)
        self.assertFalse(self.db.exists())
        crashed(self.root)
        for _ in range(2):
            result = subprocess.run(cmd, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b'Save check passed', result.stdout)
        self.assertFalse((self.root/'setup/local-identity.json').exists())
        self.check_progress(60)


if __name__ == '__main__':
    unittest.main()
