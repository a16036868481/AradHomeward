"""Replays using isolated streams and an empty temporary SQLite database."""
import asyncio
from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

TRAINER = Path(__file__).resolve().parents[1] / 'trainer'
sys.path.insert(0, str(TRAINER))
import bridge
from market_view import MarketViewSettings, MerchantView
import test_session_lifecycle as peers
from test_dungeon_clear_recovery import dungeon, room, death
from test_market_view import identity, store


def select(session, character=7):
    session.observe_reply(4, struct.pack('<BIIH', 1, character, 0, 42))


def channel():
    session = bridge.Session(None, None, peers.Writer(), 7010)
    session.server_writer = peers.Writer()
    session.account_id = 3
    select(session)
    return session


def isolated_manager(root):
    import assets
    import item_grants
    trainer = root / 'trainer'
    game = root / 'DNF60_ACT12'
    trainer.mkdir()
    (game / 'ACT12_Server').mkdir(parents=True)
    (trainer / 'catalog.json').write_text('[]')
    (trainer / 'growth.json').write_text('{}')
    (game / 'ACT12_Server' / 'gm_careers.json').write_text('[]')
    spec = spec_from_file_location('test_local_manager', TRAINER / 'server.py')
    manager = module_from_spec(spec)
    manager.__file__ = str(trainer / 'server.py')
    with patch.object(assets, 'ROOT', root), patch.object(assets, 'GAME', game), \
            patch.object(assets, 'Npk', return_value=None), \
            patch.object(item_grants, 'load_grant_rules', return_value=({}, {}, {})):
        spec.loader.exec_module(manager)
    return manager


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.path = root / 'inventory.sqlite'
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                create table character_items(character_id integer, item_space integer, slot_index integer,
                    item_key integer, item_count integer, lock_state integer, serial integer);
                insert into character_items values (7,0,9,401,10,0,11), (7,0,10,401,80,0,12);
                create table character_mail(id integer, character_id integer, subject text,
                    claimed integer default 0, deleted integer default 0);
            """)
        change = patch.object(bridge, 'DB', self.path)
        change.start()
        self.addCleanup(change.stop)
        self.session = s = channel()
        self.addCleanup(s.close_commands)
        self.manager = m = isolated_manager(root)
        m.ITEMS = {401: dict(id=401, stackable=True, name='test', sendable=True)}
        m.require_session = lambda number: s
        m.role = lambda number: dict(character_id=number, account_id=3, gm_enabled=True, cargo_capacity=24)
        m.snapshot = Mock(return_value={'path': ''})
        m.record = Mock(return_value={})
        m.inventory_body = lambda *args: b'fixture'
        s.barrier, s.refresh, s.notify = AsyncMock(), AsyncMock(), AsyncMock()
        self.edit = dict(id=7, count=90, items=[dict(item=401, space=0, slot=n) for n in (9, 10)])
        self.grant = dict(id=7, items=[dict(id=401)])

    def counts(self):
        with bridge.connect_db() as db:
            return [r[0] for r in db.execute('select item_count from character_items order by slot_index')]

    def change_slot(self, key, amount):
        with bridge.connect_db() as db:
            db.execute('update character_items set item_key=?,item_count=?,serial=42 where slot_index=9',
                       (key, amount))

    async def test_rollback_never_overwrites_new_item(self):
        async def changed():
            self.change_slot(402, 56)
            raise ConnectionResetError()
        self.session.refresh = changed
        with self.assertRaises(ConnectionResetError):
            await self.manager.edit_inventory(self.edit)
        self.assertEqual(self.counts(), [56, 80])

    async def test_inventory_success(self):
        await self.manager.edit_inventory(self.edit)
        self.assertEqual(self.counts(), [90, 90])
        self.session.notify.assert_awaited_once()
        self.session.refresh.assert_awaited_once()


    async def test_replacement_with_same_item_key_is_not_edited(self):
        async def changed():
            self.change_slot(401, 64)
        self.session.barrier = changed
        with self.assertRaises(ValueError):
            await self.manager.edit_inventory(self.edit)
        self.assertEqual(self.counts(), [64, 80])

    async def test_rollback_does_not_revert_later_stack_change(self):
        async def changed():
            self.change_slot(401, 53)
            raise asyncio.TimeoutError()
        self.session.refresh = changed
        with self.assertRaises(asyncio.TimeoutError):
            await self.manager.edit_inventory(self.edit)
        self.assertEqual(self.counts(), [53, 80])

    async def test_rollback_on_cancellation(self):
        self.session.refresh.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.manager.edit_inventory(self.edit)
        self.assertEqual(self.counts(), [10, 80])

    async def test_duplicate_slot(self):
        self.edit['items'][1] = self.edit['items'][0]
        with self.assertRaises(ValueError):
            await self.manager.edit_inventory(self.edit)
        self.assertEqual(self.counts(), [10, 80])

    async def test_queued_role_changes_and_same_character_reentry(self):
        s, m = self.session, self.manager
        for target in (14, 7):
            for operation, arg in ((m.profile, {'id':7, 'gold':25}),
                                   (m.edit_inventory, self.edit), (m.give_items, self.grant)):
                select(s)
                async with s.operation_lock:
                    task = asyncio.create_task(operation(arg))
                    await asyncio.sleep(0)
                    self.assertFalse(task.done())
                    select(s, target)
                with self.assertRaises(ConnectionError):
                    await task
        self.assertEqual(self.counts(), [10, 80])
        s.barrier.assert_not_awaited()
        s.notify.assert_not_awaited()

    def insert_mail(self, endpoint, data):
        with bridge.connect_db() as db:
            db.execute('insert into character_mail (id,character_id,subject) values(17,7,?)',
                       (data['subject'],))

    async def test_manual_operation_before_auto_delivery(self):
        s, m = self.session, self.manager
        m.gm_api = Mock(side_effect=self.insert_mail)
        s.inject = AsyncMock(side_effect=lambda opcode, data: b'\1' + data)
        s.item_commands_done.clear()
        task = asyncio.create_task(m.give_items(self.grant))
        await asyncio.sleep(.02)
        m.gm_api.assert_not_called()
        s.item_commands_done.set()
        result = await task
        self.assertEqual((result['sent'], result['received'], result['cleaned']), (1, 1, 1))
        self.assertEqual([call.args[0] for call in s.inject.await_args_list], [98, 144])

    async def test_mismatched_mail_ack_never_deletes(self):
        s, m = self.session, self.manager
        m.gm_api = self.insert_mail
        s.inject = AsyncMock(return_value=b'\1' + struct.pack('<I',18))
        result = await m.give_items(self.grant)
        self.assertEqual((result['pending'], result['received'], result['cleaned']), (1, 0, 0))
        s.inject.assert_awaited_once_with(98, struct.pack('<I',17))

    async def test_role_switch_after_claim_leaves_mail_alone(self):
        s, m = self.session, self.manager
        m.gm_api = self.insert_mail
        async def switch(opcode, data):
            select(s, 8)
            return b'\1' + data
        s.inject = AsyncMock(side_effect=switch)
        result = await m.give_items(self.grant)
        self.assertEqual((result['received'], result['cleanupPending']), (1, 1))
        s.inject.assert_awaited_once()

    async def test_other_character_disconnect_does_not_undo_currency(self):
        peer = channel()
        select(peer, 8)
        peer.notify = AsyncMock(side_effect=ConnectionResetError())
        self.manager.BRIDGE.sessions.update((peer, self.session))
        await self.manager.notify_currency(self.session, dict(gold=1, revival_coins=2, win_points=3,
                                                              cera=4, account_id=3))
        self.assertEqual(self.session.notify.await_count, 2)
        peer.notify.assert_awaited_once()


class ContinuityTests(unittest.IsolatedAsyncioTestCase):
    relay = peers.ConnectionTests.relay_frames

    def setUp(self):
        self.s = channel()
        self.addCleanup(self.s.close_commands)

    async def enter(self):
        await self.relay(self.s, 'server', bridge.notification(28, dungeon()),
                         bridge.notification(29, room()), bridge.notification(30, bytes(8)))

    async def tower(self):
        await self.relay(self.s, 'server', bridge.notification(154, bytes(9)),
                         bridge.notification(156, b''))

    async def test_locked_tower_selection_never_crosses_scenes(self):
        s = self.s
        await self.tower()
        await self.relay(s, 'server', bridge.notification(158, b'\1'))
        click = bridge.command(75, b'\1\0', 0)
        async with s.lock:
            queued = asyncio.create_task(self.relay(s, 'client', click))
            await asyncio.sleep(0)
            await self.enter()
        await queued
        self.assertFalse(s.server_writer.frames)

    async def test_first_click_after_expired_tower_wait_passes(self):
        s = self.s
        await self.tower()
        self.assertTrue(s.tower_exit.waiting)
        s.tower_exit.deadline = 0
        click = bridge.command(75, b'\1\0', 0)
        await self.relay(s, 'client', click)
        self.assertEqual(s.server_writer.frames, [click])

    async def test_split_request_obsolete_after_load(self):
        s = self.s
        for opcode in (75, bridge.DIE_CHARACTER, bridge.MOVE_MAP):
            await self.enter()
            packet = bridge.command(opcode, bytes(4), 0)
            s.reader = asyncio.StreamReader()
            s.reader.feed_data(packet[:13])
            running = asyncio.create_task(s.from_client())
            await asyncio.sleep(0)
            await self.enter()
            count = len(s.writer.frames)
            s.reader.feed_data(packet[13:])
            s.reader.feed_eof()
            with self.assertRaises(asyncio.IncompleteReadError):
                await running
            self.assertFalse(s.server_writer.frames)
            self.assertIsNone(s.death_state)
            self.assertEqual(s.writer.frames[count:], [bridge.MOVE_MAP_DENIED] if opcode == 48 else [])

    async def test_short_notices_cannot_kill_actor_or_boss(self):
        s = self.s
        await self.enter()
        incomplete = [bridge.notification(op, struct.pack('<H', actor))
                      for op, actor in ((32, 42), (38, 200))]
        await self.relay(s, 'server', *incomplete)
        self.assertEqual(s.writer.frames[-2:], incomplete)
        self.assertIsNone(s.death_state)
        self.assertIsNone(s.clear_recovery.ticket)
        await self.relay(s, 'server', bridge.notification(32, struct.pack('<HB', 42, 0)),
                         bridge.notification(38, death()))
        self.assertEqual(s.death_state, 'confirmed')
        self.assertIsNotNone(s.clear_recovery.ticket)

    async def test_reselect_wakes_pending_mail(self):
        s = self.s
        task = asyncio.create_task(s.inject(98, struct.pack('<I', 23)))
        await asyncio.sleep(0)
        select(s)
        with self.assertRaises(ConnectionError):
            await asyncio.wait_for(task, .5)
        self.assertFalse(s.pending_mail)
        self.assertNotIn(98, s.pending)

    async def test_timeout_then_manual_retry(self):
        for opcode in (98, 144):
            for different in (False, True):
                s = self.s
                suffix = b'\0\0' if opcode == 144 else b''
                a = struct.pack('<I', 11) + suffix
                b = struct.pack('<I', 12 if different else 11) + suffix
                with patch.object(bridge, 'REPLY_TIMEOUT_SECONDS', .01):
                    with self.assertRaises(asyncio.TimeoutError):
                        await s.inject(opcode, a)
                await self.relay(s, 'client', bridge.command(opcode, b, 0))
                self.assertFalse(s.item_commands_done.is_set())
                manual = bridge.reply(opcode, b'\1' + b)
                s.writer.frames.clear()
                await self.relay(s, 'server', manual)
                self.assertEqual(s.writer.frames, [manual])
                self.assertTrue(s.item_commands_done.is_set())
                self.assertNotIn(opcode, s.pending)

    async def test_late_auto_reply_cannot_finish_new_manual_request(self):
        s = self.s
        a, b = struct.pack('<I',11), struct.pack('<I',12)
        with patch.object(bridge, 'REPLY_TIMEOUT_SECONDS', .01):
            with self.assertRaises(asyncio.TimeoutError):
                await s.inject(98, a)
        await self.relay(s, 'client', bridge.command(98, b, 0))
        await self.relay(s, 'server', bridge.reply(98, b'\1'+a))
        self.assertFalse(s.writer.frames)
        self.assertFalse(s.item_commands_done.is_set())
        manual = bridge.reply(98, b'\1'+b)
        await self.relay(s, 'server', manual)
        self.assertEqual(s.writer.frames, [manual])
        self.assertTrue(s.item_commands_done.is_set())

    async def test_mismatched_result_cannot_complete_live_helper(self):
        s = self.s
        key = struct.pack('<I', 21)
        task = asyncio.create_task(s.inject(98, key))
        await asyncio.sleep(0)
        await self.relay(s, 'server', bridge.reply(98, b'\1' + struct.pack('<I', 22)))
        self.assertFalse(task.done())
        await self.relay(s, 'server', bridge.reply(98, b'\1' + key))
        self.assertEqual(await asyncio.wait_for(task, .5), b'\1' + key)

    async def test_full_write_buffer_bounds_helper_wait_and_retains_early_ack(self):
        s = self.s
        s.server_writer.drain = asyncio.Event().wait
        with patch.object(bridge, 'REPLY_TIMEOUT_SECONDS', .03):
            async def write():
                async with s.lock:
                    return await s.inject(65, b'\0')
            task = asyncio.create_task(write())
            await asyncio.sleep(0)
            await self.relay(s, 'server', bridge.reply(65, b'\1early'))
            self.assertEqual(await asyncio.wait_for(task, .5), b'\1early')
            task = asyncio.create_task(write())
            done, _ = await asyncio.wait({task}, timeout=.5)
            self.assertIn(task, done)
            with self.assertRaises(asyncio.TimeoutError):
                await task
            self.assertFalse(s.lock.locked())

    async def test_stale_notify_behind_client_lock(self):
        s = self.s
        async with s.client_write_lock:
            task = asyncio.create_task(s.notify(14, bytes(12)))
            await asyncio.sleep(0)
            select(s, 11)
        with self.assertRaises(ConnectionError):
            await task
        self.assertFalse(s.writer.frames)

    async def test_optional_market_update_never_queues_across_map_load(self):
        s = self.s
        s.market_view = Mock()
        s.market_view.sync.return_value = [(6, bytes(2))]
        s.schedule_market_sync()
        task = s.market_task
        s.in_dungeon = True
        await task
        self.assertFalse(s.writer.frames)
        s.in_dungeon = False
        s.writer.drain = asyncio.Event().wait
        with patch.object(bridge, 'REPLY_TIMEOUT_SECONDS', .03):
            s.schedule_market_sync()
            task = s.market_task
            s.schedule_market_sync()
            self.assertIs(task, s.market_task)
            await asyncio.wait_for(task, .5)
        self.assertIsNone(s.market_task)
        self.assertFalse(s.client_write_lock.locked())
        self.assertEqual(s.writer.frames, [bridge.notification(6, bytes(2))])

    def test_actor_id_reuse_drops_previous_store(self):
        settings = MarketViewSettings(TRAINER.parent)
        settings.roster = {name: dict(categories=['bead']) for name in ('one', 'two')}
        view = MerchantView(settings)
        view.filter(2, identity(20, 'one') + bytes(4))
        view.filter(84, b'\1' + store(20, 'stale') + bytes(4))
        self.assertIn('store', view.actors[20])
        view.filter(2, identity(20, 'two') + bytes(4))
        self.assertNotIn('store', view.actors[20])


if __name__ == '__main__':
    unittest.main()
