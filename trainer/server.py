# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
"""Local ACT12 manager: real resource icons, batch items and online native sync."""
import asyncio, base64, concurrent.futures, hashlib, json, logging, os, secrets, sqlite3, struct, threading, time, uuid
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from assets import ROOT, GAME, Npk, Pvf
from bridge import Bridge, MAIL_CHANGE_STATE, MAIL_EXTRACT_ITEM, REPLY_TIMEOUT_SECONDS, connect_db, inventory_body
from admin import AdminService, checked_path
import batch_cleanup
from local_profiles import ProfileStore
from lan_room import RoomError, RoomHost, TRAINER_TIMEOUT
from lan_save import SAVE_TIMEOUT
from display_locale import names as locale_names, matches as locale_matches, public_page as locale_public_page
from runtime_compat import to_thread
from login_service import management_request
from item_grants import ELIXIR_ITEM, MAIL_ATTACHMENT_LIMIT, load_grant_rules, mail_attachment_amounts, restore_elixir_attachments
from skill_progression import earned_skill_points, parse_skill_point_gains
from save_paths import save_directory
from catalog_browse import item_page, QuestBrowser
from market_directory import directory as market_directory
from market_pricing import run as run_market_pricing

HERE=Path(__file__).resolve().parent
PORT=8787
HELPER_VERSION='2.6.0'
TOKEN=secrets.token_urlsafe(32)
BRIDGE=Bridge()
PROFILES=ProfileStore(ROOT)
CATALOG=json.loads((HERE/'catalog.json').read_text(encoding='utf-8'))
ITEMS={i['id']:i for i in CATALOG}
TOOLTIPS=json.loads((HERE/'item-tooltips.json').read_text(encoding='utf-8')) if (HERE/'item-tooltips.json').exists() else {}
for item in CATALOG:
    text=TOOLTIPS.get(str(item['id']),{})
    if text.get('name'):item['name']=text['name']
    if 'description' in text:item['description']=text['description']
    item['search']+=' '+item['name'].casefold()
REPLACEMENTS, DISABLED_GRANTS, GRANT_EXPIRY = load_grant_rules()
REPLACEMENTS = {item: target for item, target in REPLACEMENTS.items() if item in ITEMS and target in ITEMS}
for item, target in REPLACEMENTS.items():
    ITEMS[target]['search'] += ' ' + ITEMS[item]['search']
GRANT_CATALOG = [item for item in CATALOG if item.get('sendable') and
                 item['id'] not in REPLACEMENTS and item['id'] not in DISABLED_GRANTS]
CAREERS=json.loads((GAME/'ACT12_Server'/'gm_careers.json').read_text(encoding='utf-8'))
GROWTH=json.loads((HERE/'growth.json').read_text(encoding='utf-8'))
NPK=Npk(GAME/'ACT12'/'ImagePacks2')
ICON_LOCK=threading.Lock()
CHARACTER_EDIT_LOCK=threading.Lock()
HISTORY=[]
try:
    history_path=ROOT/'logs'/'trainer-operations.jsonl'
    if history_path.exists(): HISTORY=[json.loads(line) for line in history_path.read_text(encoding='utf-8').splitlines()[-100:]][::-1]
except (ValueError,OSError):pass
STARTED=time.time()
ONLINE_CACHE=(0,[])
LOG=logging.getLogger('dnf60')
SKILL_POINT_FIELDS = frozenset(('skill_points', 'skill_points2'))
ATTRIBUTE_FIELDS={
    'skill_points':('技能栏 A 的 SP',0,65535),
    'skill_points2':('技能栏 B 的 SP',0,65535),
    'revival_coins':('复活币',0,2147483647),
    'win_points':('胜点',0,2147483647),
    'max_fatigue':('疲劳上限',0,65535),
}

def gm_api(path,body=None):
    if path == '/api/character/edit' and body is not None:
        # Both offline trainer pages use the same atomic management write.
        with CHARACTER_EDIT_LOCK:
            return management_request(ROOT, path, offline_growth_edit(body))
    return management_request(ROOT,path,body)

def online_ids():
    global ONLINE_CACHE
    if time.monotonic()-ONLINE_CACHE[0]>1.5:
        try: rows=gm_api('/api/characters/online').get('items',[])
        except Exception: rows=[]
        ONLINE_CACHE=(time.monotonic(),[x['character_id'] for x in rows])
    return set(ONLINE_CACHE[1])

def role(character_id):
    with connect_db() as db:
        r=db.execute('select c.*,a.account_name,a.cera,a.gm_enabled,coalesce(p.display_name,a.account_name) as profile_name from characters c join accounts a using(account_id) left join dnf60_local_profiles p using(account_id) where character_id=?',(character_id,)).fetchone()
    if not r: raise ValueError('角色不存在')
    return dict(r)

def inventory(character_id):
    with connect_db() as db:
        rows=[dict(r) for r in db.execute('select * from character_items where character_id=? order by item_space,slot_index',(character_id,))]
        rows=batch_cleanup.reviewed_rows(db,batch_cleanup.BAG,character_id,rows)
    for r in rows:
        r.pop('avatar_sockets',None)
        item=ITEMS.get(r['item_key'],{})
        r.update(name=item.get('name','未知物品'),icon=bool(item.get('icon')),rarity=item.get('rarity',0),category=item.get('category','other'),stackable=item.get('stackable',False),stackLimit=item.get('stackLimit',1))
    return rows

def json_default(v):
    if isinstance(v,bytes): return {'base64':base64.b64encode(v).decode('ascii')}
    raise TypeError(type(v).__name__)

def snapshot(character_id,action, *, include_skill_costs=False):
    target=role(character_id)
    tables = ['characters', 'character_items', 'character_skills']
    if include_skill_costs:
        tables.append('character_premium_skill_costs')
    with connect_db() as db:
        data={t:[dict(r) for r in db.execute('select * from '+t+' where character_id=?',(character_id,))] for t in tables}
    data['account']={'account_id':target['account_id'],'cera':target['cera']}
    data['action']=action;data['time']=time.strftime('%Y-%m-%d %H:%M:%S')
    folder=save_directory(ROOT)/'backups'/'trainer';folder.mkdir(parents=True,exist_ok=True)
    path=folder/(time.strftime('%Y%m%d-%H%M%S')+'-'+str(character_id)+'-'+uuid.uuid4().hex[:8]+'.json')
    with path.open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,default=json_default);f.flush();os.fsync(f.fileno())
    data['path']=str(path)
    return data

def record(action,character_id,message,backup,details=None):
    event={'time':time.strftime('%Y-%m-%d %H:%M:%S'),'action':action,'characterId':character_id,'message':message,'backup':backup,'details':details}
    HISTORY.insert(0,event);del HISTORY[100:]
    with (ROOT/'logs'/'trainer-operations.jsonl').open('a',encoding='utf-8') as f:
        f.write(json.dumps(event,ensure_ascii=False)+'\n')
    return event

def integer(v,name,lo,hi):
    if isinstance(v,bool) or not isinstance(v,int) or not lo<=v<=hi: raise ValueError(f'{name}必须是 {lo}～{hi} 的整数')
    return v

def require_session(character_id):
    session=BRIDGE.session(character_id)
    if not session and character_id in online_ids():
        raise ValueError('此角色尚未连接在线修改服务。请退出客户端后，通过桌面“一键开始”重新进入游戏。')
    return session

def baseline(job,grow,level):
    data=GROWTH['jobs'][str(job)]
    career_levels=max(0,level-data['start'][str(grow)]) if grow else 0
    base_levels=level-1-career_levels
    return [a+b*base_levels+c*career_levels for a,b,c in zip(data['initial'],data['rates']['0'],data['rates'][str(grow)])]


def saved_growth_level(character):
    saved = [character[key] for key in GROWTH['columns']]
    # Older offline edits could leave an exact lower-level growth profile.
    # Identify that case without replacing custom stat values.
    job, grow, level = (character[k] for k in ('job', 'grow_type', 'level'))
    return next((prior for prior in range(level, 0, -1)
                 if saved == baseline(job, grow, prior)), level)


def growth_delta(character, job, grow, level, old_level):
    columns = GROWTH['columns']
    previous = baseline(character['job'], character['grow_type'], old_level)
    target = baseline(job, grow, level)
    return {key: new - old for key, old, new in zip(columns, previous, target) if old != new}


@lru_cache(maxsize=1)
def skill_point_gains():
    directory = save_directory(ROOT)
    legacy = GAME / 'ACT12_Server'
    try:
        pvf_path = directory / 'Script.pvf'
        pvf = Pvf(pvf_path if pvf_path.is_file() else legacy / pvf_path.name)
        text = pvf.text('etc/sptable.etc') if 'etc/sptable.etc' in pvf.entries else ''
        if not text:
            table = directory / 'sp_table.etc'
            text = (table if table.is_file() else legacy / table.name).read_text(encoding='utf-8-sig')
        return parse_skill_point_gains(text)
    except (OSError, ValueError, struct.error) as error:
        LOG.warning('Skill point progression unavailable: %s', error)
        return ()


def starting_experience(level, progression):
    return progression['thresholds'][level - 2] if level > 1 else 0


def level_skill_points(experience, progression):
    thresholds = progression['thresholds'][:progression['levelLimit'] - 1]
    return earned_skill_points(experience, thresholds, skill_point_gains())


def skill_point_changes(character, previous_exp, next_exp, progression):
    delta = level_skill_points(next_exp, progression) - level_skill_points(previous_exp, progression)
    if delta:
        return {key: max(0, min(65535, character[key] + delta)) for key in SKILL_POINT_FIELDS}
    return {}


def recover_level_skill_points(character, old_level):
    progression = gm_api('/api/character/editor')['progression']
    return skill_point_changes(character, starting_experience(old_level, progression),
                               character['exp'], progression)


def offline_growth_edit(body):
    values = body.get('values')
    if not isinstance(values, dict) or not {'level', 'exp', 'job', 'grow_type'}.intersection(values):
        return body
    character = role(integer(body.get('id'), '角色编号', 1, 2147483647))
    level = integer(values.get('level', character['level']), '等级', 1, 60)
    job = integer(values.get('job', character['job']), '职业', 0, len(GROWTH['jobs']) - 1)
    grow = integer(values.get('grow_type', character['grow_type']), '转职', 0, 4)
    old_level = saved_growth_level(character)
    schema = gm_api('/api/character/editor')
    progression = schema['progression']
    updates = {key: character[key] + delta
               for key, delta in growth_delta(character, job, grow, level, old_level).items()}
    if not SKILL_POINT_FIELDS <= values.keys():
        previous_exp = character['exp'] if old_level == character['level'] else starting_experience(old_level, progression)
        default_exp = character['exp'] if level == character['level'] else starting_experience(level, progression)
        next_exp = integer(values.get('exp', default_exp), '经验', 0, 4294967295)
        if (job, grow) != (character['job'], character['grow_type']):
            # The editor rebuilds both skill trees on an actual class change.
            if skill_point_gains():
                with connect_db() as db:
                    permanent = db.execute('''SELECT COALESCE(SUM(amount * used_count), 0)
                        FROM character_permanent_items WHERE character_id=? AND effect=0''',
                                           (character['character_id'],)).fetchone()[0]
                updates.update(dict.fromkeys(SKILL_POINT_FIELDS, level_skill_points(next_exp, progression) + permanent))
        elif next_exp != previous_exp:
            updates.update(skill_point_changes(character, previous_exp, next_exp, progression))
    fields = {field['key']: field for field in schema['fields']}
    merged = dict(values)
    for key, value in updates.items():
        if key in values:
            continue
        field = fields[key]
        bounded = max(field['minimum'], min(field['maximum'], value))
        scale = field['scale']
        merged[key] = bounded if scale == 1 else bounded / scale
    return dict(body, values=merged)


def check_live_target(session, character, selection):
    # Even a re-entry into the same character replaces the inventory event.
    # A queued edit belongs to one selection on one specific connection.
    if session.character_id != character or session.item_commands_done is not selection:
        raise ConnectionError('当前角色已切换，请刷新后重新选择')
    session.require_town()


async def notify_currency(s,r):
    rows=[dict(slot_index=n,item_key=n,item_count=r[k]) for n,k in enumerate(('gold','revival_coins','win_points'))]
    await s.notify(14,inventory_body(0,rows))
    for other in tuple(BRIDGE.sessions):
        if other.account_id==r['account_id'] and other.character_id and not other.closed:
            try:
                await other.notify(53,struct.pack('<BI',1,r['cera']))
            except (asyncio.TimeoutError, OSError):
                if other is s:
                    raise
                LOG.info('peer unavailable for account refresh')

async def notify_profile(s,r,fatigue=False):
    selection = s.item_commands_done
    await notify_currency(s,r)
    check_live_target(s, r['character_id'], selection)
    if fatigue:
        await s.notify(36,struct.pack('<HHHH',*(max(0,min(65535,r[k])) for k in ('used_fatigue','max_fatigue','cumulative_fatigue','fatigue_buff'))))

async def notify_skill_points(session, character):
    # The native progress notification carries both SP balances without
    # rebuilding the learned skills or replacing any hotbar slots.
    progress = struct.pack('<BIIIHHIIB', character['level'], character['exp'], 0, 0,
                           character['skill_points'], character['skill_points2'],
                           character['win_points'], 0, 0)
    await session.notify(37, progress)

def attribute_values(body,current):
    extra={key:integer(body[key],*rule) for key,rule in ATTRIBUTE_FIELDS.items() if key in body}
    if 'fatigue_remaining' in body or 'max_fatigue' in extra:
        maximum=extra.get('max_fatigue',current['max_fatigue'])
        remaining=integer(body.get('fatigue_remaining',min(maximum,max(0,current['max_fatigue']-current['used_fatigue']))),'剩余疲劳',0,65535)
        if remaining>maximum:raise ValueError('剩余疲劳不能超过疲劳上限')
        extra['used_fatigue']=maximum-remaining
    return extra

def update_attributes(db,id,extra):
    for key,value in extra.items():db.execute('update characters set '+key+'=? where character_id=?',(value,id))

def career_changes(career, character):
    if career is None:
        return {}
    selected = {'job': career['job'], 'grow_type': career['grow'], 'awakening_type': career['awakening']}
    return selected if any(character[key] != value for key, value in selected.items()) else {}

async def profile(body):
    id=integer(body.get('id'),'角色编号',1,2147483647);r=role(id);s=require_session(id)
    values={}
    for key in ('gold','cera'):
        if key in body:values[key]=integer(body[key],key,0,2147483647)
    if 'level' in body:values['level']=integer(body['level'],'等级',1,60)
    career=None
    if 'career' in body:
        index=integer(body['career'],'职业',0,len(CAREERS)-1);career=CAREERS[index]
    extra=attribute_values(body,r)
    if not values and not extra and career is None:raise ValueError('请选择要修改的内容')
    if not s:
        job_change=career_changes(career,r)
        values.update(job_change)
        if not values and not extra:
            return {'message':'没有未保存的角色修改。','role':r}
        backup=snapshot(id,'profile',include_skill_costs=bool(job_change))
        offline_values = dict(values, **{key: value for key, value in extra.items() if key != 'used_fatigue'})
        if 'used_fatigue' in extra:
            offline_values['remaining_fatigue'] = extra.get('max_fatigue', r['max_fatigue']) - extra['used_fatigue']
        await to_thread(gm_api, '/api/character/edit', {'id': id, 'values': offline_values})
        event=record('角色修改',id,'离线数据已保存，下次进入角色生效',backup['path'],{**values, **extra})
        return {'message':event['message'],'event':event,'role':role(id)}
    selection = s.item_commands_done
    async with s.operation_lock,s.lock:
        check_live_target(s, id, selection)
        await s.barrier()
        check_live_target(s, id, selection)
        before=role(id)
        job_change=career_changes(career,before)
        extra=attribute_values(body,before)
        growth_fields = {}
        if job_change or 'level' in values:
            target = dict(before, **job_change)
            # Synchronize any stale base stats at the current level. The
            # native GM command will apply the new level's growth itself.
            old_level = saved_growth_level(before)
            deltas = growth_delta(before, target['job'], target['grow_type'], before['level'], old_level)
            growth_fields = {key: before[key] + delta for key, delta in deltas.items()}
            if 'level' in values and not job_change and old_level != before['level']:
                growth_fields.update(await to_thread(recover_level_skill_points, before, old_level))
            check_live_target(s, id, selection)
            growth_fields.update(job_change)
        # Saving the current level can repair legacy stats without resetting
        # this level's earned XP or SP through the native level-change command.
        if values.get('level') == before['level']:
            del values['level']
        if not values and not extra and not growth_fields:
            return {'message':'没有未保存的角色修改。','role':before}
        backup=snapshot(id,'profile',include_skill_costs=bool(job_change))
        edit_skill_points = not SKILL_POINT_FIELDS.isdisjoint(extra.keys() | growth_fields.keys())
        only_skill_points = not values and not growth_fields and extra.keys() <= SKILL_POINT_FIELDS
        changed=set()
        try:
            with connect_db() as db:
                db.execute('begin immediate')
                if 'gold' in values:
                    db.execute('update characters set gold=? where character_id=?',(values['gold'],id));changed.add('gold')
                if 'cera' in values:db.execute('update accounts set cera=? where account_id=?',(values['cera'],r['account_id']))
                if growth_fields:
                    changed.update(growth_fields)
                    update_attributes(db,id,growth_fields)
            if job_change:
                changed.update(('skill_points','skill_points2'))
                await s.gm(bytes((3,1,job_change['grow_type'])))
                check_live_target(s, id, selection)
            if 'level' in values:
                changed.update(GROWTH['columns']+['level','exp','skill_points','skill_points2'])
                await s.gm(bytes((7,values['level'])))
                check_live_target(s, id, selection)
            if extra:
                changed.update(extra)
                with connect_db() as db:
                    db.execute('begin immediate');update_attributes(db,id,extra)
            if not only_skill_points:
                await s.refresh()
                check_live_target(s, id, selection)
            current=role(id)
            if not only_skill_points:
                await notify_profile(s,current,'used_fatigue' in extra)
            if edit_skill_points:
                check_live_target(s, id, selection)
                await notify_skill_points(s,current)
        except Exception:
            with connect_db() as db:
                db.execute('begin immediate')
                for k in changed:db.execute('update characters set '+k+'=? where character_id=?',(before[k],id))
                if 'cera' in values:db.execute('update accounts set cera=? where account_id=?',(before['cera'],r['account_id']))
                if job_change:
                    db.execute('delete from character_premium_skill_costs where character_id=?',(id,))
                    db.execute('delete from character_skills where character_id=?',(id,))
                    db.executemany('''insert into character_skills(character_id,tree_index,slot_index,skill_id,skill_level)
                                      values(:character_id,:tree_index,:slot_index,:skill_id,:skill_level)''',
                                   backup['character_skills'])
                    db.executemany('''insert into character_premium_skill_costs(character_id,tree_index,skill_id,skill_level,required_level,sp_cost)
                                      values(:character_id,:tree_index,:skill_id,:skill_level,:required_level,:sp_cost)''',
                                   backup['character_premium_skill_costs'])
            try:
                check_live_target(s, id, selection)
                if not only_skill_points:
                    await s.refresh()
                    check_live_target(s, id, selection)
                    await notify_profile(s,before,'used_fatigue' in extra)
                if edit_skill_points:
                    check_live_target(s, id, selection)
                    await notify_skill_points(s,before)
            except Exception:
                pass
            raise
        event=record('角色修改',id,'在线修改已同步到游戏',backup['path'],{**values, **job_change, **extra})
        return {'message':event['message'],'event':event,'role':current}

def item_options(body):
    level=integer(body.get('enhanceLevel',0),'强化或增幅等级',0,31)
    type=integer(body.get('enhanceType',0),'增幅属性',0,4)
    value=integer(body.get('enhanceValue',0),'红字属性值',0,65535)
    return level,type,value if type else 0

def grant_catalog():
    now = time.time()
    return (item for item in GRANT_CATALOG if GRANT_EXPIRY.get(item['id'], float('inf')) > now)


def grant_item(item_id):
    # Explicit IDs outside the elixir family may be used by existing recipes or tools.
    if item_id == 1 or REPLACEMENTS.get(item_id) == ELIXIR_ITEM:
        item_id = REPLACEMENTS[item_id]
    item = ITEMS.get(item_id)
    if (not item or not item.get('sendable') or item_id in DISABLED_GRANTS
            or GRANT_EXPIRY.get(item_id, float('inf')) <= time.time()):
        raise ValueError('该物品不能发放')
    return item


async def give_items(body, *, guest=None):
    id=integer(body.get('id'),'角色编号',1,2147483647)
    s=guest.trainer_session() if guest else require_session(id)
    selection = s.item_commands_done if s else None

    def check_target():
        if guest and (s is None or s is not guest.trainer_session() or s.character_id != id
                      or s.item_commands_done is not selection):
            raise RoomError('lan_items_role_changed')
        if s.in_dungeon and guest:
            raise RoomError('lan_items_town')
        check_live_target(s, id, selection)

    if guest:
        check_target()
    r=role(id)
    if guest and r['account_id'] != guest.account_id:
        raise RoomError('lan_items_role_changed')
    auto_receive = s is not None and (guest is not None or bool(r['gm_enabled']))
    requested=body.get('items')
    if not isinstance(requested,list) or not 1<=len(requested)<=64:raise ValueError('每批请选择 1～64 种物品')
    requests=[]
    for entry in requested:
        if not isinstance(entry,dict):raise ValueError('物品发放参数无效')
        item=grant_item(integer(entry.get('id'),'物品编号',1,2147483647))
        count=integer(entry.get('count',1),'数量',1,1000000)
        level,type,value=item_options(entry)
        if item.get('stackable'):
            if count>item.get('stackLimit',1000000):raise ValueError(item['name']+'的数量超过单组上限')
            requests.extend((item, amount, 0, 0, 0) for amount in mail_attachment_amounts(count))
        else:
            if count>32:raise ValueError('同种装备每批最多 32 件')
            requests.extend((item,1,level,type,value) for _ in range(count))
    if len(requests)>128:raise ValueError('每批最多 128 个附件')
    backup=snapshot(id,'give-items');sent=[];received=[];pending=[];cleaned=[];cleanup_pending=[]
    operation=uuid.uuid4().hex[:10]
    async def send_one(i,item,count,level,type,value):
        subject='修改器 '+operation+' '+str(i+1)
        payload={'id':id,'sender':'本机修改器','subject':subject,'body':'批量发放 '+item['name'],'gold':0,'item':item['id'],'count':count,'durability':item.get('durability',0),'enhanceType':type,'enhance':value,'attr':level}
        await to_thread(gm_api,'/api/mail/send',payload)
        with connect_db() as db:
            mail=db.execute('select id from character_mail where character_id=? and subject=? order by id desc limit 1',(id,subject)).fetchone()
        if not mail:raise RuntimeError('邮件已发送，但无法确认邮件编号')
        return mail[0]
    failure=''
    async def remove_delivery_letter(mail):
        # This is only the exact transient mail created above, after its
        # attachment has been received. The native delete command refuses
        # unclaimed attachments and does not affect any other mail.
        try:
            check_target()
            change = struct.pack('<IH',mail,0)
            if (await s.inject(MAIL_CHANGE_STATE,change))[:7] != b'\1' + change:
                raise RuntimeError('未确认邮件清理结果')
            cleaned.append(mail)
        except Exception:
            try:
                with connect_db() as db:
                    row=db.execute('select deleted from character_mail where character_id=? and id=?',(id,mail)).fetchone()
            except Exception:
                row=None
            if row and row['deleted']:
                cleaned.append(mail)
            else:
                cleanup_pending.append(mail)
    try:
        if auto_receive:
            async with s.operation_lock:
                async with s.lock:
                    check_target()
                    if guest is None:
                        await s.barrier()
                for i,(item,count,level,type,value) in enumerate(requests):
                    async with s.lock:
                        check_target()
                        # Wait for any intervening manual item operation, not
                        # just the first one in the batch.
                        await asyncio.wait_for(selection.wait(), REPLY_TIMEOUT_SECONDS)
                        check_target()
                        mail=await send_one(i,item,count,level,type,value);sent.append(mail)
                        try:
                            check_target()
                            key = struct.pack('<I',mail)
                            if (await s.inject(MAIL_EXTRACT_ITEM,key))[:5] != b'\1' + key:
                                raise RuntimeError('未确认领取结果')
                        except Exception:
                            # An acknowledgement can be lost after the server
                            # commits the attachment. Never suggest re-sending
                            # an item already in the bag, or delete an unclaimed one.
                            with connect_db() as db:
                                state=db.execute('select claimed from character_mail where character_id=? and id=?',(id,mail)).fetchone()
                            if not state or not state['claimed']:
                                pending.append(mail);continue
                        received.append(mail)
                        await remove_delivery_letter(mail)
        else:
            for i,(item,count,level,type,value) in enumerate(requests):
                sent.append(await send_one(i,item,count,level,type,value))
    except Exception as e:
        if not sent:raise
        failure=f'；发放中断：{e}。已确认发出 {len(sent)} 个附件，请先核对邮箱再补发剩余物品'
    if auto_receive:
        message = f'已发放到背包 {len(received)} 组物品'
        if pending:
            message += f'；{len(pending)} 个未自动领取的附件保存在邮箱'
    elif s:
        message = f'已发放 {len(sent)} 个附件，请从游戏邮箱领取'
    else:
        message = f'已发放 {len(sent)} 个附件，进入角色后从邮箱领取'
    message += failure
    if cleanup_pending:message+=f'；{len(cleanup_pending)} 封已领取邮件暂未清理，物品已到账，请勿重复发放'
    event=record('批量发物品',id,message,backup['path'],{'mails':sent,'received':received,'pending':pending,'cleaned':cleaned,'cleanupPending':cleanup_pending,'requested':[{'id':r[0]['id'],'count':r[1]} for r in requests],'error':failure})
    return {'message':message,'event':event,'sent':len(sent),'received':len(received),'pending':len(pending),'cleaned':len(cleaned),'cleanupPending':len(cleanup_pending),'partial':bool(failure or cleanup_pending)}


async def room_trainer(guest, request):
    if request['action'] == 'role':
        session = guest.trainer_session()
        if session is None:
            return None
        # Expose the joined character's display fields, excluding login and host data.
        character = role(session.character_id)
        result = {name: character[name] for name in ('character_id', 'name', 'level', 'job', 'grow_type', 'awakening_type')}
        return dict(result, online=True, attached=True, town=not session.in_dungeon)
    rows = request.get('items')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64 or any(
            not isinstance(row, list) or len(row) != 5 for row in rows):
        raise ValueError('每批请选择 1～64 种物品')
    fields = ('id', 'count', 'enhanceType', 'enhanceLevel', 'enhanceValue')
    result = await give_items({'id': request.get('id'), 'items': [dict(zip(fields, row)) for row in rows]}, guest=guest)
    return {key: result[key] for key in ('message', 'sent', 'received', 'pending', 'partial')}


ROOM=RoomHost(PROFILES, room_trainer)

async def edit_inventory(body):
    id=integer(body.get('id'),'角色编号',1,2147483647);r=role(id);s=require_session(id)
    entries=body.get('items')
    if not isinstance(entries,list) or not 1<=len(entries)<=128:raise ValueError('请选择背包或穿戴物品')
    level,type,value=item_options(body);count=body.get('count')
    updates=[]
    selection = s.item_commands_done if s else None
    slots = set()
    with connect_db() as db:
        for entry in entries:
            space=integer(entry.get('space'),'物品栏',0,7);slot=integer(entry.get('slot'),'格子',0,65535)
            if (space, slot) in slots:
                raise ValueError('不能重复选择同一物品格')
            slots.add((space, slot))
            row=db.execute('select * from character_items where character_id=? and item_space=? and slot_index=?',(id,space,slot)).fetchone()
            if not row or row['item_key']!=entry.get('item'):raise ValueError('背包已经变化，请刷新后重新选择')
            item=ITEMS.get(row['item_key'])
            if not item:raise ValueError('此物品不在本版本目录中')
            if row['lock_state']:raise ValueError('物品已锁定，请先在游戏内解锁')
            if item.get('stackable'):
                if count is None:continue
                amount=integer(count,'数量',1,min(1000000,item.get('stackLimit',1000000)))
                updates.append((dict(row),{'item_count':amount}))
            else:
                if space not in (0,2,3):raise ValueError('强化和增幅仅适用于普通装备')
                updates.append((dict(row),dict(item_attr=level,enhance_type=type,enhance_value=value)))
    if not updates:raise ValueError('没有可修改的物品')
    def contents(db, row):
        current = db.execute('select * from character_items where character_id=? and item_space=? and slot_index=?',
                             (id, row['item_space'], row['slot_index'])).fetchone()
        return dict(current) if current else None

    async def apply():
        backup=snapshot(id,'inventory')
        with connect_db() as db:
            db.execute('begin immediate')
            for row,changes in updates:
                if contents(db, row) != row:
                    raise ValueError('背包已经变化或物品已锁定，请刷新后重新选择')
                for k,v in changes.items():
                    cursor=db.execute('update character_items set '+k+'=? where character_id=? and item_space=? and slot_index=? and item_key=?',(v,id,row['item_space'],row['slot_index'],row['item_key']))
                    if cursor.rowcount!=1:raise RuntimeError('物品状态已变化，本次修改已回滚')
        if s:
            try:
                with connect_db() as db:
                    current = [dict(row, **changes) for row, changes in updates]
                    if any(contents(db, row) != row for row in current):
                        raise ValueError('背包已经变化，请刷新后重新选择')
                for space in sorted({x['item_space'] for x in current}):
                    check_live_target(s, id, selection)
                    await s.notify(14,inventory_body(space,[x for x in current if x['item_space']==space],r['cargo_capacity']))
                check_live_target(s, id, selection)
                await s.refresh()
                check_live_target(s, id, selection)
            except (Exception, asyncio.CancelledError):
                # Never roll an old count or enhancement onto a replacement
                # stack, even a newly acquired item of the same type.
                with connect_db() as db:
                    db.execute('begin immediate')
                    for row,changes in updates:
                        if contents(db, row) != dict(row, **changes):
                            LOG.warning('skipping changed inventory slot character=%s space=%s slot=%s',
                                        id, row['item_space'], row['slot_index'])
                            continue
                        for k in changes:
                            db.execute('update character_items set '+k+'=? where character_id=? and item_space=? and slot_index=?',
                                       (row[k],id,row['item_space'],row['slot_index']))
                raise
        message=f'已修改 {len(updates)} 件物品'+('，游戏已同步' if s else '，下次进入角色生效')
        event=record('修改背包',id,message,backup['path'])
        return {'message':message,'event':event}
    if s:
        async with s.operation_lock,s.lock:
            check_live_target(s, id, selection)
            await asyncio.wait_for(selection.wait(), REPLY_TIMEOUT_SECONDS)
            check_live_target(s, id, selection)
            await s.barrier()
            check_live_target(s, id, selection)
            return await apply()
    return await apply()

def compact_item(item):
    fields = ('id', 'name', 'category', 'rarity', 'level', 'durability',
              'stackLimit', 'sendable', 'subtype', 'stackable', 'jobs')
    result = {field: item.get(field) for field in fields}
    result['icon'] = bool(item.get('icon'))
    return result

def item_detail(id):
    item=ITEMS.get(id)
    if not item:raise ValueError('物品不存在')
    result={k:v for k,v in item.items() if k!='search'}
    if str(id) in TOOLTIPS:result['tooltip']=TOOLTIPS[str(id)]
    return result

def admin_read(path,locale='zh-Hans'):
    """Keep native item browsing and search consistent with localized tooltips."""
    path=checked_path(path,'GET')
    route=urlparse(path);q={key:values[0] for key,values in parse_qs(route.query).items()}
    if route.path=='/api/items/detail':return item_detail(int(q['id']))
    if route.path=='/api/items/page':
        words=q.get('q','').casefold().split();translations=locale_names(locale)
        result=item_page(grant_catalog(),q,lambda item:locale_matches(item,words,translations),first_page=0,default_size=50,names=translations)
        return dict(result,items=[compact_item(item) for item in result['items']])
    if route.path=='/api/quests':
        result=QUEST_BROWSER.page(q,locale_names(locale))
        if any(r.get('status')=='active' for r in result['items']):
            with connect_db() as db:
                result['items']=batch_cleanup.reviewed_rows(db,batch_cleanup.QUESTS,int(q['id']),result['items'])
        return result
    if route.path=='/api/market/directory':
        return market_directory(PROFILES.database,save_directory(ROOT)/'fake_market_locations.tsv',
                                ITEMS,q,BRIDGE.market_view.captions)
    if route.path=='/api/market/visibility':
        return BRIDGE.market_view.read()
    result=locale_public_page(path,locale,ADMIN.get,ITEMS)
    if route.path=='/api/inventory/page':
        with connect_db() as db:
            result['items']=batch_cleanup.reviewed_rows(db,batch_cleanup.BAG,int(q['id']),result['items'])
    if route.path in ('/api/avatars/page','/api/avatars/detail','/api/inventory/page'):
        rows=result.get('items',[]) if route.path.endswith('/page') else [result]
        for row in rows:
            item=ITEMS.get(row.get('item_key',row.get('id')))
            if item:
                row['name']=item['name']
                if 'description' in row:row['description']=item.get('description','')
    return result

ADMIN=AdminService(gm_api,record,BRIDGE)
QUEST_BROWSER=QuestBrowser(ADMIN.get,save_directory(ROOT)/'gm_quests.json')

class Handler(BaseHTTPRequestHandler):
    server_version='AradReturnLocal/2.5'
    def log_message(self,*args):pass
    def send(self,code,data,type='application/json; charset=utf-8'):
        if isinstance(data,(dict,list)):data=json.dumps(data,ensure_ascii=False,default=json_default).encode('utf-8')
        elif isinstance(data,str):data=data.encode('utf-8')
        self.send_response(code);self.send_header('Content-Type',type);self.send_header('Content-Length',str(len(data)))
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','private, max-age=86400' if type=='image/png' else 'no-store')
        self.send_header('Referrer-Policy','no-referrer');self.end_headers();self.wfile.write(data)
    def allowed(self):
        port = self.server.server_port
        if self.headers.get('Host','') not in (f'127.0.0.1:{port}',f'localhost:{port}'):
            self.send(403,{'error':'仅允许本机地址'});return False
        return True
    def do_GET(self):
        if not self.allowed():return
        try:
            parsed=urlparse(self.path);q={k:v[0] for k,v in parse_qs(parsed.query).items()};p=parsed.path
            if p=='/api/bootstrap':return self.send(200,{'token':TOKEN,'apiVersion':4,'helperVersion':HELPER_VERSION,'management':True,'selectedProfile':PROFILES.selected(),'profileFields':['level',*ATTRIBUTE_FIELDS,'fatigue_remaining'],'careers':[{k:v for k,v in c.items() if k!='skills'} for c in CAREERS],'items':len(CATALOG),'bridge':BRIDGE.status(),'root':str(ROOT)})
            if p=='/api/admin':return self.send(200,admin_read(q['path'],q.get('lang','zh-Hans')))
            if p=='/api/admin/runtime':return self.send(200,ADMIN.runtime())
            if p=='/api/admin/log':return self.send(200,ADMIN.log(q.get('name','游戏服务')))
            if p=='/api/admin/download':return self.send(200,ADMIN.download(q['name']),'application/octet-stream')
            if p == '/api/status':
                state = BRIDGE.status()
                # The trainer polls one selected character. A live channel already
                # proves that role is online, so avoid another native roster scan.
                selected = int(q.get('role', 0))
                online = [selected] if selected in state['characters'] else list(online_ids())
                return self.send(200, {'helperVersion': HELPER_VERSION, 'bridge': state,
                                       'online': online, 'uptime': int(time.time()-STARTED)})
            if p=='/api/roles':
                text=q.get('q','')[:100]
                account_id=PROFILES.selected_account_id()
                ids=online_ids()
                with connect_db() as db:
                    sql='select c.character_id,c.name,c.job,c.grow_type,c.awakening_type,c.level,c.gold,c.account_id,a.account_name,a.cera,coalesce(p.display_name,a.account_name) as profile_name from characters c join accounts a using(account_id) left join dnf60_local_profiles p using(account_id) where (c.name like ? or a.account_name like ? or p.display_name like ?)'
                    args=['%'+text+'%']*3
                    if not text:
                        sql+=' and c.account_id=?';args.append(account_id or -1)
                    if q.get('online')=='1':
                        sql+=' and c.character_id in ('+','.join('?' for _ in ids)+')' if ids else ' and 0'
                        args.extend(sorted(ids))
                    sql+=' order by case when c.account_id=? then 0 else 1 end,c.character_id desc limit 100';args.append(account_id or -1)
                    rows=[dict(r) for r in db.execute(sql,args)]
                for r in rows:r['online']=r['character_id'] in ids;r['attached']=bool(BRIDGE.session(r['character_id']))
                return self.send(200,rows)
            if p=='/api/role':
                id=int(q['id']);r=role(id);r['online']=id in online_ids();r['attached']=bool(BRIDGE.session(id));r['inventory']=inventory(id)
                return self.send(200,r)
            if p=='/api/items':
                text=q.get('q','').casefold().strip()
                translations=locale_names(q.get('lang','zh-Hans'))
                result=item_page(grant_catalog(),q,lambda item:locale_matches(item,text.split(),translations),names=translations)
                return self.send(200,dict(result,items=[compact_item(i) for i in result['items']]))
            if p=='/api/item':
                return self.send(200,item_detail(int(q['id'])))
            if p=='/api/history':return self.send(200,HISTORY)
            if p.startswith('/icons/') and p.endswith('.png'):
                item=ITEMS.get(int(p[7:-4]))
                if not item or not item.get('icon'):return self.send(404,{'error':'此物品在客户端中缺少图标'})
                name,index=item['icon'];key=hashlib.sha256((name+':'+str(index)).encode()).hexdigest()[:24];cache=HERE/'icon-cache'/(key+'.png')
                with ICON_LOCK:
                    if not cache.exists():
                        im=NPK.image(name,index)
                        im.save(cache,format='PNG')
                return self.send(200,cache.read_bytes(),'image/png')
            self.send(404,{'error':'接口不存在'})
        except (ValueError,KeyError,IndexError) as e:self.send(400,{'error':str(e)})
        except Exception as e:LOG.exception('get');self.send(500,{'error':str(e)})
    def do_POST(self):
        if not self.allowed():return
        if self.headers.get('X-DNF60-Token')!=TOKEN or self.headers.get('Origin') not in (None,f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}'):
            return self.send(403,{'error':'请求令牌无效，请重新连接修改器'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=1048576:raise ValueError('请求长度无效')
            body=json.loads(self.rfile.read(length))
            if self.path=='/api/admin':
                path, payload = body.get('path'), body.get('body')
                if path=='/api/market/visibility':
                    checked_path(path,'POST')
                    if not isinstance(payload,dict):raise ValueError('商人显示设置无效。')
                    return self.send(200,BRIDGE.market_view.save(payload.get('categories')))
                if path in ('/api/mail/send', '/api/mail/preview-all', '/api/schedules/mail') and isinstance(payload, dict):
                    field = 'mailItem' if path == '/api/schedules/mail' else 'item'
                    value = str(payload.get(field, ''))
                    if value.isdecimal() and int(value) >= 1:
                        item = grant_item(int(value))
                        payload[field] = item['id']
                        if path == '/api/mail/send' and item.get('stackable'):
                            count = payload.get('count')
                            if isinstance(count, str) and count.strip().isdecimal():
                                count = int(count)
                            if isinstance(count, int) and count > MAIL_ATTACHMENT_LIMIT:
                                total = integer(count, '数量', 1, min(1000000, item.get('stackLimit', 1000000)))
                                amounts = tuple(mail_attachment_amounts(total))
                                return self.send(200, ADMIN.post(path, payload, attachment_amounts=amounts))
                result=ADMIN.post(path,payload)
                if path.startswith('/api/quests/') or path in ('/api/character/edit','/api/backups/restore','/api/backups/character-restore'):
                    QUEST_BROWSER.invalidate()
                return self.send(200,result)
            routes={'/api/profile':profile,'/api/give':give_items,'/api/inventory':edit_inventory,
                    '/api/lan/status':room_status,'/api/lan/open':ROOM.open,'/api/lan/close':ROOM.close}
            if self.path=='/api/shutdown':
                self.send(200,{'ok':True});BRIDGE.running=False;threading.Thread(target=self.server.shutdown,daemon=True).start();return
            if self.path not in routes:return self.send(404,{'error':'接口不存在'})
            loop = BRIDGE.loop
            if loop is None or not BRIDGE.running:
                return self.send(503, {'error':'游戏服务未就绪，请先使用一键开始'})
            operation = routes[self.path](body)
            try:
                future = asyncio.run_coroutine_threadsafe(operation, loop)
            except RuntimeError:
                operation.close()
                return self.send(503, {'error':'游戏服务未就绪，请先使用一键开始'})
            result=future.result(timeout=180)
            self.send(200,result)
        except (ValueError,KeyError,RuntimeError,ConnectionError) as e:self.send(400,{'error':str(e)})
        except concurrent.futures.TimeoutError:self.send(504,{'error':'操作仍在处理中，请查看操作记录，勿重复点击'})
        except Exception as e:LOG.exception('post');self.send(500,{'error':str(e)})

class RoomItemHandler(Handler):
    def request_room(self, action, **fields):
        operation = self.server.guest.trainer_request(action, **fields)
        try:
            task = asyncio.run_coroutine_threadsafe(operation, self.server.loop)
        except RuntimeError:
            operation.close()
            raise RoomError('lan_items_unavailable') from None
        return task.result(timeout=TRAINER_TIMEOUT + 36 if action == 'give' else 15)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ('/api/items', '/api/item') or path.startswith('/icons/') and path.endswith('.png'):
            return super().do_GET()
        if not self.allowed():
            return
        try:
            if path == '/api/bootstrap':
                return self.send(200, {'token': self.server.token, 'root': str(ROOT), 'apiVersion': 4,
                                       'roomItems': True, 'careers': [{k: v for k, v in c.items() if k != 'skills'} for c in CAREERS]})
            if path not in ('/api/status', '/api/roles', '/api/role'):
                return self.send(404, {'error': '接口不存在'})
            character = self.request_room('role').get('role')
            if path == '/api/status':
                return self.send(200, {'roomItems': True, 'role': character})
            if path == '/api/roles':
                return self.send(200, [character] if character else [])
            query = parse_qs(urlparse(self.path).query)
            if not character or int(query.get('id', ['0'])[0]) != character['character_id']:
                return self.send(409, {'error': 'lan_items_role_changed'})
            return self.send(200, character)
        except (RoomError, ValueError) as error:
            self.send(400, {'error': str(error)})
        except (OSError, asyncio.TimeoutError, concurrent.futures.TimeoutError, EOFError):
            self.send(503, {'error': 'lan_unreachable'})

    def do_POST(self):
        if not self.allowed():
            return
        if self.path != '/api/give':
            return self.send(404, {'error': '接口不存在'})
        if (self.headers.get('X-DNF60-Token') != self.server.token
                or self.headers.get('Origin') not in (None, f'http://127.0.0.1:{self.server.server_port}')):
            return self.send(403, {'error': '请求令牌无效，请重新连接修改器'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 16384:
                raise ValueError('请求长度无效')
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or not isinstance(payload.get('items'), list) or not 1 <= len(payload['items']) <= 64:
                raise ValueError('每批请选择 1～64 种物品')
            item_id = integer(payload.get('id'), '角色编号', 1, 2147483647)
            items = []
            for item in payload['items']:
                if not isinstance(item, dict):
                    raise ValueError('物品发放参数无效')
                level, kind, value = item_options(item)
                items.append([integer(item.get('id'), '物品编号', 3, 2147483647),
                              integer(item.get('count', 1), '数量', 1, 1000000), kind, level, value])
            self.send(200, self.request_room('give', id=item_id, items=items))
        except (ValueError, RoomError) as error:
            self.send(400, {'error': str(error)})
        except (OSError, asyncio.TimeoutError, concurrent.futures.TimeoutError, EOFError):
            self.send(503, {'error': 'lan_items_unconfirmed'})


def start_room_trainer(guest, loop):
    server = ThreadingHTTPServer(('127.0.0.1', 0), RoomItemHandler)
    server.guest, server.loop, server.token = guest, loop, secrets.token_urlsafe(32)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main():
    (ROOT/'logs').mkdir(exist_ok=True)
    PROFILES.initialize()
    log_file = logging.FileHandler(ROOT/'logs'/'trainer.log', encoding='utf-8')
    logging.basicConfig(handlers=[log_file], level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        repaired = restore_elixir_attachments(PROFILES)
        if repaired:
            LOG.info('Repaired %s unclaimed Ancient Spirit elixir attachments', repaired)
    except (OSError, RuntimeError, sqlite3.Error):
        LOG.exception('Unable to repair old Ancient Spirit elixir attachments')
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    thread=threading.Thread(target=lambda:asyncio.run(run_bridge()),daemon=True);thread.start()
    market_stop = threading.Event()
    market = threading.Thread(target=run_market_pricing,
                              args=(PROFILES.database, HERE/'catalog.json', market_stop), daemon=True)
    market.start()
    print('AradReturn local helper http://127.0.0.1:'+str(PORT),flush=True)
    try:server.serve_forever(poll_interval=.5)
    finally:
        BRIDGE.running = False
        market_stop.set()
        server.server_close()
        # Allow the same bounded final-save window as a manual room close.
        thread.join(timeout=4 + SAVE_TIMEOUT)
        market.join(timeout=4)


async def room_status(_request):
    return ROOM.status()


async def run_bridge():
    try:
        await BRIDGE.run()
    finally:
        await ROOM.close()


if __name__=='__main__':main()
