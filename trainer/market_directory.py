"""Read-only directory of live NPC stalls, never player private stores."""
from pathlib import Path
from contextlib import closing
import sqlite3
import json
from functools import lru_cache


CATEGORIES = {
    'potion': '药剂投掷', 'bead': '附魔宝珠', 'material': '地区材料',
    'cube': '晶体材料', 'puppet': '人偶', 'special': '特殊补给',
}


@lru_cache(maxsize=1)
def stock_titles():
    try:
        data=json.loads(Path(__file__).with_name('merchant-caption-index.json').read_text('utf-8'))
        return data['stockTitles'] if data.get('schema')==1 else {}
    except (OSError,ValueError,KeyError,TypeError):
        return {}


def stock_signature(goods):
    return ','.join(str(key) for key in sorted({item['id'] for item in goods}))


def goods_category(item):
    script = item.get('script', '').lower()
    subtype = item.get('subtype', '').lower()
    if 'bead' in script or 'enchant' in subtype:
        return 'bead'
    if 'puppet' in script:
        return 'puppet'
    if '/cube' in script or '/cubepiece' in script:
        return 'cube'
    if item.get('category') == 'material':
        return 'material'
    if item.get('category') == 'consumable' or 'potion' in subtype:
        return 'potion'
    return 'special'


def locations(path):
    result = {}
    for line in Path(path).read_text('utf-8-sig').splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        row = line.split()
        if len(row) == 8:
            result[int(row[2]), int(row[3])] = row[1]
    return result


def directory(database, location_table, catalog, query=None, captions=None):
    query = query or {}
    region_names = locations(location_table)
    stalls = {}
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        # Permanent NPC identities are explicitly tagged by the native service.
        # Real players, AI companions and the time-limited scammer event are excluded.
        rows = db.execute('''SELECT c.character_id,c.name,c.town_id,c.area_id,c.pos_x,c.pos_y,
                                    i.store_slot,i.item,i.count,i.price
            FROM fake_market_bots b JOIN characters c USING(character_id)
            JOIN private_store_items i USING(character_id)
            WHERE b.bot_key LIKE 'market-spacing-v1/%'
            ORDER BY c.town_id,c.area_id,c.character_id,i.store_slot''').fetchall()
    # Release the SQLite reader before classifying and formatting stall contents.
    for row in rows:
        role = row['character_id']
        if role not in stalls:
            stalls[role] = dict(id=role, name=row['name'], town=row['town_id'], area=row['area_id'],
                location=region_names.get((row['town_id'], row['area_id']),
                                          f"城镇 {row['town_id']} / 区域 {row['area_id']}"),
                x=row['pos_x'], y=row['pos_y'], goods=[], categories=set())
        item = catalog.get(row['item'], {})
        kind = goods_category(item)
        stalls[role]['categories'].add(kind)
        stalls[role]['goods'].append(dict(id=row['item'], name=item.get('name', str(row['item'])),
            count=row['count'], price=row['price'], category=kind))
    result = []
    for stall in stalls.values():
        # Native titles follow their stock group when the exact-count planner
        # moves it. Match an observed resource signature, never guess a page
        # number from the NPC's generated name or from its current slot.
        stall['title'] = (captions or {}).get(stall['name'], stock_titles().get(stock_signature(stall['goods']), ''))
        stall['categories'] = sorted(stall['categories'])
        stall['categoryText'] = '、'.join(CATEGORIES[k] for k in stall['categories'])
        result.append(stall)
    words = str(query.get('q', '')).casefold().split()
    kind = query.get('category', '')
    if kind and kind not in CATEGORIES:
        raise ValueError('商人分类无效。')
    result = [row for row in result if (not kind or kind in row['categories']) and all(
        word in ' '.join([row['name'], row['title'], row['location'], row['categoryText']] +
                         [str(i['id']) + ' ' + i['name'] for i in row['goods']]).casefold()
        for word in words)]
    return dict(items=result, total=len(result),
                categories=[dict(id=k, name=v) for k, v in CATEGORIES.items()])
