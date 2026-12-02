"""Local inventory update. Built with an authenticated payload by build_inventory_fix.py."""
from pathlib import Path
from zipfile import ZipFile
import hashlib
import json
import os
import sys
import types
import uuid

PAYLOAD_SHA256 = '@PAYLOAD_SHA256@'
CLIENT_SHA256 = '401165ae2de3148262121b749b8125f7fea4bca3613bdff3d73dec85fa36d46b'
ROOT = Path(__file__).resolve().parent
ALLOWED = {'AradTrainer.exe','trainer/first_run.py','trainer/login_service.py','trainer/item_grants.py',
    'trainer/server.py','trainer/inventory_repair.py','trainer/catalog_browse.py',
    'DNF60_ACT12/ACT12/a12_live_score.dll','docs/INVENTORY-REPAIR.md'}
NEW_FILES = {'trainer/inventory_repair.py','trainer/catalog_browse.py','docs/INVENTORY-REPAIR.md'}
sys.dont_write_bytecode = True


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf-8')


def at(relative):
    target = (ROOT/relative).resolve()
    if not str(target).casefold().startswith(str(ROOT).casefold()+os.sep):
        raise ValueError('更新路径超出游戏目录。')
    return target


def prepare():
    if digest(at('DNF60_ACT12/ACT12/DNF.exe').read_bytes()) != CLIENT_SHA256:
        raise ValueError('请将补丁解压到受支持的游戏根目录，与 AradHomeward.exe 放在一起。')
    payload=at('InventoryFix.payload.zip')
    if digest(payload.read_bytes()) != PAYLOAD_SHA256:
        raise ValueError('补丁校验失败，请重新解压补丁。')
    variant='win7' if sys.version_info < (3,9) else 'standard'
    with ZipFile(payload) as archive:
        manifest=json.loads(archive.read('payload-manifest.json'))
        changes={}
        for row in manifest['files']:
            if row.get('variant',variant)!=variant:
                continue
            name=row['target']
            if name not in ALLOWED or name in changes:
                raise ValueError('补丁文件清单无效。')
            data=archive.read(row['archive'])
            if digest(data)!=row['sha256']:
                raise ValueError('补丁文件校验失败：'+name)
            if not at(name).is_file() and name not in NEW_FILES:
                raise ValueError('现有游戏文件不完整：'+name)
            changes[name]=data
        if set(changes)!=ALLOWED:
            raise ValueError('补丁文件清单不完整。')
    locale_path='localization/manifest.json'
    pins_path='setup/package-sha256.json'
    locale=json.loads(at(locale_path).read_text('utf-8-sig'))
    for name,data in changes.items():
        if name.endswith('.py') or name.endswith('.exe') or name.endswith('.dll'):
            locale['runtimeHashes'][name]=digest(data)
    changes[locale_path]=encode(locale)
    pins=json.loads(at(pins_path).read_text('utf-8-sig'))
    existing={row['path'].replace('\\','/'):row for row in pins['files']}
    for name,data in changes.items():
        if name in existing:
            existing[name]['sha256']=digest(data)
        else:
            row=dict(path=name,sha256=digest(data))
            pins['files'].append(row);existing[name]=row
    changes[pins_path]=encode(pins)
    return changes,variant


def repair_module(changes):
    sys.path.insert(0,str(ROOT/'trainer'))
    module=types.ModuleType('inventory_repair_update')
    module.__file__=str(at('trainer/inventory_repair.py'))
    exec(compile(changes['trainer/inventory_repair.py'],module.__file__,'exec'),module.__dict__)
    return module


def apply(changes,repair):
    if not repair.services_stopped(ROOT,include_launcher=True):
        raise ValueError('请先退出游戏、GM 与启动器，等待后台服务保存并关闭，再运行补丁。')
    from datetime import datetime
    key=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
    backup=at('backups/inventory-fix-'+key)
    originals={name:at(name).read_bytes() if at(name).is_file() else None for name in changes}
    backup.mkdir(parents=True)
    staged={};committed=[]
    try:
        for name,data in changes.items():
            target=at(name);target.parent.mkdir(parents=True,exist_ok=True)
            old=originals[name]
            if old is not None:
                saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);saved.write_bytes(old)
            temporary=target.with_name(target.name+'.inventoryfix-'+key+'.tmp')
            with temporary.open('xb') as stream:
                staged[name]=temporary
                stream.write(data);stream.flush();os.fsync(stream.fileno())
        if not repair.services_stopped(ROOT,include_launcher=True):
            raise ValueError('游戏服务已启动，更新已停止；请退出后重试。')
        # Publish new dependencies before the callers that import them.
        order=sorted(changes,key=lambda name:(name in ('localization/manifest.json','setup/package-sha256.json'),
            name in ('trainer/first_run.py','trainer/server.py'),name))
        for name in order:
            os.replace(staged[name],at(name));committed.append(name)
        for name,data in changes.items():
            if digest(at(name).read_bytes()) != digest(data):
                raise ValueError('应用后的文件校验失败：'+name)
        result=repair.repair_legacy_coins(ROOT,idle_check=lambda:repair.services_stopped(ROOT,include_launcher=True))
        if result['deferred']:
            raise ValueError('游戏服务已启动，存档未修复；请退出后重新运行补丁。')
        return dict(ok=True,backup=str(backup),repair=result,variant='win7' if sys.version_info<(3,9) else 'standard',
                    launcherModified=False,gmModePreserved=True,githubUploaded=False)
    except Exception as failure:
        errors=[]
        for name in reversed(committed):
            try:
                if originals[name] is None:
                    at(name).unlink()
                else:
                    staged[name].write_bytes(originals[name]);os.replace(staged[name],at(name))
            except OSError:
                errors.append(name)
        if errors:
            raise RuntimeError('更新失败，部分文件需要从备份恢复：'+str(backup)+'；'+','.join(errors)) from failure
        raise
    finally:
        for temporary in staged.values():
            try:temporary.unlink()
            except FileNotFoundError:pass


def main():
    try:
        changes,variant=prepare()
        if '--check' in sys.argv[1:]:
            print(json.dumps(dict(ok=True,variant=variant,files=len(changes))))
            return 0
        repair=repair_module(changes)
        if '--apply' not in sys.argv[1:]:
            print('游戏目录：'+str(ROOT))
            print('更新客户端兼容组件和 GM，修复异常复活币；存档、数量、语言和 GM 启动方式保留。')
            input('退出游戏与后台服务后，按 Enter 应用补丁，或关闭此窗口取消。')
        result=apply(changes,repair)
        try:
            at('logs').mkdir(exist_ok=True)
            at('logs/inventory-fix-update.json').write_bytes(encode(result))
        except OSError:pass
        print('修复已完成，异常记录数：'+str(result['repair']['items']+result['repair']['mails']+result['repair']['accountWarehouse']))
        print('请从 AradHomeward.exe 启动游戏。原文件备份：'+result['backup'])
        return 0
    except Exception as error:
        print('修复未完成：'+str(error),file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
