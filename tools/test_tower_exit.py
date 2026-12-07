from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from tower_exit import EXIT_READY, RANKING, REWARDS, TowerExit


MENU = b'\1' + bytes(4)


class TowerExitTests(unittest.TestCase):
    def setUp(self):
        self.exit = TowerExit()
        self.exit.reset(active=True)

    def test_waits_for_native_menu_for_all_three_actions(self):
        for button in range(3):
            with self.subTest(button=button):
                self.exit.reset(active=True)
                self.exit.observe(RANKING, b'')
                self.exit.observe(REWARDS, b'')
                hover, confirm = bytes((2, button)), bytes((1, button))
                self.assertTrue(self.exit.defer(hover))
                self.assertTrue(self.exit.defer(confirm))
                self.assertEqual(self.exit.observe(EXIT_READY, MENU), (hover, confirm))
                self.assertFalse(self.exit.defer(confirm))
                self.assertEqual(self.exit.observe(EXIT_READY, MENU), ())

    def test_stores_latest_selection_and_only_first_click(self):
        self.exit.observe(REWARDS, b'')
        for action in (b'\2\0', b'\2\1', b'\1\1', b'\2\2', b'\1\2', b'\1\1'):
            self.assertTrue(self.exit.defer(action))
        self.assertEqual(self.exit.observe(EXIT_READY, MENU), (b'\2\1', b'\1\1'))

    def test_malformed_actions_and_ready_packets_do_not_trigger_transition(self):
        self.exit.observe(REWARDS, b'')
        for invalid in (b'', b'\1', b'\0\1', b'\1\3', b'\1\2\0'):
            self.assertFalse(self.exit.defer(invalid))
        self.assertTrue(self.exit.defer(b'\1\2'))
        for invalid in (b'', b'\1', b'\2' + bytes(4)):
            self.assertEqual(self.exit.observe(EXIT_READY, invalid), ())
        self.assertEqual(self.exit.observe(EXIT_READY, bytes(5)), (b'\1\2',))

    def test_does_not_reuse_a_request_after_changing_floors_or_leaving(self):
        for active in (False, True):
            with self.subTest(next_floor=active):
                self.exit.reset(active=True)
                self.exit.observe(RANKING, b'')
                self.assertTrue(self.exit.defer(b'\1\2'))
                self.exit.reset(active=active)
                self.assertEqual(self.exit.observe(EXIT_READY, MENU), ())
                self.assertFalse(self.exit.defer(b'\1\2'))

    def test_combat_and_other_dungeons_forward_native_requests(self):
        self.assertFalse(self.exit.defer(b'\1\2'))
        self.exit.reset()
        self.exit.observe(RANKING, b'')
        self.exit.observe(REWARDS, b'')
        self.assertFalse(self.exit.defer(b'\1\2'))


if __name__ == '__main__':
    unittest.main()
