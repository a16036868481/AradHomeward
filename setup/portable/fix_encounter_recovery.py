"""Targeted .87 encounter corrections. Build only from the pinned client.
No saved data, server templates, equipment or encounter rewards are edited.
"""
import json
import re

from fix_room_assets import clean
from fix_stalls import (CLIENT, SERVER, LIBRARY, LOCALIZATION, DEFAULTS, REPAIR, PACKAGE,
                        build_overlay, digest)
from pvf_overlay import write_entries

BASE = {
    CLIENT: '7f51402043f27b15791f6414ea1b7b9e691ee7c22a4ae0b36eaa0fb7dd357300',
    SERVER: '1d79e6dab2afb4af17ecec49c252069cdcb6862d16e1193cf589648e83f78fae',
    LIBRARY: 'c3e0115fe03b835d497732ad220dbc7ca9def234e3483ce878723ddbec585896',
}
DLL = 'DNF60_ACT12/ACT12/a12_live_score.dll'
RELAY = {
    DLL: '09b41158f308a7b18f172811e60c32a0652d840719d48e27fae36aadec20003b',
    'trainer/bridge.py': '731b8d14ddf44a2af75fe1664eb95dcf695fa90fb80b775f3a0c9b54788da217',
    'trainer/dungeon_clear_recovery.py': '03acde8a7491770ccc5aca91eda8a1b011c70fdfae1c7bcb8a0358e9f96aefe6',
}
PRIOR = '2.6.0-preview.87'
BASE_SOURCE = '9e7c6cf8f6d589342af8324ae572948eefea1c57'
VERSION = '2.6.0-preview.88'
KEY = 'encounterRecovery20261228'
DOCS = ['README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json']
CHANGED = {CLIENT, LIBRARY, LOCALIZATION, REPAIR, PACKAGE, 'release-info.json', *RELAY, *DOCS}
PREFIX = 'monster/newmonsters/'
BURROW = 'screamingcave/nugol/action/disappear2.act'
INPUTS = {
    'aradman/grim_crazy_n/ai/action.ai': 'a5c64d209457d274f8188e5d90f6be2bbb3c02a048dbb9514de37cdff35c8250',
    'bantu/_buffalorari/ai/eventhitrariat.ai': '9cf92a187e5e7c60f3079576bdd3b4bbc81a596d24d8e5e5e9ed610ca144552c',
    'bantu/bantuwoman/ai/movemethod.ai': 'b8f9116b9232d8f138b3cef265604fbba09fdd049dcee80f3684aabcd5ffbe03',
    'bantu/mohini/ai/action.ai': 'dbb8fe3307fc5cc2cf563cb2f93866172ccfdb2e391ead235b26ef2782813e74',
    'bantu/ratree/ai/event.ai': 'b043bfb368ffb5b7d18decf419e5d17bfb787b315cfdbfd9a3b509a5ec4bf8ae',
    'cartel/cypher/cypher/ai/destinationselectfriend.ai': 'cfe52833193bf81a6e26c5344986d30a8454a8d988ca2cc958d198d40884bf0a',
    'cartel/engineer/ai/action.ai': '55055ce75f6d86819c1443fec93f4769b8d7ca5029bdd41cf2df31ee6ed98d99',
    'cartel/westcoast/macgee/ai/destinationselectfriend.ai': 'cfe52833193bf81a6e26c5344986d30a8454a8d988ca2cc958d198d40884bf0a',
    'dragonknight/kampera/ai/event.ai': '034b894c51d077f27b513acbfcc21ca9dbc8629d187a8296fdc6685c50a86f3d',
    'gbl/blacktentacle/ai/action.ai': '935454fab8d4fdf278efb1d28b86b00f66474d23fb4caf9b148538abcf88baba',
    'gbl/gblcolossus/ai/action.ai': '810a193be5ce327f14e8c2568370819751916903036c8f2f3e694e894f0e85dd',
    'gbl/gbltentacle/ai/action.ai': 'c8456dd49bbea0aef9c31f606cbc6fcfe6cb184beeb80eb62fe5d7b8c9e9db3c',
    'gbl/gbltentaclenamed/ai/action.ai': 'c8456dd49bbea0aef9c31f606cbc6fcfe6cb184beeb80eb62fe5d7b8c9e9db3c',
    'gbl/invader/ai/action.ai': '5b4c9bae179a2ec2896efaa67a21e186126b9bc4fe83bc9680d09318f0968875',
    'gbl/ladyzealot/ai/destinationselect2.ai': '3a9759a39980b5c28118ec357df7123c17e962bbad1df3eaee142c208cbbb754',
    'gbl/stickcle/ai/action.ai': 'b47062f072fa8b5ebb4e2f40fbae460bf2cc204e1b41bc37c4e7171ad28fe8fa',
    'goblin/summon_goblin/ai/action.ai': '32e7145a4706e23dd6d0b8b594beefc6b4e13f1ba3f8f7ec0e93816cf02d64ae',
    'goblinkingdom/bombgoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/bombgoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/holdgoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/holdgoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/redgoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/redgoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/sleepgoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/sleepgoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/slowgoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/slowgoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/speedgoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/speedgoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/stonegoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/stonegoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/stungoblin/ai/action.ai': 'd22b830c4665a2d2bcdcbf996aec159bca28ef2384639ce7360a6aecbaa001e6',
    'goblinkingdom/stungoblin/ai/destinationselect.ai': '0992ca014dd2b9cfac84808fc0a7b2e9de8e2fa88fb8d25b23ef0cf1da0f5315',
    'goblinkingdom/tree/rudolf/ai/destinationselect.ai': '674c0757b7a401ba73e046c8e8dc2bf09b176e5b11dddb4fc30f0c9c2a9f8747',
    'golem/icewavegolem/ai/action.ai': '4571865deb32c61cb8a9b6a076667f03d5267831273059bcf372b37a90078292',
    'golem/stormgolem/ai/action.ai': 'e9e0d8a632978f0f16c90b0d3294bc4aac47bdefcc5419b3bb0536a77ad1dadf',
    'heaven/nife_claese/ai/action.ai': '87d3ad48a3a13238ba064926c771dabf63e83c96668f7184a61ac84fd4002530',
    'lizardman/avengers/alecto/ai/action.ai': '8dca3d5fab680e99360433c036b05e43d645ff8277e5b4c11eef25b5d00d8038',
    'lizardman/gizmo/ai/action.ai': '1629ee54938cd10cd5d65e24b411d88c8742dead64fb2ff9c2a2e90eb0770f04',
    'lizardman/kungfulizard/ai/destinationselect.ai': '9d07b34ba1417970c8ea21a966eccd47d1331d51fad3f5f7c9ff1d0357723ff9',
    'lizardman/shiger/ai/action.ai': '7416b7501caab0f4199dbb95b38c1961fb6dfb963d41732bf9eada93e1de602c',
    'ranjerus/dugong/ai/action.ai': 'fe82164dd6bb4024f5cfa21fd3c8aa3bb2d81df39eda0a0e2ca6778c660d437d',
    'ranjerus/dugong/ai/destinationselect.ai': '92ae7664d6431b79176cf61f8b5882917cbeb5428574392cc03b910ae432850b',
    'ranjerus/jeff/ai/action.ai': '8dece02336319a00468823126819c2835de8df5bd4dcd8d7d767e74f8bfaf890',
    'ranjerus/jeff/ai/event.ai': 'bcb6b2e0ab4ca6215bdf07ee4f0a2fd562563ec702521b30f5ed289409c8a0ad',
    'screamingcave/eviledge2/ai/destinationselect.ai': '4178d2fe4db213e8a942a9575ebb4680d69766400e2b003eb9869c039b747a80',
    'screamingcave/nugol/action/disappear2.act': '7c34db530b7c11fee81a8ddfa54c61de8aa65869d225e24433b1d094499f7b1d',
    'silverspoon/crazyman/ai/action.ai': '08d00cf1d467b5767afcff64c0844e225a9431b84864a871c0c46f7b05cd22b8',
    'snake/medusasnake/ai/destinationselect.ai': '26fa3a7c96a5745cc1b9d652c08530f43da4d34c6d30ae8aee49443149fbb1ed',
    'snowman/frenken_baby/ai/action.ai': 'ab03a1e1a66917c22d51d06caa30a2eefe3ad85aea1d884591b53fcacbb53865',
    'thief/grim_marcenary/ai/action.ai': '087d0daabb9abe01d6d867063ebd22fb0344869066d5a699fd5e2d37c12695f4',
    'thief/nicolas/ai/destinationselectguard.ai': 'c30c54428643db2a59220f12feecf414f8b7ab691386ded3401de954c74381fd',
}


def single(text, pattern, replacement):
    text, count = re.subn(pattern, replacement, text, flags=re.I)
    if count != 1:
        raise ValueError('Unexpected script boundary: %r' % pattern)
    return text


def finish_branches(text):
    """Supply the native no-action result for incomplete labelled tests only."""
    text = re.sub(rb'(?i)(\[false\])\s*(?=\[/think\])', rb'\1 [return] -1\r\n', text)
    stack, insert = [], []
    for tag in re.finditer(rb'(?i)\[(/?think|true|false)\]', text):
        op = tag[1].lower()
        if op == b'think':
            stack.append([])
        elif not stack:
            raise ValueError('Unmatched AI label')
        elif op == b'/think':
            labels = stack.pop()
            if labels == [b'true']:
                insert.append(tag.start())
            elif labels and sorted(labels) != [b'false', b'true']:
                raise ValueError('Ambiguous AI branches')
        else:
            stack[-1].append(op)
    if stack:
        raise ValueError('Unclosed AI predicate')
    for pos in reversed(insert):
        text = text[:pos] + b'[false] [return] -1\r\n' + text[pos:]
    return text


def repair(name, data):
    if name not in INPUTS or digest(data) != INPUTS[name]:
        raise ValueError('Unexpected encounter input: ' + name)
    if name == BURROW:
        # 61146 has no attack 8. Its regular movement already uses 1 to
        # emerge. King Nugol (61143) has its own valid 8 and is untouched.
        return single(data, rb'(\[set action\] \[attack\] )8( \[now\])', rb'\g<1>1\2')
    text = clean(data)
    if name == 'bantu/bantuwoman/ai/movemethod.ai':
        text = single(text, rb'\[/think\]', b'')
    elif name == 'heaven/nife_claese/ai/action.ai':
        text = single(text, rb'(\[return\]\s+0\s+\[/think\]\s+)\[/think\]\s+(\[false\])', rb'\1\2')
    elif name == 'screamingcave/eviledge2/ai/destinationselect.ai':
        text = single(text, rb'\[think\](?=\s+\[/think\])', b'[/think]')
    elif name == 'ranjerus/jeff/ai/event.ai':
        # Close the last health threshold before the no-hit branch.
        text = single(text, rb'(\[false\]\s+\[return\]\s+-1\s+\[/think\]\s+\[/ai pattern\])',
                      rb'[/think]\r\n\1')
    elif name == 'dragonknight/kampera/ai/event.ai':
        text = single(text, rb'\[/ai pattern\]', rb'[/think]\r\n[/ai pattern]')
    if name == 'ranjerus/jeff/ai/action.ai':
        text = b'[ai pattern]\r\n' + text
    elif text.rstrip().lower().endswith(b'[ai pattern]'):
        text = single(text, rb'\[ai pattern\](?=\s*$)', b'[/ai pattern]')
    text = finish_branches(text)
    if len(text) > len(data):
        text = re.sub(rb'(?m)^[ \t]+|[ \t]+(?=\r?$)', b'', text)
        text = re.sub(rb'[\r\n]+', b'\r\n', text)
    if (text.lower().count(b'[ai pattern]') != 1 or text.lower().count(b'[/ai pattern]') != 1
            or text == clean(data) or finish_branches(text) != text):
        raise ValueError('Unverified AI change: ' + name)
    return text.ljust(len(data), b' ')


def edits(pvf):
    result = {}
    for name in INPUTS:
        path = PREFIX + name
        data = pvf.read(path)
        result[path] = data, repair(name, data)
    return result


def write_archive(pvf, destination):
    if digest(pvf.data) != BASE[CLIENT]:
        raise ValueError('Expected preview.87 client')
    changes = edits(pvf)
    grown = {k for k, (a, b) in changes.items() if len(b) > len(a)}
    return write_entries(pvf, changes, destination, grow_resources=grown)


def build_update(files, source, revision, patched, runtime):
    record = json.loads(source['VALIDATION.json'])[KEY]
    if json.loads(files['release-info.json'])['customSourceRevision'] != BASE_SOURCE or revision == BASE_SOURCE:
        raise ValueError('Unexpected source lineage')
    src = {**source, DLL: runtime}
    if (digest(runtime) != record['clientRuntimeSha256']
            or any(digest(files[k]) != h or digest(src[k]) == h for k, h in RELAY.items())
            or record['relaySha256'] != {k: digest(src[k]) for k in RELAY if k != DLL}):
        raise ValueError('Unexpected relay or runtime')
    updated = build_overlay(files, src, revision, patched, base=BASE, prior=PRIOR,
                            version=VERSION, record_key=KEY, relay=RELAY)
    for path in (DEFAULTS, SERVER):
        if digest(updated[path]) != digest(files[path]):
            raise ValueError('Unexpected server change: ' + path)
    return {k: updated[k] for k in CHANGED}
