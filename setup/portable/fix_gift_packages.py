"""Restore inventory opening for legacy packages and avatar boosters."""

import argparse
from bisect import bisect_left
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
from tempfile import TemporaryDirectory
import time
import zlib


sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / 'trainer')]
from assets import Pvf, decrypt, u32
from item_grants import ELIXIR_ITEM, SCRIPT_TOKEN, script_rules
from patch_gift_rewards import METADATA_ID, patch_server


CLIENT_BASE = '49712706c8daf5f9bffcbfbb068929c49ab8ba23692c12841e2d765cfca16869'
SERVER_BASE = '1b96df13622bbab7b6a37f94dc4e58838dc8f900817b4efdd78eae17ebbd6800'
COMBAT_BASE = '50f7131b5f64b3cd02062ab1bec89b0f4119ee3dadb8d14931cf0d3b37f37c23'
CASH_PACKAGE = b'`[cera package]`'
CASH_BOOSTER = b'`[cera booster]`'
OPENABLE_PACKAGE = b'`[booster]`'
PACKAGE_DATA = b'[package data]'
TIMED_DATA = b'[package data include usable period]'
SELECTION = b'[package data selection]'
MAX_GRANTS = 100
MAX_COUNT = 2_147_483_647
MAX_DURATION = 36_500
AVATAR_GROUPS = {b'[avatar]', b'[special avatar]'}
BOOSTER_GROUPS = {b'[stackable]', b'[cera]', b'[equipment]', b'[creature]', b'[etc]', b'[special creature]', b'[emblem]'}
BOOSTER_START = b'[booster info]'
BOOSTER_END = b'[/booster info]'
PACK_FILES = {'client-Script.pvf': 'DNF60_ACT12/ACT12/Script.pvf',
              'server-Script.pvf': 'DNF60_ACT12/ACT12_Server/Script.pvf',
              'a12_score_base.dll': 'DNF60_ACT12/ACT12/a12_score_base.dll',
              'a12_server.exe': 'DNF60_ACT12/ACT12_Server/a12_server.exe'}
RULES = 'trainer/item-grant-rules.json'
BUILD_STATE = 'setup/gift-repair.json'


def tokens(raw):
    return [t for t in SCRIPT_TOKEN.findall(raw) if not t.startswith((b'//', b'/*'))]


def sections(parts, section):
    close = b'[/' + section[1:]
    for i, token in enumerate(parts):
        if token == section:
            yield parts[i + 1:parts.index(close, i + 1)]


def shop_packages(archive):
    parts = tokens(archive.read('etc/newcashshop.etc'))
    items = set()
    for section, width in ((b'[package]', 11), (b'[item]', 9)):
        for rows in sections(parts, section):
            if len(rows) % width or any(not item.isdigit() for item in rows[1::width]):
                raise ValueError('Unexpected cash shop catalogue.')
            items.update(map(int, rows[1::width]))
    if not items:
        raise ValueError('The cash shop catalogue is missing.')
    return items


def available(item_id, catalogue, now):
    if item_id == 1:
        return True  # Native revival coin credit.
    item = catalogue.get(item_id)
    if not item:
        return False
    expires, disabled = item['availability']
    return not disabled and (not expires or expires > now)


def fixed_rewards(source_id, catalogue, definitions, now, elixirs, parents=()):
    """Flatten only fixed rewards whose original effects can be preserved."""
    if source_id in parents or len(parents) >= 16:
        return None
    parts = definitions[source_id]
    if SELECTION in parts:
        return None
    rewards = []
    for section, width in ((PACKAGE_DATA, 2), (TIMED_DATA, 3)):
        for block in sections(parts, section):
            if len(block) % width or any(not t.isdigit() for t in block):
                return None
            numbers = list(map(int, block))
            for offset in range(0, len(numbers), width):
                item_id, count, *duration = numbers[offset:offset + width]
                if item_id in elixirs:
                    item_id = ELIXIR_ITEM
                days = duration[0] if duration else 0
                if not 0 < count <= MAX_COUNT or item_id <= 0 or days > MAX_DURATION:
                    return None
                if not available(item_id, catalogue, now):
                    return None
                if item_id in definitions:
                    nested = fixed_rewards(item_id, catalogue, definitions, now, elixirs, (*parents, source_id))
                    if days or not nested or any(count * qty > MAX_COUNT for _, qty, _ in nested):
                        return None
                    rewards.extend((key, count * qty, period) for key, qty, period in nested)
                else:
                    rewards.append((item_id, count, days))
                if len(rewards) > MAX_GRANTS:
                    return None
    return rewards or None


def avatar_abilities(archive, item):
    if not item or item.get('category') != 'avatar':
        return None
    count = 0
    for values in sections(tokens(archive.read(item['script'])), b'[avatar select ability]'):
        offset = 0
        while offset < len(values):
            width = 4 if values[offset] == b'`[SKILL_LEVEL]`' else 3
            if offset + width > len(values):
                raise ValueError('Invalid avatar ability data.')
            count += 1
            offset += width
    if count > 100:
        raise ValueError('Too many avatar abilities.')
    return count


def fixed_groups(rewards, catalogue, server):
    groups = []
    for item_id, count, days in rewards:
        abilities = avatar_abilities(server, catalogue.get(item_id))
        if abilities is None:
            groups.append((1, [(item_id, 1, count, days, None)]))
            continue
        if count > MAX_GRANTS - len(groups):
            return None
        # The shop rolls an ability independently for every avatar in a fixed package.
        choices = [(item_id, 1, 1, days, ability) for ability in range(abilities or 1)]
        groups.extend((1, choices) for _ in range(count))
    return groups if len(groups) <= MAX_GRANTS else None


def booster_groups(script, catalogue, server, now, elixirs):
    """Preserve draws and weights while bringing avatar rows to the native parser."""
    parts = tokens(script)
    if BOOSTER_START not in parts:
        raise ValueError('Missing boost reward data.')
    start = parts.index(BOOSTER_START)
    end = parts.index(BOOSTER_END) if BOOSTER_END in parts else len(parts)
    changed = end == len(parts)
    groups = []
    pos = start + 1
    while pos < end:
        section = parts[pos]
        avatar = section in AVATAR_GROUPS
        if not avatar and section not in BOOSTER_GROUPS:
            if end == len(parts):
                break  # A few original scripts omit the closing tag before the next field.
            raise ValueError('Unknown boost reward group.')
        end_group = parts.index(b'[/' + section[1:], pos + 1, end)
        header, *data = parts[pos + 1:end_group]
        width = 5 if avatar else 3
        if not header.isdigit() or len(data) % width or any(not value.isdigit() for value in data):
            raise ValueError('Invalid boost reward data.')
        choices = []
        for offset in range(0, len(data), width):
            item_id, weight, count, *extra = map(int, data[offset:offset + width])
            if item_id in elixirs:
                item_id = ELIXIR_ITEM
                changed = True
            days, ability = extra if avatar else (0, None)
            if weight and not available(item_id, catalogue, now):
                raise ValueError('A boost reward is no longer available.')
            if avatar:
                max_ability = avatar_abilities(server, catalogue.get(item_id))
                if max_ability is None or (weight and ability >= (max_ability or 1)):
                    raise ValueError('Invalid boost avatar ability.')
            if not 0 < count <= MAX_COUNT or item_id <= 0 or days > MAX_DURATION:
                raise ValueError('Invalid boost reward count or duration.')
            choices.append((item_id, weight, count, days, ability))
        if not 0 < sum(row[1] for row in choices) <= 0xFFFFFFFF or not int(header):
            raise ValueError('Invalid boost reward draw.')
        groups.append((int(header), choices))
        changed |= avatar
        pos = end_group + 1
    if not 0 < sum(draws for draws, _ in groups) <= MAX_GRANTS:
        raise ValueError('Invalid total boost reward draws.')
    return groups if changed else None


def inventory_groups(groups, metadata):
    rows = [BOOSTER_START]
    for draws, choices in groups:
        rows.extend((b'[etc]', str(draws).encode('ascii')))
        for item, weight, count, days, ability in choices:
            if metadata is not None and (days or ability is not None):
                item = metadata.setdefault((item, days, ability), METADATA_ID + len(metadata))
            rows.append(f'{item} {weight} {count}'.encode('ascii'))
        rows.append(b'[/etc]')
    rows.append(BOOSTER_END)
    return b'\r\n'.join(rows) + b'\r\n'


def client_groups(groups, catalogue):
    rows = [BOOSTER_START]
    for draws, choices in groups:
        item, _, _, _, ability = choices[0]
        kind = catalogue.get(item, {}).get('category')
        section = b'[avatar]' if ability is not None else {
            'equipment': b'[equipment]', 'creature': b'[creature]', 'other': b'[cera]',
        }.get(kind, b'[etc]')
        rows.extend((section, str(draws).encode('ascii')))
        for item, weight, count, days, ability in choices:
            suffix = f' {days} {ability}' if ability is not None else ''
            rows.append(f'{item} {weight} {count}{suffix}'.encode('ascii'))
        rows.append(b'[/' + section[1:])
    rows.append(BOOSTER_END)
    return b'\r\n'.join(rows) + b'\r\n'


def add_groups(script, groups, *, client):
    if BOOSTER_START in script or script.count(CASH_PACKAGE) != 1:
        raise ValueError('Unexpected legacy package definition.')
    if client:
        script = script.replace(CASH_PACKAGE, OPENABLE_PACKAGE)
        for section in (PACKAGE_DATA, TIMED_DATA):
            close = b'[/' + section[1:]
            script = re.sub(re.escape(section) + rb'.*?' + re.escape(close), b'', script, flags=re.S)
        position = script.index(b'\r\n', script.index(OPENABLE_PACKAGE))
        return script[:position] + b'\r\n\r\n' + groups + script[position:]
    return script.rstrip(b'\0\r\n') + b'\r\n\r\n' + groups


def booster_span(script):
    start = script.index(BOOSTER_START)
    end = script.find(BOOSTER_END, start)
    if end < 0:
        endings = [b'[/' + section[1:] for section in BOOSTER_GROUPS | AVATAR_GROUPS]
        matches = [(script.rfind(tag, start), len(tag)) for tag in endings]
        position, length = max(matches)
        if position < 0:
            raise ValueError('Could not find the end of the booster reward groups.')
        end = position + length
    else:
        end += len(BOOSTER_END)
    return start, end


def replace_booster(script, groups):
    start, end = booster_span(script)
    return script[:start] + groups + script[end:]


def encrypt(plain, key):
    return b''.join((((word << 6) | (word >> 26)) & 0xFFFFFFFF ^ key).to_bytes(4, 'little')
                    for (word,) in struct.iter_unpack('<I', plain))


def script_path_number(name):
    # The native client searches the index by this hash of the terminated path.
    number = 5381
    for byte in name + b'\0':
        number = (number * 33 + byte) & 0xFFFFFFFF
    return number


def replace_scripts(archive, updated, additions=None):
    """Rewrite the classic index and append replacement or new entries."""
    if not archive.classic:
        raise ValueError('Expected the classic ACT12 script archive.')
    data = archive.data
    header = 4 + u32(data)
    size, key, count = struct.unpack_from('<3I', data, header + 4)
    tree_start = header + 16
    tree = bytearray(decrypt(data[tree_start:tree_start + size], key))
    body_size = len(data) - archive.base
    if body_size % 4:
        raise ValueError('Unaligned script archive.')
    appended = bytearray()
    remaining = set(updated)
    pos = 4
    index_numbers = []
    index_offsets = []
    for _ in range(count):
        number = u32(tree, pos - 4)
        if additions:
            index_numbers.append(number)
            index_offsets.append(pos - 4)
        path_length = u32(tree, pos)
        pos += 4
        path = tree[pos:pos + path_length].rstrip(b'\0').decode('cp949', 'replace').lower().replace('\\', '/')
        pos += path_length
        if path in remaining:
            raw = updated[path]
            original_length, original_key, offset = archive.entries[path]
            body = archive.base + offset
            original = decrypt(data[body:body + ((original_length + 3) & ~3)], original_key)
            if zlib.crc32(original, number) != original_key:
                raise ValueError(f'Unexpected original script checksum for {path}.')
            padded = raw + bytes(-len(raw) % 4)
            entry_key = zlib.crc32(padded, number)
            struct.pack_into('<3I', tree, pos, len(raw), entry_key, body_size + len(appended))
            appended.extend(encrypt(padded, entry_key))
            remaining.remove(path)
        pos += 16
    if remaining:
        raise ValueError(f'Scripts missing from the archive: {sorted(remaining)}')
    if additions:
        end = pos - 4
        if not 4 <= len(tree) - end <= 7 or any(tree[end:]):
            raise ValueError('Unexpected end of the classic archive index.')
        if any(left > right for left, right in zip(index_numbers, index_numbers[1:])):
            raise ValueError('The classic archive index is not sorted by path number.')
        index_offsets.append(end)
        occupied = set(index_numbers)
        new_rows = []
        for path, raw in sorted(additions.items()):
            name = path.encode('ascii').lower().replace(b'\\', b'/')
            number = script_path_number(name)
            if number in occupied or name.decode('ascii') in archive.entries:
                raise ValueError(f'New script path or archive number conflicts: {path}')
            occupied.add(number)
            padded = raw + bytes(-len(raw) % 4)
            entry_key = zlib.crc32(padded, number)
            entry = struct.pack('<2I', number, len(name)) + name
            entry += struct.pack('<3I', len(raw), entry_key, body_size + len(appended))
            new_rows.append((number, entry))
            appended.extend(encrypt(padded, entry_key))
        new_tree = bytearray()
        previous = 0
        for number, entry in sorted(new_rows):
            position = index_offsets[bisect_left(index_numbers, number)]
            new_tree.extend(tree[previous:position])
            new_tree.extend(entry)
            previous = position
        new_tree.extend(tree[previous:end])
        tree = new_tree
        tree.extend(bytes(4 + (-len(tree) % 4)))
        count += len(additions)
    new_key = zlib.crc32(tree, count)
    return data[:header + 4] + struct.pack('<3I', len(tree), new_key, count) + \
        encrypt(tree, new_key) + data[archive.base:] + appended


def bind_combat_profile(dll, client_pvf):
    if hashlib.sha256(dll).hexdigest() != COMBAT_BASE or dll.count(bytes.fromhex(CLIENT_BASE)) != 1:
        raise ValueError('The combat profile validation module does not match the game.')
    # Keep exact validation of the client archive with the reviewed gift-only changes.
    return dll.replace(bytes.fromhex(CLIENT_BASE), hashlib.sha256(client_pvf).digest())


def package_definitions(client, server, catalogue):
    fixed = {}
    for item in catalogue.values():
        path = item.get('script')
        if path not in server.entries or path not in client.entries:
            item['availability'] = (0, True)
            continue
        server_script = server.read(path)
        _, expires, disabled = script_rules(server_script)
        item['availability'] = (expires, disabled)
        if item.get('subtype') == 'cera package':
            fixed[item['id']] = tokens(server_script)
    return fixed


def collect_packages(client, server, catalogue, fixed, now, elixirs):
    stock = shop_packages(client) | shop_packages(server)
    result = {}
    for key in fixed.keys() - stock:
        item = catalogue[key]
        if not item.get('sendable') or not available(key, catalogue, now):
            continue
        try:
            rewards = fixed_rewards(key, catalogue, fixed, now, elixirs)
            groups = fixed_groups(rewards, catalogue, server) if rewards else None
        except ValueError:
            continue
        if groups:
            result[key] = groups
    return result


def collect_boosters(client, server, catalogue, now, elixirs):
    unchanged = {int(number) for number in re.findall(rb'\b\d+\b', server.read('etc/disjoint.etc'))}
    result = {}
    client_boosters = set()
    unavailable = set()
    for item in catalogue.values():
        path = item.get('script')
        key = item['id']
        if (key in unchanged or item.get('subtype') not in {'booster', 'cera booster', 'booster random'}
                or path not in client.entries or path not in server.entries):
            continue
        try:
            groups = booster_groups(server.read(path), catalogue, server, now, elixirs)
        except ValueError:
            unavailable.add(key)
            continue
        if groups:
            result[key] = groups
        if item['subtype'] == 'cera booster' and available(key, catalogue, now):
            client_boosters.add(key)
    return result, client_boosters, unavailable


def prepare(root, output, assembler=None, sample=None):
    game = root / 'DNF60_ACT12'
    client = Pvf(game / 'ACT12' / 'Script.pvf')
    server = Pvf(game / 'ACT12_Server' / 'Script.pvf')
    if (hashlib.sha256(client.data).hexdigest(), hashlib.sha256(server.data).hexdigest()) != (CLIENT_BASE, SERVER_BASE):
        raise ValueError('Expected the matching preview.46 game script archives.')
    catalogue = {item['id']: item for item in json.loads((root / 'trainer' / 'catalog.json').read_text('utf-8'))}
    rules = json.loads((root / RULES).read_text('utf-8'))
    elixirs = {int(key) for key, value in rules['replacements'].items() if value == ELIXIR_ITEM}
    now = time.time()
    definitions = package_definitions(client, server, catalogue)
    plans = collect_packages(client, server, catalogue, definitions, now, elixirs)
    boosters, client_boosters, unavailable = collect_boosters(client, server, catalogue, now, elixirs)
    unavailable.update(definitions.keys() - plans.keys() - elixirs)
    unavailable = {key for key in unavailable if catalogue[key].get('sendable')}
    if max(catalogue) >= METADATA_ID:
        raise ValueError('Item IDs overlap the internal reward metadata range.')
    if sample:
        missing = sorted(set(sample) - (plans.keys() | boosters.keys() | client_boosters))
        if missing:
            raise ValueError(f'Unsupported test packages: {missing}')
        plans = {key: plans[key] for key in sample if key in plans}
        boosters = {key: boosters[key] for key in sample if key in boosters}
        client_boosters.intersection_update(sample)
    if not plans and not boosters and not client_boosters:
        raise ValueError('No eligible packages were found.')

    output.mkdir(parents=True, exist_ok=True)
    metadata = {}
    for side, archive in (('client', client), ('server', server)):
        updated = {}
        server_side = side == 'server'
        for item, groups in sorted(plans.items()):
            path = catalogue[item]['script']
            encoded = inventory_groups(groups, metadata) if server_side else client_groups(groups, catalogue)
            updated[path] = add_groups(archive.read(path), encoded, client=not server_side)
        for item in sorted(boosters.keys() | client_boosters):
            path = catalogue[item]['script']
            original = script = archive.read(path)
            if server_side:
                if item in boosters:
                    updated[path] = replace_booster(script, inventory_groups(boosters[item], metadata))
            else:
                if BOOSTER_END not in script:
                    _, end = booster_span(script)
                    script = script[:end] + b'\r\n' + BOOSTER_END + script[end:]
                if item in client_boosters:
                    if script.count(CASH_BOOSTER) != 1:
                        raise ValueError(f'Unexpected cash booster item {item}.')
                    script = script.replace(CASH_BOOSTER, OPENABLE_PACKAGE)
                if script != original:
                    updated[path] = script
        path = output / f'{side}-Script.pvf'
        patched = replace_scripts(archive, updated)
        with path.open('xb') as stream:
            stream.write(patched)
        check = Pvf(path)
        if any(check.read(name) != raw for name, raw in updated.items()):
            raise ValueError(f'Failed to verify the {side} package definitions.')
        if not server_side:
            library = game / 'ACT12' / 'a12_score_base.dll'
            with (output / library.name).open('xb') as stream:
                stream.write(bind_combat_profile(library.read_bytes(), patched))
    executable = (game / 'ACT12_Server' / 'a12_server.exe').read_bytes()
    if metadata:
        executable = patch_server(executable, metadata, assembler)
    with (output / 'a12_server.exe').open('xb') as stream:
        stream.write(executable)
    report = {'fixed': plans, 'boosters': boosters, 'clientBoosters': sorted(client_boosters),
              'metadata': len(metadata), 'unavailable': sorted(unavailable)}
    (output / 'fixed-gifts.json').write_text(json.dumps(report, sort_keys=True) + '\n', encoding='utf-8')
    print(f'Prepared {len(plans)} fixed packages and {len(boosters.keys() | client_boosters)} boosters.')
    return report


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(data)
    return result.hexdigest()


def install(root, assembler=None):
    marker = root / BUILD_STATE
    source = Path(__file__).resolve()
    recipe = hashlib.sha256(source.read_bytes() + source.with_name('patch_gift_rewards.py').read_bytes() +
                            source.with_name('gift_rewards.asm').read_bytes()).hexdigest()
    if marker.is_file():
        state = json.loads(marker.read_text('utf-8'))
        if state.get('recipe') != recipe:
            raise ValueError('Rebuild the updated gift resources from a clean preview.46 staging directory.')
        if state['files'] != {path: digest(root / path) for path in PACK_FILES.values()}:
            raise ValueError('The staged gift repair files do not match their build record.')
    else:
        with TemporaryDirectory(dir=root) as directory:
            output = Path(directory)
            report = prepare(root, output, assembler)
            state = {'files': {path: digest(output / filename) for filename, path in PACK_FILES.items()},
                     'recipe': recipe,
                     'unavailable': report['unavailable']}
            backups = []
            try:
                for filename, relative in PACK_FILES.items():
                    destination = root / relative
                    original = output / (filename + '.original')
                    shutil.copyfile(destination, original)
                    os.replace(output / filename, destination)
                    backups.append((original, destination))
                (output / 'state.json').write_text(json.dumps(state) + '\n', encoding='utf-8')
                os.replace(output / 'state.json', marker)
            except OSError:
                for original, destination in reversed(backups):
                    os.replace(original, destination)
                raise
    rules_path = root / RULES
    rules = json.loads(rules_path.read_text('utf-8'))
    rules['unopenablePackages'] = state['unavailable']
    with TemporaryDirectory(dir=rules_path.parent) as directory:
        updated = Path(directory) / rules_path.name
        updated.write_text(json.dumps(rules, separators=(',', ':')) + '\n', encoding='utf-8')
        os.replace(updated, rules_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Extracted ACT12 release directory')
    parser.add_argument('output', type=Path, nargs='?', help='Separate output directory for testing')
    parser.add_argument('--install', action='store_true', help='Apply the repair to the staged release')
    parser.add_argument('--sample', nargs='+', type=int, help='Only process these packages for testing')
    parser.add_argument('--assembler', type=Path, help='Path to the x86 Microsoft assembler')
    args = parser.parse_args()
    if args.install and not args.output and not args.sample:
        install(args.root, args.assembler)
    elif args.output and not args.install:
        prepare(args.root, args.output, args.assembler, args.sample)
    else:
        parser.error('Specify either --install or a separate output directory.')


if __name__ == '__main__':
    main()
