"""Apply the duel, stall and dungeon room fixes to a staged ACT12 server."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fix_population_settings import (
    FALLBACK_STUB, LOCAL_STUB, TEXT_FILE_OFFSET, TEXT_START,
    fallback_code, local_code, relative_branch,
)
from patch_market_stalls import install_adapter, strip_adapter
from patch_auction_catalog import install_auction, strip_auction
from patch_crafting import MATERIAL_PATCHES, install_crafting, strip_crafting
from patch_skill_styles import install_styles, strip_styles
from retire_ground_gold import SERVER_PVF, retire_ground_gold
from fix_gatekeeper import install as install_gatekeeper
from fix_skill_style_vouchers import install as install_style_vouchers, recover as recover_style_vouchers


SERVER = 'DNF60_ACT12/ACT12_Server/a12_server.exe'
GIFT_STATE = 'setup/gift-repair.json'
EXPECTED_TEXT = (b'.text\0\0\0', 0x4B27FF, 0x1000, 0x4B2800, 0x400)
TEXT_SHA256 = '67a6e57d51a5290de17661ff00ea4e731f88dc93bcdc2e0e7f2297f4b794b463'
CONFIG_NOTES = (
    ('ai_companions.ini',
     '; 真人经过命中验证后的伤害倍率百分比，范围100～1000；新一局生效。',
     '; 玩家对决斗假人的伤害倍率为 1%～1000%，默认 100%。新一局生效。'),
    ('fake_market.ini',
     '; 每地区材料摊最大数量，范围1～20；每摊最多14格，实际布局还受安全容量限制。',
     '; 每张地图的常驻假人摊位数量为 0～20，包含材料、药剂及晶体摊。设为 0 关闭。'),
    ('fake_market.ini',
     '; 每张地图的材料摊上限为 0～20，每摊最多 14 格。设为 0 关闭常驻假人摊位。',
     '; 每张地图的常驻假人摊位数量为 0～20，包含材料、药剂及晶体摊。设为 0 关闭。'),
    ('fake_market.ini',
     '; 摆摊占位宽度参数，范围60～240，结合空位数量推导硬间距。',
     '; 摆摊首选占位宽度，范围60～240。用安全摆摊区安排摊位，空间不足时缩小间距。'),
    ('fake_market.ini',
     '; 两摊间最低空位数量，范围2～8；默认2配合60宽得到180间距。',
     '; 两摊间首选空位数量，范围2～8。默认优先保留180间距，最小摊位间距为60。'),
    ('fake_market.ini',
     '; 固定开启常驻摆摊；保留旧键以兼容原配置，服务端不接受关闭。',
     '; 此旧键仅供兼容。请用 BotsPerRegion 控制常驻假人摊位。'),
    ('features.ini',
     '; 0暂停其他可选业务；常驻摆摊及拍卖装备供货固定运行。',
     '; 设为 0 暂停可选玩法。常驻假人摊位有自己的数量设置，拍卖供货照常运行。'),
    ('features.ini',
     '; 旧版摆摊键，仅供兼容；新版服务端固定开启常驻摊位。',
     '; 此旧键仅供兼容。请用 BotsPerRegion 控制常驻假人摊位。'),
)

# Keep the missing-value default (100) and upper bound (1000).
PVP_PATCHES = tuple((offset, b'\x64', b'\x01') for offset in (0x1CBD78, 0x1CBDA3))

# The native planner has reserved space for consumables and crystals by
# this point. Reduce the material stock and remove its excess positions
# from the end of the map's list before the game builds the individual stalls.
material_limit_code = bytes.fromhex(
    '8b 4e 7c'           # mov ecx, [esi+7ch]   ; planned material stalls
    '8b 47 44'           # mov eax, [edi+44h]   ; configured count
    '39 c1'              # cmp ecx, eax
    '76 19'              # jbe done
    '89 46 7c'           # mov [esi+7ch], eax
    '2b c8'              # sub ecx, eax         ; removed stall count
    'c1 e1 02'           # shl ecx, 2           ; four bytes per position
    '29 8e a0 00 00 00'  # sub [esi+0a0h], ecx ; positions.end
    '6b c8 38'           # imul ecx, eax, 56    ; 14 four-byte item IDs per stall
    '03 4e 70'           # add ecx, [esi+70h]   ; materials.begin
    '89 4e 74'           # mov [esi+74h], ecx   ; materials.end
    '8b c8'              # mov ecx, eax
    '33 d2'              # done: xor edx, edx   ; displaced loop setup
    'c3'                # ret
)

# Use the existing stall-off path at zero. The auction flag at +3Ch
# and its own setup and restock paths remain independent.
market_enable_code = bytes.fromhex(
    '89 46 44'  # mov [esi+44h], eax    ; displaced write
    '85 c0'     # test eax, eax
    '75 03'     # jnz continue
    '88 46 3b'  # mov [esi+3bh], al    ; disable the regular stalls
    '8d 4e 08'  # continue: lea ecx, [esi+8] ; displaced config pointer
    'c3'        # ret
)

# The startup check expects one flag for each supply path. The stall flag
# is now taken from the loaded limit, while auction supply is required.
FLAGS_STUB = LOCAL_STUB + len(material_limit_code)
market_flags_code = bytes.fromhex(
    '8a 47 3b'    # mov al, [edi+3bh]
    'b4 01'       # mov ah, 1
    '66 89 45 ea' # mov [ebp-16h], ax
    'c3'          # ret
)

MARKET_PATCHES = tuple(
    (address - TEXT_START + TEXT_FILE_OFFSET, original, replacement)
    for address, original, replacement in (
        # Restore the original uncapped geometry and inventory planning.
        (0x827FB1, relative_branch(b'\xe8', 0x827FB1, LOCAL_STUB) + b'\x90' * 3,
         bytes.fromhex('8b 4a 04 b8 25 49 92 24')),
        (0x828057, relative_branch(b'\xe8', 0x828057, FALLBACK_STUB) + b'\x90' * 3,
         bytes.fromhex('8b 4e 74 b8 25 49 92 24')),
        (LOCAL_STUB, local_code.ljust(len(material_limit_code), b'\0'), material_limit_code),
        (FALLBACK_STUB, fallback_code.ljust(len(market_enable_code), b'\0'), market_enable_code),
        (0x828368, bytes.fromhex('8b 4e 7c 33 d2'), relative_branch(b'\xe8', 0x828368, LOCAL_STUB)),
        (0x829B82, b'\x6a\x01', b'\x6a\x00'),  # minimum; native default is still four
        (0x829BA7, bytes.fromhex('89 46 44 8d 4e 08'),
         relative_branch(b'\xe8', 0x829BA7, FALLBACK_STUB) + b'\x90'),
        (FLAGS_STUB, bytes(len(market_flags_code)), market_flags_code),
        (0x82B000, bytes.fromhex('66 c7 45 ea 01 01'),
         relative_branch(b'\xe8', 0x82B000, FLAGS_STUB) + b'\x90'),
        # Accept the off flag between generations and during auction stocking.
        (0x82C4F5, b'\x75\x36', b'\x77\x36'),
        (0x82B11B, b'\x0f\x85\xae\x0b\x00\x00', b'\x0f\x87\xae\x0b\x00\x00'),
    )
)


# Reuse the native MOVE_MAP failure reply (00 13) to release clients waiting
# for a rejected request. An in-progress load still owns its existing reply.
MOVE_MAP_DENIED = 0x7BC3A6
RESTORE_MOVE_SESSION = 0x7BDC51
ROOM_MOVE_PATCHES = tuple(
    (address - TEXT_START + TEXT_FILE_OFFSET, original, replacement)
    for address, original, replacement in (
        # The reply now serves several refusal paths. Skip its after-clear
        # debug message and continue with the native packet cleanup.
        (0x7BC430, bytes.fromhex('e8 6b bc d1 ff 68 58 eb 8f 00'),
         bytes.fromhex('83 c4 04') + relative_branch(b'\xe9', 0x7BC433, 0x7BC44A) + b'\x90' * 2),
        # Empty or absent room state: EDI still holds the session.
        (0x7BC6CB, bytes.fromhex('0f 84 57 15 00 00'),
         relative_branch(b'\x0f\x84', 0x7BC6CB, MOVE_MAP_DENIED)),
        (0x7BC6E2, bytes.fromhex('0f 84 40 15 00 00'),
         relative_branch(b'\x0f\x84', 0x7BC6E2, MOVE_MAP_DENIED)),
        # Keep the remaining-monster diagnostics. The loop uses EDI, so
        # restore the saved session before entering the failure reply.
        (0x7BC7DF, bytes.fromhex('e9 44 14 00 00'),
         relative_branch(b'\xe9', 0x7BC7DF, RESTORE_MOVE_SESSION)),
        (RESTORE_MOVE_SESSION, b'\xcc' * 11,
         bytes.fromhex('8b bd d8 fe ff ff')
         + relative_branch(b'\xe9', RESTORE_MOVE_SESSION + 6, MOVE_MAP_DENIED)),
        # A nonadjacent solo request also needs a failure reply.
        (0x7BC846, bytes.fromhex('0f 85 dc 13 00 00'),
         relative_branch(b'\x0f\x85', 0x7BC846, MOVE_MAP_DENIED)),
    )
)

# BuildQuestRoom already examines every member's active quests. Its caller
# incorrectly skipped the entire operation whenever the party had >1 member,
# including the ordinary AI companions. Keep tutorial/tower/hell exclusions.
QUEST_PARTY_PATCHES = ((0x7B3466 - TEXT_START + TEXT_FILE_OFFSET,
                        bytes.fromhex('0f 85 61 00 00 00'), b'\x90' * 6),)

# Settlement is reached only after a genuine dungeon clear. A new party
# member can clear King with an experienced leader before ever clearing
# Normal. The old rank-up-only return value was zero in that case, leaving
# their first-clear town gate locked. Record at least Normal's unlock (1),
# while preserving the existing B/S requirements for higher unlocks.
DUNGEON_CLEAR_PATCHES = ((0x7DAE6A - TEXT_START + TEXT_FILE_OFFSET,
                          bytes.fromhex('32 c0'), bytes.fromhex('b0 01')),)


def patch_server(current):
    if (not current.startswith(b'MZ') or current[0x100:0x104] != b'PE\0\0'
            or current[0x1F8:0x210] != struct.pack('<8s4I', *EXPECTED_TEXT)):
        raise ValueError('Unexpected ACT12 executable layout.')
    without_auction = strip_auction(strip_crafting(strip_styles(current)))
    previous = bytearray(strip_adapter(without_auction))
    patch_groups = (PVP_PATCHES, MARKET_PATCHES, ROOM_MOVE_PATCHES, QUEST_PARTY_PATCHES, DUNGEON_CLEAR_PATCHES, MATERIAL_PATCHES)
    for offset, original, replacement in sum(patch_groups, ()):
        end = offset + len(original)
        if previous[offset:end] not in (original, replacement):
            raise ValueError(f'Unexpected ACT12 settings code at offset {offset:#x}.')
        previous[offset:end] = original
    # The gift adapter can change package data without changing native code.
    # Fingerprint the code after normalizing the supported patch groups.
    text_size, text_offset = EXPECTED_TEXT[-2:]
    if hashlib.sha256(previous[text_offset:text_offset + text_size]).hexdigest() != TEXT_SHA256:
        raise ValueError('Unsupported ACT12 server for the native gameplay fixes.')
    recorded_versions = {hashlib.sha256(previous).hexdigest()}
    for patches in patch_groups:
        for offset, original, replacement in patches:
            previous[offset:offset + len(original)] = replacement
        recorded_versions.add(hashlib.sha256(previous).hexdigest())
        if patches in (ROOM_MOVE_PATCHES, QUEST_PARTY_PATCHES):
            # preview.54-.57 already carry the exact-count market section.
            recorded_versions.add(hashlib.sha256(install_adapter(bytes(previous))).hexdigest())
    exact = install_adapter(bytes(previous))
    recorded_versions.add(hashlib.sha256(exact).hexdigest())
    if len(without_auction) > len(previous) and without_auction[len(previous):] != exact[len(previous):]:
        raise ValueError('The staged game uses different market code. Rebuild from the supported release.')
    exact = install_auction(exact)
    recorded_versions.add(hashlib.sha256(exact).hexdigest())
    exact = install_crafting(exact)
    recorded_versions.add(hashlib.sha256(exact).hexdigest())
    exact = install_styles(exact)
    recorded_versions.add(hashlib.sha256(exact).hexdigest())
    # The input is a supported build only after all code and adapter checks.
    recorded_versions.add(hashlib.sha256(current).hexdigest())
    return recorded_versions, exact


def replace_bytes(path, data):
    with TemporaryDirectory(dir=path.parent) as directory:
        candidate = Path(directory) / path.name
        candidate.write_bytes(data)
        os.replace(candidate, path)


def install(root):
    recover_style_vouchers(root)
    server, marker = root / SERVER, root / GIFT_STATE
    current = server.read_bytes()
    recorded_versions, patched = patch_server(current)
    digest = hashlib.sha256(patched).hexdigest()
    state = json.loads(marker.read_text(encoding='utf-8-sig'))
    recorded = state['files'][SERVER]
    if recorded not in recorded_versions:
        raise ValueError('The staged server does not match the gift repair build record.')

    # Accept an earlier hash so a rerun can repair an interrupted update
    # between the executable and its record.
    if patched != current:
        replace_bytes(server, patched)
    market_digest = retire_ground_gold(root / SERVER_PVF, state['files'][SERVER_PVF])
    if recorded != digest or state['files'][SERVER_PVF] != market_digest:
        state['files'][SERVER] = digest
        state['files'][SERVER_PVF] = market_digest
        replace_bytes(marker, (json.dumps(state) + '\n').encode('utf-8'))
    for filename, original, replacement in CONFIG_NOTES:
        settings = server.with_name(filename)
        config = settings.read_bytes()
        updated = config.replace(original.encode('utf-8'), replacement.encode('utf-8'))
        if updated != config:
            replace_bytes(settings, updated)
    install_gatekeeper(root)
    install_style_vouchers(root)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Staged portable game directory')
    install(parser.parse_args().root)
