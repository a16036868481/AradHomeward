"""Check missing acknowledgements without authorizing premature clears."""
import asyncio
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TRAINER = ROOT/'trainer'
if __name__ == '__main__' and len(sys.argv) > 1:
    candidate = Path(sys.argv[1])
    if candidate.is_dir() and (candidate/'bridge.py').is_file():
        TRAINER = Path(sys.argv.pop(1))
sys.path.insert(0, str(TRAINER))
import bridge
from dungeon_clear_recovery import DungeonClearRecovery


def dungeon(index=111):
    return struct.pack('<HBB2B', index, 3, 0, 3, 1) + bytes(10)


def room(template=61108, uid=200, kind=3, cell=(3, 1), count=1, map_id=13025):
    head = bytes(cell) + struct.pack('<IBBH', 123, 0, 1, map_id) + bytes((count,))
    record = struct.pack('<HIHHBBBB', 0, 0, uid, template, 51, kind, 0, 0)
    return head + record*count + bytes(6)


def death(uid=200):
    return struct.pack('<HBBBBI', uid, 0, 0, 255, 0, 0)


def pending(recovery):
    recovery.observe(28, dungeon())
    recovery.observe(29, room())
    recovery.observe(30, bytes(8))
    return recovery.observe(38, death())


class RecoveryStateTests(unittest.TestCase):
    def test_ambiguous_boss_id_never_authorizes_replay(self):
        for uid in (0, 200, 65535, 201):
            state = DungeonClearRecovery()
            state.observe(28, dungeon())
            roster = room(count=2)[:25] + room(template=123, kind=0, uid=uid)[11:]
            state.observe(29, roster)
            state.observe(30, bytes(8))
            self.assertEqual(state.observe(38, death()) is not None, uid == 201)

    def test_spine_normal_and_quest_maps_wait_for_committed_death(self):
        for map_id in (3818, 3819, 3820):
            with self.subTest(map_id=map_id):
                state = DungeonClearRecovery()
                state.observe(28, dungeon(25))
                state.observe(29, room(template=251, uid=1650, map_id=map_id))
                self.assertIsNone(state.observe(38, death(1650)))
                state.observe(30, bytes(8))
                self.assertIsNone(state.observe(38, death(1649)))
                self.assertIsNone(state.observe(42, death(1650)))
                ticket = state.observe(38, death(1650))
                self.assertIsNotNone(ticket)
                self.assertEqual(state.consume(ticket), 1650)
                self.assertIsNone(state.consume(ticket))

    def test_spine_never_crosses_map_dungeon_or_template(self):
        for index, map_id, template in ((25, 3821, 251), (25, 3817, 251), (25, 3818, 250),
                                        (25, 13025, 61108), (111, 3819, 251), (26, 3820, 251)):
            state = DungeonClearRecovery()
            state.observe(28, dungeon(index))
            state.observe(29, room(template=template, map_id=map_id))
            state.observe(30, bytes(8))
            self.assertIsNone(state.observe(38, death()))

    def test_spine_revisit_and_normal_check_cancel_delayed_recovery(self):
        for opcode, body in ((29, bytes(12)), (31, bytes(4)), (127, struct.pack('<BBHI', 1, 1, 200, 0))):
            state = DungeonClearRecovery()
            state.observe(28, dungeon(25))
            state.observe(29, room(template=251, map_id=3820))
            state.observe(30, bytes(8))
            ticket = state.observe(38, death())
            self.assertIsNotNone(ticket)
            state.observe(opcode, body)
            self.assertIsNone(state.consume(ticket))

    def test_waits_for_committed_server_boss_death(self):
        recovery = DungeonClearRecovery()
        recovery.observe(28, dungeon()); recovery.observe(29, room())
        self.assertIsNone(recovery.consume(None))
        self.assertIsNone(recovery.observe(38, death()))
        recovery.observe(30, bytes(8))
        self.assertIsNone(recovery.observe(38, death(201)))
        ticket = recovery.observe(38, death())
        self.assertIsNotNone(ticket)
        self.assertEqual(recovery.consume(ticket), 200)
        self.assertIsNone(recovery.consume(ticket))

    def test_normal_boss_ack_suppresses_recovery(self):
        recovery = DungeonClearRecovery(); ticket = pending(recovery)
        recovery.observe(127, struct.pack('<BBHI', 1, 1, 200, 0))
        self.assertIsNone(recovery.consume(ticket))

    def test_clear_suppresses_pending_ack(self):
        recovery = DungeonClearRecovery(); ticket = pending(recovery)
        recovery.observe(31, bytes(4))
        self.assertIsNone(recovery.consume(ticket))

    def test_room_and_run_changes_invalidate_old_death(self):
        for opcode, body in ((29, room(cell=(2, 1))), (28, dungeon()), (28, dungeon(12))):
            with self.subTest(opcode=opcode, body=body[:6]):
                recovery = DungeonClearRecovery(); ticket = pending(recovery)
                recovery.observe(opcode, body)
                self.assertIsNone(recovery.consume(ticket))

    def test_other_dungeons_bosses_and_extra_bosses_are_unchanged(self):
        for header, body in ((dungeon(12), room()), (dungeon(), room(template=900)),
                             (dungeon(), room(kind=0)), (dungeon(), room(count=2))):
            with self.subTest(header=header[:2], room=body[:11]):
                recovery = DungeonClearRecovery()
                recovery.observe(28, header); recovery.observe(29, body); recovery.observe(30, bytes(8))
                self.assertIsNone(recovery.observe(38, death()))

    def test_truncated_or_revisited_room_does_not_authorize_recovery(self):
        for body in (room()[:12], room()[:-7], bytes((3, 1))+bytes(10)):
            recovery = DungeonClearRecovery(); recovery.observe(28, dungeon())
            recovery.observe(29, body); recovery.observe(30, bytes(8))
            self.assertIsNone(recovery.observe(38, death()))

    def test_duplicate_death_and_rejected_ack_do_not_duplicate_command(self):
        recovery = DungeonClearRecovery(); ticket = pending(recovery)
        self.assertIsNone(recovery.observe(38, death()))
        recovery.observe(127, bytes((0, 21)))
        self.assertEqual(recovery.consume(ticket), 200)
        self.assertIsNone(recovery.observe(38, death()))


class Writer:
    def __init__(self):
        self.frames = []

    def write(self, data):
        self.frames.append(data)

    async def drain(self):
        pass


class SessionRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def session(self):
        session = bridge.Session(None, None, Writer(), 12345)
        session.account_id, session.character_id, session.actor_id = 7, 11, 6
        session.in_dungeon = True
        session.server_writer = Writer()
        return session

    async def test_native_boss_check_uses_authenticated_actor_and_sequence_once(self):
        session = self.session(); session.seq = 42
        ticket = pending(session.clear_recovery)
        with patch.object(DungeonClearRecovery, 'DELAY_SECONDS', 0):
            await session.recover_boss_clear(ticket)
            await session.recover_boss_clear(ticket)
        self.assertEqual(len(session.server_writer.frames), 1)
        frame = session.server_writer.frames[0]
        self.assertEqual(struct.unpack_from('<BH', frame), (1, 127))
        self.assertEqual(struct.unpack_from('<H', frame, 11)[0], 42)
        self.assertEqual(bridge.aes(frame[13:])[:8], struct.pack('<HHI', 6, 200, 0))
        self.assertEqual(session.seq, 43)
        self.assertTrue(session.injecting)

    async def test_closed_or_unselected_or_town_session_never_sends(self):
        for field, value in (('closed', True), ('account_id', 0), ('character_id', 0),
                             ('actor_id', 0), ('actor_id', 65535), ('in_dungeon', False)):
            with self.subTest(field=field, value=value):
                session = self.session(); ticket = pending(session.clear_recovery)
                setattr(session, field, value)
                with patch.object(DungeonClearRecovery, 'DELAY_SECONDS', 0):
                    await session.recover_boss_clear(ticket)
                self.assertEqual(session.server_writer.frames, [])

    async def test_disconnect_cancels_delayed_recovery(self):
        session = self.session(); ticket = pending(session.clear_recovery)
        with patch.object(DungeonClearRecovery, 'DELAY_SECONDS', 10):
            task = asyncio.create_task(session.recover_boss_clear(ticket))
            session.clear_recovery_task = task
            await asyncio.sleep(0)
            session.close_commands()
            await task
        self.assertEqual(session.server_writer.frames, [])
        self.assertIsNone(session.clear_recovery_task)

    async def test_normal_complete_server_sequence_is_forwarded_without_replay(self):
        session = self.session(); reader = asyncio.StreamReader(); session.server_reader = reader
        packets = ((28, dungeon()), (29, room()), (30, bytes(8)), (38, death()),
                   (127, struct.pack('<BBHI', 1, 1, 200, 0)), (31, bytes(4)))
        encoded = b''.join(bridge.notification(opcode, body) for opcode, body in packets)
        reader.feed_data(encoded); reader.feed_eof()
        with self.assertRaises(asyncio.IncompleteReadError):
            await session.from_server()
        await asyncio.sleep(0)
        self.assertEqual(b''.join(session.writer.frames), encoded)
        self.assertEqual(session.server_writer.frames, [])
        session.close_commands()


if __name__ == '__main__':
    unittest.main()
