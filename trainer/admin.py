# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
"""Native desktop administration adapter. No HTML and no arbitrary URL forwarding."""
import json, os, shutil, threading, time, uuid
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from login_service import management_request
from assets import ROOT, GAME
from bridge import connect_db, local_server_ports
import kagon_event
import batch_cleanup
from local_profiles import copy_verified_save
from save_paths import save_directory

GET_PATHS = frozenset('''/api/overview /api/characters /api/characters/online
/api/character /api/character/editor /api/mail /api/items/page /api/items/detail
/api/avatars/page /api/avatars/detail /api/inventory/page /api/quests
/api/quests/request /api/quests/requests /api/premium /api/dungeons /api/events
/api/schedules /api/rewards/registration /api/config/catalog /api/config/ini
/api/config/table /api/channels /api/monsters/difficulty /api/backups
/api/backups/character /api/market/directory /api/market/visibility'''.split())
POST_PATHS = frozenset('''/api/character/edit /api/account/gm /api/account/password
/api/mail/send /api/mail/clear /api/mail/preview-all /api/mail/send-all
/api/avatars/send /api/inventory/delete /api/quests/complete
/api/quests/complete-batch /api/premium/grant /api/premium/remove
/api/dungeons/set /api/events/set /api/schedules/points /api/schedules/mail
/api/rewards/registration /api/config/ini /api/config/table /api/channels/set
/api/monsters/difficulty /api/backups/create /api/backups/restore
/api/backups/character-restore /api/market/visibility'''.split()) | frozenset(batch_cleanup.LIMITS)
SERVER = save_directory(ROOT)
MUTATION_LOCK = threading.Lock()


def checked_path(path, method):
    if not isinstance(path, str) or len(path)>4096:
        raise ValueError('管理接口地址无效')
    p=urlsplit(path)
    if p.scheme or p.netloc or p.fragment or p.path not in (GET_PATHS if method=='GET' else POST_PATHS):
        raise ValueError('不支持此管理接口')
    if method=='POST' and p.query:
        raise ValueError('保存地址不能包含查询参数')
    return path


def safety_backup(label):
    """SQLite online backup API produces a consistent, verified snapshot including WAL."""
    dest=SERVER/'backups'/'management'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    dest.mkdir(parents=True)
    target=dest/'dnf_a12.sqlite'
    database_hash = copy_verified_save(SERVER / 'dnf_a12.sqlite', target)
    for p in SERVER.iterdir():
        if p.is_file() and (p.suffix in ('.ini','.tsv') or p.name in ('channel_runtime.txt','open_schedules.etc','daily_items.etc')):
            shutil.copy2(p,dest/p.name)
    marker={'action':label,'time':time.strftime('%Y-%m-%d %H:%M:%S'),
            'databaseSha256':database_hash,'quick_check':'ok'}
    with (dest/'COMPLETE.json').open('x',encoding='utf-8') as f:
        json.dump(marker,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
    return str(dest)


class AdminService:
    def __init__(self, gm_api, record, bridge):
        self.gm_api,self.record,self.bridge=gm_api,record,bridge

    def get(self,path):
        result = self.gm_api(checked_path(path,'GET'))
        if path == '/api/events':
            with connect_db() as database:
                activity = kagon_event.activity_row(database)
            if activity is not None:
                return [*result, activity]
        return result

    def post(self,path,body,*,attachment_amounts=None):
        checked_path(path,'POST')
        if not isinstance(body,dict):raise ValueError('管理参数必须是对象')
        if path=='/api/mail/preview-all':return self.gm_api(path,body)
        # Serialize administrative saves; the original backend enforces offline,
        # idempotency, protected config keys and restore cooldown requirements.
        with MUTATION_LOCK:
            cleanup = path in batch_cleanup.LIMITS
            if cleanup:
                character, _ = batch_cleanup.validate(path, body)
                def check_offline(role):
                    batch_cleanup.ensure_offline(role, self.bridge, self.gm_api)
                check_offline(character)
            backup='' if path=='/api/backups/create' else safety_backup(path)
            try:
                if cleanup:
                    result = batch_cleanup.delete_batch(connect_db(), path, body, check_offline)
                elif path == '/api/events/set' and body.get('eventId') == kagon_event.EVENT_ID:
                    with connect_db() as database:
                        result = kagon_event.set_activity(database, body)
                elif attachment_amounts is None:
                    result = self.gm_api(path, body)
                else:
                    result = self._send_mail_parts(body, attachment_amounts)
            except Exception:
                self.record('管理操作未完成',0,'请先刷新确认结果，再决定是否重试',backup,{'path':path})
                raise
            role_id=body.get('id',0) if path not in ('/api/account/gm','/api/account/password') else 0
            details = {'path': path}
            message = '已保存：' + path
            if cleanup:
                details['deleted'] = result['deleted']
                message = ('已放弃 %d 个进行中任务。' if path == batch_cleanup.QUESTS else
                           '已删除 %d 格背包物品。') % result['deleted']
                result['message'] = message
            if attachment_amounts is not None:
                message = result['message']
                details.update(sent=result['sent'], sentQuantity=result['sentQuantity'],
                               requestedQuantity=sum(attachment_amounts), partial=result['partial'])
            if path == '/api/account/gm' and body.get('enabled') is False:
                message = 'GM 指令已关闭。若卡在赛丽亚房间，请重新选择角色。'
                if isinstance(result, dict):
                    result = dict(result, message=message)
            self.record('服务管理', role_id, message, backup, details)
            # Do not echo or log passwords, mail bodies, restore contents, or tokens.
            if isinstance(result,dict):result=dict(result,managementBackup=backup)
            return result

    def _send_mail_parts(self, body, amounts):
        sent = quantity = 0
        failure = ''
        for amount in amounts:
            payload = dict(body, count=amount)
            if sent:
                payload['gold'] = 0
            try:
                self.gm_api('/api/mail/send', payload)
            except Exception as error:
                if not sent:
                    raise
                failure = f'；发放中断：{error}。已确认发出 {sent} 个附件，请先核对邮箱再补发剩余物品'
                break
            sent += 1
            quantity += amount
        message = f'已发放 {sent} 个附件，进入角色后从邮箱领取' + failure
        return {'ok': True, 'message': message, 'sent': sent, 'sentQuantity': quantity, 'partial': bool(failure)}

    def download(self,name):
        if not isinstance(name,str) or not name or Path(name).name!=name or '/' in name or '\\' in name:
            raise ValueError('备份文件名无效')
        names=self.gm_api('/api/backups')
        if name not in names:raise ValueError('备份不存在')
        return management_request(ROOT,'/api/backups/download?'+urlencode({'name':name}),timeout=90,binary=True)

    def runtime(self):
        ports=sorted(local_server_ports()-{7001})
        return {'bridge':self.bridge.status(),'gameRunning':bool(ports),
                'channelPorts':ports,'address':'127.0.0.1',
                'logs':[{'name':k,'size':p.stat().st_size if p.exists() else 0} for k,p in log_paths().items()]}

    def log(self,name):
        paths=log_paths()
        if name not in paths:raise ValueError('日志不存在')
        p=paths[name]
        if not p.exists():return {'name':name,'text':'暂无日志'}
        with p.open('rb') as f:
            size=f.seek(0,2);f.seek(max(0,size-180000));data=f.read()
        try:text=data.decode('utf-8')
        except UnicodeDecodeError:text=data.decode('gb18030',errors='replace')
        return {'name':name,'text':'\n'.join(text.splitlines()[-600:]),'size':size}


def log_paths():
    return {'游戏服务':GAME/'ACT12_Server'/'server_log.txt','在线修改服务':ROOT/'logs'/'trainer.log',
            '桌面修改器':ROOT/'logs'/'native-trainer.log',
            '一键启停':ROOT/'logs'/('control-'+time.strftime('%Y%m%d')+'.log')}
