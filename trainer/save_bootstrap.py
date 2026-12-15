"""Preserve existing saves, migrate legacy installs and initialize clean installs.

Public archives contain only immutable templates, never an active save path.
SQLite backup includes committed WAL data; legacy files are retained untouched.
"""
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
import uuid

from save_paths import database_path, legacy_database_path, save_directory

# The native service resolves these relative to its PVF/data directory. They
# must follow Script.pvf into saves too; root-only migration omitted them.
NATIVE_SCRIPT_FILES = ('script/member_cnt_config.tbl', 'script/member_exp.tbl',
                       'script/member_reward_config.etc')
LEGACY_SP_TABLE_SHA256 = '3fd0df1ab30dbf05d8f2a3ef00b82e1ee070c2f751162c8ab3040f9f8b297732'


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(256 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), 'utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def preparation_lock(root):
    import msvcrt
    folder = Path(root) / 'setup'
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / 'save-init.lock').open('a+b') as stream:
        if stream.seek(0, 2) == 0:
            stream.write(b'\0'); stream.flush()
        deadline = time.monotonic() + 30
        while True:
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('[LOGIN-SAVE-BUSY] 另一个存档迁移尚未完成，请稍后重试。')
                time.sleep(.1)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def inspect(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=8)) as db:
        if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise sqlite3.DatabaseError('Save integrity check failed')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'accounts', 'characters'} <= tables:
            raise sqlite3.DatabaseError('Save tables are missing')
        profiles = 'dnf60_local_profiles' if 'dnf60_local_profiles' in tables else 'accounts'
        accounts = db.execute('SELECT count(*) FROM ' + profiles).fetchone()[0]
        if 'dnf60_lan_guests' in tables and profiles != 'accounts':
            accounts += db.execute('SELECT count(*) FROM dnf60_lan_guests').fetchone()[0]
        sql = 'SELECT count(*) FROM characters WHERE 1'
        for table in ('ai_companion_characters', 'fake_market_bots'):
            if table in tables:
                sql += ' AND NOT EXISTS (SELECT 1 FROM ' + table + ' WHERE character_id=characters.character_id)'
        return dict(accounts=accounts, characters=db.execute(sql).fetchone()[0])


def snapshot(source, destination):
    # Import locally to keep path resolution independent of profile initialization.
    from local_profiles import copy_verified_save
    destination.parent.mkdir(parents=True, exist_ok=True)
    copy_verified_save(source, destination)
    return inspect(destination)


def backup(root, database, action):
    folder = save_directory(root) / 'backups' / (datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    target = folder / 'dnf_a12.sqlite'
    snapshot(database, target)
    atomic_json(folder / 'COMPLETE.json', dict(action=action, time=datetime.now().astimezone().isoformat(),
                                             databaseSha256=digest(target), quick_check='ok'))
    return folder


def recovery_candidates(root):
    roots = (Path(root) / 'backups', save_directory(root) / 'backups',
             legacy_database_path(root).parent / 'db_backups')
    candidates = []
    for parent in roots:
        if not parent.is_dir():
            continue
        for pattern in ('*/dnf_a12.sqlite', '*/*/dnf_a12.sqlite'):
            for path in parent.glob(pattern):
                try:
                    path.resolve().relative_to(parent.resolve())
                except ValueError:
                    continue
                marker = path.with_name('COMPLETE.json')
                legacy_marker = path.with_name('COMPLETE.txt')
                if not marker.is_file() and not legacy_marker.is_file():
                    continue
                try:
                    if marker.is_file():
                        info = json.loads(marker.read_text('utf-8-sig'))
                        if info.get('databaseSha256') != digest(path):
                            continue
                    if any(path.with_name(path.name + suffix).is_file() for suffix in ('-wal', '-journal')):
                        continue
                    counts = inspect(path)
                    if counts['accounts'] or counts['characters']:
                        candidates.append(path)
                except (OSError, ValueError, sqlite3.Error):
                    continue
    # Names generated by both the legacy and new backup code are chronological.
    return sorted(set(candidates), key=lambda path: (path.parent.name, path.stat().st_mtime_ns), reverse=True)


def _publish_new(source, destination):
    with tempfile.TemporaryDirectory(prefix='.save-', dir=str(destination.parent)) as work:
        staged = Path(work) / 'dnf_a12.sqlite'
        snapshot(source, staged)
        # Windows rename fails if the destination appeared meanwhile. Never replace it.
        if os.name == 'nt':
            os.rename(staged, destination)
        else:
            os.link(staged, destination)


def create_default(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.default-', dir=str(destination.parent)) as work:
        staged = Path(work) / 'value'
        shutil.copyfile(source, staged)
        try:
            if os.name == 'nt':
                os.rename(staged, destination)
            else:
                os.link(staged, destination)
        except FileExistsError:
            pass


def prepare(root):
    root = Path(root).resolve()
    with preparation_lock(root):
        return _prepare(root)


def _prepare(root):
    target = database_path(root)
    legacy = legacy_database_path(root)
    folder = save_directory(root)
    marker = root / 'setup/saves-migrated.json'
    descriptor = root / 'runtime/defaults/save-template.json'
    defaults = json.loads(descriptor.read_text('utf-8-sig')) if descriptor.is_file() else None
    template = root / 'runtime/defaults/dnf_a12.sqlite'
    if defaults:
        if defaults.get('schema') != 1 or digest(template) != defaults['databaseSha256'] or inspect(template) != dict(accounts=0, characters=0):
            raise RuntimeError('[LOGIN-SAVE-TEMPLATE] 初始存档模板校验失败，请重新完整解压新版。')
    old_state = json.loads(marker.read_text('utf-8-sig')) if marker.is_file() else {}
    source = None
    action = 'preserved'
    from save_recovery import SUFFIXES, ensure_existing
    if target.is_file():
        ensure_existing(root, inspect)
    elif any(target.with_name(target.name + suffix).exists() for suffix in SUFFIXES[1:]):
        raise RuntimeError('[LOGIN-SAVE-MISSING] 存档主文件缺失但日志仍在。请保留整个 saves，已停止创建空存档。')
    elif legacy.is_file() and not old_state:
        counts = inspect(legacy)
        if counts['accounts'] or counts['characters']:
            source, action = legacy, 'migrated'
        elif defaults and legacy.stat().st_size == template.stat().st_size and digest(legacy) == defaults['databaseSha256']:
            candidates = recovery_candidates(root)
            if candidates:
                source, action = candidates[0], 'recovered'
            else:
                source, action = legacy, 'migrated'
        else:
            source, action = legacy, 'migrated'
    else:
        candidates = recovery_candidates(root)
        if candidates:
            source, action = candidates[0], 'recovered'
        elif old_state or (root/'setup/local-identity.json').exists():
            raise RuntimeError('[LOGIN-SAVE-MISSING] saves 存档缺失，且没有可验证的自动备份。已停止创建空存档。')
        elif defaults:
            source, action = template, 'initialized'
        else:
            raise RuntimeError('[LOGIN-DATABASE-MISSING] 未找到存档或初始模板，请完整解压新版或恢复自己的备份。')
    folder.mkdir(parents=True, exist_ok=True)
    if source is not None:
        backup(root, source, 'before-' + action)
        _publish_new(source, target)
    old_key = root / 'setup/private/lan-player.key'
    new_key = folder / 'lan-player.key'
    if not new_key.exists() and old_key.is_file():
        key = old_key.read_bytes()
        if len(key) != 32:
            raise RuntimeError('[LOGIN-SAVE-IDENTITY] 原联机身份文件损坏，已停止迁移。')
        create_default(old_key, new_key)
    revision = hashlib.sha256(Path(__file__).read_bytes() + (descriptor.read_bytes() if defaults else b'')).hexdigest()
    if action == 'preserved' and old_state.get('revision') != revision:
        backup(root, target, 'before-update')
    # The native server supports --data-dir. Keep all native policies and the
    # management service on that same directory as their database.
    server = legacy.parent
    assets = defaults.get('serverFiles', []) if defaults else [
        dict(name=p.name, mutable=p.suffix.lower() in ('.ini', '.tsv', '.etc'))
        for p in (server.iterdir() if server.is_dir() else ()) if p.is_file() and p.suffix.lower() in ('.ini', '.tsv', '.etc', '.pvf', '.json')
        and not p.name.endswith(('status.json', 'session.json'))]
    assets = list(assets)
    known = {entry['name'] for entry in assets}
    # Also repair already-extracted older packages whose descriptor omitted
    # the auxiliary scripts. New packages pin them in the descriptor.
    for name in NATIVE_SCRIPT_FILES:
        if name not in known and (server / name).is_file():
            assets.append(dict(name=name, mutable=False, sha256=digest(server / name)))
    for entry in assets:
        name = entry['name']
        if (Path(name).name != name or '/' in name or '\\' in name) and name not in NATIVE_SCRIPT_FILES:
            raise ValueError('Invalid save data template path')
        destination = folder / name
        packaged = root / 'runtime/defaults/server' / name
        original = server / name
        candidate = original if entry['mutable'] and original.is_file() and not old_state else packaged
        if not candidate.is_file():
            candidate = original
        # The previous bundled fallback used the A66 progression curve.
        # Switch that exact file to the new default, including legacy installs.
        installed = destination if destination.is_file() else candidate
        migrate_sp_table = (name == 'sp_table.etc' and packaged.is_file() and installed.is_file()
                            and entry.get('sha256') not in (None, LEGACY_SP_TABLE_SHA256)
                            and digest(installed) == LEGACY_SP_TABLE_SHA256)
        if migrate_sp_table:
            candidate = packaged
        if not candidate.is_file():
            raise FileNotFoundError('Missing native data template: ' + name)
        if destination.is_file() and not migrate_sp_table and (entry['mutable'] or old_state.get('revision') == revision):
            continue
        if (not entry['mutable'] or migrate_sp_table) and entry.get('sha256') and digest(candidate) != entry['sha256']:
            raise RuntimeError('[LOGIN-SAVE-ASSETS] 游戏数据模板校验失败，请完整解压新版。存档已保留。')
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            shutil.copyfile(candidate, temporary)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    # Player-created policy files may not exist in a clean public template.
    if not old_state and server.is_dir():
        for original in server.iterdir():
            if original.is_file() and (original.suffix.lower() in ('.ini', '.etc', '.tsv') or original.name == 'channel_runtime.txt'):
                destination = folder / original.name
                if not destination.exists():
                    shutil.copyfile(original, destination)
    if defaults:
        for name in defaults.get('settings', []):
            destination = root / name
            if destination.exists():
                continue
            candidate = root / 'runtime/defaults/settings' / name
            create_default(candidate, destination)
    guide = folder / 'README.txt'
    if not guide.exists():
        guide.write_text('主存档：dnf_a12.sqlite，包含账号、角色、物品、任务、邮件和账号仓库。\n'
                         '退出游戏并等待后台服务关闭后，可复制整个 saves 文件夹备份或换电脑。\n'
                         '自动备份在 backups 中。其余文件由游戏服务维护，请一起保留。\n'
                         'Main save: dnf_a12.sqlite. Close the game and its services before copying this entire folder.\n'
                         'Automatic backups are in backups. Keep the remaining native data files together.\n', 'utf-8-sig')
    state = dict(schema=1, revision=revision, database='saves/dnf_a12.sqlite',
                 action=action, time=datetime.now().astimezone().isoformat())
    if action != 'preserved' or old_state.get('revision') != revision:
        atomic_json(marker, state)
        atomic_json(root/'logs/save-update.json', state)
    return target
