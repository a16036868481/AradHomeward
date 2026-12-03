"""Native SQL fixtures: stable pagination, human listings and live bids."""
from pathlib import Path
import sqlite3
import sys
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup/portable'))
from patch_auction_catalog import SQL


class AuctionCatalogTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.executescript('''
            CREATE TABLE characters(character_id PRIMARY KEY,name);
            CREATE TABLE fake_market_bots(character_id,bot_key);
            CREATE TABLE auction_catalog_cache(item PRIMARY KEY,category,rarity,minimum_level);
            CREATE TABLE auction_escrow(id INTEGER PRIMARY KEY,seller,item,closed DEFAULT 0,
                deadline,expires_at DEFAULT 0,attr DEFAULT 0,enhance_type DEFAULT 0,
                enhance_value DEFAULT 0,enchant_card DEFAULT 0,sealed DEFAULT 1,
                durability DEFAULT 40,bid DEFAULT 100,buyout DEFAULT 100,count DEFAULT 1,bidder DEFAULT 0);
            INSERT INTO characters VALUES(1,'NPC'),(2,'player');
            INSERT INTO fake_market_bots VALUES(1,'auction_wholesaler');
        ''')
        self.now=int(time.time());self.clause=SQL[:-1].decode()

    def add(self,item=10,seller=1,**fields):
        values=dict(item=item,seller=seller,deadline=self.now+3600,**fields)
        keys=','.join(values)
        cur=self.db.execute('INSERT INTO auction_escrow('+keys+') VALUES('+','.join('?'*len(values))+')',tuple(values.values()))
        return cur.lastrowid

    def rows(self,offset=0,limit=60,extra='',params=()):
        return self.db.execute('SELECT a.id,a.item'+self.clause+extra+' ORDER BY a.id LIMIT ? OFFSET ?',
            (self.now,self.now,0,31)+params+(limit,offset)).fetchall()

    def test_npc_stock_collapses_before_counts_and_paging(self):
        for item in range(65):
            for _ in range(10):self.add(item)
        total=self.db.execute('SELECT count(*)'+self.clause,(self.now,self.now,0,31)).fetchone()[0]
        self.assertEqual(total,65)
        self.assertEqual([r[1] for r in self.rows()],list(range(60)))
        self.assertEqual([r[1] for r in self.rows(60)],list(range(60,65)))

    def test_all_real_player_listings_remain_individual(self):
        expected=[self.add(seller=2) for _ in range(3)]
        self.assertEqual([r[0] for r in self.rows()],expected)

    def test_active_bids_and_variant_price_or_enhancement_are_preserved(self):
        first=self.add();self.add();bid=self.add(bidder=22)
        price=self.add(buyout=200);enhance=self.add(attr=5)
        self.assertEqual([r[0] for r in self.rows()],[first,bid,price,enhance])

    def test_closed_or_expired_first_copy_does_not_hide_available_stock(self):
        self.add(closed=1);self.add(expires_at=self.now-1)
        expired=self.add();self.db.execute('UPDATE auction_escrow SET deadline=? WHERE id=?',(self.now-1,expired))
        first=self.add();self.add()
        self.assertEqual(self.rows(),[(first,10)])

    def test_item_key_filter_does_not_return_an_unrelated_item(self):
        self.add(10);self.add(20);self.add(20)
        self.assertEqual([r[1] for r in self.rows(extra=' AND a.item IN (?)',params=(20,))],[20])


if __name__=='__main__':unittest.main()
