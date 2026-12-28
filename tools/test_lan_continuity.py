"""Room progress stays bound to the active session even on slow disks and reconnects."""
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
import test_lan_room as network
import test_lan_save as saves
import lan_guest
import lan_save
import lan_room
import test_account_vault as storage
import account_vault as vault
from lan_save import HomeSave, SaveError, preference, restore, snapshot, snapshot_hash


class SaveOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.f = saves.PortableCharacterTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.remote = self.f.arrive(self.f.home)

    def test_late_writer_cannot_apply_after_reconnect(self):
        stale = self.remote.export()
        stale['character']['gold'] = 890
        newer = HomeSave(self.f.guest, self.f.source)
        host = self.f.arrive(newer)
        self.assertEqual(host.visit, self.remote.visit)
        with self.assertRaisesRegex(SaveError, 'lan_save_conflict'):
            self.f.home.apply(stale)
        newer.apply(host.export())

    def test_delayed_final_receipt_cannot_retire_new_home_writer(self):
        newer = HomeSave(self.f.guest, self.f.source)
        resumed = self.f.arrive(newer)
        with self.assertRaisesRegex(SaveError, 'lan_save_conflict'):
            self.f.home.finish()
        newer.apply(resumed.export())
        newer.verify()

    def test_host_rejects_old_ack_after_reconnect_to_same_visit(self):
        pending = snapshot_hash(self.remote.export())
        newer = self.f.arrive(HomeSave(self.f.guest, self.f.source))
        self.assertEqual(newer.visit, self.remote.visit)
        with self.f.host.connect() as db:
            db.execute('UPDATE characters SET gold=515 WHERE character_id=?', (newer.character,))
        current = snapshot_hash(newer.export())
        newer.acknowledge(current)
        with self.assertRaisesRegex(SaveError, 'lan_save_conflict'):
            self.remote.acknowledge(pending)
        with self.f.host.connect() as db:
            self.assertEqual(preference(db, newer.key)['received'], current)

    def test_reseed_rejects_previous_visit_export(self):
        with self.f.guest.connect() as db:
            db.execute('UPDATE characters SET gold=427 WHERE character_id=?', (self.f.source,))
        fresh = self.f.arrive(HomeSave(self.f.guest, self.f.source))
        self.assertNotEqual(fresh.visit, self.remote.visit)
        with self.assertRaisesRegex(SaveError, 'lan_save_conflict'):
            self.remote.export()
        self.assertEqual(fresh.export()['character']['gold'], 427)

    def test_incomplete_pet_or_inventory_preserves_the_entire_save(self):
        for missing in ('item_count', 'creature_uid', 'avatar_sockets', 'feed', 'level', 'gold'):
            with self.subTest(field=missing):
                state = self.remote.export()
                state['character']['gold'] = 3
                pet = next(iter(state['pets'].values()))
                if missing == 'gold':
                    del state['character'][missing]
                elif missing == 'level':
                    del pet['pet'][missing]
                elif missing == 'feed':
                    del pet[missing]
                else:
                    del state['tables']['character_items'][0][missing]
                    if missing == 'creature_uid':
                        state['pets'].clear()
                with self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
                    self.f.home.apply(state)
                self.f.home.verify()

    def test_absent_progress_sections_cannot_mix_two_snapshots(self):
        for missing in ('character_skills', 'character_completed_quests'):
            with self.subTest(table=missing):
                state = self.remote.export()
                del state['tables'][missing]
                state['character']['gold'] = 4
                with self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
                    self.f.home.apply(state)
                self.f.home.verify()

    def test_incomplete_visit_cannot_replace_host_character(self):
        state = self.remote.export()
        del state['tables']['character_skills'][0]['skill_level']
        state['character']['gold'] = 5
        before = self.remote.export()
        visit = '1' * 32 if self.remote.visit != '1' * 32 else '2' * 32
        with self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
            saves.HostedSave(self.f.host, self.f.login, self.f.player, self.f.home.name,
                             {'snapshot': state, 'visit': visit})
        self.assertEqual(self.remote.export(), before)

    def test_explicit_empty_sections_and_absent_effect_are_valid(self):
        state = self.remote.export()
        state['tables']['character_skills'] = []
        next(iter(state['pets'].values()))['feed'] = None
        self.f.home.apply(state)
        self.f.home.verify()
        with self.f.guest.connect() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM character_skills WHERE character_id=?',
                                         (self.f.source,)).fetchone())
            self.assertIsNone(db.execute('SELECT 1 FROM creature_feed_effects WHERE creature_uid=?',
                                         (self.f.pet,)).fetchone())
            self.assertEqual(db.execute('SELECT creature_uid FROM character_items WHERE character_id=?',
                                        (self.f.source,)).fetchone()[0], self.f.pet)

    def test_missing_inventory_cannot_orphan_pets(self):
        state = self.remote.export()
        del state['tables']['character_items']
        state['pets'] = {}
        with self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
            self.f.home.apply(state)
        with self.f.guest.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM character_creatures WHERE creature_uid=?',
                                        (self.f.pet,)).fetchone()[0], 1)

    def test_unreferenced_or_unknown_pets_rejected(self):
        for mode in ('missing', 'orphan', 'duplicate'):
            with self.subTest(mode=mode):
                state = self.remote.export()
                items = state['tables']['character_items']
                if mode == 'missing':
                    state['pets'].clear()
                elif mode == 'orphan':
                    items.clear()
                else:
                    items.append(dict(items[0], slot_index=12))
                with self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
                    self.f.home.apply(state)


class RoomFixture(unittest.IsolatedAsyncioTestCase):
    short_heartbeat = False

    async def asyncSetUp(self):
        self.f = saves.PortableCharacterTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.resources = AsyncExitStack()
        self.addAsyncCleanup(self.resources.aclose)
        if self.short_heartbeat:
            for module in (lan_room, lan_guest):
                self.resources.enter_context(patch.object(module, 'HEARTBEAT_INTERVAL', .075))
                self.resources.enter_context(patch.object(module, 'HEARTBEAT_TIMEOUT', .6))
        self.room, _, _, _ = await network.LanRoomTests.open_room(self, self.resources)
        self.guest = lan_guest.GuestConnection(self.room.profiles.root, self.room.invite)
        self.resources.push_async_callback(self.guest.close)
        await self.guest.join('Guest')
        self.host = self.room.guests[self.guest.ticket]
        self.host.portable = self.f.arrive(self.f.home)
        self.guest.home_save = self.f.home

    def set_host_gold(self, amount):
        with self.f.host.connect() as db:
            db.execute('UPDATE characters SET gold=? WHERE character_id=?', (amount, self.host.portable.character))


class SlowRoomTests(RoomFixture):
    short_heartbeat = True

    async def test_slow_write_does_not_lose_heartbeat_or_overlap(self):
        await self.finish_during_checkpoint(False)

    async def test_close_request_keeps_ticket_during_slow_save(self):
        await self.finish_during_checkpoint(True)

    async def finish_during_checkpoint(self, exceed_heartbeat):
        guest, host = self.guest, self.host
        self.set_host_gold(550)
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        release = threading.Event()
        apply = guest.home_save.apply

        def slow_write(state):
            loop.call_soon_threadsafe(started.set)
            if not release.wait(8):
                raise RuntimeError('write never released')
            apply(state)

        with patch.object(guest.home_save, 'apply', slow_write), \
                patch.object(guest, 'checkpoint', wraps=guest.checkpoint) as calls:
            closing = None
            watch = asyncio.create_task(guest.wait_for_room_loss())
            try:
                await asyncio.wait_for(started.wait(), 4)
                await asyncio.sleep(1.05)
                self.assertEqual(self.room.status()['guests'], 1)
                self.assertEqual(calls.call_count, 1)
                self.set_host_gold(910)
                closing = asyncio.create_task(self.room.close())
                if exceed_heartbeat:
                    # Once SAVE_CLOSE reaches the guest, it pauses heartbeats
                    # while awaiting the in-flight write and final receipt.
                    async def closing_requested():
                        while not (host.finishing and calls.call_count == 2):
                            await asyncio.sleep(.01)
                    await asyncio.wait_for(closing_requested(), 3)
                    await asyncio.sleep(1.1)
                    self.assertIn(guest.ticket, self.room.guests)
                    self.assertFalse(host.save_received.is_set())
                else:
                    await asyncio.sleep(.15)
                release.set()
                await asyncio.wait_for(asyncio.gather(watch, closing), 5)
                self.assertTrue(guest.final_saved)
                self.assertTrue(host.save_received.is_set())
                with self.f.guest.connect() as db:
                    self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?',
                                                (self.f.source,)).fetchone()[0], 910)
            finally:
                release.set()
                watch.cancel()
                await asyncio.gather(watch, return_exceptions=True)
                if closing is not None and not closing.done():
                    closing.cancel()
                    await asyncio.gather(closing, return_exceptions=True)


class RoomCheckpointTests(RoomFixture):
    async def test_confirmed_exit_does_not_import_older_host_backup(self):
        # Simulate restoring the host to the last checkpoint before the final reward.
        self.set_host_gold(513)
        self.assertIsNone(await self.guest.checkpoint())
        with self.f.host.connect() as db:
            earlier = preference(db, self.host.portable.key)
        self.set_host_gold(811)
        self.assertIsNone(await self.guest.checkpoint(final=True))
        self.set_host_gold(513)
        with self.f.host.connect() as db:
            lan_save.save_preference(db, self.host.portable.key, earlier)
        returning = HomeSave(self.f.guest, self.f.source)
        recovered = self.f.arrive(returning)
        returning.apply(recovered.export())
        with self.f.guest.connect() as db:
            self.assertEqual(snapshot(db, self.f.source)['character']['gold'], 811)
        self.assertNotEqual(recovered.visit, self.host.portable.visit)

    async def test_unconfirmed_final_preserves_recovery_visit(self):
        self.set_host_gold(717)
        with patch.object(self.host.portable, 'acknowledge', side_effect=sqlite3.OperationalError('busy')):
            self.assertEqual(await self.guest.checkpoint(final=True), 'lan_save_pending')
        self.set_host_gold(819)
        recovered = self.f.arrive(HomeSave(self.f.guest, self.f.source))
        self.assertEqual(recovered.visit, self.host.portable.visit)
        self.assertEqual(recovered.export()['character']['gold'], 819)

    async def test_unchanged_final_cannot_ack_local_edit(self):
        self.assertIsNone(await self.guest.checkpoint())
        with self.f.guest.connect() as db:
            db.execute('UPDATE characters SET gold=333 WHERE character_id=?', (self.f.source,))
        self.assertEqual(await self.guest.checkpoint(final=True), 'lan_save_conflict')
        self.assertFalse(self.guest.final_saved)
        self.assertFalse(self.host.save_received.is_set())

    async def test_incomplete_readback_gets_no_receipt_then_complete_retry_succeeds(self):
        self.set_host_gold(927)
        state = self.host.portable.export()
        del state['tables']['character_items'][0]['item_count']
        with patch.object(self.host.portable, 'export', return_value=state):
            self.assertEqual(await self.guest.checkpoint(final=True), 'lan_save_invalid')
        self.f.home.verify()
        self.assertEqual(self.guest.synced_hash, '')
        self.assertFalse(self.guest.final_saved)
        self.assertFalse(self.host.save_received.is_set())
        self.assertIsNone(await self.guest.checkpoint(final=True))
        await asyncio.wait_for(self.host.save_received.wait(), 2)
        self.assertTrue(self.guest.final_saved)
        with self.f.guest.connect() as db:
            self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?',
                                        (self.f.source,)).fetchone()[0], 927)

    async def test_no_success_before_commit_and_can_retry(self):
        self.set_host_gold(782)
        with patch.object(self.host.portable, 'acknowledge', side_effect=sqlite3.OperationalError('busy')):
            self.assertEqual(await self.guest.checkpoint(final=True), 'lan_save_pending')
        self.assertFalse(self.guest.final_saved)
        self.assertFalse(self.host.save_received.is_set())
        self.assertIsNone(await self.guest.checkpoint(final=True))
        self.assertTrue(self.guest.final_saved)
        await asyncio.wait_for(self.host.save_received.wait(), 2)
        expected = snapshot_hash(self.host.portable.export())
        with self.f.host.connect() as db:
            self.assertEqual(preference(db, self.host.portable.key)['received'], expected)

    async def test_never_ack_unknown_or_mismatched_state(self):
        original = self.guest.exchange

        async def incomplete(*args, **kwargs):
            reader, writer, reply = await original(*args, **kwargs)
            reply.pop('changed')
            return reader, writer, reply

        with patch.object(self.guest, 'exchange', incomplete):
            self.assertEqual(await self.guest.checkpoint(final=True), 'lan_save_invalid')
        self.assertFalse(self.guest.final_saved)
        self.assertFalse(self.host.save_received.is_set())


    async def test_final_rereads_progress_arriving_during_commit(self):
        apply = self.guest.home_save.apply
        updates = []

        def apply_with_late_progress(state):
            apply(state)
            updates.append(state['character']['gold'])
            if len(updates) == 1:
                self.set_host_gold(801)

        self.set_host_gold(734)
        with patch.object(self.guest.home_save, 'apply', apply_with_late_progress):
            self.assertIsNone(await self.guest.checkpoint(final=True))
        self.assertTrue(self.guest.final_saved)
        self.assertEqual(updates, [734, 801])
        with self.f.guest.connect() as db:
            self.assertEqual(db.execute('SELECT gold FROM characters WHERE character_id=?',
                                        (self.f.source,)).fetchone()[0], 801)

    async def test_previous_guest_without_receipt_can_save(self):
        reader, writer, reply = await self.guest.exchange('save', known='', final=True)
        try:
            state = await lan_guest.read_save(reader)
            self.assertEqual(snapshot_hash(state), reply['sha256'])
            self.assertFalse(reply.get('receipt'))
            writer.write(lan_room.SAVE_ACK)
            await writer.drain()
            await asyncio.wait_for(self.host.save_received.wait(), 2)
            self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b'')
        finally:
            await lan_room.close_writer(writer)

    async def test_no_final_ack_before_tunnels_finish(self):
        self.host.tunnels_closed.clear()
        try:
            with patch.object(self.host, 'finish', return_value=None):
                self.assertEqual(await self.guest.checkpoint(final=True), 'lan_save_pending')
            self.assertFalse(self.guest.final_saved)
            self.assertFalse(self.host.save_received.is_set())
        finally:
            self.host.tunnels_closed.set()

    async def test_previous_host_without_receipt_can_save(self):
        original = self.guest.exchange

        async def legacy(*args, **kwargs):
            kwargs.pop('receipt', None)
            reader, writer, reply = await original(*args, **kwargs)
            reply.pop('receipt', None)
            return reader, writer, reply

        with patch.object(self.guest, 'exchange', legacy):
            self.assertIsNone(await self.guest.checkpoint(final=True))
        await asyncio.wait_for(self.host.save_received.wait(), 2)
        self.assertTrue(self.guest.final_saved)
        self.f.home.verify()


class SharedStorageTests(unittest.TestCase):
    def setUp(self):
        self.v = storage.VaultTests()
        self.addCleanup(self.v.doCleanups)
        self.v.setUp()
        self.v.store_item(1, 0, 9, 1000)
        self.v.move(1, 1, 0, 9, 1000, 1, 2, 0)
        with self.v.store.connect() as db:
            self.state = vault.portable_vault(db, 1)

    def test_missing_warehouse_cannot_keep_both_item_and_withdrawn_copy(self):
        with self.v.store.connect() as db:
            self.v.move(1, 1, 2, 0, 1000, 1, 0, 9)
            state = snapshot(db, 1)
            self.v.move(1, 1, 0, 9, 1000, 1, 2, 0)
            del state['accountVault']
            with self.assertRaisesRegex(SaveError, 'lan_save_invalid'):
                restore(db, 1, state)
            self.assertEqual(vault.portable_vault(db, 1), self.state)

    def test_gear_must_keep_enhancement_and_explicit_fields(self):
        self.v.store_item(1, 0, 10, 1000)
        with self.v.store.connect() as db:
            db.execute('UPDATE character_items SET enhance_value=20 WHERE character_id=1 AND slot_index=10')
        for missing in ('enhance_value', 'expires_at', 'sealed'):
            with self.subTest(field=missing):
                with self.assertRaisesRegex(SaveError, 'lan_save_invalid'), self.v.store.connect() as db:
                    state = snapshot(db, 1)
                    del state['tables']['character_items'][0][missing]
                    restore(db, 1, state)
                with self.v.store.connect() as db:
                    self.assertEqual(db.execute('SELECT enhance_value FROM character_items '
                                                'WHERE character_id=1 AND slot_index=10').fetchone()[0], 20)

    def test_incomplete_or_null_item_cannot_replace_shared_storage(self):
        for field in ('expires_at', 'item_key', 'item_count'):
            for missing in (True, False):
                with self.subTest(field=field, missing=missing), self.v.store.connect() as db:
                    item = self.state['slots'][0][1]['item']
                    old = item.pop(field)
                    if not missing:
                        item[field] = None
                    with self.assertRaises(vault.VaultError):
                        vault.restore_vault(db, 1, self.state)
                    item[field] = old
                    self.assertEqual(vault.portable_vault(db, 1), self.state)

    def test_incomplete_pet_cannot_turn_into_plain_item(self):
        record = self.state['slots'][0][1]
        record['pet'] = {}
        with self.v.store.connect() as db, self.assertRaises(vault.VaultError):
            vault.restore_vault(db, 1, self.state)

    def test_pet_progress_cannot_silently_reset_on_shared_withdrawal(self):
        with self.v.store.connect() as db:
            db.execute('ALTER TABLE character_creatures ADD experience INTEGER NOT NULL DEFAULT 0')
            db.execute("ALTER TABLE character_creatures ADD name TEXT NOT NULL DEFAULT ''")
            db.execute('ALTER TABLE character_creatures ADD no_charge INTEGER NOT NULL DEFAULT 0')
            uid = db.execute("INSERT INTO character_creatures(character_id,item_key,level,stomach,"
                             "experience,name,no_charge) VALUES(1,1003,21,46.5,893,'Pip',1)").lastrowid
        self.v.store_item(1, 7, 9, 1003, pet=uid)
        self.v.move(1, 1, 7, 9, 1003, 1, 2, 1)
        with self.v.store.connect() as db:
            current = vault.portable_vault(db, 1)
            for field in ('experience', 'name', 'no_charge'):
                incomplete = vault.portable_vault(db, 1)
                del incomplete['slots'][1][1]['pet'][field]
                with self.subTest(field=field), self.assertRaises(vault.VaultError):
                    vault.restore_vault(db, 1, incomplete)
            self.assertEqual(vault.portable_vault(db, 1), current)
            vault.restore_vault(db, 1, current)
        self.v.move(1, 2, 2, 1, 1003, 1, 7, 10)
        with self.v.store.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT experience,name,no_charge FROM character_creatures '
                                              'WHERE character_id=2').fetchone()), (893, 'Pip', 1))

    def test_wrong_section_and_cross_section_placement_rejected(self):
        record = self.state['slots'][0][1]
        for bounds in ([0, 9, 72, 1], [7, 139, 140, 1], [0, 3, 231, 1]):
            record['placement'] = bounds
            with self.subTest(bounds=bounds), self.v.store.connect() as db, self.assertRaises(vault.VaultError):
                vault.restore_vault(db, 1, self.state)


if __name__ == '__main__':
    unittest.main()
