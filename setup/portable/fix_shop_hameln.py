"""Shop-only, format-preserving hints and ACT12 Hameln thief profiles."""
import json
from pathlib import Path
import sys

from fix_stalls import CLIENT, SERVER, LIBRARY, LOCALIZATION, PACKAGE, digest, build_overlay, encode, mob_index, once
from pvf_overlay import sync_pin, write_entries

BASE = {
    CLIENT: 'dc3576f30be2a0e71fd1183d6c4ef5d53636267b87c9b3556c812e26a6a2f856',
    SERVER: '1d79e6dab2afb4af17ecec49c252069cdcb6862d16e1193cf589648e83f78fae',
    LIBRARY: '8dc345df84b82d155a4f7ee607d48940c7c3a91bc44ac8a8e4b3467288f2c223',
}
LANG = 'zh-Hans'
PACK = 'localization/packs/' + LANG + '.arlp'
PACK_BASE = 'ff4d3d8dcfc863e377457a2bd7d2621482dfc4de520979e2953c7010966aef38'
KEY = 'shopAndHameln20261228'
PROMPTS = {
    '装扮套装属性设置窗': '装扮属性（含称号请留装备格）',
    '请设置购买物品的属性和期限': '请设置属性和期限，称号占装备格',
    '请确认要购买的物品\n点击下面的<购买>按钮，\n就能完成结算':
        '时装在装扮页衣柜\n点<购买>前请留空位\n称号占背包装备格',
    '- 购买结果 -': '购买结果 · 时装请看装扮页衣柜',
    '\n 错误 : 物品栏空间不足': '\n 空间不足，请检查装备、装扮等栏位',
}
for teacher in ('G.S.D', '风振', '凯丽', '莎兰', '歌兰蒂斯'):
    title = teacher + '的赐教'
    for prefix in ('', '    '):
        PROMPTS[prefix + title] = prefix + title + '（预留9格装扮、1格装备及消耗品空间）'
for key, target in list(PROMPTS.items()):
    if '\n' in key:
        PROMPTS[key.replace('\n', r'\n')] = target.replace('\n', r'\n')


def patch_pack(data):
    if digest(data) != PACK_BASE:
        raise ValueError('Expected original simplified Chinese pack')
    # Share the existing localization reader and its token validation.
    from tempfile import TemporaryDirectory
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'localization'))
    try:
        from repair_text_packs import FORMATS, MARKUP, read_pack, write_pack
    finally:
        sys.path.pop(0)
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / 'zh-Hans.arlp'
        path.write_bytes(data)
        rows = read_pack(path)
        for source, replacement in PROMPTS.items():
            if source in rows or FORMATS.findall(source) != FORMATS.findall(replacement) or MARKUP.findall(source) != MARKUP.findall(replacement):
                raise ValueError('Unexpected shop message ' + source)
        rows.update(PROMPTS)
        write_pack(path, rows)
        return path.read_bytes()


TARGETS = ('monster/thief/thieffemale.mob', 'monster/thief/thieffemale.a12legacy.mob')
CLIENT_SHA = 'd8266950c7cb5510959de05afdf25d0e6fadceb5bc0ad022ba0661d1d3c2f3db'


def patch_thief(data, legacy):
    # The four ranged thieves in room 6401 start on the far side of the crates.
    # Keep their throwing attacks and distance, but let them acquire the party
    # across the entrance and approach instead of waiting at the rear.
    block = b'[sight]  500\r\n'
    if legacy:
        block += b'[diving sight] 80 100\r\n'
    block += b'[targeting low level] 1\r\n[warlike]  70'
    replacement = b'[sight]  760\r\n[targeting low HP] 1\r\n[warlike]  70'
    updated = once(data, block, replacement)
    updated = once(updated, b'`[close-carefully]`', b'`[close-tough]`')
    return updated.ljust(len(data), b' ')


def write_archive(pvf, name, destination):
    if name != CLIENT or digest(pvf.data) != BASE[CLIENT] or mob_index(pvf)[1071] != TARGETS[0]:
        raise ValueError('Expected preview.84 client data')
    edits = {}
    for path in TARGETS:
        original = pvf.read(path)
        edits[path] = original, patch_thief(original, path == TARGETS[1])
    return write_entries(pvf, edits, destination)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched):
    if digest(patched[SERVER]) != BASE[SERVER]:
        raise ValueError('The server archive must remain original')
    if digest(patched[CLIENT]) != CLIENT_SHA or patched[LIBRARY][:] != update_pin(files[LIBRARY][:], CLIENT_SHA):
        raise ValueError('Expected the playtested client and matching integrity data')
    result = build_overlay(files, source, revision, patched, base=BASE,
                           prior='2.6.0-preview.84', version='2.6.0-preview.85',
                           record_key=KEY, relay={})
    pack = patch_pack(files[PACK])
    loc = json.loads(result[LOCALIZATION])
    manifest = json.loads(result[PACKAGE])
    row, = [item for item in manifest['files'] if item['path'] == PACK]
    if (row['sha256'] != PACK_BASE or loc['packHashes'][LANG] != PACK_BASE or
            json.loads(source['VALIDATION.json'])[KEY]['shopPackSha256'] != digest(pack)):
        raise ValueError('Unexpected shop language pack or manifest')
    row['sha256'] = loc['packHashes'][LANG] = digest(pack)
    result[PACK] = pack
    result[LOCALIZATION] = encode(loc)
    loc_row, = [item for item in manifest['files'] if item['path'] == LOCALIZATION]
    loc_row['sha256'] = digest(result[LOCALIZATION])
    result[PACKAGE] = encode(manifest)
    return result
