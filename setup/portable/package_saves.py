"""Create a full ZIP that can be extracted over an existing installation safely."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import time
from zipfile import ZipFile, ZIP_DEFLATED

SERVER = 'DNF60_ACT12/ACT12_Server/'
ACTIVE = SERVER + 'dnf_a12.sqlite'
SEED = 'runtime/defaults/dnf_a12.sqlite'
DESCRIPTOR = 'runtime/defaults/save-template.json'
SETTINGS = {'setup/gameplay.ini', 'setup/town-speed.txt', 'localization/selected.ini',
            'DNF60_ACT12/ACT12/config/registration.json'}
SERVER_MUTABLE = {'.ini', '.etc', '.tsv'}
NATIVE_SCRIPT_FILES = ('script/member_cnt_config.tbl', 'script/member_exp.tbl',
                       'script/member_reward_config.etc')


def stream_digest(stream):
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024*1024), b''):
        digest.update(block)
    return digest.hexdigest()


def safe_path(name):
    path = PurePosixPath(name)
    if not name or path.is_absolute() or path.as_posix() != name or '..' in path.parts or '\\' in name or ':' in name:
        raise ValueError('Unsafe package path: ' + name)
    return path


def mutable_server(name):
    return name.startswith(SERVER) and '/' not in name[len(SERVER):] and (
        PurePosixPath(name).suffix.lower() in SERVER_MUTABLE or name[len(SERVER):] in ('config.json', 'gm_progression.json'))


def forbidden(name):
    parts = tuple(part.casefold() for part in safe_path(name).parts)
    return (parts[0] in ('saves', 'backups', 'logs') or 'private' in parts or
            parts[-1] in ('local-account.json', 'local-identity.json', 'saves-migrated.json', 'save-init.lock') or
            parts[-1].endswith(('.pfx', '.pem', '.key', '.sqlite-wal', '.sqlite-shm', '.sqlite-journal')))


def dumps(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def package(base, output, overlays=()):
    sources = []
    try:
        sources = [ZipFile(path) for path in (base, *overlays)]
        files = {}
        for archive in sources:
            seen = set()
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                name = entry.filename
                safe_path(name)
                if name.casefold() in seen or forbidden(name):
                    raise ValueError('Duplicate or player-owned package entry: ' + name)
                seen.add(name.casefold())
                files[name] = archive, name
        if len({name.casefold() for name in files}) != len(files):
            raise ValueError('Case-conflicting archive paths')

        def read(name):
            archive, member = files[name]
            return archive.read(member)

        seed = read(ACTIVE if ACTIVE in files else SEED)
        with tempfile.TemporaryDirectory() as work:
            seed_file = Path(work) / 'seed.sqlite'
            seed_file.write_bytes(seed)
            with closing(sqlite3.connect(seed_file)) as db:
                assert db.execute('PRAGMA quick_check').fetchone() == ('ok',)
                for table in ('accounts', 'characters', 'dnf60_local_profiles', 'character_mail', 'dnf_event_log'):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                        if db.execute('SELECT count(*) FROM ' + table).fetchone() != (0,):
                            raise ValueError('A public template must not contain player data: ' + table)
        descriptor = json.loads(read(DESCRIPTOR)) if DESCRIPTOR in files else dict(schema=1, serverFiles=[], settings=[])
        descriptor['databaseSha256'] = hashlib.sha256(seed).hexdigest()
        server_files = {entry['name']: entry for entry in descriptor['serverFiles']}
        settings = set(descriptor['settings'])
        renamed = {ACTIVE: SEED} if ACTIVE in files else {}
        for name in sorted(files):
            if name in SETTINGS:
                renamed[name] = 'runtime/defaults/settings/' + name
                settings.add(name)
            if name.startswith(SERVER) and (
                    '/' not in name[len(SERVER):] and PurePosixPath(name).suffix.lower() in ('.ini', '.etc', '.tsv', '.pvf', '.json')
                    or name[len(SERVER):] in NATIVE_SCRIPT_FILES):
                if name == ACTIVE or name.endswith(('status.json', 'session.json')):
                    continue
                is_mutable = mutable_server(name)
                server_files[name[len(SERVER):]] = dict(name=name[len(SERVER):], mutable=is_mutable,
                                                       sha256=hashlib.sha256(read(name)).hexdigest())
                if is_mutable:
                    renamed[name] = 'runtime/defaults/server/' + name[len(SERVER):]
        descriptor['settings'] = sorted(settings)
        descriptor['serverFiles'] = [server_files[name] for name in sorted(server_files)]
        generated = {SEED: seed, DESCRIPTOR: dumps(descriptor)}
        generated.update({new: read(old) for old, new in renamed.items()})
        locale = json.loads(read('localization/manifest.json'))
        for name in list(locale['runtimeHashes']):
            if name in renamed:
                del locale['runtimeHashes'][name]
            elif name in files:
                locale['runtimeHashes'][name] = hashlib.sha256(read(name)).hexdigest()
        for name in ('trainer/save_paths.py', 'trainer/save_bootstrap.py', 'trainer/save_recovery.py'):
            if name in files:
                locale['runtimeHashes'][name] = hashlib.sha256(read(name)).hexdigest()
        generated['localization/manifest.json'] = dumps(locale)
        info = json.loads(read('release-info.json'))
        info['saveLayout'] = dict(version=1, directory='saves', database='saves/dnf_a12.sqlite',
                                  archiveContainsActiveSave=False, legacyMigration=True)
        generated['release-info.json'] = dumps(info)
        manifest = json.loads(read('setup/package-sha256.json'))
        rows = {row['path']: row for row in manifest['files'] if row['path'] != ACTIVE}
        for old, new in renamed.items():
            row = rows.pop(old, None)
            if row:
                rows[new] = dict(path=new, sha256=hashlib.sha256(read(old)).hexdigest())
        for name in files:
            if name in renamed:
                continue
            if name in rows or name.endswith(('.exe', '.dll', '.py')):
                rows[name] = dict(path=name, sha256=hashlib.sha256(generated.get(name, read(name))).hexdigest())
        rows[SEED] = dict(path=SEED, sha256=descriptor['databaseSha256'])
        manifest['files'] = [rows[name] for name in sorted(rows)]
        generated['setup/package-sha256.json'] = dumps(manifest)
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix('.building.zip')
        names = set()
        try:
            with ZipFile(temporary, 'w', ZIP_DEFLATED, compresslevel=6) as archive:
                checkpoint = time.monotonic()
                for name, (origin, member) in sorted(files.items()):
                    destination = renamed.get(name, name)
                    if destination in generated:
                        continue
                    if destination in names or forbidden(destination):
                        raise ValueError('Conflicting output: ' + destination)
                    names.add(destination)
                    with origin.open(member) as src, archive.open(destination, 'w') as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                    if time.monotonic() - checkpoint >= 25:
                        print('Packed', len(names), 'entries.', flush=True)
                        checkpoint = time.monotonic()
                for name, data in generated.items():
                    if name in names or forbidden(name):
                        raise ValueError('Conflicting generated output: ' + name)
                    names.add(name)
                    archive.writestr(name, data)
            with ZipFile(temporary) as archive:
                print('Verifying archive checksums and save exclusions.', flush=True)
                assert ACTIVE not in archive.namelist()
                assert not any(forbidden(name) or name in SETTINGS for name in archive.namelist())
                assert archive.testzip() is None
                for row in manifest['files']:
                    with archive.open(row['path']) as stream:
                        assert stream_digest(stream) == row['sha256'], row['path']
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
        return descriptor
    finally:
        for archive in sources:
            archive.close()


def create_patch(base, full, output):
    """Include generated native indexes even when their release bytes are unchanged."""
    with ZipFile(base) as older, ZipFile(full) as current, ZipFile(output, 'w', ZIP_DEFLATED, compresslevel=6) as patch:
        previous = {entry.filename: (entry.CRC, entry.file_size) for entry in older.infolist()}
        descriptor = json.loads(current.read(DESCRIPTOR))
        required = {SERVER + entry['name'] for entry in descriptor['serverFiles'] if not entry['mutable']}
        for entry in current.infolist():
            if forbidden(entry.filename) or entry.filename == ACTIVE:
                raise ValueError('Full release contains an active save path')
            if entry.filename in required or (entry.CRC, entry.file_size) != previous.get(entry.filename):
                patch.writestr(entry.filename, current.read(entry.filename))
    with ZipFile(output) as patch:
        assert patch.testzip() is None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--overlay', action='append', type=Path, default=[])
    args = parser.parse_args()
    package(args.base, args.output, args.overlay)
    print(args.output, flush=True)
