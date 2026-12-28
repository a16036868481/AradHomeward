"""Exercise disconnects and backups using in-process peers and disposable saves."""

import asyncio
from contextlib import closing
import gc
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


WORK = Path(__file__).resolve().parent
ROOT = WORK.parent
TRAINER = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else ROOT / 'trainer'
sys.path[:0] = [str(TRAINER), str(ROOT / 'trainer')]
import bridge
import kagon_event
from local_profiles import ProfileStore


class Writer:
    def __init__(self):
        self.closed = False
        self.fail_write = False
        self.frames = []

    def write(self, data):
        if self.fail_write:
            raise ConnectionResetError('disconnected before write')
        self.frames.append(data)

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    async def wait_closed(self):
        pass


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def relay_frames(self, session, direction, *frames):
        reader = asyncio.StreamReader()
        reader.feed_data(b''.join(frames))
        reader.feed_eof()
        with self.assertRaises(asyncio.IncompleteReadError):
            if direction == 'server':
                session.server_reader = reader
                await session.from_server()
            else:
                session.reader = reader
                await session.from_client()

    async def test_town_recovery_uses_authenticated_selected_role_and_respects_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.sqlite'
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript('''
                    CREATE TABLE accounts (account_id INTEGER PRIMARY KEY, gm_enabled INTEGER);
                    CREATE TABLE characters (
                        character_id INTEGER PRIMARY KEY, account_id INTEGER, slot_index INTEGER,
                        display_order INTEGER, town_id INTEGER, area_id INTEGER,
                        pos_x INTEGER, pos_y INTEGER, direction INTEGER, tutorial_completed INTEGER
                    );
                    CREATE TABLE character_dungeon_permissions (
                        character_id INTEGER, dungeon_id INTEGER, difficulty INTEGER
                    );
                    INSERT INTO accounts VALUES (11,0),(12,0);
                    INSERT INTO characters VALUES
                        (21,11,0,1,2,3,100,200,1,1),
                        (22,11,1,0,4,3,100,200,1,0),
                        (31,12,0,0,4,3,100,200,1,1);
                    ALTER TABLE characters ADD COLUMN job INTEGER DEFAULT 0;
                    INSERT INTO character_dungeon_permissions VALUES (21,2,1),(31,26,1);
                ''')
            def town_state(character):
                with bridge.connect_db() as db:
                    return tuple(db.execute('''
                        SELECT town_id,area_id,pos_x,pos_y,direction,tutorial_completed
                        FROM characters WHERE character_id=?
                        ''', (character,)).fetchone())

            old_state = (4, 3, 100, 200, 1, 0)
            select = bridge.command(bridge.SELECT_CHARACTER, b'\0', 0)
            login_reply = b'\x01\x00\x04\x00\x01\x00' + struct.pack('<I', 11) + b'\0' * 20
            with patch.object(bridge, 'DB', path), \
                    patch.object(bridge, 'town_access', return_value=({2: 2, 4: 26}, (1, 1, 474, 234))):
                for editor in (bridge.Bridge(), None):
                    session = bridge.Session(editor, None, Writer(), 7010)
                    session.server_writer = Writer()
                    await self.relay_frames(session, 'client', select)
                    self.assertEqual(town_state(22), old_state)
                    session.observe_reply(bridge.LOGIN, login_reply)
                    other = bridge.Session(None, None, Writer(), 7010)
                    other.character_id = 22
                    with patch.object(bridge.Session, '_channel_sessions', {session, other}):
                        await self.relay_frames(session, 'client', select)
                    self.assertEqual(town_state(22), old_state)
                    session.observe_reply(bridge.SELECT_CHARACTER, b'\0\x13')
                    await self.relay_frames(session, 'client', select)
                    self.assertEqual(town_state(22), (1, 1, 474, 234, 0, 0))
                    self.assertEqual(session.pending_character, 22)
                    session.observe_reply(bridge.SELECT_CHARACTER, b'\0\x13')
                    await self.relay_frames(session, 'client', bridge.command(bridge.SELECT_CHARACTER, b'\x01', 1))
                    self.assertEqual(town_state(21), (2, 3, 100, 200, 1, 1))
                    self.assertEqual(town_state(31), (4, 3, 100, 200, 1, 1))
                    with bridge.connect_db() as db:
                        db.execute('UPDATE characters SET town_id=4,area_id=3,pos_x=100,pos_y=200,direction=1 WHERE character_id=22')

    async def test_dead_player_cannot_transfer_rooms_until_their_revival(self):
        for upstream in (bridge.Bridge(), None):
            with self.subTest(relay='local' if upstream else 'LAN guest'):
                client, server = Writer(), Writer()
                session = bridge.Session(upstream, None, client, 7010)
                session.server_writer = server
                session.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))
                session.observe_scene(29, b'dungeon map')

                death = bridge.command(43, struct.pack('<HH', 1186, 343), 0)
                move = bridge.command(48, b'\x02\x01' + b'\0' * 78, 1)
                actor = struct.pack('<H', 42)
                coin = bridge.command(44, actor, 2)
                await self.relay_frames(session, 'client', death, move, coin)
                expected_coin = bridge.command(44, actor, 1 if upstream else 2)
                self.assertEqual(server.frames, [death, expected_coin])
                self.assertEqual(struct.unpack('<BHI', client.frames[-1][:7]), (1, 48, 9))
                self.assertEqual(client.frames[-1][7:].translate(bridge.DEC), b'\0\x13')

                own_death = bridge.notification(32, struct.pack('<HB', 42, 0))
                teammate_lives = bridge.notification(32, struct.pack('<HB', 43, 1))
                await self.relay_frames(session, 'server', own_death, teammate_lives, bridge.notification(30, b'\0' * 4))
                await self.relay_frames(session, 'client', move)
                self.assertEqual(len(server.frames), 2)

                own_revival = bridge.notification(32, struct.pack('<HB', 42, 1))
                await self.relay_frames(session, 'server', own_revival)
                await self.relay_frames(session, 'client', move)
                self.assertEqual(len(server.frames), 3)
                self.assertEqual(struct.unpack_from('<H', server.frames[-1], 1)[0], 48)
                self.assertIn(own_revival, client.frames)

    async def test_room_commit_releases_an_unconfirmed_death_report(self):
        session = bridge.Session(None, None, Writer(), 7010)
        session.server_writer = Writer()
        session.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))
        session.observe_scene(29, b'dungeon map')
        death = bridge.command(43, struct.pack('<HH', 1186, 343), 0)
        move = bridge.command(48, b'\x02\x01' + b'\0' * 78, 1)
        await self.relay_frames(session, 'client', death, move)
        self.assertEqual(session.server_writer.frames, [death])
        await self.relay_frames(session, 'server', bridge.notification(30, b'\0' * 4))
        await self.relay_frames(session, 'client', move)
        self.assertEqual(session.server_writer.frames, [death, move])

    async def test_retry_without_town_clears_only_previous_run_death(self):
        for upstream in (bridge.Bridge(), None):
            s = bridge.Session(upstream, None, Writer(), 7010, scene_changed=lambda _: None)
            s.server_writer = Writer()
            s.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))
            start = bridge.notification(28, struct.pack('<HBB2B', 25, 3, 0, 3, 1) + bytes(6))
            died = bridge.notification(32, struct.pack('<HB', 42, 0))
            room, ready = bridge.notification(29, bytes(13)), bridge.notification(30, bytes(4))
            move = bridge.command(48, b'\2\1' + bytes(78), 0)
            await self.relay_frames(s, 'server', start, died, room, ready)
            for body in (b'\x19\0', bytes(8), b'\xff\xff'+bytes(6)):
                await self.relay_frames(s, 'server', bridge.notification(28, body))
                await self.relay_frames(s, 'client', move)
                self.assertEqual(s.writer.frames[-1], bridge.MOVE_MAP_DENIED)
                self.assertEqual(s.server_writer.frames, [])
            await self.relay_frames(s, 'server', start, room, ready)
            await self.relay_frames(s, 'client', move)
            self.assertEqual(s.server_writer.frames, [move])

    async def test_queued_door_cannot_cross_death_or_room_transition(self):
        for event in (bridge.notification(32, struct.pack('<HB', 42, 0)), bridge.notification(29, bytes(13))):
            s = bridge.Session(bridge.Bridge(), None, Writer(), 7010, scene_changed=lambda _: None)
            s.server_writer = Writer()
            s.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))
            s.observe_scene(29, bytes(13))
            move = bridge.command(48, b'\2\1' + bytes(78), 0)
            async with s.lock:
                queued = asyncio.create_task(self.relay_frames(s, 'client', move))
                await asyncio.sleep(0)
                await self.relay_frames(s, 'server', event)
            await queued
            self.assertEqual(s.server_writer.frames, [])
            self.assertEqual(s.seq, 0)
            self.assertEqual(s.writer.frames[-1], bridge.MOVE_MAP_DENIED)

    async def test_switch_character_abandons_stale_inventory_and_warehouse_waiters(self):
        s = bridge.Session(None, None, Writer(), 7010)
        s.account_id = 7
        s.observe_reply(4, struct.pack('<BIIH', 1, 8, 0, 42))
        s.native_item_commands.append(bridge.MOVE_ITEMSPACE)
        s.item_commands_done.clear()
        queued = asyncio.create_task(s.select_vault(bridge.VAULT_MARKER + struct.pack('<IB', 777, 1)))
        await asyncio.sleep(0)
        s.observe_reply(bridge.RETURN_SELECT_CHARACTER, b'\1\0')
        s.observe_reply(4, struct.pack('<BIIH', 1, 9, 0, 43))
        with patch.object(bridge, 'connect_db') as db:
            await asyncio.wait_for(queued, 1)
            db.assert_not_called()
        self.assertFalse(s.shared_vault)
        self.assertTrue(s.item_commands_done.is_set())
        self.assertEqual(s.native_item_commands, [])

    async def test_busy_warehouse_hides_private_rows_and_continues_loading(self):
        s = bridge.Session(None, None, Writer(), 7010)
        s.character_id, s.account_id, s.shared_vault = 8, 9, True
        personal = bridge.notification(bridge.ITEM_LIST, b'\2' + bytes(8))
        delta = bridge.notification(bridge.UPDATE_ITEM_LIST, b'\2' + bytes(8))
        locks = bridge.notification(bridge.ITEM_LOCK_LIST, bytes(4))
        unlock = bridge.reply(bridge.REQUEST_ITEM_UNLOCK, b'\1' + bytes(7))
        ready = bridge.notification(30, bytes(4))
        with patch.object(bridge, 'connect_db', side_effect=sqlite3.OperationalError('database is locked')) as db:
            await self.relay_frames(s, 'server', personal, delta, locks, unlock, ready)
            db.assert_called_once_with(timeout=0)
            self.assertIsNotNone(s.vault_refresh_task)
            self.assertEqual(s.vault_releases, {(0, 0)})
        self.assertTrue(s.shared_vault)
        self.assertEqual(s.writer.frames, [unlock, ready])
        def snapshot(db, *, releases):
            self.assertEqual(releases, {(0, 0)})
            return b'shared'

        with patch.object(bridge, 'connect_db'), patch.object(s, 'vault_inventory', side_effect=snapshot) as read:
            await asyncio.wait_for(s.vault_refresh_task, 2)
            read.assert_called_once()
        self.assertEqual(s.writer.frames, [unlock, ready, b'shared'])
        self.assertIsNone(s.vault_refresh_task)
        self.assertFalse(s.vault_releases)

    async def test_invalid_warehouse_entry_does_not_drop_channel(self):
        s = bridge.Session(None, None, Writer(), 7010)
        s.character_id, s.account_id, s.shared_vault = 8, 9, True
        personal = bridge.notification(bridge.ITEM_LIST, b'\2' + bytes(8))
        ready = bridge.notification(30, bytes(4))
        with patch.object(bridge, 'connect_db'), patch.object(s, 'vault_inventory', side_effect=ValueError):
            await self.relay_frames(s, 'server', personal, ready)
        self.assertEqual(s.writer.frames, [ready])

    async def test_busy_pet_refresh_keeps_server_reply_and_next_notice(self):
        s = bridge.Session(None, None, Writer(), 7010)
        s.character_id = 7
        quest = next(iter(bridge.EVOLUTIONS))
        success = bridge.reply(bridge.FINISH_QUEST, struct.pack('<BH', 1, quest) + bytes(8))
        ready = bridge.notification(30, bytes(4))
        with patch.object(bridge, 'connect_db', side_effect=sqlite3.OperationalError('database is locked')) as db:
            await self.relay_frames(s, 'server', success, ready)
            db.assert_called_once()
        self.assertEqual(s.writer.frames, [success, ready])

    async def test_retry_busy_role_lookup_only_once(self):
        locked = sqlite3.OperationalError('database is locked')
        with patch.object(bridge, 'companion_door_roles', side_effect=[locked, b'tagged']) as lookup:
            self.assertEqual(bridge.resolved_party_roles(b'peers', 42, 7), b'tagged')
            self.assertEqual(lookup.call_count, 2)
        with patch.object(bridge, 'companion_door_roles', side_effect=sqlite3.OperationalError('missing')) as lookup:
            with self.assertRaises(sqlite3.OperationalError):
                bridge.resolved_party_roles(b'peers', 42, 7)
            lookup.assert_called_once()

    async def test_stale_death_report_does_not_block_every_door(self):
        for editor in (bridge.Bridge(), None):
            with self.subTest(relay='local' if editor else 'LAN guest'):
                session = bridge.Session(editor, None, Writer(), 7010)
                session.server_writer = Writer()
                session.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))
                session.observe_scene(29, b'dungeon map')
                death = bridge.command(43, struct.pack('<HH', 1186, 343), 0)
                queued = bridge.command(48, b'\2\1' + bytes(78), 1)
                retry = bridge.command(48, b'\2\1' + bytes(78), 2)
                await self.relay_frames(session, 'client', death, queued)
                self.assertEqual(session.server_writer.frames, [death])
                session.death_report_until = bridge.time.monotonic() - 1
                teammate_died = bridge.notification(32, struct.pack('<HB', 43, 0))
                await self.relay_frames(session, 'server', teammate_died)
                await self.relay_frames(session, 'client', retry)
                self.assertEqual(len(session.server_writer.frames), 2)
                self.assertEqual(session.server_writer.frames[-1][:3], retry[:3])

                own_death = bridge.notification(32, struct.pack('<HB', 42, 0))
                await self.relay_frames(session, 'server', own_death)
                await self.relay_frames(session, 'client', retry)
                self.assertEqual(len(session.server_writer.frames), 2)
                self.assertEqual(session.writer.frames[-1], bridge.MOVE_MAP_DENIED)

    async def test_dungeon_notice_uses_selected_characters_saved_difficulty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.sqlite'
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript('''
                    CREATE TABLE accounts (account_id INTEGER PRIMARY KEY, gm_enabled INTEGER);
                    CREATE TABLE characters (character_id INTEGER PRIMARY KEY, account_id INTEGER);
                    CREATE TABLE character_dungeon_permissions (
                        character_id INTEGER, dungeon_id INTEGER, difficulty INTEGER
                    );
                    INSERT INTO accounts VALUES (11,0),(12,0);
                    INSERT INTO characters VALUES (21,11),(22,11),(31,12);
                    INSERT INTO character_dungeon_permissions VALUES (21,12,3),(31,12,3);
                ''')
            stale = bridge.notification(bridge.DUNGEON_PERMISSIONS, struct.pack('<HHB', 1, 12, 1))
            king = bridge.notification(bridge.DUNGEON_PERMISSIONS, struct.pack('<HHB', 1, 12, 3))
            with patch.object(bridge, 'DB', path):
                for editor in (bridge.Bridge(), None):
                    session = bridge.Session(editor, None, Writer(), 7010)
                    session.account_id = 11
                    for character, expected in ((21, king), (22, stale), (31, stale)):
                        session.observe_reply(4, struct.pack('<BIIH', 1, character, 0, 42))
                        await self.relay_frames(session, 'server', stale)
                        self.assertEqual(session.writer.frames[-1], expected)

    async def test_kagon_schedule_updates_offer_and_stops_stale_turn_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'kagon.sqlite'
            with closing(sqlite3.connect(path)) as db, db:
                kagon_event.set_activity(db, {'enabled': True, 'start': kagon_event.MAX_TIMESTAMP})
            quest = min(kagon_event.EXCHANGES)
            notice = bridge.notification(21, struct.pack('<B3H', 25, 2, 7, quest))
            ordinary = bridge.notification(21, struct.pack('<B2H', 25, 1, 7))
            heart = bridge.reply(297, b'\1')
            turn_in = bridge.command(36, struct.pack('<4H', 36, quest, 1, 1), 0)
            with patch.object(bridge, 'DB', path):
                for editor in (bridge.Bridge(), None):
                    with bridge.connect_db() as db:
                        kagon_event.set_activity(db, {'enabled': True, 'start': kagon_event.MAX_TIMESTAMP})
                    session = bridge.Session(editor, None, Writer(), 7010)
                    session.account_id = 11
                    session.server_writer = Writer()
                    session.observe_reply(4, struct.pack('<BIIH', 1, 21, 0, 42))
                    await self.relay_frames(session, 'server', notice)
                    self.assertEqual(session.writer.frames[-1], ordinary)
                    await self.relay_frames(session, 'client', turn_in)
                    self.assertEqual(session.writer.frames[-1], bridge.reply(36, b'\0\x12'))
                    self.assertEqual(session.server_writer.frames, [])

                    with bridge.connect_db() as db:
                        kagon_event.set_activity(db, {'enabled': True})
                    await self.relay_frames(session, 'server', heart)
                    self.assertEqual(session.writer.frames[-1], heart + notice)
                    await self.relay_frames(session, 'client', turn_in)
                    self.assertEqual(session.server_writer.frames, [turn_in])

                    with bridge.connect_db() as db:
                        kagon_event.set_activity(db, {'enabled': False})
                    await self.relay_frames(session, 'client', turn_in)
                    self.assertEqual(session.writer.frames[-1], bridge.reply(36, b'\0\x12') + ordinary)
                    self.assertEqual(session.server_writer.frames, [turn_in])

    async def test_mail_button_does_not_delete_on_failed_or_mismatched_claim(self):
        session = bridge.Session(None, None, Writer(), 7010)
        session.account_id, session.character_id = 5, 7
        key = struct.pack('<I', 44)
        for response in (RuntimeError('full'), b'\1' + struct.pack('<I', 45), asyncio.TimeoutError()):
            session.inject = AsyncMock(side_effect=[response])
            with patch.object(bridge, 'unclaimed_mail', return_value=[44]):
                await session.collect_mail(7)
            session.inject.assert_awaited_once_with(bridge.MAIL_EXTRACT_ITEM, key)
        session.inject = AsyncMock(side_effect=[b'\1' + key, b'\1' + key + b'\0\0'])
        with patch.object(bridge, 'unclaimed_mail', return_value=[44]):
            await session.collect_mail(7)
        session.inject.assert_awaited_with(bridge.MAIL_CHANGE_STATE, key + b'\0\0')
        self.assertEqual(session.writer.frames, [bridge.reply(144, b'\1' + key + b'\0\0')])

    async def test_mail_button_is_explicit_scoped_and_single_flight(self):
        session = bridge.Session(None, None, Writer(), 7010)
        session.account_id, session.character_id = 5, 7
        session.server_writer = Writer()
        session.collect_mail = AsyncMock()
        def button(role):
            body = bridge.MAIL_MARKER + struct.pack('<I', role)
            return struct.pack('<BHI I H', 1, bridge.MAIL_CLAIM_ALL, 13+len(body), 0, 0) + body
        await self.relay_frames(session, 'client', bridge.command(99, b'', 0), button(8))
        self.assertIsNone(session.mail_task)
        session.in_dungeon = True
        await self.relay_frames(session, 'client', button(7))
        self.assertIsNone(session.mail_task)
        session.in_dungeon = False
        await self.relay_frames(session, 'client', button(7), button(7))
        await session.mail_task
        session.collect_mail.assert_awaited_once_with(7)
        self.assertEqual(session.server_writer.frames, [bridge.command(99, b'', 0)])

    async def test_dungeon_heartbeat_skips_activity_storage(self):
        session = bridge.Session(None, None, Writer(), 7010)
        session.in_dungeon = True
        session.kagon_quest_list = struct.pack('<BHHI', 5, 1, 24000, 0)
        heart = bridge.reply(297, b'\1')
        drop = bridge.notification(39, bytes(17))
        with patch.object(session, 'kagon_is_open', side_effect=AssertionError('queried schedule')):
            await self.relay_frames(session, 'server', heart, drop)
        self.assertEqual(session.writer.frames, [heart, drop])

    async def test_selection_reply_allows_room_edit_until_dungeon_load(self):
        session = bridge.Session(bridge.Bridge(), None, Writer(), 7010)
        session.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))
        session.gm = AsyncMock()
        for opcode in (15, 16):
            session.observe_reply(opcode, b'\x01')
        session.observe_scene(3, struct.pack('<BHB', 1, 42, 1))
        await session.barrier()
        for load in sorted(bridge.DUNGEON_LOAD_NOTICES):
            session.observe_scene(load, b'dungeon')
            session.observe_scene(3, struct.pack('<BHB', 1, 43, 0))
            with self.assertRaisesRegex(RuntimeError, '请回到城镇'):
                await session.barrier()
            session.observe_scene(3, struct.pack('<BHB', 1, 42, 0))
            await session.barrier()
        self.assertEqual(session.gm.await_count, 1 + len(bridge.DUNGEON_LOAD_NOTICES))

    async def test_pending_load_blocks_edit_after_native_round_trip(self):
        session = bridge.Session(bridge.Bridge(), None, Writer(), 7010)
        session.observe_reply(4, struct.pack('<BIIH', 1, 7, 0, 42))

        async def finish_loading(_):
            session.observe_scene(29, b'dungeon map')

        session.gm = finish_loading
        with self.assertRaisesRegex(RuntimeError, '请回到城镇'):
            await session.barrier()
        session.observe_reply(38, b'\0\0')
        session.require_town()
        session.observe_reply(bridge.RETURN_SELECT_CHARACTER, b'\x01\x00')
        with self.assertRaises(ConnectionError):
            session.require_town()

    async def test_both_directions_disconnect_without_unhandled_task(self):
        client, server = Writer(), Writer()
        session = bridge.Session(bridge.Bridge(), None, client, 7010)
        session.from_client = AsyncMock(side_effect=ConnectionResetError('client disconnected'))
        session.from_server = AsyncMock(side_effect=ConnectionResetError('server disconnected'))
        errors = []
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _, context: errors.append(context['message']))
        with patch.object(bridge, 'local_server_ports', return_value={7010}), \
                patch.object(asyncio, 'open_connection', new_callable=AsyncMock, return_value=(None, server)):
            await session.run()
        gc.collect()
        await asyncio.sleep(0)
        self.assertEqual(errors, [])
        self.assertTrue(client.closed and server.closed and session.closed)
        self.assertNotIn(session, session.bridge.sessions)

    async def test_unsent_command_clears_pending_slot(self):
        session = bridge.Session(bridge.Bridge(), None, Writer(), 7010)
        session.server_writer = Writer()
        session.server_writer.fail_write = True
        with self.assertRaises(ConnectionResetError):
            await session.inject(65)
        self.assertEqual(session.pending, {})
        self.assertEqual(session.seq, 0)

    async def test_late_confirmations_cannot_reach_next_command(self):
        session = bridge.Session(bridge.Bridge(), None, Writer(), 7010)
        session.server_writer = Writer()
        with patch.object(bridge, 'REPLY_TIMEOUT_SECONDS', 0.02, create=True):
            with self.assertRaises(asyncio.TimeoutError):
                await session.inject(65)
        self.assertIn(65, session.pending)
        with self.assertRaises(RuntimeError):
            await session.inject(65)
        self.assertTrue(session.complete_helper_reply(65, b'\x01old'))
        waiting = asyncio.create_task(session.inject(65))
        await asyncio.sleep(0)
        self.assertTrue(session.complete_helper_reply(65, b'\x01new'))
        self.assertEqual(await waiting, b'\x01new')
        self.assertFalse(session.complete_helper_reply(65, b'\x01ordinary'))

    def test_missing_save_is_not_created(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'missing.sqlite'
            with patch.object(bridge, 'DB', path):
                with self.assertRaises(sqlite3.OperationalError):
                    bridge.connect_db().close()
            self.assertFalse(path.exists())


class BackupTests(unittest.TestCase):
    def test_exit_backup_restores_wal_commit_without_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = ProfileStore(root)
            store.database.parent.mkdir(parents=True)
            writer = sqlite3.connect(store.database)
            try:
                writer.executescript('CREATE TABLE accounts(id INTEGER); CREATE TABLE characters(progress INTEGER);')
                writer.execute('PRAGMA journal_mode=WAL')
                writer.execute('PRAGMA wal_autocheckpoint=0')
                writer.execute('INSERT INTO characters VALUES(42)')
                writer.commit()
                self.assertTrue(store.database.with_name('dnf_a12.sqlite-wal').is_file())
                backup = store.backup('game-exit', parent=root / 'backups')
                copied = backup / 'dnf_a12.sqlite'
                self.assertEqual({p.name for p in backup.iterdir()}, {'dnf_a12.sqlite', 'COMPLETE.json', 'COMPLETE.txt'})
                with closing(sqlite3.connect(copied.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
                    self.assertEqual(db.execute('SELECT progress FROM characters').fetchone(), (42,))
                    self.assertEqual(db.execute('PRAGMA quick_check').fetchall(), [('ok',)])
                marker = json.loads((backup / 'COMPLETE.json').read_text(encoding='utf-8'))
                self.assertEqual(marker['databaseSha256'], hashlib.sha256(copied.read_bytes()).hexdigest())
            finally:
                writer.close()

    def test_bad_save_never_publishes_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = ProfileStore(root)
            store.database.parent.mkdir(parents=True)
            store.database.write_bytes(b'not a game save')
            with self.assertRaises(sqlite3.DatabaseError):
                store.backup('game-exit', parent=root / 'backups')
            self.assertEqual(store.database.read_bytes(), b'not a game save')
            self.assertEqual(list((root / 'backups').iterdir()), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
