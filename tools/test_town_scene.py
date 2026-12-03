"""Reproduce town/dungeon actor-ID collision without changing live saves."""
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'trainer'))
from town_scene import TownSceneGuard, STORE_NOTICES


def identity(actor,name):
    raw=name.encode('utf-8')
    return b'\0\1\0'+struct.pack('<HI',actor,len(raw))+raw+bytes(75)


class TownSceneTests(unittest.TestCase):
    def setUp(self):
        self.settings=SimpleNamespace(town_names=frozenset(['活动摊主','常驻商人']))
        self.guard=TownSceneGuard(self.settings)

    def test_seller_closes_while_same_id_is_used_by_dungeon_monster(self):
        actor=1791
        self.guard.filter(2,identity(actor,'活动摊主'),False)
        close=struct.pack('<H',actor)+bytes(4)
        self.assertIsNone(self.guard.filter(6,close,True))
        # The monster's genuine death is a distinct native notification.
        self.assertEqual(self.guard.filter(38,close,True),close)
        # Once back in town the ordinary removal is allowed again.
        self.assertEqual(self.guard.filter(6,close,False),close)

    def test_real_player_party_departure_and_stats_are_untouched(self):
        self.guard.filter(2,identity(22,'队友'),False)
        body=b'\x16\0'+bytes(4)
        self.assertEqual(self.guard.filter(6,body,True),body)
        self.assertEqual(self.guard.filter(2,b'\1\1\0\x16\0'+bytes(100),True),b'\1\1\0\x16\0'+bytes(100))

    def test_town_state_and_position_do_not_target_same_id_in_dungeon(self):
        self.guard.filter(2,identity(7,'常驻商人'),False)
        bulk=b'\2'+struct.pack('<HBHB',7,4,19,1)+bytes(4)
        self.assertEqual(self.guard.filter(3,bulk,True),b'\1'+struct.pack('<HB',19,1)+bytes(4))
        self.assertIsNone(self.guard.filter(23,struct.pack('<H',7)+bytes(7),True))
        self.assertEqual(self.guard.filter(3,bulk,False),bulk)

    def test_store_notifications_are_town_only(self):
        for opcode in STORE_NOTICES:
            self.assertIsNone(self.guard.filter(opcode,b'fixture',True))
            self.assertEqual(self.guard.filter(opcode,b'fixture',False),b'fixture')

    def test_batched_roster_filters_only_managed_merchants(self):
        seller,player=identity(7,'常驻商人'),identity(8,'队友')
        body=b'\0\2\0'+seller[3:]+player[3:]+bytes(4)
        self.assertEqual(self.guard.filter(2,body,True),player+bytes(4))
        self.assertIsNone(self.guard.filter(6,b'\7\0',True))
        self.assertEqual(self.guard.filter(6,b'\10\0',True),b'\10\0')

    def test_directory_refresh_covers_already_observed_event_actor(self):
        self.guard.filter(2,identity(9,'新活动商人'),False)
        self.settings.town_names=frozenset(['新活动商人'])
        self.assertIsNone(self.guard.filter(6,b'\11\0',True))

    def test_removed_directory_rows_and_later_actor_id_reuse(self):
        self.guard.filter(2,identity(9,'常驻商人'),False)
        self.settings.town_names=frozenset()
        self.assertIsNone(self.guard.filter(6,b'\11\0',True))
        self.guard.filter(2,identity(9,'真实队友'),True)
        self.assertEqual(self.guard.filter(6,b'\11\0',True),b'\11\0')

    def test_unknown_and_malformed_packets_remain_unchanged(self):
        for opcode,body in ((2,b'\0\2\0'),(6,b'\0'),(6,b'\x20\0')):
            self.assertEqual(self.guard.filter(opcode,body,True),body)
        self.guard.reset()
        self.assertEqual(self.guard.names,{})


class BridgeSceneTests(unittest.IsolatedAsyncioTestCase):
    async def test_dungeon_entry_discards_restore_cache_but_keeps_scene_guard(self):
        from unittest.mock import patch
        import bridge
        class Writer:
            def write(self,frame):pass
            async def drain(self):pass
        with patch.object(bridge.Session,'publish_scene'):
            session=bridge.Session(bridge.Bridge(),None,Writer(),7010)
            session.character_id=7
            session.market_view.identities[9]=('常驻商人',identity(9,'常驻商人'))
            session.town_guard.names[9]='常驻商人'
            session.observe_scene(28,b'dungeon')
            self.assertEqual(session.market_view.identities,{})
            self.assertEqual(session.town_guard.names[9],'常驻商人')

    async def test_local_and_lan_bridges_isolate_native_frames_and_restore_town_traffic(self):
        import asyncio
        from unittest.mock import patch
        import bridge
        class Writer:
            def __init__(self): self.frames=[]
            def write(self, frame): self.frames.append(frame)
            async def drain(self): pass
        async def relay(session, *frames):
            session.server_reader=asyncio.StreamReader()
            session.server_reader.feed_data(b''.join(frames))
            session.server_reader.feed_eof()
            with self.assertRaises(asyncio.IncompleteReadError):
                await session.from_server()
        with patch.object(bridge.MARKET_SETTINGS, 'town_names', frozenset(['活动摊主'])), \
                patch.object(bridge.Session, 'publish_scene'):
            for editor in (bridge.Bridge(), None):
                with self.subTest(relay='local' if editor else 'LAN'):
                    writer=Writer();session=bridge.Session(editor,None,writer,7010)
                    session.observe_reply(4,struct.pack('<BIIH',1,7,0,42))
                    seller=bridge.notification(2,identity(1791,'活动摊主'))
                    player=bridge.notification(2,identity(19,'队友'))
                    await relay(session,seller,player,bridge.notification(29,b'map'))
                    writer.frames.clear()
                    remove=bridge.notification(6,struct.pack('<H',1791))
                    death=bridge.notification(38,struct.pack('<H',1791))
                    leave=bridge.notification(6,struct.pack('<H',19))
                    stall=bridge.notification(84,b'\0')
                    await relay(session,remove,death,leave,stall)
                    self.assertEqual(writer.frames,[death,leave])
                    town=bridge.notification(3,struct.pack('<BHB',1,42,0))
                    await relay(session,town,stall)
                    self.assertEqual(writer.frames[-2:],[town,stall])
                    session.observe_reply(7,b'\1\0')
                    self.assertEqual(session.town_guard.names,{})


if __name__=='__main__':unittest.main()
