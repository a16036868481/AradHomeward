# Copyright (c) 2026 eirros. All rights reserved.
"""Account-owned items behind the native warehouse view."""

from functools import lru_cache
import json
import re
import time

from assets import GAME, Pvf
from item_grants import script_rules
from lan_save import insert_row, record_values, restoring, row_data, schema


CARGO = 2
BAGS = {0, 1, 7}
CAPACITIES = tuple(range(8, 121, 16))
ITEM_EXCLUDED = {'character_id', 'item_space', 'slot_index', 'creature_uid'}
MAIN_SECTIONS = ((9, 40), (41, 72), (73, 104), (105, 136), (137, 168), (169, 231))
BAG_SECTIONS = {0: MAIN_SECTIONS, 1: ((0, 104),), 7: ((0, 139), (140, 188), (189, 237))}
MATERIAL_GROUPS = {
    b'`[material]`': (0, 73, 104),
    b'`[quest]`': (0, 105, 136),
    b'`[material expert job]`': (0, 137, 168),
    b'`[avatar emblem]`': (0, 169, 231),
    b'`[creature]`': (7, 189, 237),
    b'`[feed]`': (7, 189, 237),
}


class VaultError(ValueError):
    pass


def available(db):
    return bool(schema(db, 'account_vault_items'))


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS account_vault_sizes(
        account_id INTEGER PRIMARY KEY REFERENCES accounts(account_id) ON DELETE CASCADE,
        capacity INTEGER NOT NULL CHECK(capacity BETWEEN 8 AND 120 AND (capacity-8)%16=0))''')
    db.execute('''CREATE TABLE IF NOT EXISTS account_vault_items(
        account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
        slot_index INTEGER NOT NULL CHECK(slot_index BETWEEN 0 AND 119),
        data TEXT NOT NULL,
        PRIMARY KEY(account_id,slot_index))''')


def capacity(db, account):
    value = db.execute('SELECT max(cargo_capacity) FROM characters WHERE account_id=?', (account,)).fetchone()[0]
    largest = db.execute('SELECT max(slot_index) FROM account_vault_items WHERE account_id=?', (account,)).fetchone()[0] if available(db) else None
    saved = db.execute('SELECT capacity FROM account_vault_sizes WHERE account_id=?', (account,)).fetchone() if schema(db, 'account_vault_sizes') else None
    required = max(value or 8, saved[0] if saved else 8, 0 if largest is None else largest + 1)
    return next(size for size in CAPACITIES if size >= required)


def settled_record(record):
    # A positive timestamp in an older account stash is an already confirmed request.
    return dict(record, lock=None) if record['lock'] is not None and record['lock'] > 0 else record


def account_rows(db, account, *, expire=False, include_expired=False):
    if not available(db):
        return {}
    rows = {slot: settled_record(json.loads(data)) for slot, data in db.execute(
        'SELECT slot_index,data FROM account_vault_items WHERE account_id=? ORDER BY slot_index', (account,))}
    if include_expired:
        return rows
    now = int(time.time())
    expired = [slot for slot, record in rows.items() if 0 < record['item']['expires_at'] <= now]
    for slot in expired:
        del rows[slot]
    if expire:
        db.executemany('DELETE FROM account_vault_items WHERE account_id=? AND slot_index=?',
                       ((account, slot) for slot in expired))
    return rows


def encode(record):
    return json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False)


def put(db, account, slot, record):
    db.execute('INSERT OR REPLACE INTO account_vault_items VALUES(?,?,?)', (account, slot, encode(settled_record(record))))


def unlock(db, account, character, slot):
    db.execute('BEGIN IMMEDIATE')
    owner_capacity(db, account, character)
    record = account_rows(db, account).get(slot)
    if not record or record['lock'] != 0:
        raise VaultError('no locked item in this warehouse slot')
    put(db, account, slot, dict(record, lock=None))


def owner_capacity(db, account, character):
    row = db.execute('SELECT cargo_capacity FROM characters WHERE account_id=? AND character_id=?',
                     (account, character)).fetchone()
    if not row:
        raise VaultError('character owner mismatch')
    return row[0]


@lru_cache(maxsize=1)
def item_index():
    pvf = Pvf(GAME / 'ACT12_Server' / 'Script.pvf')
    scripts = {}
    for group in ('equipment', 'stackable'):
        index = pvf.read(f'{group}/{group}.lst')
        for number, filename in re.findall(rb'(?m)^\s*(\d+)\s+`([^`]+)`', index):
            scripts[int(number)] = group + '/' + filename.decode('gbk', 'replace')
    return pvf, scripts


@lru_cache(maxsize=4096)
def definition(key):
    pvf, scripts = item_index()
    path = scripts.get(key)
    if path is None or path not in pvf.entries:
        return None
    tokens, _, _ = script_rules(pvf.read(path))
    if path.startswith('stackable/'):
        kind = tokens[tokens.index(b'[stackable type]') + 1] if b'[stackable type]' in tokens else b''
        limit = 1000000
        if b'[stack limit]' in tokens:
            value = tokens[tokens.index(b'[stack limit]') + 1]
            if value.isdigit():
                limit = max(1, min(2147483647, int(value)))
        return (*MATERIAL_GROUPS.get(kind, (0, 41, 72)), limit)
    kind = tokens[tokens.index(b'[equipment type]') + 1] if b'[equipment type]' in tokens else b''
    if kind.endswith(b' avatar]`'):
        return (1, 0, 104, 1)
    if kind == b'`[creature]`':
        return (7, 0, 139, 1)
    if kind.startswith(b'`[artifact '):
        return (7, 140, 188, 1)
    return (0, 9, 40, 1)


def original_placement(row):
    space, slot = row['item_space'], row['slot_index']
    known = definition(row['item_key'])
    if known and known[0] == space and (known[1] <= slot <= known[2] or space == 0 and 3 <= slot <= 8):
        return known
    groups = BAG_SECTIONS[space]
    begin, end = next(((lo, hi) for lo, hi in groups if lo <= slot <= hi), (slot, slot))
    return space, begin, end, max(1, row['item_count'])


def instance(db, character, item):
    lock = db.execute('SELECT unlock_at FROM character_item_locks WHERE character_id=? AND item_space=? AND slot_index=? AND unlock_at=0',
                      (character, item['item_space'], item['slot_index'])).fetchone()
    pet = feed = None
    if item['creature_uid']:
        uid = item['creature_uid']
        pet = db.execute('SELECT * FROM character_creatures WHERE creature_uid=? AND character_id=?',
                         (uid, character)).fetchone()
        if not pet:
            raise VaultError('missing creature')
        feed = db.execute('SELECT * FROM creature_feed_effects WHERE creature_uid=?', (uid,)).fetchone()
    return {
        'item': row_data(item, ITEM_EXCLUDED),
        'placement': list(original_placement(item)),
        'lock': lock[0] if lock else None,
        'pet': row_data(pet, ('creature_uid', 'character_id')) if pet else None,
        'feed': row_data(feed, ('creature_uid',)) if feed else None,
    }


def count(record):
    return record['item']['item_count']


def key(record):
    return record['item']['item_key']


def stack(record, amount):
    return dict(record, item=dict(record['item'], item_count=amount))


def merges(first, second):
    if first['pet'] or second['pet'] or first['lock'] is not None or second['lock'] is not None:
        return False
    return (first['placement'] == second['placement'] and
            {k: v for k, v in first['item'].items() if k not in ('item_count', 'created_at')} ==
            {k: v for k, v in second['item'].items() if k not in ('item_count', 'created_at')})


def destination(rows, allowed, requested, record, amount):
    preferred = [requested] if requested in allowed else []
    rest = [slot for slot in allowed if slot != requested]
    for slot in preferred + rest:
        other = rows.get(slot)
        if other and merges(other, record) and count(other) + amount <= record['placement'][3]:
            return slot, stack(other, count(other) + amount)
        if not other:
            return slot, stack(record, amount)
    raise VaultError('no room in the destination')


def fields(db, table):
    return {row[1]: row[2] for row in schema(db, table)}


def insert_instance(db, character, space, slot, record):
    uid = 0
    if record['pet']:
        uid = insert_row(db, 'character_creatures', record_values(record['pet'], fields(db, 'character_creatures'),
                        {'character_id': character}))
        if record['feed']:
            insert_row(db, 'creature_feed_effects', record_values(record['feed'], fields(db, 'creature_feed_effects'),
                       {'creature_uid': uid}))
    item = record_values(record['item'], fields(db, 'character_items'),
                         {'character_id': character, 'item_space': space, 'slot_index': slot, 'creature_uid': uid})
    # The lock table below is authoritative, including for gear from an older shared stash.
    for field in ('lock_state', 'unlock_at'):
        if field in item:
            item[field] = 0
    insert_row(db, 'character_items', item)
    if record['lock'] is not None:
        db.execute('INSERT INTO character_item_locks VALUES(?,?,?,?)', (character, space, slot, record['lock']))


def remove_instance(db, character, space, slot, uid):
    db.execute('DELETE FROM character_items WHERE character_id=? AND item_space=? AND slot_index=?',
               (character, space, slot))
    db.execute('DELETE FROM character_item_locks WHERE character_id=? AND item_space=? AND slot_index=?',
               (character, space, slot))
    if uid:
        db.execute('DELETE FROM creature_feed_effects WHERE creature_uid=?', (uid,))
        db.execute('DELETE FROM character_creatures WHERE creature_uid=? AND character_id=?', (uid, character))


def move(db, account, character, source, source_slot, item_key, amount, target, target_slot, target_key):
    """Move once, with the inventory and warehouse in the same write transaction."""
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('BEGIN IMMEDIATE')
    owner_capacity(db, account, character)
    initialize(db)
    slots = range(capacity(db, account))
    rows = account_rows(db, account, expire=True)
    if source == CARGO:
        record = rows.get(source_slot)
    else:
        if source not in BAGS or source == 0 and source_slot < 3:
            raise VaultError('invalid inventory source')
        bag = db.execute('SELECT * FROM character_items WHERE character_id=? AND item_space=? AND slot_index=?',
                         (character, source, source_slot)).fetchone()
        record = instance(db, character, bag) if bag else None
    if amount is None and record:
        amount = count(record)
    if not record or key(record) != item_key or not 0 < amount <= count(record):
        raise VaultError('the source slot has changed')
    if record['item']['expires_at'] and record['item']['expires_at'] <= time.time():
        raise VaultError('item has expired')
    if (record['pet'] or record['lock'] is not None) and amount != count(record):
        raise VaultError('cannot split a unique instance')
    # Native Put In sends slot zero and target key zero as a placement hint,
    # even after that slot has filled. Cross-space deposits then find another
    # free slot/compatible stack, as the personal warehouse does. The target
    # key is also only a hint on deposits; no destination item is replaced.
    # Reordering still requires the expected target snapshot before swapping.
    if source == target == CARGO:
        current_target = key(rows[target_slot]) if target_slot in rows else 0
        if current_target != target_key:
            raise VaultError('the destination slot has changed')
    if source == target == CARGO:
        return CARGO, reorder(db, account, rows, slots, source_slot, target_slot, amount), amount
    if target == CARGO:
        slot, result = destination(rows, slots, target_slot, record, amount)
        with restoring(db):
            if amount == count(record):
                remove_instance(db, character, source, source_slot, bag['creature_uid'])
            else:
                db.execute('UPDATE character_items SET item_count=item_count-? WHERE character_id=? AND item_space=? AND slot_index=?',
                           (amount, character, source, source_slot))
            put(db, account, slot, result)
        return CARGO, slot, amount
    if source != CARGO or target not in BAGS:
        raise VaultError('invalid inventory destination')
    space, begin, end, _ = record['placement']
    inventory = {row['slot_index']: row for row in db.execute(
        'SELECT * FROM character_items WHERE character_id=? AND item_space=?', (character, space))}
    occupied = {slot: instance(db, character, row) for slot, row in inventory.items()
                if begin <= slot <= end and row['item_key'] == item_key}
    # A different occupied item blocks a slot but never counts as a stack.
    candidates = [slot for slot in range(begin, end + 1) if slot not in inventory or slot in occupied]
    slot, result = destination(occupied, candidates, target_slot if target == space else -1, record, amount)
    with restoring(db):
        if slot in inventory:
            db.execute('UPDATE character_items SET item_count=? WHERE character_id=? AND item_space=? AND slot_index=?',
                       (count(result), character, space, slot))
        else:
            insert_instance(db, character, space, slot, result)
        if amount == count(record):
            db.execute('DELETE FROM account_vault_items WHERE account_id=? AND slot_index=?', (account, source_slot))
        else:
            put(db, account, source_slot, stack(record, count(record) - amount))
    return space, slot, amount


def reorder(db, account, rows, allowed, source, target, amount):
    if target not in allowed or target == source:
        raise VaultError('invalid warehouse slot')
    item, other = rows[source], rows.get(target)
    if other and merges(item, other) and count(other) + amount <= item['placement'][3]:
        put(db, account, target, stack(other, count(other) + amount))
        other = None
    elif not other or amount == count(item):
        put(db, account, target, stack(item, amount))
    else:
        raise VaultError('the destination slot is occupied')
    if amount < count(item):
        put(db, account, source, stack(item, count(item) - amount))
    elif other:
        put(db, account, source, other)
    else:
        db.execute('DELETE FROM account_vault_items WHERE account_id=? AND slot_index=?', (account, source))
    return target


def compact(db, account, character):
    db.execute('BEGIN IMMEDIATE')
    owner_capacity(db, account, character)
    initialize(db)
    rows = account_rows(db, account, expire=True)
    db.execute('DELETE FROM account_vault_items WHERE account_id=?', (account,))
    for slot, record in enumerate(rows.values()):
        put(db, account, slot, record)


def portable_vault(db, account):
    if 'cargo_capacity' not in fields(db, 'characters'):
        return None
    return {'capacity': capacity(db, account), 'slots': list(account_rows(db, account, include_expired=True).items())}


def restore_vault(db, account, payload):
    if (not isinstance(payload, dict) or type(payload.get('capacity')) is not int
            or payload['capacity'] not in CAPACITIES):
        raise VaultError('invalid saved warehouse size')
    size = payload['capacity']
    entries = payload.get('slots')
    if not isinstance(entries, list) or len(entries) > size:
        raise VaultError('invalid saved warehouse slots')
    items = fields(db, 'character_items')
    creatures = fields(db, 'character_creatures')
    effects = fields(db, 'creature_feed_effects')
    copy = {}
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise VaultError('invalid saved warehouse slot')
        slot, record = entry
        if (type(slot) is not int or not 0 <= slot < size or slot in copy
                or not isinstance(record, dict) or record.keys() != {'item', 'placement', 'lock', 'pet', 'feed'}):
            raise VaultError('invalid saved warehouse item')
        item = record['item']
        if (not isinstance(item, dict)
                or any(type(item.get(field)) is not int for field in ('item_key', 'item_count', 'expires_at'))
                or key(record) <= 2 or count(record) <= 0):
            raise VaultError('invalid saved warehouse item')
        record_values(item, items, dict.fromkeys(ITEM_EXCLUDED))
        placement = record['placement']
        if (not isinstance(placement, list) or len(placement) != 4
                or any(type(v) is not int for v in placement)):
            raise VaultError('invalid saved item placement')
        space, begin, end, limit = placement
        # Unknown quick-slot items can return to their original slot, but
        # no imported range should cross sections or include equipped slots.
        single_quick_slot = space == 0 and 3 <= begin == end <= 8
        if (not 0 < limit <= 2147483647 or not (single_quick_slot or
                any(lo <= begin <= end <= hi for lo, hi in BAG_SECTIONS.get(space, ())))):
            raise VaultError('invalid saved item placement')
        lock = record['lock']
        if lock is not None and (type(lock) is not int or not 0 <= lock < 2**63):
            raise VaultError('invalid saved item lock')
        if record['pet'] is not None:
            pet = record['pet']
            if (not isinstance(pet, dict) or type(pet.get('item_key')) is not int
                    or pet['item_key'] <= 2 or pet.get('stomach') is None or pet.get('level') is None):
                raise VaultError('invalid saved creature')
            record_values(pet, creatures, {'character_id': None, 'creature_uid': None})
        if record['feed'] is not None:
            if (record['pet'] is None or not isinstance(record['feed'], dict)
                    or type(record['feed'].get('expires_at_ms')) is not int):
                raise VaultError('invalid saved creature effect')
            record_values(record['feed'], effects, {'creature_uid': None})
        copy[slot] = record
    initialize(db)
    db.execute('INSERT OR REPLACE INTO account_vault_sizes VALUES(?,?)', (account, size))
    db.execute('DELETE FROM account_vault_items WHERE account_id=?', (account,))
    for slot, record in copy.items():
        put(db, account, slot, record)
