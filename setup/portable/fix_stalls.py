"""Room and action repairs for the pinned .74 client and server. Never edit a save."""
from pathlib import Path
import json
import posixpath
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'trainer'))
from fix_odesa import CLIENT, SERVER, LIBRARY, REPAIR, LOCALIZATION, DEFAULTS, digest
from patch_quest_data import apply_replacements

BASE = {
    CLIENT: '9d645dc2a0b188cf2f2d560d335c1beb4ce14272f045ac40f437f56bd7860c65',
    SERVER: '668badbcb2dbcaf48422fc224c010146e2ceb0811e4fe7b4bc42fd9cf9e33dd4',
    LIBRARY: 'c8979fc623a97df8dcb176b297d6c54b4dd2a80e2d3ee01be917fb6dae5875d0',
}


def once(data, old, new):
    if data.count(old) != 1:
        raise ValueError('Unexpected or ambiguous script text: %r' % old)
    return data.replace(old, new)


def fit(data, original):
    if len(data) > len(original):
        # Discard comments only if needed. Preserve all non-comment bytes,
        # including localized text. Never truncate the neighboring entry.
        data = re.sub(rb'//[^\r\n]*', b'', data)
    if len(data) > len(original):
        data = re.sub(rb'(?m)^[ \t]+|[ \t]+(?=\r?$)', b'', data)
        data = re.sub(rb'(?:\r\n){2,}', b'\r\n', data)
    if len(data) > len(original) or data == original:
        raise ValueError('No safe space or no change')
    return data.ljust(len(original), b' ')


def mob_index(pvf):
    return {int(i): 'monster/' + path.decode('cp949').lower().replace('\\', '/')
            for i, path in re.findall(rb'(?m)^[ \t]*(\d+)\s+\x60([^\x60]+)\x60', pvf.read('monster/monster.lst'))}


def close_pairs(data, tag, count):
    marker = b'[' + tag + b']'
    chunks = data.split(marker)
    if len(chunks) != count*2 + 1 or b'[/' + tag + b']' in data:
        raise ValueError('Unrecognized pair layout')
    return chunks[0] + b''.join(marker + chunks[n] + b'[/' + tag + b']' + chunks[n+1]
                                for n in range(1, len(chunks), 2))


def correct_action(idx, name, original):
    if idx == 61456:
        # Scasa Alive1, like Alive2, has a start timer and a delayed transition.
        # Remove only the orphan frame call, then the timer becomes trigger 1.
        orphan = re.search(rb'\[TRIGGER\]\s*\[FRAME\] 7 7\s*\[DO BEHAVIOR\] \[ME\] 3[^\n]*\n\[/TRIGGER\]', original)
        if not orphan or b'[+] 3000' not in original or b'[ATTACK] 22 [NOW]' not in original:
            raise ValueError('Unknown Scasa phase')
        data = once(original, orphan.group(), b'')
        data = once(data, b'[TRIGGER] 3 [ON]', b'[TRIGGER] 1 [ON]')
    elif idx == 56803:
        data = once(original, b'priest2_Angry.ani', b'priest2_Angly.ani')
        data = once(data, b'time1231231233', b'time123123123')
    elif idx == 56507:
        data = close_pairs(original, b'BEHAVIOR', 1)
    elif idx == 61806:
        data = close_pairs(original, b'BEHAVIOR', 2)
    elif idx == 56034:
        data = close_pairs(original, b'TRIGGER', 1)
    elif idx == 56038:
        data, count = re.subn(rb'(\[DO BEHAVIOR\] \[ME\] \d+\s*)\[/BEHAVIOR\]', rb'\1[/TRIGGER]', original)
        if count != 1:
            raise ValueError('Unrecognized chain transition ' + name)
    elif idx == 56108:
        data = once(original, b'[DO BEHAVIOR] [ME] 2', b'[DO BEHAVIOR] [ME] 1')
    elif idx == 61352:
        data = once(original, b'[DO BEHAVIOR] [ME] 1', b'[DO BEHAVIOR] [ME] 0')
    elif idx in (56105, 61153):
        # All effects are already grouped in behavior zero.
        data = once(original, b'[DO BEHAVIOR] [ME] 1', b'')
        if idx == 61153:
            data = once(data, b'[DO BEHAVIOR] [ME] 2', b'')
    elif idx == 56113:
        # Only speed initialization exists in this movement loop.
        part = re.search(rb'\[TRIGGER\]\s*\[FRAME\] 2 2\s*\[DO BEHAVIOR\] \[ME\] 1\s*\[/TRIGGER\]', original)
        if not part:
            raise ValueError('Unrecognized movement trigger')
        data = once(original, part.group(), b'')
    elif idx == 56707:
        # Already limited to one summon, no third trigger exists.
        data = once(original, b'[TRIGGER] 2 [OFF]', b'')
    else:
        raise ValueError(name)
    return fit(data, original)


ACTIONS = {
    61456: ['alive1'], 56803: ['priest2_angry'], 56507: ['die'], 61806: ['teleport'],
    56034: ['attack'], 56038: ['chainrariat%d' % n for n in range(1, 7)],
    56108: ['spearjail'], 61352: ['decoy'], 56105: ['cast5'], 61153: ['jumpattack'],
    56113: ['move_50'], 56707: ['summon'],
}

# Per-variant slot repairs. Keep shared AI and full attack lists unchanged.
# Each pair gives the original slot to reuse and a cooldown in milliseconds.
# BASIC means a local, checked single attack, avoiding repeated intro phases.
BASIC = -1
EXTRA = {
    56709: [(2, 10000)],
    56710: [(1, 3000)],
    56452: [(0, 10000), (1, 5000), (2, 10000), (0, 5000), (2, 5000)],
    61103: [(3, 15000), (2, 39000), (4, 20000)],
    61108: [(0, 22000), (1, 5000), (2, 22000), (2, 25000)],
    56105: [(0, 20000), (1, 24000)],
    61321: [(0, 5000)],
    56301: [(0, 3000), (0, 3000), (0, 3000), (0, 5000)],
    56302: [(BASIC, ms) for ms in (5000, 5000, 5000, 20000, 9000000)],
    56034: [(BASIC, ms) for ms in (5000, 5000, 5000, 5000, 5000, 7000, 7000, 5000, 10000, 10000000)],
    61115: [(4, 29000)],
    61114: [(0, 10000)],
}
NO_ATTACK = (61106, 61325)
COOLDOWNS = {56707: [2000], 56715: [6000, 6000], 61326: [6000]}


def section(data, tag):
    pattern = rb'\[' + tag + rb'\](.*?)\[/' + tag + rb'\]'
    found = list(re.finditer(pattern, data, re.I | re.S))
    if len(found) != 1:
        raise ValueError('Bad table ' + repr(tag))
    return found[0]


def entries(match):
    return re.findall(rb'\x60([^\x60]*)\x60', re.sub(rb'//[^\r\n]*', b'', match[1]))


def extend_table(data, tag, values):
    if not values:
        return data
    match = section(data, tag)
    return data[:match.end(1)].rstrip() + b'\r\n' + b'\r\n'.join(values) + b'\r\n' + data[match.end(1):]


def actions(data):
    match = re.search(rb'\[(?:attack action|action list)\](.*?)\[/(?:attack action|action list)\]', data, re.I | re.S)
    if not match:
        raise ValueError('No action list')
    return match, entries(match)


def patch_profile(pvf, path, idx, original):
    table, skills = actions(original)
    if idx in NO_ATTACK:
        # No attack exists in this compatibility profile. Use its own
        # verified no-action selector, leaving movement and targeting intact.
        neutral = pvf.read(posixpath.join(posixpath.dirname(path), 'ai/event.ai'))
        if skills or re.sub(rb'(?s)/\*.*?\*/|//[^\r\n]*', b'', neutral).split() != [
                b'[ai', b'pattern]', b'[return]', b'-1', b'[/ai', b'pattern]']:
            raise ValueError('Unexpected passive AI')
        pattern = section(original, b'ai pattern')
        active = pattern[1].replace(b'ai/Action.ai', b'ai/Event.ai')
        if active == pattern[1]:
            raise ValueError('Unknown action selector')
        return fit(original[:pattern.start(1)] + active + original[pattern.end(1):], original)
    times = re.sub(rb'//[^\r\n]*', b'', section(original, b'cooltime')[1]).split()
    if idx in COOLDOWNS:
        extra = COOLDOWNS[idx]
        if len(times) + len(extra) != len(skills):
            raise ValueError('Unexpected cooldown layout')
        return fit(extend_table(original, b'cooltime', [str(t).encode() for t in extra]), original)
    info = entries(section(original, b'attack info'))
    extra = EXTRA[idx]
    add_actions, add_infos, add_times = [], [], []
    if idx == 56302:
        # Discard the commented-out combo's orphan zero delays only.
        if times != [b'5000', b'0', b'0', b'0', b'1000'] or len(skills) != 1:
            raise ValueError('Unknown Darkcrow timing')
        times = times[:1]
    if len(info) > len(skills) or len(times) > len(skills) + len(extra):
        raise ValueError('Unexpected profile layout')
    if info:
        add_infos.extend([b'\x60\x60'] * (len(skills) - len(info)))
    for n, (slot, delay) in enumerate(extra, len(skills)):
        target = b'action/attack.act' if slot == BASIC else skills[slot]
        add_actions.append(b'\x60' + target + b'\x60')
        if info:
            detail = info[0 if slot == BASIC else slot] if slot < len(info) else b''
            add_infos.append(b'\x60' + detail + b'\x60')
        if n >= len(times):
            add_times.append(str(delay).encode())
    changed = original[:table.end(1)].rstrip() + b'\r\n' + b'\r\n'.join(add_actions) + b'\r\n' + original[table.end(1):]
    changed = extend_table(changed, b'attack info', add_infos)
    if idx == 56302:
        cooldown = section(changed, b'cooltime')
        changed = changed[:cooldown.start(1)] + b'\r\n5000\r\n' + changed[cooldown.end(1):]
    changed = extend_table(changed, b'cooltime', add_times)
    return fit(changed, original)


def replacements(pvf, name):
    if not pvf.classic or name not in (CLIENT, SERVER) or digest(pvf.data) != BASE[name]:
        raise ValueError('Expected the pinned preview.74 archive')
    mobs = mob_index(pvf)
    result = {}
    for idx, names in ACTIONS.items():
        for action in names:
            path = posixpath.join(posixpath.dirname(mobs[idx]), 'action', action + '.act')
            data = pvf.read(path)
            result[path] = data, correct_action(idx, path, data)
    for idx in sorted(set(EXTRA) | set(NO_ATTACK) | set(COOLDOWNS)):
        profile = mobs[idx]
        legacy = profile[:-4] + '.a12legacy.mob'
        targets = [profile] if idx in (61114, 61115) else [legacy]
        if idx in COOLDOWNS:
            targets = [profile] + ([legacy] if legacy in pvf.entries else [])
        for path in targets:
            original = pvf.read(path)
            result[path] = original, patch_profile(pvf, path, idx, original)
    return result

PRIOR = '2.6.0-preview.74'
VERSION = '2.6.0-preview.75'
PACKAGE = 'setup/package-sha256.json'
RELAY = {
    'trainer/bridge.py': '5932ad1941b3b367b9967c423df0deff2b34e884028eadd890dad1167289ba15',
    'trainer/dungeon_clear_recovery.py': '335245a8f57a23994ad18caf255d81c5754488815a2aa6b625bb5242a1c4f431',
    'trainer/tower_exit.py': '6e392330f0d5b50c8a82a7422e339782376777b689a22c0f67a2f906c76c023c',
}


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def repair_resources(client, server, files):
    """Use fresh preview.74 Pvf instances. Return pinned replacement members."""
    for path, expected in BASE.items():
        if digest(files[path]) != expected:
            raise ValueError('Unexpected input ' + path)
    edits = replacements(client, CLIENT)
    other = replacements(server, SERVER)
    if len(edits) != 36 or edits != other:
        raise ValueError('Mismatched client and server action data')
    patched = {CLIENT: bytes(apply_replacements(client, edits)),
               SERVER: bytes(apply_replacements(server, other))}
    # Retain the existing exact client data integrity check.
    old = bytes.fromhex(BASE[CLIENT])
    new = bytes.fromhex(digest(patched[CLIENT]))
    if files[LIBRARY].count(old) != 1 or new in files[LIBRARY]:
        raise ValueError('Unexpected client data pin')
    patched[LIBRARY] = files[LIBRARY].replace(old, new, 1)
    return patched


def build_update(files, source, revision, patched):
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior=PRIOR, version=VERSION, record_key='stalls20261213', relay=RELAY)


def build_overlay(files, source, revision, patched, *, base, prior, version, record_key, relay):
    """Rebuild one platform overlay. Only resource edits can be shared between builds."""
    info = json.loads(files['release-info.json'])
    manifest = json.loads(files[PACKAGE])
    loc = json.loads(files[LOCALIZATION])
    defaults = json.loads(files[DEFAULTS])
    repair = json.loads(files[REPAIR])
    validation = json.loads(source['VALIDATION.json'])
    record = validation[record_key]
    if (info['version'] != prior or loc['version'] != prior or manifest['coveredVersions'] != [prior]
            or validation['version'] != version or not re.fullmatch('[0-9a-f]{40}', revision)):
        raise ValueError('Wrong release base, documents or revision')
    if set(patched) != set(base):
        raise ValueError('Incomplete resource patch')
    scripts = [row for row in defaults['serverFiles'] if row['name'] == 'Script.pvf']
    if (len(scripts) != 1 or scripts[0]['mutable'] or scripts[0]['sha256'] != base[SERVER]
            or loc['runtimeHashes'][LIBRARY] != base[LIBRARY]):
        raise ValueError('Unexpected runtime or template metadata')
    changes = dict(patched)
    for path, field in ((CLIENT, 'clientScriptSha256'), (SERVER, 'serverScriptSha256'),
                        (LIBRARY, 'combatLibrarySha256')):
        if (digest(files[path]) != base[path] or repair['files'][path] != base[path]
                or digest(changes[path]) != record[field]):
            raise ValueError('Mismatched resource ' + path)
        repair['files'][path] = record[field]
    scripts[0]['sha256'] = record['serverScriptSha256']
    loc['runtimeHashes'][LIBRARY] = record['combatLibrarySha256']
    for path, expected in relay.items():
        if loc['runtimeHashes'][path] != expected:
            raise ValueError('Unexpected relay runtime ' + path)
        changes[path] = source[path]
        loc['runtimeHashes'][path] = digest(source[path])
    for path in ('README.md', 'README.zh-CN.md', 'CHANGELOG.md', 'VALIDATION.json'):
        changes[path] = source[path]
    info.update(version=version, baseSourceRevision=info['customSourceRevision'],
                customSourceRevision=revision)
    info[record_key] = record
    loc['version'] = version
    changes[LOCALIZATION] = encode(loc)
    changes[DEFAULTS] = encode(defaults)
    changes[REPAIR] = encode(repair)
    changes['release-info.json'] = encode(info)
    manifest['coveredVersions'] = [version]
    checked = set()
    for row in manifest['files']:
        path = row['path']
        if path in changes:
            # An inherited module can be present only in the base installation.
            expected = digest(files[path]) if path in files else relay.get(path)
            if (not expected or path in checked or row['sha256'] != expected
                    or path in relay and expected != relay[path]):
                raise ValueError('Unexpected manifest row ' + path)
            row['sha256'] = digest(changes[path])
            checked.add(path)
    if checked != set(changes):
        raise ValueError('Missing package integrity entry')
    changes[PACKAGE] = encode(manifest)
    return {**files, **changes}
