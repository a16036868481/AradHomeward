"""Read-only, globally sorted item and quest pages for the desktop GM tool."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import time
from urllib.parse import urlencode


def number(query, key, default, low, high):
    value = int(query.get(key, default))
    if not low <= value <= high:
        raise ValueError('筛选数值超出范围：' + key)
    return value


def level_bounds(query):
    low = number(query, 'minLevel', 0, 0, 999)
    high = number(query, 'maxLevel', 999, 0, 999)
    if low > high:
        raise ValueError('最低等级不能高于最高等级。')
    return low, high


def ascending(query):
    direction = query.get('direction', 'asc')
    if direction not in ('asc', 'desc'):
        raise ValueError('排序方向无效。')
    return direction == 'asc'


def item_page(items, query, matches, *, first_page=1, default_size=48, names=None):
    low, high = level_bounds(query)
    category = query.get('category', '')
    subtype = query.get('subtype', '')
    rarity = query.get('rarity', '')
    rare = None if rarity == '' else int(rarity)
    rows = [item for item in items if
            (not category or category == 'all' or item['category'] == category) and
            (not subtype or item.get('subtype') == subtype) and
            (rare is None or item['rarity'] == rare) and
            low <= item.get('level', 0) <= high and matches(item)]
    sort = query.get('sort', 'id')
    if sort not in ('id', 'name', 'type', 'level', 'rarity'):
        raise ValueError('物品排序方式无效。')
    categories = ('equipment', 'avatar', 'consumable', 'material', 'quest', 'creature', 'other')
    names = names or {}
    def key(item):
        if sort == 'type':
            category = item.get('category', '')
            return (categories.index(category) if category in categories else len(categories),
                    item.get('subtype', ''), item.get('level', 0), item['id'])
        return (str(names.get(item.get('name', ''), item.get('name', ''))).casefold() if sort == 'name' else item.get(sort, 0), item['id'])
    rows.sort(key=key, reverse=not ascending(query))
    size = number(query, 'pageSize', default_size, 1, 200)
    pages = max(1, (len(rows) + size - 1) // size)
    requested = number(query, 'page', first_page, first_page, 100000)
    page = min(requested, pages - 1 + first_page)
    start = (page - first_page) * size
    return dict(items=rows[start:start + size], page=page, pages=pages,
                pageSize=size, total=len(rows))


class QuestBrowser:
    """Keep native quest eligibility, rewards and status; only change browsing.

    The legacy management endpoint always returns 30 rows. Collect its pages
    once, then filter and paginate the complete result, preserving reward IDs
    and choice indexes. A short cache lets dropdown changes share that snapshot.
    """
    def __init__(self, fetch, definitions, *, clock=time.monotonic):
        self.fetch = fetch
        self.definitions = Path(definitions)
        self.clock = clock
        self.lock = threading.RLock()
        self.snapshots = {}

    def invalidate(self):
        with self.lock:
            self.snapshots.clear()

    def snapshot(self, character, state):
        key = character, state
        try:
            stamp = self.definitions.stat().st_mtime_ns
        except FileNotFoundError:
            stamp = None
        with self.lock:
            cached = self.snapshots.get(key)
            if cached and self.clock() - cached[0] < 3 and cached[1] == stamp:
                return cached[2], cached[3]
            def fetch(page):
                return self.fetch('/api/quests?' + urlencode(dict(id=character, state=state, page=page)))
            first = fetch(0)
            if not first.get('ready'):
                return first, []
            rows = list(first.get('items', []))
            total = int(first.get('total', len(rows)))
            if total > 30000 or total and not rows:
                raise ValueError('任务目录未完整返回，请刷新后重试。')
            if rows:
                count = (total + len(rows) - 1) // len(rows)
                with ThreadPoolExecutor(max_workers=4) as pool:
                    for batch in pool.map(fetch, range(1, count)):
                        if not batch.get('ready') or int(batch.get('total', total)) != total:
                            raise ValueError('任务目录正在更新，请刷新后重试。')
                        rows.extend(batch.get('items', []))
            if len(rows) != total or len({row['id'] for row in rows}) != total:
                raise ValueError('任务分页有缺失或重复，请刷新后重试。')
            definitions = json.loads(self.definitions.read_text('utf-8-sig'))
            repeats = {int(row['id']): bool(row.get('repeatable')) for row in definitions}
            rows = [dict(row, repeatable=repeats.get(int(row['id']), False)) for row in rows]
            if len(self.snapshots) >= 16:
                self.snapshots.pop(next(iter(self.snapshots)))
            self.snapshots[key] = self.clock(), stamp, first, rows
            return first, rows

    def page(self, query, translations=None):
        character = number(query, 'id', 0, 1, 2147483647)
        state = query.get('state', 'all')
        group = query.get('group', 'all')
        if state not in ('all', 'available', 'active', 'completed'):
            raise ValueError('任务状态无效。')
        if group not in ('all', 'regular', 'repeatable'):
            raise ValueError('任务分组无效。')
        low, high = level_bounds(query)
        first, source = self.snapshot(character, state)
        words = query.get('q', '').casefold().split()
        translations = translations or {}
        def found(row):
            level = row.get('levels', [0])[0] if row.get('levels') else 0
            if not low <= level <= high:
                return False
            if group != 'all' and row['repeatable'] != (group == 'repeatable'):
                return False
            text = ' '.join((str(row['id']), row.get('name', ''), translations.get(row.get('name', ''), ''))).casefold()
            return all(word in text for word in words)
        rows = [row for row in source if found(row)]
        sort = query.get('sort', 'level')
        if sort not in ('id', 'name', 'level', 'type'):
            raise ValueError('任务排序方式无效。')
        def key(row):
            level = row.get('levels', [0])[0] if row.get('levels') else 0
            return ((translations.get(row.get('name', ''), row.get('name', '')).casefold(), row['id']) if sort == 'name' else
                    (level, row['id']) if sort == 'level' else
                    (row['repeatable'], level, row['id']) if sort == 'type' else (row['id'],))
        rows.sort(key=key, reverse=not ascending(query))
        size = number(query, 'pageSize', 100, 1, 200)
        pages = max(1, (len(rows) + size - 1) // size)
        page = min(number(query, 'page', 0, 0, 100000), pages - 1)
        return dict(first, items=rows[page * size:(page + 1) * size], page=page,
                    pages=pages, pageSize=size, total=len(rows))
