"""Regression tests for the shared warehouse on both portable runtimes."""
import asyncio
import copy
import json
from pathlib import Path
import sqlite3
import struct
import sys
import threading
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
import account_vault as vault
import bridge
import test_account_vault as storage


class PlacementTests(unittest.TestCase):
    def test_stock_index_loads_without_decoding_script_archive(self):
        source = json.loads(vault._RULES.read_bytes())
        with patch.object(vault, 'file_digest', return_value=source['serverSha256']), \
                patch.object(vault, 'script_definitions', side_effect=AssertionError):
            rules = vault.load_definitions(None, vault._RULES)
        self.assertEqual(len(rules), 31475)
        self.assertEqual(rules[3188], (0, 73, 104, 1000000))
        self.assertEqual(rules[3600], (0, 137, 168, 1000000))
        self.assertEqual(rules[15651], (0, 9, 40, 1))

    def test_custom_script_uses_its_own_rules_and_canonical_names(self):
        with patch.object(vault, 'file_digest', return_value='custom'), patch.object(vault, 'Pvf') as archive:
            src = {
                'equipment/equipment.lst': b'',
                'stackable/stackable.lst': b'3188 ' + bytes([96]) + b'Mat\\Test.StK' + bytes([96]),
                'stackable/mat/test.stk': b'[stackable type] ' + bytes([96]) + b'[material]' + bytes([96]) +
                                          b'\n[stack limit] 300',
            }
            archive.return_value.entries = src
            archive.return_value.read.side_effect = src.__getitem__
            self.assertEqual(vault.load_definitions('custom', vault._RULES), {3188: (0, 73, 104, 300)})

    def test_bad_or_overlapping_ranges_cannot_route_to_equipped_slots(self):
        for rows in ([], [[1, 3, 0, 0, 8, 100]], [[1, 2, 0, 9, 40, 1], [2, 5, 0, 41, 72, 100]]):
            with self.assertRaises(ValueError):
                vault.expand_ranges(rows)


class WarehouseTests(unittest.TestCase):
    def setUp(self):
        self.f = storage.VaultTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()

    def test_automatic_put_in_finds_legacy_stack_beyond_a_hole(self):
        f = self.f
        f.store_item(1, 0, 105, 1001, 35)
        f.store_item(1, 0, 106, 1001, 5)
        f.move(1, 1, 0, 105, 1001, 35, 2, 4)
        with f.store.connect() as db:
            row = vault.account_rows(db, 1)[4]
            row['placement'][3] = 35
            vault.put(db, 1, 4, row)
        self.assertEqual(f.move(1, 1, 0, 106, 1001, 5, 2, 0), (2, 4, 5))
        with f.store.connect() as db:
            stash = vault.account_rows(db, 1)
            self.assertEqual(list(stash), [4])
            self.assertEqual(vault.count(stash[4]), 40)
            self.assertEqual(stash[4]['placement'][3], 5000)
        f.store_item(2, 0, 115, 1001, 2)
        self.assertEqual(f.move(1, 2, 2, 4, 1001, None, 0, 65535), (0, 115, 40))
        with f.store.connect() as db:
            self.assertEqual(db.execute('SELECT item_count FROM character_items WHERE character_id=2').fetchone()[0], 42)
            self.assertFalse(vault.account_rows(db, 1))

    def test_manual_targets_full_stacks_and_locks_remain_separate(self):
        f = self.f
        for slot, amount in [(105, 4999), (106, 5), (107, 3), (108, 1)]:
            f.store_item(1, 0, slot, 1001, amount)
        with f.store.connect() as db:
            db.execute('INSERT INTO character_item_locks VALUES(1,0,108,0)')
        for slot, amount, target in [(105, 4999, 1), (106, 5, 0), (107, 3, 8), (108, 1, 65535)]:
            f.move(1, 1, 0, slot, 1001, amount, 2, target)
        with f.store.connect() as db:
            rows = vault.account_rows(db, 1)
            self.assertEqual({k: vault.count(v) for k, v in rows.items()}, {0: 5, 1: 4999, 2: 1, 8: 3})
            self.assertEqual(rows[2]['lock'], 0)

    def test_invalid_packet_data_never_replaces_the_stash(self):
        f = self.f
        f.store_item(1, 0, 9, 1000)
        f.store_item(1, 1, 5, 1002, sockets=bytes(range(30)))
        f.move(1, 1, 0, 9, 1000, 1, 2, 0)
        f.move(1, 1, 1, 5, 1002, 1, 2, 1)
        with f.store.connect() as db:
            db.execute('ALTER TABLE character_items ADD quality_seed INTEGER NOT NULL DEFAULT -1')
            for slot, row in vault.account_rows(db, 1).items():
                row['item']['quality_seed'] = -1
                vault.put(db, 1, slot, row)
            state = vault.portable_vault(db, 1)
            incomplete = copy.deepcopy(state)
            del incomplete['slots'][0][1]['item']['enhance_value']
            with self.assertRaises(vault.VaultError):
                vault.restore_vault(db, 1, incomplete)
            self.assertEqual(vault.portable_vault(db, 1), state)
            for field, value in [('quality_seed', None), ('quality_seed', -2), ('enhance_value', -10),
                                 ('enhance_value', 65536), ('item_count', 1 << 32), ('sealed', 2),
                                 ('avatar_sockets', '00'), ('avatar_sockets', 'xz')]:
                other = copy.deepcopy(state)
                other['slots'][0][1]['item']['enhance_value'] = 0
                other['slots'][1][1]['item'][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(vault.VaultError):
                    vault.restore_vault(db, 1, other)
                self.assertEqual(vault.portable_vault(db, 1), state)

    def test_corrupt_companion_and_incomplete_feed_are_rejected(self):
        f = self.f
        with f.store.connect() as db:
            db.execute('DROP TABLE creature_feed_effects')
            db.execute('CREATE TABLE creature_feed_effects(creature_uid INTEGER PRIMARY KEY, expires_at_ms INTEGER, '
                       'charge_rate INTEGER NOT NULL)')
            uid = db.execute('INSERT INTO character_creatures(character_id,item_key,level,stomach) '
                             'VALUES(1,1003,25,41.5)').lastrowid
            db.execute('INSERT INTO creature_feed_effects VALUES(?,123,6)', (uid,))
        f.store_item(1, 7, 9, 1003, pet=uid)
        f.move(1, 1, 7, 9, 1003, 1, 2, 0)
        with f.store.connect() as db:
            state = vault.portable_vault(db, 1)
            for key, field, bad in [('pet', 'item_key', 1000), ('pet', 'stomach', -1), ('pet', 'level', 0),
                                    ('feed', 'charge_rate', None)]:
                other = copy.deepcopy(state)
                child = other['slots'][0][1][key]
                if bad is None:
                    del child[field]
                else:
                    child[field] = bad
                with self.subTest(field=field), self.assertRaises(vault.VaultError):
                    vault.restore_vault(db, 1, other)
                self.assertEqual(vault.portable_vault(db, 1), state)


class PendingMoveTests(unittest.IsolatedAsyncioTestCase):
    async def test_cold_lookup_yields_and_rechecks_character_and_view_before_write(self):
        for change in ('character', 'selection', 'dungeon', 'view', 'closed'):
            s = bridge.Session(None, None, None, 7010)
            s.character_id, s.account_id, s.shared_vault = 7, 4, True
            s.send_to_client = AsyncMock()
            body = struct.pack('<BHIIBHI', 0, 73, 3188, 5, 2, 0, 0)
            started = asyncio.Event()
            resume = threading.Event()
            loop = asyncio.get_running_loop()
            main = threading.get_ident()

            def cold(key):
                self.assertNotEqual(main, threading.get_ident())
                loop.call_soon_threadsafe(started.set)
                self.assertTrue(resume.wait(5))

            with self.subTest(change=change), patch.object(vault, 'definition', side_effect=cold), \
                    patch.object(bridge, 'connect_db') as db:
                task = asyncio.create_task(s.handle_vault_command(bridge.MOVE_ITEMSPACE, body, False))
                try:
                    await asyncio.wait_for(started.wait(), 3)
                    db.assert_not_called()
                    if change == 'character':
                        s.character_id += 1
                    elif change == 'selection':
                        s.item_commands_done = asyncio.Event()
                    elif change == 'dungeon':
                        s.in_dungeon = True
                    elif change == 'view':
                        s.vault_serial += 1
                    else:
                        s.closed = True
                finally:
                    resume.set()
                    await task
                db.assert_not_called()
                self.assertEqual(s.send_to_client.await_count, int(change in ('view', 'dungeon')))


class BusyWarehouseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.s = bridge.Session(None, None, None, 7010)
        self.s.character_id = self.s.account_id = 1
        self.s.send_to_client = AsyncMock()
        self.addCleanup(self.s.close_commands)
        self.switch = bridge.VAULT_MARKER + struct.pack('<IB', 77, 1)

    async def test_busy_selection_publishes_only_confirmed_view(self):
        s = self.s
        def read(db, *, view):
            self.assertEqual(view, (True, 77))
            self.assertEqual((s.shared_vault, s.vault_serial), (False, 0))
            return b'shared'
        busy = sqlite3.OperationalError('database is locked')
        with patch.object(bridge, 'connect_db', side_effect=[busy, MagicMock()]) as db, \
                patch.object(s, 'vault_inventory', side_effect=read):
            await s.select_vault(self.switch)
        self.assertEqual(db.call_count, 2)
        self.assertTrue(all(c.kwargs == {'timeout': 0} for c in db.call_args_list))
        self.assertEqual((s.shared_vault, s.vault_serial), (True, 77))
        s.send_to_client.assert_awaited_once_with(b'shared', warehouse=s.vault_context())

    async def test_failed_selection_keeps_original_view_and_allows_retry(self):
        s = self.s
        for message, attempts in [('no such table: items', 1), ('database is locked', 8)]:
            with self.subTest(message=message), self.assertLogs(bridge.LOG, 'WARNING'), \
                    patch.object(bridge, 'connect_db', side_effect=sqlite3.OperationalError(message)) as db:
                await asyncio.wait_for(s.select_vault(self.switch), 5)
                self.assertEqual(db.call_count, attempts)
                s.send_to_client.assert_not_awaited()
                self.assertEqual((s.shared_vault, s.vault_serial), (False, 0))
        with patch.object(bridge, 'connect_db'), patch.object(s, 'vault_inventory', return_value=b'new'):
            await s.select_vault(bridge.VAULT_MARKER + struct.pack('<IB', 78, 1))
        self.assertEqual((s.shared_vault, s.vault_serial), (True, 78))
        s.send_to_client.assert_awaited_once_with(b'new', warehouse=s.vault_context())

    async def test_busy_write_rolls_back_before_retry(self):
        f = storage.VaultTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.store_item(1, 0, 9, 1000)
        f.move(1, 1, 0, 9, 1000, 1, 2, 4)
        s = self.s
        s.shared_vault = True
        original = vault.compact
        before = []

        def compact(db, account, character):
            before.append(list(vault.account_rows(db, account)))
            original(db, account, character)
            self.assertEqual(list(vault.account_rows(db, account)), [0])
            if len(before) == 1:
                raise sqlite3.OperationalError('database is locked')

        with patch.object(bridge, 'DB', f.store.database), patch.object(vault, 'compact', side_effect=compact), \
                patch.object(s, 'vault_inventory', return_value=b'new'):
            await s.handle_vault_command(bridge.SORT_ITEM, b'\2', False)
        self.assertEqual(before, [[4], [4]])
        with f.store.connect() as db:
            self.assertEqual(list(vault.account_rows(db, 1)), [0])
        s.send_to_client.assert_awaited_once_with(bridge.reply(bridge.SORT_ITEM, b'\1\2') + b'new',
                                                  warehouse=s.vault_context())

    async def test_stale_writes_cannot_resume_after_context_changes(self):
        for kind in ('move', 'sort', 'unlock'):
            for change in ('scene', 'serial', 'role', 'close'):
                s = bridge.Session(None, None, None, 7010)
                s.account_id = s.character_id = 1
                s.shared_vault = True
                s.send_to_client = AsyncMock()
                started = asyncio.Event()

                def busy(*, timeout):
                    started.set()
                    raise sqlite3.OperationalError('database table is locked')

                with self.subTest(kind=kind, change=change), patch.object(bridge, 'connect_db', side_effect=busy) as db, \
                        patch.object(vault, 'definition', return_value=None):
                    if kind == 'move':
                        body = struct.pack('<BHIIBHI', 0, 73, 3188, 1, 2, 0, 0)
                        action = s.handle_vault_command(bridge.MOVE_ITEMSPACE, body, False)
                    elif kind == 'sort':
                        action = s.handle_vault_command(bridge.SORT_ITEM, b'\2', False)
                    else:
                        action = s.shared_lock_reply(bridge.REQUEST_ITEM_UNLOCK, b'\2' + bytes(15), s.vault_context())
                    task = asyncio.create_task(action)
                    await asyncio.wait_for(started.wait(), 3)
                    if change == 'scene':
                        s.observe_scene(28, b'\1' + bytes(5))
                        s.in_dungeon = False
                    elif change == 'role':
                        s.reset_mail()
                        s.shared_vault = True
                    elif change == 'serial':
                        s.vault_serial += 1
                    else:
                        s.close_commands()
                    await task
                    db.assert_called_once_with(timeout=0)
                    if change in ('role', 'close'):
                        s.send_to_client.assert_not_awaited()
                    s.close_commands()

    async def test_pending_refresh_cancelled_on_departure(self):
        s = self.s
        for change in (s.reset_mail, lambda: s.observe_scene(28, b'\1' + bytes(5)), s.close_commands):
            s.shared_vault = True
            with patch.object(bridge, 'connect_db', side_effect=sqlite3.OperationalError('database is locked')) as db:
                self.assertEqual(s.refresh_shared_vault(locks=True, released=(2, 9)), b'')
                task = s.vault_refresh_task
                self.assertIsNotNone(task)
                change()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                db.assert_called_once_with(timeout=0)
            self.assertFalse(s.vault_releases)
            self.assertIsNone(s.vault_refresh_task)
            s.send_to_client.assert_not_awaited()

    async def test_queued_snapshot_rechecks_view_after_writer_unblocks(self):
        s = bridge.Session(None, None, MagicMock(), 7010)
        s.writer.drain = AsyncMock()
        s.character_id = s.account_id = 1
        s.shared_vault = True
        async with s.client_write_lock:
            queued = asyncio.create_task(s.send_to_client(b'old', warehouse=s.vault_context()))
            await asyncio.sleep(0)
            self.assertFalse(queued.done())
            s.vault_serial += 1
        await queued
        s.writer.write.assert_not_called()
        await s.send_to_client(b'new', warehouse=s.vault_context())
        s.writer.write.assert_called_once_with(b'new')


if __name__ == '__main__':
    unittest.main()
