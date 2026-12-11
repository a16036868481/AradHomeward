# Copyright (c) 2026 eirros. All rights reserved.
"""Offline GM cleanup. Bind the confirmation to the rows the operator reviewed."""
import hashlib
import hmac
import secrets
import sqlite3

QUESTS = '/api/quests/abandon-batch'
BAG = '/api/inventory/delete-batch'
LIMITS = {QUESTS: 100, BAG: 512}
_SECRET = secrets.token_bytes(32)
STALE = '所选内容已变化或已锁定，整批未删除。请刷新后重新选择。'
OFFLINE = '批量删除需要角色离线，请先退回角色选择界面。'
UNAVAILABLE = '暂时无法确认角色是否离线，请稍后重试。'


def _signature(kind, row):
    # Include instance identity, character, stack, upgrades, sockets or quest
    # progress. A replacement in the same slot must not inherit a selection.
    return hmac.new(_SECRET, repr((kind, tuple(row))).encode('utf-8'), hashlib.sha256).hexdigest()


def _candidates(db, kind, character):
    if kind == QUESTS:
        rows = db.execute("""SELECT q.rowid, q.* FROM character_quests q
            WHERE q.character_id=?
              AND NOT EXISTS (SELECT 1 FROM character_completed_quests c
                              WHERE c.character_id=q.character_id AND c.quest_id=q.quest_id)
              AND NOT EXISTS (SELECT 1 FROM gm_web_quest_requests r
                              WHERE r.character_id=q.character_id AND r.quest_id=q.quest_id AND r.status=0)
            """, (character,))
        return {r['quest_id']: r for r in rows}
    if kind != BAG:
        raise ValueError('不支持此管理接口')
    rows = db.execute("""SELECT i.rowid, i.* FROM character_items i
        WHERE i.character_id=? AND i.item_space=0 AND i.slot_index>=0
          AND i.lock_state=0 AND i.creature_uid=0
          AND NOT EXISTS (SELECT 1 FROM character_item_locks l
              WHERE l.character_id=i.character_id AND l.item_space=i.item_space AND l.slot_index=i.slot_index
              AND (l.unlock_at=0 OR l.unlock_at>CAST(strftime('%s','now') AS INTEGER)))
        """, (character,))
    return {r['slot_index']: r for r in rows}


def reviewed_rows(db, kind, character, items):
    """Return copies so token changes never pollute cached quest rows."""
    candidates = _candidates(db, kind, character)
    result = []
    for item in items:
        value = dict(item)
        value.pop('deleteToken', None)
        if kind == QUESTS:
            row = candidates.get(item['id']) if item.get('status') == 'active' else None
        else:
            row = candidates.get(item['slot_index']) if item['item_space'] == 0 else None
            if row is not None and any(item[field] != row[field] for field in
                                        ('item_key', 'item_count', 'durability', 'enhance_type',
                                         'enhance_value', 'sealed', 'item_attr', 'expires_at', 'lock_state')
                                        if field in item):
                row = None
        if row is not None:
            value['deleteToken'] = _signature(kind, row)
        result.append(value)
    return result


def _integer(value, minimum=1):
    if type(value) is not int or not minimum <= value <= 2147483647:
        raise ValueError('批量删除参数无效，请重新选择。')
    return value


def validate(kind, body):
    if kind not in LIMITS or not isinstance(body, dict):
        raise ValueError('批量删除参数无效，请重新选择。')
    character = _integer(body.get('id'))
    items = body.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= LIMITS[kind]:
        raise ValueError('请选择有效数量的任务或物品。')
    checked = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(STALE)
        if kind == QUESTS:
            key = _integer(item.get('questId'))
        else:
            if _integer(item.get('space'), 0) != 0:
                raise ValueError(STALE)
            key = _integer(item.get('slot'), 0)
            _integer(item.get('item'))
            _integer(item.get('count'))
        token = item.get('deleteToken')
        if (key in checked or not isinstance(token, str) or len(token) != 64
                or not token.isascii()):
            raise ValueError(STALE)
        checked[key] = item
    return character, checked


def ensure_offline(character, bridge, gm_api):
    # Do not use the UI's online cache: it intentionally treats service errors as offline.
    if any(not s.closed and character in (s.character_id, s.pending_character)
           for s in tuple(bridge.sessions)):
        raise ValueError(OFFLINE)
    status = gm_api('/api/characters/online')
    if (not isinstance(status, dict) or status.get('available') is not True
            or not isinstance(status.get('items'), list)):
        raise ValueError(UNAVAILABLE)
    for info in status['items']:
        if not isinstance(info, dict) or type(info.get('character_id')) is not int:
            raise ValueError(UNAVAILABLE)
        if info['character_id'] == character:
            raise ValueError(OFFLINE)


def delete_batch(db, kind, body, check_offline):
    """Validate every selection under one writer lock. Never partially commit."""
    character, items = validate(kind, body)
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            rows = _candidates(db, kind, character)
            for key, item in items.items():
                row = rows.get(key)
                if row is None or not hmac.compare_digest(item['deleteToken'], _signature(kind, row)):
                    raise ValueError(STALE)
                if kind == BAG and (row['item_key'], row['item_count']) != (item['item'], item['count']):
                    raise ValueError(STALE)
            check_offline(character)
            sql = ('DELETE FROM character_quests WHERE character_id=? AND quest_id=?' if kind == QUESTS
                   else 'DELETE FROM character_items WHERE character_id=? AND item_space=0 AND slot_index=?')
            for key in items:
                if db.execute(sql, (character, key)).rowcount != 1:
                    raise ValueError(STALE)
            # A login may have begun part-way through a long batch.
            check_offline(character)
    except sqlite3.IntegrityError as exc:
        raise ValueError(STALE) from exc
    except sqlite3.Error as exc:
        raise ValueError('存档暂时无法写入，整批未删除。请稍后重试。') from exc
    return {'ok': True, 'deleted': len(items)}
