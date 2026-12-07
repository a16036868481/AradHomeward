from contextlib import nullcontext
from pathlib import Path
import sqlite3
import struct
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from companion_doors import DOOR_ROLES, companion_door_roles

TAIL = b'\x12\x34\x56\x78'


def peer_notice(*peers):
    return bytes((len(peers),)) + b''.join(
        struct.pack('<HIIHIBIB', actor, 0x0100007f, 0x0100007f, 32000, account, 1, 1400, 0)
        for actor, account in peers
    ) + TAIL


class CompanionDoorTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE characters(character_id INTEGER PRIMARY KEY, account_id INTEGER);
            CREATE TABLE ai_companion_characters(character_id INTEGER PRIMARY KEY, account_id INTEGER);
            INSERT INTO characters VALUES (1, 101), (2, 202), (3, 303), (4, 404), (5, 505);
            INSERT INTO ai_companion_characters VALUES (2, 202), (3, 303), (4, 404), (5, 515);
        """)

    def tag(self, body, actor=40, account=101):
        return companion_door_roles(body, actor, account, lambda: nullcontext(self.db))

    def check_mask(self, body, mask, actor=40, account=101):
        expected = body[:-4] + DOOR_ROLES + struct.pack('<HB', actor, mask) + TAIL
        self.assertEqual(self.tag(body, actor, account), expected)

    def test_three_companions_follow_one_player(self):
        self.check_mask(peer_notice((40, 101), (71, 202), (72, 303), (73, 404)), 0b1110)

    def test_two_real_players_are_kept_regardless_of_order(self):
        body = peer_notice((71, 202), (44, 505), (40, 101), (72, 303))
        self.check_mask(body, 0b1001)
        self.check_mask(body, 0b1001, actor=44, account=505)

    def test_a_missing_or_mismatched_character_cannot_mark_an_account(self):
        body = peer_notice((40, 101), (75, 515))
        self.assertEqual(self.tag(body), body)

    def test_solo_and_human_only_packets_are_unchanged(self):
        for body in (peer_notice((40, 101)), peer_notice((43, 505), (40, 101))):
            self.assertEqual(self.tag(body), body)

    def test_no_markers_for_another_party_or_unconfirmed_owner(self):
        body = peer_notice((50, 101), (71, 202))
        self.assertEqual(self.tag(body), body)
        self.assertEqual(self.tag(body, actor=50, account=999), body)

    def test_malformed_or_duplicate_peer_rows_are_unchanged(self):
        packets = (
            b'',
            peer_notice((40, 101), (71, 202))[:-1],
            peer_notice((40, 101), (40, 202)),
            peer_notice((40, 101), (71, 101)),
            peer_notice((40, 101), (65535, 202)),
        )
        for body in packets:
            with self.subTest(body=body):
                self.assertEqual(self.tag(body), body)


if __name__ == '__main__':
    unittest.main()
