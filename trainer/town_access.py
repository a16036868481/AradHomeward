# Copyright (c) 2026 eirros. All rights reserved.
"""Keep saved entry towns reachable when the account plays with GM disabled."""

from functools import lru_cache
import re

from assets import Pvf


STARTER_TOWN = 1
TOWN_ENTRY_DUNGEON = re.compile(r'(?m)^[ \t]*\[dungeon what must be cleared\][ \t]+(-?\d+)')
TOWN_AREA = re.compile(r'\[area\]\s*(\d+)\b(.*?)\[/area\]', re.DOTALL)
LOGIN_GATE = re.compile(r'\x60\[gate\]\x60\s+(\d+)\s+(\d+)')


@lru_cache(maxsize=1)
def town_access(pvf_path):
    pvf = Pvf(pvf_path)
    requirements = {}
    starter_gate = None
    for town, path in re.findall(r'(?m)^[ \t]*(\d+)[ \t]+\x60([^\x60\r\n]+)\x60', pvf.text('town/town.lst')):
        town = int(town)
        script = '\n'.join(line.split('//', 1)[0] for line in pvf.text('town/' + path).splitlines())
        match = TOWN_ENTRY_DUNGEON.search(script)
        if match and int(match[1]) > 0:
            requirements[town] = int(match[1])
        if town == STARTER_TOWN:
            for area, contents in TOWN_AREA.findall(script):
                gate = LOGIN_GATE.search(contents)
                if gate:
                    starter_gate = (town, int(area), int(gate[1]), int(gate[2]))
                    break
    if starter_gate is None or STARTER_TOWN in requirements:
        raise ValueError('No accessible starter town login gate')
    return requirements, starter_gate


def restore_saved_town(db, account_id, character_id, saved_town, required_dungeon, spawn):
    # Native dungeon difficulties are shared by all characters on the account.
    # The first genuine normal clear unlocks difficulty 1.
    cursor = db.execute('''
        UPDATE characters SET town_id=?,area_id=?,pos_x=?,pos_y=?,direction=0
        WHERE character_id=? AND account_id=? AND town_id=?
          AND EXISTS (SELECT 1 FROM accounts WHERE account_id=? AND gm_enabled=0)
          AND NOT EXISTS (
            SELECT 1 FROM character_dungeon_permissions p
              JOIN characters c ON c.character_id=p.character_id
            WHERE c.account_id=? AND p.dungeon_id=? AND p.difficulty>0
          )
        ''', (*spawn, character_id, account_id, saved_town, account_id, account_id, required_dungeon))
    return cursor.rowcount == 1
