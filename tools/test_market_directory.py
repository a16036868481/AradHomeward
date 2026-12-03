from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from market_directory import directory, goods_category


class MarketDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.db = root / 'save.sqlite'
        self.locations = root / 'locations.tsv'
        self.locations.write_text('# key label town area x0 x1 y0 y1\na 西海岸魔法街 3 1 0 100 0 100\n', 'utf-8')
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript('''CREATE TABLE characters(character_id,name,town_id,area_id,pos_x,pos_y);
                CREATE TABLE fake_market_bots(character_id,bot_key);
                CREATE TABLE private_store_items(character_id,store_slot,item,count,price);
                INSERT INTO characters VALUES(1,'NPC甲',3,1,20,30),(2,'玩家乙',3,1,10,10),(3,'活动商人',3,1,5,5);
                INSERT INTO fake_market_bots VALUES(1,'market-spacing-v1/town3_area1/all/0'),(3,'scammer-event-v1/seller');
                INSERT INTO private_store_items VALUES(1,0,100,50,10),(1,1,101,3,1000),(2,0,100,1,3),(3,0,100,1,1);''')
        self.catalog = {100:dict(name='生命药剂', category='consumable', script='stackable/potion.stk'),
                        101:dict(name='力量宝珠', category='consumable', script='stackable/bead/power.stk')}

    def read(self, **query):
        return directory(self.db, self.locations, self.catalog, query)

    def test_only_tagged_permanent_merchants_are_exposed(self):
        before = self.db.read_bytes()
        data = self.read()
        self.assertEqual(data['total'], 1)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(data['items'][0]['location'], '西海岸魔法街')
        self.assertEqual((data['items'][0]['x'], data['items'][0]['y']), (20, 30))

    def test_goods_name_id_and_location_are_searchable(self):
        for q in ('生命药剂', '101', '西海岸 宝珠', 'NPC甲'):
            self.assertEqual(self.read(q=q)['total'], 1, q)
        self.assertEqual(self.read(q='玩家乙')['total'], 0)

    def test_mixed_stall_matches_each_present_category(self):
        self.assertEqual(self.read(category='bead')['total'], 1)
        self.assertEqual(self.read(category='potion')['total'], 1)
        self.assertEqual(self.read(category='material')['total'], 0)
        with self.assertRaises(ValueError):
            self.read(category='unknown')

    def test_closed_or_empty_stalls_do_not_leave_stale_entries(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('DELETE FROM private_store_items WHERE character_id=1')
        self.assertEqual(self.read()['items'], [])

    def test_stock_and_price_preserved(self):
        rows = self.read()['items'][0]['goods']
        self.assertEqual([(r['id'], r['count'], r['price']) for r in rows], [(100, 50, 10), (101, 3, 1000)])

    def test_missing_database_is_never_created(self):
        missing = self.db.with_name('missing.sqlite')
        with self.assertRaises(sqlite3.OperationalError):
            directory(missing, self.locations, self.catalog)
        self.assertFalse(missing.exists())

    def test_special_goods_classes(self):
        self.assertEqual(goods_category(dict(script='stackable/material/cubepiece_clear.stk', category='material')), 'cube')
        self.assertEqual(goods_category(dict(script='stackable/professional/puppet/a.stk', category='consumable')), 'puppet')

    def test_native_caption_is_searchable_before_visiting_that_map(self):
        with patch('market_directory.stock_titles',return_value={'100,101':'附魔宝珠3/7'}):
            data=self.read(q='3/7')
        self.assertEqual(data['total'],1)
        self.assertEqual(data['items'][0]['title'],'附魔宝珠3/7')
        self.assertEqual(data['items'][0]['location'],'西海岸魔法街')

    def test_observed_live_title_overrides_resource_caption(self):
        with patch('market_directory.stock_titles',return_value={'100,101':'旧标题'}):
            data=directory(self.db,self.locations,self.catalog,{'q':'新标题'},{'NPC甲':'新标题'})
        self.assertEqual(data['total'],1)

    def test_unknown_stock_does_not_inherit_an_unrelated_page_number(self):
        with patch('market_directory.stock_titles',return_value={'100':'附魔宝珠3/7'}):
            self.assertEqual(self.read(q='3/7')['total'],0)


if __name__ == '__main__':
    unittest.main()
