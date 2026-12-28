# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
"""Loopback-only ACT12 protocol bridge for native online GM commands.

Only the installed local server is accepted. No process memory access, external
endpoints, game binary patches, authentication bypass, or password logging.
"""
import asyncio, ctypes, ctypes.wintypes as wt, logging, socket, sqlite3, struct, time, zlib
from pathlib import Path
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from assets import GAME, u32
import account_vault as vault
import kagon_event
from item_unlock import RELEASED_AT
from pet_evolution import EVOLUTIONS
from relay_config import relay_tcp_port
from input_scene import InputScene
from runtime_compat import timeout, to_thread
from town_access import STARTER_TOWN, restore_saved_town, town_access
from save_paths import database_path, save_directory
from market_view import MarketViewSettings, MerchantView
from market_pricing import auction_unit_price
from town_scene import TownSceneGuard
from dungeon_permissions import visible_permissions
from dungeon_clear_recovery import DungeonClearRecovery
from companion_doors import PEER_ADDRESSES, companion_door_roles
from tower_exit import EXIT_ACTION, TOWER_LOAD, TowerExit

DB = database_path(GAME.parent)
MARKET_SETTINGS = MarketViewSettings(GAME.parent)
KEY = b'7:;:78675;51;385'
ENC = bytes((((v ^ 0xb5)<<2)|((v ^ 0xb5)>>6))&255 for v in range(256))
DEC = bytes((((v<<6)|(v>>2))&255)^0xb5 for v in range(256))
LOG = logging.getLogger('dnf60.bridge')
REPLY_TIMEOUT_SECONDS = 8
# A local death report can race a room change and never be acknowledged.
DEATH_REPORT_GRACE_SECONDS = 2.0
DISCONNECTED = (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError)
LOGIN = 1
SELECT_CHARACTER = 4
RETURN_SELECT_CHARACTER = 7
FINISH_LOADING_NOTICE = 30
CHANGE_CHARAC_LIVE = 32
ACCEPT_QUEST = 33
SET_QUEST_TRIGGER = 35
FINISH_QUEST = 36
DIE_CHARACTER = 43
MOVE_MAP = 48
ACCEPTABLE_QUEST_LIST = 21
CHANNEL_HEARTBEAT = 297
KAGON_QUEST_COMMANDS = {ACCEPT_QUEST, SET_QUEST_TRIGGER, FINISH_QUEST}
PET_EVOLUTION_REWARD = 10
CHARACTER_INFO = 2
DUNGEON_PERMISSIONS = 5
DUNGEON_PICKUP = 39
CREATURE_EXPERIENCE = 102
CREATURE_ITEM_LIST = 105
ITEM_LIST = 13
UPDATE_ITEM_LIST = 14
MOVE_ITEMSPACE = 19
SORT_ITEM = 20
MAIL_EXTRACT_ITEM = 98
MAIL_OPEN = 99
MAIL_CHANGE_STATE = 144
MAIL_CLAIM_ALL = 0xf815
MAIL_MARKER = b'AHMail1'
MAIL_IDLE, MAIL_DONE, MAIL_EMPTY, MAIL_PARTIAL = range(4)
AUCTION_ASK_AVERAGE_PRICE = 192
INVENTORY_COMMANDS = {MOVE_ITEMSPACE, SORT_ITEM, MAIL_EXTRACT_ITEM, MAIL_CHANGE_STATE}
ITEM_LOCK_LIST = 270
REQUEST_ITEM_UNLOCK = 287
ITEM_LOCK_ACTIONS = {286, REQUEST_ITEM_UNLOCK, 288}
VAULT_VIEW = 0xf810
VAULT_TRANSFER = 0xf811
VAULT_MOVES = {0xf813: MOVE_ITEMSPACE, 0xf814: SORT_ITEM, 0xf823: MOVE_ITEMSPACE, 0xf824: SORT_ITEM}
VAULT_MARKER = b'\xf1AradVault\x05\x9e'
# Native notifications for dungeon info and map start, including tower and altar.
DUNGEON_LOAD_NOTICES = {28, 29, 225, 226} | TOWER_LOAD
# The native server uses this failure reply when a room transfer is unavailable.
MOVE_MAP_DENIED = struct.pack('<BHI', 1, MOVE_MAP, 9) + b'\0\x13'.translate(ENC)

def aes(data, encrypt=False):
    c = Cipher(algorithms.AES(KEY),modes.ECB())
    op = c.encryptor() if encrypt else c.decryptor()
    return op.update(data)+op.finalize()

def command(id,body,sequence):
    body = body + b'\0'*(-len(body)%16)
    body = aes(body,True) if body else b''
    return struct.pack('<BHI I H',1,id,13+len(body),0,sequence) + body

def notification(id,body):
    body = (body + b'\0'*4).translate(ENC)
    return struct.pack('<BHI',0,id,7+len(body)) + body


def reply(opcode, body):
    return struct.pack('<BHI', 1, opcode, 7 + len(body)) + body.translate(ENC)


def skip_uncontested_pickup_roll(body, actor):
    # Item notices have 13 data bytes followed by the native eight-byte tail.
    # Gold uses a separate, longer format with per-member currency amounts.
    if len(body) != 21 or not 0 < actor < 65535:
        return body
    _, picker, dice, winner, slot, flags = struct.unpack_from('<HH4sHHB', body)
    if (picker == winner == actor and slot != 65535 and flags == 0
            and dice.count(b'\0') == 3 and max(dice) < 100):
        # The server already awarded the item. An uncontested roll only
        # makes the receiving client wait through the dice animation.
        return body[:4] + bytes(4) + body[8:]
    return body


def inventory_body(space, rows, capacity=8):
    out = bytearray((space,))
    if space == vault.CARGO:
        out += struct.pack('<H', capacity)
    out += struct.pack('<H', len(rows))
    for row in rows:
        quality = row.get('quality_seed', -1)
        additional = row.get('creature_uid', 0) or (quality if quality >= 0 else row['item_count'])
        if space == 1:
            expires = row.get('expires_at', 0)
            additional = max(1, min(2147483647, expires - int(time.time()))) if expires else 0
        out += struct.pack('<HIIBHBIBH', row['slot_index'], row['item_key'], additional, row.get('item_attr', 0),
                           row.get('durability', 0), row.get('sealed', 0), row.get('enchant_card', 0),
                           row.get('enhance_type', 0), row.get('enhance_value', 0))
        if space == 1:
            out += struct.pack('<I', 30) + row.get('avatar_sockets', b'\0' * 30)
    return bytes(out)


def creature_list_body(rows):
    body = bytearray((len(rows),))
    for row in rows:
        try:
            name = row['name'].encode('gbk')
        except UnicodeEncodeError:
            name = b''
        if len(name) >= 30:
            name = b''
        body += struct.pack('<IBIBI', row['creature_uid'], int(row['stomach']),
                            row['experience'], row['level'], len(name))
        body += name + bytes((row['no_charge'],))
    return bytes(body)

class DbConnection(sqlite3.Connection):
    def __exit__(self,*args):
        try: return super().__exit__(*args)
        finally: self.close()

def connect_db(timeout=8):
    db = sqlite3.connect(DB.as_uri()+'?mode=rw', uri=True, timeout=timeout, factory=DbConnection)
    db.row_factory = sqlite3.Row
    return db

def installed_server_endpoints(include_udp=True):
    """Return the exact installed game server's loopback TCP and UDP ports."""
    ip = ctypes.WinDLL('iphlpapi'); kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    size = wt.DWORD(0)
    ip.GetExtendedTcpTable(None,ctypes.byref(size),False,2,3,0)
    buf = ctypes.create_string_buffer(size.value)
    if ip.GetExtendedTcpTable(buf,ctypes.byref(size),False,2,3,0): return set(), set()
    # .raw copies an entire table on each access. Read the counted rows in place.
    count = u32(buf)
    rows = [struct.unpack_from('<6I', buf, 4+i*24) for i in range(count)]
    row = next((r for r in rows if socket.ntohs(r[2]&65535)==7001 and socket.inet_ntoa(struct.pack('<I',r[1]))=='127.0.0.1'),None)
    if not row: return set(), set()
    pid = row[5]
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.OpenProcess.argtypes = [wt.DWORD,wt.BOOL,wt.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE,wt.DWORD,wt.LPWSTR,ctypes.POINTER(wt.DWORD)]
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    handle = kernel.OpenProcess(0x1000,False,pid)
    if not handle: return set(), set()
    try:
        path=ctypes.create_unicode_buffer(32768); n=wt.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(handle,0,path,ctypes.byref(n)): return set(), set()
        if Path(path.value).resolve() != (GAME/'ACT12_Server'/'a12_server.exe').resolve(): return set(), set()
    finally: kernel.CloseHandle(handle)
    loopback = struct.unpack('<I', socket.inet_aton('127.0.0.1'))[0]
    tcp = {socket.ntohs(r[2] & 65535) for r in rows if r[5] == pid and r[1] == loopback}
    if not include_udp:
        return tcp, set()
    size = wt.DWORD(0)
    ip.GetExtendedUdpTable(None, ctypes.byref(size), False, 2, 1, 0)
    udp = set()
    if size.value:
        table = ctypes.create_string_buffer(size.value)
        if not ip.GetExtendedUdpTable(table, ctypes.byref(size), False, 2, 1, 0):
            for i in range(u32(table)):
                address, port, owner = struct.unpack_from('<3I', table, 4 + i * 12)
                if owner == pid and address == loopback:
                    udp.add(socket.ntohs(port & 65535))
    return tcp, udp


def local_server_ports():
    """Online editor endpoints exclude the native relay."""
    tcp, _ = installed_server_endpoints(include_udp=False)
    return tcp - {relay_tcp_port(save_directory(GAME.parent))}


def party_db():
    # A party lookup should not block a room load for the normal
    # eight-second write timeout. Never guess a player is a companion.
    return connect_db(timeout=0.20)


def database_busy(error):
    code = getattr(error, 'sqlite_errorcode', 0) or 0
    return (code & 255 in (5, 6) or str(error) in ('database is locked', 'database table is locked'))


def resolved_party_roles(body, actor, account):
    # One short retry off the reader thread when a simultaneous save held
    # SQLite. Never reuse an old party mask, even when the actors look alike.
    try:
        return companion_door_roles(body, actor, account, party_db)
    except sqlite3.OperationalError as error:
        if not database_busy(error):
            raise
        time.sleep(0.025)
        return companion_door_roles(body, actor, account, party_db)


def own_town_notice(body, actor):
    if not 0 < actor < 65535 or not body or not body[0]:
        return False
    end = 1 + 3 * body[0]
    if len(body) not in (end, end + 4):
        return False
    # USER_STATE may contain the whole party. Use only our own final state.
    for offset in range(end - 3, 0, -3):
        if struct.unpack_from('<H', body, offset)[0] == actor:
            return body[offset + 2] in (0, 5)
    return False


def saved_permissions(account_id, character_id, body):
    with connect_db(timeout=0.08) as db:
        account = db.execute('SELECT gm_enabled FROM accounts WHERE account_id=?', (account_id,)).fetchone()
        gm_enabled = bool(account and account[0])
        earned = {}
        if account and not gm_enabled and character_id:
            earned = dict(db.execute('''SELECT p.dungeon_id, p.difficulty FROM character_dungeon_permissions p
                JOIN characters c USING (character_id) WHERE c.account_id=? AND c.character_id=?''',
                (account_id, character_id)))
    return visible_permissions(body, gm_enabled, earned)


def unclaimed_mail(account_id, character_id):
    # Snapshot all pages once. New arrivals wait for the next explicit click.
    with connect_db(timeout=0.3) as db:
        return [row[0] for row in db.execute('''
            SELECT m.id FROM character_mail m JOIN characters c USING(character_id)
            WHERE c.account_id=? AND c.character_id=? AND m.deleted=0 AND m.kept=0
              AND m.claimed=0 AND (m.gold>0 OR (m.item>0 AND m.count>0))
              AND (m.expires_at=0 OR m.expires_at>?) AND m.id BETWEEN 1 AND 4294967295
            ORDER BY m.id''', (account_id, character_id, int(time.time())))]


async def forward_until_closed(client_to_server, server_to_client):
    tasks = [asyncio.create_task(client_to_server), asyncio.create_task(server_to_client)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        # Retrieve both results, including a second reset during cancellation.
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    for outcome in outcomes:
        if isinstance(outcome, Exception) and not isinstance(outcome, DISCONNECTED):
            raise outcome


class Session:
    # Includes LAN guest tunnels, which do not belong to the online editor.
    _channel_sessions = set()

    def __init__(self,bridge,reader,writer,port,scene_changed=None):
        self.bridge,self.reader,self.writer,self.port=bridge,reader,writer,port
        self.server_reader=self.server_writer=None
        self.lock=asyncio.Lock(); self.operation_lock=asyncio.Lock()
        self.client_write_lock = asyncio.Lock()
        self.seq=0; self.account_id=0; self.character_id=0; self.pending_character=0; self.actor_id=0
        self.injecting = False
        self.pending_mail = {}
        self.manual_mail = {}
        self.market_task = None
        self.pending={}; self.closed=False; self.in_dungeon=False
        self.death_state = None
        self.death_report_until = 0.0
        self.kagon_quest_list = None
        self.kagon_open_at_list = False
        self.clear_recovery = DungeonClearRecovery()
        self.clear_recovery_task = None
        self.tower_exit = TowerExit()
        self.tower_send_task = None
        self.pet_refresh = b''
        self.shared_vault = False
        self.vault_serial = 0
        self.vault_epoch = 0
        self.vault_refresh_task = None
        self.vault_releases = set()
        self.native_item_commands = []
        self.item_commands_done = asyncio.Event()
        self.item_commands_done.set()
        self.mail_task = None
        self.mail_remaining = 0
        self.scene_changed = scene_changed or (InputScene(GAME.parent).set if bridge else None)
        self.market_view = MerchantView(bridge.market_view) if bridge and hasattr(bridge, 'market_view') else None
        # LAN guests also pass through Session(None) on the room host.
        self.town_guard = TownSceneGuard(MARKET_SETTINGS)

    def publish_scene(self):
        if self.scene_changed:
            self.scene_changed(('dungeon' if self.in_dungeon else 'town') if self.character_id else '')

    async def run(self):
        try:
            if self.port not in await to_thread(local_server_ports): raise RuntimeError('local server unavailable')
            self.server_reader,self.server_writer=await asyncio.open_connection('127.0.0.1',self.port)
            if self.port==7001:
                await self.entrance()
            else:
                self.bridge.sessions.add(self)
                await self.relay_channel(self.server_reader, self.server_writer)
        except DISCONNECTED: pass
        except Exception as e: LOG.warning('connection port=%s: %s',self.port,e)
        finally:
            self.bridge.sessions.discard(self)
            self.close_commands()
            writers = [writer for writer in (self.writer, self.server_writer) if writer is not None]
            for writer in writers:
                writer.close()
            try:
                await asyncio.wait_for(asyncio.gather(*(writer.wait_closed() for writer in writers),
                                                      return_exceptions=True), timeout=1)
            except asyncio.TimeoutError:
                pass

    async def entrance(self, address='127.0.0.2'):
        channel_address = address.encode('ascii').ljust(16, b'\0')
        async def c2s():
            while data:=await self.reader.read(65536):
                self.server_writer.write(data); await self.server_writer.drain()
        async def s2c():
            entrance_key=None
            while True:
                header=await self.server_reader.readexactly(6)
                length=u32(header,2)
                if not 6<=length<=4*1024*1024: raise ValueError('entrance length')
                body=await self.server_reader.readexactly(length-6)
                # Entrance tables have an independent exchanged AES key and are
                # compressed after encryption; channel commands use another key.
                if header[1]==12 and len(body)>=41:
                    entrance_key=body[9:25]
                elif header[1] in (3,18) and entrance_key:
                    encrypted=zlib.decompress(body[5:])
                    cipher=Cipher(algorithms.AES(entrance_key),modes.ECB())
                    op=cipher.decryptor();plain=op.update(encrypted)+op.finalize()
                    rewritten=plain.replace(b'127.0.0.1'+b'\0'*7,channel_address)
                    op=cipher.encryptor();encrypted=op.update(rewritten)+op.finalize()
                    body=body[:5]+zlib.compress(encrypted,9)
                    header=header[:2]+struct.pack('<I',6+len(body))
                self.writer.write(header+body); await self.writer.drain()
        await forward_until_closed(c2s(), s2c())

    async def relay_channel(self, reader, writer):
        self.server_reader, self.server_writer = reader, writer
        self._channel_sessions.add(self)
        try:
            await forward_until_closed(self.from_client(), self.from_server())
        finally:
            self._channel_sessions.discard(self)
            self.close_commands()
            if self.in_dungeon and self.character_id and self.server_disconnected():
                LOG.warning('native game channel disconnected in dungeon port=%s character=%s mode=%s',
                            self.port, self.character_id, 'local' if self.bridge else 'lan')
            if self.scene_changed:
                self.scene_changed('')

    def close_commands(self):
        if self.market_task is not None:
            self.market_task.cancel()
            self.market_task = None
        self.closed = True
        self.reset_mail()
        self.reset_clear_recovery()
        self.reset_tower()
        for future in self.pending.values():
            if not future.done():
                future.set_exception(ConnectionError('游戏连接已断开'))
        self.pending.clear()
        self.pending_mail.clear()

    def reset_clear_recovery(self):
        self.clear_recovery.reset()
        if self.clear_recovery_task is not None:
            self.clear_recovery_task.cancel()
            self.clear_recovery_task = None

    async def recover_boss_clear(self, ticket):
        try:
            await asyncio.sleep(DungeonClearRecovery.DELAY_SECONDS)
            async with self.lock:
                if (self.closed or not self.in_dungeon or not self.account_id
                        or not self.character_id or not 0 < self.actor_id < 65535
                        or self.server_writer is None):
                    return
                boss_uid = self.clear_recovery.consume(ticket)
                if boss_uid is None:
                    return
                # Send the ordinary boss-check command, retaining native
                # actor, room, boss and once-only settlement validation.
                self.injecting = True
                self.server_writer.write(command(127, struct.pack('<HHI', self.actor_id, boss_uid, 0), self.seq))
                self.seq = (self.seq + 1) & 65535
                async with timeout(REPLY_TIMEOUT_SECONDS):
                    await self.server_writer.drain()
                LOG.info('sent missing boss check dungeon=%s character=%s boss=%s',
                         self.clear_recovery.dungeon, self.character_id, boss_uid)
        except asyncio.CancelledError:
            pass
        except (asyncio.TimeoutError, OSError):
            LOG.info('boss acknowledgement stopped after timeout or disconnect character=%s', self.character_id)
        finally:
            if self.clear_recovery_task is asyncio.current_task():
                self.clear_recovery_task = None

    def cancel_tower_send(self):
        if self.tower_send_task is not None:
            self.tower_send_task.cancel()
            self.tower_send_task = None

    def reset_tower(self, active=False):
        self.cancel_tower_send()
        self.tower_exit.reset(active)

    async def send_tower_selection(self, generation, actions):
        try:
            async with self.lock:
                if (self.closed or not self.in_dungeon or generation != self.tower_exit.generation
                        or not self.tower_exit.ready or not self.server_writer
                        or self.tower_exit.deadline is None or time.monotonic() >= self.tower_exit.deadline):
                    return
                for action in actions:
                    self.server_writer.write(command(EXIT_ACTION, action, self.seq))
                    self.seq = (self.seq + 1) & 65535
                async with timeout(REPLY_TIMEOUT_SECONDS):
                    await self.server_writer.drain()
        except (asyncio.TimeoutError, OSError):
            LOG.info('tower exit stopped after timeout or disconnect character=%s', self.character_id)
        finally:
            if self.tower_send_task is asyncio.current_task():
                self.tower_send_task = None

    def server_disconnected(self):
        reader = self.server_reader
        return reader is not None and (reader.at_eof() or reader.exception() is not None)

    async def send_to_client(self, packet, *, role=None, warehouse=None):
        async with self.client_write_lock:
            if warehouse is not None and (self.closed or warehouse != self.vault_context()):
                return
            if role is not None and (self.closed or role is not self.item_commands_done):
                raise ConnectionError('角色已切换或游戏连接已断开')
            self.writer.write(packet)
            await self.writer.drain()

    def schedule_market_sync(self):
        if (self.market_task is None and not self.closed and self.character_id
                and not self.in_dungeon and self.market_view and not self.client_write_lock.locked()):
            self.market_task = asyncio.create_task(self.send_market_sync(self.item_commands_done))

    async def send_market_sync(self, role):
        try:
            async with self.client_write_lock:
                # Never queue a cached town snapshot across a scene change.
                if self.closed or self.in_dungeon or role is not self.item_commands_done:
                    return
                updates = self.market_view.sync()
                if updates:
                    self.writer.write(b''.join(notification(kind, body) for kind, body in updates))
                    async with timeout(REPLY_TIMEOUT_SECONDS):
                        await self.writer.drain()
        except (OSError, asyncio.TimeoutError):
            LOG.debug('delayed town view character=%s', self.character_id)
        except (ValueError, KeyError, TypeError, struct.error):
            LOG.exception('invalid optional town update')
        finally:
            if self.market_task is asyncio.current_task():
                self.market_task = None

    def kagon_is_open(self):
        if not self.account_id or not self.character_id:
            return False
        try:
            with connect_db(timeout=0.05) as db:
                return kagon_event.is_open(db)
        except sqlite3.OperationalError as error:
            LOG.debug('Kagon schedule unavailable: %s', error)
            return None
        except sqlite3.Error:
            LOG.exception('could not read Kagon exchange schedule')
            return None

    async def kagon_list_view(self, body):
        ids = kagon_event.quest_list(body)
        self.kagon_quest_list = None
        if ids is None or not kagon_event.QUESTS.intersection(ids):
            return body
        self.kagon_quest_list = body
        self.kagon_open_at_list = bool(await to_thread(self.kagon_is_open))
        return body if self.kagon_open_at_list else kagon_event.hide_quests(body, ids)

    def refresh_kagon_list(self, open_now):
        body = self.kagon_quest_list
        if body is None:
            return b''
        if open_now is None or open_now == self.kagon_open_at_list:
            return b''
        self.kagon_open_at_list = open_now
        if not open_now:
            body = kagon_event.hide_quests(body, kagon_event.quest_list(body))
        return struct.pack('<BHI', 0, ACCEPTABLE_QUEST_LIST, 7 + len(body)) + body.translate(ENC)

    async def auction_quote(self, encrypted):
        if not self.character_id or self.in_dungeon or len(encrypted) != 16:
            return False
        body = aes(encrypted)
        item, grade = struct.unpack_from('<IB', body)
        if not item or grade > 31 or any(body[5:]):
            return False
        try:
            price = await to_thread(auction_unit_price, DB, item, grade, int(time.time()))
        except sqlite3.Error:
            # Native quotes remain available during initial market setup.
            return False
        if price is None:
            return False
        await self.send_to_client(reply(AUCTION_ASK_AVERAGE_PRICE, struct.pack('<BI', 1, price)))
        self.injecting = True
        return True

    def reset_mail(self):
        self.cancel_vault_refresh()
        # A lost inventory response in the old character must not block the
        # next character's warehouse and mailbox. Wake old waiters to abort.
        for opcode in tuple(self.pending_mail):
            future = self.pending.pop(opcode, None)
            if future is not None and not future.done():
                future.set_exception(ConnectionError('角色已切换或游戏连接已断开'))
        self.pending_mail.clear()
        self.manual_mail.clear()
        self.native_item_commands.clear()
        self.item_commands_done.set()
        self.item_commands_done = asyncio.Event()
        self.item_commands_done.set()
        if self.mail_task is not None:
            self.mail_task.cancel()
            self.mail_task = None
        self.mail_remaining = 0

    def mail_notice(self, state):
        # Retain the native count at the start of MAILBOX_UNLOADED. Only the
        # matching client extension uses the capability and the status byte.
        return notification(MAIL_OPEN, struct.pack('<H', self.mail_remaining)
                            + MAIL_MARKER + struct.pack('<IB', self.character_id, state))

    async def collect_mail(self, character):
        state = MAIL_EMPTY
        try:
            async with self.operation_lock:
                ids = await to_thread(unclaimed_mail, self.account_id, character)
                for mail in ids:
                    async with self.lock:
                        await asyncio.wait_for(self.item_commands_done.wait(), REPLY_TIMEOUT_SECONDS)
                        if self.closed or self.character_id != character or self.in_dungeon:
                            state = MAIL_PARTIAL
                            break
                        key = struct.pack('<I', mail)
                        try:
                            claim = await self.inject(MAIL_EXTRACT_ITEM, key)
                        except RuntimeError:
                            state = MAIL_PARTIAL
                            continue
                        if claim[:5] != b'\1' + key or self.character_id != character or self.in_dungeon:
                            state = MAIL_PARTIAL
                            break
                        # The native transaction has already delivered this exact
                        # attachment. Only now may its letter be removed.
                        change = key + b'\0\0'
                        try:
                            deleted = await self.inject(MAIL_CHANGE_STATE, change)
                        except RuntimeError:
                            await self.send_to_client(reply(MAIL_EXTRACT_ITEM, claim))
                            state = MAIL_PARTIAL
                            continue
                        if deleted[:7] != b'\1' + change:
                            state = MAIL_PARTIAL
                            break
                        await self.send_to_client(reply(MAIL_CHANGE_STATE, deleted))
                        if state != MAIL_PARTIAL:
                            state = MAIL_DONE
                    # Let ordinary client traffic through between attachments.
                    await asyncio.sleep(0)
        except (asyncio.TimeoutError, sqlite3.Error, OSError) as error:
            LOG.warning('mail collection stopped character=%s: %s', character, error)
            state = MAIL_PARTIAL
        finally:
            if self.mail_task is asyncio.current_task():
                self.mail_task = None
                if not self.closed and self.character_id == character:
                    try:
                        await self.send_to_client(self.mail_notice(state))
                    except OSError:
                        pass

    async def from_client(self):
        while True:
            h=await self.reader.readexactly(13); length=u32(h,3)
            if not 13<=length<=4*1024*1024: raise ValueError('command length')
            frame_type, id = struct.unpack_from('<BH', h)
            # The reader can be suspended midway through a packet as well as
            # behind a GM operation. Scope these requests to their original scene.
            tower = self.tower_exit.generation if frame_type == 1 and id == EXIT_ACTION else None
            scene = self.clear_recovery.generation if frame_type == 1 and id in (MOVE_MAP, DIE_CHARACTER) else None
            encrypted=await self.reader.readexactly(length-13)
            if tower is not None and tower != self.tower_exit.generation:
                continue
            if frame_type == 1 and id == MAIL_CLAIM_ALL:
                if (self.account_id and self.character_id and self.mail_task is None
                        and encrypted == MAIL_MARKER + struct.pack('<I', self.character_id)):
                    if self.in_dungeon:
                        await self.send_to_client(self.mail_notice(MAIL_PARTIAL))
                    else:
                        self.mail_task = asyncio.create_task(self.collect_mail(self.character_id))
                continue
            if frame_type == 1 and id == AUCTION_ASK_AVERAGE_PRICE and await self.auction_quote(encrypted):
                continue
            if frame_type == 1 and id == EXIT_ACTION and len(encrypted) == 16:
                if self.tower_exit.waiting:
                    body = aes(encrypted)
                    if not any(body[2:]) and self.tower_exit.defer(body[:2]):
                        self.injecting = True
                        continue
                    # defer() may expire a lost readiness notice synchronously.
                    # The current click must then pass through normally.
                    tower = self.tower_exit.generation
                if self.tower_send_task is not None and aes(encrypted)[0] == 1:
                    self.cancel_tower_send()
            if frame_type == 1 and id in KAGON_QUEST_COMMANDS and len(encrypted) >= 16 and len(encrypted) % 16 == 0:
                operation, quest = struct.unpack_from('<HH', aes(encrypted[:16]))
                if operation == id and quest in kagon_event.QUESTS:
                    enabled = await to_thread(self.kagon_is_open)
                    if self.in_dungeon or not enabled:
                        await self.send_to_client(reply(id, b'\0\x12') + self.refresh_kagon_list(enabled))
                        continue
            if frame_type == 1 and id == MOVE_MAP:
                if self.death_state == 'reported' and time.monotonic() >= self.death_report_until:
                    # Return authority to the native handler when it never
                    # confirmed this report. A confirmed death still blocks.
                    self.death_state = None
                if self.death_state is not None or scene != self.clear_recovery.generation:
                    await self.send_to_client(MOVE_MAP_DENIED)
                    continue
            if frame_type == 1 and id == VAULT_VIEW:
                await self.select_vault(encrypted)
                continue
            if frame_type == 1 and id == VAULT_TRANSFER:
                if len(encrypted) == 19 and encrypted.startswith(VAULT_MARKER):
                    source, slot, item = struct.unpack_from('<BHI', encrypted, len(VAULT_MARKER))
                    if source in vault.BAGS or source == vault.CARGO:
                        target = 0 if source == vault.CARGO else vault.CARGO
                        body = struct.pack('<BHIIBHI', source, slot, item, 0, target, 65535, 0)
                        await self.handle_vault_command(MOVE_ITEMSPACE, body, False, all_items=True)
                continue
            if frame_type == 1 and (id in VAULT_MOVES or self.shared_vault and id in (MOVE_ITEMSPACE, SORT_ITEM)):
                native = VAULT_MOVES.get(id, id)
                body = aes(encrypted) if len(encrypted) in (16, 32) else b''
                if not body or (native == MOVE_ITEMSPACE and len(body) < 22):
                    await self.send_to_client(reply(native, b'\0\x15\2\2'))
                    continue
                touches_cargo = (body[0] == vault.CARGO or native == MOVE_ITEMSPACE and body[11] == vault.CARGO)
                if touches_cargo:
                    await self.handle_vault_command(native, body, id in (0xf823, 0xf824))
                    continue
                id = native
                h = h[:1] + struct.pack('<H', id) + h[3:]
            if frame_type == 1 and self.shared_vault and id in ITEM_LOCK_ACTIONS:
                body = aes(encrypted) if len(encrypted) == 16 else b''
                if not body or body[0] == vault.CARGO:
                    context = self.vault_context()
                    packet = await self.shared_lock_reply(id, body, context)
                    await self.send_to_client(packet, warehouse=context)
                    continue
            async with self.lock:
                # A helper may have held the socket while the server reported
                # a death or advanced to another room. Never replay an old door.
                stale = ((tower is not None and tower != self.tower_exit.generation)
                         or (scene is not None and scene != self.clear_recovery.generation))
                if not stale and not (scene is not None and id == MOVE_MAP and self.death_state is not None):
                    await self.forward_native(frame_type, id, h, encrypted)
                    continue
            if id == MOVE_MAP:
                await self.send_to_client(MOVE_MAP_DENIED)

    async def forward_native(self, frame_type, id, h, encrypted):
        sequence = struct.unpack_from('<H', h, 11)[0]
        if self.bridge or self.injecting:
            sequence = self.seq
            h = h[:11] + struct.pack('<H', sequence)
        self.seq = (sequence + 1) & 65535
        packet = h + encrypted
        if frame_type == 1 and id == SELECT_CHARACTER and len(encrypted) == 16:
            body = aes(encrypted)
            if body[0] < 16 and not any(body[1:]):
                await self.prepare_character_selection(body[0])
        elif (frame_type == 1 and id == DIE_CHARACTER and self.in_dungeon
              and self.death_state is None and len(encrypted) == 16
              and not any(aes(encrypted)[4:])):
            # A door request can already be queued before the death notice returns.
            self.death_state = 'reported'
            self.death_report_until = time.monotonic() + DEATH_REPORT_GRACE_SECONDS
        elif frame_type == 1 and id == FINISH_QUEST and encrypted and len(encrypted) % 16 == 0:
            body = aes(encrypted)
            if len(body) >= 8:
                operation, quest, choice, count = struct.unpack_from('<4H', body)
                if operation == FINISH_QUEST and quest in EVOLUTIONS and count > 1:
                    # One equipped pet can evolve once in a turn-in.
                    packet = command(id, struct.pack('<4H', operation, quest, choice, 1) + body[8:], sequence)
        if frame_type == 1 and id in INVENTORY_COMMANDS:
            if id in (MAIL_EXTRACT_ITEM, MAIL_CHANGE_STATE):
                size = 4 if id == MAIL_EXTRACT_ITEM else 6
                key = aes(encrypted[:16])[:size] if len(encrypted) >= 16 else None
                self.manual_mail.setdefault(id, []).append(key)
            self.native_item_commands.append(id)
            self.item_commands_done.clear()
        self.server_writer.write(packet); await self.server_writer.drain()

    def vault_notice(self, body, records=None, *, view=None):
        shared, serial = view if view is not None else (self.shared_vault, self.vault_serial)
        marker = VAULT_MARKER + struct.pack('<IB', serial, int(shared))
        special_items = bytearray(15)
        for slot, record in (records or {}).items():
            space, begin, _, _ = record['placement']
            if space != 0 or begin >= 169:
                special_items[slot // 8] |= 1 << (slot % 8)
        return notification(ITEM_LIST, body + marker + special_items)

    def vault_inventory(self, db, bag=None, pets=False, *, view=None, releases=()):
        character, account = self.character_id, self.account_id
        shared = view[0] if view is not None else self.shared_vault
        personal = vault.owner_capacity(db, account, character)
        records = vault.account_rows(db, account) if shared else {}
        if shared:
            rows = [dict(record['item'], slot_index=slot) for slot, record in records.items()]
            cargo_capacity = vault.capacity(db, account)
        else:
            rows = [dict(r) for r in db.execute('SELECT * FROM character_items WHERE character_id=? AND item_space=2',
                                               (character,))]
            cargo_capacity = personal
        packets = b''
        if pets:
            creatures = db.execute('SELECT * FROM character_creatures WHERE character_id=? ORDER BY creature_uid',
                                   (character,)).fetchall()
            if len(creatures) <= 255:
                packets += notification(CREATURE_ITEM_LIST, creature_list_body(creatures))
        if bag is not None:
            inventory = [dict(r) for r in db.execute('SELECT * FROM character_items WHERE character_id=? AND item_space=?',
                                                    (character, bag))]
            if bag == 0:
                currency = db.execute('SELECT gold,revival_coins,win_points FROM characters WHERE character_id=?',
                                      (character,)).fetchone()
                inventory = [dict(slot_index=i, item_key=i, item_count=value) for i, value in enumerate(currency)] + inventory
            packets += notification(ITEM_LIST, inventory_body(bag, inventory))
        packets += self.vault_notice(inventory_body(vault.CARGO, rows, cargo_capacity), records, view=view)
        return packets + self.vault_locks(db, records, shared=shared, releases=releases)

    def vault_locks(self, db, records=None, released=None, *, shared=None, releases=()):
        if shared is None:
            shared = self.shared_vault
        locks = [(space, slot, expires) for space, slot, expires in db.execute(
            'SELECT item_space,slot_index,unlock_at FROM character_item_locks WHERE character_id=? AND item_space>=0',
            (self.character_id,)) if not shared or space != vault.CARGO]
        if shared:
            records = vault.account_rows(db, self.account_id) if records is None else records
            locks += [(vault.CARGO, slot, record['lock']) for slot, record in records.items()
                      if record['lock'] is not None]
        if released is not None:
            releases = (released,)
        if releases:
            held = {(space, slot) for space, slot, _ in locks}
            locks.extend((*pair, RELEASED_AT) for pair in sorted(releases) if pair not in held)
        body = bytearray(struct.pack('<H', len(locks)))
        now = int(time.time())
        for space, slot, expires in locks:
            state = 1 if expires == 0 else 0
            if expires > now:
                state = 2
            body += struct.pack('<BHB', space, slot, state)
            if state == 2:
                body += struct.pack('<I', min(expires - now, 0xffffffff))
        return notification(ITEM_LOCK_LIST, bytes(body))

    def vault_context(self):
        # A return to the same character or room must invalidate pending work too.
        return (self.item_commands_done, self.account_id, self.character_id,
                self.shared_vault, self.vault_serial, self.in_dungeon, self.vault_epoch)

    async def vault_transaction(self, context, operation, *, read=False):
        # SQLite's busy handler sleeps on the caller. Never let it stop the
        # channel loop. Retry only contention and only after the connection
        # rolled back and closed. No suspension inside a write transaction.
        delays = (0, .025, .05, .10, .15)
        if read:
            delays += (.20, .30, .35)
        for attempt, delay in enumerate(delays):
            if delay:
                await asyncio.sleep(delay)
            if self.closed or self.vault_context() != context:
                raise vault.VaultError('warehouse selection changed')
            try:
                with connect_db(timeout=0) as db:
                    if read:
                        db.execute('BEGIN')
                    return operation(db)
            except sqlite3.OperationalError as error:
                if not database_busy(error) or attempt == len(delays) - 1:
                    raise

    def cancel_vault_refresh(self):
        if self.vault_refresh_task is not None:
            self.vault_refresh_task.cancel()
            self.vault_refresh_task = None
        self.vault_releases.clear()

    async def retry_vault_refresh(self, context):
        try:
            # Coalesce the inventory and lock notices of one busy interval.
            # Never cache a personal list to display in the account tab.
            await asyncio.sleep(.05)
            packet = await self.vault_transaction(
                context, lambda db: self.vault_inventory(db, releases=self.vault_releases), read=True)
            # A notice received while drain is suspended belongs to the
            # next snapshot, not the one we have already serialized.
            self.vault_refresh_task = None
            self.vault_releases.clear()
            await self.send_to_client(packet, warehouse=context)
        except (sqlite3.Error, ValueError, OSError, KeyError, IndexError, TypeError,
                OverflowError, StopIteration, struct.error):
            LOG.warning('delayed warehouse refresh unavailable character=%s', context[2])
        finally:
            if self.vault_refresh_task is asyncio.current_task():
                self.vault_refresh_task = None
                self.vault_releases.clear()

    def refresh_shared_vault(self, *, locks=False, released=None):
        if self.vault_refresh_task is not None:
            if released is not None:
                self.vault_releases.add(released)
            return b''
        try:
            with connect_db(timeout=0) as db:
                db.execute('BEGIN')
                if locks:
                    return self.vault_locks(db, released=released)
                return self.vault_inventory(db)
        except (sqlite3.Error, ValueError, OSError, KeyError, IndexError, TypeError,
                OverflowError, StopIteration, struct.error) as error:
            if isinstance(error, sqlite3.OperationalError) and database_busy(error):
                if released is not None:
                    self.vault_releases.add(released)
                if self.vault_refresh_task is None:
                    self.vault_refresh_task = asyncio.create_task(self.retry_vault_refresh(self.vault_context()))
            else:
                LOG.warning('shared warehouse refresh skipped character=%s', self.character_id)
            return b''

    async def shared_lock_reply(self, opcode, body, context):
        denied = reply(opcode, b'\0\x13' + (bytes(4) if opcode == REQUEST_ITEM_UNLOCK else b''))
        if (opcode != REQUEST_ITEM_UNLOCK or len(body) != 16 or body[0] != vault.CARGO or any(body[3:]) or
                not self.shared_vault or self.in_dungeon or not self.account_id or not self.character_id):
            return denied
        slot, = struct.unpack_from('<H', body, 1)
        def unlock(db):
            vault.unlock(db, self.account_id, self.character_id, slot)
            return self.vault_locks(db, released=(vault.CARGO, slot))

        try:
            notice = await self.vault_transaction(context, unlock)
        except vault.VaultError:
            return denied
        except (sqlite3.Error, ValueError, KeyError, IndexError, TypeError, struct.error, OverflowError):
            LOG.exception('could not unlock account warehouse item')
            return denied
        return reply(opcode, b'\1' + body[:3] + bytes(4)) + notice

    async def select_vault(self, body):
        if len(body) != 17 or not body.startswith(VAULT_MARKER) or body[-1] not in (0, 1):
            return
        serial, shared = struct.unpack_from('<IB', body, len(VAULT_MARKER))
        if not self.character_id or not self.account_id:
            return
        context = self.vault_context()
        try:
            await asyncio.wait_for(self.item_commands_done.wait(), .5)
        except asyncio.TimeoutError:
            # Do not switch storage under an unacknowledged manual transfer.
            # Acknowledge the actual view instead of holding up the game.
            shared = self.shared_vault
        view = bool(shared) and not self.in_dungeon, serial
        try:
            packet = await self.vault_transaction(context, lambda db: self.vault_inventory(db, view=view), read=True)
        except vault.VaultError:
            return
        except (sqlite3.Error, ValueError, OSError, KeyError, struct.error, IndexError,
                TypeError, StopIteration, OverflowError):
            LOG.warning('cannot load account warehouse character=%s', self.character_id)
            return
        self.cancel_vault_refresh()
        self.shared_vault, self.vault_serial = view
        await self.send_to_client(packet, warehouse=self.vault_context())

    async def handle_vault_command(self, opcode, body, blocked, *, all_items=False):
        if opcode == MOVE_ITEMSPACE:
            source, source_slot, item, amount, target, target_slot, target_key = struct.unpack_from('<BHIIBHI', body)
            denied = b'\0\x15' + bytes((source, target))
            LOG.info('account warehouse move character=%s source=%s:%s item=%s amount=%s target=%s:%s expected=%s',
                     self.character_id, source, source_slot, item, amount, target, target_slot, target_key)
        else:
            denied = b'\0\x12\2'
        if blocked or not self.shared_vault or self.in_dungeon or not self.account_id or not self.character_id:
            await self.send_to_client(reply(opcode, denied))
            return
        context = self.vault_context()

        def apply(db):
            if opcode == SORT_ITEM:
                vault.compact(db, self.account_id, self.character_id)
                return b'\1\2', self.vault_inventory(db)
            space, slot, moved = vault.move(db, self.account_id, self.character_id, source, source_slot,
                                            item, None if all_items else amount, target, target_slot, target_key)
            bag = space if source == vault.CARGO else source
            result = struct.pack('<BBHIBH', 1, source, source_slot, moved, space, slot)
            return result, self.vault_inventory(db, bag if bag in vault.BAGS else None, bag == 7)

        try:
            if opcode == MOVE_ITEMSPACE:
                # Loading the catalog must not hold a transaction or the event loop.
                await to_thread(vault.definition, item)
            result, refresh = await self.vault_transaction(context, apply)
        except vault.VaultError as error:
            if self.closed or context[:3] != self.vault_context()[:3]:
                return
            LOG.warning('account warehouse operation rejected character=%s reason=%s', self.character_id, error)
            await self.send_to_client(reply(opcode, denied), warehouse=self.vault_context())
        except (sqlite3.Error, ValueError, OSError, KeyError, IndexError, TypeError,
                StopIteration, struct.error, OverflowError):
            LOG.exception('account warehouse operation failed')
            await self.send_to_client(reply(opcode, denied), warehouse=context)
        else:
            await self.send_to_client(reply(opcode, result) + refresh, warehouse=context)

    def saved_character(self, index):
        with connect_db() as db:
            return db.execute('''
                SELECT character_id,town_id,gm_enabled,job
                FROM characters JOIN accounts USING(account_id) WHERE account_id=?
                ORDER BY CASE WHEN display_order<0 THEN slot_index ELSE display_order END,slot_index
                LIMIT 1 OFFSET ?
                ''', (self.account_id, index)).fetchone()

    def prepare_save(self, character, job, saved_town, required, spawn):
        with connect_db() as db:
            kagon_event.migrate_gift(db, character, job)
        if required:
            with connect_db() as db:
                return restore_saved_town(db, self.account_id, character, saved_town, required, spawn)

    async def prepare_character_selection(self, index):
        if not self.account_id or self.character_id or self.pending_character:
            return
        try:
            candidate = await to_thread(self.saved_character, index)
            if not candidate:
                return
            character, saved_town, gm_enabled, job = candidate
            occupied = any(
                character in (peer.character_id, peer.pending_character)
                for peer in self._channel_sessions if peer is not self
            )
            self.pending_character = character
            if occupied:
                return
            required = spawn = None
            if not gm_enabled and saved_town != STARTER_TOWN:
                requirements, spawn = await to_thread(town_access, GAME/'ACT12_Server'/'Script.pvf')
                required = requirements.get(saved_town)
            moved = await to_thread(self.prepare_save, character, job, saved_town, required, spawn)
            if moved:
                LOG.info('restored reachable town character=%s from=%s to=%s', character, saved_town, spawn[0])
        except (OSError, ValueError, KeyError, sqlite3.Error, struct.error):
            LOG.exception('could not check saved town during character selection')

    async def from_server(self):
        while True:
            h=await self.server_reader.readexactly(7);length=u32(h,3)
            if not 7<=length<=4*1024*1024: raise ValueError('notification length')
            encrypted=await self.server_reader.readexactly(length-7)
            type,id=struct.unpack_from('<BH',h)
            unlock_notice = b''
            activity_notice = b''
            if type==1:
                body=encrypted.translate(DEC)
                self.observe_reply(id, body)
                if self.complete_helper_reply(id, body):
                    continue
                if id == MAIL_OPEN and len(body) >= 3 and body[0] == 1:
                    self.mail_remaining = struct.unpack_from('<H', body, 1)[0]
                if id == CHANNEL_HEARTBEAT and self.kagon_quest_list and not self.in_dungeon:
                    activity_notice = self.refresh_kagon_list(await to_thread(self.kagon_is_open))
                elif id == ACCEPT_QUEST and self.kagon_quest_list and len(body) >= 3 and body[0] == 1:
                    quest, = struct.unpack_from('<H', body, 1)
                    if quest in kagon_event.QUESTS:
                        previous = self.kagon_quest_list
                        ids = kagon_event.quest_list(previous)
                        self.kagon_quest_list = kagon_event.hide_quests(previous, ids, {quest})
                if (id == REQUEST_ITEM_UNLOCK and len(body) >= 8 and body[0] == 1
                        and self.account_id and self.character_id):
                    # Only the native success response follows a committed unlock. Its legacy duration is fixed at 72h.
                    encrypted = (body[:4] + bytes(4) + body[8:]).translate(ENC)
                    if self.shared_vault:
                        unlock_notice = self.refresh_shared_vault(
                            locks=True, released=struct.unpack_from('<BH', body, 1))
                if id == FINISH_QUEST:
                    try:
                        evolved_reply = self.pet_evolution_reply(body)
                    except (sqlite3.Error, ValueError, KeyError, IndexError, OverflowError, struct.error):
                        # The transaction has already committed on the server.
                        # Leave its reply intact and keep reading this channel.
                        LOG.warning('pet refresh unavailable character=%s', self.character_id)
                        evolved_reply = None
                    if evolved_reply is not None:
                        encrypted = evolved_reply.translate(ENC)
                        h = struct.pack('<BHI', type, id, 7 + len(encrypted))
            elif type==0 and (id in (3, FINISH_LOADING_NOTICE, CHANGE_CHARAC_LIVE) or id in DUNGEON_LOAD_NOTICES):
                # The four trailing framing bytes are not actor life or
                # dungeon fields. Keep the exact frame for client delivery.
                self.observe_scene(id, encrypted[:-4].translate(DEC))
            if type == 0:
                before = encrypted.translate(DEC)
                deferred = self.tower_exit.observe(id, before)
                if deferred:
                    # A command holding the write lock may be waiting for
                    # the next reply on this reader. Keep reading in that case.
                    # Even a released lock can have queued writers ahead of us.
                    self.tower_send_task = asyncio.create_task(
                        self.send_tower_selection(self.tower_exit.generation, deferred))
                if id == PEER_ADDRESSES and self.actor_id and self.account_id:
                    try:
                        tagged = await to_thread(resolved_party_roles, before, self.actor_id, self.account_id)
                        if tagged != before:
                            before = tagged
                            encrypted = tagged.translate(ENC)
                            h = struct.pack('<BHI', type, id, 7 + len(encrypted))
                    except sqlite3.Error:
                        LOG.warning('could not identify managed party companions for actor=%s', self.actor_id)
                if id == ACCEPTABLE_QUEST_LIST:
                    adjusted = await self.kagon_list_view(before)
                    if adjusted != before:
                        before = adjusted
                        encrypted = adjusted.translate(ENC)
                        h = struct.pack('<BHI', type, id, 7 + len(encrypted))
                if id == DUNGEON_PICKUP and self.in_dungeon:
                    pickup = skip_uncontested_pickup_roll(before, self.actor_id)
                    if pickup is not before:
                        before = pickup
                        encrypted = pickup.translate(ENC)
                recovery = self.clear_recovery.observe(id, before[:-4])
                if recovery is not None:
                    self.clear_recovery_task = asyncio.create_task(self.recover_boss_clear(recovery))
                elif id == 31 and self.clear_recovery_task is not None:
                    self.clear_recovery_task.cancel()
                    self.clear_recovery_task = None
                if id == DUNGEON_PERMISSIONS and self.account_id:
                    try:
                        before = await to_thread(saved_permissions, self.account_id, self.character_id, before)
                        encrypted = before.translate(ENC)
                    except sqlite3.Error:
                        LOG.exception('could not read saved dungeon display permissions')
                isolated = self.town_guard.filter(id, before, self.in_dungeon)
                if isolated is None:
                    continue
                if isolated != before:
                    encrypted = isolated.translate(ENC)
                    h = struct.pack('<BHI', type, id, 7 + len(encrypted))
            packet = h + encrypted + unlock_notice + activity_notice
            if type == 0 and self.account_id and self.character_id:
                if id == MAIL_OPEN and len(encrypted) == 6:
                    self.mail_remaining = struct.unpack_from('<H', encrypted.translate(DEC))[0]
                    packet = self.mail_notice(MAIL_IDLE)
                if id == ITEM_LIST and encrypted[:1].translate(DEC) == b'\2':
                    if self.shared_vault:
                        packet = self.refresh_shared_vault()
                    else:
                        body = encrypted.translate(DEC)
                        packet = self.vault_notice(body[:-4])
                elif self.shared_vault and id == UPDATE_ITEM_LIST and encrypted[:1].translate(DEC) == b'\2':
                    packet = self.refresh_shared_vault()
                elif self.shared_vault and id == ITEM_LOCK_LIST:
                    packet = self.refresh_shared_vault(locks=True)
            if type == 0 and id == CHARACTER_INFO and self.pet_refresh:
                details = encrypted[:5].translate(DEC)
                if details == struct.pack('<BHH', 1, 1, self.actor_id):
                    # The native details packet equips the new item and binds
                    # its creature UID. Refresh that instance's saved state.
                    packet += self.pet_refresh
                    self.pet_refresh = b''
            if type == 0 and self.market_view and not self.in_dungeon:
                before = encrypted.translate(DEC)
                visible, view_events = self.market_view.filter(id, before)
                if visible is None:
                    packet = b''
                elif visible != before:
                    # The filtered native body already retains its checksum tail.
                    packet = struct.pack('<BHI', type, id, 7 + len(visible)) + visible.translate(ENC)
                packet += b''.join(notification(kind, body) for kind, body in view_events)
            if packet:
                await self.send_to_client(packet)
            if type == 1 and id in self.native_item_commands:
                if self.manual_mail.get(id):
                    self.manual_mail[id].pop(0)
                self.native_item_commands.remove(id)
                if not self.native_item_commands:
                    self.item_commands_done.set()

    def pet_evolution_reply(self, body):
        if not self.character_id or len(body) < 10 or body[0] != 1:
            return None
        quest = struct.unpack_from('<H', body, 1)[0]
        rule = EVOLUTIONS.get(quest)
        if rule is None:
            return None
        # The legacy quest parser uses the empty item reward for the transaction.
        # Restore the native evolution reward code after the save commits.
        reward_offset = 9 + body[8] * 7 if body[3] == 0 else 8
        if body[reward_offset:reward_offset + 2] != b'\0\0':
            return None
        with connect_db(timeout=0.15) as db:
            pets = db.execute('''SELECT c.*, i.item_space, i.slot_index FROM character_items i
                JOIN character_creatures c USING (character_id, creature_uid, item_key)
                WHERE i.character_id=? AND (i.expires_at=0 OR i.expires_at>unixepoch())
                ORDER BY c.creature_uid''', (self.character_id,)).fetchall()
        evolved = next((pet for pet in pets if pet['item_space'] == 3 and pet['slot_index'] == 19
                        and pet['item_key'] == rule.target_item), None)
        if evolved:
            self.pet_refresh = notification(CREATURE_EXPERIENCE, struct.pack('<BI', evolved['level'], evolved['experience']))
            if len(pets) <= 255:
                self.pet_refresh = notification(CREATURE_ITEM_LIST, creature_list_body(pets)) + self.pet_refresh
            LOG.info('pet evolution character=%s quest=%s target=%s', self.character_id, quest, rule.target_item)
            return body[:reward_offset] + bytes((PET_EVOLUTION_REWARD,)) + body[reward_offset + 2:]
        LOG.error('successful quest had no evolved pet character=%s quest=%s', self.character_id, quest)
        return None

    def observe_reply(self, opcode, body):
        if opcode == LOGIN:
            # The native server returns the authenticated account in LOGIN OK.
            # Account names from client commands cannot authorize save repairs.
            if len(body) >= 30 and body[:3] == b'\x01\x00\x04' and body[4:6] == b'\x01\x00':
                self.account_id = u32(body, 6)
            return
        if opcode == SELECT_CHARACTER:
            self.pending_character = 0
            if len(body) < 11 or body[0] != 1:
                return
            self.reset_mail()
            self.character_id = u32(body, 1)
            self.kagon_quest_list = None
            self.reset_clear_recovery()
            self.reset_tower()
            self.actor_id = struct.unpack_from('<H', body, 9)[0]
            self.in_dungeon = False
            self.death_state = None
            self.pet_refresh = b''
            self.shared_vault, self.vault_serial = False, 0
            if self.market_view:
                self.market_view.reset()
            self.town_guard.reset()
            LOG.info('local online character=%s account=%s', self.character_id, self.account_id)
            self.publish_scene()
        elif opcode == RETURN_SELECT_CHARACTER and body[:2] == b'\x01\x00':
            self.reset_mail()
            self.reset_clear_recovery()
            self.reset_tower()
            self.character_id = self.actor_id = self.pending_character = 0
            self.kagon_quest_list = None
            self.in_dungeon = False
            self.death_state = None
            self.pet_refresh = b''
            self.shared_vault, self.vault_serial = False, 0
            self.town_guard.reset()
            if self.market_view:
                self.market_view.reset()
            self.publish_scene()
        elif opcode == 38 and body[:2] == b'\0\0':
            self.reset_clear_recovery()
            self.reset_tower()
            # The native server acknowledges area changes only after leaving a dungeon.
            self.in_dungeon = False
            self.death_state = None
            self.publish_scene()

    def observe_scene(self, opcode, body):
        if not self.character_id:
            return
        if opcode in DUNGEON_LOAD_NOTICES:
            self.vault_epoch += 1
            self.cancel_vault_refresh()
            # DUNGEON_INFO starts a new run, including a retry without a town
            # visit. Room entries and load acknowledgements cannot revive us.
            if opcode == 28 and len(body) >= 6 and 0 < struct.unpack_from('<H', body)[0] < 65535:
                self.death_state = None
                self.death_report_until = 0.0
            self.reset_tower(opcode in TOWER_LOAD)
            if opcode != 29:
                # A tower or altar load may replace the previous boss scene
                # without a normal room or town notification in between.
                self.reset_clear_recovery()
            elif self.clear_recovery_task is not None:
                self.clear_recovery_task.cancel()
                self.clear_recovery_task = None
            if not self.in_dungeon and self.market_view:
                # Town stalls may be rebuilt while this player is in a dungeon.
                # Returning town supplies a fresh roster; never restore old IDs.
                self.market_view.reset()
            self.in_dungeon = True
            self.publish_scene()
        elif opcode == CHANGE_CHARAC_LIVE:
            if (self.in_dungeon and len(body) >= 3 and body[2] in (0, 1)
                    and struct.unpack_from('<H', body)[0] == self.actor_id):
                self.death_state = None if body[2] else 'confirmed'
        elif opcode == FINISH_LOADING_NOTICE and self.death_state == 'reported':
            # Death reports during loading are rejected. Only a life notice confirms a death.
            self.death_state = None
        elif opcode == 3 and own_town_notice(body, self.actor_id):
            # Town includes the player's private room and the siege-ghost state.
            self.reset_clear_recovery()
            self.reset_tower()
            self.in_dungeon = False
            self.death_state = None
            self.publish_scene()

    def complete_helper_reply(self, opcode, body):
        expected = self.pending_mail.get(opcode)
        # A timed-out helper may have the same opcode as the player's next
        # click. Success must echo our letter and, for a change, its state.
        if expected is not None:
            # Once abandoned, the helper must not mask a manual retry,
            # including a second attempt to collect the same letter.
            if opcode in self.native_item_commands and self.pending[opcode].cancelled():
                if (body[:1] == bytes((1,)) and body[1:].startswith(expected)
                        and expected not in self.manual_mail.get(opcode, ())):
                    # The late helper reply preceded the different manual
                    # letter. It must not release the manual inventory wait.
                    self.pending_mail.pop(opcode, None)
                    self.pending.pop(opcode, None)
                    return True
                self.pending_mail.pop(opcode, None)
                self.pending.pop(opcode, None)
                return False
            if body[:1] == b'\1' and not body[1:].startswith(expected):
                return False
            if body[:1] != b'\1' and opcode in self.native_item_commands:
                return False
            self.pending_mail.pop(opcode, None)
        future = self.pending.pop(opcode, None)
        if future is None:
            return False
        if not future.done():
            future.set_result(body)
        # The legacy game has no corresponding UI request for these replies.
        return True

    async def inject(self,id,body=b''):
        if self.closed or not self.server_writer: raise ConnectionError('游戏连接已断开')
        if id in self.pending: raise RuntimeError('同类命令尚未结束')
        future = asyncio.get_running_loop().create_future()
        self.pending[id] = future
        if id in (MAIL_EXTRACT_ITEM, MAIL_CHANGE_STATE):
            self.pending_mail[id] = body[:4 if id == MAIL_EXTRACT_ITEM else 6]
        sent = False
        try:
            self.injecting = True
            self.server_writer.write(command(id, body, self.seq))
            sent = True
            self.seq = (self.seq + 1) & 65535
            # Bound the whole operation, including TCP backpressure. An
            # accepted reply can arrive before drain has finished.
            try:
                async with timeout(REPLY_TIMEOUT_SECONDS):
                    await self.server_writer.drain()
                    result = await future
            except asyncio.TimeoutError:
                if not future.done() or future.cancelled():
                    raise
                result = future.result()
        finally:
            if not sent and self.pending.get(id) is future:
                self.pending.pop(id)
                self.pending_mail.pop(id, None)
            if future.done() and not future.cancelled():
                future.exception()
            else:
                # Keep a submitted slot until its reply arrives or the session
                # closes. A late reply cannot acknowledge a later command.
                future.cancel()
        if not result or result[0]!=1: raise RuntimeError('游戏服务拒绝命令（背包空间、角色状态或参数不符合规则）: '+result.hex())
        return result

    async def gm(self,body): return await self.inject(65,body)

    def require_town(self):
        if self.closed or not self.character_id:
            raise ConnectionError('游戏连接已断开')
        if self.in_dungeon:
            raise RuntimeError('请回到城镇后使用在线修改')

    async def barrier(self):
        self.require_town()
        role = self.item_commands_done
        if self.account_id:
            with connect_db(timeout=0.20) as db:
                account = db.execute('SELECT gm_enabled FROM accounts WHERE account_id=?', (self.account_id,)).fetchone()
            if account is not None and not account['gm_enabled']:
                raise RuntimeError('此账号已关闭 GM 指令。请返回角色选择后再修改。')
        await self.gm(b'\0')
        # Selection, re-entry and map loads can arrive before this reply.
        self.require_town()
        if role is not self.item_commands_done:
            raise ConnectionError('当前角色已切换，请重新选择')

    async def refresh(self):
        with connect_db(timeout=0.20) as db:
            skill=db.execute('select skill_id,skill_level from character_skills where character_id=? and tree_index=0 and skill_level>0 and skill_id between 1 and 255 order by case when skill_id=169 then 0 else 1 end,slot_index limit 1',(self.character_id,)).fetchone()
        if not skill: raise RuntimeError('角色缺少可用于刷新状态的基础技能')
        # Reapply an existing skill at its existing level. Native GM reloads the
        # character and recalculates equipped stats without resetting its skills.
        await self.gm(bytes((5,skill[0],skill[1])))

    async def notify(self,id,body):
        if self.closed: raise ConnectionError('游戏连接已断开')
        async with timeout(REPLY_TIMEOUT_SECONDS):
            await self.send_to_client(notification(id, body), role=self.item_commands_done)

class Bridge:
    def __init__(self):
        self.sessions=set(); self.servers={}; self.loop=None; self.error=''; self.running=True
        self.connections = {}
        self.market_view = MARKET_SETTINGS

    def accept(self, reader, writer, port):
        if not self.running:
            writer.close()
            return
        task = asyncio.create_task(Session(self, reader, writer, port).run())
        self.connections[task] = writer
        task.add_done_callback(lambda completed: self.connections.pop(completed, None))

    async def run(self):
        self.loop=asyncio.get_running_loop()
        try:
            while self.running:
                try:
                    ports = await to_thread(local_server_ports)
                    for port in ports-self.servers.keys():
                        self.servers[port]=await asyncio.start_server(lambda r,w,p=port:self.accept(r,w,p),'127.0.0.2',port)
                    for port in list(self.servers.keys()-ports):
                        self.servers.pop(port).close()
                    self.error=''
                except Exception as e: self.error=str(e);LOG.exception('bridge discovery')
                try:
                    await to_thread(self.market_view.refresh)
                    for session in tuple(self.sessions):
                        session.schedule_market_sync()
                except Exception:
                    LOG.exception('merchant refresh unavailable')
                await asyncio.sleep(2)
        finally:
            self.running = False
            listeners = tuple(self.servers.values())
            self.servers.clear()
            for listener in listeners:
                listener.close()
            # Also close accepted sockets whose task has not been entered yet.
            connections = tuple(self.connections.items())
            tasks = [task for task, _ in connections]
            for _, writer in connections:
                writer.close()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.loop = None
    def session(self,character_id):
        return next((s for s in tuple(self.sessions) if s.character_id==character_id and not s.closed),None)
    def status(self):
        return {'ready':7001 in self.servers,'ports':len(self.servers),'characters':[s.character_id for s in tuple(self.sessions) if s.character_id and not s.closed],'error':self.error}
