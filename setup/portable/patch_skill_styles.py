"""Link physical voucher redemption to the native transactional style unlock."""
from functools import lru_cache
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from fix_population_settings import relative_branch
from patch_gift_rewards import align, find_assembler
from patch_market_stalls import image_layout, place

SECTION = b'.styles\0'
HOOKS = ((0x77C99C, bytes.fromhex('83fe01752b'), 'GrantSkillStyle'),
         (0x7812CA, bytes.fromhex('8b8598feffff'), 'RefreshSkillStyle'))
NATIVE = dict(NativeCoinReward=0x77C9A1, NativeOtherReward=0x77C9CC,
              NativeAppliedReward=0x77CA35, NativeInvalidReward=0x77CADA,
              NativeCharacterGet=0x508940, NativeTownRefresh=0x630710,
              NativeBoosterContinue=0x7812D0, NativeBoosterDisconnect=0x781438)


@lru_cache(maxsize=4)
def assemble(address):
    with TemporaryDirectory() as folder:
        target = Path(folder) / 'skill_styles.obj'
        subprocess.run([str(find_assembler()), '/nologo', '/c', '/coff', f'/Fo{target}',
                        str(Path(__file__).with_name('skill_styles.asm'))], check=True, cwd=folder)
        obj = target.read_bytes()
    machine, count, _, symbols, symbol_count, optional, _ = struct.unpack_from('<HHIIIHH', obj)
    sections = [p for p in range(20, 20+count*40, 40) if obj[p:p+8].startswith(b'.text')]
    if machine != 0x14C or optional or len(sections) != 1:
        raise ValueError('Expected one x86 skill voucher code section.')
    length, raw, rel, _, rel_count = struct.unpack_from('<4IH', obj, sections[0]+16)
    code = bytearray(obj[raw:raw+length])
    strings = symbols + 18*symbol_count

    def symbol(index):
        pos = symbols + 18*index
        name = obj[pos:pos+8]
        if name[:4] == bytes(4):
            beginning = strings + struct.unpack_from('<I', name, 4)[0]
            name = obj[beginning:obj.index(0, beginning)]
        return name.rstrip(b'\0').decode('ascii').lstrip('_')

    entries = {}
    index = 0
    while index < symbol_count:
        name = symbol(index)
        if name in {row[2] for row in HOOKS}:
            entries[name] = struct.unpack_from('<I', obj, symbols+18*index+8)[0]
        index += 1 + obj[symbols+18*index+17]
    if set(entries) != {row[2] for row in HOOKS}:
        raise ValueError('Missing skill voucher adapter entry points.')
    for index in range(rel_count):
        offset, target, kind = struct.unpack_from('<IIH', obj, rel+10*index)
        if kind != 0x14 or offset+4 > len(code):
            raise ValueError('Unexpected skill voucher relocation.')
        addend, = struct.unpack_from('<i', code, offset)
        struct.pack_into('<i', code, offset, NATIVE[symbol(target)]+addend-(address+offset+4))
    return bytes(code), entries


def jumps(address, entries):
    return [(at, relative_branch(b'\xe9', at, address+entries[name]) + b'\x90'*(len(old)-5))
            for at, old, name in HOOKS]


def strip_styles(current):
    pe, count, optional, after = image_layout(current)
    last = after-40
    if current[last:last+8] != SECTION:
        return current
    size, address, padded, raw = struct.unpack_from('<4I', current, last+8)
    base, = struct.unpack_from('<I', current, optional+28)
    code_size, = struct.unpack_from('<I', current, optional+4)
    code, entries = assemble(base+address)
    if (size != len(code) or padded < size or raw+padded != len(current) or raw <= after
            or current[raw:raw+size] != code or any(current[raw+size:]) or code_size < padded):
        raise ValueError('Unexpected skill voucher code section.')
    for at, expected in jumps(base+address, entries):
        if current[place(at):place(at)+len(expected)] != expected:
            raise ValueError('Unexpected skill voucher hook.')
    result = bytearray(current[:raw])
    for at, original, _ in HOOKS:
        result[place(at):place(at)+len(original)] = original
    result[last:after] = bytes(40)
    struct.pack_into('<H', result, pe+6, count-1)
    struct.pack_into('<I', result, optional+4, code_size-padded)
    struct.pack_into('<I', result, optional+56, address)
    return bytes(result)


def install_styles(current):
    current = strip_styles(current)
    for at, expected, _ in HOOKS:
        if current[place(at):place(at)+len(expected)] != expected:
            raise ValueError('Unexpected native skill voucher code.')
    pe, count, optional, section = image_layout(current)
    base, section_align, file_align = struct.unpack_from('<III', current, optional+28)
    address, header_size = struct.unpack_from('<II', current, optional+56)
    if section+40 > header_size or any(current[section:section+40]) or len(current)%file_align:
        raise ValueError('No header space for skill voucher code.')
    code, entries = assemble(base+address)
    padded = align(len(code), file_align)
    result = bytearray(current)
    for at, replacement in jumps(base+address, entries):
        result[place(at):place(at)+len(replacement)] = replacement
    struct.pack_into('<8sIIIIIIHHI', result, section, SECTION, len(code), address, padded,
                     len(result), 0, 0, 0, 0, 0x60000020)
    code_size, = struct.unpack_from('<I', result, optional+4)
    struct.pack_into('<H', result, pe+6, count+1)
    struct.pack_into('<I', result, optional+4, code_size+padded)
    struct.pack_into('<I', result, optional+56, align(address+len(code), section_align))
    result += code + bytes(padded-len(code))
    if strip_styles(result) != current:
        raise ValueError('Skill voucher code did not round-trip.')
    return bytes(result)
