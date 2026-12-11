"""Local activity schedule for the legacy Kagon weapon coupons."""
import struct
import time


EVENT_ID = 60001
GIFT_QUEST = 24000
MIN_LEVEL = 25
COUPONS = (2680504, 2680697)
GIFT_LEVEL = 5
# Indexed by the native base job. The previous, class-independent offer was
# 24000, followed by the fourteen repeatable coupon quests.
GIFTS = (
    (24000, 'swordman', 2680478),
    (24015, 'fighter', 2680479),
    (24016, 'gunner', 2680480),
    (24017, 'mage', 2680482),
    (24018, 'priest', 2680481),
    (24019, 'at gunner', 2680699),
    (24020, 'thief', 2680483),
)
# Use the existing growth weapons usable by the full base class.
WEAPONS = {
    'swordman': (2681196, 2681197, 2681198, 2681199),
    'fighter': (2681201, 2681202, 2681203, 2681204),
    'gunner': (2681206, 2681207, 2681208, 2681209, 2681210),
    'mage': (2681211, 2681212, 2681213, 2681214),
    'priest': (2681216, 2681217, 2681218, 2681219, 2681220),
    'at gunner': (2681234, 2681235, 2681236, 2681237, 2681238),
    'thief': (2681221, 2681222, 2681223),
}
EXCHANGES = {
    GIFT_QUEST + 1 + job_index * len(COUPONS) + coupon_index: (job, coupon, rewards)
    for job_index, (job, rewards) in enumerate(WEAPONS.items())
    for coupon_index, coupon in enumerate(COUPONS)
}
QUESTS = frozenset(EXCHANGES).union(quest for quest, _, _ in GIFTS)
MAX_TIMESTAMP = 253402300799
TABLE = 'dnf60_kagon_weapon_event'


def migrate_gift(db, character, job):
    """Move only this character's former one-time offer before native login."""
    if not 0 < job < len(GIFTS):
        return
    current = GIFTS[job][0]
    ids = (character, GIFT_QUEST, current)
    completed = db.execute('''SELECT quest_id FROM character_completed_quests
        WHERE character_id=? AND quest_id IN (?,?)''', ids).fetchall()
    active = db.execute('''SELECT quest_id FROM character_quests
        WHERE character_id=? AND quest_id IN (?,?)''', ids).fetchall()
    if not any(row[0] == GIFT_QUEST for row in completed + active):
        return
    # A completed quest always wins if an imported save contains both states.
    if completed:
        db.execute('INSERT OR IGNORE INTO character_completed_quests(character_id,quest_id) VALUES(?,?)',
                   (character, current))
        db.execute('DELETE FROM character_completed_quests WHERE character_id=? AND quest_id=?', ids[:2])
        db.execute('DELETE FROM character_quests WHERE character_id=? AND quest_id IN (?,?)', ids)
    else:
        db.execute('UPDATE OR IGNORE character_quests SET quest_id=? WHERE character_id=? AND quest_id=?',
                   (current, character, GIFT_QUEST))
        db.execute('DELETE FROM character_quests WHERE character_id=? AND quest_id=?', ids[:2])


def schedule(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return None
    row = db.execute(f'SELECT start_time, end_time FROM {TABLE} WHERE id=1').fetchone()
    return None if row is None else tuple(row)


def activity_row(db):
    times = schedule(db)
    if times is None:
        return None
    start, end = times
    return dict(event_type=EVENT_ID, parameter1=-1, parameter2=0, start_time=start, end_time=end)


def is_open(db, now=None):
    times = schedule(db)
    if times is None:
        return False
    start, end = times
    now = int(time.time()) if now is None else now
    return start <= now and (end == 0 or now < end)


def set_activity(db, payload):
    enabled = payload.get('enabled')
    if type(enabled) is not bool:
        raise ValueError('请选择开启或关闭卡坤武器兑换。')
    if not enabled:
        if schedule(db) is not None:
            db.execute(f'DELETE FROM {TABLE} WHERE id=1')
        return {'ok': True}
    start, end = payload.get('start', 0), payload.get('end', 0)
    if any(type(value) is not int or not 0 <= value <= MAX_TIMESTAMP for value in (start, end)):
        raise ValueError('卡坤活动时间无效。')
    if end and end <= start:
        raise ValueError('结束时间必须晚于开始时间。')
    db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE}(
        id INTEGER PRIMARY KEY CHECK (id=1),
        start_time INTEGER NOT NULL,
        end_time INTEGER NOT NULL
    )''')
    db.execute(f'''INSERT INTO {TABLE}(id, start_time, end_time) VALUES(1, ?, ?)
        ON CONFLICT(id) DO UPDATE SET start_time=excluded.start_time, end_time=excluded.end_time''',
        (start, end))
    return {'ok': True}


def quest_list(body):
    """Read the native acceptable quest IDs, allowing four bytes of padding."""
    if len(body) < 7:
        return None
    count, = struct.unpack_from('<H', body, 1)
    if len(body) != 7 + 2 * count:
        return None
    return struct.unpack_from(f'<{count}H', body, 3)


def hide_quests(body, ids, removed=QUESTS):
    visible = tuple(quest for quest in ids if quest not in removed)
    if len(visible) == len(ids):
        return body
    return body[:1] + struct.pack(f'<H{len(visible)}H', len(visible), *visible) + body[-4:]
