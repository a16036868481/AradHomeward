"""Recover the final native acknowledgement for the single-phase GBL boss."""
import struct


class DungeonClearRecovery:
    DUNGEON = 111
    MAP = 13025
    BOSS = 61108
    DELAY_SECONDS = 1.5

    def __init__(self):
        self.generation = 0
        self.reset()

    def reset(self):
        self.generation += 1
        self.dungeon = 0
        self.boss_cell = None
        self.boss_uid = 0
        self.loaded = False
        self.dead = False
        self.acknowledged = False
        self.attempted = False
        self.ticket = None

    def observe(self, opcode, body):
        if opcode == 28:
            self.reset()
            if len(body) >= 6 and struct.unpack_from('<H', body)[0] == self.DUNGEON:
                self.dungeon = self.DUNGEON
                self.boss_cell = tuple(body[4:6])
            return None
        if opcode == 29:
            self.generation += 1
            self.boss_uid = 0
            self.loaded = self.dead = self.acknowledged = self.attempted = False
            self.ticket = None
            if (self.dungeon != self.DUNGEON or len(body) < 13
                    or tuple(body[:2]) != self.boss_cell
                    or struct.unpack_from('<H', body, 8)[0] != self.MAP):
                return None
            count = body[10]
            if len(body) < 11 + count * 14 + 2:
                return None
            bosses = []
            for index in range(count):
                record = struct.unpack_from('<HIHHBBBB', body, 11 + index * 14)
                if record[5] == 3:
                    bosses.append((record[2], record[3]))
            if len(bosses) == 1 and bosses[0][1] == self.BOSS and 0 < bosses[0][0] < 65535:
                self.boss_uid = bosses[0][0]
            return None
        if opcode == 30:
            self.loaded = bool(self.boss_uid)
        elif opcode == 31:
            self.reset()
        elif (opcode == 127 and self.boss_uid and len(body) >= 4 and body[0] == 1
              and struct.unpack_from('<H', body, 2)[0] == self.boss_uid):
            self.acknowledged = True
            self.ticket = None
        elif (opcode == 38 and self.loaded and self.boss_uid and len(body) >= 6
              and struct.unpack_from('<H', body)[0] == self.boss_uid):
            # Only the server's committed death notice is evidence. A client
            # death request, an empty health bar, and elapsed time are not.
            self.dead = True
            if not self.acknowledged and not self.attempted and self.ticket is None:
                self.ticket = (self.generation, self.boss_uid)
                return self.ticket
        return None

    def consume(self, ticket):
        if (ticket != self.ticket or not self.loaded or not self.dead
                or self.acknowledged or self.attempted or not self.boss_uid):
            return None
        self.attempted = True
        self.ticket = None
        return self.boss_uid
