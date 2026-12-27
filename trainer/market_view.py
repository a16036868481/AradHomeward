"""Per-installation merchant visibility; never hide ordinary players or party AI."""
from pathlib import Path
from contextlib import closing
import json
import sqlite3
import struct
import time

from market_directory import CATEGORIES, directory, stock_signature
from save_bootstrap import atomic_json


def decode_name(raw):
    for encoding in ('utf-8', 'gb18030'):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            continue
    return ''


def identity_records(body):
    """Decode kind-0 actor definitions, including native batched rosters."""
    if len(body) < 3 or body[0] != 0:
        return None
    count, = struct.unpack_from('<H', body, 1)
    if count > 4096:
        return None
    pos, records = 3, []
    try:
        for _ in range(count):
            start = pos
            actor, length = struct.unpack_from('<HI', body, pos)
            if length > 1024 or pos + 6 + length + 7 > len(body):
                return None
            name = decode_name(body[pos+6:pos+6+length])
            pos += 6 + length + 6
            equipment = body[pos]
            pos += 1 + 14 * equipment + 10
            pet_length, = struct.unpack_from('<I', body, pos)
            if pet_length > 1024:
                return None
            pos += 4 + pet_length + 12
            guild_length, = struct.unpack_from('<I', body, pos)
            if guild_length > 1024:
                return None
            pos += 4 + guild_length + 38
            if pos > len(body):
                return None
            records.append((actor, name, body[start:pos]))
    except (struct.error, IndexError):
        return None
    return records, pos


def filter_states(body, hidden):
    """Native USER_STATE is a U8 count followed by U16 actor/U8 state rows."""
    if not body or len(body) < 1 + 3 * body[0]:
        return body
    end = 1 + 3 * body[0]
    rows = [body[pos:pos+3] for pos in range(1,end,3)
            if not hidden(struct.unpack_from('<H',body,pos)[0])]
    if not rows and body[0]:
        return None
    return bytes((len(rows),)) + b''.join(rows) + body[end:]


class MarketViewSettings:
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / 'saves/merchant-view.json'
        self.visible = frozenset(CATEGORIES)
        self.roster = {}
        self.town_names = frozenset()
        self.captions = {}
        self.last_refresh = 0
        self.catalog = None

    def read(self):
        try:
            value = json.loads(self.path.read_text('utf-8'))
            self.visible = self.validate(value['categories'])
        except (OSError, ValueError, TypeError, KeyError):
            self.visible = frozenset(CATEGORIES)
        return dict(categories=sorted(self.visible))

    @staticmethod
    def validate(categories):
        if not isinstance(categories, list) or any(not isinstance(k, str) or k not in CATEGORIES for k in categories):
            raise ValueError('请选择有效的商人分类。')
        return frozenset(categories)

    def save(self, categories):
        selected = self.validate(categories)
        atomic_json(self.path, dict(schema=1, categories=sorted(selected)))
        self.visible = selected
        return dict(ok=True, categories=sorted(selected))

    def refresh(self):
        self.read()
        if time.monotonic() - self.last_refresh < 2:
            return
        self.last_refresh = time.monotonic()
        try:
            if self.catalog is None:
                self.catalog = {i['id']: i for i in json.loads((self.root/'trainer/catalog.json').read_text('utf-8'))}
            data = directory(self.root/'saves/dnf_a12.sqlite', self.root/'saves/fake_market_locations.tsv', self.catalog)
            updated = {row['name']: row for row in data['items']}
            for name, old in self.roster.items():
                if (name not in updated or stock_signature(old.get('goods', [])) !=
                        stock_signature(updated[name]['goods'])):
                    # A rebuild can keep a generated NPC name but assign a
                    # different stock page. Do not search by its old title.
                    self.captions.pop(name, None)
            self.roster = updated
            with closing(sqlite3.connect((self.root/'saves/dnf_a12.sqlite').resolve().as_uri()+'?mode=ro', uri=True, timeout=3)) as db:
                # Includes the event seller/crowd. Visibility still applies
                # only to permanent stalls; scene isolation applies to both.
                self.town_names = frozenset(row[0] for row in db.execute(
                    'SELECT c.name FROM fake_market_bots b JOIN characters c USING(character_id)'))
        except (OSError, ValueError, KeyError, sqlite3.Error):
            # An optional view preference must never terminate a game connection.
            pass


class MerchantView:
    def __init__(self, settings):
        self.settings = settings
        self.reset()

    def reset(self):
        self.actors = {}
        self.positions = {}
        self.identities = {}
        self.states = {}
        self.area = None

    def hidden(self, actor):
        row = self.actors.get(actor)
        return bool(row and not self.settings.visible.intersection(row['categories']))

    def filter(self, opcode, body):
        """Return a body plus small native notifications (opcode, body)."""
        extras = []
        if opcode == 2 and body[:1] == b'\0':
            parsed = identity_records(body)
            if parsed is None:
                return body, extras
            records, end = parsed
            kept = []
            for actor, name, record in records:
                # Cached notifications are payloads; the bridge adds their tail
                # once when restoring an actor after a visibility toggle.
                info = b'\0\1\0' + record
                previous = self.identities.get(actor)
                if previous and previous[0] != name:
                    # An actor ID can be reused without a REMOVE_USER between
                    # adjacent definitions. Do not revive the previous store.
                    self.actors.pop(actor, None)
                    self.positions.pop(actor, None)
                    self.states.pop(actor, None)
                self.identities[actor] = (name, info)
                merchant = self.settings.roster.get(name)
                if merchant:
                    prior = self.actors.get(actor, {})
                    row = dict(prior, name=name, categories=merchant['categories'], info=info)
                    if actor in self.positions:
                        row['area'], row['position'] = self.positions[actor]
                    if actor in self.states:
                        row['state'] = self.states[actor]
                    self.actors[actor] = row
                    if self.hidden(actor):
                        row['removed'] = True
                        continue
                else:
                    # A new definition supersedes an old NPC with this ID.
                    # Never apply its visibility preference to a real player.
                    self.actors.pop(actor, None)
                kept.append(record)
            if not kept and records:
                return None, extras
            if len(kept) != len(records):
                body = b'\0' + struct.pack('<H', len(kept)) + b''.join(kept) + body[end:]
        elif opcode == 24 and len(body) >= 4:
            count, = struct.unpack_from('<H', body, 2)
            end = 4 + count * 8
            if end > len(body):
                return body, extras
            self.area = body[:2]
            kept = []
            for offset in range(4, end, 8):
                record = body[offset:offset+8]
                actor, = struct.unpack_from('<H', record)
                self.positions[actor] = (self.area, record)
                if actor in self.actors:
                    self.actors[actor]['position'] = record
                    self.actors[actor]['area'] = self.area
                if not self.hidden(actor):
                    kept.append(record)
            body = body[:2] + struct.pack('<H', len(kept)) + b''.join(kept) + body[end:]
        elif opcode == 84 and body:
            records = []
            pos = 1
            try:
                for _ in range(body[0]):
                    actor, length = struct.unpack_from('<HI', body, pos)
                    end = pos + 13 + length
                    if length > 1024 or end > len(body):
                        return body, []
                    records.append((actor, body[pos:end], decode_name(body[pos+6:pos+6+length])))
                    pos = end
            except struct.error:
                return body, []
            kept = []
            for actor, record, title in records:
                row = self.actors.get(actor)
                if row:
                    row['store'] = record
                    self.settings.captions[row['name']] = title
                    if self.hidden(actor) and not row.get('removed'):
                        extras.append((6, struct.pack('<H', actor)))
                        row['removed'] = True
                if not self.hidden(actor):
                    kept.append(record)
            body = bytes((len(kept),)) + b''.join(kept) + body[pos:]
        elif opcode == 6 and len(body) >= 2:
            actor = struct.unpack_from('<H', body)[0]
            self.actors.pop(actor, None)
            self.positions.pop(actor, None)
            self.identities.pop(actor, None)
            self.states.pop(actor, None)
        elif opcode == 3:
            end = 1 + 3 * body[0] if body else 1
            if body and len(body) >= end:
                for pos in range(1,end,3):
                    actor, = struct.unpack_from('<H',body,pos)
                    self.states[actor] = body[pos:pos+3]
                    if actor in self.actors:
                        self.actors[actor]['state'] = body[pos:pos+3]
            return filter_states(body,self.hidden), extras
        elif opcode == 23 and len(body) >= 2:
            actor, = struct.unpack_from('<H',body)
            if len(body) >= 10:
                area, position = body[2:4], body[:2] + body[4:9] + b'\0'
                self.positions[actor] = area, position
                if actor in self.actors:
                    self.actors[actor]['area'], self.actors[actor]['position'] = area, position
            if self.hidden(actor):
                return None, extras
        elif opcode in (81, 82, 83) and len(body) >= 2:
            if self.hidden(struct.unpack_from('<H', body)[0]):
                return None, extras
        return body, extras

    def sync(self):
        packets = []
        # The native service can publish area positions before definitions;
        # the optional directory can also refresh just after entering town.
        for actor, (name, info) in self.identities.items():
            merchant = self.settings.roster.get(name)
            if merchant and actor not in self.actors:
                row = dict(name=name, categories=merchant['categories'], info=info)
                if actor in self.positions:
                    row['area'], row['position'] = self.positions[actor]
                if actor in self.states:
                    row['state'] = self.states[actor]
                self.actors[actor] = row
            elif merchant:
                self.actors[actor]['categories'] = merchant['categories']
        for actor, row in self.actors.items():
            hidden = self.hidden(actor)
            if hidden and not row.get('removed'):
                packets.append((6, struct.pack('<H', actor)))
                row['removed'] = True
            elif not hidden and row.get('removed') and row.get('info') and row.get('area') == self.area:
                packets.append((2, row['info']))
                if row.get('state'):
                    packets.append((3, b'\1' + row['state']))
                if row.get('position'):
                    # Mirror TownPresence::Enter's individual USER_AREA notice.
                    # A full AREA_USERS snapshot belongs to an area load.
                    pos = row['position']
                    packets.append((23, pos[:2] + self.area + pos[2:7] + b'\3'))
                if row.get('store'):
                    packets.append((84, b'\1' + row['store']))
                row['removed'] = False
        return packets
