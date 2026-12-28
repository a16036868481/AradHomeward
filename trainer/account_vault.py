# Copyright (c) 2026 eirros. All rights reserved.
"""Account-owned items behind the native warehouse view."""

from functools import lru_cache
from pathlib import Path
import hashlib
import json
import threading
import re
import time

from assets import GAME, Pvf
from item_grants import script_rules
from runtime_compat import file_sha256 as file_digest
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


def script_definitions(path):
    """Read directly for custom server data and when generating the stock index."""
    pvf = Pvf(path)
    rules = {}
    for group in ('equipment', 'stackable'):
        index = pvf.read(f'{group}/{group}.lst')
        for number, filename in re.findall(rb'(?m)^\s*(\d+)\s+`([^`]+)`', index):
            # Pvf.entries uses the same canonical spelling as Pvf.read.
            name = filename.decode('gbk', 'replace').lower().replace('\\', '/')
            script = group + '/' + name
            if script in pvf.entries:
                rules[int(number)] = script_definition(pvf, script)
    return rules


def script_definition(pvf, path):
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


# One worker validates and loads the index for the installation. Hold only
# numeric placement rules, never a second copy of the entire game archive.
_RULES = Path(__file__).with_name('vault-placements.json')
_index_lock = threading.Lock()


def expand_ranges(ranges):
    rules = {}
    previous = -1
    for start, stop, space, lo, hi, limit in ranges:
        if (not all(type(x) is int for x in (start, stop, space, lo, hi, limit))
                or not previous < start <= stop <= 2147483647 or stop - start + len(rules) >= 250000
                or (lo, hi) not in BAG_SECTIONS.get(space, ()) or not 1 <= limit <= 2147483647):
            raise ValueError('invalid placement range')
        rules.update(dict.fromkeys(range(start, stop + 1), (space, lo, hi, limit)))
        previous = stop
    if not rules:
        raise ValueError('empty placement index')
    return rules


def load_definitions(path, index):
    try:
        raw = index.read_bytes()
        if hashlib.sha256(raw).hexdigest() == INDEX_SHA256:
            doc = json.loads(raw)
            if doc['serverSha256'] == file_digest(path):
                return expand_ranges(doc['ranges'])
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return script_definitions(path)


INDEX_SHA256 = '66b7526b4f8b8a88f502f82f4bcf714acae6e7fdd64ddbd51cecf39a1f80d63a'


@lru_cache(maxsize=1)
def _definitions():
    return load_definitions(GAME / 'ACT12_Server' / 'Script.pvf', _RULES)


def definition(key):
    with _index_lock:
        return _definitions().get(key)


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


def canonical_stack(record, rule):
    # Earlier builds saved the stack's current count as its limit for mixed-case
    # paths. Only repair matching stacks on use, never reclassify other gear.
    if not rule or rule[3] <= 1 or record['pet'] or count(record) > rule[3]:
        return record
    space, lo, hi, _ = record['placement']
    if tuple(rule[:3]) == (space, lo, hi) or (space == rule[0] == 0 and 3 <= lo == hi <= 8):
        return dict(record, placement=list(rule))
    return record


def destination(rows, allowed, requested, record, amount, *, auto=False):
    preferred = [requested] if requested in allowed else []
    rest = [slot for slot in allowed if slot != requested]
    # Automatic put-in and take-out should reuse a compatible stack even
    # when a lower numbered slot is empty. Honour explicit empty drag targets.
    free = None
    for slot in preferred + rest:
        other = rows.get(slot)
        if other and merges(other, record) and count(other) + amount <= record['placement'][3]:
            return slot, stack(other, count(other) + amount)
        if not other and free is None:
            if not auto and slot == requested:
                return slot, stack(record, amount)
            free = slot
    if free is not None:
        return free, stack(record, amount)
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
    rule = definition(item_key)
    if rule and rule[3] > 1:
        rows = {slot: canonical_stack(row, rule) if key(row) == item_key else row
                for slot, row in rows.items()}
        if source == CARGO:
            record = rows[source_slot]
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
        return CARGO, reorder(db, account, rows, slots, source_slot, target_slot, amount), amount
    if target == CARGO:
        slot, result = destination(rows, slots, target_slot, record, amount,
                                   auto=target_slot in (0, 65535) and not target_key)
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
    desired = target_slot if target == space else -1
    slot, result = destination(occupied, candidates, desired, record, amount,
                               auto=desired not in candidates or desired == 65535)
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


# A warehouse row is JSON until it is withdrawn. Check the constraints
# that the native inventory packet and the destination tables will apply
# before accepting a room save that could replace the entire account stash.
ITEM_BOUNDS = {
    'item_key': (3, 2147483647), 'item_count': (1, 2147483647),
    'durability': (0, 65535), 'enhance_type': (0, 255), 'enhance_value': (0, 65535),
    'item_attr': (0, 255), 'sealed': (0, 1), 'enchant_card': (0, 2147483647),
    'quality_seed': (-1, 2147483647), 'lock_state': (0, 2),
    'unlock_at': (0, 2**63 - 1), 'expires_at': (0, 2**63 - 1),
}


def portable_fields(db, table, excluded):
    columns = schema(db, table)
    required = {row[1] for row in columns if row[3] and row[4] is None} - set(excluded)
    # Preserve enhancement, socket data and item identity even for fields
    # where SQLite would silently replace a missing value with a default.
    if table == 'character_items':
        required.update(row[1] for row in columns if row[3] and row[1] in
                        ('durability', 'enhance_type', 'enhance_value', 'sealed', 'item_attr', 'enchant_card',
                         'quality_seed', 'avatar_sockets'))
    elif table == 'character_creatures':
        # Withdrawing to another character allocates a fresh creature row.
        # Missing progress would silently become SQLite defaults there.
        required.update(row[1] for row in columns if row[3] and row[1] in
                        ('experience', 'name', 'no_charge'))
    return {row[1]: row[2] for row in columns}, required, dict.fromkeys(excluded)


def check_fields(record, spec):
    columns, required, reserved = spec
    if not required <= record.keys() or any(value is None for value in record.values()):
        raise VaultError('missing saved item fields')
    try:
        return record_values(record, columns, reserved)
    except (ValueError, TypeError, OverflowError) as error:
        raise VaultError('invalid saved item fields') from error


def restore_vault(db, account, payload):
    if (not isinstance(payload, dict) or type(payload.get('capacity')) is not int
            or payload['capacity'] not in CAPACITIES):
        raise VaultError('invalid saved warehouse size')
    size = payload['capacity']
    entries = payload.get('slots')
    if not isinstance(entries, list) or len(entries) > size:
        raise VaultError('invalid saved warehouse slots')
    items = portable_fields(db, 'character_items', ITEM_EXCLUDED)
    creatures = portable_fields(db, 'character_creatures', ('character_id', 'creature_uid'))
    effects = portable_fields(db, 'creature_feed_effects', ('creature_uid',))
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
        values = check_fields(item, items)
        for field, (minimum, maximum) in ITEM_BOUNDS.items():
            if field in item and not minimum <= item[field] <= maximum:
                raise VaultError('saved item field outside inventory limits')
        placement = record['placement']
        if (not isinstance(placement, list) or len(placement) != 4
                or any(type(v) is not int for v in placement)):
            raise VaultError('invalid saved item placement')
        space, begin, end, limit = placement
        # Unknown quick-slot items can return to their original slot, but
        # no imported range should cross sections or include equipped slots.
        sockets = values.get('avatar_sockets')
        if sockets is not None and len(sockets) != 30 and (space == 1 or sockets or 'avatar_sockets' in items[1]):
            raise VaultError('invalid saved avatar sockets')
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
            check_fields(pet, creatures)
            if (pet['item_key'] != key(record) or count(record) != 1 or not 1 <= pet['level'] <= 255
                    or not 0 <= pet['stomach'] <= 255 or not 0 <= pet.get('experience', 0) <= 2147483647
                    or pet.get('no_charge', 0) not in (0, 1)):
                raise VaultError('invalid saved creature fields')
        if record['feed'] is not None:
            if (record['pet'] is None or not isinstance(record['feed'], dict)
                    or type(record['feed'].get('expires_at_ms')) is not int):
                raise VaultError('invalid saved creature effect')
            check_fields(record['feed'], effects)
        copy[slot] = record
    initialize(db)
    db.execute('INSERT OR REPLACE INTO account_vault_sizes VALUES(?,?)', (account, size))
    db.execute('DELETE FROM account_vault_items WHERE account_id=?', (account,))
    for slot, record in copy.items():
        put(db, account, slot, record)
