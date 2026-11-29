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
            store.initialize()
            with tempfile.TemporaryDirectory(prefix='.arad-save-', dir=path.parent) as work:
                staged = Path(work) / 'export.sqlite'
                store.copy_portable_save(staged)
                inspect_snapshot(staged)
                os.replace(staged, path)
            return {}

        require_snapshot_file(path)
        if operation == 'save-preview':
            digest = file_sha256(path)
            preview, _ = inspect_snapshot(path)
            if file_sha256(path) != digest:
                raise ValueError('save_changed')
            return dict(preview, sha256=digest)

        with tempfile.TemporaryDirectory(prefix='.arad-restore-', dir=store.database.parent) as work:
            staged = Path(work) / 'restore.sqlite'
            shutil.copyfile(path, staged)
            if not isinstance(expected_hash, str) or file_sha256(staged) != expected_hash:
                raise ValueError('save_changed')
            preview, imported_key = inspect_snapshot(staged)
            current_key = store.lan_player_key()
            if imported_key is None and current_key is not None:
                # Older database backups do not include the guest PC's identity.
                store_lan_player_key(staged, current_key)
            try:
                backup = store.backup('import-save', include_lan_identity=True)
            except (OSError, sqlite3.Error):
                raise ValueError('save_safety_backup_failed') from None
            # Restore via SQLite's own transaction so existing WAL state is handled
            # by SQLite and a failed restore cannot leave a partly replaced save.
            with open_snapshot(staged) as source, \
                    closing(sqlite3.connect(store.database.as_uri()+'?mode=rw', uri=True, timeout=20)) as target:
                source.backup(target)
        return dict(preview, backupPath=str(backup))
    except (OSError, sqlite3.Error):
        raise ValueError('save_io_error') from None
