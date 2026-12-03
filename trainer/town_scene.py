"""Keep town stall traffic out of an active dungeon's actor namespace."""
import struct

from market_view import identity_records, filter_states

# Native private-store notifications (create, close, browse, open, updates/list).
STORE_NOTICES = frozenset(range(78, 85))


class TownSceneGuard:
    def __init__(self, settings):
        self.settings = settings
        self.reset()

    def reset(self):
        self.names = {}
        self.managed = set()

    def is_merchant(self, actor):
        if self.names.get(actor) in self.settings.town_names:
            self.managed.add(actor)
        return actor in self.managed

    def filter(self, opcode, body, in_dungeon):
        if in_dungeon and opcode in STORE_NOTICES:
            return None
        if in_dungeon and opcode == 3:
            return filter_states(body,self.is_merchant)
        if in_dungeon and opcode == 23 and len(body) >= 2 and self.is_merchant(struct.unpack_from('<H',body)[0]):
            return None
        if opcode == 2 and body[:1] == b'\0':
            parsed = identity_records(body)
            if parsed is None:
                return body
            records, end = parsed
            for actor, name, record in records:
                self.names[actor] = name
                # Actor IDs can be reused. A fresh definition supersedes the
                # old classification; a directory refresh alone does not.
                self.managed.discard(actor)
                self.is_merchant(actor)
            if in_dungeon:
                kept = [record for actor, name, record in records if not self.is_merchant(actor)]
                if not kept and records:
                    return None
                if len(kept) != len(records):
                    return b'\0' + struct.pack('<H', len(kept)) + b''.join(kept) + body[end:]
        elif opcode == 6 and len(body) >= 2:
            actor, = struct.unpack_from('<H', body)
            # Town actors and dungeon entities can have the same numeric ID.
            # Monster deaths use notification 38; party departures stay intact.
            if in_dungeon and self.is_merchant(actor):
                return None
            self.names.pop(actor, None)
            self.managed.discard(actor)
        return body
