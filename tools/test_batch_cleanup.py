"""Offline GM cleanup regression tests. No installed game or player save needed."""
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
import batch_cleanup as cleanup


class BatchCleanupTests(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE character_quests(character_id,quest_id,progress);
            CREATE TABLE character_completed_quests(character_id,quest_id);
            CREATE TABLE gm_web_quest_requests(character_id,quest_id,status);
            INSERT INTO character_quests VALUES (1,1,2),(1,2,3),(1,3,1),(1,4,0),(2,1,2);
            INSERT INTO character_completed_quests VALUES (1,3);
            INSERT INTO gm_web_quest_requests VALUES (1,4,0),(1,1,1);
            CREATE TABLE character_items(character_id,item_space,slot_index,item_key,item_count,
                                         lock_state,creature_uid,avatar_sockets);
            INSERT INTO character_items VALUES
              (1,0,0,80,12,0,0,x'01'),(1,0,1,80,3,0,0,NULL),(2,0,0,80,12,0,0,x'01'),
              (1,0,2,80,1,1,0,NULL),(1,0,3,80,1,0,3,NULL),(1,0,4,80,1,0,0,NULL),
              (1,0,5,80,1,0,0,NULL),(1,0,6,80,1,0,0,NULL),
              (1,2,0,80,5,0,0,NULL),(1,3,1,80,4,0,0,NULL);
            CREATE TABLE character_item_locks(character_id,item_space,slot_index,unlock_at);
            INSERT INTO character_item_locks VALUES (1,0,4,0),(1,0,5,4102444800),(1,0,6,1);
        """)
        self.q = cleanup.QUESTS
        self.b = cleanup.BAG
        self.raw = [dict(id=i, status='active' if i < 5 else 'available') for i in range(1, 6)]
        self.quests = [dict(questId=r['id'], deleteToken=r['deleteToken'])
                       for r in cleanup.reviewed_rows(db, self.q, 1, self.raw) if 'deleteToken' in r]
        bag = [dict(r) for r in db.execute('SELECT * FROM character_items WHERE character_id=1')]
        self.items = [dict(space=r['item_space'], slot=r['slot_index'], item=r['item_key'],
                           count=r['item_count'], deleteToken=r['deleteToken'])
                      for r in cleanup.reviewed_rows(db, self.b, 1, bag) if 'deleteToken' in r]

    def remove(self, kind, picks, role=1, check=lambda role: None):
        return cleanup.delete_batch(self.db, kind, dict(id=role, items=picks), check)['deleted']

    def reject(self, kind, picks, **kwargs):
        before = list(self.db.iterdump())
        with self.assertRaises(ValueError):
            self.remove(kind, picks, **kwargs)
        self.assertEqual(before, list(self.db.iterdump()))

    def test_only_active_unqueued_quests(self):
        self.assertEqual([1, 2], [r['questId'] for r in self.quests])
        self.assertNotIn('deleteToken', self.raw[0])
        self.assertEqual(2, self.remove(self.q, self.quests))
        self.assertEqual([(1,3),(1,4),(2,1)], [tuple(r) for r in self.db.execute(
            'SELECT character_id,quest_id FROM character_quests')])
        self.assertEqual((1,3), tuple(self.db.execute('SELECT * FROM character_completed_quests').fetchone()))
        self.reject(self.q, self.quests)

    def test_distinct_stacks_protected_slots_and_expired_lock(self):
        self.assertEqual([0,1,6], [r['slot'] for r in self.items])
        self.assertEqual(3, self.remove(self.b, self.items))
        self.assertEqual([(2,0,0),(1,0,2),(1,0,3),(1,0,4),(1,0,5),(1,2,0),(1,3,1)],
                         [tuple(r) for r in self.db.execute('SELECT character_id,item_space,slot_index FROM character_items')])
        self.reject(self.b, self.items)

    def test_stale_stack_or_wrong_count(self):
        self.reject(self.b, [self.items[0], dict(self.items[1], count=4)])
        with self.db:
            self.db.execute("UPDATE character_items SET avatar_sockets=x'05' WHERE slot_index=1")
        self.reject(self.b, self.items)
        with self.db:
            self.db.execute("UPDATE character_items SET item_count=7 WHERE slot_index=0")
        self.reject(self.b, self.items[:1])

    def test_changed_quest_progress_and_pending_completion(self):
        with self.db:
            self.db.execute('UPDATE character_quests SET progress=4 WHERE quest_id=2')
        self.reject(self.q, self.quests)
        with self.db:
            self.db.execute('INSERT INTO gm_web_quest_requests VALUES (1,1,0)')
        self.reject(self.q, self.quests[:1])

    def test_cross_role_and_cross_space(self):
        self.reject(self.q, self.quests[:1], role=2)
        self.reject(self.b, self.items[:1], role=2)
        self.reject(self.b, [dict(self.items[0], space=2)])
        self.reject(self.q, [dict(self.quests[0], deleteToken=self.items[0]['deleteToken'])])

    def test_strict_input_limits(self):
        for kind, rows in [(self.b, self.items),(self.q, self.quests)]:
            for picks in ([], None, {}, [None], [rows[0]]*2, [rows[0]]*(cleanup.LIMITS[kind]+1),
                          [dict(rows[0], deleteToken='')], [dict(rows[0], deleteToken='零'*64)]):
                self.reject(kind, picks)
            self.reject(kind, rows, role=True)
        for field, value in [('space',False),('count',0),('item',1.0),('slot',-1),('slot',2**31)]:
            self.reject(self.b, [dict(self.items[0], **{field:value})])

    def test_new_lock_rolls_back_whole_batch(self):
        with self.db:
            self.db.execute('INSERT INTO character_item_locks VALUES (1,0,1,0)')
        self.reject(self.b, self.items)

    def test_late_failure_rolls_back_first_row(self):
        self.db.executescript("""CREATE TRIGGER reject_second BEFORE DELETE ON character_items
            WHEN OLD.slot_index=1 BEGIN SELECT RAISE(ABORT,'unavailable'); END;""")
        self.reject(self.b, self.items)

    def test_login_before_commit_rolls_back(self):
        checks = []
        def check(role):
            checks.append(role)
            if len(checks) == 2:
                raise ValueError(cleanup.OFFLINE)
        self.reject(self.q, self.quests, check=check)
        self.assertEqual(checks, [1,1])

    def test_pending_online_or_unavailable_roster_blocks_deletion(self):
        bridge = SimpleNamespace(sessions=[])
        ok = dict(available=True, items=[dict(character_id=2)])
        cleanup.ensure_offline(1, bridge, lambda _: ok)
        for result in [None, {}, dict(available='yes', items=[]), dict(available=True,items=[{}]),
                       dict(available=True,items=[dict(character_id=1)])]:
            with self.assertRaises(ValueError):
                cleanup.ensure_offline(1, bridge, lambda _: result)
        for current, pending in [(1,0),(0,1)]:
            bridge.sessions = [SimpleNamespace(closed=False, character_id=current, pending_character=pending)]
            with self.assertRaises(ValueError):
                cleanup.ensure_offline(1, bridge, lambda _: ok)

if __name__ == '__main__':
    unittest.main()
