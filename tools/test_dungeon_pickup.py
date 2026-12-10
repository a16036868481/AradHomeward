"""Preserve native pickup ownership while skipping uncontested rolls."""
import asyncio
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
import bridge


def pickup(dice, picker=40, winner=40, slot=49, flags=0):
    return struct.pack('<HH4BHHB', 16, picker, *dice, winner, slot, flags) + bytes(8)


class PickupTests(unittest.IsolatedAsyncioTestCase):
    def test_only_the_receiving_pickers_uncontested_roll_is_cleared(self):
        original = pickup((0, 91, 0, 0))
        self.assertEqual(bridge.skip_uncontested_pickup_roll(original, 40), pickup((0, 0, 0, 0)))

    def test_shared_roll_gold_and_other_recipients_pass_unchanged(self):
        one_roll = (0, 91, 0, 0)
        for body in (pickup((82, 91, 0, 0)), pickup(one_roll, picker=41),
                     pickup(one_roll, winner=41), pickup(one_roll, flags=1),
                     pickup(one_roll, slot=65535), pickup(one_roll)[:12],
                     pickup(one_roll) + bytes(12), pickup((120, 91, 0, 0))):
            with self.subTest(body=body):
                self.assertIs(bridge.skip_uncontested_pickup_roll(body, 40), body)

    async def test_bridge_changes_only_the_dice_bytes_in_a_dungeon(self):
        class Writer:
            def __init__(self):
                self.output = bytearray()

            def write(self, data):
                self.output.extend(data)

            async def drain(self):
                pass

        raw = pickup((82, 0, 0, 0))
        for in_dungeon in (False, True):
            writer = Writer()
            session = bridge.Session(None, None, writer, 12345)
            session.server_reader = asyncio.StreamReader()
            session.actor_id = 40
            session.in_dungeon = in_dungeon
            session.server_reader.feed_data(struct.pack('<BHI', 0, 39, 7+len(raw)) + raw.translate(bridge.ENC))
            session.server_reader.feed_eof()
            with self.assertRaises(asyncio.IncompleteReadError):
                await session.from_server()
            self.assertEqual(writer.output[7:].translate(bridge.DEC),
                             pickup((0, 0, 0, 0)) if in_dungeon else raw)


if __name__ == '__main__':
    unittest.main()
