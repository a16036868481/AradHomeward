"""Cover-update safety, legacy WAL migration and verified backup recovery."""
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE/'trainer'))
import save_bootstrap as bootstrap
from save_paths import database_path, legacy_database_path

spec = importlib.util.spec_from_file_location('package_saves', SOURCE/'setup/portable/package_saves.py')
packager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packager)


def database(path, progress=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript('''CREATE TABLE accounts(account_id INTEGER PRIMARY KEY, account_name TEXT,password TEXT);
            CREATE TABLE characters(character_id INTEGER PRIMARY KEY,account_id INTEGER,name TEXT,level INTEGER);
            CREATE TABLE dnf60_local_profiles(profile_id TEXT,account_id INTEGER,display_name TEXT);
            CREATE TABLE character_items(character_id INTEGER,item_key INTEGER,item_count INTEGER);
            CREATE TABLE character_quests(character_id INTEGER,quest_id INTEGER);
            CREATE TABLE character_mail(character_id INTEGER,item INTEGER,count INTEGER);
            CREATE TABLE character_account_vault(account_id INTEGER,item_key INTEGER,item_count INTEGER);
        ''')
        if progress:
            db.executescript('''INSERT INTO accounts VALUES(1,'900000001','test-only-secret');
                INSERT INTO characters VALUES(1,1,'Update QA',60);
                INSERT INTO dnf60_local_profiles VALUES('qa',1,'Kept account');
                INSERT INTO character_items VALUES(1,3037,10000);
                INSERT INTO character_quests VALUES(1,321);
                INSERT INTO character_mail VALUES(1,7377,10);
                INSERT INTO character_account_vault VALUES(1,9,1);''')


def clean_templates(root):
    seed = root/'runtime/defaults/dnf_a12.sqlite'
    database(seed)
    files = []
    for name, mutable, data in [('server.ini',True,b'[network]\nport=7001\n'),
                                 ('Script.pvf',False,b'test immutable asset')]:
        target=root/'runtime/defaults/server'/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
        files.append(dict(name=name,mutable=mutable,sha256=hashlib.sha256(data).hexdigest()))
    (seed.parent/'save-template.json').write_text(json.dumps(dict(schema=1,
        databaseSha256=bootstrap.digest(seed),serverFiles=files,settings=[])), 'utf-8')
    return seed


class SaveUpdateTests(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root=Path(self.work.name)
        self.seed=clean_templates(self.root)

    def test_first_install_and_repeated_prepare_never_reset_progress(self):
        target=bootstrap.prepare(self.root)
        self.assertEqual(target,database_path(self.root))
        with closing(sqlite3.connect(target)) as db,db:
            db.execute("INSERT INTO accounts VALUES(1,'qa','secret')")
        before=target.read_bytes()
        bootstrap.prepare(self.root)
        self.assertEqual(target.read_bytes(),before)

    def test_auxiliary_mentor_scripts_follow_native_data_directory(self):
        for name in bootstrap.NATIVE_SCRIPT_FILES:
            original=legacy_database_path(self.root).parent/name
            original.parent.mkdir(parents=True,exist_ok=True)
            original.write_bytes(('qa-'+name).encode())
        target=bootstrap.prepare(self.root)
        before=target.read_bytes()
        for name in bootstrap.NATIVE_SCRIPT_FILES:
            self.assertEqual((self.root/'saves'/name).read_bytes(),('qa-'+name).encode())
        bootstrap.prepare(self.root)
        self.assertEqual(target.read_bytes(),before)

    def test_only_previous_stock_skill_table_is_replaced_during_prepare(self):
        old = b'[sp table]\n1 0\n2 55\n[/sp table]\n'
        custom = old.replace(b'55', b'60')
        new = (SOURCE/'setup/portable/sp_table.etc').read_bytes()
        for path, before, after in (
            ('saves/sp_table.etc', old, new),
            ('saves/sp_table.etc', custom, custom),
            ('DNF60_ACT12/ACT12_Server/sp_table.etc', old, new),
            ('DNF60_ACT12/ACT12_Server/sp_table.etc', custom, custom),
        ):
            with self.subTest(path=path, custom=before == custom), tempfile.TemporaryDirectory() as workspace:
                root = Path(workspace)
                clean_templates(root)
                target = database_path(root)
                database(target, True)
                save = target.read_bytes()
                original = root/path
                original.parent.mkdir(parents=True, exist_ok=True)
                original.write_bytes(before)
                packaged = root/'runtime/defaults/server/sp_table.etc'
                packaged.write_bytes(new)
                descriptor = root/'runtime/defaults/save-template.json'
                data = json.loads(descriptor.read_text(encoding='utf-8'))
                data['serverFiles'].append(dict(name=packaged.name, mutable=True, sha256=bootstrap.digest(packaged)))
                descriptor.write_text(json.dumps(data), encoding='utf-8')
                with patch.object(bootstrap, 'LEGACY_SP_TABLE_SHA256', hashlib.sha256(old).hexdigest()):
                    for _ in range(2):
                        bootstrap.prepare(root)
                        self.assertEqual((root/'saves/sp_table.etc').read_bytes(), after)
                        self.assertEqual(target.read_bytes(), save)

    def test_nested_native_asset_paths_are_restricted(self):
        descriptor=self.root/'runtime/defaults/save-template.json'
        data=json.loads(descriptor.read_text('utf-8'))
        data['serverFiles'].append(dict(name='../outside.tbl',mutable=False))
        descriptor.write_text(json.dumps(data),'utf-8')
        with self.assertRaisesRegex(ValueError,'Invalid save data template path'):
            bootstrap.prepare(self.root)

    def test_migrate_committed_wal_and_keep_all_game_tables(self):
        old=legacy_database_path(self.root)
        database(old,True)
        before=old.read_bytes()
        with closing(sqlite3.connect(old)) as writer:
            writer.execute('PRAGMA journal_mode=WAL')
            writer.execute('PRAGMA wal_autocheckpoint=0')
            writer.execute('UPDATE characters SET level=59')
            writer.commit()
            target=bootstrap.prepare(self.root)
            with closing(sqlite3.connect(target)) as db:
                self.assertEqual(db.execute('SELECT level FROM characters').fetchone(),(59,))
                self.assertEqual(db.execute('SELECT item_count FROM character_items').fetchone(),(10000,))
                self.assertEqual(db.execute('SELECT quest_id FROM character_quests').fetchone(),(321,))
                self.assertEqual(db.execute('SELECT count FROM character_mail').fetchone(),(10,))
                self.assertEqual(db.execute('SELECT item_count FROM character_account_vault').fetchone(),(1,))
        self.assertTrue(old.is_file())
        self.assertTrue(list((self.root/'saves/backups').glob('*/COMPLETE.json')))

    def test_saves_is_authoritative_if_old_package_reappears(self):
        target=database_path(self.root)
        database(target,True)
        old=legacy_database_path(self.root)
        old.parent.mkdir(parents=True)
        old.write_bytes(self.seed.read_bytes())
        before=target.read_bytes()
        bootstrap.prepare(self.root)
        self.assertEqual(target.read_bytes(),before)

    def test_recover_old_overwrite_only_from_verified_player_backup(self):
        old=legacy_database_path(self.root)
        database(old,True)
        backup=bootstrap.backup(self.root,old,'game-exit')
        old.write_bytes(self.seed.read_bytes())
        bootstrap.prepare(self.root)
        self.assertEqual(bootstrap.inspect(database_path(self.root)),dict(accounts=1,characters=1))
        self.assertEqual(json.loads((self.root/'logs/save-update.json').read_text('utf-8'))['action'],'recovered')

    def test_broken_save_and_failed_backup_never_create_or_replace_target(self):
        old=legacy_database_path(self.root)
        old.parent.mkdir(parents=True)
        old.write_bytes(b'broken original save')
        with self.assertRaises(sqlite3.DatabaseError):bootstrap.prepare(self.root)
        self.assertFalse(database_path(self.root).exists())
        self.assertEqual(old.read_bytes(),b'broken original save')
        old.unlink();database(old,True)
        with patch.object(bootstrap,'backup',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):bootstrap.prepare(self.root)
        self.assertFalse(database_path(self.root).exists())

    def test_settings_and_lan_identity_survive(self):
        old=legacy_database_path(self.root)
        database(old,True)
        (old.parent/'server.ini').write_text('[network]\nport=7011\n','utf-8')
        key=self.root/'setup/private/lan-player.key';key.parent.mkdir(parents=True);key.write_bytes(b'k'*32)
        bootstrap.prepare(self.root)
        self.assertEqual((self.root/'saves/server.ini').read_text('utf-8'),'[network]\nport=7011\n')
        self.assertEqual((self.root/'saves/lan-player.key').read_bytes(),b'k'*32)
        bootstrap.prepare(self.root)
        self.assertEqual((self.root/'saves/server.ini').read_text('utf-8'),'[network]\nport=7011\n')

    def test_missing_migrated_save_does_not_fall_back_to_stale_legacy(self):
        old=legacy_database_path(self.root);database(old,True)
        bootstrap.prepare(self.root)
        database_path(self.root).unlink()
        for folder in (self.root/'saves/backups').iterdir():
            for path in folder.iterdir():path.unlink()
            folder.rmdir()
        with self.assertRaisesRegex(RuntimeError,'LOGIN-SAVE-MISSING'):bootstrap.prepare(self.root)
        self.assertFalse(database_path(self.root).exists())

    def test_archive_extract_over_existing_and_repack_has_no_player_paths(self):
        base=self.root/'base.zip';output=self.root/'safe.zip';again=self.root/'again.zip'
        with ZipFile(base,'w') as z:
            z.writestr(packager.ACTIVE,self.seed.read_bytes())
            z.writestr('setup/gameplay.ini','WindowScale=100')
            z.writestr('localization/selected.ini','Language=zh-Hans')
            z.writestr('DNF60_ACT12/ACT12_Server/server.ini','[network]\nport=7001\n')
            z.writestr('DNF60_ACT12/ACT12_Server/gm_quests.json','{"quests":[]}')
            for name in packager.NATIVE_SCRIPT_FILES:
                z.writestr(packager.SERVER+name,b'0 99 1\n')
            z.writestr('localization/manifest.json',json.dumps(dict(runtimeHashes={})))
            z.writestr('setup/package-sha256.json',json.dumps(dict(schema=1,files=[])))
            z.writestr('release-info.json','{}')
        packager.package(base,output)
        update=self.root/'update.zip'
        packager.create_patch(base,output,update)
        with ZipFile(update) as z:
            self.assertIn('DNF60_ACT12/ACT12_Server/gm_quests.json',z.namelist())
            for name in packager.NATIVE_SCRIPT_FILES:
                self.assertIn(packager.SERVER+name,z.namelist())
        install=self.root/'installed'
        database(database_path(install),True)
        settings=install/'setup/gameplay.ini';settings.parent.mkdir();settings.write_text('WindowScale=200','utf-8')
        before=database_path(install).read_bytes()
        with ZipFile(output) as z:
            self.assertFalse(any(packager.forbidden(name) for name in z.namelist()))
            self.assertNotIn(packager.ACTIVE,z.namelist())
            z.extractall(install)
        bootstrap.prepare(install)
        self.assertEqual(database_path(install).read_bytes(),before)
        for name in packager.NATIVE_SCRIPT_FILES:
            self.assertEqual((install/'saves'/name).read_bytes(),b'0 99 1\n')
        self.assertEqual(settings.read_text('utf-8'),'WindowScale=200')
        packager.package(output,again)
        with ZipFile(again) as z:
            descriptor=json.loads(z.read(packager.DESCRIPTOR))
            self.assertIn('setup/gameplay.ini',descriptor['settings'])


if __name__=='__main__':unittest.main()
