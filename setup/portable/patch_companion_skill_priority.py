"""Build the preview.61 companion skill priority and cleared-room follow changes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import hashlib
import re
import struct
import subprocess
import sys

from patch_gift_rewards import align, find_assembler
from patch_market_stalls import image_layout, place


SERVER_SHA256 = 'df8250360876a7f13cf8287d797ea3c24e36f9695afe43d106341edad69eb363'
SECTION = b'.aiprio\0'
JOBS = ('swordman', 'fighter', 'gunner', 'mage', 'priest', 'atgunner', 'thief')
HOOKS = (
    (0x56CEF5, bytes.fromhex('e8 96 e8 fc ff'), 'SelectDoorFollowPoint', b'\xe8'),
    (0x579989, bytes.fromhex('03 85 c4 fe ff ff'), 'ApplyPassIndex', b'\xe9'),
    (0x5799A7, bytes.fromhex('89 b5 bc fe ff ff'), 'CheckCareerPass', b'\xe9'),
    (0x579A73, bytes.fromhex('39 85 c4 fe ff ff'), 'ComparePassLimit', b'\xe9'),
)
CONTINUATIONS = {
    'NativeTrailSample': 0x53B790,
    'NativeIndexDone': 0x57998F,
    'NativeCheckCandidate': 0x5799AD,
    'NativeNextCandidate': 0x579A55,
    'NativeCompareDone': 0x579A79,
}
SKILL_LIST_ENTRY = re.compile(rb'^\s*(\d+)[ \t]+`([^`\r\n]+)`', re.M)
SKILL_HEADER = re.compile(rb'^\[([^\]]+)\][ \t]*(.*)$')


def read_skill_fields(script):
    fields = {}
    field = None
    for line in script.splitlines():
        line = line.split(b'//', 1)[0].strip()
        if not line:
            continue
        match = SKILL_HEADER.fullmatch(line)
        if match:
            field, value = match.groups()
            if field in (b'dungeon', b'pvp'):
                break
            if field in fields:
                field = None
                continue
            fields[field] = value.split()
        elif field is not None:
            fields[field].extend(line.split())
    return fields


def career_mask(pvf):
    result = bytearray(len(JOBS) * 256)
    for job, name in enumerate(JOBS):
        paths = pvf.read(f'skill/{name}skill.lst')
        for key, path in SKILL_LIST_ENTRY.findall(paths):
            skill = int(key)
            if skill > 255:
                continue
            filename = 'skill/' + path.decode('cp949', 'replace').lower().replace('\\', '/')
            if filename not in pvf.entries:
                continue
            fields = read_skill_fields(pvf.read(filename))
            if b'`[active]`' not in fields.get(b'type', []):
                continue
            limits = fields.get(b'growtype maximum level', [])
            if len(limits) != 5 or not all(x.isdigit() for x in limits):
                continue
            max_levels = tuple(map(int, limits))
            fitness = set(fields.get(b'skill fitness growtype', []))
            uses_career_limits = max_levels[0] == 0
            for grow in range(1, 5):
                preferred_growth = fitness == {str(grow).encode('ascii')}
                if max_levels[grow] and (uses_career_limits or preferred_growth):
                    result[job * 256 + skill] |= 1 << grow
        if not any(result[job * 256:(job + 1) * 256]):
            raise ValueError(f'Missing active career skill metadata for {name}.')
    return bytes(result)


def assemble(assembler, module='companion_skill_priority'):
    source = Path(__file__).resolve().parent
    with TemporaryDirectory() as temp:
        obj = Path(temp) / (module + '.obj')
        subprocess.run([
            str(assembler), '/nologo', '/c', '/coff', f'/Fo{obj}', f'/I{source}',
            str(source / (module + '.asm')),
        ], cwd=temp, check=True)
        return obj.read_bytes()


def link(obj, address, data, *, hooks=HOOKS, continuations=CONTINUATIONS, data_symbol='CareerMask'):
    machine, count, _, table, number, optional, _ = struct.unpack_from('<HHIIIHH', obj)
    if machine != 0x14C or optional:
        raise ValueError('Expected an x86 COFF object.')
    sections = [offset for offset in range(20, 20 + 40 * count, 40)
                if obj[offset:offset + 8].startswith(b'.text')]
    if len(sections) != 1:
        raise ValueError('Expected one native adapter code section.')
    section = sections[0]
    length, raw, relocs, _, nrel = struct.unpack_from('<4IH', obj, section + 16)
    code = bytearray(obj[raw:raw + length])
    strings = table + 18 * number

    def symbol(index):
        at = table + 18 * index
        name = obj[at:at + 8]
        if name[:4] == bytes(4):
            start = strings + struct.unpack_from('<I', name, 4)[0]
            name = obj[start:obj.index(0, start)]
        offset, section_index, _, storage, aux = struct.unpack_from('<IhHBB', obj, at + 8)
        return name.rstrip(b'\0').decode('ascii').lstrip('_'), offset, section_index, storage, aux

    exports = {}
    index = 0
    while index < number:
        name, offset, section_index, storage, aux = symbol(index)
        if section_index == (section - 20) // 40 + 1 and storage == 2:
            exports[name] = offset
        index += aux + 1
    if exports.get(data_symbol) != length or any(name not in exports for _, _, name, _ in hooks):
        raise ValueError('The data table must follow the assembled entry points.')

    for index in range(nrel):
        offset, symbol_index, kind = struct.unpack_from('<IIH', obj, relocs + 10 * index)
        name, _, _, _, _ = symbol(symbol_index)
        if kind != 0x14 or name not in continuations or offset+4 > len(code):
            raise ValueError(f'Unexpected native adapter relocation {name}.')
        addend, = struct.unpack_from('<i', code, offset)
        struct.pack_into('<i', code, offset, continuations[name] + addend - (address + offset + 4))
    return bytes(code) + data, exports


def patch_server(current, mask, assembler=None):
    if hashlib.sha256(current).hexdigest() != SERVER_SHA256:
        raise ValueError('This build requires the matching preview.61 native server.')
    if len(mask) != 256 * len(JOBS):
        raise ValueError('Unexpected companion career table size.')
    pe, count, optional, section = image_layout(current)
    base, section_align, file_align = struct.unpack_from('<III', current, optional + 28)
    rva, header_size = struct.unpack_from('<II', current, optional + 56)
    if section + 40 > header_size or any(current[section:section + 40]) or len(current) % file_align:
        raise ValueError('No space for the native companion selector section.')
    for address, expected, _, _ in HOOKS:
        at = place(address)
        if current[at:at + len(expected)] != expected:
            raise ValueError(f'Unexpected selector instruction at {address:#x}.')

    linked, exports = link(assemble(assembler or find_assembler()), base + rva, mask)
    padded = align(len(linked), file_align)
    image = bytearray(current)
    for address, expected, label, opcode in HOOKS:
        at = place(address)
        rel = base + rva + exports[label] - (address + 5)
        image[at:at + len(expected)] = opcode + struct.pack('<i', rel) + b'\x90' * (len(expected) - 5)
    code_size, = struct.unpack_from('<I', current, optional + 4)
    struct.pack_into('<8sIIIIIIHHI', image, section, SECTION, len(linked), rva, padded,
                     len(current), 0, 0, 0, 0, 0x60000020)
    struct.pack_into('<H', image, pe + 6, count + 1)
    struct.pack_into('<I', image, optional + 4, code_size + padded)
    struct.pack_into('<I', image, optional + 56, align(rva + len(linked), section_align))
    return bytes(image) + linked + bytes(padded - len(linked))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path, help='preview.61 server executable')
    parser.add_argument('pvf', type=Path, help='Script.pvf used by that server')
    parser.add_argument('output', type=Path, help='path for the rebuilt server executable')
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'trainer'))
    from assets import Pvf

    image = patch_server(args.server.read_bytes(), career_mask(Pvf(args.pvf)))
    with TemporaryDirectory(dir=args.output.parent) as temp:
        prepared = Path(temp) / args.output.name
        prepared.write_bytes(image)
        prepared.replace(args.output)
    print(f'{args.output}  SHA-256 {hashlib.sha256(image).hexdigest()}')


if __name__ == '__main__':
    main()
