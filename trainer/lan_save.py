# Copyright (c) 2026 eirros. All rights reserved.
"""Move one local character between the home save and a room's guest account."""

from contextlib import contextmanager
import hashlib
import json
import math
import re
import sqlite3
import struct
import uuid

from runtime_compat import timeout


SAVE_LIMIT = 8 * 1024 * 1024
SAVE_TIMEOUT = 10
SAVE_TOKEN = re.compile(r'[a-f0-9]{32}')
ROLE_FIELDS = {'character_id', 'account_id', 'name', 'slot_index', 'display_order'}
ROLE_TABLES = (
    'character_avatar_looks', 'character_items', 'character_item_locks',
    'character_skills', 'character_quests', 'character_completed_quests',
    'character_dungeon_permissions', 'character_modules', 'character_expert_recipes',
    'character_npc_favor', 'character_daily_items', 'character_daily_refresh',
    'character_entry_usage', 'character_permanent_items', 'character_timed_items',
    'character_cof', 'character_premium_skill_costs', 'altar_entries', 'altar_records',
    'tower_records', 'character_village_siege_ghost', 'character_village_siege_period',
    'character_village_siege_result',
)


class SaveError(ValueError):
    pass


def encode(payload):
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')
    if len(raw) > SAVE_LIMIT:
        raise SaveError('lan_save_too_large')
    return raw


async def read_save(reader):
    async with timeout(SAVE_TIMEOUT):
        size, = struct.unpack('!I', await reader.readexactly(4))
        if size > SAVE_LIMIT:
            raise SaveError('lan_save_too_large')
        try:
            payload = json.loads(await reader.readexactly(size))
        except (ValueError, RecursionError):
            raise SaveError('lan_save_invalid') from None
    if not isinstance(payload, dict):
        raise SaveError('lan_save_invalid')
    return payload


async def write_save(writer, payload):
    data = encode(payload)
    writer.write(struct.pack('!I', len(data)))
    async with timeout(SAVE_TIMEOUT):
        for offset in range(0, len(data), 65536):
            writer.write(data[offset:offset + 65536])
            await writer.drain()


def snapshot_hash(snapshot):
    return hashlib.sha256(encode(snapshot)).hexdigest()


def preference(db, key):
    row = db.execute('SELECT value FROM dnf60_local_preferences WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else {}


def save_preference(db, key, value):
    db.execute('INSERT OR REPLACE INTO dnf60_local_preferences VALUES (?,?)', (key, encode(value).decode('ascii')))


def room_save_id(store):
    store.initialize()
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        record = preference(db, 'lan-room-save-id')
        if not record:
            record = {'id': uuid.uuid4().hex}
            save_preference(db, 'lan-room-save-id', record)
        return record['id']


def local_characters(store):
    store.initialize()
    with store.connect() as db:
        order = 'c.display_order, ' if any(field[1] == 'display_order' for field in schema(db, 'characters')) else ''
        return {'characters': [dict(row) for row in db.execute(f'''
            SELECT c.character_id AS id, c.name, c.level, p.profile_id AS profileId,
                   p.display_name AS account
            FROM characters c JOIN dnf60_local_profiles p USING(account_id)
            ORDER BY p.created_at, p.rowid, {order}c.slot_index
        ''')]}


def pet_keys(db):
    db.execute('''CREATE TABLE IF NOT EXISTS dnf60_lan_pet_keys(
        creature_uid INTEGER PRIMARY KEY REFERENCES character_creatures(creature_uid) ON DELETE CASCADE,
        portable_key TEXT NOT NULL)''')


def row_data(row, exclude=()):
    return {key: row[key].hex() if isinstance(row[key], bytes) else row[key]
            for key in row.keys() if key not in exclude}


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def schema(db, table):
    return db.execute(f'PRAGMA table_info({quote(table)})').fetchall()


def snapshot(db, character):
    role = db.execute('SELECT * FROM characters WHERE character_id=?', (character,)).fetchone()
    if role is None:
        raise SaveError('lan_save_missing')
    tables = {}
    for table in ROLE_TABLES:
        fields = schema(db, table)
        if not fields:
            continue
        order = ','.join(quote(field[1]) for field in sorted(fields, key=lambda field: field[5]) if field[5])
        rows = db.execute(f'SELECT * FROM {quote(table)} WHERE character_id=? ORDER BY {order or "rowid"}', (character,))
        tables[table] = [row_data(row, ('character_id',)) for row in rows]
    pets = {}
    for item in tables.get('character_items', ()):
        uid = item.get('creature_uid', 0)
        if not uid:
            continue
        pet_keys(db)
        pet = db.execute('SELECT * FROM character_creatures WHERE creature_uid=? AND character_id=?',
                         (uid, character)).fetchone()
        if not pet:
            raise SaveError('lan_save_invalid')
        saved = db.execute('SELECT portable_key FROM dnf60_lan_pet_keys WHERE creature_uid=?', (uid,)).fetchone()
        key = saved[0] if saved else uuid.uuid4().hex
        if not saved:
            db.execute('INSERT INTO dnf60_lan_pet_keys VALUES (?,?)', (uid, key))
        item['creature_uid'] = key
        if key not in pets:
            effect = db.execute('SELECT * FROM creature_feed_effects WHERE creature_uid=?', (uid,)).fetchone()
            pets[key] = {'pet': row_data(pet, ('creature_uid', 'character_id')),
                         'feed': row_data(effect, ('creature_uid',)) if effect else None}
    state = {'format': 1, 'character': row_data(role, ROLE_FIELDS), 'tables': tables, 'pets': pets}
    from account_vault import portable_vault
    storage = portable_vault(db, role['account_id'])
    if storage is not None:
        state['accountVault'] = storage
    return state


def column_value(value, kind):
    if value is None:
        return value
    if kind == 'INTEGER' and type(value) is int and -(2**63) <= value < 2**63:
        return value
    if kind == 'REAL' and type(value) in (int, float) and abs(value) < 2**63 and math.isfinite(value):
        return value
    if kind == 'TEXT' and isinstance(value, str):
        return value
    if kind == 'BLOB' and isinstance(value, str):
        return bytes.fromhex(value)
    raise SaveError('lan_save_invalid')


def record_values(row, columns, reserved):
    if not isinstance(row, dict) or not row.keys() <= columns.keys() - reserved.keys():
        raise SaveError('lan_save_invalid')
    return {**{key: column_value(value, columns[key]) for key, value in row.items()}, **reserved}


def snapshot_values(row, columns, reserved):
    # A room snapshot contains complete rows, unlike partial warehouse records.
    # A missing column would let INSERT supply a default (e.g. +0 or one item)
    # or let UPDATE retain a value from a different visit.
    if not isinstance(row, dict) or row.keys() != columns.keys() - reserved.keys():
        raise SaveError('lan_save_invalid')
    return record_values(row, columns, reserved)


def insert_row(db, table, values):
    return db.execute(f'INSERT INTO {quote(table)} ({",".join(map(quote, values))}) '
                      f'VALUES ({",".join("?" for _ in values)})', tuple(values.values())).lastrowid


def update_row(db, table, values, key, identifier):
    assignments = ','.join(f'{quote(column)}=?' for column in values)
    db.execute(f'UPDATE {quote(table)} SET {assignments} WHERE {quote(key)}=?', (*values.values(), identifier))


@contextmanager
def restoring(db):
    # A snapshot already includes the results of item locks, rewards and quest
    # triggers. Replaying those triggers here would award or consume them twice.
    if hasattr(db, 'setconfig') and hasattr(sqlite3, 'SQLITE_DBCONFIG_ENABLE_TRIGGER'):
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        try:
            yield
        finally:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, True)
        return
    touched = set(ROLE_TABLES) | {'characters', 'character_creatures', 'creature_feed_effects'}
    triggers = [(name, sql) for name, table, sql in db.execute(
        "SELECT name, tbl_name, sql FROM sqlite_master WHERE type='trigger'") if table in touched]
    for name, _ in triggers:
        db.execute(f'DROP TRIGGER {quote(name)}')
    yield
    # The caller's transaction rolls back both schema and data on failure.
    for _, sql in triggers:
        db.execute(sql)


def restore_pets(db, character, pets, old_ids):
    if not pets and not old_ids:
        return {}
    pet_keys(db)
    definitions = {row[1]: row[2] for row in schema(db, 'character_creatures')}
    effects = {row[1]: row[2] for row in schema(db, 'creature_feed_effects')}
    current = {key: uid for uid, key in db.execute('''
        SELECT p.creature_uid, k.portable_key FROM character_creatures p
        JOIN dnf60_lan_pet_keys k USING(creature_uid) WHERE p.character_id=?
    ''', (character,))}
    restored = {}
    for key, data in pets.items():
        if (not SAVE_TOKEN.fullmatch(key) or not isinstance(data, dict)
                or data.keys() != {'pet', 'feed'}):
            raise SaveError('lan_save_invalid')
        values = snapshot_values(data['pet'], definitions, {'character_id': character, 'creature_uid': None})
        values.pop('creature_uid')
        uid = current.get(key)
        if uid is None:
            uid = insert_row(db, 'character_creatures', values)
            db.execute('INSERT INTO dnf60_lan_pet_keys VALUES (?,?)', (uid, key))
        else:
            update_row(db, 'character_creatures', values, 'creature_uid', uid)
        restored[key] = uid
        db.execute('DELETE FROM creature_feed_effects WHERE creature_uid=?', (uid,))
        if data['feed'] is not None:
            insert_row(db, 'creature_feed_effects', snapshot_values(data['feed'], effects, {'creature_uid': uid}))
    for uid in old_ids - set(restored.values()):
        # Mailed or listed pets belong to this world's native transactions.
        db.execute('''DELETE FROM character_creatures WHERE creature_uid=? AND character_id=?
            AND NOT EXISTS (SELECT 1 FROM character_mail m WHERE m.creature_uid=? AND m.deleted=0 AND m.claimed=0)
            AND NOT EXISTS (SELECT 1 FROM auction_escrow a WHERE a.creature_uid=? AND a.closed=0)''',
                   (uid, character, uid, uid))
    return restored


def restore(db, character, payload, *, new_character=None):
    if not isinstance(payload, dict) or payload.get('format') != 1:
        raise SaveError('lan_save_invalid')
    role, tables, pets = (payload.get(k) for k in ('character', 'tables', 'pets'))
    if not isinstance(tables, dict) or not tables.keys() <= set(ROLE_TABLES) or not isinstance(pets, dict):
        raise SaveError('lan_save_invalid')
    # A missing bag is not an empty bag. Never remove an existing companion
    # until we know every portable key has exactly one inventory owner.
    items = tables.get('character_items')
    if not isinstance(items, list):
        raise SaveError('lan_save_invalid')
    references = set()
    for item in items:
        if not isinstance(item, dict):
            raise SaveError('lan_save_invalid')
        key = item.get('creature_uid')
        if key is None or type(key) is int and key == 0:
            continue
        if not isinstance(key, str) or key not in pets or key in references:
            raise SaveError('lan_save_invalid')
        references.add(key)
    if references != pets.keys():
        raise SaveError('lan_save_invalid')
    definitions = {row[1]: row[2] for row in schema(db, 'characters')}
    # The warehouse and inventory move together. A withdrawal must not be
    # applied while retaining the former copy in the shared account stash.
    if 'cargo_capacity' in definitions and 'accountVault' not in payload:
        raise SaveError('lan_save_invalid')
    values = snapshot_values(role, definitions, dict.fromkeys(ROLE_FIELDS))
    values = {key: value for key, value in values.items() if key not in ROLE_FIELDS}
    if (values.get('job') not in range(7) or values.get('grow_type') not in range(5)
            or values.get('level') not in range(1, 256)):
        raise SaveError('lan_save_invalid')
    with restoring(db):
        if new_character is not None:
            character = insert_row(db, 'characters', {**values, **new_character})
        else:
            update_row(db, 'characters', values, 'character_id', character)
        old_ids = {row[0] for row in db.execute(
            'SELECT creature_uid FROM character_items WHERE character_id=? AND creature_uid>0', (character,))}
        ids = restore_pets(db, character, pets, old_ids)
        for table in ROLE_TABLES:
            columns = {row[1]: row[2] for row in schema(db, table)}
            # An explicit [] clears progress. Omitting a supported table
            # would silently mix two visits when the host reuses a character.
            rows = tables.get(table)
            if not columns and (table not in tables or rows == []):
                continue
            if not columns or not isinstance(rows, list):
                raise SaveError('lan_save_invalid')
            db.execute(f'DELETE FROM {quote(table)} WHERE character_id=?', (character,))
            for row in rows:
                if not isinstance(row, dict):
                    raise SaveError('lan_save_invalid')
                if table == 'character_items' and row.get('creature_uid'):
                    row = dict(row, creature_uid=ids[row['creature_uid']])
                insert_row(db, table, snapshot_values(row, columns, {'character_id': character}))
            if table == 'character_item_locks':
                # Restores suspend the native rules. Finish requests confirmed on the other computer.
                db.execute('DELETE FROM character_item_locks WHERE character_id=? AND unlock_at>0', (character,))
    if 'accountVault' in payload:
        from account_vault import restore_vault
        account = db.execute('SELECT account_id FROM characters WHERE character_id=?', (character,)).fetchone()[0]
        restore_vault(db, account, payload['accountVault'])
    return character


class HomeSave:
    def __init__(self, store, character):
        if type(character) is not int or not 0 < character < 2**31:
            raise SaveError('lan_save_missing')
        self.store, self.character = store, character
        self.key = f'lan-home-character/{character}'
        store.initialize()
        with store.connect() as db:
            self.name, self.profile = self.owner(db)

    def owner(self, db):
        row = db.execute('''SELECT c.name,p.profile_id FROM characters c
            JOIN dnf60_local_profiles p USING(account_id) WHERE c.character_id=?''', (self.character,)).fetchone()
        if not row:
            raise SaveError('lan_save_missing')
        return tuple(row)

    def prepare(self, host):
        if not isinstance(host, str) or not SAVE_TOKEN.fullmatch(host):
            raise SaveError('lan_incompatible')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if self.owner(db) != (self.name, self.profile):
                raise SaveError('lan_save_conflict')
            state = snapshot(db, self.character)
            digest = snapshot_hash(state)
            saved = preference(db, self.key)
            if (saved.get('host'), saved.get('base'), saved.get('profile')) != (host, digest, self.profile):
                saved = {'host': host, 'visit': uuid.uuid4().hex, 'base': digest, 'profile': self.profile}
            # Keep the visit for recovering room progress but retire the
            # previous connection's writer, even when the base is identical.
            self.writer = saved['writer'] = uuid.uuid4().hex
            save_preference(db, self.key, saved)
            self.visit = saved['visit']
            return {'visit': self.visit, 'snapshot': state}

    def checked_save(self, db):
        saved = preference(db, self.key)
        if (saved.get('visit') != self.visit or saved.get('writer') != self.writer
                or self.owner(db) != (self.name, self.profile)
                or snapshot_hash(snapshot(db, self.character)) != saved.get('base')):
            raise SaveError('lan_save_conflict')
        return saved

    def verify(self):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self.checked_save(db)

    def finish(self):
        # A confirmed exit ends recovery. Reusing its visit on the next
        # join could replay an older copy from a restored room backup.
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self.checked_save(db)
            db.execute('DELETE FROM dnf60_local_preferences WHERE key=?', (self.key,))

    def apply(self, state):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            saved = self.checked_save(db)
            restore(db, self.character, state)
            saved['base'] = snapshot_hash(snapshot(db, self.character))
            save_preference(db, self.key, saved)


class HostedSave:
    def __init__(self, store, login, player, name, transfer):
        self.store = store
        visit = transfer.get('visit')
        if not isinstance(visit, str) or not SAVE_TOKEN.fullmatch(visit):
            raise SaveError('lan_save_invalid')
        self.visit = visit
        self.writer = uuid.uuid4().hex
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            account = db.execute('''SELECT a.account_id FROM accounts a JOIN dnf60_lan_guests g USING(account_id)
                WHERE a.account_name=? AND a.gm_enabled=0 AND g.player_hash=?
                AND NOT EXISTS (SELECT 1 FROM dnf60_local_profiles p WHERE p.account_id=a.account_id)''',
                                 (login, hashlib.sha256(bytes.fromhex(player)).hexdigest())).fetchone()
            if not account:
                raise SaveError('lan_guest_account_error')
            self.account = account[0]
            self.key = f'lan-room-character/{self.account}'
            prior = preference(db, self.key)
            current = db.execute('SELECT character_id FROM characters WHERE account_id=? AND character_id=?',
                                 (self.account, prior.get('character'))).fetchone()
            self.character = current[0] if current else None
            if current and prior.get('visit') == visit:
                # Resume the same progress, but retire in-flight exports and
                # acknowledgements from the disconnected socket.
                save_preference(db, self.key, dict(prior, writer=self.writer))
                return
            if current:
                old = snapshot_hash(snapshot(db, self.character))
                if old not in (prior.get('received'), snapshot_hash(transfer['snapshot'])):
                    # A recent offline edit may start a new visit. Preserve the
                    # room's copy when it contains progress the player never received.
                    store.backup('reseed-lan-character')
            new = None
            if not current:
                slots = {r[0] for r in db.execute('SELECT slot_index FROM characters WHERE account_id=?', (self.account,))}
                slot = next((i for i in range(16) if i not in slots), None)
                if slot is None:
                    raise SaveError('lan_save_invalid')
                if db.execute('SELECT 1 FROM characters WHERE name=?', (name,)).fetchone():
                    name = 'G' + uuid.uuid4().hex[:10]
                new = {'account_id': self.account, 'name': name, 'slot_index': slot}
            self.character = restore(db, self.character, transfer['snapshot'], new_character=new)
            received = snapshot_hash(snapshot(db, self.character))
            save_preference(db, self.key, {'character': self.character, 'visit': visit,
                                           'writer': self.writer, 'received': received})

    def checked_visit(self, db):
        record = preference(db, self.key)
        if (record.get('visit') != self.visit or record.get('character') != self.character
                or record.get('writer') != self.writer):
            raise SaveError('lan_save_conflict')
        return record

    def export(self):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self.checked_visit(db)
            if not db.execute('SELECT 1 FROM characters WHERE character_id=? AND account_id=?',
                              (self.character, self.account)).fetchone():
                raise SaveError('lan_save_missing')
            return snapshot(db, self.character)

    def acknowledge(self, digest, *, final=False):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            record = self.checked_visit(db)
            # A reward may commit between tunnel shutdown and the client ACK.
            # Confirm only the exact state sent for this final transaction.
            if final and snapshot_hash(snapshot(db, self.character)) != digest:
                raise SaveError('lan_save_changed')
            record['received'] = digest
            save_preference(db, self.key, record)
