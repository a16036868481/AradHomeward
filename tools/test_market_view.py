"""Native town packet fixtures: hide only tagged NPC stalls and restore them."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from market_view import MarketViewSettings, MerchantView, identity_records
from market_directory import CATEGORIES


def identity(actor, name):
    raw = name.encode('utf-8')
    return b'\0\1\0' + struct.pack('<HI', actor, len(raw)) + raw + bytes(75)


def position(actor):
    return struct.pack('<HHHBB', actor, 120, 200, 1, 0)


def enter_area(actor, town=2, area=3, x=120, y=200, direction=1):
    # Matches native BuildUserArea: final flag is 3, unlike AREA_USERS rows.
    return struct.pack('<HBBHHBB',actor,town,area,x,y,direction,3)


def store(actor, title):
    raw = title.encode('utf-8')
    return struct.pack('<HI', actor, len(raw)) + raw + struct.pack('<BBBHH', 1, 2, 3, 120, 200)


class MerchantViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = MarketViewSettings(self.tmp.name)
        self.settings.roster = {'商人甲':dict(categories=['bead'])}
        self.view = MerchantView(self.settings)

    def test_preferences_survive_restart_and_reject_unknown_categories(self):
        self.settings.save(['potion', 'potion'])
        self.assertEqual(MarketViewSettings(self.tmp.name).read()['categories'], ['potion'])
        before = self.settings.path.read_bytes()
        for invalid in (None, 'bead', [1], ['unknown']):
            with self.assertRaises(ValueError):
                self.settings.save(invalid)
        self.assertEqual(before, self.settings.path.read_bytes())

    def test_missing_or_broken_preferences_default_to_all_visible(self):
        self.assertEqual(set(self.settings.read()['categories']), set(CATEGORIES))
        self.settings.path.parent.mkdir(parents=True)
        self.settings.path.write_text('{broken', 'utf-8')
        self.assertEqual(set(self.settings.read()['categories']), set(CATEGORIES))

    def test_unknown_player_and_companion_are_untouched(self):
        self.settings.visible = frozenset()
        for name in ('真正玩家', '组队假人'):
            info = identity(55, name)
            self.assertEqual(self.view.filter(2, info), (info, []))
        self.assertEqual(self.view.actors, {})

    def test_hide_preserves_native_counts_player_rows_and_packet_tail(self):
        self.settings.visible = frozenset(['potion'])
        self.assertIsNone(self.view.filter(2, identity(4, '商人甲'))[0])
        body = b'\2\3\2\0' + position(4) + position(9) + bytes(4)
        self.assertEqual(self.view.filter(24, body), (b'\2\3\1\0' + position(9) + bytes(4), []))
        body = b'\2' + store(4, '附魔宝珠3/7') + store(9, '玩家小店') + bytes(4)
        self.assertEqual(self.view.filter(84, body), (b'\1' + store(9, '玩家小店') + bytes(4), []))
        self.assertEqual(self.settings.captions['商人甲'], '附魔宝珠3/7')

    def test_toggle_visible_actor_hides_once_and_restores_identity_position_store(self):
        info, pos, stall = identity(4, '商人甲'), position(4), store(4, '宝珠3/7')
        self.view.filter(2, info)
        self.view.filter(24, b'\2\3\1\0' + pos)
        self.view.filter(84, b'\1' + stall)
        self.settings.visible = frozenset()
        self.assertEqual(self.view.sync(), [(6, b'\4\0')])
        self.assertEqual(self.view.sync(), [])
        self.settings.visible = frozenset(CATEGORIES)
        self.assertEqual(self.view.sync(), [(2, info), (23, enter_area(4)), (84, b'\1' + stall)])
        self.assertEqual(self.view.sync(), [])

    def test_old_area_actor_is_not_restored_into_new_area(self):
        self.view.filter(2, identity(4, '商人甲'))
        self.view.filter(24, b'\2\3\1\0' + position(4))
        self.settings.visible = frozenset()
        self.view.sync()
        self.view.filter(24, b'\2\4\0\0')
        self.settings.visible = frozenset(CATEGORIES)
        self.assertEqual(self.view.sync(), [])
        self.view.filter(6, b'\4\0')
        self.assertEqual(self.view.actors, {})

    def test_malformed_optional_packets_pass_through_without_partial_changes(self):
        for opcode, body in ((2, b'\0\1\0\4\0\xff\xff\xff\xff'),
                             (24, b'\2\3\xff\xff'), (84, b'\2'+store(4, '宝珠')+b'\1')):
            self.assertEqual(self.view.filter(opcode, body), (body, []))
        self.assertEqual(self.view.actors, {})

    def test_bulk_state_is_never_misinterpreted_as_single_actor(self):
        self.settings.visible = frozenset()
        self.view.filter(2, identity(4, '商人甲'))
        body = b'\4\0\0\1\0\0'
        self.assertEqual(self.view.filter(3, body), (body, []))

    def test_positions_before_identity_and_delayed_directory_can_restore(self):
        self.settings.roster = {}
        self.view.filter(24, b'\2\3\1\0' + position(4))
        info = identity(4, '商人甲')
        self.view.filter(2, info)
        self.settings.roster = {'商人甲': dict(categories=['bead'])}
        self.settings.visible = frozenset()
        self.assertEqual(self.view.sync(), [(6, b'\4\0')])
        self.settings.visible = frozenset(CATEGORIES)
        self.assertEqual(self.view.sync(), [(2, info), (23, enter_area(4))])

    def test_restore_replays_native_identity_state_individual_area_then_store(self):
        info=identity(4,'商人甲');state=struct.pack('<HB',4,4);stall=store(4,'宝珠3/7')
        self.view.filter(3,b'\1'+state+bytes(4))
        self.view.filter(2,info)
        self.view.filter(24,b'\2\3\1\0'+position(4))
        self.view.filter(84,b'\1'+stall)
        self.settings.visible=frozenset();self.view.sync()
        self.settings.visible=frozenset(CATEGORIES)
        self.assertEqual(self.view.sync(),[(2,info),(3,b'\1'+state),(23,enter_area(4)),(84,b'\1'+stall)])

    def test_hidden_merchant_move_does_not_restore_it_in_the_old_area(self):
        self.view.filter(2,identity(4,'商人甲'))
        self.view.filter(24,b'\2\3\1\0'+position(4))
        self.settings.visible=frozenset();self.view.sync()
        self.assertIsNone(self.view.filter(23,enter_area(4,area=4,x=300))[0])
        self.settings.visible=frozenset(CATEGORIES)
        self.assertEqual(self.view.sync(),[])

    def test_real_player_reusing_an_npc_id_is_not_hidden(self):
        self.settings.visible=frozenset()
        self.view.filter(2,identity(4,'商人甲'))
        player=identity(4,'真实玩家')
        self.assertEqual(self.view.filter(2,player),(player,[]))
        self.assertFalse(self.view.hidden(4))
        self.assertEqual(self.view.filter(23,enter_area(4)),(enter_area(4),[]))

    def test_new_stock_category_is_applied_to_an_existing_actor(self):
        self.settings.visible=frozenset(['bead'])
        self.view.filter(2,identity(4,'商人甲'))
        self.view.filter(24,b'\2\3\1\0'+position(4))
        self.settings.roster={'商人甲':dict(categories=['potion'])}
        self.assertEqual(self.view.sync(),[(6,b'\4\0')])
        self.settings.visible=frozenset(['potion'])
        self.assertEqual(self.view.sync(),[(2,identity(4,'商人甲')),(23,enter_area(4))])

    def test_roster_refresh_drops_observed_title_if_stock_page_changes(self):
        root=self.settings.root;(root/'saves').mkdir()
        (root/'saves/fake_market_locations.tsv').write_text('a 地图 1 0 0 100 0 100\n','utf-8')
        self.settings.catalog={100:dict(category='consumable'),101:dict(category='material')}
        path=root/'saves/dnf_a12.sqlite'
        with closing(sqlite3.connect(path)) as db,db:
            db.executescript('''CREATE TABLE characters(character_id,name,town_id,area_id,pos_x,pos_y);
                CREATE TABLE fake_market_bots(character_id,bot_key);
                CREATE TABLE private_store_items(character_id,store_slot,item,count,price);
                INSERT INTO characters VALUES(1,'商人甲',1,0,20,30);
                INSERT INTO fake_market_bots VALUES(1,'market-spacing-v1/a/all/0');
                INSERT INTO private_store_items VALUES(1,0,100,50,100);''')
        self.settings.refresh();self.settings.captions['商人甲']='药剂投掷2/17'
        with closing(sqlite3.connect(path)) as db,db:db.execute('UPDATE private_store_items SET item=101')
        self.settings.last_refresh=0;self.settings.refresh()
        self.assertNotIn('商人甲',self.settings.captions)
        self.assertEqual(self.settings.roster['商人甲']['categories'],['material'])

    def test_batched_actor_roster_preserves_players_and_exact_count(self):
        a = identity(4, '商人甲')
        b = identity(9, '玩家乙')
        bulk = b'\0\2\0' + a[3:] + b[3:] + bytes(4)
        self.assertEqual([r[1] for r in identity_records(bulk)[0]], ['商人甲', '玩家乙'])
        self.settings.visible = frozenset()
        filtered, extra = self.view.filter(2, bulk)
        self.assertEqual(filtered, b + bytes(4))
        self.assertEqual(extra, [])
        self.assertIn(4, self.view.actors)
        self.assertNotIn(9, self.view.actors)


if __name__ == '__main__':
    unittest.main()
