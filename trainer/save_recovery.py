"""Recover an existing local game save after an interrupted SQLite transaction.

This module also runs on preview.68 with its original save_bootstrap module.
Only the live saves database is eligible. Templates, legacy locations, and
verified backups remain read-only inputs to the normal migration code.
"""
from contextlib import closing, contextmanager, ExitStack
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import tempfile
import uuid

NAME = 'dnf_a12.sqlite'
SUFFIXES = ('', '-journal', '-wal', '-shm')
BUSY = '[LOGIN-DATABASE-BUSY] 存档正在使用或已发生变化。请退出游戏、修改器和服务后重试。'
DENIED = ('[LOGIN-DATABASE-READONLY] 存档目录或数据库无法写入。请关闭游戏及服务，'
          '检查 saves 的写入权限，保留整个 saves 和数据库日志文件。')
SPACE = '[LOGIN-SAVE-SPACE] 磁盘空间不足，无法安全备份和验证存档。请腾出空间后重试。'
UNSAFE = '[LOGIN-SAVE-PATH] 存档路径或文件不是独立的本地普通文件。请检查链接或目录。'


def readonly_error(exc):
    return (getattr(exc, 'sqlite_errorcode', 0) & 255 == 8 or
            'readonly database' in str(exc).lower() or 'read-only database' in str(exc).lower())


def _linked(info):
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _regular_folder(folder):
    info = folder.lstat()
    if _linked(info) or not stat.S_ISDIR(info.st_mode):
        raise RuntimeError(UNSAFE)


def _state(database):
    """Fingerprint the main file and only its own SQLite sidecars."""
    result = {}
    for suffix in SUFFIXES:
        path = database.with_name(NAME + suffix)
        try:
            info = path.lstat()
        except FileNotFoundError:
            if suffix:
                continue
            raise RuntimeError('[LOGIN-SAVE-MISSING] 未找到 saves/dnf_a12.sqlite，未创建空存档。')
        if _linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError(UNSAFE)
        result[path] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                        bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_READONLY))
    return result


@contextmanager
def _shared_read(path):
    """On Windows deny concurrent writes/deletes while preserving the pre-recovery bytes."""
    if os.name != 'nt':
        with path.open('rb') as src:
            yield src
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    open_file.restype = w.HANDLE
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
    handle = open_file(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(w.HANDLE(handle))
        raise
    with os.fdopen(fd, 'rb') as src:
        yield src


def _check_rw(path, inspect):
    # mode=rw refuses to create a missing save. BEGIN IMMEDIATE lets SQLite
    # recover its own journal under its own locks. Never unlink a live log.
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=5)) as db:
        db.execute('BEGIN IMMEDIATE')
        db.rollback()
    return inspect(path)


def _recover(root, database, state, inspect, reason):
    folder = database.parent
    backups = folder / 'backups'
    backups.mkdir(exist_ok=True)
    _regular_folder(backups)
    needed = sum(row[2] for row in state.values())
    if shutil.disk_usage(folder).free < 2 * needed + 1024 * 1024:
        raise RuntimeError(SPACE)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8]
    original = backups / (stamp + '-before-sqlite-recovery')
    with tempfile.TemporaryDirectory(dir=str(backups), prefix='.check-') as work:
        raw = Path(work) / 'original'
        raw.mkdir()
        files = {}
        with ExitStack() as stack:
            readers = {p: stack.enter_context(_shared_read(p)) for p in state}
            if _state(database) != state:
                raise RuntimeError(BUSY)
            for path, src in readers.items():
                target = raw / (path.name + '.raw')
                checksum = hashlib.sha256()
                with target.open('xb') as dest:
                    while True:
                        part = src.read(256 * 1024)
                        if not part:
                            break
                        checksum.update(part)
                        dest.write(part)
                    dest.flush()
                    os.fsync(dest.fileno())
                if target.stat().st_size != state[path][2]:
                    raise RuntimeError(BUSY)
                files[path.name] = dict(sha256=checksum.hexdigest(), readonly=state[path][-1])
                # A WAL index is transient. SQLite rebuilds it in the test folder.
                if not path.name.endswith('-shm'):
                    shutil.copyfile(target, Path(work) / path.name)
            if _state(database) != state:
                raise RuntimeError(BUSY)
            verified = _check_rw(Path(work) / NAME, inspect)
            # No COMPLETE marker: raw images must never be auto-imported.
            report = dict(reason=reason, files=files, checkedCopy=True)
            (raw / 'RECOVERY.json').write_text(json.dumps(report, indent=2), 'utf-8')
            os.rename(raw, original)
    if _state(database) != state:
        raise RuntimeError(BUSY)
    changed = []
    try:
        # On Windows chmod only toggles the read-only attribute, never the ACL.
        for path, row in state.items():
            if row[-1]:
                os.chmod(path, stat.S_IWRITE)
                changed.append(path)
        if _check_rw(database, inspect) != verified:
            raise RuntimeError('[LOGIN-SAVE-CHANGED] 恢复前后的存档记录不一致，请保留 saves/backups。')
    except BaseException:
        for path in changed:
            try:
                info = path.lstat()
                if not _linked(info) and (info.st_dev, info.st_ino) == state[path][:2]:
                    os.chmod(path, stat.S_IREAD)
            except OSError:
                pass
        raise
    try:
        from save_bootstrap import atomic_json
        atomic_json(root/'logs/save-recovery.json', dict(ok=True, reason=reason, backup=original.name,
                                                       readonlyAttributesCleared=len(changed)))
    except OSError:
        pass
    return 'recovered'


def ensure_existing(root, inspect, probe=False):
    """Caller holds preparation_lock. The healthy startup path stays read-only."""
    root = Path(root).resolve()
    database = root / 'saves' / NAME
    try:
        _regular_folder(database.parent)
        state = _state(database)
        if any(row[-1] for row in state.values()):
            reason = 'windows-readonly'
        else:
            try:
                inspect(database)
            except sqlite3.Error as exc:
                if not readonly_error(exc):
                    raise
                reason = getattr(exc, 'sqlite_errorname', 'SQLITE_READONLY')
                state = _state(database)
            else:
                if probe:
                    _check_rw(database, inspect)
                return 'healthy'
        return _recover(root, database, state, inspect, reason)
    except sqlite3.Error as exc:
        if readonly_error(exc):
            raise RuntimeError(DENIED) from exc
        raise
    except OSError as exc:
        if getattr(exc, 'winerror', None) in (32, 33):
            raise RuntimeError(BUSY) from exc
        if exc.errno == 28 or getattr(exc, 'winerror', None) == 112:
            raise RuntimeError(SPACE) from exc
        if isinstance(exc, PermissionError):
            raise RuntimeError(DENIED) from exc
        raise


def main():
    if sys.stdout is not None:
        sys.stdout.reconfigure(errors='replace')
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root/'trainer'))
    from save_bootstrap import inspect, preparation_lock
    if not (root/'saves'/NAME).is_file():
        print('[LOGIN-SAVE-MISSING] 未找到 saves/dnf_a12.sqlite。请把工具解压到原游戏根目录。')
        return 1
    try:
        with preparation_lock(root):
            result = ensure_existing(root, inspect, probe=True)
    except sqlite3.Error as exc:
        if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
            print(BUSY)
        else:
            print('[LOGIN-DATABASE] 存档检查未通过，未创建新存档。请保留 saves 文件夹。')
            print(getattr(exc, 'sqlite_errorname', 'SQLITE_ERROR'))
        return 1
    except (OSError, RuntimeError) as exc:
        print(str(exc) if str(exc).startswith('[LOGIN-') else
              '[LOGIN-SAVE-IO] 操作失败。请检查 saves 权限及磁盘空间，保留原存档。')
        return 1
    if result == 'recovered':
        print('存档已恢复，完整性及读写检查通过。修复前的文件已保存在 saves/backups。')
    else:
        print('存档完整性及读写检查通过，无需修复。')
    print('请正常启动游戏。Save check passed. Start the game normally.')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] != ['--repair-save']:
        raise SystemExit('Use RepairSave.cmd from the game directory.')
    raise SystemExit(main())
