"""Build/package a local native-client fix without replacing saves or launcher variants."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import argparse
import hashlib
import json
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument('--native', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--validation', type=Path)
parser.add_argument('--package-only', action='store_true')
parser.add_argument('--csc', type=Path, default=Path(r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'))
args = parser.parse_args()
source = Path(__file__).resolve().parents[1]
args.output.mkdir(parents=True, exist_ok=True)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


native_hash = sha(args.native)
updater = source / 'setup/portable/ClientRecoveryUpdate.cs'
program = args.output / 'ApplyClientFix.exe'
build_record = args.output / 'payload-build.json'
if not args.package_only:
    identity = args.output / 'ClientRecoveryPayload.cs'
    identity.write_text('internal static class ClientRecoveryPayload { internal const string Sha256 = "' +
                        native_hash + '"; }\n', 'utf-8')
    subprocess.run([str(args.csc), '/nologo', '/target:winexe', '/platform:anycpu', '/optimize+',
                    '/codepage:65001', '/reference:System.Windows.Forms.dll',
                    '/reference:System.Web.Extensions.dll', '/out:' + str(program),
                    '/resource:' + str(args.native) + ',ClientRecoveryNative', str(updater), str(identity)],
                   check=True)
    build_record.write_text(json.dumps(dict(nativeSha256=native_hash, updaterSourceSha256=sha(updater),
                                           executableSha256=sha(program)), indent=2)+'\n', 'utf-8')
    print(json.dumps(dict(executable=str(program), sha256=sha(program), nativeSha256=native_hash)))

if args.validation:
    record = json.loads(build_record.read_text('utf-8'))
    assert record['nativeSha256'] == native_hash
    assert record['updaterSourceSha256'] == sha(updater)
    assert record['executableSha256'] == sha(program)
    validation = json.loads(args.validation.read_text('utf-8'))
    assert validation['nativeSha256'] == native_hash
    assert validation['updaterSha256'] == sha(program)
    assert validation['componentChecksPassed'] == 8
    assert validation['savePreservingUpdaterVerified'] is True
    readme = '''Client recovery fix / 客户端退出修复

This is an update, not a full game download.
适用于使用受支持 ACT12 客户端的 preview.55 / preview.56 安装。

1. 正常退出游戏和 GM，等待后台服务保存并关闭。
2. 将 ApplyClientFix.exe 放到游戏根目录，与 AradHomeward.exe 放在一起。
3. 双击 ApplyClientFix.exe，点击确定；提示成功后正常启动游戏。

只更新客户端兼容 DLL 及对应校验值。保留当前语言、启动器、手动/自动 GM 方式和 saves。
原文件先备份到 backups/client-recovery-*，失败时恢复本次已替换的文件。
若仍然退出，请保留 logs/client-native-*.json、client-exit.json、control-*.log 和 server_log.txt。
诊断只保存在本机，不自动上传，也不包含内存转储或存档。

Place ApplyClientFix.exe next to AradHomeward.exe after closing the game/services.
Run it and confirm. It preserves saves, language and launcher/GM mode.
This fixes a reproduced reentrant rendering path and adds local exit diagnostics.
The supplied player logs do not prove the exact failing instruction, and no separate
Windows 10 or Windows 7 computer was available for this validation.
No GitHub upload was performed.
'''
    archive = args.output / 'AradHomeward-client-recovery-fix.zip'
    assert not archive.exists()
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=6) as z:
        z.write(program, 'ApplyClientFix.exe')
        z.writestr('README-CLIENT-FIX.txt', readme.encode('utf-8-sig'))
        z.write(source / 'docs/CLIENT-EXIT-REPAIR.md', 'docs/CLIENT-EXIT-REPAIR.md')
        z.writestr('VALIDATION.json', json.dumps(validation, ensure_ascii=False, indent=2)+'\n')
    with ZipFile(archive) as z:
        assert z.testzip() is None
        assert set(z.namelist()) == {'ApplyClientFix.exe', 'README-CLIENT-FIX.txt',
                                    'docs/CLIENT-EXIT-REPAIR.md', 'VALIDATION.json'}
    (args.output/'SHA256SUMS.txt').write_text(sha(archive)+'  '+archive.name+'\n', 'ascii')
    print(json.dumps(dict(archive=str(archive), bytes=archive.stat().st_size, sha256=sha(archive))))
