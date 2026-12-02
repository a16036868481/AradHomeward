"""Restore physical currency placeholders without replacing the player's save."""
from pathlib import Path
import csv
import json
import os
import subprocess
import sys

from local_profiles import ProfileStore
from save_bootstrap import preparation_lock

LEGACY_COIN = 1
USABLE_COIN = 42
MAX_STACK = 1000000


def services_stopped(root, *, include_launcher=False):
    """Defer migration if this install has a client or native service alive."""
    from assets import ROOT
    from bridge import installed_server_endpoints
    from login_service import active_session, process_path
    root = Path(root).resolve()
    if root != Path(ROOT).resolve():
        return False
    try:
        if active_session(root):
            return False
        tcp, udp = installed_server_endpoints()
        if tcp or udp:
            return False
        tasklist = Path(os.environ['SystemRoot']) / 'System32/tasklist.exe'
        output = subprocess.check_output([str(tasklist), '/fo', 'csv', '/nh'],
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=5)
        names = {'dnf.exe','a12_server.exe','a12_registration_server.exe','aradtrainer.exe','python.exe','pythonw.exe'}
        if include_launcher:
            names.add('aradhomeward.exe')
        for row in csv.reader(output.decode('mbcs', 'replace').splitlines()):
            if len(row) > 1 and row[0].casefold() in names and int(row[1]) != os.getpid():
                image = process_path(int(row[1]))
                if image is None and row[0].casefold() in {'dnf.exe','a12_server.exe','a12_registration_server.exe'}:
                    return False
                if image is not None and str(image.resolve()).casefold().startswith(str(root).casefold() + os.sep):
                    return False
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _table(db, name):
    return bool(db.execute("select 1 from sqlite_master where type='table' and name=?", (name,)).fetchone())


def _columns(db, name):
    return {row[1] for row in db.execute('pragma table_info(' + name + ')')}


def _quantity(value):
    if type(value) is not int or not 1 <= value <= MAX_STACK:
        raise ValueError('[LOGIN-INVENTORY-REPAIR] 异常复活币数量不合法，原记录已保留，请保留存档备份。')
    return value


def repair_legacy_coins(root, *, idle_check=None):
    """Convert ID 1 to the real usable coin (42), atomically and only offline."""
    root = Path(root).resolve()
    profiles = ProfileStore(root)
    idle_check = idle_check or (lambda: services_stopped(root))
    result = dict(items=0, mails=0, accountWarehouse=0, quantity=0, deferred=False)
    if not profiles.database.is_file():
        return result
    with preparation_lock(root):
        if not idle_check():
            return dict(result, deferred=True)
        with profiles.connect() as db:
            db.execute('begin immediate')
            columns = _columns(db, 'character_items')
            rows = list(db.execute('''select character_id,item_space,slot_index,item_count from character_items
                where item_key=? and item_space in (0,2)''', (LEGACY_COIN,))) if {
                    'character_id','item_space','slot_index','item_key','item_count'} <= columns else []
            mails = list(db.execute('''select id,count from character_mail
                where item=? and space=0 and claimed=0 and deleted=0''', (LEGACY_COIN,))) if {
                    'id','count','item','space','claimed','deleted'} <= _columns(db, 'character_mail') else []
            warehouse = []
            if _table(db, 'account_vault_items'):
                for row in db.execute('select account_id,slot_index,data from account_vault_items'):
                    record = json.loads(row['data'])
                    if record.get('item', {}).get('item_key') == LEGACY_COIN:
                        _quantity(record['item']['item_count'])
                        record['item']['item_key'] = USABLE_COIN
                        if 'quality_seed' in record['item']:
                            record['item']['quality_seed'] = -1
                        warehouse.append((row['account_id'], row['slot_index'], record))
            result['quantity'] = sum(_quantity(row['item_count']) for row in rows)
            result['quantity'] += sum(_quantity(row['count']) for row in mails)
            result['quantity'] += sum(record['item']['item_count'] for _, _, record in warehouse)
            if not rows and not mails and not warehouse:
                return result
            if not idle_check():
                return dict(result, quantity=0, deferred=True)
            backup = profiles.backup('repair-physical-revival-coins')
            if not idle_check():
                return dict(result, quantity=0, deferred=True)
            quality = ',quality_seed=-1' if 'quality_seed' in columns else ''
            if rows:
                result['items'] = db.execute('update character_items set item_key=?' + quality +
                    ' where item_key=? and item_space in (0,2)', (USABLE_COIN, LEGACY_COIN)).rowcount
            if mails:
                result['mails'] = db.execute('''update character_mail set item=?
                    where item=? and space=0 and claimed=0 and deleted=0''', (USABLE_COIN, LEGACY_COIN)).rowcount
            for account, slot, record in warehouse:
                db.execute('update account_vault_items set data=? where account_id=? and slot_index=?',
                    (json.dumps(record, ensure_ascii=False, separators=(',', ':')), account, slot))
            result['accountWarehouse'] = len(warehouse)
            result['backup'] = str(backup)
    return result
