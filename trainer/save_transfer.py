# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
"""Portable copies of the game database for the launcher's save manager."""
from contextlib import closing
from pathlib import Path
import os
import shutil
import sqlite3
import tempfile

from local_profiles import saved_lan_player_key, store_lan_player_key
from runtime_compat import file_sha256


IMPORT_TIMEOUT = 2.0
REQUIRED_COLUMNS = {
    'accounts': ('account_id', 'account_name', 'password'),
    'characters': ('character_id', 'account_id', 'name', 'level'),
    'character_items': ('character_id', 'item_key', 'item_count'),
    'character_quests': ('character_id', 'quest_id'),
    'character_completed_quests': ('character_id', 'quest_id'),
    'character_mail': ('character_id', 'item', 'count'),
}
OPTIONAL_COLUMNS = {
    'dnf60_local_profiles': ('profile_id', 'display_name', 'name_key', 'account_id', 'login_secret',
                             'created_at', 'last_played_at'),
    'dnf60_local_preferences': ('key', 'value'),
    'dnf60_lan_guests': ('player_hash', 'display_name', 'account_id', 'login_secret'),
    'ai_companion_characters': ('character_id',),
    'fake_market_bots': ('character_id',),
}


def open_snapshot(path):
    return closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True))


def inspect_snapshot(path):
    try:
        with open_snapshot(path) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('save_invalid')
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not REQUIRED_COLUMNS.keys() <= tables:
                raise ValueError('save_invalid')
            for table, required in {**REQUIRED_COLUMNS, **OPTIONAL_COLUMNS}.items():
                if table in tables:
                    columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
                    if not set(required) <= columns:
                        raise ValueError('save_invalid')
            profiles = 'dnf60_local_profiles' if 'dnf60_local_profiles' in tables else 'accounts'
            accounts = db.execute(f'SELECT count(*) FROM {profiles}').fetchone()[0]
            if 'dnf60_lan_guests' in tables and profiles != 'accounts':
                accounts += db.execute('SELECT count(*) FROM dnf60_lan_guests').fetchone()[0]
            characters_sql = 'SELECT count(*) FROM characters WHERE 1'
            for table in ('ai_companion_characters', 'fake_market_bots'):
                if table in tables:
                    characters_sql += f' AND NOT EXISTS (SELECT 1 FROM {table} WHERE character_id=characters.character_id)'
            characters = db.execute(characters_sql).fetchone()[0]
            return {'accounts': accounts, 'characters': characters}, saved_lan_player_key(db)
    except (sqlite3.Error, ValueError):
        raise ValueError('save_invalid') from None


def require_snapshot_file(path):
    # Also exclude hot rollback journals. The importer reads a standalone copy.
    for suffix in ('-wal', '-journal'):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.is_file() and sidecar.stat().st_size:
            raise ValueError('save_live_file')


def restore_if_unchanged(target, generation, staged):
    # SQLite's backup API needs a destination outside any transaction.
    # Exclusive mode keeps the write lock after COMMIT until this dedicated
    # connection closes. Check for external commits on the same connection
    # that observed the live save before the safety backup.
    if target.execute('PRAGMA locking_mode=EXCLUSIVE').fetchone() != ('exclusive',):
        raise ValueError('save_game_running')
    target.execute('BEGIN EXCLUSIVE')
    target.commit()
    if target.execute('PRAGMA data_version').fetchone() != generation:
        raise ValueError('save_game_running')

    def check(status, remaining, total):
        # Do not enqueue a destructive restore after losing the lock.
        if status & 255 in (5, 6):  # SQLITE_BUSY / SQLITE_LOCKED on both bundled runtimes
            raise ValueError('save_game_running')

    with open_snapshot(staged) as source:
        source.backup(target, progress=check)


def transfer(store, operation, filename, expected_hash):
    if not isinstance(filename, str) or not filename:
        raise ValueError('save_bad_path')
    try:
        path = Path(filename).resolve()
        if (path.suffix.lower() not in ('.sqlite', '.db') or path == store.database
                or (path.exists() and path.samefile(store.database))):
            raise ValueError('save_bad_path')
        if operation == 'save-export':
            # Never use an installation's active database name as an export destination.
            if path.name.lower() == store.database.name.lower():
                raise ValueError('save_bad_path')
            require_snapshot_file(path)
            store.initialize()
            with tempfile.TemporaryDirectory(prefix='.arad-save-', dir=path.parent) as work:
                staged = Path(work) / 'export.sqlite'
                store.copy_portable_save(staged)
                inspect_snapshot(staged)
                # The destination may have been opened during the export.
                require_snapshot_file(path)
                os.replace(staged, path)
            return {}

        require_snapshot_file(path)
        if operation == 'save-preview':
            digest = file_sha256(path)
            preview, _ = inspect_snapshot(path)
            if file_sha256(path) != digest:
                raise ValueError('save_changed')
            require_snapshot_file(path)
            return dict(preview, sha256=digest)

        with tempfile.TemporaryDirectory(prefix='.arad-restore-', dir=store.database.parent) as work:
            staged = Path(work) / 'restore.sqlite'
            shutil.copyfile(path, staged)
            if not isinstance(expected_hash, str) or file_sha256(staged) != expected_hash:
                raise ValueError('save_changed')
            preview, imported_key = inspect_snapshot(staged)
            with closing(sqlite3.connect(store.database.as_uri()+'?mode=rw', uri=True,
                                         timeout=IMPORT_TIMEOUT)) as target:
                generation = target.execute('PRAGMA data_version').fetchone()
                current_key = store.lan_player_key()
                if imported_key is None and current_key is not None:
                    # Older database backups do not include the guest PC's identity.
                    store_lan_player_key(staged, current_key)
                try:
                    backup = store.backup('import-save', include_lan_identity=True)
                except (OSError, sqlite3.Error):
                    raise ValueError('save_safety_backup_failed') from None
                require_snapshot_file(path)
                restore_if_unchanged(target, generation, staged)
        return dict(preview, backupPath=str(backup))
    except (OSError, sqlite3.Error) as error:
        if operation == 'save-import' and isinstance(error, sqlite3.OperationalError) and (
                getattr(error, 'sqlite_errorcode', 0) & 255 in (5, 6) or 'locked' in str(error).lower()):
            raise ValueError('save_game_running') from None
        raise ValueError('save_io_error') from None
