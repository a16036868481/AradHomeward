"""Build a cumulative local inventory update; no active saves enter the ZIP."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import argparse
import hashlib
import json

p=argparse.ArgumentParser()
p.add_argument('--native',type=Path,required=True)
p.add_argument('--standard-trainer',type=Path,required=True)
p.add_argument('--win7-trainer',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--validation',type=Path)
p.add_argument('--package-only',action='store_true')
a=p.parse_args()
source=Path(__file__).resolve().parents[1]
a.output.mkdir(parents=True,exist_ok=True)
sha=lambda data:hashlib.sha256(data).hexdigest()
payload=a.output/'InventoryFix.payload.zip'
if not a.package_only:
    assert not payload.exists()
    files=[]
    with ZipFile(payload,'w',ZIP_DEFLATED,compresslevel=6) as archive:
        for name in ('trainer/first_run.py','trainer/login_service.py','trainer/item_grants.py','trainer/server.py',
                     'trainer/inventory_repair.py','trainer/catalog_browse.py','docs/INVENTORY-REPAIR.md'):
            data=(source/name).read_bytes()
            archive.writestr(name,data);files.append(dict(target=name,archive=name,sha256=sha(data)))
        name='DNF60_ACT12/ACT12/a12_live_score.dll'
        data=a.native.read_bytes();archive.writestr(name,data)
        files.append(dict(target=name,archive=name,sha256=sha(data)))
        for variant,path in (('standard',a.standard_trainer),('win7',a.win7_trainer)):
            name='variants/'+variant+'/AradTrainer.exe'
            data=path.read_bytes();archive.writestr(name,data)
            files.append(dict(target='AradTrainer.exe',archive=name,sha256=sha(data),variant=variant))
        archive.writestr('payload-manifest.json',json.dumps(dict(files=files)))
    print(json.dumps(dict(payloadSha256=sha(payload.read_bytes()),bytes=payload.stat().st_size)))
template=(source/'setup/portable/ApplyInventoryFix.py').read_text('utf-8')
assert template.count('@PAYLOAD_SHA256@')==1
(a.output/'ApplyInventoryFix.py').write_text(template.replace('@PAYLOAD_SHA256@',sha(payload.read_bytes())),'utf-8')
(a.output/'ApplyInventoryFix.cmd').write_bytes(b'@echo off\r\nsetlocal\r\nchcp 65001 >nul\r\n"%~dp0runtime\\python\\python.exe" "%~dp0ApplyInventoryFix.py"\r\npause\r\n')
if a.validation:
    validation=json.loads(a.validation.read_text('utf-8'))
    assert validation['componentChecksPassed']==8
    assert validation['nativeCoinUseVerified'] and validation['repairedCoinUseVerified']
    assert validation['updaterRollbackVerified'] and validation['gmInventoryPageVerified']
    assert validation['payloadSha256']==sha(payload.read_bytes())
    assert validation['updaterSha256']==sha((a.output/'ApplyInventoryFix.py').read_bytes())
    readme='''Inventory and revival-coin fix / 背包与复活币修复

适用于受支持的 preview.55 / preview.56 游戏目录；包含此前的本地显示恢复和技能滚轮修复。
退出游戏、GM 与启动器，等待后台保存并关闭。
把本 ZIP 全部解压到游戏根目录，与 AradHomeward.exe 放在一起。
双击 ApplyInventoryFix.cmd，确认目录后按 Enter 应用。
补丁自动选择当前配套 Python 对应的标准或 Win7 GM。

异常复活币会先备份，再替换为正常复活币，数量保留。
存档、已有货币余额、锁定、语言、手动/自动 GM 启动方式保留。
GM 清理页去掉无效区域；删除物品仍需先退出角色，并显示具体原因。
原程序文件在 backups/inventory-fix-*；存档修复前副本在 saves/backups/accounts。
此更新未上传 GitHub，也不会自动上传任何日志或存档。

Close the game, GM and launcher, then extract all files beside AradHomeward.exe.
Run ApplyInventoryFix.cmd and confirm the installation path.
Existing saves, quantities, currency, language and GM startup mode are preserved.
The updater backs up original files and repairs legacy physical coin records offline.
No separate Windows 7/10 host was available for this validation.
'''
    archive=a.output/'AradHomeward-inventory-revival-fix.zip'
    assert not archive.exists()
    with ZipFile(archive,'w',ZIP_DEFLATED,compresslevel=6) as z:
        for name in ('ApplyInventoryFix.py','ApplyInventoryFix.cmd','InventoryFix.payload.zip'):
            z.write(a.output/name,name)
        z.writestr('README-INVENTORY-FIX.txt',readme.encode('utf-8-sig'))
        z.writestr('VALIDATION.json',json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    with ZipFile(archive) as z:assert z.testzip() is None
    (a.output/'SHA256SUMS.txt').write_text(sha(archive.read_bytes())+'  '+archive.name+'\n','ascii')
    print(json.dumps(dict(archive=str(archive),bytes=archive.stat().st_size,sha256=sha(archive.read_bytes()))))
