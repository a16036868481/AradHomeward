from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'trainer'))
from market_pricing import BUYBACK_DAILY_GOLD, buy_listings, install, reference_prices


class MarketPricingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/'save.sqlite'
        self.now = 1_800_000_000
        self.prices = {3012: 340, 3604: 10_000_000}
        with self.connect() as db, db:
            db.executescript('''CREATE TABLE characters(character_id INTEGER PRIMARY KEY,account_id INTEGER);
                INSERT INTO characters VALUES (1,10),(2,20),(3,30),(4,20),(5,50);
                CREATE TABLE fake_market_bots(bot_key TEXT PRIMARY KEY,character_id INTEGER,account_id INTEGER);
                INSERT INTO fake_market_bots VALUES ('auction_wholesaler',1,10),('market-spacing-v1/a',3,30);
                CREATE TABLE auction_escrow(id INTEGER PRIMARY KEY,seller INTEGER,item INTEGER,count INTEGER,
                    buyout INTEGER CHECK(buyout>=bid),bid INTEGER,closed INTEGER DEFAULT 0,space INTEGER DEFAULT 0,
                    bidder INTEGER DEFAULT 0,highest_bid INTEGER DEFAULT 0,created_at INTEGER,deadline INTEGER,
                    expires_at INTEGER DEFAULT 0,creature_uid INTEGER DEFAULT 0,attr INTEGER DEFAULT 0,
                    enhance_type INTEGER DEFAULT 0,enhance_value INTEGER DEFAULT 0,enchant_card INTEGER DEFAULT 0,
                    fee_percent INTEGER DEFAULT 5,revision INTEGER DEFAULT 0,settlement INTEGER DEFAULT 0);
                CREATE TABLE character_mail(character_id INTEGER,reason INTEGER,source_key TEXT,sender TEXT,
                    subject TEXT,body TEXT,gold INTEGER,item INTEGER,count INTEGER,space INTEGER,durability INTEGER,
                    enhance_type INTEGER,enhance_value INTEGER,sealed INTEGER,attr INTEGER,expires_at INTEGER,
                    creature_uid INTEGER,UNIQUE(character_id,source_key));''')

    def connect(self):
        return closing(sqlite3.connect(self.path))

    def listing(self, db, listing, *, seller=2, item=3012, count=1, price=150,
                created=None, deadline=None, bidder=0, highest=0, attr=0, expires=0, fee=5):
        db.execute('''INSERT INTO auction_escrow(id,seller,item,count,buyout,bid,created_at,deadline,
            bidder,highest_bid,attr,expires_at,fee_percent) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (listing,seller,item,count,price,1,created if created is not None else self.now-200,
                    deadline if deadline is not None else self.now+200,bidder,highest,attr,expires,fee))

    def test_reference_requires_the_same_id_and_name(self):
        catalog = self.path.with_suffix('.json')
        table = self.path.with_suffix('.tsv')
        catalog.write_text(json.dumps([{'id': 1, 'name': '雪杰克 药水'}, {'id': 2, 'name': '野草莓'}]), encoding='utf-8')
        table.write_text('# gold per unit\n1\t40\t雪杰克　药水\tworkbook\n2\t50\t别的道具\tworkbook\n', encoding='utf-8-sig')
        self.assertEqual(reference_prices(catalog,table), {1: 40})

    def test_only_npc_offers_are_repriced_and_only_without_bids(self):
        with self.connect() as db, db:
            self.listing(db,1,seller=1,count=7)
            self.listing(db,2,seller=1,bidder=5,highest=35)
            self.listing(db,3)
            self.listing(db,4,seller=3)
            self.listing(db,5,seller=1,item=5004)
        self.assertEqual(install(self.path,self.prices), 1)
        with self.connect() as db, db:
            self.listing(db,6,seller=1,count=2)
            self.listing(db,7,price=1500)
            values = db.execute('SELECT id,buyout,bid,revision FROM auction_escrow ORDER BY id').fetchall()
        self.assertEqual(values,[(1,2380,2142,1),(2,150,1,0),(3,150,1,0),(4,150,1,0),
                                 (5,150,1,0),(6,680,612,0),(7,1500,1,0)])
        self.assertEqual(install(self.path,self.prices), 0)

    def test_buyback_prices_whole_stacks_and_leaves_other_listings_open(self):
        install(self.path,self.prices)
        with self.connect() as db, db:
            self.listing(db,11,count=20,price=5400,fee=3)
            self.listing(db,12,count=20,price=5441)
            self.listing(db,13,bidder=5,highest=80)
            self.listing(db,14,created=self.now-59)
            self.listing(db,15,deadline=self.now)
            self.listing(db,16,seller=3)
            self.listing(db,17,seller=1)
            self.listing(db,18,attr=2)
            self.listing(db,19,expires=self.now+100)
            self.listing(db,20,item=7781)
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = sorted(pool.map(lambda _: buy_listings(self.path,self.now), range(2)))
        self.assertEqual(result,[0,1])
        self.assertEqual(buy_listings(self.path,self.now),0)
        with self.connect() as db:
            self.assertEqual(db.execute('SELECT id,bidder,highest_bid,settlement FROM auction_escrow WHERE closed=1').fetchall(),
                             [(11,1,5400,1)])
            self.assertEqual(db.execute('SELECT character_id,source_key,gold,item,count FROM character_mail').fetchall(),
                             [(2,'auction:11:proceeds',15_238,0,0)])
            self.assertEqual(db.execute('SELECT listing,account,price FROM arad_auction_buyback').fetchall(), [(11,20,5400)])

    def test_daily_budget_is_shared_by_characters_and_survives_restart(self):
        install(self.path,self.prices)
        with self.connect() as db, db:
            self.listing(db,1,seller=2,item=3604,count=3,price=BUYBACK_DAILY_GOLD-50)
            self.listing(db,2,seller=4,price=100)
            self.listing(db,3,seller=5,price=100)
        self.assertEqual(buy_listings(self.path,self.now),2)
        self.assertEqual(install(self.path,self.prices),0)
        self.assertEqual(buy_listings(self.path,self.now+10),0)
        with self.connect() as db:
            self.assertEqual(db.execute('SELECT id FROM auction_escrow WHERE closed=0').fetchall(),[(2,)])

    def test_item_without_reference_uses_current_npc_auction_price(self):
        install(self.path,self.prices)
        with self.connect() as db, db:
            self.listing(db,1,seller=1,item=5004,count=2,price=2000)
            self.listing(db,2,seller=1,item=5004,price=8000)
            self.listing(db,3,item=5004,price=800)
            self.listing(db,4,item=5004,price=801)
            self.listing(db,5,item=5005,price=80)
            self.listing(db,6,seller=1,item=5005,price=10000,deadline=self.now)
        self.assertEqual(buy_listings(self.path,self.now),1)
        with self.connect() as db:
            self.assertEqual(db.execute('SELECT id FROM auction_escrow WHERE closed=1').fetchall(),[(3,)])

    def test_mail_failure_keeps_escrow_and_budget_intact(self):
        install(self.path,self.prices)
        with self.connect() as db, db:
            self.listing(db,1)
            db.execute("""CREATE TRIGGER test_mail_failure BEFORE INSERT ON character_mail
                          BEGIN SELECT RAISE(ABORT,'mail unavailable'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            buy_listings(self.path,self.now)
        with self.connect() as db, db:
            self.assertEqual(db.execute('SELECT closed,bidder FROM auction_escrow').fetchall(), [(0,0)])
            self.assertEqual(db.execute('SELECT count(*) FROM arad_auction_buyback').fetchone(), (0,))
            db.execute('DROP TRIGGER test_mail_failure')
        self.assertEqual(buy_listings(self.path,self.now),1)


if __name__ == '__main__':
    unittest.main()
