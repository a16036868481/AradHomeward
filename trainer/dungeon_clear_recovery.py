"""Recover a missing native acknowledgement for known single-phase bosses."""
import logging
import struct


LOG = logging.getLogger('dnf60.bridge')
# Diagnostics only. These are NOT boss rooms. Never use this roster to
# schedule an acknowledgement, generate a death or unlock a gate.
TRACE_ROOMS = {
    (11, 1605), (11, 1606), (11, 1610),
    (15, 2405), (15, 2406), (15, 2416),
    (60, 11102), (60, 11103), (60, 11104), (60, 11105), (60, 11106),
    (60, 11117), (60, 11118), (61, 11202), (61, 11225),
}


class DungeonClearRecovery:
    # (Dungeon, map) -> boss. First Spine has two normal rooms and quest
    # 4329's APC room. Its other APC map (3821) is not a boss room.
    BOSSES = {(111, 13025): 61108, (25, 3818): 251, (25, 3819): 251, (25, 3820): 251}
    # Special layouts, companion-only rooms and object objectives are excluded.
    # These four additional cells also require a matching roster and a native
    # death notice for every initial monster, regardless of kill order.
    FULL_ROOMS = {
        (60, 11110): ((4, 0), 56301, [61303]*3),
        (60, 11123): ((5, 3), 61708, [61306]*2 + [61301]*2 + [61300]*3),
        (61, 11207): ((1, 2), 56302, [61320]*7),
        (61, 11219): ((0, 2), 56034, [61202]*7 + [61323]),
    }
    DELAY_SECONDS = 1.5

    def __init__(self):
        self.generation = 0
        self.reset()

    def reset(self):
        self.generation += 1
        self.dungeon = 0
        self.boss_cell = None
        self.reset_room()

    def reset_room(self):
        self.trace_map = 0
        self.trace_roster = {}
        self.remaining = set()
        self.boss_uid = 0
        self.loaded = False
        self.dead = False
        self.acknowledged = False
        self.attempted = False
        self.ticket = None

    def trace_entry(self, body):
        if len(body) < 13:
            return
        map_id = struct.unpack_from('<H', body, 8)[0]
        if (self.dungeon, map_id) not in TRACE_ROOMS:
            return
        count = body[10]
        if len(body) < 11 + count * 14 + 2:
            LOG.info('room-check map=%s incomplete roster count=%s', map_id, count)
            return
        roster = {}
        for i in range(count):
            uid, template = struct.unpack_from('<HH', body, 17 + i * 14)
            if not 0 < uid < 65535 or uid in roster:
                LOG.info('room-check map=%s ambiguous roster count=%s', map_id, count)
                return
            roster[uid] = template
        self.trace_map, self.trace_roster = map_id, roster
        LOG.info('room-check map=%s enter count=%s', map_id, count)

    def observe(self, opcode, body):
        if opcode == 28:
            self.reset()
            if len(body) >= 6:
                self.dungeon = struct.unpack_from('<H', body)[0]
                self.boss_cell = tuple(body[4:6])
            return None
        if opcode == 29:
            self.generation += 1
            self.reset_room()
            self.trace_entry(body)
            if len(body) < 13 or tuple(body[:2]) != self.boss_cell:
                return None
            key = self.dungeon, struct.unpack_from('<H', body, 8)[0]
            expected = self.BOSSES.get(key)
            layout = self.FULL_ROOMS.get(key)
            if layout is not None:
                cell, expected, others = layout
                if cell != self.boss_cell or body[10] != len(others) + 1:
                    return None
            if expected is None:
                return None
            count = body[10]
            if len(body) < 11 + count * 14 + 2:
                return None
            bosses = []
            roster = {}
            for index in range(count):
                record = struct.unpack_from('<HIHHBBBB', body, 11 + index * 14)
                uid, template = record[2:4]
                # A death packet only carries a UID. Even the single-boss
                # layouts cannot attribute it if another enemy shares the ID.
                if not 0 < uid < 65535 or uid in roster:
                    return None
                roster[uid] = template
                if record[5] == 3:
                    bosses.append((record[2], record[3]))
            if len(bosses) == 1 and bosses[0][1] == expected and 0 < bosses[0][0] < 65535:
                if layout is not None:
                    if sorted(roster.values()) != sorted(others + [expected]):
                        return None
                    self.remaining = set(roster)
                self.boss_uid = bosses[0][0]
            return None
        if self.trace_map:
            if opcode == 30:
                LOG.info('room-check map=%s loaded', self.trace_map)
            elif opcode == 38 and len(body) >= 6:
                template = self.trace_roster.pop(struct.unpack_from('<H', body)[0], None)
                if template is not None:
                    LOG.info('room-check map=%s death=%s remaining=%s',
                             self.trace_map, template, len(self.trace_roster))
        if opcode == 30:
            self.loaded = bool(self.boss_uid)
        elif opcode == 31:
            self.reset()
        elif (opcode == 127 and self.boss_uid and len(body) >= 4 and body[0] == 1
              and struct.unpack_from('<H', body, 2)[0] == self.boss_uid):
            self.acknowledged = True
            self.ticket = None
        elif opcode == 38 and self.loaded and self.boss_uid and len(body) >= 6:
            uid = struct.unpack_from('<H', body)[0]
            if self.remaining:
                if uid not in self.remaining:
                    return None
                self.remaining.remove(uid)
                if self.remaining:
                    return None
            elif uid != self.boss_uid:
                return None
            # Only the server's committed death notice is evidence. A client
            # death request, an empty health bar, and elapsed time are not.
            self.dead = True
            if not self.acknowledged and not self.attempted and self.ticket is None:
                self.ticket = (self.generation, self.boss_uid)
                return self.ticket
        return None

    def consume(self, ticket):
        if (ticket is None or ticket != self.ticket or not self.loaded or not self.dead
                or self.acknowledged or self.attempted or not self.boss_uid):
            return None
        self.attempted = True
        self.ticket = None
        return self.boss_uid
