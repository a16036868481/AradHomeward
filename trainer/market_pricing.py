# Copyright (c) 2026 eirros. All rights reserved.
"""Reference prices for synthetic market stock and local auction buybacks."""
from contextlib import closing
import csv
import json
import logging
from pathlib import Path
import sqlite3
import time
import unicodedata


REFERENCE = Path(__file__).with_name('market-price-reference.tsv')
LOG = logging.getLogger('dnf60.market')
MAX_UNIT_GOLD = 2_147_483_647 // 14  # Keep the native stall's 14-slot gold budget representable.
MAX_AUCTION_GOLD = 299_999_999
BUYBACK_TOLERANCE = 20
BUYBACK_MIN_AGE = 90
BUYBACK_DELAY_RANGE = 91
BUYBACK_DAILY_GOLD = 20_000_000
BUYBACK_BATCH = 12
DAY = 86_400
LISTING_DEPOSIT = 10_000


def normalized_name(value):
    return ''.join(unicodedata.normalize('NFKC', value).casefold().split())


def reference_prices(catalog_path, reference_path=REFERENCE):
    catalog = {item['id']: normalized_name(item['name'])
               for item in json.loads(catalog_path.read_text(encoding='utf-8'))}
    prices = {}
    seen = set()
    with reference_path.open(encoding='utf-8-sig', newline='') as stream:
        rows = csv.reader((line for line in stream if line.strip() and not line.lstrip().startswith('#')), delimiter='\t')
        for entry in rows:
            item, gold = map(int, entry[:2])
            name, _source = entry[2:]
            if item in seen or not (0 < item <= 0xffffffff and 0 < gold <= MAX_UNIT_GOLD):
                raise ValueError('Invalid or duplicate market reference for item {}'.format(item))
            seen.add(item)
            if catalog.get(item) == normalized_name(name):
                prices[item] = gold
    return prices


WHOLESALER = """SELECT b.character_id FROM fake_market_bots b
    JOIN characters c ON c.character_id=b.character_id AND c.account_id=b.account_id
    WHERE b.bot_key='auction_wholesaler'"""


def auction_unit_price_sql(item, grade, now):
    """Use the same per-item gold for listing suggestions and system purchases."""
    return f'''coalesce(
        (SELECT max(1,t.highest_bid/t.count) FROM auction_escrow t
         LEFT JOIN arad_auction_sale_order o ON o.listing=t.id
         WHERE t.item={item} AND t.closed=1 AND t.settlement=1 AND (t.attr&31)={grade}
           AND t.bidder>0 AND t.highest_bid BETWEEN 1 AND {MAX_AUCTION_GOLD}
           AND NOT EXISTS(SELECT 1 FROM arad_auction_buyback b WHERE b.listing=t.id)
         ORDER BY coalesce(o.sequence,0) DESC,
           coalesce((SELECT m.id FROM character_mail m WHERE m.character_id=t.seller
                     AND m.source_key='auction:'||t.id||':proceeds'),0) DESC,
           t.id DESC LIMIT 1),
        (SELECT q.unit_gold FROM arad_market_reference q WHERE q.item={item} AND {grade}=0),
        (SELECT min(max(1,s.buyout/s.count)) FROM auction_escrow s
         WHERE s.seller=({WHOLESALER}) AND s.item={item} AND s.closed=0
           AND s.deadline>{now} AND s.expires_at=0 AND s.space=0 AND s.creature_uid=0
           AND s.bidder=0 AND s.highest_bid=0 AND (s.attr&31)={grade}
           AND s.enhance_type=0 AND s.enhance_value=0 AND s.enchant_card=0))'''


AUCTION_QUOTE = 'SELECT ' + auction_unit_price_sql(':item', ':grade', ':now')


def auction_unit_price(database, item, grade, now):
    with closing(connect(database)) as db:
        return db.execute(AUCTION_QUOTE, dict(item=item, grade=grade, now=now)).fetchone()[0]


# Auction browse, purchase and expiry all use auction_escrow. Price the NPC's
# inserts in the same transaction, before they are visible to any buyer.
PRICE_NEW_AUCTION = """CREATE TRIGGER IF NOT EXISTS arad_price_wholesaler_auction
    AFTER INSERT ON auction_escrow
    WHEN NEW.seller=(""" + WHOLESALER + """) AND NEW.closed=0 AND NEW.space=0
      AND NEW.bidder=0 AND NEW.highest_bid=0 AND (NEW.attr&31)=0
      AND NEW.enhance_value=0 AND NEW.enchant_card=0
      AND EXISTS(SELECT 1 FROM arad_market_reference q WHERE q.item=NEW.item
                 AND NEW.count*q.unit_gold<300000000)
    BEGIN
      UPDATE auction_escrow
      SET buyout=NEW.count*(SELECT unit_gold FROM arad_market_reference WHERE item=NEW.item),
          bid=max(1, NEW.count*(SELECT unit_gold FROM arad_market_reference WHERE item=NEW.item)*9/10)
      WHERE id=NEW.id;
    END"""


def connect(database):
    db = sqlite3.connect(database.resolve().as_uri() + '?mode=rw', uri=True, timeout=1.5)
    db.execute('PRAGMA foreign_keys=ON')
    return db


def install(database, prices):
    with closing(connect(database)) as db, db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'auction_escrow', 'fake_market_bots', 'character_mail', 'characters'} <= tables:
            return None
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS arad_market_reference(
            item INTEGER PRIMARY KEY, unit_gold INTEGER NOT NULL CHECK(unit_gold>0))''')
        db.execute('''CREATE TABLE IF NOT EXISTS arad_auction_buyback(
            listing INTEGER PRIMARY KEY, account INTEGER NOT NULL,
            price INTEGER NOT NULL CHECK(price>0), purchased_at INTEGER NOT NULL)''')
        db.execute('''CREATE INDEX IF NOT EXISTS arad_auction_buyback_account_time
            ON arad_auction_buyback(account,purchased_at)''')
        db.execute('''CREATE INDEX IF NOT EXISTS arad_open_auction_seller
            ON auction_escrow(seller,created_at,id) WHERE closed=0 AND bidder=0 AND highest_bid=0''')
        db.execute('''CREATE TABLE IF NOT EXISTS arad_auction_sale_order(
            sequence INTEGER PRIMARY KEY, listing INTEGER NOT NULL UNIQUE)''')
        db.execute('''CREATE INDEX IF NOT EXISTS arad_finished_auction_item
            ON auction_escrow(item,(attr&31)) WHERE closed=1 AND settlement=1 AND bidder>0''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS arad_track_auction_sale
            AFTER UPDATE OF closed ON auction_escrow
            WHEN OLD.closed=0 AND NEW.closed=1 AND NEW.settlement=1 AND NEW.highest_bid>0
            BEGIN
              INSERT OR IGNORE INTO arad_auction_sale_order(listing) VALUES(NEW.id);
            END''')
        db.execute('DELETE FROM arad_market_reference')
        db.executemany('INSERT INTO arad_market_reference VALUES(?,?)', prices.items())
        db.execute(PRICE_NEW_AUCTION)
        rows = db.execute('''SELECT a.id, a.count*q.unit_gold, max(1,a.count*q.unit_gold*9/10)
            FROM auction_escrow a JOIN arad_market_reference q ON q.item=a.item
            WHERE a.seller=(''' + WHOLESALER + ''') AND a.closed=0 AND a.space=0
              AND a.bidder=0 AND a.highest_bid=0 AND (a.attr&31)=0
              AND a.enhance_value=0 AND a.enchant_card=0 AND a.count*q.unit_gold<=?
              AND (a.buyout<>a.count*q.unit_gold OR a.bid<>max(1,a.count*q.unit_gold*9/10))''',
                          (MAX_AUCTION_GOLD,)).fetchall()
        db.executemany('UPDATE auction_escrow SET buyout=?,bid=?,revision=revision+1 WHERE id=?',
                       ((gold, bid, listing) for listing, gold, bid in rows))
        return len(rows)


ELIGIBLE = '''WITH offers AS (
    SELECT a.id,a.seller,c.account_id,a.buyout,a.fee_percent,a.revision,a.count,a.created_at,
        (''' + auction_unit_price_sql('a.item', '0', ':now') + ''') AS unit_gold,
        coalesce((SELECT sum(price) FROM arad_auction_buyback
                  WHERE account=c.account_id AND purchased_at>:yesterday),0) AS spent
    FROM characters c JOIN auction_escrow a ON a.seller=c.character_id
    WHERE a.closed=0 AND a.bidder=0 AND a.highest_bid=0 AND a.deadline>:now
      AND a.created_at<=:earliest AND a.created_at+:wait+(a.id%:delay_range)<=:now
      AND a.space=0 AND a.expires_at=0 AND a.creature_uid=0 AND (a.attr&31)=0
      AND a.enhance_type=0 AND a.enhance_value=0 AND a.enchant_card=0 AND a.fee_percent IN (3,5)
      AND a.buyout<=:budget
      AND NOT EXISTS(SELECT 1 FROM fake_market_bots b WHERE b.account_id=c.account_id)
      AND NOT EXISTS(SELECT 1 FROM arad_auction_buyback WHERE listing=a.id)
      AND NOT EXISTS(SELECT 1 FROM character_mail WHERE character_id=a.seller
                     AND source_key='auction:'||a.id||':proceeds')
      AND spent+a.buyout<=:budget)
    SELECT id,seller,account_id,buyout,fee_percent,revision,spent FROM offers
    WHERE buyout*100 BETWEEN unit_gold*count*(100-:tolerance) AND unit_gold*count*(100+:tolerance)
    ORDER BY created_at,id LIMIT :batch'''


def buy_listings(database, now):
    params = dict(now=now, yesterday=now-DAY, earliest=now-BUYBACK_MIN_AGE,
                  wait=BUYBACK_MIN_AGE, delay_range=BUYBACK_DELAY_RANGE,
                  budget=BUYBACK_DAILY_GOLD, tolerance=BUYBACK_TOLERANCE, batch=BUYBACK_BATCH)
    with closing(connect(database)) as db, db:
        if not db.execute(ELIGIBLE, params).fetchone():
            return 0
        db.execute('BEGIN IMMEDIATE')
        buyer = db.execute(WHOLESALER).fetchone()
        if buyer is None:
            return 0
        # Read eligibility again under the same write transaction as native bids and cancellation.
        rows = db.execute(ELIGIBLE, params).fetchall()
        budget = {}
        bought = 0
        for listing, seller, account, price, percent, revision, spent in rows:
            available = budget.setdefault(account, BUYBACK_DAILY_GOLD-spent)
            if price > available:
                continue
            change = db.execute('''UPDATE auction_escrow
                SET closed=1,bidder=?,highest_bid=?,revision=revision+1,settlement=1
                WHERE id=? AND closed=0 AND bidder=0 AND highest_bid=0 AND revision=? AND deadline>?''',
                                (buyer[0], price, listing, revision, now))
            if change.rowcount != 1:
                continue
            fee = price*percent//100
            proceeds = price-fee+LISTING_DEPOSIT
            body = (f'系统收购成交价 {price:,} 金币，手续费 {fee:,} 金币，'
                    f'返还押金 {LISTING_DEPOSIT:,} 金币。请领取附件中的 {proceeds:,} 金币。')
            # The native mail reader and claim handler use the normal auction proceeds format.
            db.execute('''INSERT INTO character_mail(character_id,reason,source_key,sender,subject,body,
                gold,item,count,space,durability,enhance_type,enhance_value,sealed,attr,expires_at,creature_uid)
                VALUES(?,0,?,'Auction','拍卖成交',?,?,0,0,0,0,0,0,0,0,0,0)''',
                       (seller, f'auction:{listing}:proceeds', body, proceeds))
            db.execute('INSERT INTO arad_auction_buyback VALUES(?,?,?,?)', (listing, account, price, now))
            budget[account] -= price
            bought += 1
        return bought


def run(database, catalog, stop):
    try:
        prices = reference_prices(catalog)
    except (OSError, ValueError):
        LOG.exception('Could not load the local market reference')
        return
    if not prices:
        LOG.warning('No market references match the installed catalog')
        return
    installed = False
    last_error = None
    while not stop.is_set():
        try:
            if not installed:
                changed = install(database, prices)
                installed = changed is not None
                if installed:
                    LOG.info('Market reference ready: %s items, %s NPC offers updated', len(prices), changed)
            if installed:
                bought = buy_listings(database, int(time.time()))
                if bought:
                    LOG.info('Market bought %s player auction lots', bought)
            last_error = None
        except sqlite3.Error as error:
            if str(error) != last_error:
                LOG.warning('Market will retry: %s', error)
                last_error = str(error)
        stop.wait(20 if installed else 2)
