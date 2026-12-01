# Copyright (c) 2026 eirros. All rights reserved.
"""Settle equipment unlocks inside the native inventory transaction."""

from contextlib import closing
from pathlib import Path
import sqlite3


# Zero means permanently locked. A positive timestamp in the past tells the
# native server to send the explicit unlocked state and then remove the row.
RELEASED_AT = 1


def install(database):
    uri = Path(database).resolve().as_uri() + '?mode=rw'
    with closing(sqlite3.connect(uri, uri=True, timeout=8)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        # Some imported saves predate the native migration from inline locks.
        db.execute('''CREATE TABLE IF NOT EXISTS character_item_locks(
            character_id INTEGER NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            item_space INTEGER NOT NULL, slot_index INTEGER NOT NULL, unlock_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(character_id,item_space,slot_index))''')
        for suffix, event in (('insert', 'INSERT'), ('update', 'UPDATE OF unlock_at')):
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS arad_item_unlock_{suffix}
                AFTER {event} ON character_item_locks WHEN NEW.unlock_at > {RELEASED_AT}
                BEGIN
                    UPDATE character_item_locks SET unlock_at={RELEASED_AT}
                    WHERE character_id=NEW.character_id AND item_space=NEW.item_space AND slot_index=NEW.slot_index;
                END''')
        db.execute('UPDATE character_item_locks SET unlock_at=? WHERE unlock_at>?', (RELEASED_AT, RELEASED_AT))
