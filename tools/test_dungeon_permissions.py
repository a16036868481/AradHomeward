"""Native permission updates must not reduce the GM difficulty selector."""
from pathlib import Path
import struct
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'trainer'))
from dungeon_permissions import visible_permissions

def notice(rows,trailer=b'\0'*4):
    return struct.pack('<H',len(rows))+b''.join(struct.pack('<HB',*row) for row in rows)+trailer

class DungeonPermissionTests(unittest.TestCase):
    def test_first_clear_does_not_lower_a_gm_selector(self):
        self.assertEqual(visible_permissions(notice([(7,1)]),True),notice([(7,3)]))
    def test_non_gm_earned_unlocks_are_unchanged(self):
        body=notice([(2,1),(7,2),(10,3)])
        self.assertEqual(visible_permissions(body,False),body)
    def test_all_gm_rows_keep_ids_order_and_trailer(self):
        body=notice([(7,0),(2,2),(98,3)],b'opaque')
        self.assertEqual(visible_permissions(body,True),notice([(7,3),(2,3),(98,3)],b'opaque'))
    def test_empty_initial_roster_keeps_framing(self):
        self.assertEqual(visible_permissions(notice([]),True),notice([]))
    def test_malformed_or_unknown_rows_pass_through(self):
        for body in (b'',b'\1',b'\1\0\7',notice([(0,1)]),notice([(7,4)])):
            with self.subTest(body=body):self.assertEqual(visible_permissions(body,True),body)

if __name__=='__main__':unittest.main()
