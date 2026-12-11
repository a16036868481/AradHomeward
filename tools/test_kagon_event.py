import sqlite3
import struct
import sys
import tempfile
import unittest
import zlib
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'trainer'), str(ROOT / 'setup' / 'portable')]
import kagon_event
from fix_gift_packages import Pvf, decrypt, encrypt, replace_scripts, script_path_number


class KagonEventTests(unittest.TestCase):
    def test_legacy_gift_progress_moves_once_and_completion_wins(self):
        with closing(sqlite3.connect(':memory:')) as db, db:
            db.executescript('''
                CREATE TABLE character_quests(character_id,quest_id,progress,PRIMARY KEY(character_id,quest_id));
                CREATE TABLE character_completed_quests(character_id,quest_id,PRIMARY KEY(character_id,quest_id));
                INSERT INTO character_quests VALUES(1,24000,7),(2,24000,8),(3,24000,9),(1,24003,5);
                INSERT INTO character_completed_quests VALUES(2,24000),(4,24000);
            ''')
            for _ in range(2):
                kagon_event.migrate_gift(db, 1, 3)
                kagon_event.migrate_gift(db, 2, 5)
                kagon_event.migrate_gift(db, 3, 0)
            self.assertEqual(sorted(db.execute('SELECT * FROM character_quests')),
                             [(1,24003,5),(1,24017,7),(3,24000,9)])
            self.assertEqual(sorted(db.execute('SELECT * FROM character_completed_quests')),
                             [(2,24019),(4,24000)])
            self.assertEqual(len(kagon_event.QUESTS), 21)

    def test_schedule_boundaries_and_explicit_close(self):
        with closing(sqlite3.connect(':memory:')) as db, db:
            self.assertFalse(kagon_event.is_open(db, 0))
            kagon_event.set_activity(db, {'enabled': True, 'start': 10, 'end': 20})
            self.assertEqual(kagon_event.activity_row(db)['event_type'], kagon_event.EVENT_ID)
            self.assertFalse(kagon_event.is_open(db, 9))
            self.assertTrue(kagon_event.is_open(db, 10))
            self.assertTrue(kagon_event.is_open(db, 19))
            self.assertFalse(kagon_event.is_open(db, 20))
            for bad in ({'enabled': True, 'start': 20, 'end': 20},
                        {'enabled': True, 'start': True}, {'enabled': 'false'}):
                with self.assertRaises(ValueError):
                    kagon_event.set_activity(db, bad)
            self.assertEqual(kagon_event.schedule(db), (10, 20))
            kagon_event.set_activity(db, {'enabled': False})
            self.assertIsNone(kagon_event.activity_row(db))
            kagon_event.set_activity(db, {'enabled': True})
            self.assertTrue(kagon_event.is_open(db, 100000))

    def test_filter_retains_unrelated_quests_order_and_native_trailer(self):
        quests = (777, kagon_event.GIFT_QUEST, 104, min(kagon_event.EXCHANGES))
        packet = struct.pack('<BH4H', 25, len(quests), *quests) + b'\x73\x55\0\0'
        self.assertEqual(kagon_event.quest_list(packet), quests)
        self.assertIsNone(kagon_event.quest_list(packet[:-1]))
        self.assertEqual(kagon_event.hide_quests(packet, quests),
                         struct.pack('<BH2H', 25, 2, 777, 104) + packet[-4:])

    def test_new_script_is_indexed_by_native_path_number(self):
        rows = ((0x5539F699, b'quest/quest.lst'), (0x768AA5BD, b'string.lst'))
        body = bytearray()
        tree = bytearray()
        for number, name in rows:
            key = zlib.crc32(b'data', number)
            tree += struct.pack('<2I', number, len(name)) + name
            tree += struct.pack('<3I', 4, key, len(body))
            body += encrypt(b'data', key)
        tree += bytes(4 + (-len(tree) % 4))
        key = zlib.crc32(tree, len(rows))
        header = struct.pack('<5I', 0, 1, len(tree), key, len(rows))
        name = 'quest/kagon/1.qst'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Script.pvf'
            path.write_bytes(header + encrypt(tree, key) + body)
            path.write_bytes(replace_scripts(Pvf(path), {'string.lst': b'new strings'},
                                             {name: b'new quest'}))
            result = Pvf(path)
            self.assertEqual(result.read(name), b'new quest')
            self.assertEqual(result.read('quest/quest.lst'), b'data')
            self.assertEqual(result.read('string.lst'), b'new strings')
            size, key, count = struct.unpack_from('<3I', result.data, 8)
            tree = decrypt(result.data[20:20 + size], key)
        numbers = []
        position = 0
        for _ in range(count):
            number, length = struct.unpack_from('<2I', tree, position)
            numbers.append(number)
            position += 20 + length
        self.assertEqual(script_path_number(name.encode('ascii')), 0x65B1A05C)
        self.assertEqual(numbers, [0x5539F699, 0x65B1A05C, 0x768AA5BD])


if __name__ == '__main__':
    unittest.main()
