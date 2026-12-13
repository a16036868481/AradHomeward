"""Regression tests for the relay. No game, accounts or on-disk saves needed."""
import asyncio
from pathlib import Path
import sqlite3
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
import bridge
from dungeon_clear_recovery import DungeonClearRecovery
from tower_exit import TowerExit

# Dungeon, map, cell, expected boss, companions in this specific room.
ROOMS = (
    (60, 11110, (4, 0), 56301, [61303]*3),
    (60, 11123, (5, 3), 61708, [61301]*2 + [61300]*3 + [61306]*2),
    (61, 11207, (1, 2), 56302, [61320]*7),
    (61, 11219, (0, 2), 56034, [61202]*7 + [61323]),
)


def start(layout, *, wrong_cell=False, duplicate=False, extra=False):
    dungeon, room, cell, boss, others = layout
    if wrong_cell:
        cell = (cell[0], cell[1]+1)
    info = struct.pack('<HBB2B', dungeon, 3, 0, *cell) + bytes(10)
    records = []
    for i, template in enumerate([boss] + others):
        uid = 91 if duplicate else 91+i
        kind = 3 if i == 0 or extra else 0
        records.append(struct.pack('<HIHHBBBB', 0, 0, uid, template, 51, kind, 0, 0))
    head = bytes(cell) + struct.pack('<IBBH', 123, 0, 1, room) + bytes([len(records)])
    return [(28, info), (29, head + b''.join(records[::-1]) + bytes(6)), (30, bytes(8))]


def killed(uid):
    return struct.pack('<HBBBBI', uid, 0, 0, 255, 0, 0)


class BossRoomTests(unittest.TestCase):
    def test_exact_roster_boss_first_or_last_one_check(self):
        for layout in ROOMS:
            for reverse in (False, True):
                with self.subTest(room=layout[1], reverse=reverse):
                    check = DungeonClearRecovery()
                    for frame in start(layout):
                        check.observe(*frame)
                    victims = list(range(91, 92 + len(layout[4])))
                    if reverse:
                        victims.reverse()
                    self.assertIsNone(check.observe(38, killed(999)))
                    for uid in victims[:-1]:
                        self.assertIsNone(check.observe(38, killed(uid)))
                        self.assertIsNone(check.observe(38, killed(uid)))
                    ticket = check.observe(38, killed(victims[-1]))
                    self.assertIsNotNone(ticket)
                    self.assertEqual(check.consume(ticket), 91)
                    self.assertIsNone(check.consume(ticket))
                    self.assertIsNone(check.observe(38, killed(91)))

    def test_repeated_room_hops_ignore_old_tickets(self):
        check = DungeonClearRecovery()
        previous = None
        for _ in range(250):
            for layout in ROOMS:
                for frame in start(layout):
                    check.observe(*frame)
                for uid in range(91, 92 + len(layout[4])):
                    ticket = check.observe(38, killed(uid))
                self.assertIsNotNone(ticket)
                self.assertIsNone(check.consume(previous))
                previous = ticket
        self.assertEqual(check.consume(previous), 91)

    def test_wrong_room_missing_or_duplicate_mobs_and_alternate_objectives(self):
        for layout in ROOMS:
            d, room, cell, boss, others = layout
            for inputs in (start(layout, wrong_cell=True), start(layout, duplicate=True),
                           start(layout, extra=True), start((d, room, cell, boss, others[1:])),
                           start((d, room, cell, boss, others[1:] + [999])),
                           start((d, room, cell, boss+1, others)), start((110, 13058, (3, 3), 61115, others))):
                check = DungeonClearRecovery()
                for frame in inputs:
                    check.observe(*frame)
                for uid in range(91, 92+len(others)):
                    self.assertIsNone(check.observe(38, killed(uid)))

    def test_native_success_or_reentry_during_mop_up_cancels_check(self):
        for layout in ROOMS:
            for event in ((127, struct.pack('<BBHI', 1, 1, 91, 0)), (31, bytes(4)),
                          (29, bytes(13)), start(layout)[0]):
                check = DungeonClearRecovery()
                for frame in start(layout):
                    check.observe(*frame)
                self.assertIsNone(check.observe(38, killed(91)))
                check.observe(*event)
                for uid in range(92, 92+len(layout[4])):
                    self.assertIsNone(check.observe(38, killed(uid)))


class Writer:
    def __init__(self):
        self.frames = []

    def write(self, packet):
        self.frames.append(packet)

    async def drain(self):
        pass


class StallTests(unittest.IsolatedAsyncioTestCase):
    def session(self, local=False):
        s = bridge.Session(bridge.Bridge() if local else None, None, Writer(), 7010, lambda scene: None)
        s.actor_id, s.character_id, s.account_id = 9, 12, 15
        s.server_writer = Writer()
        s.in_dungeon = True
        self.addCleanup(s.close_commands)
        return s

    async def send(self, s, *packets, client=False):
        reader = asyncio.StreamReader()
        reader.feed_data(b''.join(packets))
        reader.feed_eof()
        if client:
            s.reader = reader
        else:
            s.server_reader = reader
        with self.assertRaises(asyncio.IncompleteReadError):
            await (s.from_client() if client else s.from_server())

    async def test_missing_ready_cannot_consume_future_attempts(self):
        for local in (True, False):
            s = self.session(local)
            s.observe_scene(154, b'')
            with patch('tower_exit.time.monotonic', return_value=10):
                s.tower_exit.observe(156, b'')
                await self.send(s, bridge.command(75, b'\1\1', 0), client=True)
            self.assertFalse(s.server_writer.frames)
            with patch('tower_exit.time.monotonic', return_value=35):
                s.tower_exit.observe(157, b'')
                await self.send(s, bridge.command(75, b'\1\2', 1), client=True)
                await self.send(s, bridge.notification(158, b'\1'))
            self.assertEqual(s.server_writer.frames, [bridge.command(75, b'\1\2', 0)])

    async def test_outdated_hover_not_sent_for_a_different_button(self):
        tower = TowerExit()
        tower.reset(True)
        tower.observe(157, b'')
        tower.defer(b'\2\2')
        tower.defer(b'\1\0')
        self.assertEqual(tower.observe(158, bytes(5)), (b'\1\0',))

    async def test_exit_reader_can_deliver_reply_while_command_owns_lock(self):
        s = self.session()
        s.observe_scene(155, b'')
        s.tower_exit.observe(157, b'')
        s.tower_exit.defer(b'\1\2')
        s.seq = 65535
        future = asyncio.get_running_loop().create_future()
        s.pending[65] = future
        async with s.lock:
            await asyncio.wait_for(self.send(s, bridge.notification(158, b'\1'),
                                             bridge.reply(65, b'\1')), 0.5)
            self.assertEqual(future.result(), b'\1')
            self.assertFalse(s.server_writer.frames)
        await asyncio.sleep(0)
        self.assertEqual(s.server_writer.frames, [bridge.command(75, b'\1\2', 65535)])
        self.assertEqual(s.seq, 0)

    async def test_floor_change_cancels_blocked_selection(self):
        s = self.session()
        s.observe_scene(154, b'')
        s.tower_exit.observe(156, b'')
        s.tower_exit.defer(b'\1\0')
        async with s.lock:
            await asyncio.wait_for(self.send(s, bridge.notification(158, b'\1'),
                                             bridge.notification(155, b'')), 0.5)
        await asyncio.sleep(0)
        self.assertFalse(s.server_writer.frames)

    async def test_menu_reply_does_not_block_buffered_packets_during_a_slow_drain(self):
        s = self.session()
        s.observe_scene(154, b'')
        s.tower_exit.observe(157, b'')
        s.tower_exit.defer(b'\1\1')
        release = asyncio.Event()
        writing = asyncio.Event()

        async def slow_drain():
            writing.set()
            await release.wait()

        s.server_writer.drain = slow_drain
        notice = bridge.notification(158, b'\1')
        followup = bridge.notification(30, b'')
        try:
            await asyncio.wait_for(self.send(s, notice, followup), 0.5)
            await asyncio.wait_for(writing.wait(), 0.5)
            self.assertEqual(s.writer.frames, [notice, followup])
            self.assertEqual(s.server_writer.frames, [bridge.command(75, b'\1\1', 0)])
        finally:
            release.set()
            await asyncio.sleep(0)

    async def test_expired_or_superseded_click_never_replays(self):
        for newer in (False, True):
            s = self.session()
            s.observe_scene(154, b'')
            s.tower_exit.observe(157, b'')
            s.tower_exit.defer(b'\1\0')
            async with s.lock:
                await self.send(s, bridge.notification(158, b'\1'))
                if newer:
                    click = asyncio.create_task(self.send(s, bridge.command(75, b'\1\1', 0), client=True))
                    await asyncio.sleep(0)
                else:
                    s.tower_exit.deadline = 0
            await asyncio.sleep(0)
            if newer:
                await asyncio.wait_for(click, 0.5)
            expected = [bridge.command(75, b'\1\1', 0)] if newer else []
            self.assertEqual(s.server_writer.frames, expected)

    async def test_return_in_group_notice_clears_only_own_stale_state(self):
        for local in (True, False):
            s = self.session(local)
            s.death_state = 'confirmed'
            for body in (b'\2\5\0\0\x09\0\1', b'\2\5\0\0\x09', b'\1\5\0\0'):
                await self.send(s, bridge.notification(3, body))
                self.assertTrue(s.in_dungeon)
                self.assertEqual(s.death_state, 'confirmed')
            await self.send(s, bridge.notification(3, struct.pack('<BHBHB', 2, 5, 1, 9, 0)))
            self.assertFalse(s.in_dungeon)
            self.assertIsNone(s.death_state)

    async def test_other_scene_cancels_stale_clear(self):
        for opcode in (154, 155, 225, 226, 29):
            s = self.session()
            packets = start(ROOMS[0]) + [(38, killed(uid)) for uid in range(91, 95)]
            with patch.object(DungeonClearRecovery, 'DELAY_SECONDS', 0):
                await self.send(s, *(bridge.notification(*frame) for frame in packets))
                self.assertIsNotNone(s.clear_recovery_task)
                await self.send(s, bridge.notification(opcode, bytes(13)))
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                self.assertEqual(s.server_writer.frames, [])

    async def test_busy_companion_db_falls_back_to_unchanged_party_and_keeps_reading(self):
        s = self.session()
        peers = b'\2' + b''.join(struct.pack('<HIIHIBIB', who, 1, 1, 1, owner, 1, 1400, 0)
                                 for who, owner in ((9, 15), (11, 17)))
        packets = [bridge.notification(11, peers), bridge.notification(30, bytes(4))]
        with patch.object(bridge, 'connect_db', side_effect=sqlite3.OperationalError('database is locked')) as db:
            await self.send(s, *packets)
            self.assertLessEqual(db.call_args.kwargs['timeout'], 0.5)
        self.assertEqual(s.writer.frames, packets)


if __name__ == '__main__':
    unittest.main()
